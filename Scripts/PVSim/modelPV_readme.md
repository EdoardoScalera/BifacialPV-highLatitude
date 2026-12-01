# modelPV_readme.md — Bifacial PV system simulation

`modelPV.py` simulates the DC power production of a bifacial fixed-tilt PV
array at the Otaniemi site (Aalto University, Espoo, Finland) using measured
weather station data. The simulation runs **locally on your own machine** — it
does NOT run in the browser.

The script reads a measured weather file, runs a pvlib simulation chain
(solar position, Erbs–Driesse GHI decomposition, POA irradiance via pvfactors,
SAPM cell temperature, pvwatts_dc power), and writes an output CSV with the
per-row irradiance components and total array power.

## How it works

For each PV row the script:

1. Computes the solar position for the simulation time interval.
2. Decomposes GHI into DNI/DHI with the Erbs–Driesse model.
3. Restricts the pvfactors calculation to daylight hours (night-time would make
   the form-factor matrix singular).
4. Calculates front/back POA irradiance and absorbed front/back irradiance with
   `pvlib.bifacial.pvfactors.pvfactors_timeseries`.
5. Maps the daytime results back to the full time index (night hours = 0),
   clips negative irradiance to zero, and masks sun positions very close to the
   horizon (apparent zenith > 86°).
6. Estimates cell temperature — either from measured module temperature
   (`sapm_cell_from_module`) or from ambient temperature and wind speed
   (`sapm_cell`), see "Temperature model" below.
7. Computes DC power with `pvlib.pvsystem.pvwatts_dc` using the absorbed POA
   (front + bifaciality × back) as effective irradiance.
8. Sums power across all rows and exports the results to CSV.

## Temperature model (switch between `sapm_cell` and `sapm_cell_from_module`)

The `temperature_model` variable selects how cell temperature is estimated:

| Value | Meaning | pvlib function |
|-------|---------|----------------|
| `"sapm"` | Estimate cell temperature from ambient air temperature, wind speed and absorbed POA irradiance (used when no measured module temperature is available). | `pvlib.temperature.sapm_cell` |
| `"module"` | Estimate cell temperature from measured module temperature and absorbed POA irradiance (used when module temperature sensors are available). | `pvlib.temperature.sapm_cell_from_module` |

When `"module"` is selected, the module temperature of row `i` is the mean of the
two sensors `T{i*2 + 1}` and `T{i*2 + 2}` from the weather file (front- and
rear-panel sensors).

Example (set at the top of the script):

```python
temperature_model = "sapm"   # or "module"
```

Any other value raises a `ValueError`.

## User-configurable variables

Set these at the top of `modelPV.py`:

| Variable | Default | Description |
|----------|---------|-------------|
| `surface_tilt` | 36 | Module tilt angle [deg] |
| `pitch` | 3.82 | Distance between rows [m] |
| `pvrow_height` | 1 | Panel height [m] |
| `n_pvrows` | 2 | Number of PV rows |
| `albedo` | 0.15 | Ground albedo [-] |
| `START_DATE` | "2026/05/01 00:00" | Simulation start (inclusive) |
| `END_DATE` | "2026/11/14 23:59" | Simulation end (inclusive) |
| `data_file_path` | "dataset.csv" | Path to the measured weather file |
| `temperature_model` | "sapm" | `"sapm"` or `"module"` |
| `output_csv` | derived from tilt/pitch/albedo | Output CSV path |

The output CSV name is built automatically as
`pvSim_t{tilt}_d{pitch}_a{albedo_percent}.csv` (e.g.
`pvSim_t36_d3.82_a15.csv`).

## Fixed system properties

| Property | Value |
|----------|-------|
| Location | Otaniemi: lat 60.1887, lon 24.8256, tz UTC, alt 12 m |
| `surface_azimuth` | 205 deg |
| `module_length` | 1.094 m |
| `n_modules_row` | 2 |
| `pdc0_module` | 500 W |
| `pdc0` (= `pdc0_module × n_modules_row`) | 1000 W |
| `bifaciality` | 0.8 |
| SAPM temperature coefficients | a = -3.47, b = -0.0594, deltaT = 3 |
| `gamma_pdc` | -0.0030 1/C |
| `temp_ref` | 25 °C |

## Input data (weather file)

The weather file (default `dataset.csv`) must contain at least these columns:

| Column | Description | Used as |
|--------|-------------|---------|
| `datetime` | Timestamp, format `%Y/%m/%d %H:%M` | time index (UTC) |
| `TAAVG1M` | Dry bulb air temperature [°C] | `temp_air` (SAPM mode) |
| `WSAVG2M` | Wind speed [m/s] | `wind_speed` (SAPM mode) |
| `GIRRAVG1M` | Global horizontal irradiance [W/m²] | GHI for Erbs–Driesse |
| `T1`, `T2`, … | Module temperature sensors [°C] | module temperature (`"module"` mode) |

For `"module"` mode the file must contain sensor columns `T1`, `T2`, … so that
row `i` can use `T{i*2 + 1}` and `T{i*2 + 2}`.

The index is localized to UTC, duplicate labels are dropped (keeping the first),
and the data is sliced to `[START_DATE, END_DATE]`.

## Output

The results are written to `output_csv` and contain, per row (`row1`, `row2`):

- `total_poa_irradiance_front_rowN [W/m2]`
- `total_poa_irradiance_back_rowN [W/m2]`
- `total_poa_irradiance_front_absorbed_rowN [W/m2]`
- `total_poa_irradiance_back_absorbed_rowN [W/m2]`
- `power_output_rowN`

Plus array-level columns:

- `power_output [W]` — total power summed across all rows
- `solar_azimuth [°]`
- `solar_apparent_zenith [deg]`

Note: the results dataframe currently writes `row1` and `row2` explicitly.

## How to run

Edit the user-configurable variables at the top of `modelPV.py`, then:

```bash
python modelPV.py
```

The script reads `dataset.csv` from the working directory by default and writes
`pvSim_t36_d3.82_a15.csv` (name reflects the configured tilt/pitch/albedo).

Alternatively open the file in any text editor and adjust the variables to your
needs.

## Requirements

- Python 3.8+
- pvlib
- pandas, numpy
- pvfactors (for per-row bifacial POA irradiance)

## Notes

- The pvfactors calculation is limited to daytime hours because at night the
  form-factor matrix becomes singular and pvfactors raises a
  `LinAlgError` ("Singular matrix").
- Negative irradiance values are clipped to zero; sun positions with apparent
  zenith > 86° are masked out to avoid unrealistic values from a near-zero
  cosine.
- This script has no command-line interface; all configuration is done by
  editing the variables at the top of the file.