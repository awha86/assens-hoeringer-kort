"""Henter alle jordstykker i Assens Kommune (bbox, i fliser) til data/parcels/*.json.gz.

Kræver DATAFORSYNINGEN_TOKEN. Køres automatisk af CI hvis kopien mangler,
eller manuelt (workflow_dispatch med refresh_parcels) når man har en ny nøgle.
"""
import gzip, json, sys
from parcels import collection, _get, _label, LOCAL_DIR, log

BBOX = (9.62, 55.10, 10.33, 55.44)
STEP = 0.04


def rnd(g):
    r = lambda c: [round(c[0], 6), round(c[1], 6)]
    if g["type"] == "Polygon": return dict(type="Polygon", coordinates=[[r(c) for c in ring] for ring in g["coordinates"]])
    return dict(type="MultiPolygon", coordinates=[[[r(c) for c in ring] for ring in p] for p in g["coordinates"]])


def main():
    c = collection()
    if not c: log("ingen adgang – springer bulk over"); return 0
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    seen, out, tiles = set(), [], 0
    x = BBOX[0]
    while x < BBOX[2]:
        y = BBOX[1]
        while y < BBOX[3]:
            offset = 0
            while True:
                j = _get(f"/collections/{c}/items", bbox=f"{x},{y},{x + STEP},{y + STEP}", limit=1000, offset=offset)
                fs = (j or {}).get("features", [])
                for f in fs:
                    fid = f.get("id") or json.dumps(f.get("properties"), sort_keys=True)
                    if fid in seen or not f.get("geometry"): continue
                    seen.add(fid); out.append(dict(l=_label(f), g=rnd(f["geometry"])))
                if len(fs) < 1000: break
                offset += 1000
            y += STEP; tiles += 1
        x += STEP
        log(f"fliser: {tiles}, jordstykker: {len(out)}")
    if len(out) < 1000: log("for få jordstykker – gemmer ikke"); return 1
    # del i filer < 40 MB
    for i in range(0, len(out), 20000):
        with gzip.open(LOCAL_DIR / f"assens_{i // 20000:02d}.json.gz", "wt") as fh:
            json.dump(out[i:i + 20000], fh, separators=(",", ":"))
    log(f"gemt {len(out)} jordstykker")
    return 0


if __name__ == "__main__":
    sys.exit(main())
