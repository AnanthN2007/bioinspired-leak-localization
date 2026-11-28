This project builds a simulated factory in which a robot first estimates the plausible source of a leak, then plans an obstacle-avoiding path to it. 
The environment combines a wind field computed around equipment, a filament-based plume model that reproduces realistic intermittency, and a sensor model 
with power-law response, lag and detection threshold. We compare random search, gradient ascent, moth-inspired surge-and-cast, and a belief-based source-estimation 
system across hundreds of randomized trials, measuring success rate, search time, path efficiency and source-estimate error. 
A central analysis quantifies how sensor response time limits safe robot speed, giving a practical design rule.
