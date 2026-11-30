# EntZueri Data

Static mirror of City of Zurich open data, consumed by the
[EntZueri](https://github.com/AndreasMaerki/entzueri) iOS app.

Instead of the app hitting the city's WFS directly on every launch, it fetches
the pre-downloaded GeoJSON files from this repo (raw.githubusercontent.com).

## Source

- **City of Zurich Open Data** — <https://www.ogd.stadt-zuerich.ch>
- **Datasets** (all licensed CC0 / free of usage restrictions):
  - [Sammelstelle](https://data.stadt-zuerich.ch/dataset/geo_sammelstelle) — Recycling stations
  - [Recyclinghof](https://data.stadt-zuerich.ch/dataset/geo_recyclinghof) — Recycling yards
  - [Cargo- und E-Tram](https://www.stadt-zuerich.ch/geodaten/download/Cargo__und_E_Tram) — Cargo/electric tram stops

## Data files

| File | WFS layer | typename |
| ---- | --------- | -------- |
| `data/recycling-stations.geojson` | Sammelstelle | `poi_sammelstelle_view` |
| `data/recycling-yards.geojson` | Recyclinghof | `poi_recyclinghof_view` |
| `data/cargo-e-trams.geojson` | Cargo__und_E_Tram | `poi_cargoetram_view` |

## Freshness

A scheduled GitHub Actions workflow (`.github/workflows/update-data.yml`)
refreshes the data weekly (Monday 05:00 UTC) and can also be triggered manually
via `workflow_dispatch`. The workflow validates the fetched JSON before
committing; if validation fails, nothing is committed.

Files can be refreshed locally with:

```sh
bash scripts/fetch-data.sh
```

## License & attribution

The data is from the City of Zurich, licensed CC0 (<https://creativecommons.org/publicdomain/zero/1.0/>).
It is reproduced here unchanged so it can be served as static files.
This repository is **not** affiliated with or endorsed by the City of Zurich.
