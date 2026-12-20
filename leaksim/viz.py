"""Plotting and animation helpers (matplotlib)."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib import animation  # noqa: E402
from matplotlib.patches import Circle, Rectangle  # noqa: E402

# Categorical slots assigned in a fixed order (one colour per strategy everywhere).
COLORS = {"random": "#257de0", "gradient": "#f47230", "moth": "#00b894", "moth_aware": "#f2a600",
          "infotaxis": "#ee7fac", "infotaxis_aware": "#008a17", "rat": "#8c564b", "rat_aware": "#6a3d9a"}
LABELS = {"random": "Random walk", "gradient": "Gradient ascent", "moth": "Moth surge-cast",
          "moth_aware": "Moth (sensor-aware)", "infotaxis": "Infotaxis + A*",
          "infotaxis_aware": "Infotaxis + A* (sensor-aware)", "rat": "Rat stereo sniffing",
          "rat_aware": "Rat stereo (sensor-aware)"}
ORDER = ["random", "gradient", "moth", "moth_aware", "rat", "rat_aware", "infotaxis", "infotaxis_aware"]


def draw_map(ax, fmap):
    ax.set_xlim(0, fmap.width)
    ax.set_ylim(0, fmap.height)
    ax.set_aspect("equal")
    for ob in fmap.obstacles:
        if ob["type"] == "circle":
            ax.add_patch(Circle((ob["x"], ob["y"]), ob["r"], fc="#4a4f57", ec="#2b2e33", zorder=3))
        else:
            ax.add_patch(Rectangle((ob["x0"], ob["y0"]), ob["x1"] - ob["x0"], ob["y1"] - ob["y0"],
                                   fc="#4a4f57", ec="#2b2e33", zorder=3))
    ax.set_xlabel("x [m]")
    ax.set_ylabel("y [m]")


def draw_wind(ax, wind, step=8):
    fm = wind.fmap
    s = slice(step // 2, None, step)
    ax.quiver(fm.xc[s, s], fm.yc[s, s], wind.u[s, s], wind.v[s, s], color="#7aa6c2", width=0.002,
              scale=25, zorder=2)


def plume_snapshot(sim, path):
    fig, ax = plt.subplots(figsize=(9, 6))
    xs = np.linspace(0, sim.fmap.width, 240)
    ys = np.linspace(0, sim.fmap.height, 160)
    C = sim.plume.concentration_grid(xs, ys)
    im = ax.imshow(np.log10(C + 1e-3), origin="lower", extent=(0, sim.fmap.width, 0, sim.fmap.height),
                   cmap="magma", vmin=-2, vmax=1.5)
    draw_map(ax, sim.fmap)
    draw_wind(ax, sim.wind)
    ax.plot(*sim.source, "*", color="#ff3b3b", ms=14, mec="w", zorder=5, label="leak")
    fig.colorbar(im, ax=ax, label="log10 concentration [ppm]", shrink=0.8)
    ax.set_title("Filament plume and wind field around equipment")
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def animate_trial(rec, path, fps=15, title=None):
    fmap = rec["fmap"]
    frames = rec["frames"]
    has_belief = frames[0]["belief"] is not None
    fig = plt.figure(figsize=(12, 6.2) if has_belief else (9, 6.2))
    gs = fig.add_gridspec(3, 2 if has_belief else 1, height_ratios=[3, 3, 1.6])
    ax = fig.add_subplot(gs[0:2, 0])
    draw_map(ax, fmap)
    ax.plot(*rec["source"], "*", color="#ff3b3b", ms=15, mec="w", zorder=6)
    ax.plot(*rec["start"], "s", color="#ffffff", mec="k", ms=7, zorder=6)
    fil = ax.scatter([], [], s=[], c="#d35400", alpha=0.35, lw=0, zorder=2)
    trail, = ax.plot([], [], "-", color="#1f4e79", lw=1.6, zorder=4)
    bot, = ax.plot([], [], "o", color="#1f4e79", mec="w", ms=9, zorder=7)
    est, = ax.plot([], [], "x", color="#00a65a", ms=12, mew=3, zorder=7)
    txt = ax.text(0.01, 0.99, "", transform=ax.transAxes, va="top", fontsize=9,
                  bbox=dict(fc="w", alpha=0.8, lw=0), zorder=8)
    ax.set_title(title or rec["strategy"])
    if has_belief:
        axb = fig.add_subplot(gs[0:2, 1])
        bx, by = rec["belief_xy"]
        res = bx[0, 1] - bx[0, 0]
        img = axb.imshow(frames[0]["belief"], origin="lower", cmap="viridis",
                         extent=(0, res * bx.shape[1], 0, res * bx.shape[0]))
        draw_map(axb, fmap)
        axb.plot(*rec["source"], "*", color="#ff3b3b", ms=15, mec="w", zorder=6)
        bbot, = axb.plot([], [], "o", color="w", mec="k", ms=8, zorder=7)
        axb.set_title("Belief: P(leak at cell)")
    axs = fig.add_subplot(gs[2, :])
    t = np.asarray(rec["t"])
    axs.plot(t, np.asarray(rec["reading"]), color="#1f4e79", lw=1, label="MOX reading")
    axs.plot(t, np.asarray(rec["conc"]) ** 0.6, color="#d35400", lw=0.6, alpha=0.6, label="true conc.$^{0.6}$")
    axs.axhline(rec["threshold"], color="k", ls="--", lw=0.8, label="threshold")
    axs.set_xlim(0, t[-1])
    axs.set_ylim(0, max(2.0, np.percentile(rec["reading"], 99.5) * 1.1))
    axs.set_xlabel("time [s]")
    axs.legend(loc="upper right", fontsize=8, ncol=3)
    cursor = axs.axvline(0, color="r", lw=1)

    def update(n):
        f = frames[n]
        k = f["k"]
        fil.set_offsets(f["fil"])
        fil.set_sizes(np.clip(f["r2"], 0.005, 4) * 300)
        trail.set_data(rec["x"][:k + 1], rec["y"][:k + 1])
        bot.set_data([rec["x"][k]], [rec["y"][k]])
        est.set_data([f["estimate"][0]], [f["estimate"][1]])
        txt.set_text(f"t = {rec['t'][k]:5.1f} s   mode: {rec['mode'][k]}")
        cursor.set_xdata([rec["t"][k]])
        out = [fil, trail, bot, est, txt, cursor]
        if has_belief:
            b = f["belief"]
            img.set_data(b)
            img.set_clim(0, max(b.max(), 1e-6))
            bbot.set_data([rec["x"][k]], [rec["y"][k]])
            out += [img, bbot]
        return out

    fig.tight_layout()
    ani = animation.FuncAnimation(fig, update, frames=len(frames), blit=False)
    if str(path).endswith(".mp4"):
        ani.save(path, writer=animation.FFMpegWriter(fps=fps, bitrate=1800), dpi=90)
    else:
        ani.save(path, writer=animation.PillowWriter(fps=fps), dpi=70)
    plt.close(fig)
