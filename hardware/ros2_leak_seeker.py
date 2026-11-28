"""ROS 2 node wrapping the hardware-agnostic strategies in leaksim.control.

UNTESTED TEMPLATE: adapt topic names, frames and sensor scaling to your robot.

Subscribes
    /odom          nav_msgs/Odometry          robot pose (map frame assumed aligned with odom)
    /gas/reading   std_msgs/Float32           raw MOX output, scaled like the simulator (a*C^beta)
    /wind          geometry_msgs/Vector3Stamped  anemometer, world frame [m/s]
    /map           nav_msgs/OccupancyGrid     factory floor plan
Publishes
    /cmd_vel       geometry_msgs/Twist

Run:  ros2 run <your_pkg> ros2_leak_seeker --ros-args -p strategy:=infotaxis_aware -p tau_rise:=1.2
Only leaksim/control (numpy) needs to be on the robot.
"""
import numpy as np
import rclpy
from geometry_msgs.msg import Twist, Vector3Stamped
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.node import Node
from std_msgs.msg import Float32

from leaksim.control import MapInfo, Observation, RobotLimits, SensorInfo, make_strategy


def yaw_from_quat(q):
    return np.arctan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class LeakSeeker(Node):
    def __init__(self):
        super().__init__("leak_seeker")
        p = self.declare_parameters("", [
            ("strategy", "infotaxis_aware"), ("rate_hz", 5.0), ("max_speed", 0.4), ("max_turn_rate", 1.0),
            ("radius", 0.25), ("threshold", 0.58), ("tau_rise", 1.0), ("tau_decay", 3.0), ("noise_std", 0.02),
        ])
        g = {x.name: x.value for x in p}
        self.cfg = g
        self.dt = 1.0 / g["rate_hz"]
        self.pose = None
        self.reading = 0.0
        self.wind = (0.0, 0.0)
        self.strategy = None
        self.t0 = self.get_clock().now()
        self.create_subscription(Odometry, "/odom", self.on_odom, 10)
        self.create_subscription(Float32, "/gas/reading", lambda m: setattr(self, "reading", m.data), 10)
        self.create_subscription(Vector3Stamped, "/wind", lambda m: setattr(self, "wind", (m.vector.x, m.vector.y)), 10)
        self.create_subscription(OccupancyGrid, "/map", self.on_map, 1)
        self.cmd = self.create_publisher(Twist, "/cmd_vel", 10)
        self.create_timer(self.dt, self.tick)

    def on_odom(self, m):
        q = m.pose.pose.orientation
        self.pose = (m.pose.pose.position.x, m.pose.pose.position.y, yaw_from_quat(q))

    def on_map(self, m):
        if self.strategy is not None:
            return
        g = self.cfg
        occ = np.array(m.data, dtype=np.int16).reshape(m.info.height, m.info.width)
        # NOTE: assumes the map origin is (0, 0); subtract m.info.origin from poses otherwise.
        map_info = MapInfo(occ > 50, m.info.resolution)
        self.strategy = make_strategy(
            g["strategy"], map_info,
            SensorInfo(g["threshold"], g["tau_rise"], g["tau_decay"], g["noise_std"]),
            RobotLimits(g["max_speed"], g["max_turn_rate"], g["radius"]),
            np.random.default_rng(0))
        self.started = False

    def tick(self):
        if self.strategy is None or self.pose is None:
            return
        t = (self.get_clock().now() - self.t0).nanoseconds * 1e-9
        obs = Observation(t, self.pose[0], self.pose[1], self.pose[2], self.reading, self.wind[0], self.wind[1], self.dt)
        if not self.started:
            self.strategy.reset(obs)
            self.started = True
        c = self.strategy.step(obs)
        msg = Twist()
        msg.linear.x = float(c.v)
        msg.angular.z = float(c.omega)
        self.cmd.publish(msg)
        est = self.strategy.source_estimate()
        self.get_logger().info(f"mode={self.strategy.mode} estimate=({est[0]:.1f}, {est[1]:.1f})", throttle_duration_sec=2.0)


def main():
    rclpy.init()
    rclpy.spin(LeakSeeker())


if __name__ == "__main__":
    main()
