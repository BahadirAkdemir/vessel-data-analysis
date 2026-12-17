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

1. **Field validity** (`src/ais_eda/validity.py`): values that are codes, not measurements (sentinels), are set
   to null: heading 360-510 ("should not be used", ITU-R M.1371-6, Table 46), ROT +/-708.7 deg/min (code +/-126:
   turning, rate not measured) and the navigation status codes that are not defined ("Reserved ..." codes 9-13 and
   "Unknown value"). The provider already removed SOG 102.3, COG 360 and heading 511 (data dictionary). Impossible
   positions (|lat| > 90, |lon| > 180, or exactly 0,0) get `pos_flag = invalid`.
2. **Spikes** (`src/ais_eda/spikes.py`): speeds above `max_speed_kn` (30 kn; 99.99% of reported and computed
   speeds are below 25 kn) are implausible. Two points are neighbours only if they are at most 30 minutes apart;
   across a longer silence nothing is corrected.
3. **Study area and seabed**: `in_study_area` is computed on the final positions. Positions outside the box are
   valid (vessels travel beyond it) and are not changed. `depth_m` and `on_land` come from the EMODnet bathymetry
   tiles in the data package (`<raw_root>/katmanlar/batimetri_emodnet`, ~115 m cells; `src/ais_eda/depth.py`).
   Harbour basins often fall in land cells at this resolution, so a point is `on_land` only if no sea cell lies
   within `land_margin_cells` (5).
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
| | `invalid` | Impossible position (out of range or 0,0); not a measurement |
| `in_study_area` | `false` | Final position outside the study box from the config |
| `depth_m` | float | EMODnet elevation at the final position (m; sea negative, land positive); null where no tile covers it |
| `on_land` | `true` | No sea cell within `land_margin_cells`; mostly rivers and harbours not mapped as sea |

Vessel table (`vessels.parquet`, one row per MMSI): most frequent name, call sign, IMO, ship type and device
class; median of valid length and width (AIS maximum codes 511 m / 126 m are not measurements); `n_<field>`
counts of distinct values seen; `first_seen`, `last_seen`, `n_rows`; `mid`, `flag_country` (ITU MID table) and
`mmsi_valid` (9 digits and a valid MID). Records with `mmsi_valid = false` include net buoys and markers, not
only vessels.

Activity columns (from `continuous_period_start`, 2024-03-01; earlier files hold one day per month):
`n_days` (all days with data), `n_days_cont`, `first_day_cont`, `last_day_cont`, `span_days_cont` (first to last
day), `active_share_cont` (`n_days_cont / span_days_cont`), `n_runs_cont` (blocks of consecutive days) and
`longest_run_days`. They separate "35 days in one block" from "35 days spread over two years".

Identity columns (`src/ais_eda/vessel_profile.py`, rules in `identity:`): `identity_flags` lists the signs that
one MMSI may not be one vessel: `two_positions` (same-second copies > 100 m apart), `jumps` (implausible moves),
`dimensions` (largest valid length > 1.5 x smallest), `device_class` (Class A and B on the same day on 5+ days),
`ship_type` (not "Fishing"), `names` (5+ names). Flags inform; no row is removed.

Result on 17.8 M rows: sentinels set to null: 7 headings, 0 ROT, 4,064,650 navigation statuses; 0 invalid
positions; 132 positions fixed, 548 edge spikes, 524 jumps; 148 SOG values
fixed, 320 set aside; 3,381 stale repeats in 486 frozen runs; 96,860 rows outside the study area; 2,417 vessels, 38 with an
invalid MMSI (124,990 rows); 2,181 rows on land (894 moving); 206 vessels with an identity flag. Summary:
`reports/prep_03/summary_clean.json`.

Check of the depth sampler (no data change; needs the bathymetry tiles):

```bash
python tests/test_depth.py               # 7 checks, a few seconds
```

### Step 4: trips and the gap inventory (`prep_04`)

```bash
python scripts/prep_04_trips_gaps.py     # -> <work_root>/trips_gaps/{trips,gaps,runs}.parquet (under a minute)
python tests/test_segments.py            # 21 checks on synthetic tracks, no data needed
```

Settings: `configs/prep_04.yaml`. Rules: `src/ais_eda/segments.py`. Definitions that already exist are read from
their own config, not repeated: the 10-minute window (`prep_01.yaml`), the gap classes (`eda_01.yaml`), and the
movement states, stops and ports (`eda_02.yaml`). The clean layer is not changed; this step only adds index tables.
Continuous period only (from 2024-03-01). Records with an invalid MMSI (net buoys, markers) are left out.

- **Gap:** two consecutive usable points of a vessel with at least one empty 10-minute window between them. It is
  measured across midnight and across day files. EDA-01 measured within one day file only.
- **Port stay:** a stop (>= 3 points below 0.5 kn) whose median EMODnet value is >= -2 m. This is the same rule as
  the EDA-02 port map; `eda_09` uses the same function.
- **Trip:** the points of a vessel between two port stays. A silence of at least 360 min (the upper bound of the
  longest gap class) also ends a trip, because such a gap is outside the Module A scope. A trip needs >= 6 points
  and >= 3 moving points. Trip id = `<mmsi>_<first timestamp>`, so it stays the same when more data is added.
- **Gap-free run:** a stretch of a trip with no empty window. Synthetic benchmark gaps will be cut from these.

| Table | One row per | Main columns |
|---|---|---|
| `trips.parquet` | trip | `trip_id`, `mmsi`, `start`, `end`, `hours`, `n_points`, `n_gaps`, `start_reason` / `end_reason` (`port`, `silence`, `data_edge`), `fishing_share` |
| `gaps.parquet` | gap | `t0`, `t1`, `dt_min`, `missing_windows`, `gap_class`, `trip_id` (null if the gap is not inside one trip), `stationary`, `dist_m` (geodesic), `implied_kn`, `implausible_speed`, the state, speed, depth and port flag on both sides, `crosses_midnight`, `n_unusable_inside`, `fleet_empty_windows`, `identity_flagged` |
| `runs.parquet` | gap-free run | `run_id` (`<mmsi>_<first timestamp>`), `trip_id`, `run_start`, `run_end`, `n_points`, `minutes` |

Gap classes (minutes, lower bound inclusive): `short` 10-30, `medium` 40-110, `long` 120-360. The bands between
them (`undefined_30_40`, `undefined_110_120`) and `over_360` are reported separately. A gap is `stationary` when the
vessel is stopped on both sides and has moved <= 500 m.

Result on 15.4 M usable rows of 1,384 vessels:

- 85,978 trips; median 13.6 h; 70% have no gap.
- 212,904 gaps. Of these, 131,910 are moving gaps inside trips: short 62,651, medium 36,069, long 11,785, and
  21,405 in the undefined bands.
- About one in three gaps up to 360 min (35%) starts while the vessel is fishing.
- 1.7% of the gaps up to 360 min cross midnight, so the within-day count of EDA-01 missed few gaps in scope.
- The data source itself is silent in 33 of 125,424 windows; gaps that overlap these windows are flagged.
- Summary and provenance (code commit, configs): `reports/prep_04/summary_trips_gaps.json`.

## Second data analysis (EDA-02)

Runs on raw sample days (quality) and on the clean layer from `prep_03`. Settings: `configs/eda_02.yaml`
(sources for the season windows are in the comments and in the report).

```bash
python scripts/eda_06_quality_deep.py           # sentinel test, missing-value patterns, copies (reads 125 raw days; longest step)
python scripts/eda_07_activity_season_depth.py  # vessel time spans, seasons, depth (a few minutes)
python scripts/eda_08_behaviour_stability.py    # same vessel across years (a few minutes)
python scripts/eda_09_stops_routes_traffic.py   # stops, ports, routes, traffic density (a few minutes)
python scripts/eda_10_report_pdf.py             # report -> reports/derin_analiz.pdf
```

Figures and summary JSON files go to `reports/figures/eda_02_deep/`. Movement states used throughout: stopped
SOG < 0.5 kn; fishing = declared fishing and 1.5-5 kn; steaming >= 6 kn; the rest "other". Port names in the
stop figures are matched to hand-entered approximate coordinates and are labelled as not verified.

## Module A benchmark (`bench_01`)

Gap filling is measured on synthetic gaps cut from complete tracks, so the hidden positions are known. Settings:
`configs/bench_01.yaml`. Rules: `src/ais_eda/bench.py` (split, tasks, audits), `src/ais_eda/methods.py` (methods),
`src/ais_eda/harness.py` (evaluation). Runs after `prep_04`.

```bash
python scripts/bench_01_split.py                              # split manifest + leakage audit (seconds)
python scripts/bench_02_tasks.py                              # synthetic gap tasks + audit (about a minute)
python scripts/bench_03_tune.py --method kalman_rts          # choose parameters on validation (about 10 min)
python scripts/bench_03_calibrate.py --method kalman_rts     # calibrate its uncertainty on validation (1 min)
python scripts/bench_03_evaluate.py --method linear_geodesic  # one method on the validation tasks
python scripts/bench_03_evaluate.py --method hermite
python scripts/bench_03_evaluate.py --method kalman_rts
python scripts/bench_04_compare.py                            # -> reports/bench_01/comparison_val.md
python scripts/bench_05_regimes.py                            # -> reports/bench_01/regimes_val.md
python scripts/bench_03_evaluate.py --method kalman_rts --part test --final   # once, at the very end (all methods)
python scripts/bench_04_compare.py --part test                # -> reports/bench_01/comparison_test.md
python tests/test_bench.py                                    # 20 checks, synthetic, no data needed
python tests/test_methods.py                                  # 21 checks, synthetic, no data needed
```

**Split.** Every trip gets a part (train / val / test, or excluded) in four modes:

- `vessel`: by vessel (unseen vessels).
- `time`: by time block. Train is 2024-03-01 to 2025-09-01, val is to 2026-01-01, test is to 2026-07-20. Trips
  that cross a block border are excluded.
- `strict`: vessel and time agree, so test means unseen vessels in an unseen period. This is the main benchmark.
- `trip`: each trip on its own. It is leaky on purpose: the same vessel is on both sides. It is kept only to show
  how much a learned method gains from having seen the vessel.

Vessel and trip parts come from a SHA-256 hash of `salt:id` (70 / 15 / 15%). The same vessel always lands in the
same part on every computer, and adding vessels does not move the others. The 7 vessels whose identity flags point
at two devices (`two_positions`, `jumps`) are excluded. Both scripts run a leakage audit first and write nothing if
any check fails. The audit checks that:

- no vessel is in two parts;
- every trip lies inside its time block;
- the hidden points lie strictly inside their gap;
- no context point is a hidden point;
- no strict test vessel has a train trip.

**Tasks.** A task hides `m` consecutive points of a gap-free run and keeps 6 observed points (1 hour) on each side.
`m` is drawn from the real moving gaps inside train trips of the same mode and class, so task lengths follow the
real distribution. A task is kept only if its real duration falls in its class. There are 500 tasks per mode x part
(val, test) x regime x class: 24,000 tasks in all. The regimes are:

- `random`: anywhere in a run.
- `fishing`: the last observed point is fishing, where a deliberate switch-off is most likely.

Files per part, under `<work_root>/bench_01/`:

| File | Content | Read by |
|---|---|---|
| `tasks_<part>` | One row per task: ids, class, regime, the two observed points around the gap | method and evaluation |
| `context_<part>` | The observed points around each gap (`side` -1 before, +1 after) | method |
| `queries_<part>` | The times at which a position is needed (no positions) | method |
| `truth_<part>` | The hidden points | evaluation only (`harness.py`) |

Test tasks are for the final evaluation only. `bench_03_evaluate.py` refuses `--part test` without `--final`.

**Metrics.** All are geodesic, in metres:

- ADE: the mean error over the hidden points of a task.
- FDE: the error at the last hidden point.
- RMSE: pooled per group.
- Speed: the predicted path needs more than 30 kn somewhere.
- Land: a predicted point is on land (EMODnet, same rule as `prep_03`).

Groups are mode x regime x class. Mean ADE has a 95% interval from a vessel bootstrap, because tasks of one vessel are
not independent.

**Methods so far.**

- `linear_geodesic`: constant speed on the shortest path between the two ends.
- `hermite`: a cubic curve that matches position and SOG/COG velocity at both ends. It is computed in metres in an
  azimuthal equidistant projection centred on the gap.
- `kalman_rts`: a constant-velocity Kalman filter run forward over the whole timeline of a task, then a
  Rauch-Tung-Striebel smoother run backward. It uses every context point on both sides of the gap: the position,
  and the SOG/COG velocity where both are reported. At the query times it only predicts, and the backward pass pulls
  the track towards the context after the gap. Time steps may be uneven. It works in the same projection as
  `hermite`. It also returns the position covariance of every prediction (`var_e`, `var_n`, `cov_en`, in m²).

**Method parameters.** Parameters live in `configs/bench_01.yaml` under `method_params` and are written into each
result file. They are chosen on the validation tasks only:

1. `bench_03_tune.py` runs every combination in `tuning.<method>` on the validation tasks of the `strict` mode.
2. It ranks the combinations by the method's mean ADE divided by the line's mean ADE in each regime x class cell,
   averaged over the cells. Dividing by the line keeps long gaps from deciding alone.
3. The table goes to `reports/bench_01/tuning/<method>_val.md`.
4. You copy the chosen values into `method_params` yourself, so the choice is visible in the config and in git.

If the best value sits at the edge of the grid, widen the grid and run again. Test tasks never take part in a choice.

**Uncertainty.** For a method that returns a covariance, the harness also scores:

- Cover95: the share of hidden points inside the predicted 95% ellipse. It should be close to 95%.
- NLL: the mean negative log-likelihood per point. Lower is better.

The error vector is geodesic, split into east and north by its azimuth. `bench_03_calibrate.py` then fixes the size
of the covariance with one factor `cov_scale`. The factor that minimises the NLL has a closed form, `mean(d²) / 2`,
where d² is the squared Mahalanobis distance. The script also reports the factor that makes the coverage exactly 95%.
Positions do not change, so ADE does not change.

On the strict validation tasks, `hermite` has a lower ADE than the line on 56-75% of the same tasks. Its mean ADE is
34-44% lower in every class. On 2-8% of tasks, however, it is much worse (ADE above twice the line's plus 100 m):
following the end velocity overshoots.

`kalman_rts` (q = 0.01, chosen on validation) ties with `hermite`. Its mean ADE is within 2% of hermite's in every
cell, the 95% intervals overlap almost completely, and it is lower on 54% of the same tasks. This is expected: a
constant-velocity smoother that trusts the reported velocity draws nearly the same cubic curve. Its gain is
robustness: one wrong COG at a gap end hurts it much less than hermite (`tests/test_methods.py`). The tuning table is
flat near the top: many (q, velocity error) pairs score within 1%. Full table: `reports/bench_01/comparison_val.md`.

**Final evaluation on test.** The three methods were run once on the strict test tasks (unseen vessels in an
unseen period) after every choice had been fixed on validation. The test results repeat the validation results:

| | Validation | Test |
|---|---|---|
| `hermite` mean ADE below the line | 34-44% | 30-46% |
| `kalman_rts` mean ADE below the line | 34-44% | 31-45% |
| `kalman_rts` vs `hermite` mean ADE | -2.0% to 0.0% | -2.2% to +0.7% |

Nothing was tuned on test, and the gap between validation and test is small, so the validation choices did not
overfit. Full table: `reports/bench_01/comparison_test.md`.

**Uncertainty of `kalman_rts` on validation.** The raw covariance was far too wide: 99.9% of the hidden points fell
inside the 95% ellipse. The tuned `q` gives room for manoeuvres that most gaps do not contain. `cov_scale = 0.1` puts
95.0% of the points inside overall, and the mean NLL drops from 18.1 to 16.4. Per cell, the coverage is 90-96%, except
short random gaps, where it is 87-89%: a few sharp turns make the tails heavier than a Gaussian. The test results
above were produced before calibration and hold positions only. The calibrated uncertainty has not been scored on
test.

**By regime** (`bench_05_regimes.py`, validation). For medium and long gaps, both smooth methods gain most over the
line far from the coast and least near it:

| ADE below the line | Medium gaps | Long gaps |
|---|---|---|
| Deep water (deeper than 100 m) | 49-50% | 44% |
| Coast (shallower than 20 m) | 17-18% | 7% |

The gain shrinks with gap length near the coast, but not in deep water. Other regimes:

- Short gaps: 23-26% in both zones.
- Stopped vessels: much the same as the line. Few tasks, so the intervals are wide.
- Stopped vessels: much the same as the line. Few tasks, so the intervals are wide.

A constant-velocity model knows nothing about the coastline or harbour approaches. This is where a historical-route
method should help most. Class B transponders show no clear gain either, but there are only 9-12 vessels.

## Open work

The test tasks of `bench_01` have now been used once. A new method compared on them is no longer a blind test: give
it a new benchmark run (`run_id`) with a later test period, or report it as a validation result only.

1. **Historical-graph baseline** (project rule 3). Not built yet. Build its route index from train trips only, and
   extend the leakage audit so that no validation or test point, and no masked truth, enters the index.
2. **Calibration by regime** (project rule 5). One `cov_scale` is calibrated overall, not per cell: short random
   gaps stay under-covered (87-89%). Options include a scale per gap class or a heavier-tailed error model. Score
   the calibrated uncertainty on a test set that has not been used.
3. **Traffic density** (project rule 5). Motion state, depth zone and transponder class are reported
   (`bench_05_regimes.py`). Traffic density around the gap is not computed yet.
4. **BAGIS data.** Point `configs/paths.yaml` at the new data, rerun `prep_01` to `prep_04` and `bench_01` to
   `bench_04`, and tune again on its validation tasks. The parameters in `method_params` were chosen on the Danish
   data and do not carry over.
