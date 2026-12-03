"""Use the engine without the server: currents that hold a magnetic ball in the six-coil cube.

The hold at the centre of the cube, and how it changes as the ball moves down
the vertical axis until 5 A per coil is no longer enough.

    uv run python examples/hold_ball.py
"""

from __future__ import annotations

import numpy as np

from fluxlab_engine import BasisCache, HoldLimits, MagneticSphere, hold_solve, presets

coils = presets.six_coil_cube().coils
ball = MagneticSphere("Ball", (0.0, 0.0, 0.0))  # 12.7 mm N42, free to turn
limits = HoldLimits(max_current=5.0, min_field=0.5e-3)  # amperes per coil, tesla at the ball
weight = float(np.linalg.norm(ball.weight()))

hold = hold_solve(coils, ball, limits=limits)
print(f"Centre of the cube: {hold.status}, net force {hold.net_force_ratio:.0e} × weight")
for coil, current, power in zip(coils, hold.currents, hold.power, strict=True):
    print(f"  {coil.name}: {current:+.3f} A, {power:.3f} W")
print(f"  total {hold.total_power:.2f} W, |B| at the ball {1e3 * np.linalg.norm(hold.B):.3f} mT")

# A balance point, not a stable hold: the stiffness has at least one negative eigenvalue.
k = hold.stiffness
print(f"  stiffness {', '.join(f'{v:+.3f}' for v in k.eigenvalues)} N/m; the ball leaves fastest along "
      f"±{np.round(k.unstable_direction, 3) + 0.0}, time constant {1e3 * k.time_constant:.1f} ms")
print(f"  force reserve {hold.reserve.force / weight:.2f} × weight "
      f"({hold.reserve.frozen_force / weight:.2f} before the ball has turned)")

# Down the vertical axis. The basis cache keeps what depends on geometry only; `near` keeps the sign of
# the solution from flipping between neighbouring positions.
print("\n z [mm]  status         peak [A]  power [W]  time constant [ms]")
cache = BasisCache()
near = hold.currents
for z in np.arange(0, -45, -5) * 1e-3:
    step = hold_solve(coils, ball, (0, 0, z), limits, near=near, reserve=False, cache=cache)
    near = step.currents if step.solved else near
    least = f"  (least peak found {step.least_peak_current:.2f} A)" if step.status == "over_current" else ""
    print(f" {1e3 * z:6.0f}  {step.status:13s}  {step.max_current:7.3f}  {step.total_power:9.2f}  "
          f"{1e3 * step.stiffness.time_constant:9.1f}{least}")
