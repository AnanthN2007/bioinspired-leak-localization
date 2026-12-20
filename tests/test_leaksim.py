import numpy as np
import pytest

from leaksim.control.interface import MapInfo, SensorInfo, SignalProcessor
from leaksim.control.planner import astar, path_length
from leaksim.sensor import MOXSensor, MOXSensorParams
from leaksim.sim import build_world, load_config, run_trial


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def test_sensor_first_order_step_response():
    p = MOXSensorParams(tau_rise=2.0, tau_decay=6.0, noise_std=0.0, beta=0.5, a=1.0)
    s = MOXSensor(p, np.random.default_rng(0))
    for _ in range(20):  # 2 s = one time constant at dt=0.1
        y = s.step(4.0, 0.1)
    assert y == pytest.approx(2.0 * (1 - np.exp(-1)), rel=1e-6)  # steady state a*C^beta = 2
    for _ in range(60):  # 6 s of clean air = one recovery time constant
        y = s.step(0.0, 0.1)
    assert y == pytest.approx(s.y)
    assert y / (2.0 * (1 - np.exp(-1))) == pytest.approx(np.exp(-1), rel=1e-6)


def test_deconvolution_recovers_step_faster():
    info = SensorInfo(threshold=0.5, tau_rise=3.0, tau_decay=9.0)
    p = MOXSensorParams(tau_rise=3.0, tau_decay=9.0, noise_std=0.0, beta=1.0, a=1.0)
    raw, dec = SignalProcessor(info, "raw"), SignalProcessor(info, "deconv")
    s = MOXSensor(p, np.random.default_rng(0))
    t_raw = t_dec = None
    for k in range(200):
        y = s.step(1.0, 0.1)
        if raw.update(y, 0.1) and t_raw is None:
            t_raw = k
        if dec.update(y, 0.1) and t_dec is None:
            t_dec = k
    assert t_dec < t_raw


def test_wind_has_no_flux_into_equipment(cfg):
    fmap, (ux, uy, _, _) = build_world(cfg)
    assert np.all(ux[fmap.occ] == 0) and np.all(uy[fmap.occ] == 0)
    free = ~fmap.occ & (fmap.clearance_grid > 2.0)
    assert 0.7 < np.mean(ux[free]) < 1.1  # roughly unit flow away from equipment


def test_astar_avoids_obstacles(cfg):
    fmap, _ = build_world(cfg)
    m = MapInfo(fmap.occ, fmap.resolution)
    m.inflate(0.3)
    path = astar(m, (2.0, 6.0), (12.0, 6.0))  # straight line passes through the tank at (8, 6)
    assert path is not None
    assert path_length(path) > 10.0
    for a, b in zip(path[:-1], path[1:]):
        for t in np.linspace(0, 1, 30):
            x, y = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
            assert fmap.clearance(x, y) > 0.25


def test_trials_are_reproducible(cfg):
    r1, _ = run_trial(cfg, "moth", 42)
    r2, _ = run_trial(cfg, "moth", 42)
    assert r1.row() == r2.row()


@pytest.mark.parametrize("name", ["random", "gradient", "moth", "infotaxis", "moth_aware", "infotaxis_aware", "rat", "rat_aware"])
def test_every_strategy_runs(cfg, name):
    c = load_config(overrides={"trial.max_time": 20.0})
    res, _ = run_trial(c, name, 1)
    assert res.time <= 20.0 + 1e-9
    assert res.collisions >= 0


def test_rat_turns_toward_stronger_nostril():
    from leaksim.control.interface import Observation, RobotLimits
    from leaksim.control.strategies import make_strategy
    occ = np.zeros((40, 40), dtype=bool)
    m = MapInfo(occ, 0.5)
    info = SensorInfo(threshold=0.5, tau_rise=1.0, tau_decay=3.0)
    rat = make_strategy("rat", m, info, RobotLimits(0.5, 1.5, 0.25), np.random.default_rng(0))
    # wind blows toward +x, so upwind is pi; left nostril smells much more
    obs = lambda t: Observation(t, 10.0, 10.0, np.pi, 0.0, 0.8, 0.0, 0.2, reading_left=2.0, reading_right=0.6)
    rat.reset(obs(0.0))
    for k in range(1, 15):
        cmd = rat.step(obs(0.2 * k))
    assert rat.mode == "stereo track"
    assert rat.contrast > 0.2
    assert cmd.omega > 0  # turns left (counter-clockwise) toward the stronger side


def test_stereo_sensors_do_not_change_single_sensor_runs(cfg):
    # The stereo pair has its own noise stream, so the moth sees exactly what it saw before.
    r, rec = run_trial(load_config(overrides={"trial.max_time": 30.0}), "moth", 7, record=True)
    r2, _ = run_trial(load_config(overrides={"trial.max_time": 30.0, "robot.stereo_baseline": 1.2}), "moth", 7)
    assert r.row() == r2.row()
    assert len(rec["stereo"]) == len(rec["t"])
