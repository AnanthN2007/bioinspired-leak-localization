"""Summary tables and figures for benchmark and sweep results."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .viz import COLORS, LABELS, plt

INK = "#191919"
INK2 = "#666666"
GRID = "#e6e6e6"


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=INK2)
    ax.yaxis.label.set_color(INK2)
    ax.xaxis.label.set_color(INK2)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def wilson(k, n, z=1.96):
    if n == 0:
        return np.nan, np.nan
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def summarize(df):
    rows = []
    for s, g in df.groupby("strategy", sort=False):
        n = len(g)
        k = int(g.success.sum())
        lo, hi = wilson(k, n)
        ok = g[g.success]
        rows.append({
            "strategy": LABELS.get(s, s),
            "trials": n,
            "success %": f"{100 * k / n:.0f} [{100 * lo:.0f}-{100 * hi:.0f}]",
            "median time to find [s]": f"{ok.time.median():.0f}" if len(ok) else "-",
            "path efficiency": f"{ok.path_efficiency.mean():.2f}" if len(ok) else "-",
            "median estimate error [m]": f"{g.estimate_error.median():.1f}",
            "collisions / trial": f"{g.collisions.mean():.2f}",
            "median first detection [s]": f"{g.first_detection.median():.0f}",
        })
    return pd.DataFrame(rows)


def benchmark_figures(df, outdir):
    strats = list(dict.fromkeys(df.strategy))
    cols = [COLORS.get(s, "#888") for s in strats]
    labels = [LABELS.get(s, s).replace(" (", "\n(") for s in strats]

    # Success rate with 95% Wilson intervals.
    fig, ax = plt.subplots(figsize=(9, 4.2))
    rates, errs = [], [[], []]
    for s in strats:
        g = df[df.strategy == s]
        k, n = g.success.sum(), len(g)
        lo, hi = wilson(k, n)
        rates.append(100 * k / n)
        errs[0].append(100 * (k / n - lo))
        errs[1].append(100 * (hi - k / n))
    x = np.arange(len(strats))
    ax.bar(x, rates, color=cols, width=0.62, edgecolor="white", linewidth=2)
    ax.errorbar(x, rates, yerr=errs, fmt="none", ecolor=INK2, capsize=4, lw=1)
    for xi, r in zip(x, rates):
        ax.text(xi, r + 2, f"{r:.0f}%", ha="center", va="bottom", color=INK, fontsize=10)
    ax.set_xticks(x, labels, fontsize=9)
    ax.set_ylim(0, 110)
    ax.set_ylabel("success rate [%]")
    ax.set_title(f"Success rate ({len(df) // len(strats)} trials per strategy, 95% CI)", color=INK, loc="left")
    _style(ax)
    fig.tight_layout()
    fig.savefig(outdir / "success_rate.png", dpi=150)
    plt.close(fig)

    # Time-to-find, estimate error, path efficiency as box plots.
    for col, ylabel, fname, only_ok in [
        ("time", "time to reach the leak [s]", "time_to_find.png", True),
        ("estimate_error", "final source-estimate error [m]", "estimate_error.png", False),
        ("path_efficiency", "path efficiency (shortest / travelled)", "path_efficiency.png", True),
    ]:
        fig, ax = plt.subplots(figsize=(9, 4.2))
        data = [df[(df.strategy == s) & (df.success | (not only_ok))][col].dropna().values for s in strats]
        bp = ax.boxplot(data, positions=x, widths=0.55, patch_artist=True, showfliers=True,
                        medianprops=dict(color=INK, lw=1.5), flierprops=dict(ms=3, mec=INK2),
                        whiskerprops=dict(color=INK2), capprops=dict(color=INK2))
        for patch, c in zip(bp["boxes"], cols):
            patch.set(facecolor=c, alpha=0.85, edgecolor="white")
        ax.set_xticks(x, labels, fontsize=9)
        ax.set_ylabel(ylabel)
        ax.set_title(ylabel[0].upper() + ylabel[1:] + (" (successful trials)" if only_ok else ""), color=INK, loc="left")
        _style(ax)
        fig.tight_layout()
        fig.savefig(outdir / fname, dpi=150)
        plt.close(fig)


def robustness_figure(sw, path):
    keys = list(dict.fromkeys(sw.sweep))
    names = {"wind.turbulence": "turbulent diffusivity [m²/s]", "sensor.noise_std": "sensor noise (std)",
             "wind.drift_std_deg": "wind direction drift [deg]"}
    fig, axes = plt.subplots(1, len(keys), figsize=(4.2 * len(keys), 3.8), sharey=True)
    for ax, key in zip(np.atleast_1d(axes), keys):
        g = sw[sw.sweep == key]
        for s in dict.fromkeys(g.strategy):
            r = g[g.strategy == s].groupby("value").success.mean() * 100
            ax.plot(r.index, r.values, "-o", color=COLORS.get(s), lw=2, ms=6, label=LABELS.get(s, s))
        ax.set_xlabel(names.get(key, key))
        ax.set_ylim(0, 105)
        _style(ax)
    np.atleast_1d(axes)[0].set_ylabel("success rate [%]")
    np.atleast_1d(axes)[-1].legend(fontsize=8, frameon=False, loc="lower left")
    fig.suptitle("Robustness: success rate under harder conditions", color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def sweep_heatmap(table, speeds, taus, path, title, rule=None):
    """table[i_tau, j_speed] = success rate (0..1)."""
    fig, ax = plt.subplots(figsize=(7.5, 5))
    im = ax.imshow(table * 100, origin="lower", cmap="Blues", vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(range(len(speeds)), [f"{v:g}" for v in speeds])
    ax.set_yticks(range(len(taus)), [f"{t:g}" for t in taus])
    ax.set_xlabel("robot speed [m/s]")
    ax.set_ylabel("sensor rise time constant τ [s]")
    for i in range(len(taus)):
        for j in range(len(speeds)):
            v = table[i, j] * 100
            ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=9, color="white" if v > 55 else INK)
    if rule is not None:
        # rule: v_max(tau) curve in data units -> convert to index space by interpolation
        tt = np.linspace(taus[0], taus[-1], 200)
        vv = rule(tt)
        jx = np.interp(vv, speeds, np.arange(len(speeds)), left=np.nan, right=np.nan)
        iy = np.interp(tt, taus, np.arange(len(taus)))
        ax.plot(jx, iy, "--", color="#ec4647", lw=2, label="fitted safe-speed limit")
        ax.legend(loc="upper right", fontsize=8)
    fig.colorbar(im, ax=ax, label="success rate [%]")
    ax.set_title(title, color=INK, loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
