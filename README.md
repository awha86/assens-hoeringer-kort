# Høringer og afgørelser i Assens Kommune – på kort

Uofficielt kort over Assens Kommunes [høringer og afgørelser](https://www.assens.dk/demokrati-og-indflydelse/hoeringer-og-afgoerelser).

**Se kortet:** https://awha86.github.io/assens-hoeringer-kort/

- Henter nye opslag dagligt (GitHub Actions) og bygger et arkiv
- Placerer via lokalplan (Plandata.dk), adresse (OpenStreetMap Nominatim) eller matrikel/ejerlav
- Historik pr. sted: høring → afgørelse → klagefrist
- Filtre: type, høring/afgørelse, periode, kun åbne frister, søgning

## Forny nøglen til matrikelkortet

**Hvorfor:** Omrids af matrikler hentes fra Dataforsyningen. Nøglen gælder højst 14 dage.

**Hvornår:**
- Kun når der er brug for det. Hentede matrikler ligger i repoet (`data/parcels/`) og bliver der.
- Uden gyldig nøgle kører kortet videre, men nye sager i områder uden matrikeldata vises som prik i stedet for omrids.
- Tegn på at nøglen er udløbet: en gul advarsel "Dataforsyningen-nøglen virker ikke" på kørslen under *Actions*.
- Det er nok at forny en gang om måneden eller når advarslen dukker op.

**Sådan gør du:**
1. Gå til [API-nøgler i Dataforsyningens brugerstyring](https://auth.dataforsyningen.dk/manage/keys) og opret en ny nøgle.
2. Vælg mindst produktet **Matrikelkortet** og adgang til **Download-API** (uden Download-API giver den 401). Sæt længste udløb (14 dage).
3. Kopiér nøglen. Del den ikke i chat eller i filer.
4. I repoet: *Settings → Secrets and variables → Actions* → `DATAFORSYNINGEN_TOKEN` → *Update* → indsæt nøglen.
5. Valgfrit: *Actions → Opdatér og publicér → Run workflow* for at hente manglende matrikler med det samme (ellers sker det ved næste natlige kørsel kl. ca. 05).

## Struktur
| Sti | Indhold |
|---|---|
| `tools/scrape.py` | Henter liste + detaljesider → `data/items.json` |
| `tools/enrich.py` | Klassificering, frister, placering → `docs/data/` |
| `docs/` | Kortet (GitHub Pages) |
| `data/last-run.log` | Log fra seneste kørsel |

Kilde: Assens Kommune. Ikke et officielt kommunalt produkt – kommunens egne sider er facit.
