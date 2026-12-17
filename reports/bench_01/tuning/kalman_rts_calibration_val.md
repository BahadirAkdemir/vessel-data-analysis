# Calibrating `kalman_rts` on validation tasks (mode `strict`, 24,680 hidden points)

cov_scale multiplies the predicted covariance. Coverage: share of hidden points inside the 95% ellipse (calibrated: 0.95). NLL: mean negative log-likelihood per point (lower is better).

| Candidate | cov_scale | Coverage | NLL | fishing long (cov / NLL) | fishing medium (cov / NLL) | fishing short (cov / NLL) | random long (cov / NLL) | random medium (cov / NLL) | random short (cov / NLL) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| raw | 1 | 0.999 | 18.091 | 1.000 / 18.85 | 0.999 / 16.04 | 1.000 / 13.49 | 0.999 / 18.99 | 0.997 / 16.16 | 0.990 / 13.59 |
| NLL-optimal | 0.07045 | 0.926 | 16.368 | 0.943 / 16.90 | 0.926 / 14.30 | 0.905 / 11.71 | 0.929 / 17.26 | 0.874 / 15.03 | 0.840 / 13.08 |
| 95%-exact | 0.09906 | 0.950 | 16.420 | 0.966 / 17.03 | 0.948 / 14.36 | 0.932 / 11.78 | 0.953 / 17.31 | 0.908 / 14.90 | 0.871 / 12.75 |

Code version: `eaa81a4`
