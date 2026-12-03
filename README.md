# Vessel Data Analysis

Research on **AIS vessel trajectory imputation**: rebuilding missing segments between observed AIS reports using physics-based, state-space, historical-graph and probabilistic methods, evaluated with leakage-free, geodesic benchmarks.

- **Knowledge base design and rules:** [`knowledge/README.md`](knowledge/README.md)
- **Short rules for contributors and AI agents:** [`AGENTS.md`](AGENTS.md)
- **Source catalog (verified DOIs, licences):** [`knowledge/sources/catalog.yaml`](knowledge/sources/catalog.yaml)
- **Dataset records:** [`knowledge/sources/datasets.yaml`](knowledge/sources/datasets.yaml)

## Setup (new computer)

Works on **macOS** (Apple Silicon and Intel) and **Windows**. Needs **Python 3.12** and about 1 GB of disk for the environment.
The environment was built and run on Windows 11; the macOS install lists were checked against PyPI
(every pinned package has a ready-made macOS wheel) but have not yet been run on a real Mac.
If you are the first to set it up on a Mac, please report what happened.

1. **Python 3.12.** macOS: install from [python.org](https://www.python.org/downloads/) or `brew install python@3.12`. Windows: python.org installer.
2. **Data.** Get the data package (`stajyer_paketi_...`, ~18 GB) from the team. Its `03_veri/` folder is read-only input.
3. **Code.** Clone this repo and open a terminal in the repo folder (macOS: Terminal/zsh; Windows: PowerShell).
4. **Environment.** Create and activate a virtual environment, then install the exact versions used for the results:

   macOS:

   ```bash
   python3.12 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   python -m pip install -r requirements-lock.txt
   python -m pip install -e .
   ```

   Windows (PowerShell):

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -r requirements-lock.txt
   python -m pip install -e .
   ```

   - `requirements-lock.txt`: every package with the exact version used for the results. Lines ending in `; sys_platform == ...` are installed only on that system (for example `pywinpty` only on Windows, `appnope` only on macOS; Intel Macs get `pyproj 3.7.2` because 3.8.0 has no Intel wheel below macOS 15).
   - `requirements.txt`: only the 11 libraries we use directly. Use it if the lock file fails; versions of helper packages may then differ.
   - `pip install -e .` makes the `ais_eda` package (in `src/`) importable from scripts and notebooks.
5. **Paths.** Copy the template and set your two folders. `configs/paths.yaml` is personal and never committed; no path is written anywhere else in the code.

   ```bash
   cp configs/paths.example.yaml configs/paths.yaml               # macOS
   ```

   ```powershell
   Copy-Item configs\paths.example.yaml configs\paths.yaml        # Windows
   ```

   Keep `work_root` outside the repo and outside OneDrive/iCloud (derived files can be several GB).
6. **Check.**

   ```bash
   python -c "import ais_eda.io as io; print(io.list_files().height, 'files found')"
   ```

   Expected: `1038 files found`.

Every new terminal needs the activate command from step 4 again (look for `(.venv)` at the start of the prompt).

## Running the first data analysis (EDA-01)

Same commands on macOS and Windows, from the repo folder with the environment active:

```bash
python scripts/eda_01_inventory.py      # file inventory and schema (seconds)
python scripts/eda_02_profile.py        # column profile over all rows (long: tens of minutes)
python scripts/eda_03_distributions.py  # distributions on every 7th day (~5 min)
python scripts/eda_04_figures.py        # figures -> reports/figures/eda_01/
python scripts/eda_05_report_pdf.py     # report -> reports/teknik_analiz.pdf
```

Windows only: if Turkish characters look broken in the console, run `$env:PYTHONIOENCODING = "utf-8"` first.

## Preprocessing

### Step 1: thin to the BAGIS rate (`prep_01`)

BAGIS vessels report on average once every 10 minutes (technical requirements, item 1); the Danish data
reports every ~10 s. `prep_01` keeps, per vessel and per fixed 10-minute clock window, one **real message**
from the first second of that window that has data. If that second has several copies (same vessel, same
second), the position given by most copies is kept (then the medoid, then the smallest lat/lon). No value is
interpolated. The raw data is not modified and remains the reference track for evaluating imputation.

```bash
python scripts/prep_01_thin.py          # -> <work_root>/thin_10min/<year>/*.parquet (~2 min)
```

Settings: `configs/prep_01.yaml`. Added columns:

| Column | Meaning |
|---|---|
| `window_start` | Start of the 10-minute window |
| `n_in_window` | Raw messages of the vessel in that window, including same-second copies |
| `n_copies`, `n_positions` | Copies in the kept second and how many distinct positions they gave |
| `dup_spread_m` | Largest geodesic distance (m) from the kept position to another copy |
| `dup_conflict` | `dup_spread_m` above `dup_conflict_threshold_m` (100 m); to be checked against neighbouring points |

Row counts, the interval check and duplicate counts are written to `reports/prep_01/summary_thin.json`.

### Audit: same-second duplicates (`prep_02`)

```bash
python scripts/prep_02_duplicates_audit.py   # -> reports/prep_02/summary_duplicates.json (~1 min)
```

Measures, independently of `prep_01`, how many raw copies each kept row had and how far apart they were.
Result: 30.7% of kept rows had same-second copies, 0.26% had copies at different positions, and 1,960 rows
(0.011%) had copies more than 100 m apart.

### Step 3: clean (`prep_03`)

```bash
python scripts/prep_03_clean.py          # -> <work_root>/clean_10min/<year>/*.parquet + <work_root>/vessels.parquet (a few minutes)
```

Settings: `configs/prep_03.yaml`. The steps run in this order; no row is removed.

1. **Field validity** (`src/ais_eda/validity.py`): heading values 360-510 ("should not be used",
   ITU-R M.1371-6, Table 46) are set to null.
2. **Spikes** (`src/ais_eda/spikes.py`): speeds above `max_speed_kn` (30 kn; 99.99% of reported and computed
   speeds are below 25 kn) are implausible. Two points are neighbours only if they are at most 30 minutes apart;
   across a longer silence nothing is corrected.
3. **Study area**: `in_study_area` is computed on the final positions. Positions outside the box are valid
   (vessels travel beyond it) and are not changed.
4. **Normalisation**: static attributes (name, call sign, IMO, ship type, length, width), which AIS repeats on
   every message, are stored once per vessel in `vessels.parquet`. Columns that can be derived are not stored:
   `window_start` = timestamp truncated to 10 minutes; `is_fishing` = `nav_status == "Engaged in fishing"`.

A position is usable as a measurement when `pos_flag` is null or `fixed_spike` and `frozen_pos` is false.

Track columns added by this step:

| Column | Value | Meaning |
|---|---|---|
| `pos_flag` | `fixed_spike` | Isolated position spike; replaced by the time-weighted geodesic point between the two neighbours (original in `lat_orig`, `lon_orig`) |
| | `edge_spike` | Spike at the start or end of a neighbour chain; cannot be interpolated, set aside |
| | `jump` | Any other implausible move; set aside, not changed |
| `sog_flag` | `fixed_spike` | Isolated SOG spike; replaced by the mean of the two neighbours (original in `sog_orig`) |
| | `high` | Other SOG above the limit; set aside |
| `frozen_pos` | `true` | Stale position: repeats the previous fix while SOG >= 1 kn, in a run of 3+ identical points. The first point of the run (the last real fix) is not flagged. Not a new measurement; treat as missing |
| `in_study_area` | `false` | Final position outside the study box from the config |

Vessel table (`vessels.parquet`, one row per MMSI): most frequent name, call sign, IMO, ship type and device
class; median of valid length and width (AIS maximum codes 511 m / 126 m are not measurements); `n_<field>`
counts of distinct values seen; `first_seen`, `last_seen`, `n_rows`; `mid`, `flag_country` (ITU MID table) and
`mmsi_valid` (9 digits and a valid MID). Records with `mmsi_valid = false` include net buoys and markers, not
only vessels.

Result on 17.8 M rows: 7 headings set to null; 132 positions fixed, 548 edge spikes, 524 jumps; 148 SOG values
fixed, 320 set aside; 3,381 stale repeats in 486 frozen runs; 96,860 rows outside the study area; 2,417 vessels, 38 with an
invalid MMSI (124,990 rows). Summary: `reports/prep_03/summary_clean.json`.
