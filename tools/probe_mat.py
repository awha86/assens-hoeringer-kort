"""Midlertidig: finder hvilken matrikel-URL nøglen giver adgang til (udskriver aldrig nøglen)."""
import os, requests
K = os.environ.get("DATAFORSYNINGEN_TOKEN", "").strip()
print("nøgle længde:", len(K))
bbox = "584000,6130000,584500,6130500"
cands = []
for base in ["https://api.dataforsyningen.dk/MatGaeldendeOgForeloebigWFS_DAF", "https://api.dataforsyningen.dk/wfs/MatGaeldendeOgForeloebigWFS_DAF",
             "https://api.dataforsyningen.dk/MatrikelGaeldendeOgForeloebigWFS"]:
    for kp in ["token", "apikey"]:
        cands.append((f"{base} [{kp}] caps", base, {kp: K, "service": "WFS", "request": "GetCapabilities"}))
        cands.append((f"{base} [{kp}] feat", base, {kp: K, "service": "WFS", "version": "2.0.0", "request": "GetFeature",
                      "typeNames": "mat:Jordstykke_Gaeldende", "count": "2", "outputFormat": "application/json",
                      "bbox": bbox + ",urn:ogc:def:crs:EPSG::25832"}))
for kp in ["token", "apikey"]:
    cands.append((f"cp_inspire [{kp}]", "https://api.dataforsyningen.dk/ogcapi/features/cp_inspire/collections", {kp: K, "f": "json"}))
for name, url, p in cands:
    try:
        r = requests.get(url, params=p, timeout=30)
        txt = r.text[:300].replace(K, "***").replace("\n", " ")
        print(f"{r.status_code} {name} :: {r.headers.get('content-type','')} :: {txt}")
    except Exception as e:
        print("ERR", name, type(e).__name__)
