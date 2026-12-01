# Direct · Graph methods

Historical traffic represented as a graph (H3/Geohash cells, route graphs, A*). Gap endpoints are connected through feasible paths.

> Generated from [`sources/catalog.yaml`](../../sources/catalog.yaml) on 2026-12-01. The catalog is the master record: edit it first, then update this index.
> ✅ identifier verified · 📄 metadata from publisher PDF · ⚠️ not yet verified. Priority `—` = not yet rated.

| Priority | Source | Venue | Identifier | ✓ | Note |
|---|---|---|---|---|---|
| A | **Maritime pattern extraction and route reconstruction from incomplete AIS data** — Dobrkovic et al. (2018) | International Journal of Data Science and Analytics | [`10.1007/s41060-017-0092-8`](https://doi.org/10.1007/s41060-017-0092-8) | ✅ | Clusters AIS positions with a genetic algorithm into a directed route graph (with quad-tree preprocessing) that handles routes crossing regions with missing data; validated on Dutch inland waterways. *Licence: CC BY 4.0.* |
| A | **DAISTIN: A Data-Driven AIS Trajectory Interpolation Method** — Magnussen et al. (2023) | Proceedings of the 18th International Symposium on Spatial and Temporal Data | [`10.1145/3609956.3609961`](https://doi.org/10.1145/3609956.3609961) | ✅ | Builds a graph from historical AIS points and fills the gap in a data-driven way. Foundational for long gaps and route priors. |
| A | **Data-Driven Trajectory Imputation for Vessel Mobility Analysis** — Spiliopoulos et al. (2026) | OpenProceedings.org | [`10.48786/edbt.2026.55`](https://doi.org/10.48786/edbt.2026.55) | ✅ | HABIT: aggregate traffic graph over H3 cells plus shortest path; lightweight imputation for large data. |
| A | **Data-Driven Graph-Based Methods for In-Port AIS Vessel Trajectory Reconstruction** — Zaou et al. (2026) | Algorithms | [`10.3390/a19080692`](https://doi.org/10.3390/a19080692) | ✅ | Extends DAISTIN to direction-aware graph reconstruction inside ports; treats intervals >3 min as gaps. |
| — | **A Novel Trajectory Repairing Model Based on the Artificial Potential Field-Enhanced A* Algorithm for Small Coastal Vessels** — Yu et al. (2025) | Journal of Marine Science and Engineering | [`10.3390/jmse13071200`](https://doi.org/10.3390/jmse13071200) | ✅ |  |
