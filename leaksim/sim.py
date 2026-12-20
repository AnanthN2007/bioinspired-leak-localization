"""Glue: builds a randomized trial from a config and runs one strategy on it."""
from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import yaml

from .control.interface import MapInfo, Observation, RobotLimits, SensorInfo
from .control.planner import astar, path_length
from .control.strategies import make_strategy
from .plume import FilamentPlume
from .robot import Robot
from .sensor import MOXSensor, MOXSensorParams
from .wind import WindModel, solve_unit_flows
from .world import FactoryMap

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "configs" / "factory_default.yaml"


def load_config(path=None, overrides=None):
    with open(path or DEFAULT_CONFIG) as f:
        cfg = yaml.safe_load(f)
    for key, val in (overrides or {}).items():
        set_by_path(cfg, key, val)
    return cfg


def set_by_path(cfg, dotted, value):
    d = cfg
    parts = dotted.split(".")
    for p in parts[:-1]:
        d = d[p]
    d[parts[-1]] = value


@lru_cache(maxsize=8)
def _world_cached(map_json):
    fmap = FactoryMap.from_config(json.loads(map_json))
    return fmap, solve_unit_flows(fmap)


def build_world(cfg):
    return _world_cached(json.dumps(cfg["map"], sort_keys=True))


@dataclass
class TrialResult:
    strategy: str
    seed: int
    success: bool
    time: float
    path_length: float
    shortest_path: float
    path_efficiency: float
    estimate_error: float
    collisions: int
    first_detection: float
    time_converged: float = np.nan
    estimate_error_at_convergence: float = np.nan
    params: dict = field(default_factory=dict)

    def row(self):
        d = asdict(self)
        d.update(d.pop("params"))
        return d


class Simulation:
    """One randomized scenario: leak position, start pose, wind, plume, sensor, robot."""

    def __init__(self, cfg, seed, source=None, start=None, wind_direction=None):
        self.cfg = cfg = copy.deepcopy(cfg)
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.fmap, flows = build_world(cfg)
        tr = cfg["trial"]
        self.dt = tr["dt"]
        self.source = np.asarray(source) if source is not None else self.fmap.random_free_point(self.rng, tr["source_clearance"])
        if start is None:
            for _ in range(1000):
                start = self.fmap.random_free_point(self.rng, cfg["robot"]["radius"] + 0.3)
                if np.hypot(*(start - self.source)) >= tr["min_start_distance"]:
                    break
        self.start = np.asarray(start, dtype=float)
        w = cfg["wind"]
        if wind_direction is None:
            jit = np.deg2rad(w["direction_jitter_deg"])
            wind_direction = np.deg2rad(w["direction_deg"]) + self.rng.uniform(-jit, jit)
        self.wind = WindModel(self.fmap, flows, w["speed"], wind_direction, self.rng,
                              drift_std=np.deg2rad(w["drift_std_deg"]), drift_time=w["drift_time"],
                              speed_std=w["speed_std"], turbulence=w["turbulence"],
                              wake_turbulence=w["wake_turbulence"])
        p = cfg["plume"]
        self.plume = FilamentPlume(self.source, self.wind, self.fmap, self.rng,
                                   release_rate=p["release_rate"], source_strength=p["source_strength"],
                                   initial_radius=p["initial_radius"], growth_rate=p["growth_rate"],
                                   meander=p["meander"], max_age=p["max_age"])
        spin_dt = 0.5
        for _ in range(int(p["spinup"] / spin_dt)):
            self.wind.step(spin_dt)
            self.plume.step(spin_dt)
        self.sensor_params = MOXSensorParams.from_config(cfg["sensor"])
        self.sensor = MOXSensor(self.sensor_params, self.rng)
        # Stereo pair: same sensor model, own noise stream, so adding it leaves every
        # single-sensor trial bit-for-bit unchanged.
        self.stereo_rng = np.random.default_rng(seed + 104729)
        self.sensor_left = MOXSensor(self.sensor_params, self.stereo_rng)
        self.sensor_right = MOXSensor(self.sensor_params, self.stereo_rng)
        self.reading_left = self.reading_right = 0.0
        r = cfg["robot"]
        self.stereo_baseline = r.get("stereo_baseline", 0.6)
        self.stereo_forward = r.get("stereo_forward", 0.2)
        self.robot = Robot(self.fmap, self.start, heading=self.rng.uniform(-np.pi, np.pi),
                           max_speed=r["speed"], max_turn_rate=r["max_turn_rate"], radius=r["radius"])
        self.t = 0.0

    # Information a real robot would be given (used to construct strategies).
    def map_info(self):
        return MapInfo(self.fmap.occ.copy(), self.fmap.resolution)

    def sensor_info(self):
        s = self.sensor_params
        return SensorInfo(s.threshold, s.tau_rise, s.tau_decay, s.noise_std)

    def robot_limits(self):
        r = self.cfg["robot"]
        return RobotLimits(r["speed"], r["max_turn_rate"], r["radius"])

    def nostrils(self):
        """World positions of the left and right stereo sensors."""
        h, f, b = self.robot.heading, self.stereo_forward, 0.5 * self.stereo_baseline
        cx, cy = self.robot.x + f * np.cos(h), self.robot.y + f * np.sin(h)
        lx, ly = -np.sin(h), np.cos(h)  # unit vector to the robot's left
        return (cx + b * lx, cy + b * ly), (cx - b * lx, cy - b * ly)

    def step_stereo(self):
        (xl, yl), (xr, yr) = self.nostrils()
        self.conc_left, self.conc_right = (float(c) for c in
                                           self.plume.concentration(np.array([xl, xr]), np.array([yl, yr])))
        self.reading_left = self.sensor_left.step(self.conc_left, self.dt)
        self.reading_right = self.sensor_right.step(self.conc_right, self.dt)

    def observe(self, reading):
        u, v = self.wind.at(self.robot.x, self.robot.y)
        n = self.cfg["wind"]["anemometer_noise"]
        return Observation(self.t, self.robot.x, self.robot.y, self.robot.heading, reading,
                           float(u) + n * self.rng.standard_normal(), float(v) + n * self.rng.standard_normal(),
                           self.dt, self.reading_left, self.reading_right)


def run_trial(cfg, strategy_name, seed, record=False, record_every=2, strategy_params=None,
              source=None, start=None, wind_direction=None):
    """Run one trial. Returns (TrialResult, recording or None)."""
    sim = Simulation(cfg, seed, source=source, start=start, wind_direction=wind_direction)
    tr = cfg["trial"]
    srng = np.random.default_rng(seed + 7919)
    params = dict(success_radius=tr["success_radius"])
    params.update(strategy_params or {})
    strat = make_strategy(strategy_name, sim.map_info(), sim.sensor_info(), sim.robot_limits(), srng, **params)
    shortest = path_length(astar(strat.map, sim.start, sim.source) or [])
    conc = sim.plume.concentration(sim.robot.x, sim.robot.y)
    reading = sim.sensor.step(conc, sim.dt)
    sim.step_stereo()
    strat.reset(sim.observe(reading))
    first_det = np.nan
    success = False
    rec = {"t": [], "x": [], "y": [], "reading": [], "conc": [], "mode": [], "frames": []} if record else None
    n_steps = int(tr["max_time"] / sim.dt)
    for k in range(n_steps):
        sim.wind.step(sim.dt)
        sim.plume.step(sim.dt)
        conc = sim.plume.concentration(sim.robot.x, sim.robot.y)
        reading = sim.sensor.step(conc, sim.dt)
        sim.step_stereo()
        obs = sim.observe(reading)
        cmd = strat.step(obs)
        sim.robot.step(cmd.v, cmd.omega, sim.dt)
        sim.t += sim.dt
        if np.isnan(first_det) and reading > sim.sensor_params.threshold:
            first_det = sim.t
        if record:
            rec["t"].append(sim.t)
            rec["x"].append(sim.robot.x)
            rec["y"].append(sim.robot.y)
            rec["reading"].append(reading)
            rec["conc"].append(conc)
            rec["mode"].append(strat.mode)
            rec.setdefault("stereo", []).append((sim.reading_left, sim.reading_right))
            if k % record_every == 0:
                b = strat.belief_map()
                rec["frames"].append({
                    "k": len(rec["t"]) - 1,
                    "fil": sim.plume.pos.copy(), "r2": sim.plume.r2.copy(),
                    "belief": None if b is None else b.copy(),
                    "estimate": np.array(strat.source_estimate()),
                    "wind": (sim.wind.speed, sim.wind.direction),
                })
        if np.hypot(sim.robot.x - sim.source[0], sim.robot.y - sim.source[1]) <= tr["success_radius"]:
            success = True
            break
    est = np.asarray(strat.source_estimate())
    res = TrialResult(
        strategy=strategy_name, seed=seed, success=success, time=sim.t,
        path_length=sim.robot.path_length, shortest_path=shortest,
        path_efficiency=(shortest / max(sim.robot.path_length, 1e-6)) if success else 0.0,
        estimate_error=float(np.hypot(*(est - sim.source))),
        collisions=sim.robot.collisions, first_detection=first_det,
        time_converged=getattr(strat, "t_converged", None) or np.nan,
        estimate_error_at_convergence=(float(np.hypot(*(np.asarray(strat.estimate_at_convergence) - sim.source)))
                                       if getattr(strat, "estimate_at_convergence", None) is not None else np.nan),
    )
    if record:
        rec.update(source=sim.source, start=sim.start, fmap=sim.fmap, strategy=strategy_name,
                   belief_xy=(getattr(strat, "bx", None), getattr(strat, "by", None)),
                   threshold=sim.sensor_params.threshold, result=res)
    return res, rec
