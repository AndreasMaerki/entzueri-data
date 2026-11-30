#!/usr/bin/env python3
"""Fetch the collection-calendar CSVs and store them as JSON.

For the current and next year, each stream is downloaded from
data.stadt-zuerich.ch and written to data/calendars/<stream>_<year>.json.

The CSVs are NOT re-exported — only normalized: header dropped, BOM stripped,
rows validated and kept in file order.

The current year is required (any failure fails the run). The next year is
skipped loudly with a warning if it is not published yet — that is normal.
"""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://data.stadt-zuerich.ch/dataset"
OUTDIR = Path(__file__).resolve().parent.parent / "data" / "calendars"

# stream name (as in the app) -> (CKAN dataset id, filename base, schema kind)
STREAMS = {
    "paper": ("entsorgungskalender_papier", "entsorgungskalender_papier", "district"),
    "bio": ("entsorgungskalender_bioabfall", "entsorgungskalender_bioabfall", "district"),
    "cardboard": ("entsorgungskalender_karton", "entsorgungskalender_karton", "district"),
    "waste": ("entsorgungskalender_kehricht", "entsorgungskalender_kehricht", "district"),
    "specialWaste": ("entsorgungskalender_sonderabfall", "entsorgungskalender_sonderabfall", "facility"),
    "mobileRecyclingYard": ("entsorgungskalender_mobiler_recyclinghof", "mobiler_recyclinghof", "facility"),
}

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def http_get(url: str) -> str | None:
    """Download a CSV via curl (same path as the WFS fetch, same proxy/trust
    behaviour). Returns the decoded text, or None when the file is absent (404)."""
    with tempfile.NamedTemporaryFile(prefix="calendar-", suffix=".csv", delete=False) as tmp:
        tmp_name = tmp.name
    try:
        proc = subprocess.run(
            ["curl", "--silent", "--show-error", "--location",
             "--user-agent", "entzueri-data", "--max-time", "120",
             url, "-o", tmp_name, "-w", "%{http_code}"],
            capture_output=True, text=True,
        )
        code = proc.stdout.strip()
        if proc.returncode != 0 and not code:
            raise RuntimeError(f"curl failed (exit {proc.returncode}): {proc.stderr.strip()}")
        if code == "404":
            return None
        if code != "200":
            raise RuntimeError(f"HTTP {code}")
        return Path(tmp_name).read_text(encoding="utf-8-sig")
    finally:
        try:
            Path(tmp_name).unlink()
        except OSError:
            pass


def parse_calendar(text: str, kind: str, stream: str, year: int) -> dict:
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return {"stream": stream, "kind": kind, "year": year, "rows": []}
    # Drop the header row.
    records = rows[1:]
    out_rows = []
    for record in records:
        if not record:
            continue
        fields = [field.strip() for field in record]
        if kind == "district":
            if len(fields) < 2:
                continue
            plz, date_str = fields[0], fields[-1]
            row = {"plz": plz, "date": date_str}
        else:
            if len(fields) < 3:
                continue
            plz, station, date_str = fields[0], fields[1], fields[-1]
            row = {"plz": plz, "station": station, "date": date_str}
        if not DATE_RE.match(date_str):
            continue
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            continue
        out_rows.append(row)
    return {"stream": stream, "kind": kind, "year": year, "rows": out_rows}


def main() -> int:
    current_year = datetime.now(timezone.utc).year
    OUTDIR.mkdir(parents=True, exist_ok=True)

    failed = False
    for year in (current_year, current_year + 1):
        required = year == current_year
        for stream, (dataset, resource, kind) in STREAMS.items():
            url = f"{BASE}/{dataset}/download/{resource}_{year}.csv"
            print(f"Fetching {stream} {year} ...")
            try:
                text = http_get(url)
            except Exception as e:
                if required:
                    print(f"  FAILED: {url} ({e})")
                    failed = True
                else:
                    print(f"  skipped (not published for {year} yet): {url} ({e})")
                continue

            if text is None:
                if required:
                    print(f"  FAILED (missing): {url}")
                    failed = True
                else:
                    print(f"  skipped (not published for {year} yet): {url}")
                continue

            calendar = parse_calendar(text, kind, stream, year)
            if not calendar["rows"]:
                if required:
                    print(f"  FAILED (no valid rows): {url}")
                    failed = True
                else:
                    print(f"  skipped (no valid rows for {year}): {url}")
                continue
            out_path = OUTDIR / f"{stream}_{year}.json"
            out_path.write_text(json.dumps(calendar, ensure_ascii=False, indent=2) + "\n")
            print(f"  -> {out_path.relative_to(OUTDIR.parents[1])} ({len(calendar['rows'])} rows)")

    if failed:
        print("Calendar fetch failed for required current-year data.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
