"""Benchmark all strategies over randomized trials.

    python scripts/run_benchmark.py --trials 100

Every strategy sees exactly the same scenarios (same seeds -> same leak
position, start, wind and turbulence). Writes results/benchmark.csv,
results/benchmark_summary.md and plots in results/figures/.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from leaksim.batch import run_many  # noqa: E402
from leaksim.report import benchmark_figures, summarize  # noqa: E402
from leaksim.sim import load_config  # noqa: E402

ALL = ["random", "gradient", "moth", "moth_aware", "infotaxis", "infotaxis_aware"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--strategies", nargs="+", default=ALL)
    ap.add_argument("--config", default=None)
    ap.add_argument("--out", default=str(ROOT / "results"))
    ap.add_argument("--seed0", type=int, default=1000)
    args = ap.parse_args()
    cfg = load_config(args.config)
    out = Path(args.out)
    (out / "figures").mkdir(parents=True, exist_ok=True)
    jobs = [(cfg, s, args.seed0 + i, {}, {}) for s in args.strategies for i in range(args.trials)]
    print(f"Running {len(jobs)} trials ...")
    df = pd.DataFrame(run_many(jobs))
    df.to_csv(out / "benchmark.csv", index=False)
    table = summarize(df)
    (out / "benchmark_summary.md").write_text(table.to_markdown(index=False) + "\n")
    print(table.to_string(index=False))
    benchmark_figures(df, out / "figures")

    # Robustness sweeps: turbulence and sensor noise (smaller trial count).
    n = max(10, args.trials // 3)
    sweeps = {"wind.turbulence": [0.005, 0.02, 0.08], "sensor.noise_std": [0.0, 0.05, 0.15],
              "wind.drift_std_deg": [5.0, 15.0, 40.0]}
    rows = []
    for key, vals in sweeps.items():
        for v in vals:
            c = load_config(args.config, {key: v})
            rows += [dict(r, sweep=key, value=v) for r in run_many(
                [(c, s, args.seed0 + i, {}, {}) for s in args.strategies for i in range(n)], progress=False)]
            print(f"  sweep {key}={v} done", flush=True)
    sw = pd.DataFrame(rows)
    sw.to_csv(out / "robustness.csv", index=False)
    from leaksim.report import robustness_figure
    robustness_figure(sw, out / "figures" / "robustness.png")


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
