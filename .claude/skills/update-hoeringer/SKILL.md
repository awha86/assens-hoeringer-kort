---
name: update-hoeringer
description: Vedligehold kortet over Assens Kommunes høringer og afgørelser – ret scraper, placering eller kortet, eller tilføj en ny kommune.
---

# Vedligehold høringskortet

## Sådan virker det
- `tools/scrape.py` henter listen (`?pageNumber=N`, server-renderet HTML – intet skjult API) og detaljesider → `data/items.json` (arkiv; opslag forsvinder fra kommunens liste efter noget tid)
- `tools/enrich.py` klassificerer (kategori, høring/afgørelse, frist) og placerer:
  1. Lokalplan-nr. i titel → polygon fra Plandata.dk WFS (`komnr=420`)
  2. Adresse i titel/brødtekst → OSM Nominatim (maks 1 kald/sek, cache i `data/geocache.json`)
  3. Matrikel + ejerlav → ejerlavets by, derefter jordstykke-omrids
  - Adresser og matrikler får jordstykkets omrids via `tools/parcels.py` (Dataforsyningen cp_inspire, OGC API Features). Kræver repo-secret `DATAFORSYNINGEN_TOKEN`; uden den vises punkter
  - DAWA er lukket (2026). Vil man have autoritativ geokodning: Datafordeler-nøgle som repo-secret
- `.github/workflows/update.yml` kører dagligt, committer data og publicerer Pages i samme job (commits fra GITHUB_TOKEN starter ikke andre workflows)

## Fejlfinding
- Læs `data/last-run.log` (committes af hver kørsel)
- Se `docs/data/unplaced.json` for opslag uden placering → udvid regexes i `enrich.py`
- Ret en forkert placering: redigér/slet nøglen i `data/geocache.json`

## Ny kommune
- Find kommunens liste; tjek om den er server-renderet eller har API (DevTools → Network)
- Generalisér `scrape.py` med en kommune-konfiguration (URL, selektorer, komnr, bbox)

## Regler
- Skånsom scraping: én kørsel i døgnet, kun nye/nyere detaljesider, tydelig User-Agent
- Gem kun det kommunen selv har offentliggjort; ingen navne på privatpersoner fra afgørelsesteksterne
