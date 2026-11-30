#!/usr/bin/env bash
# Fetch the three Zurich open-data layers into data/*.geojson, then build the
# calendar JSON. Run locally or in CI (see .github/workflows/update-data.yml).
#
# All-or-nothing: every layer is downloaded and validated into a staging
# directory first; the live files are only replaced once ALL layers passed.
set -euo pipefail

BASE="https://www.ogd.stadt-zuerich.ch/wfs/geoportal"
MIN_RATIO_PCT=50 # reject a layer with < 50% of the existing feature count

for cmd in curl jq python3; do
  command -v "$cmd" > /dev/null || { echo "ERROR: required tool '$cmd' not found" >&2; exit 1; }
done

cd "$(dirname "$0")/.."
mkdir -p data

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/entzueri-stage.XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT

fetch() {
  local layer="$1" typename="$2" out="$3"
  local tmp="$STAGE/$(basename "$out")"
  echo "Fetching $layer ..."
  if ! curl -fsSL --retry 3 --retry-delay 5 --max-time 120 \
    "$BASE/$layer?service=WFS&version=1.1.0&request=GetFeature&outputFormat=GeoJSON&typename=$typename" \
    -o "$tmp"; then
    echo "ERROR: fetch failed for $layer" >&2
    return 1
  fi
  # Fail loudly on a truncated/HTML error page instead of committing garbage.
  if ! jq -e '.type == "FeatureCollection" and (.features | length > 0)' "$tmp" > /dev/null 2>&1; then
    echo "ERROR: invalid payload for $layer (not a non-empty FeatureCollection)" >&2
    return 1
  fi
  # Refuse a drastic shrink compared with the data we already have.
  local new old=0
  new="$(jq '.features | length' "$tmp")"
  if [ -f "$out" ]; then
    old="$(jq '.features | length' "$out" 2> /dev/null || echo 0)"
  fi
  if [ "$old" -gt 0 ] && [ $((new * 100)) -lt $((old * MIN_RATIO_PCT)) ]; then
    echo "ERROR: $layer shrank suspiciously ($new features vs $old existing)" >&2
    return 1
  fi
  echo "  ok ($new features)"
}

fetch "Sammelstelle" "poi_sammelstelle_view" "data/recycling-stations.geojson"
fetch "Recyclinghof" "poi_recyclinghof_view" "data/recycling-yards.geojson"
fetch "Cargo__und_E_Tram" "poi_cargoetram_view" "data/cargo-e-trams.geojson"

# Calendars: exits non-zero (writing nothing) if required data is bad.
# Run before promoting the GeoJSON so a calendar failure leaves nothing mixed
# from the GeoJSON side.
echo "Building calendar JSON ..."
python3 scripts/build-calendars.py

# Everything validated: promote staged GeoJSON (same filesystem is not
# guaranteed for $STAGE, so copy to a temp name in data/ then atomic mv).
for f in "$STAGE"/*.geojson; do
  dest="data/$(basename "$f")"
  cp "$f" "$dest.tmp"
  mv "$dest.tmp" "$dest"
  chmod 644 "$dest"
  echo "  -> $dest"
done
