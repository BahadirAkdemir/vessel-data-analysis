# Module A benchmark: test tasks, mode `strict`

Errors in metres (geodesic, WGS-84). ADE: mean error over the hidden points of a task. CI: 95% vessel bootstrap of the mean ADE. P95: 95th percentile of task ADE. Beats line: share of the same tasks on which the method has a lower ADE than the geodesic line. Speed: share of tasks whose predicted path needs > 30 kn. Land: share of tasks with a predicted point on land. Cover95 and NLL only for methods that return a covariance: share of hidden points inside the predicted 95% ellipse (calibrated: 95%), and the mean negative log-likelihood per point (lower is better).

| Regime | Class | Method | Tasks | Vessels | Mean ADE (CI) | Median ADE | P95 ADE | RMSE | Beats line | Speed | Land | Cover95 | NLL |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fishing | short | hermite | 500 | 51 | 74 (59-95) | 23 | 331 | 149 | 65% | 0.0% | 0.0% | - | - |
| fishing | short | kalman_rts | 500 | 51 | 73 (59-96) | 24 | 319 | 149 | 64% | 0.0% | 0.0% | - | - |
| fishing | short | linear_geodesic | 500 | 51 | 122 (100-156) | 32 | 589 | 246 | 0% | 0.0% | 0.0% | - | - |
| fishing | medium | hermite | 500 | 46 | 279 (235-341) | 145 | 924 | 555 | 75% | 0.0% | 0.0% | - | - |
| fishing | medium | kalman_rts | 500 | 46 | 281 (236-342) | 144 | 914 | 551 | 76% | 0.0% | 0.0% | - | - |
| fishing | medium | linear_geodesic | 500 | 46 | 515 (456-600) | 250 | 1,716 | 959 | 0% | 0.0% | 0.0% | - | - |
| fishing | long | hermite | 500 | 40 | 1,478 (1,349-1,657) | 1,162 | 3,932 | 2,625 | 72% | 0.0% | 1.0% | - | - |
| fishing | long | kalman_rts | 500 | 40 | 1,468 (1,341-1,645) | 1,146 | 3,955 | 2,608 | 72% | 0.0% | 1.0% | - | - |
| fishing | long | linear_geodesic | 500 | 40 | 2,244 (2,114-2,373) | 2,069 | 5,530 | 3,556 | 0% | 0.0% | 0.8% | - | - |
| random | short | hermite | 500 | 76 | 89 (74-106) | 32 | 370 | 162 | 57% | 0.0% | 0.0% | - | - |
| random | short | kalman_rts | 500 | 76 | 87 (73-103) | 30 | 350 | 159 | 58% | 0.0% | 0.0% | - | - |
| random | short | linear_geodesic | 500 | 76 | 130 (108-158) | 36 | 664 | 275 | 0% | 0.0% | 0.0% | - | - |
| random | medium | hermite | 500 | 74 | 351 (309-403) | 198 | 1,114 | 713 | 66% | 0.0% | 0.2% | - | - |
| random | medium | kalman_rts | 500 | 74 | 349 (308-400) | 204 | 1,159 | 711 | 68% | 0.0% | 0.2% | - | - |
| random | medium | linear_geodesic | 500 | 74 | 569 (506-646) | 253 | 1,809 | 1,059 | 0% | 0.0% | 0.0% | - | - |
| random | long | hermite | 500 | 70 | 1,585 (1,419-1,755) | 1,203 | 4,437 | 2,853 | 68% | 0.0% | 1.6% | - | - |
| random | long | kalman_rts | 500 | 70 | 1,577 (1,417-1,746) | 1,167 | 4,486 | 2,843 | 68% | 0.0% | 1.8% | - | - |
| random | long | linear_geodesic | 500 | 70 | 2,272 (2,055-2,490) | 1,910 | 5,937 | 3,709 | 0% | 0.0% | 0.8% | - | - |

Code version of each result: `hermite` 5e77d08, `kalman_rts` 5e77d08, `linear_geodesic` 5e77d08
