#!/usr/bin/env python3
"""
weather_format.py

Reads weather CSV files, extracts the 9 valid variables, and appends only
new (strictly newer) rows to weather.txt. Designed to be launched by gui.py.

Configuration is read from config.json located next to this script (same
folder as gui.py). The weather directory comes from
config["log_dirs"]["weather"] and the output is <weather_dir>/weather.txt.

Supports a weekly loop (default) or a single pass with --run-once.
"""

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

# --- Constants ---
VALID_VAR_NAMES = [
    'TAAVG1M', 'WDAVG2M', 'WDMIN2M', 'WDMAX2M',
    'WSAVG2M', 'WSMIN2M', 'WSMAX2M', 'GIRRAVG1M', 'SDUR1D'
]

HEADER = "\t".join(["datetime"] + VALID_VAR_NAMES)

CSV_DATETIME_FMT = "%m/%d/%y %I:%M:%S %p"
OUT_DATETIME_FMT = "%Y/%m/%d %H:%M"


def find_config(script_dir: Path) -> Path:
    """Locate config.json starting from script_dir and walking up a few levels."""
    current = script_dir.resolve()
    for _ in range(5):
        candidate = current / "config.json"
        if candidate.is_file():
            return candidate
        if current.parent == current:
            break
        current = current.parent
    return script_dir / "config.json"  # fallback; main() will error if missing


def load_config(config_path: Path) -> dict:
    with config_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def parse_csv_datetime(dt_str: str) -> datetime:
    """Parse CSV datetime string (e.g. 12/31/20 11:59:59 PM) and floor to minute."""
    dt = datetime.strptime(dt_str.strip(), CSV_DATETIME_FMT)
    return dt.replace(second=0, microsecond=0)


def read_existing_max_datetime(output_file: Path):
    """Return the max datetime already present in weather.txt, or None."""
    if not output_file.is_file():
        return None
    max_dt = None
    with output_file.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("datetime"):
                continue
            parts = line.split("\t")
            if len(parts) < 1:
                continue
            try:
                dt = datetime.strptime(parts[0], OUT_DATETIME_FMT)
                if max_dt is None or dt > max_dt:
                    max_dt = dt
            except ValueError:
                continue
    return max_dt


def process_csv_file(csv_path: Path, after_dt):
    """Process a single CSV file; return list of (datetime, row_line) for new rows."""
    new_rows = []
    with csv_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.reader(f)
        line_idx = 0
        for row in reader:
            line_idx += 1
            if line_idx <= 2:
                continue  # skip metadata + header rows
            if not row or all(cell.strip() == "" for cell in row):
                continue
            if len(row) < 3:
                continue

            # Col 0 = datetime, col 1 = status
            datetime_str = row[0].strip()
            try:
                dt = parse_csv_datetime(datetime_str)
            except ValueError:
                continue

            # Dedup: only rows strictly newer than existing max
            if after_dt is not None and dt <= after_dt:
                continue

            # Cols 2+ = alternating var_name / value pairs
            values = {}
            i = 2
            while i + 1 < len(row):
                name = row[i].strip()
                val = row[i + 1].strip()
                values[name] = val
                i += 2

            # Keep only the 9 valid variables; '/' and missing -> blank
            row_values = []
            for vn in VALID_VAR_NAMES:
                v = values.get(vn, "")
                if v is None or v == "/":
                    row_values.append("")
                else:
                    row_values.append(v)

            out_dt_str = dt.strftime(OUT_DATETIME_FMT)
            row_line = "\t".join([out_dt_str] + row_values)
            new_rows.append((dt, row_line))

    return new_rows


def ensure_header(output_file: Path):
    """Write header if file is missing or empty."""
    if not output_file.is_file() or output_file.stat().st_size == 0:
        with output_file.open("w", encoding="utf-8") as f:
            f.write(HEADER + "\n")


def convert_weather_files(weather_dir: Path, output_file: Path, after_dt):
    """Process all CSVs in weather_dir and append new rows to output_file."""
    csv_files = sorted(weather_dir.glob("*.csv"))
    all_new_rows = []

    for csv_path in csv_files:
        print(f"Processing: {csv_path.name}")
        try:
            rows = process_csv_file(csv_path, after_dt)
            all_new_rows.extend(rows)
        except Exception as exc:
            print(f"  ERROR processing {csv_path.name}: {exc}")

    if not all_new_rows:
        print("No new weather rows to append.")
        return 0

    # Sort by datetime before appending
    all_new_rows.sort(key=lambda x: x[0])

    ensure_header(output_file)

    with output_file.open("a", encoding="utf-8") as f:
        for _, row_line in all_new_rows:
            f.write(row_line + "\n")

    print(f"Appended {len(all_new_rows)} new row(s) to {output_file}")
    return len(all_new_rows)


def main():
    parser = argparse.ArgumentParser(
        description="Format weather CSVs into weather.txt (incremental append)"
    )
    parser.add_argument(
        "--config", type=Path, default=None,
        help="Path to config.json (default: next to this script)"
    )
    parser.add_argument(
        "--weather-dir", type=Path, default=None,
        help="Override weather CSV directory (for testing)"
    )
    parser.add_argument(
        "--output", type=Path, default=None,
        help="Override output weather.txt path (for testing)"
    )
    parser.add_argument(
        "--run-once", action="store_true",
        help="Run a single pass and exit (no weekly loop)"
    )
    parser.add_argument(
        "--interval", type=int, default=604800,
        help="Loop interval in seconds (default: 604800 = 1 week)"
    )
    args = parser.parse_args()

    # --- Resolve config ---
    script_dir = Path(__file__).resolve().parent
    config_path = args.config if args.config else find_config(script_dir)

    if not config_path.is_file():
        print(f"ERROR: config.json not found at {config_path}", file=sys.stderr)
        sys.exit(1)

    config = load_config(config_path)

    # --- Resolve directories ---
    log_dirs = config.get("log_dirs", {}) or {}
    default_weather = log_dirs.get("weather", "")

    weather_dir = args.weather_dir if args.weather_dir else Path(default_weather)
    output_file = args.output if args.output else (weather_dir / "weather.txt")

    weather_dir.mkdir(parents=True, exist_ok=True)

    print(f"Config: {config_path}")
    print(f"Weather directory: {weather_dir}")
    print(f"Output file: {output_file}")

    # --- Main loop ---
    while True:
        after_dt = read_existing_max_datetime(output_file)
        if after_dt is None:
            print("No existing weather.txt found (or empty); will append all rows.")
        else:
            print(f"Existing max datetime: {after_dt.strftime(OUT_DATETIME_FMT)}")

        convert_weather_files(weather_dir, output_file, after_dt)

        if args.run_once:
            break

        print(f"Sleeping {args.interval} seconds before next pass...")
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
