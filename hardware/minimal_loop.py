"""The smallest possible robot integration, without ROS.

Replace the four read_*/drive functions with your robot's drivers. Everything
else is the same code the simulator benchmarks. Runs here against a dummy robot
so you can see the call pattern:  python hardware/minimal_loop.py
"""
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from leaksim.control import MapInfo, Observation, RobotLimits, SensorInfo, make_strategy  # noqa: E402

DT = 0.2
pose = [2.0, 2.0, 0.0]  # dummy robot state


def read_pose():          # -> x [m], y [m], heading [rad]  (odometry / localisation)
    return tuple(pose)


def read_gas():           # -> raw MOX output (same scaling the threshold uses)
    return 0.02 * np.random.randn()


def read_wind():          # -> (u, v) world-frame wind [m/s] from an anemometer
    return 0.8, 0.0


def drive(v, omega):      # send forward speed [m/s] and turn rate [rad/s] to the motors
    pose[2] += omega * DT
    pose[0] += v * np.cos(pose[2]) * DT
    pose[1] += v * np.sin(pose[2]) * DT


def main(steps=50):
    floor = np.zeros((80, 120), dtype=bool)  # 30 x 20 m empty hall at 0.25 m cells
    strat = make_strategy("moth_aware", MapInfo(floor, 0.25),
                          SensorInfo(threshold=0.58, tau_rise=1.0, tau_decay=3.0),
                          RobotLimits(max_speed=0.5, max_turn_rate=1.5, radius=0.25),
                          np.random.default_rng(0))
    t0 = time.time()
    for k in range(steps):
        x, y, h = read_pose()
        u, v = read_wind()
        obs = Observation(k * DT, x, y, h, read_gas(), u, v, DT)
        if k == 0:
            strat.reset(obs)
        cmd = strat.step(obs)
        drive(cmd.v, cmd.omega)
    print(f"{steps} control steps in {1000 * (time.time() - t0):.0f} ms; mode={strat.mode}, pose={np.round(pose, 2)}")


if __name__ == "__main__":
    main()
