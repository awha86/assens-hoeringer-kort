"""Henter Matrikelkortets jordstykker for Assens Kommune via Dataforsyningens Download-API
(https://docs.dataforsyningen.dk/download-api) og gemmer en kompakt kopi i data/parcels/*.json.gz.

Kræver DATAFORSYNINGEN_TOKEN (API-nøgle med adgang til Download-API og Matrikelkortet).
Nøgler udløber efter 14 dage, men kopien i repoet bruges bagefter uden nøgle.
"""
import gzip, io, json, math, os, sqlite3, struct, sys, tempfile, time, zipfile
from pathlib import Path
import requests

API = "https://download.dataforsyningen.dk"
KEY = os.environ.get("DATAFORSYNINGEN_TOKEN", "").strip()
H = {"Authorization": f"Bearer {KEY}"}
OUT = Path(__file__).resolve().parents[1] / "data" / "parcels"
BBOX25832 = (548000, 6107000, 595000, 6148000)  # Assens Kommune (EPSG:25832), med margin


def log(*a): print("matrikel-download:", *a, file=sys.stderr, flush=True)


def get(path, **params):
    r = requests.get(API + path, headers=H, params=params, timeout=60)
    if not r.ok: raise RuntimeError(f"{r.status_code} {path}: {r.text[:300]}")
    return r.json()


def find_process():
    ps = get("/processes", search="Matrikel", limit=100)["processes"]
    for p in ps: log(f"proces: {p['title']} | sel={p['selection']} | formats={p.get('formats')} | id={p['id']}")
    jord = [p for p in ps if "jordstykke" in (p.get("title", "") + p.get("variant", "")).lower()] or ps
    for pref in (("area", "gpkg"), ("area", None), ("cells", "gpkg"), ("files", "gpkg")):
        for p in jord:
            if p["selection"] == pref[0] and (pref[1] is None or pref[1] in (p.get("formats") or [])):
                return p
    return jord[0] if jord else None


def submit(pid, inputs):
    for _ in range(20):
        r = requests.post(f"{API}/processes/{pid}/execution", headers={**H, "Prefer": "respond-async"}, json={"inputs": inputs}, timeout=60)
        if r.status_code == 429:
            time.sleep(int(r.headers.get("Retry-After", "30"))); continue
        if not r.ok: raise RuntimeError(f"{r.status_code} bestilling: {r.text[:400]}")
        return r.json()["jobID"]
    raise RuntimeError("for mange 429")


def collect(jids):
    pending, items = list(jids), []
    for _ in range(600):
        still = []
        for jid in pending:
            st = get(f"/jobs/{jid}")["status"]
            if st == "running": still.append(jid); continue
            items += [it for it in get(f"/jobs/{jid}/results", limit=10000) if it["status"] == "ready"]
        pending = still
        log(f"jobs færdige: {len(jids) - len(pending)}/{len(jids)}")
        if not pending: break
        time.sleep(15)
    return items


def order(pid, inputs):
    return collect([submit(pid, inputs)])


# --- GeoPackage-læsning uden GDAL (sqlite + WKB) ---
def _wkb(b, o=0):
    le = b[o] == 1; e = "<" if le else ">"; t = struct.unpack_from(e + "I", b, o + 1)[0]; o += 5
    t &= 0xFFFF; has_z = t > 1000 or t in (1003, 1006); base = t % 1000
    dim = 3 if has_z else 2
    def pts(o):
        n = struct.unpack_from(e + "I", b, o)[0]; o += 4
        out = [list(struct.unpack_from(e + "d" * dim, b, o + i * 8 * dim)[:2]) for i in range(n)]
        return out, o + n * 8 * dim
    def poly(o):
        n = struct.unpack_from(e + "I", b, o)[0]; o += 4; rings = []
        for _ in range(n): r, o = pts(o); rings.append(r)
        return rings, o
    if base == 3: c, o = poly(o); return dict(type="Polygon", coordinates=c), o
    if base == 6:
        n = struct.unpack_from(e + "I", b, o)[0]; o += 4; ps = []
        for _ in range(n): g, o = _wkb(b, o); ps.append(g["coordinates"])
        return dict(type="MultiPolygon", coordinates=ps), o
    return None, o


def gpkg_blob(b):
    flags = b[3]; env = (flags >> 1) & 7; hdr = 8 + {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get(env, 0)
    return _wkb(b, hdr)[0]


def read_gpkg(path):
    con = sqlite3.connect(path)
    tabs = con.execute("select table_name from gpkg_contents where data_type='features'").fetchall()
    log("lag:", [t[0] for t in tabs])
    t = next((x[0] for x in tabs if "jordstykke" in x[0].lower()), tabs[0][0])
    gcol = con.execute("select column_name from gpkg_geometry_columns where table_name=?", (t,)).fetchone()[0]
    srs = con.execute("select srs_id from gpkg_geometry_columns where table_name=?", (t,)).fetchone()[0]
    cols = [r[1] for r in con.execute(f'pragma table_info("{t}")')]
    log("tabel", t, "srs", srs, "kolonner", cols)
    lab = next((c for c in cols if c.lower() in ("matrikelnummer", "matrnr", "label")), None)
    ejl = next((c for c in cols if "ejerlavsnavn" in c.lower() or c.lower() == "ejerlavnavn"), None)
    q = f'select "{gcol}"' + (f', "{lab}"' if lab else ", ''") + (f', "{ejl}"' if ejl else ", ''") + f' from "{t}"'
    for g, l, e in con.execute(q):
        if g: yield gpkg_blob(g), l or "", e or "", srs


def to_wgs84(geom, srs):
    if srs in (4326, 4258):
        ring = lambda r: [[round(c[0], 6), round(c[1], 6)] for c in r]
    else:
        from pyproj import Transformer
        tf = to_wgs84.tf = getattr(to_wgs84, "tf", None) or Transformer.from_crs(srs, 4326, always_xy=True)
        def ring(r):
            xs, ys = tf.transform([c[0] for c in r], [c[1] for c in r]); return [[round(x, 6), round(y, 6)] for x, y in zip(xs, ys)]
    if geom["type"] == "Polygon": return dict(type="Polygon", coordinates=[ring(r) for r in geom["coordinates"]])
    return dict(type="MultiPolygon", coordinates=[[ring(r) for r in p] for p in geom["coordinates"]])


def main():
    if not KEY: log("ingen nøgle"); return 0
    p = find_process()
    if not p: log("fandt ingen matrikel-proces"); return 1
    info = get(f"/processes/{p['id']}")
    log("valgt:", p["title"], p["selection"], "| inputs:", json.dumps(info.get("inputs", {}))[:600])
    fmt = "gpkg" if "gpkg" in (p.get("formats") or []) else (p.get("formats") or [None])[0]
    crs_opts = (p.get("outputCrsByFormat") or info.get("outputCrsByFormat") or {}).get(fmt) or []
    log("outputCrs-muligheder:", crs_opts)
    ocrs = next((c for c in crs_opts if "4326" in str(c) or "CRS84" in str(c)), None) or next((c for c in crs_opts if "25832" in str(c)), crs_opts[0] if crs_opts else "EPSG:25832")
    items = []
    if p["selection"] == "area":
        max_m2 = (info.get("inputs", {}).get("area", {}).get("additionalParameters", {}) or {})
        max_m2 = next((x.get("value") for x in max_m2.get("parameters", []) if x.get("name") == "maxAreaM2"), None)
        x0, y0, x1, y1 = BBOX25832
        side = math.sqrt(float(max_m2[0] if isinstance(max_m2, list) else max_m2)) * 0.95 if max_m2 else 1e9
        boxes = [[x, y, min(x + side, x1), min(y + side, y1)] for x in range(x0, x1, int(min(side, x1 - x0)))
                 for y in range(y0, y1, int(min(side, y1 - y0)))]
        log(f"{len(boxes)} udsnit")
        jids = []
        for i, b in enumerate(boxes):
            jids.append(submit(p["id"], {"area": [{"bbox": b, "crs": "EPSG:25832"}], "format": fmt, "outputCrs": ocrs}))
            if i % 20 == 0: log(f"bestilt {i + 1}/{len(boxes)}")
        items = collect(jids)
    elif p["selection"] == "cells":
        cells = get(f"/processes/{p['id']}/cells", bbox=",".join(map(str, BBOX25832)), **{"bbox-crs": "EPSG:25832"}, limit=10000)
        ids = [f["id"] for f in cells["features"]]; log(f"{len(ids)} kortfelter")
        items = order(p["id"], {"cells": ids, "format": fmt, "outputCrs": ocrs})
    else:
        files = get(f"/processes/{p['id']}/files", recursive="true", search="Assens", limit=10000)["files"]
        log("filer:", [f["path"] for f in files][:10])
        items = order(p["id"], {"files": [f["path"] for f in files[:5]]})
    seen, out = set(), []
    with tempfile.TemporaryDirectory() as td:
        for it in items:
            data = requests.get(it["href"], timeout=300).content
            paths = []
            if data[:2] == b"PK":
                z = zipfile.ZipFile(io.BytesIO(data))
                for n in z.namelist():
                    if n.endswith(".gpkg"): z.extract(n, td); paths.append(f"{td}/{n}")
            else:
                pth = f"{td}/{it['name']}"; open(pth, "wb").write(data); paths.append(pth)
            for pth in paths:
                for g, lab, ejl, srs in read_gpkg(pth):
                    if not g: continue
                    key = (lab, ejl, json.dumps(g["coordinates"][0][0] if g["type"] == "Polygon" else g["coordinates"][0][0][0]))
                    if key in seen: continue
                    seen.add(key); out.append(dict(l=lab, e=ejl, g=to_wgs84(g, srs)))
    log(f"{len(out)} jordstykker")
    if len(out) < 1000: log("for få – gemmer ikke"); return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.json.gz"): f.unlink()
    for i in range(0, len(out), 20000):
        with gzip.open(OUT / f"assens_{i // 20000:02d}.json.gz", "wt") as fh:
            json.dump(out[i:i + 20000], fh, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        log("FEJL:", e); sys.exit(0)
