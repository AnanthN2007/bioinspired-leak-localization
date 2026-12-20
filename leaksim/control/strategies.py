"""Search strategies. All share the Strategy interface (Observation in, Command out)."""
from __future__ import annotations

import numpy as np

from .interface import SignalProcessor, Strategy, wrap
from .planner import PathFollower, astar


class WindFilter:
    """Exponential moving average of the anemometer vector."""

    def __init__(self, tau=2.0):
        self.tau = tau
        self.u = None

    def update(self, obs):
        z = np.array([obs.wind_u, obs.wind_v])
        if self.u is None:
            self.u = z
        else:
            a = 1 - np.exp(-obs.dt / self.tau)
            self.u = self.u + a * (z - self.u)
        return self.u

    @property
    def downwind(self):
        return float(np.arctan2(self.u[1], self.u[0]))

    @property
    def speed(self):
        return float(np.hypot(*self.u))


# --------------------------------------------------------------------------- random
class RandomWalk(Strategy):
    """Correlated random walk: straight segments of random length, random new heading."""

    name = "random"

    def reset(self, obs):
        super().reset(obs)
        self.target = obs.heading
        self.t_next = 0.0

    def decide(self, obs, hit):
        if obs.t >= self.t_next or getattr(self, "avoiding", False) and self.rng.random() < 0.05:
            self.target = self.rng.uniform(-np.pi, np.pi)
            self.t_next = obs.t + self.rng.exponential(self.params.get("mean_segment", 6.0))
        self.mode = "random"
        return self.target, self.limits.max_speed


# --------------------------------------------------------------------------- gradient
class GradientAscent(Strategy):
    """Single-sensor gradient ascent (run-and-tumble chemotaxis).

    Every `period` seconds compare the gas signal with the previous sample:
    if it went up, keep going; if not, turn by a random large angle. With no
    gas for a while, fall back to a random walk."""

    name = "gradient"

    def reset(self, obs):
        super().reset(obs)
        self.target = obs.heading
        self.prev = None
        self.t_next = 0.0
        self.t_last_hit = -np.inf
        self.rw_next = 0.0

    def decide(self, obs, hit):
        period = self.params.get("period", 1.0)
        val = self.signal.value
        if hit:
            self.t_last_hit = obs.t
        if obs.t - self.t_last_hit > self.params.get("lost_time", 10.0):
            self.mode = "random"
            if obs.t >= self.rw_next:
                self.target = self.rng.uniform(-np.pi, np.pi)
                self.rw_next = obs.t + self.rng.exponential(6.0)
            self.prev = None
            return self.target, self.limits.max_speed
        self.mode = "climb"
        if obs.t >= self.t_next:
            if self.prev is not None and val <= self.prev + self.params.get("min_increase", 0.01):
                turn = self.rng.uniform(np.deg2rad(60), np.pi) * self.rng.choice([-1, 1])
                self.target = wrap(obs.heading + turn)
            self.prev = val
            self.t_next = obs.t + period
        return self.target, self.limits.max_speed


# --------------------------------------------------------------------------- moth
class MothSurgeCast(Strategy):
    """Moth-inspired surge-and-cast.

    * contact with odour -> SURGE upwind for `surge_time` seconds after the last hit
    * contact lost      -> CAST crosswind in zig-zags of growing width
    * lost for long     -> SEARCH with wide crosswind sweeps until the plume is found
    """

    name = "moth"

    def reset(self, obs):
        super().reset(obs)
        self.wind = WindFilter(self.params.get("wind_tau", 2.0))
        self.t_last_hit = -np.inf
        self.cast_side = 1
        self.cast_leg = self.params.get("cast_leg", 1.5)
        self.t_switch = 0.0
        self.search_side = self.rng.choice([-1, 1])
        self.search_next = 0.0
        self.search_along = 1  # +1: drift downwind while sweeping, -1: upwind
        self.last_hit_pos = None
        self._wall = np.zeros_like(self.map.occ)  # empty grid: only the hall boundary blocks

    def decide(self, obs, hit):
        self.wind.update(obs)
        up = wrap(self.wind.downwind + np.pi)
        p = self.params
        if hit:
            if obs.t - self.t_last_hit > p.get("surge_time", 2.0):
                self.cast_leg = p.get("cast_leg", 1.5)  # fresh contact: reset casting
            self.t_last_hit = obs.t
            self.last_hit_pos = np.array([obs.x, obs.y])
        since = obs.t - self.t_last_hit
        v = self.limits.max_speed
        if since <= p.get("surge_time", 2.0):
            self.mode = "surge"
            return up, v
        if since <= p.get("cast_time", 25.0):
            self.mode = "cast"
            if obs.t >= self.t_switch:
                self.cast_side *= -1
                self.t_switch = obs.t + self.cast_leg
                self.cast_leg *= p.get("cast_growth", 1.4)
            angle = np.deg2rad(p.get("cast_angle", 75.0))
            return wrap(up + self.cast_side * angle), v
        return self._search(obs, v)

    def _search(self, obs, v):
        # SEARCH: zig-zag "lawnmower" - crosswind legs drifting along the wind axis,
        # reversing along-wind drift at the hall boundary. Crossing the wind maximises
        # the chance of intersecting the plume.
        self.mode = "search"
        dw = self.wind.downwind
        cross = dw + self.search_side * np.pi / 2
        if obs.t >= self.search_next or not self.map.ray_free(obs.x, obs.y, cross, 1.2):
            self.search_side *= -1
            self.search_next = obs.t + self.rng.uniform(20.0, 40.0)  # legs normally end at a wall
            cross = dw + self.search_side * np.pi / 2
        along_h = dw if self.search_along > 0 else dw + np.pi
        if self.map.blocked(obs.x + 2.5 * np.cos(along_h), obs.y + 2.5 * np.sin(along_h), self._wall):
            self.search_along *= -1
            along_h = wrap(along_h + np.pi)
        vec = np.array([np.cos(cross), np.sin(cross)]) + 0.5 * np.array([np.cos(along_h), np.sin(along_h)])
        return float(np.arctan2(vec[1], vec[0])), v

    def source_estimate(self):
        return self.best_pos


# --------------------------------------------------------------------------- rat
class RatStereoSniff(MothSurgeCast):
    """Rat-inspired stereo sniffing (tropotaxis).

    Rats compare the odour reaching their left and right nostrils and turn toward
    the stronger side (Rajan et al., 2006, "Rats smell in stereo"); they also
    sense airflow direction with their whiskers (Yu et al., 2016). The robot
    carries two MOX sensors on arms, `stereo_baseline` apart:

    * TRACK : while either nostril is in odour, head upwind but turn toward the
              stronger nostril, by an angle proportional to the left/right
              contrast (L - R) / (L + R). This keeps the robot inside the plume
              instead of zig-zagging across it.
    * SCAN  : contact lost -> sweep the head side to side like a casting moth,
              but start on the side that smelled stronger last (memory of the
              bilateral contrast), with short legs that widen slowly.
    * SEARCH: lost for long -> the same crosswind lawnmower as the moth, so the
              two strategies differ only in how they track a plume once found.

    A simultaneous left/right comparison is not a comparison over time, so it is
    less hurt by a slow sensor: both sides lag by the same amount.
    """

    name = "rat"

    def reset(self, obs):
        super().reset(obs)
        win = self.params.get("stereo_window", 0.4)
        mode = "deconv" if self.sensor_aware else "raw"
        self.sig_l = SignalProcessor(self.sensor, mode, window=win)
        self.sig_r = SignalProcessor(self.sensor, mode, window=win)
        self.contrast = 0.0
        self.last_side = self.rng.choice([-1, 1])
        self.vals = (0.0, 0.0)

    def step(self, obs):
        rl = obs.reading_left if obs.reading_left is not None else obs.reading
        rr = obs.reading_right if obs.reading_right is not None else obs.reading
        hit_l = self.sig_l.update(rl, obs.dt)
        hit_r = self.sig_r.update(rr, obs.dt)
        self.signal.update(0.5 * (rl + rr), obs.dt)  # shown in the trace / UI
        # Left/right comparison on the window-averaged raw readings: both sides lag
        # equally, so their difference keeps its sign even with a slow sensor.
        k = max(2, int(round(self.sig_l.window / obs.dt)))
        vl, vr = float(np.mean(self.sig_l.buf[-k:])), float(np.mean(self.sig_r.buf[-k:]))
        self.vals = (vl, vr)
        m = max(rl, rr)
        if m > self.best_reading:
            self.best_reading = m
            self.best_pos = np.array([obs.x, obs.y])
        floor = self.params.get("contrast_floor", 0.5) * self.sensor.threshold
        c = (vl - vr) / (vl + vr + floor)
        a = 1 - np.exp(-obs.dt / self.params.get("contrast_tau", 0.6))
        self.contrast += a * (c - self.contrast)
        heading, speed = self.decide(obs, hit_l or hit_r)
        return self.steer(obs, heading, speed)

    def decide(self, obs, hit):
        self.wind.update(obs)
        up = wrap(self.wind.downwind + np.pi)
        p = self.params
        v = self.limits.max_speed
        if hit:
            if obs.t - self.t_last_hit > p.get("track_time", 2.5):
                self.cast_leg = p.get("scan_leg", 1.0)
            self.t_last_hit = obs.t
            self.last_hit_pos = np.array([obs.x, obs.y])
            if abs(self.contrast) > p.get("side_memory_min", 0.08):
                self.last_side = 1 if self.contrast > 0 else -1
        since = obs.t - self.t_last_hit
        if since <= p.get("track_time", 2.5):
            self.mode = "stereo track"
            max_steer = np.deg2rad(p.get("max_steer", 70.0))
            turn = float(np.clip(p.get("steer_gain", 1.5) * self.contrast, -1.0, 1.0)) * max_steer
            return wrap(up + turn), v * p.get("track_speed", 1.0)
        if since <= p.get("cast_time", 25.0):
            if self.mode != "head scan":
                # first sweep toward the side that smelled stronger last
                self.cast_side = self.last_side
                self.t_switch = obs.t + self.cast_leg
                self.cast_leg *= p.get("scan_growth", 1.3)
            self.mode = "head scan"
            if obs.t >= self.t_switch:
                self.cast_side *= -1
                self.t_switch = obs.t + self.cast_leg
                self.cast_leg *= p.get("scan_growth", 1.3)
            angle = np.deg2rad(p.get("scan_angle", 70.0))
            return wrap(up + self.cast_side * angle), v
        return self._search(obs, v)


# --------------------------------------------------------------------------- infotaxis
class PlumeLikelihood:
    """Probability that a sensor at r reports 'in plume' given a source at s.

    A Gaussian-plume-shaped detection model in wind-aligned coordinates:
    downwind distance d and crosswind distance c.
        d > 0 :  p = p0 * exp(-c^2 / 2 sigma(d)^2) * exp(-d / L),  sigma = sigma0 + k*d
        d <= 0:  p = p0 * exp(-(c^2 + d^2) / 2 sigma0^2)
    clipped to [p_fa, p_max] (false alarms, never certain).
    """

    def __init__(self, p0=0.6, sigma0=0.6, spread=0.3, length=25.0, p_fa=0.01, p_max=0.95):
        self.p0, self.sigma0, self.spread, self.length = p0, sigma0, spread, length
        self.p_fa, self.p_max = p_fa, p_max

    def __call__(self, rx, ry, sx, sy, downwind):
        cw, sw = np.cos(downwind), np.sin(downwind)
        dx, dy = rx - sx, ry - sy
        d = dx * cw + dy * sw
        c = -dx * sw + dy * cw
        dpos = np.maximum(d, 0.0)
        sig = self.sigma0 + self.spread * dpos
        p = self.p0 * np.exp(-c ** 2 / (2 * sig ** 2) - dpos / self.length - np.minimum(d, 0.0) ** 2 / (2 * self.sigma0 ** 2))
        return np.clip(p, self.p_fa, self.p_max)


class Infotaxis(Strategy):
    """Belief-based search: grid posterior over the leak position, moves chosen to
    minimise expected entropy (Vergassola et al., 2007). Once the posterior is
    concentrated, an A* path is planned to the most likely source."""

    name = "infotaxis"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        res = self.params.get("belief_res", 0.5)
        self.bres = res
        nx = int(round(self.map.width / res))
        ny = int(round(self.map.height / res))
        xs = (np.arange(nx) + 0.5) * res
        ys = (np.arange(ny) + 0.5) * res
        self.bx, self.by = np.meshgrid(xs, ys)
        occ = np.array([[self.map.occ[self.map.cell(x, y)] for x in xs] for y in ys])
        self.prior = (~occ).astype(float)
        self.prior /= self.prior.sum()
        self.lik = PlumeLikelihood(**self.params.get("likelihood", {}))
        self.success_radius = self.params.get("success_radius", 1.0)

    def reset(self, obs):
        super().reset(obs)
        self.b = self.prior.copy()
        self.wind = WindFilter(self.params.get("wind_tau", 10.0))
        self.wind.update(obs)
        self.waypoint = None
        self.t_decide = -np.inf
        self.follower = None
        self.goal = None
        self.t_plan = -np.inf
        self.history = []
        self.t_converged = None
        self.estimate_at_convergence = None

    # ------------------------------------------------------------ belief
    def _entropy(self, b):
        b = b[b > 0]
        return float(-(b * np.log(b)).sum())

    def _found_mask(self, x, y):
        return (self.bx - x) ** 2 + (self.by - y) ** 2 < self.success_radius ** 2

    def _update_belief(self, x, y, hit, dt):
        p = self.lik(x, y, self.bx, self.by, self.wind.downwind)
        alpha = dt / self.params.get("obs_corr_time", 1.0)  # tempering for correlated samples
        self.b *= (p if hit else (1 - p)) ** alpha
        self.b[self._found_mask(self.robot_xy[0], self.robot_xy[1])] = 0.0  # not found here
        s = self.b.sum()
        self.b = self.b / s if s > 0 else self.prior.copy()

    def _choose_move(self, obs):
        L = self.params.get("step", 1.0)
        best, best_val = None, np.inf
        dw = self.wind.downwind
        for h in np.linspace(-np.pi, np.pi, 8, endpoint=False):
            if not self.map.ray_free(obs.x, obs.y, h, L + 0.3):
                continue
            rx, ry = obs.x + L * np.cos(h), obs.y + L * np.sin(h)
            found = self._found_mask(rx, ry)
            pf = self.b[found].sum()
            bn = self.b.copy()
            bn[found] = 0.0
            p = self.lik(rx, ry, self.bx, self.by, dw)
            ph = (bn * p).sum()
            pm = (bn * (1 - p)).sum()
            sh = self._entropy(bn * p / ph) if ph > 0 else 0.0
            sm = self._entropy(bn * (1 - p) / pm) if pm > 0 else 0.0
            val = (1 - pf) * (ph / (ph + pm) * sh + pm / (ph + pm) * sm)
            if val < best_val - 1e-9 or (abs(val - best_val) < 1e-9 and self.rng.random() < 0.5):
                best, best_val = (rx, ry), val
        return best

    # ------------------------------------------------------------ control
    def decide(self, obs, hit):
        self.wind.update(obs)
        self.robot_xy = (obs.x, obs.y)
        # Sensor-aware: attribute the observation to where the robot was when the
        # gas arrived (half the deconvolution window ago), not where it is now.
        self.history.append((obs.t, obs.x, obs.y))
        if len(self.history) > 200:
            self.history.pop(0)
        ox, oy = obs.x, obs.y
        if self.sensor_aware:
            lag = 0.5 * self.signal.window
            for t, x, y in reversed(self.history):
                if obs.t - t >= lag:
                    ox, oy = x, y
                    break
        self._update_belief(ox, oy, hit, obs.dt)

        # Is the belief concentrated enough to commit to a source estimate?
        k = int(np.argmax(self.b))
        mx, my = self.bx.flat[k], self.by.flat[k]
        conf = self.b[(self.bx - mx) ** 2 + (self.by - my) ** 2 < self.params.get("conf_radius", 1.5) ** 2].sum()
        if conf >= self.params.get("conf_threshold", 0.5):
            if self.t_converged is None:
                self.t_converged = obs.t
                self.estimate_at_convergence = (mx, my)
            if (self.goal is None or np.hypot(self.goal[0] - mx, self.goal[1] - my) > 1.5
                    or obs.t - self.t_plan > 10.0):
                path = astar(self.map, (obs.x, obs.y), (mx, my))
                self.follower = PathFollower(path[1:]) if path else None
                self.goal = (mx, my)
                self.t_plan = obs.t
            if self.follower is not None:
                h = self.follower.heading(obs.x, obs.y)
                if h is not None:
                    self.mode = "approach"
                    return h, self.limits.max_speed
        self.goal = None
        self.follower = None

        # Infotactic step.
        self.mode = "infotaxis"
        v = self.limits.max_speed
        L = self.params.get("step", 1.0)
        if (self.waypoint is None or np.hypot(self.waypoint[0] - obs.x, self.waypoint[1] - obs.y) < 0.3
                or obs.t - self.t_decide > 2.5 * L / max(v, 0.05)):
            self.waypoint = self._choose_move(obs)
            self.t_decide = obs.t
        if self.waypoint is None:
            return self.rng.uniform(-np.pi, np.pi), v
        return np.arctan2(self.waypoint[1] - obs.y, self.waypoint[0] - obs.x), v

    def source_estimate(self):
        k = int(np.argmax(self.b))
        return np.array([self.bx.flat[k], self.by.flat[k]])

    def belief_map(self):
        return self.b


STRATEGIES = {
    "random": (RandomWalk, {}),
    "gradient": (GradientAscent, {}),
    "moth": (MothSurgeCast, {}),
    "infotaxis": (Infotaxis, {}),
    # Sensor-aware variants: deconvolve the MOX lag before deciding.
    "moth_aware": (MothSurgeCast, {"sensor_aware": True}),
    "infotaxis_aware": (Infotaxis, {"sensor_aware": True}),
    # Rat stereo sniffing: two gas sensors (left/right) + anemometer.
    "rat": (RatStereoSniff, {}),
    "rat_aware": (RatStereoSniff, {"sensor_aware": True}),
}


def make_strategy(name, map_info, sensor, limits, rng, **params):
    cls, extra = STRATEGIES[name]
    kw = dict(extra)
    kw.update(params)
    return cls(map_info, sensor, limits, rng, **kw)
