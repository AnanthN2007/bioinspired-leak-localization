"""Check that the plume is realistically intermittent and plot a snapshot.

    python scripts/plume_diagnostics.py

Saves results/figures/plume_snapshot.png and results/figures/intermittency.png:
concentration time series at points 2, 5, 10 and 15 m downwind of the leak and
the fraction of time each point is above the sensor threshold.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from leaksim.report import INK, _style, plt  # noqa: E402
from leaksim.sim import Simulation, load_config  # noqa: E402
from leaksim.viz import plume_snapshot  # noqa: E402


def main():
    out = ROOT / "results" / "figures"
    out.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    src = (5.2, 12.4)
    sim = Simulation(cfg, 3, source=src, wind_direction=0.0)
    plume_snapshot(sim, out / "plume_snapshot.png")
    dists = [2, 5, 10, 15]
    pts = [(src[0] + d, src[1]) for d in dists]
    T, dt = 120.0, 0.1
    series = []
    for _ in range(int(T / dt)):
        sim.wind.step(dt)
        sim.plume.step(dt)
        series.append([sim.plume.concentration(x, y) for x, y in pts])
    C = np.array(series)
    t = np.arange(len(C)) * dt
    thr = cfg["sensor"]["threshold_ppm"]
    fig, axes = plt.subplots(len(dists), 1, figsize=(9, 6.5), sharex=True)
    lines = []
    for ax, d, c in zip(axes, dists, C.T):
        ax.plot(t, c, color="#d35400", lw=0.9)
        ax.axhline(thr, color=INK, ls="--", lw=0.8)
        frac = (c > thr).mean()
        ax.set_ylabel(f"{d} m\n[ppm]")
        ax.text(0.99, 0.85, f"above threshold {100 * frac:.0f}% of the time", transform=ax.transAxes,
                ha="right", fontsize=8, color=INK)
        _style(ax)
        lines.append(f"{d} m downwind: mean {c.mean():.2f} ppm, peak {c.max():.1f} ppm, intermittency {frac:.2f}")
    axes[-1].set_xlabel("time [s]")
    axes[0].set_title("Concentration at fixed points downwind of the leak (dashed: detection threshold)", color=INK,
                      loc="left", fontsize=10)
    fig.tight_layout()
    fig.savefig(out / "intermittency.png", dpi=150)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
