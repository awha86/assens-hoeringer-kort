"""Henter Assens Kommunes høringer og afgørelser og gemmer dem i data/items.json.

Listen er almindelig server-renderet HTML (?pageNumber=N). Der er ikke noget skjult JSON-API.
Opslag forsvinder fra listen efter noget tid, så vi gemmer alt vi har set (arkiv).
"""
import json, re, sys, time, datetime as dt
from pathlib import Path
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

BASE = "https://www.assens.dk/demokrati-og-indflydelse/hoeringer-og-afgoerelser"
ROOT = Path(__file__).resolve().parents[1]
ITEMS = ROOT / "data" / "items.json"
UA = "assens-hoeringer-kort/1.0 (+https://github.com/awha86/assens-hoeringer-kort)"
S = requests.Session(); S.headers["User-Agent"] = UA

MONTHS = {m: i + 1 for i, m in enumerate(
    "januar februar marts april maj juni juli august september oktober november december".split())}
DATE_RE = re.compile(r"(\d{1,2})\.\s*(" + "|".join(MONTHS) + r")\s+(\d{4})", re.I)


def parse_date(s):
    m = DATE_RE.search(s or "")
    if not m: return None
    return dt.date(int(m[3]), MONTHS[m[2].lower()], int(m[1])).isoformat()


def get(url):
    for i in range(3):
        try:
            r = S.get(url, timeout=30)
            if r.status_code == 200: return r.text
        except requests.RequestException:
            pass
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"kunne ikke hente {url}")


def list_pages():
    out, page = [], 1
    while page < 50:
        soup = BeautifulSoup(get(f"{BASE}?pageNumber={page}"), "html.parser")
        links = soup.select(f'a[href*="/hoeringer-og-afgoerelser/"]')
        rows = []
        for a in links:
            h = a.select_one("h3"); t = a.select_one(".border-grid-item__teaser"); g = a.select_one(".border-grid-item__tag")
            if not h: continue
            rows.append(dict(url=a["href"].split("?")[0], title=h.get_text(" ", strip=True),
                             teaser=t.get_text(" ", strip=True) if t else "",
                             published=parse_date(g.get_text(" ", strip=True) if g else "")))
        if not rows: break
        out += rows; page += 1; time.sleep(1)
    return out


def detail(url):
    soup = BeautifulSoup(get(url), "html.parser")
    meta = {m.get("name"): m.get("content") for m in soup.find_all("meta") if m.get("name")}
    main = soup.find("main") or soup
    for x in main(["style", "script", "nav"]): x.decompose()
    text = re.sub(r"\s+", " ", main.get_text(" ", strip=True))
    title = meta.get("title", "")
    i = text.rfind(title) if title else -1
    body = text[i + len(title):].strip() if i >= 0 else text
    body = body.split("Kontakt")[0][:3000]
    docs = sorted({urljoin("https://www.assens.dk/", a["href"]) for a in main.select("a[href]") if re.search(r"\.pdf($|\?)|/p/", a["href"], re.I)})
    return dict(body=body, documents=docs, page_id=meta.get("pageid"),
                cms_updated=meta.get("cmspageupdated"), cms_active_to=meta.get("cmspageactiveto"))


def main():
    items = json.loads(ITEMS.read_text()) if ITEMS.exists() else {}
    today = dt.date.today().isoformat()
    rows = list_pages()
    print(f"{len(rows)} opslag på listen", file=sys.stderr)
    for r in rows:
        it = items.get(r["url"])
        new = it is None
        if new:
            it = items[r["url"]] = dict(r, first_seen=today)
        else:
            it.update(r)
        it["last_seen"] = today
        it["on_list"] = True
        refresh = new or "body" not in it or (it.get("published") or "") >= (dt.date.today() - dt.timedelta(days=21)).isoformat()
        if refresh:
            try:
                it.update(detail(r["url"])); time.sleep(1)
            except RuntimeError as e:
                print(e, file=sys.stderr)
    seen = {r["url"] for r in rows}
    for u, it in items.items():
        if u not in seen: it["on_list"] = False
    ITEMS.parent.mkdir(exist_ok=True)
    ITEMS.write_text(json.dumps(dict(sorted(items.items(), key=lambda kv: kv[1].get("published") or "", reverse=True)),
                                ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
