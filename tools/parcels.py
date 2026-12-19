"""Matrikelomrids fra Dataforsyningens INSPIRE Cadastral Parcels (OGC API Features).

Kræver env DATAFORSYNINGEN_TOKEN (gratis token fra dataforsyningen.dk).
Uden token returnerer alle funktioner None, og kortet falder tilbage til punkter.
"""
import json, math, os, re, sys
import requests

BASE = "https://api.dataforsyningen.dk/ogcapi/features/cp_inspire"
TOKEN = os.environ.get("DATAFORSYNINGEN_TOKEN", "").strip()
S = requests.Session()
if TOKEN: S.headers.update({"apikey": TOKEN, "X-API-Key": TOKEN})
_coll = None
_disabled = not TOKEN


def log(*a): print("matrikel:", *a, file=sys.stderr)


def _get(path, **params):
    global _disabled
    if _disabled: return None
    try:
        r = S.get(f"{BASE}{path}", params=dict(params, f="json", token=TOKEN, apikey=TOKEN), timeout=30)
        if r.status_code in (401, 403):
            log("token afvist – slår matrikelopslag fra"); _disabled = True; return None
        r.raise_for_status(); return r.json()
    except (requests.RequestException, ValueError) as e:
        log("fejl:", type(e).__name__, str(e)[:120]); return None


def collection():
    global _coll, _disabled
    if _coll or _disabled: return _coll
    j = _get("/collections")
    if not j: _disabled = True; return None
    ids = [c["id"] for c in j.get("collections", [])]
    log("collections:", ids)
    _coll = next((i for i in ids if "parcel" in i.lower() and "boundar" not in i.lower()), ids[0] if ids else None)
    return _coll


def _bbox(lon, lat, m):
    dlat = m / 111320; dlon = m / (111320 * math.cos(math.radians(lat)))
    return f"{lon - dlon},{lat - dlat},{lon + dlon},{lat + dlat}"


def _features(lon, lat, m, limit=1000):
    c = collection()
    if not c: return []
    j = _get(f"/collections/{c}/items", bbox=_bbox(lon, lat, m), limit=limit)
    return (j or {}).get("features", [])


def _in_ring(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def _contains(geom, x, y):
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom.get("coordinates", []) if geom["type"] == "MultiPolygon" else []
    return any(_in_ring(x, y, p[0]) and not any(_in_ring(x, y, h) for h in p[1:]) for p in polys)


def _label(f):
    p = f.get("properties", {})
    for k in ("label", "matrikelnummer", "nationalCadastralReference"):
        if p.get(k): return str(p[k])
    return ""


_logged_sample = False


def parcel_at(lon, lat):
    """Jordstykket der indeholder punktet."""
    global _logged_sample
    fs = _features(lon, lat, 40)
    if fs and not _logged_sample:
        log("eksempel-egenskaber:", json.dumps(fs[0].get("properties", {}), ensure_ascii=False)[:400]); _logged_sample = True
    for f in fs:
        if f.get("geometry") and _contains(f["geometry"], lon, lat):
            return dict(geometry=f["geometry"], label=_label(f))
    return None


def parcels_by_number(numbers, lon, lat, radius=3500):
    """Jordstykker med givne matrikelnumre nær et punkt (fx ejerlavets by)."""
    want = {n.lower() for n in numbers}
    hits = []
    for f in _features(lon, lat, radius, limit=5000):
        p = f.get("properties", {})
        lab = str(p.get("label") or "").lower()
        ref = str(p.get("nationalCadastralReference") or "").lower()
        if lab in want or any(ref.endswith(n) for n in want):
            hits.append(f["geometry"])
    if not hits: return None
    polys = []
    for g in hits:
        polys += [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    return dict(geometry=dict(type="MultiPolygon", coordinates=polys) if len(polys) > 1 else dict(type="Polygon", coordinates=polys[0]),
                label=" + ".join(sorted(numbers)))


def split_numbers(s):
    return [n for n in re.split(r"\s*(?:,|og|&|\s)\s*", s.strip(" ,")) if re.fullmatch(r"\d+[a-zæøå]{0,3}", n, re.I)]


# ---------- Lokal kopi (bulk) ----------
# Nøgler fra Dataforsyningen udløber efter 14 dage. Derfor hentes alle jordstykker i kommunen én gang
# (tools/fetch_parcels.py) og gemmes i data/parcels/*.json.gz. Opslag bruger den lokale kopi først.
import gzip, glob, pathlib  # noqa: E402

LOCAL_DIR = pathlib.Path(__file__).resolve().parents[1] / "data" / "parcels"
_local = None


def _load_local():
    global _local
    if _local is not None: return _local
    _local = []
    for f in sorted(glob.glob(str(LOCAL_DIR / "*.json.gz"))):
        for ft in json.loads(gzip.open(f, "rt").read()):
            g = ft["g"]; xs = [c[0] for p in _polys(g) for c in p[0]]; ys = [c[1] for p in _polys(g) for c in p[0]]
            _local.append((min(xs), min(ys), max(xs), max(ys), ft))
    if _local: log(f"lokal kopi: {len(_local)} jordstykker")
    return _local


def _polys(g):
    return [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]


def local_parcel_at(lon, lat):
    for x0, y0, x1, y1, ft in _load_local():
        if x0 <= lon <= x1 and y0 <= lat <= y1 and _contains(ft["g"], lon, lat):
            return dict(geometry=ft["g"], label=ft.get("l", ""))
    return None


def local_parcels_by_number(numbers, lon, lat, radius=3500, ejerlav=None):
    want = {n.lower() for n in numbers}
    d = radius / 111320 * 2
    ej = (ejerlav or "").lower()
    cand = [ft for x0, y0, x1, y1, ft in _load_local() if str(ft.get("l", "")).lower() in want]
    by_ej = [ft for ft in cand if ej and ej in str(ft.get("e", "")).lower()]
    if by_ej: hits = [ft["g"] for ft in by_ej]
    else:
        hits = [ft["g"] for x0, y0, x1, y1, ft in _load_local()
                if abs((x0 + x1) / 2 - lon) < d and abs((y0 + y1) / 2 - lat) < d / 1.8 and str(ft.get("l", "")).lower() in want]
    if not hits: return None
    polys = [p for g in hits for p in _polys(g)]
    return dict(geometry=dict(type="MultiPolygon", coordinates=polys) if len(polys) > 1 else dict(type="Polygon", coordinates=polys[0]),
                label=" + ".join(sorted(numbers)))


_api_at, _api_num = parcel_at, parcels_by_number


def parcel_at(lon, lat):  # noqa: F811
    return local_parcel_at(lon, lat) if _load_local() else _api_at(lon, lat)


def parcels_by_number(numbers, lon, lat, radius=3500, ejerlav=None):  # noqa: F811
    return local_parcels_by_number(numbers, lon, lat, radius, ejerlav) if _load_local() else _api_num(numbers, lon, lat, radius)
