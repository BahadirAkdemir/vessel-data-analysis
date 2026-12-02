"""All file locations come from configs/paths.yaml. No path is hard-coded anywhere else.

configs/paths.yaml is personal (git-ignored); configs/paths.example.yaml is the template.
"""
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "configs"
REPORTS_DIR = REPO_ROOT / "reports"


def load_config(name: str) -> dict:
    """Read configs/<name>.yaml and return it as a dict."""
    with open(CONFIG_DIR / f"{name}.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


if not (CONFIG_DIR / "paths.yaml").exists():
    raise FileNotFoundError(
        "configs/paths.yaml not found. Copy configs/paths.example.yaml to configs/paths.yaml "
        "and set raw_root and work_root for this computer (see README, Setup).")

_paths = load_config("paths")
RAW_ROOT = Path(_paths["raw_root"]).expanduser()    # read-only input data
WORK_ROOT = Path(_paths["work_root"]).expanduser()  # our derived data

if not RAW_ROOT.is_dir():
    raise FileNotFoundError(f"raw_root in configs/paths.yaml does not exist: {RAW_ROOT}")
if WORK_ROOT.resolve().is_relative_to(RAW_ROOT.resolve()):
    raise ValueError("work_root must not be inside raw_root: the raw data folder is read-only.")
AIS_DIR = RAW_ROOT / "ais_danimarka"
MANIFEST = AIS_DIR / "_manifest.tsv"


def work_dir(run_id: str) -> Path:
    """Folder for derived data of one run, created if missing. Never inside RAW_ROOT."""
    d = WORK_ROOT / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def figure_dir(run_id: str) -> Path:
    d = REPORTS_DIR / "figures" / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d
