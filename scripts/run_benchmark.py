"""Benchmark all strategies over randomized trials.

    python scripts/run_benchmark.py --trials 100
    python scripts/run_benchmark.py --trials 100 --strategies rat rat_aware --append   # add strategies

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
from leaksim.viz import ORDER  # noqa: E402

ALL = ["random", "gradient", "moth", "moth_aware", "rat", "rat_aware", "infotaxis", "infotaxis_aware"]


def merge_existing(df, path, args):
    """With --append, add the rows of strategies that were not rerun, in canonical order."""
    if args.append and path.exists():
        old = pd.read_csv(path)
        df = pd.concat([old[~old.strategy.isin(args.strategies)], df], ignore_index=True)
    rank = {s: i for i, s in enumerate(ORDER)}
    return df.sort_values("strategy", key=lambda c: c.map(rank), kind="stable").reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--strategies", nargs="+", default=ALL)
    ap.add_argument("--config", default=None)
    ap.add_argument("--out", default=str(ROOT / "results"))
    ap.add_argument("--seed0", type=int, default=1000)
    ap.add_argument("--append", action="store_true",
                    help="keep existing results for strategies not listed and only run the listed ones")
    args = ap.parse_args()
    cfg = load_config(args.config)
    out = Path(args.out)
    (out / "figures").mkdir(parents=True, exist_ok=True)
    jobs = [(cfg, s, args.seed0 + i, {}, {}) for s in args.strategies for i in range(args.trials)]
    print(f"Running {len(jobs)} trials ...")
    df = pd.DataFrame(run_many(jobs))
    df = merge_existing(df, out / "benchmark.csv", args)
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
    sw = merge_existing(sw, out / "robustness.csv", args)
    sw.to_csv(out / "robustness.csv", index=False)
    from leaksim.report import robustness_figure
    robustness_figure(sw, out / "figures" / "robustness.png")


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
