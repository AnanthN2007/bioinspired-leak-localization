"""Hardware-agnostic control interface shared by every search strategy.

Nothing in leaksim.control imports the simulator. A strategy sees only what a
real robot would have:

* an Observation each control tick: time, pose from odometry, the raw gas
  sensor reading, the local wind from an anemometer and, for robots that carry
  a stereo pair, the readings of a left and a right gas sensor;
* a MapInfo: the factory's occupancy grid (factories have floor plans);
* a SensorInfo: the datasheet values of the gas sensor (threshold, time constants).

It returns a Command (forward speed, turn rate). The same objects can be fed
from ROS topics on a physical robot; see hardware/ros2_node.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


def wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


@dataclass
class Observation:
    t: float
    x: float
    y: float
    heading: float
    reading: float      # raw gas sensor output (response units)
    wind_u: float       # measured wind, world frame [m/s]
    wind_v: float
    dt: float
    # Optional stereo pair ("nostrils"): two extra MOX sensors on short arms to the
    # left and right of the nose. Only the rat strategy uses them; None if absent.
    reading_left: float | None = None
    reading_right: float | None = None


@dataclass
class Command:
    v: float            # forward speed [m/s]
    omega: float        # turn rate [rad/s]


@dataclass
class SensorInfo:
    threshold: float
    tau_rise: float
    tau_decay: float
    noise_std: float = 0.02


@dataclass
class RobotLimits:
    max_speed: float
    max_turn_rate: float
    radius: float


@dataclass
class MapInfo:
    """Occupancy grid: occ[i, j] is True for equipment; cell (i, j) spans
    x in [j*res, (j+1)*res), y in [i*res, (i+1)*res)."""
    occ: np.ndarray
    resolution: float
    inflated: np.ndarray = field(default=None)

    @property
    def width(self):
        return self.occ.shape[1] * self.resolution

    @property
    def height(self):
        return self.occ.shape[0] * self.resolution

    def inflate(self, margin: float):
        """Grow obstacles (and the outer wall) by `margin` metres. numpy only."""
        r = int(np.ceil(margin / self.resolution))
        occ = np.pad(self.occ, r, constant_values=True)
        out = np.zeros_like(occ)
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                if di * di + dj * dj <= r * r:
                    out |= np.roll(np.roll(occ, di, axis=0), dj, axis=1)
        self.inflated = out[r:-r, r:-r] if r > 0 else out
        return self.inflated

    def cell(self, x, y):
        j = int(np.clip(x / self.resolution, 0, self.occ.shape[1] - 1))
        i = int(np.clip(y / self.resolution, 0, self.occ.shape[0] - 1))
        return i, j

    def blocked(self, x, y, grid=None):
        grid = self.inflated if grid is None else grid
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return True
        return bool(grid[self.cell(x, y)])

    def ray_free(self, x, y, heading, length, step=None):
        step = step or self.resolution * 0.5
        for s in np.arange(step, length + 1e-9, step):
            if self.blocked(x + s * np.cos(heading), y + s * np.sin(heading)):
                return False
        return True


class SignalProcessor:
    """Turns raw MOX readings into a binary 'in plume' signal.

    mode='raw'    : detection = reading > threshold (what a naive robot does).
    mode='deconv' : sensor-aware. Inverts the first-order sensor dynamics,
                    C_now ~ y + tau * dy/dt, to estimate the response the
                    sensor is heading toward *now* rather than seconds ago.
                    dy/dt is taken between two averaging windows to keep
                    noise in check.
    """

    def __init__(self, sensor: SensorInfo, mode="raw", window=0.6):
        self.s = sensor
        self.mode = mode
        self.window = window
        self.buf = []
        self.value = 0.0

    def reset(self):
        self.buf = []
        self.value = 0.0

    def update(self, reading, dt):
        k = max(2, int(round(self.window / dt)))
        self.buf.append(reading)
        if len(self.buf) > 2 * k:
            self.buf.pop(0)
        y1 = float(np.mean(self.buf[-k:]))
        if self.mode == "deconv" and len(self.buf) == 2 * k:
            y0 = float(np.mean(self.buf[:k]))
            slope = (y1 - y0) / (k * dt)
            tau = self.s.tau_rise if slope > 0 else self.s.tau_decay
            # y1 is centred half a window in the past; project to now and invert the lag.
            y_now = y1 + slope * 0.5 * k * dt
            self.value = max(y_now + tau * slope, 0.0)
        else:
            self.value = y1 if self.mode == "deconv" else float(reading)
        return self.value > self.s.threshold


class Strategy:
    """Base class. Subclasses implement `decide(obs) -> (desired_heading, speed)`
    or override `step` directly. Local obstacle avoidance and heading control
    are shared, so strategies differ only in *where* they want to go."""

    name = "base"

    def __init__(self, map_info: MapInfo, sensor: SensorInfo, limits: RobotLimits, rng,
                 sensor_aware=False, **params):
        self.map = map_info
        self.sensor = sensor
        self.limits = limits
        self.rng = rng
        self.params = params
        self.sensor_aware = sensor_aware
        self.signal = SignalProcessor(sensor, "deconv" if sensor_aware else "raw")
        if map_info.inflated is None:
            map_info.inflate(limits.radius + 0.15)
        self.best_reading = -np.inf
        self.best_pos = None
        self.mode = "start"

    # ---------------------------------------------------------------- API
    def reset(self, obs: Observation):
        self.signal.reset()
        self.best_reading = -np.inf
        self.best_pos = np.array([obs.x, obs.y])

    def step(self, obs: Observation) -> Command:
        hit = self.signal.update(obs.reading, obs.dt)
        if obs.reading > self.best_reading:
            self.best_reading = obs.reading
            self.best_pos = np.array([obs.x, obs.y])
        heading, speed = self.decide(obs, hit)
        return self.steer(obs, heading, speed)

    def decide(self, obs: Observation, hit: bool):
        raise NotImplementedError

    def source_estimate(self):
        """Best current guess of the leak position, (x, y)."""
        return self.best_pos

    def belief_map(self):
        return None

    # ---------------------------------------------------------------- helpers
    def upwind(self, obs):
        return np.arctan2(-obs.wind_v, -obs.wind_u)

    def steer(self, obs, desired, speed, lookahead=None):
        """Pick the free heading closest to `desired`, then a P-controller on heading."""
        lookahead = lookahead or (0.4 + 1.0 * speed)
        chosen = None
        for off in np.deg2rad([0, 20, -20, 40, -40, 60, -60, 80, -80, 100, -100, 130, -130, 160, -160, 180]):
            h = desired + off
            if self.map.ray_free(obs.x, obs.y, h, lookahead):
                chosen = h
                break
        self.avoiding = chosen is not None and chosen != desired
        if chosen is None:
            return Command(0.0, self.limits.max_turn_rate)
        err = wrap(chosen - obs.heading)
        omega = float(np.clip(3.0 * err, -self.limits.max_turn_rate, self.limits.max_turn_rate))
        v = speed * max(0.0, np.cos(err)) ** 2
        return Command(min(v, self.limits.max_speed), omega)
