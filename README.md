# Høringer og afgørelser i Assens Kommune – på kort

Uofficielt kort over Assens Kommunes [høringer og afgørelser](https://www.assens.dk/demokrati-og-indflydelse/hoeringer-og-afgoerelser).

**Se kortet:** https://awha86.github.io/assens-hoeringer-kort/

- Henter nye opslag dagligt (GitHub Actions) og bygger et arkiv
- Placerer via lokalplan (Plandata.dk), adresse (OpenStreetMap Nominatim) eller matrikel/ejerlav
- Historik pr. sted: høring → afgørelse → klagefrist
- Filtre: type, høring/afgørelse, periode, kun åbne frister, søgning

## Struktur
| Sti | Indhold |
|---|---|
| `tools/scrape.py` | Henter liste + detaljesider → `data/items.json` |
| `tools/enrich.py` | Klassificering, frister, placering → `docs/data/` |
| `docs/` | Kortet (GitHub Pages) |
| `data/last-run.log` | Log fra seneste kørsel |

Kilde: Assens Kommune. Ikke et officielt kommunalt produkt – kommunens egne sider er facit.
