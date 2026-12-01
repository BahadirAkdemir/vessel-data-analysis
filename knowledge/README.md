# AIS Vessel Trajectory Imputation: Knowledge Base Guide

> **Status:** Design rules for this repository, adopted 2026-12-01. The exact structure can change over time, but any change should stay consistent with the principles below. Propose changes through a pull request.
>
> **Verification note:** The identifiers in this guide come from the initial design research. On 2026-12-01 they were checked and entered in [`sources/catalog.yaml`](sources/catalog.yaml), each with a `verification` block:
> - Every DOI and arXiv ID in §3–§4 resolved to the expected title.
> - Standards, ISBN-only books, repository licenses and dataset terms are **not yet** verified.
> - The check filled in authors that were missing: the IMM smoothing paper is Tian et al. (2025), the 2026 reconstruction framework is Goh et al. (2026), and the 2020 quality-control paper is Chen et al. (2020). HABIT also has the EDBT DOI `10.48786/edbt.2026.55`, and VISTA's current arXiv title is *"VISTA: Knowledge-Driven Vessel Trajectory Imputation with Repair Provenance"*.
>
> The catalog is the master record. Where it and this guide disagree, the catalog wins.

---

## Core rules at a glance

1. **Imputation is not forecasting.** We rebuild a missing segment between two observed AIS reports, using the context on *both* sides of the gap. Never evaluate or describe an imputation method with a forecasting protocol, or the other way round.
2. **AIS gaps are not random.** State the missingness mechanism explicitly when modelling and benchmarking: MCAR / MAR / MNAR, coverage holes, receiver outages, reporting that depends on vessel state, and intentional dark periods. Uniform random masking alone does not make a sufficient benchmark.
3. **Use geodesy, not Euclidean lat/lon.** Compute all distances and position errors on the WGS-84 ellipsoid, in metres.
4. **No leakage.** Never split the data by random AIS point. Split by trip, vessel or time block, and optionally by region or port. Masked ground truth must never enter a historical-route index.
5. **Baselines first.** Compare every new method against at least: linear/geodesic interpolation, a kinematic or Kalman-family smoother, and a historical-graph method.
6. **Report by regime.** Break results down by gap duration, motion regime, navigation area, traffic density and vessel type. A single global RMSE is never enough.
7. **Probabilistic methods report uncertainty:** NLL/CRPS, calibrated coverage and interval width, in addition to point error.
8. **Never fabricate sources.** Every paper, dataset, repository and skill in the knowledge base must be real and verified. Anything proposed but not yet existing is labelled as a proposal.
9. **Check licenses separately** for the paper, the code and the data. Store metadata and links. Do not copy PDFs or third-party code into the repo unless the license explicitly allows redistribution *and* the team has decided to do it.
10. **Everything must be reproducible and traceable** along the chain evidence → algorithm → implementation → data → license → benchmark → result → provenance.

---

## 1. Scope and problem definition

### 1.1 Imputation vs. forecasting

AIS-based **vessel trajectory imputation** rebuilds the missing position–time segment between two observed AIS reports. It is **not** the same problem as **trajectory prediction/forecasting**. In imputation, the observations on both the left and the right of the gap are usually available. In forecasting, the future ground truth does not exist yet. This difference changes the evaluation protocol, which models are admissible and the risk of data leakage.

Bidirectional time-series imputation models such as **BRITS** use past and future context together. Continuous-time models such as **Latent ODE** handle irregular observation intervals directly. Both are therefore closer neighbours of AIS gap filling than the forecasting literature is.

### 1.2 AIS is not an ordinary GPS time series

- The canonical technical reference is **ITU-R M.1371-6 (02/2026)**. It defines AIS VHF/TDMA operation, station classes, message types and reporting schedules. Dynamic position reports are carried mainly by message types **1/2/3** (Class A) and **18/19** (Class B).
- **IMO SOLAS Chapter V, Regulation 19** sets out which ships must carry AIS and which information they broadcast (position, course, speed, navigational status, …).
- So gaps are shaped by the reporting schedule, vessel class, receiver coverage, VHF range, traffic density, equipment or infrastructure failures and, in some cases, intentional transmission outages. Assuming gaps are just "randomly missing rows" is physically weak.

### 1.3 Missingness mechanisms

The knowledge base keeps a dedicated section on **MCAR / MAR / MNAR**. Rubin's classical framework defines when the missingness process can be ignored in likelihood-based analysis. Little & Rubin's *Statistical Analysis with Missing Data* is the comprehensive modern reference.

AIS has coverage holes, receiver outages, reporting that depends on vessel state, and possible intentional dark periods. Generating every gap with a uniform random mask is therefore not a sufficient benchmark. *(This is a methodological inference, drawn from the AIS gap literature and from general missing-data theory.)*

### 1.4 Concept hierarchy

```
reconstruction / imputation  →  smoothing / denoising  →  interpolation  →  prediction / forecasting
```

Some AIS papers use "reconstruction" broadly, covering both outlier cleaning and missing-segment filling. AISClean, for example, handles noise and missing data in one framework. DAISTIN, by contrast, focuses only on AIS signal-gap interpolation. Tag each source with the level or levels it actually addresses.

---

## 2. Source classification

| Field | Value | Meaning |
|---|---|---|
| `relation` | `direct` | Solves AIS / vessel trajectory gap filling or reconstruction. **Read these first.** |
| | `neighbor` | An adjacent field whose theory or models transfer: missing data, irregular time series, GP, deep imputation, diffusion, spatial trajectories. |
| | `background` | Standards, regulations, datasets, tooling and general references. |
| `priority` | `A`, `A−`, `B+`, `B` | Priority for reading and reproduction. `null` = taken from a bibliography but not yet read or rated. |
| `area` | `imputation` | AIS gap filling and its foundations (Module A) |
| | `fisheries` | Fishing behaviour, gear, violations, effort and catch (Modules B and C). See [`fisheries/`](fisheries/README.md). |
| | `general` | General ML, MLOps and explainability methods used across modules |

Do not label a neighbor-field method (for example CSDI) as "state of the art for AIS" until it has been adapted with maritime constraints and benchmarked under our protocol.

---

## 3. Direct AIS gap-filling literature (`direct/`)

Read these before the general trajectory-forecasting literature.

| Priority | Source | Method and why it matters | Identifier | Suggested folder |
|---|---|---|---|---|
| **A** | Guo et al., *Improved kinematic interpolation for AIS trajectory reconstruction* | Adds velocity and acceleration from forward/backward track points to classical interpolation. A strong, explainable physics-based baseline. | *Ocean Engineering* 234, 109256 (2021). DOI `10.1016/j.oceaneng.2021.109256` | `direct/kinematic/` |
| **A** | Magnussen, Bläser & Lu, *DAISTIN: A Data-Driven AIS Trajectory Interpolation Method* | Builds a graph from historical AIS points and fills the gap in a data-driven way. A foundational work for long gaps and route priors. | SSTD 2023, ACM. DOI `10.1145/3609956.3609961` | `direct/graph/` |
| **A** | Liang et al., *AISClean: AIS data-driven vessel trajectory reconstruction under uncertain conditions* | Noise detection plus long-term missing-segment reconstruction, with a historical trajectory prior based on Geohash and DTW. | *Ocean Engineering* 306, 117987 (2024). DOI `10.1016/j.oceaneng.2024.117987`. The final version is also available via DTU. | `direct/historical-route/` |
| **A** | Spiliopoulos et al., *Data-Driven Trajectory Imputation for Vessel Mobility Analysis* (HABIT) | Aggregate traffic graph over H3 cells plus shortest path. Lightweight and practical for large data. | EDBT 2026, DOI `10.48786/edbt.2026.55`; arXiv `2602.11890`. Official code is GPL-3.0. | `direct/graph/` |
| **A** | Zaou, Dimitriou & Arandjelović, *Data-Driven Graph-Based Methods for In-Port AIS Vessel Trajectory Reconstruction* | Extends the DAISTIN approach to direction-aware graph reconstruction inside ports. Its experiments treat intervals longer than 3 minutes as gaps. | *Algorithms* 19(8), 692 (2026). DOI `10.3390/a19080692`, open access | `direct/graph/` |
| **A** | Tian et al., *Gradient-Descent-Based IMM Smoothing for AIS Trajectory Reconstruction* | Interacting Multiple Model smoothing with a non-homogeneous Markov chain and adaptive covariance tuning. A current AIS application of the state-space/smoothing approach. | *IEEE Trans. Instrumentation and Measurement* 74 (2025). DOI `10.1109/TIM.2025.3617409` | `direct/kalman-state-space/` |
| **A−** | Zaman, Marijan & Kholodna, *Interpolation-Based Inference of Vessel Trajectory Waypoints from Sparse AIS Data in Maritime* | Compares linear and spline-like interpolation for sparse AIS waypoint inference, with synthetic missing-message experiments. | *J. Marine Science and Engineering* 11(3):615 (2023). DOI `10.3390/jmse11030615`, open access | `direct/classical-interpolation/` |
| **A−** | Wu et al., *Effective Ship Trajectory Imputation with Multiple Coastal Cameras* (TrajImpMC) | A multimodal approach that fills AIS gaps using coastal camera estimates, speed constraints and Kalman filters, not AIS alone. Its open experiment package includes gap tasks of 1–6 hours. | IEEE MDM 2025. DOI `10.1109/MDM65600.2025.00038`. Code is LGPL-2.1. | `direct/multimodal/` |
| **B+** | Yan et al., *Reconstructing trajectories and extracting shipping routes between ports based on AIS data* | Reconstructs using position and COG at the gap endpoints, and compares against linear, cubic and B-spline interpolation. | *Applied Ocean Research*. DOI `10.1016/j.apor.2025.104709` | `direct/classical-interpolation/` |
| **B+** | Goh et al., *Data-driven AIS trajectory reconstruction framework for reliable ship trajectory prediction under sparse and irregular data conditions* | Shows clearly where reconstruction ends and downstream prediction begins: polynomial reconstruction first, then prediction. | *Ocean Engineering* (2026). DOI `10.1016/j.oceaneng.2026.127152` | `direct/classical-interpolation/` |
| **B** | Chen et al., *Ship Trajectory Reconstruction from AIS Sensory Data via Data Quality Control and Prediction* | An early work combining AIS quality control with prediction/reconstruction. Valuable as a historical baseline. | DOI `10.1155/2020/7191296` | `direct/unsorted/` (decide after reading) |
| **B** (current research line) | Liu et al., *VISTA: Knowledge-Driven Interpretable Vessel Trajectory Imputation via Large Language Models* | Introduces a Structured Data-derived Knowledge Graph (SD-KG) and "repair provenance", which stores the reason for every fill. Closely matches this knowledge base's architecture. | arXiv `2601.06940`. Official implementation available. | `direct/knowledge-driven/` |

### 3.1 Research lines

**Historical traffic as a prior (graph line).** DAISTIN, HABIT and the 2026 in-port graph paper together form one approach:
represent historical maritime traffic as a prior → connect the gap endpoints to the graph → extract a feasible route → smooth it if needed.
This also explains why open-sea straight-line interpolation and channelled traffic (ports, straits) need different methods.

**Historical similarity (AISClean line).** AISClean uses **Geohash + Dynamic Time Warping** to find the nearest route or most similar historical trajectory. When historical routes of the same or similar vessels exist, this can give a stronger prior for long gaps than pure kinematic interpolation.
⚠️ *Leakage:* if the benchmark split puts very similar instances of the same route in both train and test, results become overly optimistic. *(The first sentence describes the paper's method. The warning is our own methodological inference.)*

**State-space line.** Do not dismiss this as "old methods". The 2025 IMM smoothing paper was published specifically for AIS reconstruction. It shows that Kalman, EKF/UKF, IMM and Rauch–Tung–Striebel-type smoothers are still a strong family of explainable baselines. Durbin & Koopman cover filtering, smoothing, nonlinear state-space models, extended/unscented Kalman filters and particle filtering under one theoretical framework.

---

## 4. Neighbor fields and foundational references (`neighbor/`)

The books below are not "AIS books". They are the theoretical references for the method families used in this repo.

### 4.1 Foundational books

| Book | Role in the knowledge base | Bibliographic data |
|---|---|---|
| James Durbin & Siem Jan Koopman, *Time Series Analysis by State Space Methods*, 2nd ed. | Kalman filtering/smoothing, state-space likelihood, nonlinear models, particle filtering. Foundational for AIS motion modelling. | Oxford University Press, 2012. Print ISBN `978-0-19-964117-8`, online ISBN `978-0-19-177488-1`, DOI `10.1093/acprof:oso/9780199641178.001.0001` |
| Carl E. Rasmussen & Christopher K. I. Williams, *Gaussian Processes for Machine Learning* | Irregular observations, uncertainty-aware interpolation, kernels, derivative observations, noise modelling. | MIT Press, 2006. ISBN-13 `978-0-262-18253-9`. The authors' official site offers a free web version, but **copyright remains with MIT Press** and it may not be redistributed. |
| Yu Zheng & Xiaofang Zhou (eds.), *Computing with Spatial Trajectories* | Main reference for trajectory preprocessing, uncertainty, indexing, pattern mining and spatial-trajectory concepts. | Springer, 2011. Hardcover ISBN `978-1-4614-1628-9`, eBook ISBN `978-1-4614-1629-6`, DOI `10.1007/978-1-4614-1629-6` |
| Roderick J. A. Little & Donald B. Rubin, *Statistical Analysis with Missing Data*, 3rd ed. | MCAR/MAR/MNAR, likelihood, multiple imputation, missingness assumptions. The theoretical basis for generating benchmark masks. | Wiley, 2019. DOI `10.1002/9781119482260`. Wiley lists ISBNs `9780470526798` / `9781118595695` for different formats. |

### 4.2 Model families

- **Gaussian Processes** (`neighbor/gaussian-process/`). These are a must, especially for medium-length gaps. GPs do more than draw a curve: they output uncertainty along with position, encode the smoothness assumption explicitly through the kernel, and support derivative observations. That makes them a good probabilistic baseline for AIS. Keep separate notes on sparse/approximate GP techniques for scalability.
- **Irregular sampling: Latent ODE / ODE-RNN** (`neighbor/irregular-time-series/`). Rubanova, Chen & Duvenaud (NeurIPS 2019, arXiv `1907.03907`) handle arbitrary observation gaps with continuous-time hidden dynamics and can also model the observation times. This offers an alternative to "interpolate every vessel to a 10-second grid first, then feed the model".
- **Deep deterministic imputation: BRITS** (`neighbor/deep-imputation/`). Cao et al. (NeurIPS 2018, arXiv `1805.10572`) learn missing values directly with bidirectional recurrent dynamics and include time deltas that represent irregular gaps. BRITS is not designed for AIS, but it matches the structure of the imputation problem because both sides of the gap are known.
- **Diffusion: CSDI** (`neighbor/diffusion/`). Tashiro et al. (NeurIPS 2021, arXiv `2107.03502`) do probabilistic time-series imputation with score-based diffusion conditioned on observed values. CSDI is not AIS-specific. Do **not** label it as an AIS state-of-the-art method until maritime constraints have been added.
- **Graph methods.** These work well for AIS. Waterways have no rigid road graph, but a probabilistic navigation graph can be built from historical tracks, traffic lanes, port entrances and channel geometry. DAISTIN, HABIT and the 2026 in-port graph paper are three concrete AIS examples.
- **Geodesy** (`maritime/geodesy/`). This is a separate foundational skill. Use ellipsoidal (WGS-84) direct and inverse geodesic calculations instead of Euclidean distance on lat/lon. Reference: Karney, *Algorithms for geodesics* (J. Geodesy, open access), DOI `10.1007/s00190-012-0578-z`, arXiv `1109.4448`. The companion **GeographicLib** implementation is MIT-licensed and available in several languages, including Python.
- **Physical and maritime constraints** (`maritime/navigation-constraints/`). The model layer must represent at least:
  - speed / acceleration / turn-rate bounds
  - COG/SOG consistency
  - feasible distance travelled within the gap
  - rejection of paths that cross land
  - navigable-water and channel priors
  - motion priors that depend on vessel type and size

  Existing AIS reconstruction work already applies different subsets of these: kinematic speed/acceleration, endpoint COG, speed bounds, historical traffic graphs.

---

## 5. AIS standards and datasets (`maritime/`, `sources/datasets.yaml`)

### 5.1 Standards

| Source | Role |
|---|---|
| **ITU-R M.1371-6 (02/2026)** | **The single canonical source for AIS semantics.** Approved 2026-02-19, in force, free to download from ITU. Defines messages, station types, Class A/B operation and reporting schedules. |
| **IMO AIS page** | The authoritative entry point to SOLAS carriage requirements and operational-use documents. |
| **IALA AIS publications** | *G1082 An overview of AIS*, *G1050 Management and Monitoring of AIS Information*, plus guidelines on data sharing. |
| **IMO MSC.570(109)** | Revised AIS performance standards, adopted 2024-12-06. New thresholds apply to certain new installations from **2029-01-01**. |

MSC.570(109) is why the knowledge base keeps **"current standard"** and **"future equipment applicability"** in separate metadata fields.

### 5.2 Datasets

| Dataset | Notes |
|---|---|
| **NOAA/BOEM MarineCadastre AIS** | One of the strongest open benchmark candidates. The 2025 Nationwide AIS record is marked CC0. The MarineCadastre GitHub documentation states that all content is CC0 1.0 and provides analysis-ready GeoParquet files for 2024–2025. Treat it as planning data that is **"not for navigation"**. |
| **Danish Maritime Authority (DMA) historical AIS** | DMA offers historical AIS extracts as free downloads. Its policy page says the real-time system keeps data for up to 24 months, and older records may be released as open data for certain periods. |

Every dataset snapshot must have a manifest entry in `sources/datasets.yaml` with at least: provider, URL, license or terms of use, **download date**, **covered date range**, region, applied filters and a file checksum.

---

## 6. Evaluation protocol (`evaluation/`)

### 6.1 Gap regime matrix (`evaluation/gap-taxonomy.md`)

Use a **gap regime matrix** instead of a single random-point mask. Minimum dimensions:

- short / medium / long **contiguous** gaps
- SOG and turn-rate regimes
- open sea / coastal / port
- low / high traffic density
- vessel type

Reference examples: TrajImpMC's open experiment set provides 200 tasks each for gaps of 1–6 hours, a good model for long-gap benchmarking. The JMSE 2023 paper shows a random missing-message removal protocol.

### 6.2 Leakage-free splits (`evaluation/split-policy.md`)

- **Never split by random AIS point.** If neighbouring points of the same trip land in both train and test, the model memorises the trajectory instead of actually reconstructing the gap.
- For historical-route methods, having the same vessel/MMSI, or a near-identical port-to-port route, in both train and test creates the same risk.
- Keep at least three evaluation modes:
  - `trip-held-out`
  - `vessel-held-out`
  - `time-block-held-out`
  - optional, harder generalisation test: `region-held-out` / `port-held-out`
- Generate masks **after** the train/test split.
- Masked ground-truth points must **never** enter historical-route indexes.

These requirements follow from the architecture of history-based methods such as AISClean, DAISTIN and HABIT.

### 6.3 Deterministic metrics (`evaluation/metrics.md`)

Lat/lon RMSE alone is not acceptable. Report these together:

- **geodesic point error** along the gap, in metres: mean, median and 95th percentile
- maximum cross-track error
- endpoint continuity
- bias in reconstructed path length
- SOG / COG / acceleration consistency
- rate of land or navigability violations
- sequence-shape similarity: DTW or Hausdorff-like measures. AISClean uses DTW for historical matching. The IMGIN inference layer reports DTW, H3 match and fill-rate metrics.

### 6.4 Probabilistic metrics

For probabilistic methods, also report **NLL / CRPS, calibrated coverage and prediction-interval width**. Deterministic RMSE alone cannot measure the value of diffusion or GP posteriors. CSDI is designed specifically for probabilistic imputation, and the GP literature treats predictive uncertainty as a core model output.

### 6.5 Run record (`evaluation/benchmark-protocol.md`)

Every benchmark result must record:

1. an untouched copy of the ground-truth trajectory
2. the dataset snapshot (manifest ID)
3. filtering rules
4. the random seed
5. the split manifest
6. the code commit

---

## 7. Open-source implementations (`implementations/`)

These are real open-source implementations. They are **not** `SKILL.md` files.

| Repository | What it is useful for | License |
|---|---|---|
| `M3-Archimedes/HABIT` | H3 → traffic graph → shortest-path imputation → smoothing. Direct vessel gap filling. | GPL-3.0 |
| `songwu0001/TrajImpMC` | Long-gap imputation from multiple cameras plus AIS. Experiment packages include AISClean and DAISTIN results. | LGPL-2.1 |
| `M3-Archimedes/IMaGe-based-ImputatioN-of-Trajectories` (IMGIN) | Turns a trajectory into an H3-aware image/wave map and uses U-Net inpainting. Includes holdout and DTW evaluation pipelines. | GPL-3.0 |
| `hyLiu1994/VISTA` | AIS-US/AIS-DK preparation, SD-KG, LLM-assisted imputation and repair provenance. | LICENSE file present. **Check the license type programmatically on ingest.** |
| `nikpau/pytsa` | Raw AIS decoding, trajectory splitting/cleaning, linear/spline interpolation, vessel extraction. | GPL-3.0 |
| `KaysenWB/AIS-Process` | Irregular AIS → gap repair/interpolation → fixed temporal grid → graph-ready multi-vessel data. Very useful preprocessing for prediction research. | MIT |
| `M3-Archimedes/AIS-trajectory-annotation` | Annotates critical segments (stops, turns, communication gaps, slow motion, …). Suitable for building a gap taxonomy. | Listed as GPL-3.0 under the M3 organisation |
| GeographicLib | Ellipsoidal distance, bearing, direct/inverse geodesic calculations. | MIT/X11 |

### 7.1 License policy

- **Ingest the API, algorithm notes, experiment configs and license metadata first.** Do not copy code.
- Copying **GPL-3.0** code directly into a permissively licensed or commercial repo has legal consequences. Storing an algorithm's scientific description in the knowledge base is one decision. Using its code as a vendored copy or git submodule is a separate decision.
- HABIT, IMGIN and pytsa are GPL-3.0. TrajImpMC is LGPL-2.1. AIS-Process and GeographicLib are permissive. This makes the distinction matter in practice.

---

## 8. Agent Skills (`skills/`)

Keep **real, existing codebases**, **real external skills** and **our own proposed skills** clearly apart.

### 8.1 Real external SKILL.md sources (not vessel-specific)

| Source | Notes |
|---|---|
| `isaaccorley/geospatial-skills` | The most relevant. Separately installable `SKILL.md` packages: `gdal`, `geoparquet-validation`, `geozarr`, parallel geospatial processing, geospatial viewers. Directly reusable for AIS data engineering. Its own skills are Apache-2.0; imported skills keep their upstream Apache-2.0 or MIT licenses. |
| `TerminalSkills/skills` | Apache-2.0 open SKILL.md catalogue. |
| SkillMD | Toolchain to lint, search, install and publish SKILL.md files. |
| `Open-Dot-Agents/SKILL.md` | Explains the format's progressive-disclosure model: the agent first sees name/description metadata and loads the full skill only when it matches. |
| `agent-skills-hub`, `data-scientist` skill | A general reference for time-series and statistical workflows. |
| GeoMaster | A more specific real skill covering CRS alignment, geospatial time series, GeoPandas/Rasterio/PyProj and scientific GIS. |

Do not adopt these as-is. Review their license and provenance first, and use them as **design patterns** for our AIS-specific skills.

### 8.2 Our proposed skills (DRAFTS)

> These names are **proposals for this repo**. They have not been confirmed as published AIS-specific `SKILL.md` packages under these names.

| Skill | Scope |
|---|---|
| `ais-data-quality` | ITU message semantics, sentinel/range validation, duplicated timestamps, MMSI split/merge, detection of impossible speeds and turns, gap annotation. |
| `ais-gap-benchmark` | Controllable MCAR / MAR-like / coverage-block gap generator, enforcement of vessel/trip/time splits, leakage audit. |
| `maritime-geodesy` | WGS-84 geodesics, bearing, cross-track error, local ENU/UTM transformations, antimeridian handling. |
| `vessel-motion-models` | CV/CA/CTRV, Kalman/EKF/UKF/IMM smoothing, bidirectional smoothing, calibration of process and measurement covariances. |
| `trajectory-imputation-baselines` | Linear, geodesic interpolation, cubic spline, kinematic interpolation, GP, historical-route baselines. |
| `maritime-graph-imputation` | H3/Geohash traffic graphs, directional edges, route priors, channel/water constraints, shortest-path smoothing. |
| `trajectory-imputation-evaluator` | Geodesic error, DTW, Hausdorff/cross-track, kinematic violations, uncertainty calibration, reporting stratified by gap. |
| `paper-to-reproduction` | DOI/arXiv verification, mapping paper to code, capturing dataset version and license, locking the environment, tracking reproduction status. |

### 8.3 Skill folder layout

Follow the common Agent Skills pattern:

```
skills/<skill-name>/
├── SKILL.md        # required: YAML frontmatter (name, description) + procedure
├── references/     # optional: background docs loaded on demand
├── scripts/        # optional: executable helpers
├── examples/       # optional
└── assets/         # optional
```

---

## 9. Repository layout

Because the tech stack is not fixed yet, the knowledge base is built around **Markdown + YAML/JSON metadata + BibTeX**, which is the most portable option.

```text
knowledge/
├── README.md                  # this guide
├── taxonomy.md
├── glossary.md
├── sources/
│   ├── catalog.yaml           # one structured record per source
│   ├── papers.bib
│   ├── books.bib
│   ├── standards.bib
│   └── datasets.yaml          # dataset snapshot manifests
├── direct/
│   ├── classical-interpolation/
│   ├── kinematic/
│   ├── kalman-state-space/
│   ├── historical-route/
│   ├── graph/
│   ├── multimodal/
│   ├── knowledge-driven/
│   ├── deep-learning/         # AIS-specific learned imputation (BiLSTM, U-Net, diffusion, ensembles)
│   └── unsorted/              # direct sources whose method family is not yet read
├── neighbor/
│   ├── missing-data/
│   ├── irregular-time-series/
│   ├── state-space/           # filtering/smoothing theory
│   ├── gaussian-process/
│   ├── deep-imputation/
│   ├── diffusion/
│   ├── spatial-trajectories/
│   ├── general-ml/            # gradient boosting, Isolation Forest, TFT, ...
│   └── mlops-xai/             # drift detection, experiment tracking, explainability
├── fisheries/                 # Modules B and C: behaviour, violations, effort, catch
│   ├── going-dark/
│   ├── activity-detection/
│   ├── gear-classification/
│   ├── anomaly-violation/
│   └── effort-catch/
├── maritime/
│   ├── ais-standard/
│   ├── data-quality/
│   ├── navigation-constraints/
│   └── geodesy/
├── evaluation/
│   ├── gap-taxonomy.md
│   ├── split-policy.md
│   ├── metrics.md
│   └── benchmark-protocol.md
├── implementations/
│   ├── github-catalog.yaml
│   └── reproduction-status.md
└── skills/
    ├── README.md
    ├── ais-data-quality/
    │   └── SKILL.md
    ├── maritime-geodesy/
    │   └── SKILL.md
    ├── ais-gap-benchmark/
    │   └── SKILL.md
    └── trajectory-imputation-evaluator/
        └── SKILL.md
```

Each topic folder has a `README.md` index generated from `sources/catalog.yaml`. Edit the catalog first, then update the index.

**Do not copy source PDFs into the repo.** Keep the bibliographic metadata, DOI/arXiv ID, official landing page and open-access status. Only consider adding datasets, code or artifacts to the repo when their license explicitly allows redistribution. "Free to read on the web" and "redistributable in our repo" are **not** the same thing. GPML is one example: it is free to read online but copyright belongs to MIT Press. NOAA AIS data, by contrast, is explicitly CC0.

---

## 10. Source catalog schema (`sources/catalog.yaml`)

A catalog entry is not just a citation. It turns a paper into a unit of knowledge that can be implemented. Example of the format:

```yaml
id: magnussen-2023-daistin
title: "DAISTIN: A Data-Driven AIS Trajectory Interpolation Method"
kind: paper                 # paper | book | standard | dataset | repo
relation: direct            # direct | neighbor | background
priority: A                 # A | A- | B+ | B
year: 2023

identifiers:
  doi: "10.1145/3609956.3609961"
  arxiv: null

problem:
  task: trajectory_imputation
  gap_type: contiguous
  bidirectional_context: true
  irregular_sampling: true

method:
  family: graph_historical_prior
  spatial_index: null
  uses_history: true
  probabilistic: false
  maritime_constraints:
    - historical_traffic_structure

evaluation:
  synthetic_masking: true
  metrics: []
  leakage_notes: "Check train/test route overlap before reproduction."

artifacts:
  paper_open_access: unknown
  code_url: null
  data_url: null

license:
  paper: publisher_copyright
  code: null
  data: null

verification:
  metadata_source: "publisher_or_institutional_record"
  verified_on: "2026-12-01"

notes:
  - "Direct AIS signal-gap interpolation paper."
```

### 10.1 Required fields beyond the example

Every record should also carry these fields. They make it fast to re-scan the literature months later, and they show that methods like DAISTIN, AISClean, HABIT and TrajImpMC differ in historical-data use, multimodality and gap setup, not only in model architecture.

| Field | Purpose |
|---|---|
| `code_available` | Is there official or reference code? |
| `dataset_available` | Is the evaluation data obtainable? |
| `license_verified` | Have the paper, code and data licenses each been checked? |
| `reproduced` | Have we reproduced the results (`no` / `partial` / `yes`)? |
| `uses_future_endpoint` | Does the method use the right-hand (future) gap endpoint? This separates imputation from forecasting. |
| `gap_generation` | How the paper generates gaps (random points, contiguous, real gaps, …). |
| `split_unit` | point / trip / vessel / time / region. |
| `geodesic_metric` | Are errors computed geodesically? |
| `physical_constraints` | Which kinematic or navigational constraints are applied? |

In `catalog.yaml`, the gap-filling fields (`uses_future_endpoint` … `physical_constraints`, plus `code_available`, `dataset_available`, `reproduced`) sit under an `assessment:` block on `direct/` sources, where `null` means "not yet assessed". `license_verified` (per paper/code/data) and `reproduced` apply to every source. Each record also has an `origin` field that says where the source came from.

### 10.2 BibTeX conventions

- The **publisher's metadata is the source of truth**.
- DOIs entered by hand are validated automatically in CI.
- Use keys of the form `<firstauthor><year><shortname>`.

Example entries (checked against institutional/publisher records during the design research):

```bibtex
@inproceedings{magnussen2023daistin,
  author    = {Magnussen, Búgvi Benjamin and Bläser, Nikolaj and Lu, Hua},
  title     = {DAISTIN: A Data-Driven AIS Trajectory Interpolation Method},
  booktitle = {Proceedings of the 18th International Symposium on Spatial and Temporal Data},
  year      = {2023},
  pages     = {75--84},
  publisher = {Association for Computing Machinery},
  doi       = {10.1145/3609956.3609961}
}

@article{liang2024aisclean,
  author  = {Liang, Maohan and Su, Jianlong and Liu, Ryan Wen and Lam, Jasmine Siu Lee},
  title   = {AISClean: AIS data-driven vessel trajectory reconstruction under uncertain conditions},
  journal = {Ocean Engineering},
  volume  = {306},
  pages   = {117987},
  year    = {2024},
  doi     = {10.1016/j.oceaneng.2024.117987}
}

@article{guo2021kinematic,
  author  = {Guo, Shaoqing and Mou, Junmin and Chen, Linying and Chen, Pengfei},
  title   = {Improved kinematic interpolation for AIS trajectory reconstruction},
  journal = {Ocean Engineering},
  volume  = {234},
  pages   = {109256},
  year    = {2021},
  doi     = {10.1016/j.oceaneng.2021.109256}
}
```

---

## 11. `AGENTS.md` and `SKILL.md` integration

- **`AGENTS.md`** (repo root) stays **short** and defines how the knowledge base is used:
  - do not confuse AIS imputation with prediction
  - do not use naive Euclidean error on lat/lon
  - when adding a new method, run the linear/geodesic, Kalman/kinematic and historical-graph baselines
  - do not accept a benchmark result before it passes the train/test leakage audit
  - verify paper, code and dataset licenses separately
- **`SKILL.md`** files turn one of these rules into a **repeatable procedure**. The progressive-disclosure model of Agent Skills supports this split: rules live in `AGENTS.md`, procedures live in skills.

Example `skills/ais-gap-benchmark/SKILL.md` starting point:

```markdown
---
name: ais-gap-benchmark
description: >
  Build leakage-resistant benchmarks for AIS vessel trajectory imputation,
  including contiguous gap generation, vessel/trip/time splits, gap-regime
  stratification, and geodesic evaluation.
---

# AIS Gap Benchmark

Use this skill for trajectory imputation experiments, not future-only forecasting.

## Required checks

1. Preserve an untouched ground-truth trajectory.
2. Create contiguous masks after the train/test split.
3. Never let masked ground-truth points enter historical-route indexes.
4. Report results by gap duration and navigation regime.
5. Compute position errors geodesically in metres.
6. Record dataset snapshot, filtering rules, seed, split manifest and code commit.
```

---

## 12. Roadmap: baselines first

Don't build a large deep-learning collection in the first iteration. The direct AIS reconstruction literature has strong classical and graph methods, and current papers still compare against them, so building baselines first lowers research risk.

**Reading and development order:**

1. AIS standard + geodesy
2. Linear/geodesic interpolation, kinematic interpolation, Kalman/IMM smoother
3. Historical graph methods (DAISTIN, HABIT)
4. GP and irregular-time continuous models (Latent ODE)
5. BRITS / CSDI / diffusion
6. VISTA / LLM-based approaches

### Milestone 1: Baseline harness

On **NOAA MarineCadastre or Danish AIS**, using one shared leakage-free benchmark harness, run at least one method from each family:
`geodesic-linear`, `cubic/spline`, `kinematic`, `Kalman/RTS or IMM`, `GP`, `historical-graph`.

### Milestone 2: Realistic gap generator

Beyond uniform random missingness, add:

- contiguous receiver outages
- dropout at the edge of coverage
- reception loss in high-density traffic
- gaps that depend on motion state

Combine the ITU reporting schedule with the observed distribution of intervals between messages, so that synthetic gaps do not drift away from real AIS behaviour. *(This is our design proposal. It builds on the reporting schedule defined in the standard and on what AIS reconstruction papers observe about irregular and missing data.)*

### Milestone 3: Probabilistic and deep models

Once the uncertainty-aware GP baseline is in place, adapt BRITS-, Latent ODE- and CSDI-like models. Keep `Δt`, SOG, COG, heading, vessel type and, where possible, channel/traffic context in the model input. For diffusion methods, uncertainty calibration is part of the benchmark, not just point RMSE.

### Milestone 4: Repair provenance

For every imputed point or segment, store:

| Field | Content |
|---|---|
| `method` | Method name and configuration |
| `observed_endpoints` | The left and right AIS reports used |
| `historical_references` | Historical tracks or graph paths used as priors |
| `constraints_applied` | Physical and navigational constraints enforced |
| `uncertainty` | Uncertainty estimate (interval, covariance, samples) |
| `rejected_alternatives` | Candidate fills that were considered and rejected |
| `model_version` | Model/code version |
| `source_snapshot` | Dataset manifest ID |

VISTA (2026) emphasises producing queryable repair provenance alongside the reconstruction. We can implement the same idea **without an LLM**, as a deterministic provenance schema.

---

## 13. Guiding principle

The core of this knowledge base is not a "paper collection". It is a chain:

```
evidence → algorithm → implementation → data → license → benchmark → result → provenance
```

With this chain in place, when a new paper arrives the question is not "does it look good?" but:

> **In which gap regime, under which split, with which prior and physical constraints, on which licensed data, and against which baseline is it actually better?**

---

## Appendix: Checklist for adding a new source

- [ ] The source is real. The DOI, arXiv ID or ISBN resolves to the right title and authors.
- [ ] `relation` (`direct` / `neighbor` / `background`) and `priority` are set.
- [ ] The concept-hierarchy level is tagged (reconstruction / smoothing / interpolation / prediction).
- [ ] `uses_future_endpoint` is set, which shows whether this is imputation or forecasting.
- [ ] `gap_generation`, `split_unit` and `geodesic_metric` are recorded from the paper's experiments.
- [ ] Paper, code and data licenses are recorded **separately**, and `license_verified` is set.
- [ ] Metadata and a link only. No PDF, and no third-party code without a license review and a team decision.
- [ ] A BibTeX entry has been added to the right `.bib` file.
- [ ] The `verification` block records where the metadata was checked and when.
