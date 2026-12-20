"""Copy result figures into docs/ so the GitHub Pages site shows the latest benchmark.

    python scripts/build_site.py
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIGS = ["success_rate.png", "time_to_find.png", "design_rule_collapse.png", "speed_vs_lag_infotaxis.png",
        "speed_vs_lag_infotaxis_aware.png", "safe_speed_rule.png", "estimate_error.png", "path_efficiency.png",
        "robustness.png", "plume_snapshot.png", "intermittency.png", "speed_vs_lag_rat.png",
        "speed_vs_lag_rat_aware.png", "speed_vs_lag_moth.png"]

dst = ROOT / "docs" / "figures"
dst.mkdir(parents=True, exist_ok=True)
for f in FIGS:
    src = ROOT / "results" / "figures" / f
    if src.exists():
        shutil.copy(src, dst / f)
        print("copied", f)
