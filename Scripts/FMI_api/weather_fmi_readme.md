# weather_fmi.py — FMI Open Data Weather Retrieval

Downloads point observation time series from the [Finnish Meteorological Institute (FMI) open data WFS API](http://opendata.fmi.fi/wfs) and writes them to a tab-separated text file. 

The script can be run once (default: last 15 minutes) or as a background polling loop that writes at the marked minutes (`:58`, `:13`, `:29`, `:43`), integrating with the upload to the GitHub repo and the real-time Dashboard. 

Observed parameters: radiation, temperature, wind, snow depth.

## Quick start

```bash
# Single retrieval of the last 15-minute window -> Weather/weather_fmi.txt
python weather_fmi.py

# Custom date range
python weather_fmi.py --start '2026-11-25T00:00:00Z' --end '2026-11-26T00:00:00Z'

# List all available variables at the station
python weather_fmi.py --list-vars

# Use a different station (e.g. Helsinki Kumpula)
python weather_fmi.py --station 101004

# Run as a background polling loop (writes at marked minutes)
python weather_fmi.py --loop

# Loop while also updating dashboard_values.json after each fetch
python weather_fmi.py --loop --dashboard /path/to/dashboard_values.json

# Ctrl+C to stop the loop
```

## Requirements

- Python 3
- [`requests`](https://pypi.org/project/requests/) (`pip install requests`)
- Internet access to `http://opendata.fmi.fi/wfs`
- The dashboard update path (`--dashboard`) uses `msvcrt` file locking, so it is Windows-oriented. The script otherwise runs on any platform.

## Output

Default output file: `Weather/weather_fmi.txt` (relative to the working directory). In the logging pipeline it is written to `DATA/Weather/weather_fmi.txt`.

Tab-separated, one header line then data rows:

```
datetime	ghi	rhi	Tamb	windSpeed	windDir	snowDepth
2026/11/25 23:58	12.4	0.0	2.1	3.4	270	Na
2026/11/25 23:59	11.8	0.0	2.1	3.2	268	Na
...
```

| Column | Meaning | Source parameter |
|--------|---------|------------------|
| `datetime` | Timestamp (`YYYY/MM/DD HH:MM`, UTC) | FMI observation time |
| `ghi` | Global horizontal irradiance | `GLOB_1MIN` |
| `rhi` | Reflected horizontal irradiance | `REFL_1MIN` |
| `Tamb` | Air temperature (2 m) | `t2m` |
| `windSpeed` | 10-minute mean wind speed | `ws_10min` |
| `windDir` | 10-minute mean wind direction | `wd_10min` |
| `snowDepth` | Snow depth (daily value, repeated on each row) | `snow_aws` |

- Existing output is appended to; the header is only written when the file is new or empty.
- Radiation is 1-minute data; weather (wind/temperature) is 10-minute data and is forward-filled onto every radiation row. Snow depth is a single daily value copied to all rows of a chunk.
- Missing values appear as `Na`.
- The last retrieved values are persisted to `weather_fmi_state.json` next to the output file (e.g. `DATA/Weather/weather_fmi_state.json`) so gaps can be forward-filled across retrievals and the dashboard is not left at primed zeros on an empty fetch cycle.

## Command-line arguments

| Argument | Description |
|----------|-------------|
| `--list-vars` | Query FMI and print all available variable names at the station, then exit. Useful for re-discovering parameter names. |
| `--diagnose` | Dump the raw FMI response for `REFL_1MIN` (rhi) to check where `NaN` values come from (API vs parsing). |
| `--station` | FMI station ID (default: `100968` = Vantaa airport). Use `101004` for Helsinki Kumpula. |
| `--loop` | Run as a background polling loop instead of a single retrieval. Fetches at marked minutes (`:58`, `:13`, `:29`, `:43`). |
| `--output` | Output file path (default: `Weather/weather_fmi.txt`). |
| `--dashboard` | Path to `dashboard_values.json`. After each fetch the latest row is pushed to the JSON `weather` section (mirrors the PowerShell `Update-DashboardValues` in `pv_logger.ps1`). |
| `--start` | Start datetime (ISO 8601, e.g. `2026-11-25T00:00:00Z`). Requires `--end`. |
| `--end` | End datetime (ISO 8601). Requires `--start`. |

If neither `--start`/`--end` nor `--loop` is given, the script performs a single retrieval for the last completed 15-minute slot.

## Configuration

Edit the top of `weather_fmi.py` to change defaults:

- `BASE_URL` — FMI WFS endpoint (`http://opendata.fmi.fi/wfs`)
- `STATION_ID` — default station (`100968` Vantaa airport; `101004` Helsinki Kumpula)
- `OUTPUT_DIR` / `OUTPUT_FILE` — output location (`Weather/weather_fmi.txt`)
- `PARAMETERS` — FMI parameter short names per stored query (`radiation`, `weather`, `snow`)
- `VARNAME_RENAMES` — maps FMI `obs-obs-1-1-*` XML names to short output column names
- `DASHBOARD_WEATHER_MAP` — maps output columns to `dashboard_values.json` weather keys
- `MARKED_MINUTES` — loop polling minutes (`13, 29, 43, 58`)

## Background loop behavior

When run with `--loop`, the `FMIRetriever` class:

1. Waits for the first marked minute before the first fetch.
2. Aligns each subsequent run to the next wall-clock marked minute (no cumulative drift).
3. Sleeps between runs and wakes early if `stop()` is called.
4. Wraps each fetch cycle in try/except so one failure does not stop the loop.

Each cycle fetches the last 15-minute window (`get_last_15min_window`), merges radiation + weather + snow depth, appends to the output file, and optionally updates `dashboard_values.json`.

## FMI API notes

- Uses stored queries `fmi::observations::radiation::timevaluepair` and `fmi::observations::weather::timevaluepair`.
- Broad time windows can trigger HTTP 400 from FMI, so date-range retrievals are split into 1-day chunks (`fetch_date_range`) and merged.
- Snow depth (`snow_aws`) is fetched via the `weather` stored query because there is no dedicated snow stored query.
- Failures are silent and retried up to 3 times; if all attempts fail the script returns empty data.

## Example output from `--list-vars`

```
=== radiation (2 variables) ===
  obs-obs-1-1-GLOB_1MIN
  obs-obs-1-1-REFL_1MIN

=== weather (3 variables) ===
  obs-obs-1-1-t2m
  obs-obs-1-1-ws_10min
  obs-obs-1-1-wd_10min
```

## Reference
- FMI open data: https://en.ilmatieteenlaitos.fi/open-data
