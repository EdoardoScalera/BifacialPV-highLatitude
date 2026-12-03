#!/usr/bin/env python3
"""
Standalone FMI (Finnish Meteorological Institute) open data retrieval.

Downloads point observation time series from the FMI open data WFS API and
writes them to a text file. Can be run once (default) or as a background
polling loop that writes at the marked minutes (:13, :29, :43, :58).

Usage:
    python weather_fmi.py                              # single retrieval, last 15 min
    python weather_fmi.py --start '2026-11-25T00:00:00Z' --end '2026-11-26T00:00:00Z'  # custom date range
    python weather_fmi.py --list-vars                  # list available variables
    python weather_fmi.py --station 101004             # use a different station
    python weather_fmi.py --loop                       # run background polling loop
    python weather_fmi.py --loop --dashboard C:/path/to/dashboard_values.json
"""

import argparse
import json
import os
import sys
import datetime as dt
import threading

try:
    import requests
except ImportError:
    requests = None

import xml.etree.ElementTree as ET


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BASE_URL = 'http://opendata.fmi.fi/wfs'
DATEFORMAT = '%Y-%m-%dT%H:%M:%SZ'
STATION_ID = '100968' # Vantaa airport  #'101004' # Helsinki Kumpula
OUTPUT_DIR = 'Weather'
OUTPUT_FILE = os.path.join(OUTPUT_DIR, 'weather_fmi.txt')

# Stored queries — radiation and weather are separate WFS calls
STORED_QUERIES = {
    'radiation': 'fmi::observations::radiation::timevaluepair',
    'weather':   'fmi::observations::weather::timevaluepair',
}

# Parameters to request — confirmed from FMI API at station 101004
# Short names are used in the WFS 'parameters' query; the API response XML
# contains the full obs-obs-1-1-* names which become column headers.
# (run with --list-vars to re-discover all available names)
PARAMETERS = {
    'radiation': 'GLOB_1MIN,REFL_1MIN',
    'weather':   't2m,ws_10min,wd_10min',
    'snow':      'snow_aws',
}

# XML namespaces
WML_NS = '{http://www.opengis.net/waterml/2.0}'
GML_ID_ATTR = '{http://www.opengis.net/gml/3.2}id'

# Marked minutes for data collection (every 15 min, matching upload schedule)
MARKED_MINUTES = (13, 29, 43, 58)

# Output column name renames (FMI obs-obs-1-1-* name -> short name)
VARNAME_RENAMES = {
    'obs-obs-1-1-GLOB_1MIN': 'ghi',
    'obs-obs-1-1-REFL_1MIN': 'rhi',
    'obs-obs-1-1-t2m': 'Tamb',
    'obs-obs-1-1-ws_10min': 'windSpeed',
    'obs-obs-1-1-wd_10min': 'windDir',
    'obs-obs-1-1-snow_aws': 'snowDepth',
}

# Dashboard section key -> list of (dashboard_key, output_column_name)
# Maps output columns to dashboard_values.json weather section keys.
DASHBOARD_WEATHER_MAP = {
    'ghi':     'GHI',
    'rhi':     'RHI',
    'Tamb':    'AirTemp',
    'windSpeed':  'WindSpeed',
    'windDir':   'WindDirection',
    'snowDepth': 'SnowDepth',
}


def rename_varnames(names):
    """Rename FMI obs-obs-1-1-* names to short output names where mapped."""
    return [VARNAME_RENAMES.get(n, n) for n in names]


# ---------------------------------------------------------------------------
# XML helpers
# ---------------------------------------------------------------------------
def parse_varnames(series_elements):
    """Extract FMI parameter names (gml:id) from MeasurementTimeseries elements."""
    names = []
    for series in series_elements:
        name = series.attrib.get(GML_ID_ATTR)
        if name:
            names.append(name)
    return names


def parse_timeseries(series):
    """Extract (time, value) pairs from a MeasurementTimeseries element."""
    pairs = []
    for point in series.iter(tag=WML_NS + 'point'):
        tvp = point.find(WML_NS + 'MeasurementTVP')
        if tvp is None:
            continue
        t = tvp.find(WML_NS + 'time')
        v = tvp.find(WML_NS + 'value')
        if t is not None and v is not None:
            pairs.append((t.text, v.text))
    return pairs


# ---------------------------------------------------------------------------
# FMI API fetch
# ---------------------------------------------------------------------------
def fetch_fmi_data(station, obs_type, firstdate, lastdate, parameters=None, max_retries=3):
    """
    Download point observation time series from FMI open data WFS API.

    Retries up to max_retries times on failure. Failures are silent (no logging).
    If all attempts fail, returns ([], []).

    Returns (header_row, data_rows) where:
      - header_row : list of parameter name strings
      - data_rows  : list of tuples (datetime_str, value1, value2, ...)
    """
    queryparams = {
        'request': 'getFeature',
        'storedquery_id': f'fmi::observations::{obs_type}::timevaluepair',
        'fmisid': station,
        'starttime': firstdate,
        'endtime': lastdate,
    }
    if parameters:
        queryparams['parameters'] = parameters

    for attempt in range(max_retries):
        try:
            req = requests.get(BASE_URL, params=queryparams, timeout=30)
        except requests.RequestException:
            if attempt == max_retries - 1:
                return [], []
            continue

        if req.status_code != 200:
            if attempt == max_retries - 1:
                return [], []
            continue

        try:
            root = ET.fromstring(req.content)
            series_list = list(root.iter(tag=WML_NS + 'MeasurementTimeseries'))
            if not series_list:
                if attempt == max_retries - 1:
                    return [], []
                continue

            hdrrow = parse_varnames(series_list)
            columns = [parse_timeseries(s) for s in series_list]

            if not columns or not columns[0]:
                if attempt == max_retries - 1:
                    return hdrrow, []
                continue

            # Transpose: align by row index (all series share same timestamps)
            n_rows = len(columns[0])
            data_rows = []
            for i in range(n_rows):
                dt_str = columns[0][i][0]          # datetime from first column
                vals = [col[i][1] for col in columns]  # values from each column
                data_rows.append((dt_str, *vals))

            return hdrrow, data_rows

        except Exception:
            if attempt == max_retries - 1:
                return [], []
            continue

    return [], []


def diagnose_refl(station=STATION_ID):
    """
    Diagnostic: dump the raw FMI response for REFL_1MIN (rhi) so you can
    see whether the NaN values come from the API itself or from parsing.

    Prints the HTTP status, a snippet of the raw XML, and every parsed
    (time, value) pair for REFL_1MIN.
    """
    import textwrap

    now = dt.datetime.now(dt.UTC)
    endtime = now.strftime(DATEFORMAT)
    starttime = (now - dt.timedelta(hours=6)).strftime(DATEFORMAT)

    queryparams = {
        'request': 'getFeature',
        'storedquery_id': 'fmi::observations::radiation::timevaluepair',
        'fmisid': station,
        'starttime': starttime,
        'endtime': endtime,
        'parameters': 'REFL_1MIN',
    }

    print(f"=== DIAGNOSTIC: REFL_1MIN (rhi) at station {station} ===")
    print(f"Requesting {starttime} -> {endtime}")
    print(f"URL params: {queryparams}\n")

    try:
        req = requests.get(BASE_URL, params=queryparams, timeout=30)
    except requests.RequestException as e:
        print(f"Request failed: {e}")
        return

    print(f"HTTP status: {req.status_code}")
    print(f"Content type: {req.headers.get('content-type')}")
    print(f"Response length: {len(req.content)} bytes\n")

    # Show a snippet of the raw XML so you can inspect it directly
    raw_text = req.text
    print("--- raw XML snippet (first 1500 chars) ---")
    print(textwrap.shorten(raw_text, width=1500, placeholder=" ..."))
    print("------------------------------------------\n")

    try:
        root = ET.fromstring(req.content)
        series_list = list(root.iter(tag=WML_NS + 'MeasurementTimeseries'))
        print(f"MeasurementTimeseries elements found: {len(series_list)}")

        if not series_list:
            print("No MeasurementTimeseries elements in response.\n")
            return

        hdrrow = parse_varnames(series_list)
        print(f"Parameter names: {hdrrow}\n")

        columns = [parse_timeseries(s) for s in series_list]
        for series, col in zip(series_list, columns):
            name = series.attrib.get(GML_ID_ATTR, '?')
            print(f"--- {name}: {len(col)} points ---")
            if not col:
                print("  (no time/value pairs parsed)")
            for t, v in col[:20]:
                print(f"  {t}  ->  {v!r}")
            if len(col) > 20:
                print(f"  ... ({len(col) - 20} more points)")

    except Exception as e:
        print(f"XML parse error: {e}")

    print()


def list_variables(station=STATION_ID):
    """Query FMI API without parameters to list all available variable names."""
    print(f"Querying FMI for station {station} to list available variables...\n")
    for obs_type, sq in STORED_QUERIES.items():
        queryparams = {
            'request': 'getFeature',
            'storedquery_id': sq,
            'fmisid': station,
            'starttime': '2026-11-25T00:00:00Z',
            'endtime': '2026-11-25T01:00:00Z',
        }
        try:
            req = requests.get(BASE_URL, params=queryparams, timeout=30)
        except requests.RequestException as e:
            print(f"[{obs_type}] Request failed: {e}")
            continue

        if req.status_code != 200:
            print(f"[{obs_type}] HTTP {req.status_code}")
            continue

        try:
            root = ET.fromstring(req.content)
            series_list = list(root.iter(tag=WML_NS + 'MeasurementTimeseries'))
            names = parse_varnames(series_list)
            print(f"=== {obs_type} ({len(names)} variables) ===")
            for name in names:
                print(f"  {name}")
        except Exception as e:
            print(f"[{obs_type}] Parse error: {e}")
        print()


def update_dashboard_values(dashboard_path, section_name, section_values, lock_timeout=15):
    """
    Update dashboard_values.json with a named section, mirroring the
    PowerShell Update-DashboardValues function in pv_logger.ps1.

    - Acquires an exclusive file lock via a .lock sidecar file (retries up to
      lock_timeout seconds).
    - Reads existing JSON (or starts from an empty object).
    - Updates/creates the named section with the provided key/value pairs.
    - Adds/overrides 'ts_local' timestamp.
    - Writes atomically via temp file + os.replace().
    - Releases the lock.
    """
    import time as _time
    import msvcrt

    lock_path = dashboard_path + '.lock'
    stopwatch = dt.datetime.now()
    lock_stream = None

    try:
        while True:
            try:
                # OpenOrCreate, ReadWrite, None (no sharing) = exclusive lock
                lock_stream = open(lock_path, 'a+b')
                msvcrt.locking(lock_stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if lock_stream is not None:
                    try:
                        lock_stream.close()
                    except Exception:
                        pass
                    lock_stream = None

                if (dt.datetime.now() - stopwatch).total_seconds() >= lock_timeout:
                    raise TimeoutError(
                        f"Timeout waiting for dashboard file lock: {lock_path}"
                    )
                _time.sleep(0.2)

        dashboard = None
        if os.path.isfile(dashboard_path):
            raw = ''
            with open(dashboard_path, 'r', encoding='utf-8') as f:
                raw = f.read()
            if raw.strip():
                dashboard = json.loads(raw)

        if dashboard is None:
            dashboard = {}

        if section_name not in dashboard or not isinstance(dashboard[section_name], dict):
            dashboard[section_name] = {}

        section = dashboard[section_name]
        for key, val in section_values.items():
            section[key] = val

        dashboard['ts_local'] = dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        json_text = json.dumps(dashboard, indent=2)
        temp_path = f'{dashboard_path}.{os.getpid()}.tmp'
        with open(temp_path, 'w', encoding='utf-8') as f:
            f.write(json_text)

        if os.path.isfile(dashboard_path):
            os.remove(dashboard_path)
        os.replace(temp_path, dashboard_path)

    finally:
        if lock_stream is not None:
            try:
                msvcrt.locking(lock_stream.fileno(), msvcrt.LK_UNLCK, 1)
                lock_stream.close()
            except Exception:
                pass
        try:
            if os.path.isfile(lock_path):
                os.remove(lock_path)
        except OSError:
            pass


def fmi_datetime_to_file_str(dt_str):
    """Convert FMI datetime '2026-11-25T23:59:00Z' -> '2026/11/25 23:59' (no seconds)."""
    # dt_str example: '2026-11-25T23:59:00Z'
    date_part, time_part = dt_str.rstrip('Z').split('T')
    y, m, d = date_part.split('-')
    hh, mm, _ = time_part.split(':')
    return f'{y}/{m}/{d} {hh}:{mm}'


def fmi_datetime_to_dashboard_str(dt_str):
    """Convert FMI datetime '2026-11-25T23:59:00Z' -> '2026-11-25 23:59:00'."""
    s = dt_str.rstrip('Z')
    if 'T' in s:
        s = s.replace('T', ' ', 1)
    return s


def dashboard_value(val):
    """Coerce a raw FMI value to a dashboard-friendly number.

    Missing / invalid values ('Na', None, '', 'nan') become 0 so the UI,
    which primes dashboard_values.json with numeric zeros, never shows a
    stale string. Numeric strings are returned as int when whole-valued
    (to match the default 0 style) and as float otherwise.
    """
    if val is None:
        return 0
    s = str(val).strip()
    if s == '' or s == 'Na' or s.lower() == 'nan':
        return 0
    try:
        f = float(s)
    except (ValueError, TypeError):
        return 0
    if f.is_integer():
        return int(f)
    return f


def state_file_for_output(outfile):
    """Return the persisted state file path in the Dashboard folder.

    Resolved relative to this script's location so it works no matter
    what the current working directory is (e.g. when launched from
    path/DATA/Scripts/FMI_api/ while Dashboard lives at path/DATA/).
    """
    script_dir = os.path.dirname(os.path.abspath(__file__))
    dashboard_dir = os.path.join(script_dir, '..', '..', 'Dashboard')
    return os.path.join(dashboard_dir, 'weather_fmi_state.json')


def load_last_state(state_path):
    """Load persisted last-measurement state (variable -> last value)."""
    try:
        if os.path.isfile(state_path):
            with open(state_path, 'r', encoding='utf-8') as f:
                return json.load(f)
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_last_state(state_path, state):
    """Persist last-measurement state across retrievals."""
    try:
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        with open(state_path, 'w', encoding='utf-8') as f:
            json.dump(state, f, indent=2)
    except OSError as e:
        print(f"[{dt.datetime.now(dt.UTC).isoformat()}] "
              f"Failed to persist weather state: {e}")


def parse_fmi_datetime(s):
    """Parse a datetime string to a UTC-aware datetime.

    Accepts common formats, e.g.:
        '2026-11-25T00:00:00Z'
        '2026-11-25T00:00:00'
        '2026-11-25 00:00:00'
        '2026-11-25 00:00'
    Missing timezone is treated as UTC.
    """
    if not s:
        return None
    s = s.strip()
    if ' ' in s and 'T' not in s:
        s = s.replace(' ', 'T')
    if not s.endswith('Z') and '+' not in s:
        s = s + 'Z'
    for fmt in ('%Y-%m-%dT%H:%M:%SZ', '%Y-%m-%dT%H:%M:%S',
                '%Y-%m-%dT%H:%MZ', '%Y-%m-%dT%H:%M'):
        try:
            return dt.datetime.strptime(s, fmt).replace(tzinfo=dt.UTC)
        except ValueError:
            continue
    raise ValueError(f"Could not parse datetime: {s}")


def write_output(all_hdr, all_data_rows, outfile, dashboard_path=None):
    """
    Write merged data to output file.
    Appends data rows without repeating the header if the file already
    exists and is non-empty; otherwise writes the header first.
    all_data_rows: list of tuples (datetime_str, val1, val2, ...)

    If dashboard_path is provided, the latest row is also pushed to
    dashboard_values.json 'weather' section.
    """
    os.makedirs(os.path.dirname(outfile), exist_ok=True)
    # Rename FMI obs-obs-1-1-* names to short output names for the header
    out_hdr = rename_varnames(all_hdr)

    file_exists = os.path.isfile(outfile) and os.path.getsize(outfile) > 0

    latest_row = None
    with open(outfile, 'a') as f:
        if not file_exists:
            f.write('datetime\t' + '\t'.join(out_hdr) + '\n')
        for row in all_data_rows:
            datetim = fmi_datetime_to_file_str(row[0])
            f.write(datetim)
            for val in row[1:]:
                f.write('\t' + str(val))
            f.write('\n')
            latest_row = row

    # Push latest row to dashboard_values.json
    if latest_row is not None and dashboard_path:
        dt_str = latest_row[0]
        vals = latest_row[1:]
        col_map = dict(zip(out_hdr, vals))

        section_values = {}
        for out_col, dash_key in DASHBOARD_WEATHER_MAP.items():
            if out_col in col_map:
                section_values[dash_key] = dashboard_value(col_map[out_col])

        section_values['source_ts_local'] = fmi_datetime_to_dashboard_str(dt_str)

        try:
            update_dashboard_values(dashboard_path, 'weather', section_values)
        except Exception as e:
            print(f"[{dt.datetime.now().isoformat()}] Dashboard update failed: {e}")


def merge_results(result1, result2):
    """
    Merge two (header, data_rows) results by matching datetime strings.
    Returns combined (header, data_rows).
    """
    hdr1, data1 = result1
    hdr2, data2 = result2

    if not hdr1 or not data1:
        return result2
    if not hdr2 or not data2:
        return result1

    # Build lookup from result2 by datetime string
    lookup2 = {row[0]: row[1:] for row in data2}

    merged_hdr = hdr1 + hdr2
    merged_data = []
    n_fill = len(hdr2)
    for row in data1:
        dt_str = row[0]
        vals1 = row[1:]
        vals2 = lookup2.get(dt_str, ['Na'] * n_fill)
        merged_data.append((dt_str,) + vals1 + tuple(vals2))

    return merged_hdr, merged_data


def forward_fill_merge(primary, secondary, seed_values=None):
    """
    Merge two (header, data_rows) results by forward-filling secondary values
    onto every primary row.

    primary:   (hdr1, data1) — fine-grained timestamps (e.g. every minute)
    secondary: (hdr2, data2) — coarse-grained timestamps (e.g. every 10 min)
    seed_values: optional list of last known secondary values aligned to hdr2,
        used to forward-fill before any secondary observation is available.

    For each primary row, the most recent secondary row with
    secondary_dt <= primary_dt is used. Before the first secondary observation,
    seed_values are used (falling back to 'Na' when never measured).

    Returns (hdr1 + hdr2, combined_data_rows).
    """
    hdr1, data1 = primary
    hdr2, data2 = secondary

    if not hdr1 or not data1:
        return secondary
    if not hdr2 or not data2:
        return primary

    merged_hdr = hdr1 + hdr2
    merged_data = []
    sec_idx = 0
    sec_len = len(data2)
    n_sec_vals = len(hdr2)
    current_sec_vals = list(seed_values) if seed_values is not None else ['Na'] * n_sec_vals

    for pri_row in data1:
        pri_dt = pri_row[0]
        # Advance secondary pointer while its timestamp is <= primary timestamp
        while sec_idx < sec_len and data2[sec_idx][0] <= pri_dt:
            current_sec_vals = list(data2[sec_idx][1:])
            sec_idx += 1
        merged_data.append((pri_row[0],) + tuple(pri_row[1:]) + tuple(current_sec_vals))

    return merged_hdr, merged_data


def get_last_15min_window(now):
    """
    Return (start, end) datetimes for the last completed 15-min slot
    at marked minutes :58, :13, :29, :43.
    """
    candidates = []
    for m in MARKED_MINUTES:
        if m <= now.minute:
            cand = now.replace(minute=m, second=0, microsecond=0)
        else:
            cand = (now - dt.timedelta(hours=1)).replace(minute=m, second=0, microsecond=0)
        candidates.append(cand)

    valid = [c for c in candidates if c <= now]
    if not valid:
        end = (now - dt.timedelta(hours=1)).replace(minute=58, second=0, microsecond=0)
    else:
        end = max(valid)
    start = end - dt.timedelta(minutes=15)
    return start, end


def split_date_range(start, end, chunk_days=1):
    """Split [start, end] into non-overlapping chunks of chunk_days days."""
    chunks = []
    current = start
    while current < end:
        next_chunk = current + dt.timedelta(days=chunk_days)
        if next_chunk > end:
            next_chunk = end
        chunks.append((current, next_chunk))
        current = next_chunk
    return chunks


def fetch_date_range(station, start_str, end_str, chunk_days=1):
    """
    Fetch data for a date range by splitting into smaller chunks to avoid
    FMI API rejecting overly broad time windows (HTTP 400).

    Returns merged (header_row, data_rows) where data_rows are sorted by
    datetime. Snow depth (daily value) is filled on every row of each chunk.
    """
    start = parse_fmi_datetime(start_str)
    end = parse_fmi_datetime(end_str)

    all_hdr = None
    all_data = []

    for chunk_start, chunk_end in split_date_range(start, end, chunk_days):
        c_start_str = chunk_start.strftime(DATEFORMAT)
        c_end_str = chunk_end.strftime(DATEFORMAT)

        chunk_hdr = []
        chunk_data = []

        # Fetch radiation and weather separately, then forward-fill weather
        # (10-min interval) onto every radiation row (1-min interval).
        rad_hdr, rad_data = fetch_fmi_data(
            station, 'radiation', c_start_str, c_end_str,
            parameters=PARAMETERS.get('radiation')
        )
        wea_hdr, wea_data = fetch_fmi_data(
            station, 'weather', c_start_str, c_end_str,
            parameters=PARAMETERS.get('weather')
        )
        if rad_hdr and rad_data:
            chunk_hdr, chunk_data = forward_fill_merge(
                (rad_hdr, rad_data), (wea_hdr, wea_data)
            )

        # Fetch snow depth separately (daily measurement — uses 'weather' stored
        # query since snow_aws is not available under a dedicated 'snow' query).
        snow_hdr, snow_data = fetch_fmi_data(
            station, 'weather', c_start_str, c_end_str,
            parameters=PARAMETERS.get('snow')
        )
        snow_depth_val = snow_data[0][1] if snow_hdr and snow_data else 'Na'

        if chunk_hdr and chunk_data:
            chunk_hdr = chunk_hdr + ['snowDepth']
            for i in range(len(chunk_data)):
                row = list(chunk_data[i])
                row.append(snow_depth_val)
                chunk_data[i] = tuple(row)

            if all_hdr is None:
                all_hdr = chunk_hdr
            all_data.extend(chunk_data)

    # Sort by datetime string (ISO 8601 sorts lexicographically = chronologically)
    all_data.sort(key=lambda r: r[0])
    return all_hdr, all_data


# ---------------------------------------------------------------------------
# Retriever class — background loop thread
# ---------------------------------------------------------------------------
class FMIRetriever:
    """Background retriever loop controlled by start()/stop().

    Polls every poll_interval seconds. When the current minute is a marked
    minute (:58, :13, :29, :43), it fetches the last 15-minute window from FMI
    and writes weather_fmi.txt. Stop is signaled via threading.Event.
    """

    def __init__(self, output_file=OUTPUT_FILE, station=STATION_ID,
                 poll_interval=20, dashboard_path=None):
        self.output_file = output_file
        self.station = station
        self.poll_interval = poll_interval
        self.dashboard_path = dashboard_path
        self._stop_event = threading.Event()
        self._thread = None
        self._running = False

    def start(self):
        if self._running:
            print("FMI retriever already running.")
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._running = True
        print("FMI retriever started.")

    def stop(self):
        if not self._running:
            print("FMI retriever not running.")
            return
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._running = False
        print("FMI retriever stopped.")

    @property
    def is_running(self):
        return self._running

    def _next_mark_after(self, marked_time):
        """
        Given a datetime that sits on a marked minute, return the following
        marked minute. Mirrors the PowerShell loop's
        '$nextRun = $nextRun.AddMinutes($IntervalMinutes)' step.
        """
        current_minute = marked_time.minute
        later = [m for m in MARKED_MINUTES if m > current_minute]
        if later:
            next_min = min(later)
            return marked_time.replace(minute=next_min, second=0, microsecond=0)
        # Wrap to first mark of next hour
        return (marked_time + dt.timedelta(hours=1)).replace(
            minute=min(MARKED_MINUTES), second=0, microsecond=0
        )

    def _fetch_once(self):
        """Single fetch+write cycle (the 'work' of each loop iteration).

        On an empty fetch cycle no new rows are written to the file, but the
        last known measurements are still pushed to dashboard_values.json so
        the dashboard is never left at primed zeros.
        """
        now = dt.datetime.now(dt.UTC)
        start, end = get_last_15min_window(now)
        start_str = start.strftime(DATEFORMAT)
        end_str = end.strftime(DATEFORMAT)

        print(f"[{now.isoformat()}] Fetching FMI data {start_str} -> {end_str}")

        state_path = state_file_for_output(self.output_file)
        state = load_last_state(state_path)

        merged_hdr = []
        merged_data = []

        # Fetch radiation and weather separately, then forward-fill weather
        # (10-min interval) onto every radiation row (1-min interval).
        rad_hdr, rad_data = fetch_fmi_data(
            self.station, 'radiation', start_str, end_str,
            parameters=PARAMETERS.get('radiation')
        )
        wea_hdr, wea_data = fetch_fmi_data(
            self.station, 'weather', start_str, end_str,
            parameters=PARAMETERS.get('weather')
        )
        if rad_hdr and rad_data:
            # Seed the 10-min weather columns with the last persisted values
            # so gaps are forward-filled instead of written as 'Na'.
            seed_values = [state.get(col, 'Na') for col in wea_hdr] if wea_hdr else None
            merged_hdr, merged_data = forward_fill_merge(
                (rad_hdr, rad_data), (wea_hdr, wea_data), seed_values=seed_values
            )
        elif not rad_hdr or not rad_data:
            print(f"[{now.isoformat()}] No data for radiation at {self.station}")
        if not wea_hdr or not wea_data:
            print(f"[{now.isoformat()}] No data for weather at {self.station}")

        # Fetch snow depth separately (daily measurement — different timestamps
        # than the minute/hourly variables, so its own WFS call avoids alignment
        # issues in merge_results). Uses the 'weather' stored query since
        # snow_aws is not available under a dedicated 'snow' stored query.
        snow_hdr, snow_data = fetch_fmi_data(
            self.station, 'weather', start_str, end_str, parameters=PARAMETERS.get('snow')
        )

        # Fall back to the last persisted snow depth when FMI has no new value.
        snow_depth_val = state.get('snowDepth', 'Na')
        if snow_hdr and snow_data:
            snow_depth_val = snow_data[0][1]   # single daily value
        else:
            print(f"[{now.isoformat()}] No snow depth data for {self.station}")

        # Append snow depth to every row (fill all rows with the daily value)
        if merged_hdr and merged_data:
            merged_hdr = merged_hdr + ['snowDepth']
            for i in range(len(merged_data)):
                row = list(merged_data[i])
                row.append(snow_depth_val)
                merged_data[i] = tuple(row)

        if merged_hdr and merged_data:
            write_output(merged_hdr, merged_data, self.output_file,
                         dashboard_path=self.dashboard_path)
            print(f"[{now.isoformat()}] Wrote {len(merged_data)} rows to {self.output_file}")

            # Persist the latest row as the new last-known state.
            latest_row = merged_data[-1]
            new_state = {}
            for i, col in enumerate(merged_hdr):
                new_state[col] = latest_row[i + 1]  # skip datetime at index 0
            save_last_state(state_path, new_state)
        else:
            print(f"[{now.isoformat()}] Skipping write — missing data. "
                  f"Retry at next marked time.")
            # Push the last known measurements to the dashboard so weather
            # values are not left at primed zeros on an empty fetch cycle.
            self._push_last_state_to_dashboard(state_path, state)

    def _push_last_state_to_dashboard(self, state_path, state):
        """Push the last known weather values to dashboard_values.json.

        Used on empty fetch cycles so the dashboard keeps showing the most
        recent measurement instead of primed zeros / empty timestamps.

        `state` is keyed by raw FMI column names (obs-obs-1-1-*); translate
        them to the short output names used by DASHBOARD_WEATHER_MAP before
        pushing. On a first/empty run (no usable state) seed the dashboard
        with defaults so it is touched and the UI does not stay on primed
        zeros with an empty timestamp.
        """
        if not self.dashboard_path:
            return
        section_values = {}
        for raw_col, val in state.items():
            out_col = VARNAME_RENAMES.get(raw_col, raw_col)
            dash_key = DASHBOARD_WEATHER_MAP.get(out_col)
            if dash_key is None:
                continue
            section_values[dash_key] = dashboard_value(val)
        # Seed defaults on a first/empty run so the dashboard is touched even
        # when FMI has no measurement yet.
        if not section_values:
            for dash_key in DASHBOARD_WEATHER_MAP.values():
                section_values[dash_key] = 0
        section_values['source_ts_local'] = state.get(
            'source_ts_local', dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        )
        try:
            update_dashboard_values(self.dashboard_path, 'weather', section_values)
        except Exception as e:
            print(f"[{dt.datetime.now(dt.UTC).isoformat()}] Dashboard update failed: {e}")

    def _loop(self):
        """
        Background fetch loop aligned to marked minutes.

        Mirrors the looping method in upload_to_repo.ps1:
          - waits for the first marked minute before the first fetch,
          - after that, the next run is aligned to the next wall-clock
            boundary (next marked minute) with seconds/microseconds zeroed,
          - subsequent cycles advance to the following marked minute and,
            if already in the past, keep advancing until in the future
            (no cumulative drift),
          - sleep until that boundary,
          - try/except around each cycle so one failure doesn't stop the loop.
        """
        first_cycle = True
        next_run = None  # datetime of the next scheduled fetch

        while not self._stop_event.is_set():
            # Compute the next scheduled run time
            now = dt.datetime.now(dt.UTC)
            if first_cycle:
                first_cycle = False
                # Wait for the first marked minute (seconds/microseconds zeroed)
                next_run = self._next_mark_after(now)
            else:
                # Advance to the following marked minute; correct drift by
                # advancing again if we have already passed it.
                next_run = self._next_mark_after(next_run)
                while next_run <= now:
                    next_run = self._next_mark_after(next_run)
                    now = dt.datetime.now(dt.UTC)

            # Sleep until next_run (wake early if stop() is called)
            wait_seconds = max(0.0, (next_run - dt.datetime.now(dt.UTC)).total_seconds())
            if wait_seconds > 0:
                print(f"[{dt.datetime.now(dt.UTC).isoformat()}] "
                      f"Sleeping until next boundary: {next_run.isoformat()}")
                self._stop_event.wait(wait_seconds)

            if self._stop_event.is_set():
                break

            try:
                self._fetch_once()
            except Exception as e:
                print(f"[{dt.datetime.now(dt.UTC).isoformat()}] Unhandled cycle error: {e}")


# ---------------------------------------------------------------------------
# Standalone entry point
# ---------------------------------------------------------------------------
def _clean_argv(argv):
    """Remove Jupyter kernel-connection args injected when a notebook is
    executed as a script (e.g. --f=/path/to/kernel-....json)."""
    return [a for a in argv if not a.startswith('--f=') and a != '--f']


def check_dependencies():
    """Check that required third-party packages are installed before running."""
    missing = []
    if requests is None:
        missing.append('requests')
    if missing:
        print(f"Error: Required package(s) not installed: {', '.join(missing)}")
        print(f"Install with: pip install {' '.join(missing)}")
        return False
    return True


def main(argv=None):
    if argv is None:
        argv = _clean_argv(sys.argv[1:])

    if not check_dependencies():
        return 1

    parser = argparse.ArgumentParser(
        description="FMI API retrieval for K4 PV system"
    )
    parser.add_argument(
        '--list-vars', action='store_true',
        help='List all available variable names at the station and exit'
    )
    parser.add_argument(
        '--diagnose', action='store_true',
        help='Dump raw FMI response for REFL_1MIN (rhi) to check where NaN comes from'
    )
    parser.add_argument(
        '--station', default=STATION_ID,
        help='FMI station ID (default: 101004)'
    )
    parser.add_argument(
        '--loop', action='store_true',
        help='Run as a background polling loop instead of a single retrieval'
    )
    parser.add_argument(
        '--output', default=OUTPUT_FILE,
        help=f'Output file path (default: {OUTPUT_FILE})'
    )
    parser.add_argument(
        '--dashboard', default=None,
        help='Path to dashboard_values.json (updated after each fetch)'
    )
    parser.add_argument(
        '--start', default=None,
        help='Start datetime (ISO 8601, e.g. 2026-11-25T00:00:00Z). '
             'Requires --end.'
    )
    parser.add_argument(
        '--end', default=None,
        help='End datetime (ISO 8601, e.g. 2026-11-26T00:00:00Z). '
             'Requires --start.'
    )
    args = parser.parse_args(argv)

    if args.list_vars:
        list_variables(args.station)
        return 0

    if args.diagnose:
        diagnose_refl(args.station)
        return 0

    if args.loop:
        retriever = FMIRetriever(output_file=args.output, station=args.station,
                                 dashboard_path=args.dashboard)
        retriever.start()
        try:
            while retriever.is_running:
                retriever._stop_event.wait(1)
        except KeyboardInterrupt:
            print("\nInterrupted by user.")
        finally:
            retriever.stop()
        return 0

    # Default: run one retrieval for the last 15 minutes
    if args.start and args.end:
        start_str = args.start
        end_str = args.end
        # Validate datetimes
        parse_fmi_datetime(start_str)
        parse_fmi_datetime(end_str)
        print(f"Date range retrieval: {start_str} -> {end_str}")
        merged_hdr, merged_data = fetch_date_range(
            args.station, start_str, end_str, chunk_days=1
        )
    elif args.start or args.end:
        print("Error: --start and --end must be provided together.")
        return 1
    else:
        now = dt.datetime.now(dt.UTC)
        start, end = get_last_15min_window(now)
        start_str = start.strftime(DATEFORMAT)
        end_str = end.strftime(DATEFORMAT)

        print(f"Single retrieval: {start_str} -> {end_str}")

        # Fetch radiation and weather separately, then forward-fill weather
        # (10-min interval) onto every radiation row (1-min interval).
        rad_hdr, rad_data = fetch_fmi_data(args.station, 'radiation', start_str, end_str, parameters=PARAMETERS.get('radiation'))
        wea_hdr, wea_data = fetch_fmi_data(args.station, 'weather', start_str, end_str, parameters=PARAMETERS.get('weather'))
        if rad_hdr and rad_data:
            merged_hdr, merged_data = forward_fill_merge((rad_hdr, rad_data), (wea_hdr, wea_data))
        else:
            merged_hdr, merged_data = [], []

        # Fetch snow depth separately (daily measurement — uses 'weather' stored
        # query since snow_aws is not available under a dedicated 'snow' query).
        snow_hdr, snow_data = fetch_fmi_data(args.station, 'weather', start_str, end_str, parameters=PARAMETERS.get('snow'))
        snow_depth_val = snow_data[0][1] if snow_hdr and snow_data else 'Na'

        # Append snow depth to every row
        if merged_hdr and merged_data:
            merged_hdr = merged_hdr + ['snowDepth']
            for i in range(len(merged_data)):
                row = list(merged_data[i])
                row.append(snow_depth_val)
                merged_data[i] = tuple(row)

    if merged_hdr and merged_data:
        write_output(merged_hdr, merged_data, args.output,
                     dashboard_path=args.dashboard)
        print(f"Wrote {len(merged_data)} rows to {args.output}")
    else:
        print("No data retrieved.")
        return 1

    return 0


if __name__ == '__main__':
    sys.exit(main())
