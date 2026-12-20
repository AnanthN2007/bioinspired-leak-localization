"""Central analysis: how sensor response time limits safe robot speed.

    python scripts/run_sweep.py --trials 20

Every trial gets the same travel-distance budget (default 150 m), so speed
cannot buy extra coverage. Runs a grid of robot speed x sensor rise time constant (the recovery time
constant is kept at 3x the rise time, as for typical MOX sensors) for the
moth and infotaxis strategies and their sensor-aware variants. Produces a
success-rate heatmap per strategy and fits a design rule

    v_safe(tau) = L / tau**alpha      (alpha ~ 1 means  v * tau <= L)

where v_safe is the highest speed that still achieves at least 90% of the
best success rate seen for that sensor. Writes results/sweep.csv,
results/design_rule.md and results/figures/speed_vs_lag_*.png.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from leaksim.batch import run_many  # noqa: E402
from leaksim.report import INK, INK2, _style, plt, sweep_heatmap  # noqa: E402
from leaksim.sim import load_config  # noqa: E402
from leaksim.viz import COLORS, LABELS, ORDER  # noqa: E402

SPEEDS = [0.25, 0.5, 1.0, 1.5, 2.0, 3.0]
TAUS = [0.25, 0.5, 1.0, 2.0, 4.0, 8.0]


def safe_speed(speeds, rates, frac=0.9):
    """Highest speed whose success is >= frac * best, interpolating past the drop."""
    rates = np.asarray(rates)
    target = frac * rates.max()
    ok = np.where(rates >= target)[0]
    j = ok.max()
    if j == len(speeds) - 1:
        return speeds[-1], True  # never dropped within the tested range (censored)
    # linear interpolation between the last good and the next point
    r0, r1 = rates[j], rates[j + 1]
    if r0 == r1:
        return speeds[j], False
    f = (r0 - target) / (r0 - r1)
    return speeds[j] + f * (speeds[j + 1] - speeds[j]), False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=20)
    ap.add_argument("--strategies", nargs="+", default=["moth", "moth_aware", "rat", "rat_aware", "infotaxis", "infotaxis_aware"])
    ap.add_argument("--out", default=str(ROOT / "results"))
    ap.add_argument("--seed0", type=int, default=5000)
    ap.add_argument("--distance", type=float, default=150.0, help="travel budget per trial [m]")
    ap.add_argument("--append", action="store_true",
                    help="keep existing results for strategies not listed and only run the listed ones")
    args = ap.parse_args()
    out = Path(args.out)
    (out / "figures").mkdir(parents=True, exist_ok=True)

    jobs = []
    for tau in TAUS:
        for v in SPEEDS:
            # Equal travel budget for every speed, so a faster robot gains nothing from
            # covering more ground: any change in success is due to sensing at speed.
            cfg = load_config(overrides={"robot.speed": v, "sensor.tau_rise": tau, "sensor.tau_decay": 3 * tau,
                                         "trial.max_time": args.distance / v})
            for s in args.strategies:
                for i in range(args.trials):
                    jobs.append((cfg, s, args.seed0 + i, {}, {"speed": v, "tau": tau}))
    print(f"Running {len(jobs)} trials ...")
    df = pd.DataFrame(run_many(jobs))
    if args.append and (out / "sweep.csv").exists():
        old = pd.read_csv(out / "sweep.csv")
        df = pd.concat([old[~old.strategy.isin(args.strategies)], df], ignore_index=True)
    rank = {s: i for i, s in enumerate(ORDER)}
    df = df.sort_values("strategy", key=lambda c: c.map(rank), kind="stable").reset_index(drop=True)
    df.to_csv(out / "sweep.csv", index=False)
    strategies = list(dict.fromkeys(df.strategy))

    lines = ["# Design rule: sensor response time vs safe robot speed\n",
             f"Grid: speeds {SPEEDS} m/s x rise time constants {TAUS} s (recovery = 3x rise), "
             f"{args.trials} trials per cell per strategy.\n",
             "`v_safe` = highest speed reaching at least 90% of the best success rate for that sensor.\n"]
    fits = {}
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for s in strategies:
        g = df[df.strategy == s]
        table = g.pivot_table(index="tau", columns="speed", values="success", aggfunc="mean").loc[TAUS, SPEEDS].values
        vs, cens = zip(*[safe_speed(SPEEDS, table[i]) for i in range(len(TAUS))])
        vs = np.array(vs)
        cens = np.array(cens)
        use = ~cens
        if use.sum() >= 2:
            slope, icpt = np.polyfit(np.log(np.array(TAUS)[use]), np.log(vs[use]), 1)
            alpha, L = -slope, float(np.exp(icpt))
        else:
            alpha, L = np.nan, np.nan
        prod = vs[use] * np.array(TAUS)[use]
        fits[s] = {"alpha": float(alpha), "L": L, "v_tau_median": float(np.median(prod)) if len(prod) else np.nan,
                   "v_safe": dict(zip(map(str, TAUS), map(float, vs))), "censored": dict(zip(map(str, TAUS), map(bool, cens)))}
        rule = (lambda t, L=L, a=alpha: L / t ** a) if np.isfinite(L) else None
        sweep_heatmap(table, SPEEDS, TAUS, out / "figures" / f"speed_vs_lag_{s}.png",
                      f"{LABELS.get(s, s)}: success rate [%]", rule=rule)
        ax.plot(np.array(TAUS)[use], vs[use], "o-", color=COLORS[s], lw=2, ms=7, label=LABELS.get(s, s))
        if cens.any():
            ax.plot(np.array(TAUS)[cens], vs[cens], "^", color=COLORS[s], ms=8, mfc="white")
        lines.append(f"\n## {LABELS.get(s, s)}\n")
        lines.append("| tau_rise [s] | " + " | ".join(f"{v:g} m/s" for v in SPEEDS) + " | v_safe [m/s] |")
        lines.append("|---" * (len(SPEEDS) + 2) + "|")
        for i, t in enumerate(TAUS):
            vtxt = f">= {vs[i]:.2f}" if cens[i] else f"{vs[i]:.2f}"
            lines.append(f"| {t:g} | " + " | ".join(f"{100 * x:.0f}%" for x in table[i]) + f" | {vtxt} |")
        if np.isfinite(L):
            lines.append(f"\nFit: **v_safe = {L:.2f} / tau^{alpha:.2f}** (median v*tau = {fits[s]['v_tau_median']:.2f} m)\n")
        else:
            lines.append("\nToo few uncensored points to fit a rule in this speed range.\n")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("sensor rise time constant τ [s]")
    ax.set_ylabel("safe speed v_safe [m/s]")
    ax.set_title("Safe speed vs sensor lag (open triangles: no drop within tested speeds)", color=INK, loc="left", fontsize=10)
    ax.legend(fontsize=8, frameon=False)
    _style(ax)
    fig.tight_layout()
    fig.savefig(out / "figures" / "safe_speed_rule.png", dpi=150)
    plt.close(fig)
    # Collapse: if lag is what limits speed, success should depend on the product
    # v * tau (distance travelled during one sensor time constant). Fit
    #   success = s_max / (1 + (v*tau / L50)**k)
    # and report L80, the v*tau at which success falls to 80% of s_max.
    from scipy.optimize import curve_fit
    fig, ax = plt.subplots(figsize=(7, 4.5))
    lines.append("\n## Pooled design rule (success vs v*tau)\n")
    lines.append("| strategy | s_max | L50 [m] | k | L80 [m] -> keep v*tau below this |")
    lines.append("|---|---|---|---|---|")
    for s in strategies:
        g = df[df.strategy == s].groupby(["tau", "speed"]).success.mean().reset_index()
        prod = (g.tau * g.speed).values
        y = g.success.values
        ax.plot(prod, 100 * y, "o", color=COLORS[s], ms=5, alpha=0.6)
        try:
            f = lambda x, smax, L50, k: smax / (1 + (x / L50) ** k)  # noqa: E731
            (smax, L50, k), _ = curve_fit(f, prod, y, p0=[y.max(), 3.0, 2.0],
                                          bounds=([0, 0.01, 0.3], [1, 1000, 10]))
            L80 = L50 * 0.25 ** (1 / k)
            xx = np.logspace(np.log10(prod.min()), np.log10(prod.max()), 100)
            ax.plot(xx, 100 * f(xx, smax, L50, k), "-", color=COLORS[s], lw=2, label=f"{LABELS.get(s, s)} (L80={L80:.1f} m)")
            fits[s].update(pooled_smax=float(smax), L50=float(L50), k=float(k), L80=float(L80))
            lines.append(f"| {LABELS.get(s, s)} | {100 * smax:.0f}% | {L50:.2f} | {k:.2f} | {L80:.2f} |")
        except Exception as e:  # noqa: BLE001
            lines.append(f"| {LABELS.get(s, s)} | fit failed: {e} | | | |")
    ax.set_xscale("log")
    ax.set_xlabel("v · τ  (distance travelled per sensor time constant) [m]")
    ax.set_ylabel("success rate [%]")
    ax.set_ylim(0, 105)
    ax.set_title("Success collapses onto v·τ: the sensor-lag design rule", color=INK, loc="left", fontsize=10)
    ax.legend(fontsize=8, frameon=False, loc="lower left")
    _style(ax)
    fig.tight_layout()
    fig.savefig(out / "figures" / "design_rule_collapse.png", dpi=150)
    plt.close(fig)

    (out / "design_rule.md").write_text("\n".join(lines) + "\n")
    (out / "design_rule.json").write_text(json.dumps(fits, indent=2))
    print("\n".join(lines))


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
