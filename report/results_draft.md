# Results (first draft)

*Draft generated from the first full benchmark run. Numbers come from `results/benchmark_summary.md`, `results/robustness.csv` and `results/design_rule.md`; rerun the scripts to regenerate them. Wording is a starting point for the report, not final text.*

## 1. Set-up

All experiments use the default factory in `configs/factory_default.yaml`: a 30 × 20 m hall with three tanks, two skids, two pipe racks and a partition wall. Wind speed is 0.8 m/s with a direction drawn uniformly per trial and a slow ±15° drift. The leak is placed at a random free point at least 0.6 m from equipment, and the robot starts at a random free point at least 8 m away. The MOX sensor has β = 0.6, τ_rise = 1 s, τ_decay = 3 s, noise σ = 0.02 and a 0.4 ppm threshold. The robot drives at 0.5 m/s with a 1.5 rad/s turn limit. A trial succeeds when the robot comes within 1 m of the leak within 300 s. Every strategy is run on the same 100 seeded scenarios.

The plume is strongly intermittent. At fixed points 2, 5, 10 and 15 m downwind of the leak the concentration is above the detection threshold only 53%, 59%, 64% and 67% of the time, with peaks 5–10 times the mean (`results/figures/intermittency.png`). Close to the source the plume is narrow and meanders across the probe; further away it is wider but more diluted.

## 2. Strategy benchmark (100 trials each)

| Strategy | Success % [95% CI] | Median time to find [s] | Path efficiency | Median estimate error [m] | Collisions / trial |
|---|---|---|---|---|---|
| Random walk | 25 [18–34] | 128 | 0.31 | 10.5 | 0 |
| Gradient ascent | 20 [13–29] | 147 | 0.28 | 12.3 | 0 |
| Moth surge-and-cast | 56 [46–65] | 137 | 0.38 | 7.4 | 0 |
| Moth, sensor-aware | 55 [45–64] | 149 | 0.39 | 7.3 | 0 |
| Rat stereo sniffing | 63 [53–72] | 120 | 0.42 | 4.4 | 0 |
| Rat stereo, sensor-aware | 63 [53–72] | 106 | 0.44 | 4.3 | 0 |
| Infotaxis + A* | 98 [93–99] | 79 | 0.48 | 0.9 | 0 |
| Infotaxis + A*, sensor-aware | 96 [90–98] | 86 | 0.49 | 0.8 | 0 |

Observations:

* **Gradient ascent is no better than a random walk** (20% vs 25%, overlapping intervals). In a filament plume the reading rises and falls as the robot enters and leaves puffs, so the local "gradient" mostly points nowhere. This is the core motivation for bio-inspired strategies.
* **Moth surge-and-cast doubles the success rate** of the reactive baselines. Most of its failures are trials in which it never meets the plume: it registered gas in only 56% of trials, but when it did it reached the source 77% of the time. Its weakness is the search phase, not the tracking.
* **Rat stereo sniffing beats the moth on every metric**: 63% vs 56% success, 120 s vs 137 s median time, path efficiency 0.42 vs 0.38 and a final estimate error of 4.4 m vs 7.4 m. On the same 100 scenarios the rat succeeded in 12 that the moth failed and the moth in 5 that the rat failed (paired sign test p = 0.14, so the success gain alone is suggestive rather than significant at this trial count). The gain comes from tracking: given that gas was detected, the rat reached the leak in 89% of trials against the moth's 77%. Both share the same crosswind search, so both miss the plume in roughly 45% of trials.
* **Infotaxis with A\* is the clear winner**: near-certain success, the fastest median time and an estimate error below 1 m. It uses misses as information too, so it narrows the source down even before strong contact, and the A* phase turns a confident estimate into an efficient, collision-free path.
* **No collisions** occurred in any strategy, because all share the same map-based safety layer.
* At the default sensor (τ = 1 s, 0.5 m/s, so v·τ = 0.5 m) the sensor-aware variants bring no gain. Lag only matters once the robot moves far relative to τ; see Section 3.

## 3. Sensor response time vs safe speed (central analysis)

We swept robot speed (0.25–3 m/s) against sensor rise time (0.25–8 s, recovery = 3×rise), 30 trials per cell per strategy. To separate sensing from coverage, every trial gets the same 150 m travel budget, so a faster robot gets no extra ground.

**Infotaxis is clearly limited by sensor lag.** At τ = 0.25 s it succeeds in 77–100% of trials at every speed; at τ = 8 s success drops from 87% at 0.25 m/s to 30–47% at 1–3 m/s (`results/figures/speed_vs_lag_infotaxis.png`). Plotting success against the product v·τ (the distance travelled during one sensor time constant) collapses the grid onto one curve (`results/figures/design_rule_collapse.png`). A fitted curve `s = s_max / (1 + (v·τ / L50)^k)` gives s_max = 97%, L50 = 11 m and k = 1.16. Success stays above 80% of its maximum while

> **v · τ ≤ 3.3 m**, i.e. **v_max ≈ 3.3 m / τ_rise**.

A per-τ fit of the highest speed that keeps 90% of the best success gives v_safe ≈ 1.6 · τ^-0.47 m/s, which says the same thing more conservatively. In practice: a typical low-cost MOX sensor with τ ≈ 2–5 s limits a belief-based robot to roughly 0.7–1.5 m/s, while a 0.5 s sensor allows the fastest speeds we tested.

**Correcting the lag removes most of the penalty.** The sensor-aware infotaxis estimates the current concentration from the slope of the reading and attributes each observation to the right position. It keeps 73–97% success across the whole grid, including τ = 8 s, and its fitted L80 rises to about 23 m (beyond the tested range). Its remaining drop at 3 m/s happens at every τ, so it comes from motion (turn-rate limit, coarser decisions), not from the sensor.

**The moth strategy shows no clear lag limit in this range** (success 40–73% everywhere, fitted L50 outside the tested range). Its success is dominated by whether the search phase finds the plume at all, which hides the lag effect. A follow-up should measure tracking success *given contact* to isolate it.

**Rat stereo sniffing is the least lag-sensitive reactive strategy.** Averaged over speeds, the plain rat falls only from 66% at τ = 0.25 s to 54% at τ = 8 s, while infotaxis falls from 92% to 53% and the moth from 58% to 47%. At the slowest sensor the stereo robot is as good as infotaxis without lag correction. A left/right comparison is made at one instant, and both sensors lag by the same amount, so the sign of the difference survives a slow sensor; a comparison over time (moth surge triggers, gradient ascent, infotaxis' position attribution) does not. Its pooled fit gives L80 ≈ 9 m, about three times the infotaxis limit.

**Lag correction breaks the rat at slow sensors.** The sensor-aware rat matches the plain rat up to τ = 2 s but collapses to 32% at τ = 4 s and 14% at τ = 8 s. The deconvolution `y + τ·dy/dt` multiplies the noise by τ (and the recovery τ is 3× larger), so with a slow sensor both nostrils report false hits almost all the time; the robot stays in its upwind tracking mode and never starts the crosswind search. It is the same failure as the sensor-aware moth at high noise (Section 4): reactive rules should be fed the raw comparison, and lag correction belongs in a probabilistic estimator.

## 4. Robustness

Success rate (%) when one condition is made harder (33 trials per point):

| Condition | Random | Gradient | Moth | Moth aware | Rat | Rat aware | Infotaxis | Infotaxis aware |
|---|---|---|---|---|---|---|---|---|
| Sensor noise 0 / 0.05 / 0.15 | 24 / 24 / 24 | 24 / 21 / 21 | 61 / 61 / 64 | 67 / 61 / **9** | 64 / 61 / 58 | 70 / 58 / **15** | 100 / 97 / 97 | 94 / 94 / 94 |
| Wind drift 5° / 15° / 40° | 24 / 24 / 15 | 21 / 21 / 27 | 48 / 61 / 58 | 58 / 61 / 55 | 61 / 64 / 61 | 64 / 70 / 73 | 94 / 97 / 91 | 91 / 94 / 97 |
| Turbulence 0.005 / 0.02 / 0.08 m²/s | 12 / 24 / 12 | 21 / 21 / 24 | 67 / 61 / 55 | 61 / 61 / 61 | 64 / 64 / 70 | 67 / 70 / 64 | 97 / 97 / 88 | 100 / 94 / 97 |

* **The rat holds up in stronger turbulence and a wandering wind** (61–70% throughout), where the moth slips to 48–55%. Steering by the left/right contrast keeps it inside the plume even when the wind direction it measures is off.
* **Lag correction amplifies noise.** The sensor-aware moth (9%) and the sensor-aware rat (15%) both collapse to 9% at high sensor noise, because differentiating a noisy reading creates false "hits" that trigger surges in the wrong place. Infotaxis tolerates the same correction because each observation only nudges a probability map. Design implication: deconvolve only with enough filtering, or feed the corrected signal to a probabilistic estimator rather than a reactive rule.
* Stronger turbulence and a wandering wind cost infotaxis a few points, consistent with its plume model being simpler than the simulated plume.

## 5. Take-aways for the design of a leak-seeking robot

1. Do not rely on concentration gradients over time in a turbulent factory; use wind direction (moth), a simultaneous left/right comparison (rat) or a probabilistic source estimate (infotaxis).
2. If the robot must use a slow, cheap sensor and a simple reactive controller, give it two sensors: stereo sniffing loses the least to sensor lag (54% at τ = 8 s, level with infotaxis).
3. Keep the distance travelled per sensor time constant below about 3 m (v ≤ 3.3 m / τ) unless the controller compensates for sensor lag.
4. If you do compensate the lag, do it inside a probabilistic estimator; reactive strategies (moth, rat) become fragile to noise and to slow sensors.
5. Separate the problem into *estimate, then plan*: once the belief is concentrated, an A* path to the estimate is faster and safer than continuing to react to the plume.

## 6. Limitations and next steps

* 2D potential flow with stochastic turbulence, not CFD; no recirculation zones or vertical structure.
* Plume parameters are plausible, not calibrated to a particular gas or ventilation system.
* Moderate trial counts (100 per strategy, 30 per sweep cell); intervals are ±10–18 percentage points.
* Next: calibrate the infotaxis detection model from simulator data, give the moth and rat a better search phase (their shared weak point), combine stereo sensing with infotaxis (two observations per step), and test with recorded MOX sensor step responses.
