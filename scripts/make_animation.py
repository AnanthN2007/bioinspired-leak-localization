"""Animate one trial: plume filaments, robot path, belief map and sensor trace.

    python scripts/make_animation.py --strategy infotaxis --seed 3 --out results/anim_infotaxis.gif
    python scripts/make_animation.py --strategy moth --out results/anim_moth.mp4      (needs ffmpeg)
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from leaksim.sim import load_config, run_trial  # noqa: E402
from leaksim.viz import LABELS, animate_trial  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", default="infotaxis")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--source", type=float, nargs=2, default=[5.2, 12.4])
    ap.add_argument("--start", type=float, nargs=2, default=[24.5, 2.5])
    ap.add_argument("--wind-deg", type=float, default=0.0)
    ap.add_argument("--every", type=int, default=3, help="record a frame every N steps")
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    import numpy as np
    cfg = load_config()
    res, rec = run_trial(cfg, args.strategy, args.seed, record=True, record_every=args.every,
                         source=args.source, start=args.start, wind_direction=np.deg2rad(args.wind_deg))
    out = args.out or str(ROOT / "results" / f"anim_{args.strategy}.gif")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    title = f"{LABELS.get(args.strategy, args.strategy)} - {'found' if res.success else 'not found'} in {res.time:.0f} s"
    animate_trial(rec, out, fps=args.fps, title=title)
    print(f"{title}. Saved {out}")


if __name__ == "__main__":
    main()
