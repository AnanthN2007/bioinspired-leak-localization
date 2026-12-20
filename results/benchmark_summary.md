| strategy                      |   trials | success %   |   median time to find [s] |   path efficiency |   median estimate error [m] |   collisions / trial |   median first detection [s] |
|:------------------------------|---------:|:------------|--------------------------:|------------------:|----------------------------:|---------------------:|-----------------------------:|
| Random walk                   |      100 | 25 [18-34]  |                       128 |              0.31 |                        10.5 |                    0 |                           72 |
| Gradient ascent               |      100 | 20 [13-29]  |                       147 |              0.28 |                        12.3 |                    0 |                           86 |
| Moth surge-cast               |      100 | 56 [46-65]  |                       137 |              0.38 |                         7.4 |                    0 |                           65 |
| Moth (sensor-aware)           |      100 | 55 [45-64]  |                       149 |              0.39 |                         7.3 |                    0 |                           62 |
| Rat stereo sniffing           |      100 | 63 [53-72]  |                       120 |              0.42 |                         4.4 |                    0 |                           57 |
| Rat stereo (sensor-aware)     |      100 | 63 [53-72]  |                       106 |              0.44 |                         4.3 |                    0 |                           57 |
| Infotaxis + A*                |      100 | 98 [93-99]  |                        79 |              0.48 |                         0.9 |                    0 |                           49 |
| Infotaxis + A* (sensor-aware) |      100 | 96 [90-98]  |                        86 |              0.49 |                         0.8 |                    0 |                           44 |
