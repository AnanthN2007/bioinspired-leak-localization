# Bio-Inspired Chemical Leak Localization for Autonomous Factory Robots

*A sensor-aware simulation study.*

A chemical leak in a factory is dangerous, and the first task is to find where it comes from. Robots carrying gas sensors can do this instead of people, but finding a leak by smell is hard. Escaping gas does not spread as a smooth gradient: turbulence and equipment break it into patchy filaments separated by clean air. Low-cost metal-oxide (MOX) gas sensors respond and recover slowly, so a fast robot can cross a plume without noticing it.

This repository contains:

| What | Where |
|---|---|
| Reproducible Python simulator (factory, wind, filament plume, MOX sensor, robot) | `leaksim/` |
| Five search strategies (random, bacterium, moth, rat stereo sniffing, infotaxis) + sensor-aware variants, A* planning (hardware-agnostic, numpy only) | `leaksim/control/` |
| Strategy benchmark, robustness sweeps | `scripts/run_benchmark.py` |
| Speed vs sensor response time analysis and design rule | `scripts/run_sweep.py` |
| Animations (GIF / MP4) | `scripts/make_animation.py`, `results/anim_*.gif` |
| Interactive website (runs in the browser) | `docs/` → GitHub Pages |
| ROS 2 node template and a plain control-loop example | `hardware/` |
| Draft results write-up | `report/results_draft.md` |
| Generated tables and figures | `results/` |

**Live demo:** https://ananthn2007.github.io/bioinspired-leak-localization/ (once GitHub Pages is switched on, see below).

![Rat stereo sniffing demo](results/anim_rat.gif)

## Quick start

You need Python 3.10 or newer.

```bash
git clone https://github.com/AnanthN2007/bioinspired-leak-localization.git
cd bioinspired-leak-localization
pip install -r requirements.txt

python -m pytest                                   # 15 quick tests, a few seconds
python scripts/plume_diagnostics.py                # plume snapshot + intermittency check
python scripts/make_animation.py --strategy rat    # results/anim_rat.gif
python scripts/run_benchmark.py --trials 100       # ~10 min on 4 cores
python scripts/run_sweep.py --trials 30            # ~25 min on 4 cores
python scripts/build_site.py                       # copy the new figures into the website
```

Everything is seeded. Running the same command twice gives identical numbers, and every strategy is tested on exactly the same leak positions, start points and wind.

To try the website locally: `cd docs && python -m http.server`, then open http://localhost:8000.

## The model

All parameters live in [`configs/factory_default.yaml`](configs/factory_default.yaml). Change the file or pass overrides, for example `load_config(overrides={"sensor.tau_rise": 4.0})`.

**Factory.** A 30 × 20 m hall with storage tanks, process skids, pipe racks and a partition wall, rasterised on a 0.25 m grid.

**Wind** (`leaksim/wind.py`). Ventilation flow through the hall is a potential flow around the equipment: Laplace's equation for the velocity potential, no flux into equipment, open outer boundary. Because it is linear we solve it once for a unit wind along x and once along y, so any wind direction is a cheap weighted sum. The mean direction and speed drift slowly (Ornstein–Uhlenbeck, default ±15°, 30 s memory). Turbulent mixing is stronger in a band around equipment, standing in for wakes that potential flow cannot produce.

**Plume** (`leaksim/plume.py`). A filament model after Farrell et al. (2002). The leak releases puffs at a Poisson rate. Each puff is carried by the local wind plus a coloured-noise eddy velocity, diffuses, cannot enter equipment, and grows (r² grows linearly in time) so it dilutes. Concentration is the sum of Gaussian puffs. Clean air between puffs gives the intermittent, on/off signal of real plumes (`results/figures/intermittency.png`).

**MOX sensor** (`leaksim/sensor.py`). Steady-state response `a·C^β` (β = 0.6), first-order dynamics with a rise time constant τ and a slower recovery time constant (3τ by default), additive noise and a detection threshold (0.4 ppm).

**Robot** (`leaksim/robot.py`). Differential drive with a top speed, turn-rate limit and 0.25 m body radius. Hitting equipment stops it and counts a collision. For the rat strategy it also carries a stereo pair: two more MOX sensors of the same type on arms, 0.6 m apart and 0.2 m ahead of the centre (`robot.stereo_baseline`, `robot.stereo_forward`). The pair has its own noise stream, so adding it changes no single-sensor result.

## The strategies

All strategies use one interface (`leaksim/control/interface.py`): an `Observation` (time, pose, raw gas reading, local wind) goes in and a `Command` (forward speed, turn rate) comes out. They also get the floor plan and the sensor's datasheet values. A shared safety layer steers around equipment.

* **Random walk.** Straight runs in random directions. Baseline.
* **Gradient ascent.** Run-and-tumble: keep going while the reading rises, turn randomly when it does not.
* **Moth surge-and-cast.** Surge upwind on contact; cast crosswind in widening zig-zags when contact is lost; sweep crosswind across the hall (lawnmower) when lost for long.
* **Rat stereo sniffing** (`rat`). Rats compare the odour at their left and right nostrils and turn toward the stronger side (Rajan et al., 2006), and feel the airflow with their whiskers (Yu et al., 2016). While either sensor is in gas the robot heads upwind, turned toward the stronger sensor by an angle proportional to the left/right contrast (L − R)/(L + R). When contact is lost it scans side to side, starting on the side that smelled stronger last; when lost for long it uses the moth's crosswind sweep, so rat and moth differ only in how they track.
* **Infotaxis + A\*.** A probability map of the leak position, updated with every hit and miss through a plume-shaped detection model. Moves go where the expected entropy drops most (Vergassola et al., 2007). Once 50% of the probability lies within 1.5 m of the best cell, A* plans an obstacle-free path there.
* **Sensor-aware variants** (`moth_aware`, `rat_aware`, `infotaxis_aware`). They invert the sensor's first-order lag (`C_now ≈ y + τ·dy/dt`, from two averaging windows) to estimate the gas the sensor is seeing *now*, and infotaxis attributes each observation to where the robot actually was.

## Metrics

Success (reaching within 1 m of the leak within the time budget), time to find, path efficiency (shortest obstacle-free path ÷ distance travelled, successful runs), final source-estimate error, collisions, and time of first detection.

## Results

See [`report/results_draft.md`](report/results_draft.md) for the write-up. Tables are in `results/benchmark_summary.md` and `results/design_rule.md`, figures in `results/figures/`.

## Switching on the website (GitHub Pages)

1. On GitHub, open the repository and click **Settings** (top bar).
2. In the left menu click **Pages**.
3. Under **Build and deployment → Source** choose **Deploy from a branch**.
4. Under **Branch** choose **main** and folder **/docs**, then click **Save**.
5. After a minute or two the site is live at https://ananthn2007.github.io/bioinspired-leak-localization/

## Moving to a real robot

`leaksim/control/` only depends on numpy and never imports the simulator. `hardware/minimal_loop.py` shows the whole integration in 60 lines (replace four functions with your robot's drivers). `hardware/ros2_leak_seeker.py` is an untested ROS 2 node template that subscribes to odometry, the gas reading, an anemometer and the map, and publishes `/cmd_vel`. Measure your sensor's τ with a step test (expose it to a gas puff, fit the rise and decay) and pass it in.

## Limitations

* 2D only, and the flow is potential flow plus stochastic turbulence, not CFD. Real wakes, recirculation zones and thermal plumes are not modelled.
* The plume parameters are chosen to give realistic intermittency, not fitted to a specific gas or hall.
* The infotaxis detection model is deliberately simpler than the simulator (it ignores obstacles), so model mismatch is part of the test.
* Trial counts are modest (100 per strategy, 30 per sweep cell). Confidence intervals are reported.

## References

* Farrell, J. A., Murlis, J., Long, X., Li, W., & Cardé, R. T. (2002). Filament-based atmospheric dispersion model to achieve short time-scale structure of odor plumes. *Environmental Fluid Mechanics*, 2, 143–169.
* Vergassola, M., Villermaux, E., & Shraiman, B. I. (2007). 'Infotaxis' as a strategy for searching without gradients. *Nature*, 445, 406–409.
* Kennedy, J. S. (1983). Zigzagging and casting as a programmed response to wind-borne odour: a review. *Physiological Entomology*, 8, 109–120.
* Lilienthal, A., & Duckett, T. (2004). Building gas concentration gridmaps with a mobile robot. *Robotics and Autonomous Systems*, 48, 3–16.
* Rajan, R., Clement, J. P., & Bhalla, U. S. (2006). Rats smell in stereo. *Science*, 311, 666–670. https://doi.org/10.1126/science.1122096
* Yu, Y. S. W., Graff, M. M., Bresee, C. S., Man, Y. B., & Hartmann, M. J. Z. (2016). Whiskers aid anemotaxis in rats. *Science Advances*, 2, e1600716. https://doi.org/10.1126/sciadv.1600716
* Martinez, D., Rochel, O., & Hugues, E. (2006). A biomimetic robot for tracking specific odors in turbulent plumes. *Autonomous Robots*, 20, 185–195.
