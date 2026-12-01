# Fisheries: behaviour, violations, effort and catch

The project goes beyond gap filling. In the BAGİS–SÜBİS pipeline, the repaired track (Module A) feeds:

- **Module B:** fishing behaviour, gear and violation detection
- **Module C:** fishing effort, fleet density and catch estimation

This branch holds the literature for those modules. It uses the same catalog schema and verification rules as the rest of the knowledge base ([`../README.md`](../README.md)).

```
raw AIS track ──► Module A: gap repair ──► Module B: behaviour & violations ──► Module C: fleet density & catch
                  (direct/, neighbor/)      (fisheries/activity-detection,      (fisheries/effort-catch)
                                             gear-classification,
                                             anomaly-violation, going-dark)
```

| Folder | Topic | Sources |
|---|---|---|
| [`going-dark/`](going-dark/README.md) | Intentional and accidental AIS gaps of fishing vessels: where, why, legality | 4 |
| [`activity-detection/`](activity-detection/README.md) | Fishing vs transit vs stop from tracks | 8 |
| [`gear-classification/`](gear-classification/README.md) | Gear type from movement | 5 |
| [`anomaly-violation/`](anomaly-violation/README.md) | Suspicious behaviour, IUU detection, monitoring near protected areas | 9 |
| [`effort-catch/`](effort-catch/README.md) | Effort maps, hotspots, CPUE and catch estimation | 10 |

## How `relation` is used in this branch

| Value | Meaning here |
|---|---|
| `direct` | Addresses the fisheries task itself (fishing detection, gear, IUU, effort, catch) on vessel-tracking data |
| `neighbor` | A general maritime or ML method that transfers to the task |
| `background` | Legal, policy or method reports and datasets |

Fisheries datasets (GFW, EFFKG, ICES, EMODnet, Natura 2000) are recorded in [`../sources/datasets.yaml`](../sources/datasets.yaml).
