#!/usr/bin/env bash
# Fetch the three Zurich open-data layers into data/*.geojson.
# Run locally or in CI (see .github/workflows/update-data.yml).
set -euo pipefail

BASE="https://www.ogd.stadt-zuerich.ch/wfs/geoportal"

fetch() {
  local layer="$1" typename="$2" out="$3"
  echo "Fetching $layer ..."
  curl -fsSL --retry 3 --retry-delay 5 --max-time 120 \
    "$BASE/$layer?service=WFS&version=1.1.0&request=GetFeature&outputFormat=GeoJSON&typename=$typename" \
    -o "$out"
  # Fail loudly on a truncated/HTML error page instead of committing garbage.
  jq -e '.type == "FeatureCollection" and (.features | length > 0)' "$out" > /dev/null
  echo "  -> $out ($(jq '.features | length' "$out") features)"
}

cd "$(dirname "$0")/.."
mkdir -p data
fetch "Sammelstelle" "poi_sammelstelle_view" "data/recycling-stations.geojson"
fetch "Recyclinghof" "poi_recyclinghof_view" "data/recycling-yards.geojson"
fetch "Cargo__und_E_Tram" "poi_cargoetram_view" "data/cargo-e-trams.geojson"

echo "Building calendar JSON ..."
python3 scripts/build-calendars.py
