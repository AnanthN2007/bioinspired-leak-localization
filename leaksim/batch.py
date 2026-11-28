"""Parallel batch runner used by the benchmark and sweep scripts."""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor

from .sim import load_config, run_trial


def _job(args):
    cfg, strategy, seed, overrides, params = args
    if overrides:
        cfg = load_config(overrides=overrides) if cfg is None else cfg
    res, _ = run_trial(cfg, strategy, seed)
    row = res.row()
    row.update(overrides or {})
    row.update(params or {})
    return row


def run_many(jobs, workers=None, progress=True):
    """jobs: list of (cfg, strategy, seed, overrides_dict, extra_columns_dict)."""
    workers = workers or os.cpu_count()
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for n, row in enumerate(ex.map(_job, jobs, chunksize=4), 1):
            rows.append(row)
            if progress and (n % max(1, len(jobs) // 20) == 0 or n == len(jobs)):
                print(f"  {n}/{len(jobs)} trials", flush=True)
    return rows
