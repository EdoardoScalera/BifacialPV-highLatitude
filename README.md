# BifacialPV-highLatitude

Open data from a Nordic, off-grid, web-based bifacial photovoltaic (BPV) monitoring system located at a high-latitude site (**60°N**) in **Otaniemi, Espoo, Finland**.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE-MIT)
[![GitHub Pages dashboard](https://img.shields.io/badge/dashboard-GitHub%20Pages-blue)](https://edoardoscalera.github.io/BifacialPV-highLatitude)

## About

This repository hosts a Nordic web-based off-grid bifacial photovoltaic open data collection system. The site comprises **four bifacial PV modules**, commissioned under Nordic-specific climate conditions and monitored continuously at **1-minute resolution**. The dataset includes:

* PV data from the charge controller (two PV channels, PV1 and PV2)
* Front and rear plane-of-array (POA) irradiance
* Module temperatures
* Meteorological variables from a local weather station

These openly available records support the calibration and validation of studies on bifacial PV performance and degradation, and on the influence of seasonal changes in irradiance, temperature, and snow cover.

## Site & system

| Item | Description |
|---|---|
| Location | Otaniemi, Espoo, Finland (~60.19° N, 24.83° E) |
| Climate | Nordic / high-latitude (strong seasonal irradiance variation, snow cover) |
| System | Off-grid bifacial PV, four modules (two channels: PV1, PV2) |
| Logging resolution | 1 minute |
| Data sources | Charge controller, POA irradiance & module temperature sensors, local weather station |
| Dashboard | GitHub Pages site with live view, filters, and date-range CSV/ZIP export |

## Repository structure

```text
BifacialPV-highLatitude/
├── README.md                      # This file
├── CITATION.cff                   # Citation metadata (CFF)
├── LICENSE / LICENSE-MIT          # MIT license
├── index.html                     # Dashboard front end (GitHub Pages)
├── css/style.css                  # Dashboard styles
├── js/app.js                      # Dashboard application logic
├── dataset.csv                    # Consolidated 1-minute dataset (all variables)
├── Dashboard/                     # Dashboard state & file catalogue
│   ├── dashboard_values.json      # Latest live snapshot
│   └── data-file-manifest.json    # Manifest of downloadable data files
├── PV/                            # PV (charge controller) data
│   ├── pv_tilt36_distance382_all_on.txt   # Main PV file
│   └── PV_simulations/
│       └── pvSim_tilt36_distance382_albedo15.csv  # pvlib simulation output
├── POA sensors/                   # Front/rear POA irradiance & module temperatures
│   └── poa_tilt36_distance382_all_on.txt  # Main POA file
├── Weather/                       # Meteorological data
│   ├── weather.txt                # Processed weather file
│   ├── weather_fmi.txt            # FMI open-data weather file
│   ├── tmy_otaniemi_2005_2023.csv # Typical meteorological year reference
│   └── original vaisala/          # Raw Vaisala weather-station exports
├── Load/                          # Electrical load data
│   └── load_tilt36_distance382_all_on.txt
├── Scripts/                       # Logging, processing & simulation code
│   ├── config.json                # Pipeline configuration
│   ├── gui.py
│   ├── scripts/                   # PowerShell logging pipeline
│   │   ├── pv_logger.ps1          # PV charge-controller logger
│   │   ├── load_logger.ps1        # Load logger
│   │   ├── weather_format.ps1     # Weather formatter
│   │   ├── labview_logger.ps1     # LabVIEW POA sensor logger
│   │   ├── upload_to_repo.ps1     # Auto-sync to GitHub
│   │   ├── load_control.ps1       # Load-scenario control
│   │   └── folder-mappings.json
│   ├── FMI_api/weather_fmi.py     # Finnish Meteorological Institute open-data retrieval
│   └── PV_simulation/modelPV.py   # pvlib bifacial PV simulation
└── workflow/                      # GitHub Actions
    ├── deploy.yml                 # Deploy dashboard to GitHub Pages
    └── monthly-release.yml        # Monthly release
```

## Dataset structure

### File naming convention

Measured data files follow the pattern:

```
{source}_tilt{tilt}_distance{distance}_{scenario}.txt
```

| Token | Meaning | Example value |
|---|---|---|
| `source` | Data source (`pv`, `poa`, `load`) | `pv`, `poa` |
| `tilt` | Module tilt angle [deg] | `36` |
| `distance` | Inter-row spacing parameter | `382` |
| `scenario` | Load / operating scenario | `all_on`, `constant` |

The main (continuous) dataset files are:

* `PV/pv_tilt36_distance382_all_on.txt`
* `POA sensors/poa_tilt36_distance382_all_on.txt`
* `Load/load_tilt36_distance382_all_on.txt`
* `Weather/weather.txt`
* `Weather/weather_fmi.txt`

Additional files under `PV/test/`, `POA sensors/test/`, and `Weather/original vaisala/` cover test campaigns, alternative tilts/distances/scenarios, and raw station exports. The full, filterable catalogue is in `Dashboard/data-file-manifest.json` and can be browsed through the dashboard download page.

### Variable reference

**POA sensor file — `POA sensors/poa_*.txt`** 

| Variable | Unit | Description |
|---|---|---|
| `datetime` | — | Timestamp |
| `Eg_front`, `Eg_rear` | W/m² | Front / rear POA irradiance |
| `T1`–`T4` | °C | Module temperatures |
| `Tin` | °C | Internal / reference temperature |

**Weather file — `Weather/weather_fmi.txt`** (from FMI open data)

| Variable | Unit | Description |
|---|---|---|
| `datetime` | — | Timestamp |
| `ghi` | W/m² | Global horizontal irradiance |
| `rhi` | W/m² | Reflected horizontal irradiance |
| `Tamb` | °C | Air temperature |
| `windSpeed` | m/s | Wind speed |
| `windDir` | ° | Wind direction |
| `snowDepth` | m | Snow depth |

**Weather file — `Weather/weather.txt`** (tab-separated, from local Vaisala weather station)

| Variable | Unit | Description |
|---|---|---|
| `datetime` | — | Timestamp |
| `TAAVG1M` | °C | 1-minute average air temperature |
| `WDAVG2M` | ° | Wind direction average (2 min) |
| `WDMIN2M` | ° | Wind direction minimum (2 min) |
| `WDMAX2M` | ° | Wind direction maximum (2 min) |
| `WSAVG2M` | m/s | Wind speed average (2 min) |
| `WSMIN2M` | m/s | Wind speed minimum (2 min) |
| `WSMAX2M` | m/s | Wind speed maximum (2 min) |
| `GIRRAVG1M` | W/m² | Global irradiance average (1 min) |
| `SDUR1D` | s | Sunshine duration (1 day) |

Raw station exports are archived under `Weather/original vaisala/` as `L026*.csv` files.

**PV file — `PV/pv_*.txt`** 

Includes device status, datetime, battery voltage, PV1/PV2 voltage/current/power, total power, state of charge, energy counters, module temperature, error and charging-mode flags, and checksum.


## Using the data

### Dashboard (web)
The live dashboard is hosted on GitHub Pages:

**https://edoardoscalera.github.io/BifacialPV-highLatitude**

It provides a real-time view of PV, sensor, and weather values, plus a download section where you can filter by tilt, distance, and scenario, pick files, choose a date range, and export CSV or ZIP.

### Direct download
Data files live in the `PV/`, `POA sensors/`, `Load/`, and `Weather/` directories and can be downloaded directly from GitHub. The consolidated `dataset.csv` at the repository root combines all variables at 1-minute resolution.

## Scripts & reproducibility

The `Scripts/` directory contains the logging pipeline that acquires and uploads the data:

* `scripts/pv_logger.ps1` — polls the charge controller and writes PV files.
* `scripts/load_logger.ps1` — logs electrical load.
* `scripts/weather_format.ps1` — formats weather-station data.
* `scripts/labview_logger.ps1` — drives the LabVIEW POA/temperature logger.
* `scripts/upload_to_repo.ps1` — auto-commits new data to the repository (source of the "Auto-sync" commits).
* `FMI_api/weather_fmi.py` — retrieves Finnish Meteorological Institute open data (radiation + weather) via the FMI WFS API.
* `PV_simulation/modelPV.py` — pvlib-based bifacial PV simulation (SAPM temperature model), used to produce `PV/PV_simulations/pvSim_*.csv`.

See `Scripts/config.json` for pipeline paths and defaults.

## Citation

If you use this dataset, please cite it using the metadata in `CITATION.cff`:

```bibtex
@dataset{scalera_2026_bifacialpv,
  author       = {Edoardo Scalera},
  title        = {A Bifacial Photovoltaic generation dataset at a high latitude location},
  year         = 2026,
  version      = {1.0},
  publisher    = {GitHub},
  url          = {https://github.com/EdoardoScalera/BifacialPV-highLatitude}
}
```

Or use the `CITATION.cff` file directly with a CFF-compatible tool.

## License

This work is licensed under the [MIT License](LICENSE-MIT).

## Contact & acknowledgements

* Contact: edoardo.scalera@aalto.fi
* RELab – Renewable Energy Laboratory, Aalto University School of Engineering
* Energy Conversion and Systems research group, Aalto University
* Performance in Building Design and Construction research group, Aalto University
