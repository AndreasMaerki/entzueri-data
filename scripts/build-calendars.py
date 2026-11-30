#!/usr/bin/env python3
"""Fetch the collection-calendar CSVs and store them as JSON.

For the current and next year, each stream is downloaded from
data.stadt-zuerich.ch and written to data/calendars/<stream>_<year>.json.

The CSVs are NOT re-exported — only normalized: header dropped, BOM stripped,
rows validated and kept in file order.

Failure policy:
  * The current year is required: any problem fails the run (exit 1) and
    NOTHING is written, so the committed data is never partially updated.
  * The next year is optional: a problem is reported as a warning and the
    existing file (if any) is kept.
  * A download is rejected (never overwrites) if curl reports any error,
    if the header does not match the expected schema, if too many rows are
    invalid, or if it has far fewer rows than the file it would replace.
"""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys
import tempfile
import time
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
PLZ_RE = re.compile(r"^\d{4}$")

ATTEMPTS = 3
RETRY_DELAY_S = 5
MAX_INVALID_FRACTION = 0.02  # reject if more than 2% of data rows are invalid
MIN_ROWS_VS_EXISTING = 0.5   # reject if new file has < 50% of the old row count


class CalendarError(Exception):
    """A download or payload that must not replace existing data."""


def http_get_once(url: str) -> str | None:
    """Download a CSV via curl. Returns decoded text, or None on 404.

    Any non-zero curl exit is an error even if an HTTP status was printed:
    curl still reports 200 for a transfer that was cut off midway."""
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
        if proc.returncode != 0:
            raise CalendarError(f"curl failed (exit {proc.returncode}, HTTP {code or '?'}): {proc.stderr.strip()}")
        if code == "404":
            return None
        if code != "200":
            raise CalendarError(f"HTTP {code}")
        try:
            return Path(tmp_name).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as e:
            raise CalendarError(f"response is not valid UTF-8: {e}")
    finally:
        try:
            Path(tmp_name).unlink()
        except OSError:
            pass


def http_get(url: str) -> str | None:
    """http_get_once with retries for transient errors (404 is not retried)."""
    last: CalendarError | None = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return http_get_once(url)
        except CalendarError as e:
            last = e
            if attempt < ATTEMPTS:
                print(f"  attempt {attempt} failed ({e}); retrying in {RETRY_DELAY_S}s")
                time.sleep(RETRY_DELAY_S)
    assert last is not None
    raise last


def write_atomic(out_path: Path, calendar: dict) -> None:
    """Write a JSON file via a temp file + reload-validation, so a crash or a
    bad payload can never leave a truncated file behind."""
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            delete=False,
            dir=out_path.parent,
            prefix=out_path.name + ".",
            suffix=".tmp",
        ) as tmp:
            tmp_name = tmp.name
            json.dump(calendar, tmp, ensure_ascii=False, indent=2)
            tmp.write("\n")
        reloaded = json.loads(Path(tmp_name).read_text(encoding="utf-8"))
        if reloaded != calendar:
            raise ValueError("calendar payload failed reload-validation")
        Path(tmp_name).chmod(0o644)
        Path(tmp_name).replace(out_path)
    finally:
        if tmp_name is not None:
            try:
                Path(tmp_name).unlink()
            except OSError:
                pass


def parse_calendar(text: str, kind: str, stream: str, year: int) -> dict:
    """Parse and validate a CSV. Raises CalendarError on any doubt."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise CalendarError("empty file")
    # Sanity check the header row against the expected schema, so an error
    # page or a format-shifted download is rejected rather than parsed into
    # garbage rows.
    header = [field.strip().lower().replace("_", "").replace(" ", "") for field in rows[0]]
    expected = ["plz", "abholdatum"] if kind == "district" else ["plz", "station", "abholdatum"]
    if header != expected:
        raise CalendarError(f"unexpected header {rows[0]!r}, expected {expected!r}")

    out_rows = []
    invalid: list[tuple[int, str]] = []
    data_rows = 0
    for lineno, record in enumerate(rows[1:], start=2):
        if not record or all(not f.strip() for f in record):
            continue  # blank line
        data_rows += 1
        fields = [field.strip() for field in record]
        want = 2 if kind == "district" else 3
        if len(fields) != want:
            invalid.append((lineno, f"expected {want} columns, got {len(fields)}"))
            continue
        plz, date_str = fields[0], fields[-1]
        if not PLZ_RE.match(plz):
            invalid.append((lineno, f"bad PLZ {plz!r}"))
            continue
        if kind == "facility" and not fields[1]:
            invalid.append((lineno, "empty station"))
            continue
        if not DATE_RE.match(date_str):
            invalid.append((lineno, f"bad date {date_str!r}"))
            continue
        try:
            parsed = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            invalid.append((lineno, f"impossible date {date_str!r}"))
            continue
        if parsed.year != year:
            invalid.append((lineno, f"date {date_str} not in {year}"))
            continue
        row = {"plz": plz, "date": date_str}
        if kind == "facility":
            row = {"plz": plz, "station": fields[1], "date": date_str}
        out_rows.append(row)

    if invalid:
        print(f"  warning: dropped {len(invalid)} of {data_rows} rows, e.g. line {invalid[0][0]}: {invalid[0][1]}")
    if not out_rows:
        raise CalendarError("no valid rows")
    if len(invalid) > MAX_INVALID_FRACTION * data_rows:
        raise CalendarError(
            f"too many invalid rows ({len(invalid)} of {data_rows}); format may have changed")
    return {"stream": stream, "kind": kind, "year": year, "rows": out_rows}


def check_not_shrunk(out_path: Path, calendar: dict) -> None:
    """Refuse to replace an existing file with a drastically smaller one."""
    if not out_path.exists():
        return
    try:
        old_rows = len(json.loads(out_path.read_text(encoding="utf-8")).get("rows", []))
    except (OSError, ValueError):
        return  # existing file is unreadable; replacing it is an improvement
    new_rows = len(calendar["rows"])
    if old_rows and new_rows < MIN_ROWS_VS_EXISTING * old_rows:
        raise CalendarError(
            f"suspicious shrink: {new_rows} rows vs {old_rows} in existing {out_path.name}")


def main() -> int:
    current_year = datetime.now(timezone.utc).year
    OUTDIR.mkdir(parents=True, exist_ok=True)

    failed = False
    pending: list[tuple[Path, dict]] = []  # written only if nothing required failed
    for year in (current_year, current_year + 1):
        required = year == current_year
        for stream, (dataset, resource, kind) in STREAMS.items():
            url = f"{BASE}/{dataset}/download/{resource}_{year}.csv"
            print(f"Fetching {stream} {year} ...")
            out_path = OUTDIR / f"{stream}_{year}.json"
            try:
                text = http_get(url)
                if text is None:
                    raise CalendarError("not found (404)")
                calendar = parse_calendar(text, kind, stream, year)
                check_not_shrunk(out_path, calendar)
            except CalendarError as e:
                if required:
                    print(f"  FAILED: {url} ({e})")
                    failed = True
                else:
                    print(f"  skipped (keeping existing file, if any) for {year}: {url} ({e})")
                continue
            pending.append((out_path, calendar))
            print(f"  ok ({len(calendar['rows'])} rows)")

    if failed:
        print("Calendar fetch failed for required current-year data; nothing written.", file=sys.stderr)
        return 1

    for out_path, calendar in pending:
        write_atomic(out_path, calendar)
        print(f"  -> {out_path.relative_to(OUTDIR.parents[1])} ({len(calendar['rows'])} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
