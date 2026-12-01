# AGENTS.md

This repo is a research project on **AIS vessel trajectory imputation**: rebuilding the missing segment between two observed AIS reports.

The full knowledge-base design and rules are in [`knowledge/README.md`](knowledge/README.md). Read it before adding sources, methods, datasets or benchmarks.

## Rules

1. **Imputation ≠ forecasting.** Imputation uses context on both sides of the gap. Never mix the two in methods, protocols or wording.
2. **No Euclidean error on lat/lon.** Compute distances and errors geodesically on WGS-84, in metres (for example with GeographicLib).
3. **Baselines first.** Compare every new method against linear/geodesic interpolation, a kinematic or Kalman/IMM smoother, and a historical-graph method.
4. **No leakage.** Split by trip, vessel or time block, never by random AIS point. Generate masks after the split. Masked ground truth never enters historical-route indexes. A benchmark result is not accepted until it passes the leakage audit.
5. **Report by gap regime:** duration, motion state, sea/coast/port, traffic density, vessel type. Probabilistic methods also report NLL/CRPS and calibrated coverage.
6. **Verify licenses separately** for the paper, the code and the data. Store metadata and links, not PDFs. Do not copy GPL code into the repo without a team decision.
7. **Never fabricate** sources, DOIs, datasets, repositories or skills. Label unverified items and proposals as such.
8. **Record provenance** for every result: dataset snapshot, filtering rules, seed, split manifest, code commit.
