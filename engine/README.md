# fluxlab-engine

Pure-Python magnetostatics for circular air-core coils: B and its gradient at arbitrary points, per coil and
combined, with validity masks, the force and torque on a permanent-magnet sphere in that field, and the coil currents that hold the sphere at a position. SI throughout, no I/O, no web dependencies; usable directly from scripts and notebooks.

See `docs/em-model.md` in the repository for the model, its assumptions and the validation gates.

```python
from fluxlab_engine import field_B, presets

scene = presets.single_coil()
print(field_B(scene.coils, [0.0, 0.0, 0.0]))  # tesla
```

Force on a magnetic ball (12.7 mm N42 by default), with its weight:

```python
from fluxlab_engine import presets, target_force

scene = presets.coil_above_ball()
print(target_force(scene.coils, scene.target).net_force)  # newtons
```

Currents that hold the ball at the centre of the six-coil cube, within 5 A and with at least 0.5 mT at the ball:

```python
from fluxlab_engine import MagneticSphere, hold_solve, presets

hold = hold_solve(presets.six_coil_cube().coils, MagneticSphere("Ball", (0, 0, 0)))
print(hold.status, hold.currents, hold.total_power)       # feasible, amperes per coil, watts
print(hold.stiffness.time_constant, hold.reserve.force)   # seconds, newtons
```
