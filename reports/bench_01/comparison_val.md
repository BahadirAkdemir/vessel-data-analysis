# Module A benchmark: val tasks, mode `strict`

Errors in metres (geodesic, WGS-84). ADE: mean error over the hidden points of a task. CI: 95% vessel bootstrap of the mean ADE. P95: 95th percentile of task ADE. Beats line: share of the same tasks on which the method has a lower ADE than the geodesic line. Speed: share of tasks whose predicted path needs > 30 kn. Land: share of tasks with a predicted point on land. Cover95 and NLL only for methods that return a covariance: share of hidden points inside the predicted 95% ellipse (calibrated: 95%), and the mean negative log-likelihood per point (lower is better).

| Regime | Class | Method | Tasks | Vessels | Mean ADE (CI) | Median ADE | P95 ADE | RMSE | Beats line | Speed | Land | Cover95 | NLL |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fishing | short | hermite | 500 | 42 | 70 (59-82) | 27 | 274 | 128 | 62% | 0.0% | 0.0% | - | - |
| fishing | short | kalman_rts | 500 | 42 | 69 (59-82) | 27 | 269 | 126 | 62% | 0.0% | 0.0% | 93.5% | 11.72 |
| fishing | short | linear_geodesic | 500 | 42 | 114 (95-136) | 39 | 517 | 226 | 0% | 0.0% | 0.0% | - | - |
| fishing | medium | hermite | 500 | 43 | 290 (239-349) | 163 | 949 | 586 | 74% | 0.0% | 0.0% | - | - |
| fishing | medium | kalman_rts | 500 | 43 | 290 (239-349) | 166 | 935 | 584 | 75% | 0.0% | 0.0% | 94.8% | 14.13 |
| fishing | medium | linear_geodesic | 500 | 43 | 517 (440-601) | 298 | 1,669 | 932 | 0% | 0.0% | 0.0% | - | - |
| fishing | long | hermite | 500 | 43 | 1,404 (1,254-1,575) | 1,096 | 3,788 | 2,414 | 75% | 0.0% | 0.2% | - | - |
| fishing | long | kalman_rts | 500 | 43 | 1,403 (1,254-1,575) | 1,103 | 3,707 | 2,406 | 74% | 0.0% | 0.2% | 96.5% | 16.77 |
| fishing | long | linear_geodesic | 500 | 43 | 2,297 (2,097-2,477) | 2,049 | 5,188 | 3,492 | 0% | 0.0% | 0.6% | - | - |
| random | short | hermite | 500 | 74 | 101 (82-124) | 35 | 400 | 193 | 56% | 0.0% | 0.0% | - | - |
| random | short | kalman_rts | 500 | 74 | 99 (81-121) | 36 | 392 | 191 | 59% | 0.0% | 0.0% | 87.7% | 12.71 |
| random | short | linear_geodesic | 500 | 74 | 152 (121-190) | 41 | 710 | 311 | 0% | 0.0% | 0.0% | - | - |
| random | medium | hermite | 500 | 73 | 371 (309-448) | 215 | 1,259 | 719 | 69% | 0.0% | 0.2% | - | - |
| random | medium | kalman_rts | 500 | 73 | 367 (307-442) | 211 | 1,237 | 715 | 70% | 0.0% | 0.2% | 90.3% | 14.72 |
| random | medium | linear_geodesic | 500 | 73 | 566 (501-640) | 297 | 1,835 | 1,040 | 0% | 0.0% | 0.2% | - | - |
| random | long | hermite | 500 | 76 | 1,485 (1,349-1,664) | 1,190 | 3,800 | 2,544 | 70% | 0.0% | 0.8% | - | - |
| random | long | kalman_rts | 500 | 76 | 1,479 (1,343-1,652) | 1,195 | 3,861 | 2,530 | 70% | 0.0% | 0.8% | 94.8% | 17.08 |
| random | long | linear_geodesic | 500 | 76 | 2,242 (2,059-2,451) | 1,842 | 5,550 | 3,544 | 0% | 0.0% | 0.4% | - | - |

Code version of each result: `hermite` 980f2d3, `kalman_rts` eaa81a4, `linear_geodesic` 980f2d3
