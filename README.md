# EntZueri Data

Static mirror of City of Zurich open data — facility GeoJSON and collection
calendars (normalized to JSON) — consumed by the
[EntZueri](https://github.com/AndreasMaerki/entzueri) iOS app.

Instead of the app hitting the city's WFS and CSV downloads directly on every
launch, it fetches the pre-downloaded files from this repo
(raw.githubusercontent.com). Only JSON is served.

## Source

- **City of Zurich Open Data** — <https://www.ogd.stadt-zuerich.ch>
- **Datasets** (all licensed CC0 / free of usage restrictions):
  - [Sammelstelle](https://data.stadt-zuerich.ch/dataset/geo_sammelstelle) — Recycling stations
  - [Recyclinghof](https://data.stadt-zuerich.ch/dataset/geo_recyclinghof) — Recycling yards
  - [Cargo- und E-Tram](https://www.stadt-zuerich.ch/geodaten/download/Cargo__und_E_Tram) — Cargo/electric tram stops

## Data files

Facility layers (GeoJSON, as returned by the city's WFS — already JSON):

| File | WFS layer | typename |
| ---- | --------- | -------- |
| `data/recycling-stations.geojson` | Sammelstelle | `poi_sammelstelle_view` |
| `data/recycling-yards.geojson` | Recyclinghof | `poi_recyclinghof_view` |
| `data/cargo-e-trams.geojson` | Cargo__und_E_Tram | `poi_cargoetram_view` |

Collection calendars (normalized JSON, converted from the city's year-keyed
CSVs — header dropped, BOM stripped, rows validated):

| File | Stream | Schema |
| ---- | ------ | ------ |
| `data/calendars/<stream>_<year>.json` | paper, bio, cardboard, waste | `PLZ, Abholdatum` (district) |
| `data/calendars/<stream>_<year>.json` | specialWaste, mobileRecyclingYard | `PLZ, Station, Abholdatum` (facility) |

One file per stream per year, e.g. `data/calendars/paper_2026.json`.
Distribution target for the app: raw.githubusercontent.com.
Example shape (district stream):

```json
{"stream": "paper", "kind": "district", "year": 2026,
 "rows": [{"plz": "8001", "date": "2026-01-07"}]}
```

Facility streams add `"station"` per row.

## Freshness

A scheduled GitHub Actions workflow (`.github/workflows/update-data.yml`)
refreshes the data weekly (Monday 05:00 UTC) and can also be triggered manually
via `workflow_dispatch`. The workflow validates the fetched files before
committing; if validation fails, nothing is committed. Validation rejects
truncated or non-JSON downloads, unexpected CSV headers, too many invalid rows,
and any file that shrinks to under half the size of the one it would replace.

Calendars are mirrored for the current and next year. The current year is
required — a failure fails the whole run. The next year is skipped with a
warning if it isn't published yet.

Files can be refreshed locally with:

```sh
bash scripts/fetch-data.sh
```

## License & attribution

The data is from the City of Zurich, licensed CC0 (<https://creativecommons.org/publicdomain/zero/1.0/>).
The GeoJSON is reproduced unchanged; the calendar CSVs are only normalized to
JSON (see above), so they can be served as static files.
This repository is **not** affiliated with or endorsed by the City of Zurich.
