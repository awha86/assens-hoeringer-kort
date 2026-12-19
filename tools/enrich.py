"""Klassificerer opslag, finder frister og placering, og bygger sitets data.

Input:  data/items.json (fra scrape.py)
Cache:  data/geocache.json (adresse/plan -> geometri)
Output: docs/data/items.geojson  (placerede opslag)
        docs/data/unplaced.json  (opslag uden placering)
"""
import json, re, sys, time, datetime as dt
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
ITEMS = ROOT / "data" / "items.json"
CACHE = ROOT / "data" / "geocache.json"
OUT = ROOT / "docs" / "data"
UA = "assens-hoeringer-kort/1.0 (+https://github.com/awha86/assens-hoeringer-kort)"
S = requests.Session(); S.headers["User-Agent"] = UA
KOMNR = "420"  # Assens Kommune
BBOX = "9.6,55.05,10.35,55.45"  # viewbox til geokodning

from scrape import parse_date  # noqa: E402
import parcels  # noqa: E402

CATS = [  # (kategori, nøgleord) – første match vinder
    ("Lokalplan", r"lokalplan"),
    ("Kommuneplan", r"kommuneplan|planstrategi"),
    ("Landzone", r"landzone"),
    ("Husdyr/landbrug", r"husdyr|markvanding|grundvand|gylle|stald"),
    ("Miljø", r"miljøgodkend|miljøvurdering|vvm|spildevand|jordforurening|affald"),
    ("Natur/skov", r"skovrejsning|natur|§ ?3|sø(er)?\b|vandløb|strand|bådebro|dispensation"),
    ("Vej og trafik", r"\bvej\b|fællesvej|cykelsti|trafik|spærring|ekspropriation"),
    ("Energi", r"solcelle|vindmølle|biogas|varmepumpe|ladestation|antennemast"),
    ("Politik/strategi", r"politik|strategi|plan\b|kvalitetsstandard"),
]


def category(t):
    t = t.lower()
    for c, rx in CATS:
        if re.search(rx, t): return c
    return "Andet"


def phase(title, teaser):
    t = (title + " " + teaser).lower()
    if re.search(r"vedtag|endelig|afgørelse|tilladelse|godkendelse|accept af|lovliggørelse|meddelt", t) and not re.search(r"forslag|høring", title.lower()):
        return "afgørelse"
    if re.search(r"forslag|høring|udkast|åstedsforretning|offentlig", t):
        return "høring"
    return "afgørelse" if "klagefrist" in t else "andet"


def deadline(teaser, body):
    for src in (teaser, body or ""):
        m = re.search(r"(klagefrist|høringsfrist|frist|senest|til den|indgivet)[^.]{0,60}", src, re.I)
        if m:
            d = parse_date(src[m.start():m.start() + 90])
            if d: return d
    return parse_date(teaser)


STREET = r"((?:Gl\.\s)?[A-ZÆØÅ][\wæøåÆØÅéü\.\-]*(?:\s[A-ZÆØÅa-zæøå][\wæøåéü\.\-]*){0,3})"
ADDR = re.compile(STREET + r"\s(\d{1,4}\s?[A-Za-z]?)(?:\s?(?:og|,)\s?\d{1,4}[A-Za-z]?)*,?\s*(?:[A-ZÆØÅ][a-zæøå]+,?\s*)?(5\d{3})\s([A-ZÆØÅ][a-zæøå]+(?:\s[A-ZÆØÅ][a-zæøå]+)?)")
TOWNS = {"Vissenbjerg": "5492", "Aarup": "5560", "Assens": "5610", "Glamsbjerg": "5620", "Ebberup": "5631",
         "Haarby": "5683", "Tommerup": "5690"}
ADDR2 = re.compile(STREET + r"\s(\d{1,4}[A-Za-z]?),?\s(?:i\s)?(" + "|".join(TOWNS) + r")\b")
STREETONLY = re.compile(r"([A-ZÆØÅ][a-zæøå]+(?:vej|gade|gyde|allé|stræde))\b[^\n]{0,30}?(5\d{3})")
NOT_STREET = re.compile(r"^(Matrikel|Matriklerne|Lokalplan|Tillæg|Nr|Etape|Ejendommen)$", re.I)
MATR = re.compile(r"[Mm]atr(?:ikel|iklerne|\.)?\s*(?:nr\.?\s*)?([\dA-Za-zæøå ,og]+?)\s+([A-ZÆØÅ][a-zæøå]+(?:\s[A-ZÆØÅ][a-zæøå]+)?)\sBy")
PLAN = re.compile(r"[Ll]okalplan\s+(?:nr\.?\s*)?(\d+\.\d+-\d+)")


def find_address(*texts):
    for t in texts:
        for m in ADDR.finditer(t or ""):
            street = re.sub(r"^(?:på|beliggende|ved|af|til)\s+", "", m[1]).strip()
            street = re.split(r"\b(?:på|beliggende|ved|af|til|i)\s", street)[-1].strip()
            street = street.split(" og ")[-1]
            if NOT_STREET.match(street.split()[0]) or "Rådhus Allé" in street: continue
            return dict(street=street, number=m[2].replace(" ", ""), postcode=m[3], town=m[4])
    for t in texts:
        for m in ADDR2.finditer(t or ""):
            street = re.split(r"\b(?:på|beliggende|ved|af|til|i)\s", m[1])[-1].strip()
            if NOT_STREET.match(street.split()[0]) or street in TOWNS: continue
            return dict(street=street, number=m[2], postcode=TOWNS[m[3]], town=m[3])
    for t in texts:
        m = STREETONLY.search(t or "")
        if m: return dict(street=m[1], number="", postcode=m[2], town="")
    return None


PLACE = re.compile(r"\b(?:ved|i)\s+((?:[A-ZÆØÅ][a-zæøå]+)(?:\s[A-ZÆØÅ][a-zæøå]+)?)")
PLACE2 = re.compile(r"(?:^|[,–-]\s|\s)([A-ZÆØÅ][a-zæøå]+(?:vænget|led|huse|gård|by|strand|skov|mose|vej)|[A-ZÆØÅ][a-zæøå]+ Vandværk)\b")
NOT_PLACE = {"Stationsby", "Assens", "Kommune", "Forbindelse", "Henhold", "Området", "Medfør"}


def find_place(title):
    for rx in (PLACE2, PLACE):
        for m in rx.finditer(title):
            p = m[1].strip()
            if p not in NOT_PLACE: return p
    return None


def load_cache():
    return json.loads(CACHE.read_text()) if CACHE.exists() else {}


def nominatim(params):
    time.sleep(1.1)  # Nominatims brugsregler: max 1 forespørgsel/sek
    r = S.get("https://nominatim.openstreetmap.org/search",
              params=dict(params, format="jsonv2", countrycodes="dk", limit=1, viewbox=BBOX, bounded=1), timeout=30)
    r.raise_for_status(); j = r.json()
    return [float(j[0]["lon"]), float(j[0]["lat"])] if j else None


def geocode_address(a, cache):
    key = f"adr|{a['street']} {a['number']}|{a['postcode']}"
    if key not in cache:
        pt, prec = None, "adresse"
        if a["number"]:
            pt = nominatim(dict(street=f"{a['number']} {a['street']}", postalcode=a["postcode"]))
        if not pt:
            pt = nominatim(dict(street=a["street"], postalcode=a["postcode"])); prec = "vej"
        cache[key] = dict(type="Point", coordinates=pt, precision=prec) if pt else None
    return cache[key]


def geocode_place(name, cache):
    key = f"sted|{name}"
    if key not in cache:
        pt = nominatim(dict(q=f"{name}, Assens Kommune"))
        cache[key] = dict(type="Point", coordinates=pt, precision="by/ejerlav") if pt else None
    return cache[key]


PLANDATA_DOWN = False


def lokalplan(plannr, cache):
    global PLANDATA_DOWN
    key = f"lp|{plannr}"
    if cache.get(key): return cache[key]
    if PLANDATA_DOWN: return None
    geom, failed = None, False
    for layer in ("pdk:theme_pdk_lokalplan_vedtaget_v", "pdk:theme_pdk_lokalplan_forslag_v"):
        try:
            r = S.get("https://geoserver.plandata.dk/geoserver/wfs", timeout=15, params=dict(
                service="WFS", version="2.0.0", request="GetFeature", typeNames=layer, outputFormat="application/json",
                srsName="EPSG:4326", CQL_FILTER=f"komnr={KOMNR} AND plannr='{plannr}'"))
            fs = r.json().get("features", []) if r.ok else []
            if fs:
                geom = dict(fs[0]["geometry"], precision="lokalplan"); break
        except (requests.RequestException, ValueError) as e:
            print("plandata utilgængelig:", type(e).__name__, file=sys.stderr); failed = True; PLANDATA_DOWN = True; break
    if not failed: cache[key] = geom
    return geom


def parcel_for_point(pt, cache):
    key = "jordstykke|%.6f,%.6f" % tuple(pt)
    if cache.get(key): return cache[key]
    res = parcels.parcel_at(*pt)
    if res: cache[key] = res
    return res


def parcel_for_numbers(nums, ejerlav, pt, cache):
    if not nums: return None
    key = f"matr|{ejerlav}|{'+'.join(sorted(nums))}"
    if cache.get(key): return cache[key]
    res = parcels.parcels_by_number(nums, *pt, ejerlav=ejerlav)
    if res: cache[key] = res
    return res


def main():
    items = json.loads(ITEMS.read_text())
    cache = load_cache()
    feats, unplaced = [], []
    for url, it in items.items():
        title, teaser, body = it["title"], it.get("teaser", ""), it.get("body", "")
        rec = dict(url=url, title=title, teaser=teaser, published=it.get("published"),
                   deadline=deadline(teaser, body), category=category(title), phase=phase(title, teaser),
                   documents=it.get("documents", []), on_list=it.get("on_list", True))
        geom, loc, matr = None, None, None
        pm = PLAN.search(title)
        a = find_address(title, body)
        mm = MATR.search(title + " " + body)
        try:
            if pm:
                rec["plan"] = pm[1]; geom = lokalplan(pm[1], cache); loc = f"Lokalplan {pm[1]}"
            if not geom and a:
                geom = geocode_address(a, cache); loc = f"{a['street']} {a['number']}, {a['postcode']} {a['town']}".replace(" ,", ",")
                if geom and geom.get("precision") == "adresse":
                    matr = parcel_for_point(geom["coordinates"], cache)
            if not geom and mm:
                geom = geocode_place(mm[2], cache); loc = f"Matr. {mm[1].strip(' ,')} {mm[2]} By"
                if geom:
                    matr = parcel_for_numbers(parcels.split_numbers(mm[1]), mm[2], geom["coordinates"], cache)
            if not geom:
                p = find_place(title)
                if p:
                    geom = geocode_place(p, cache)
                    if geom: geom = dict(geom, precision="område (cirka)"); loc = loc or p
        except requests.RequestException as e:
            print("geokodning:", e, file=sys.stderr)
        if matr:
            rec["point"] = geom["coordinates"] if geom.get("type") == "Point" else None
            rec["matrikel"] = matr.get("label")
            geom = dict(matr["geometry"], precision="matrikel")
        rec["location"] = loc
        if geom and geom.get("coordinates"):
            g = {k: v for k, v in geom.items() if k != "precision"}
            rec["precision"] = geom.get("precision")
            feats.append(dict(type="Feature", geometry=g, properties=rec))
        else:
            unplaced.append(rec)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "items.geojson").write_text(json.dumps(dict(type="FeatureCollection", features=feats,
        updated=dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")), ensure_ascii=False))
    (OUT / "unplaced.json").write_text(json.dumps(unplaced, ensure_ascii=False))
    print(f"placeret: {len(feats)}, uden placering: {len(unplaced)}", file=sys.stderr)


if __name__ == "__main__":
    main()
