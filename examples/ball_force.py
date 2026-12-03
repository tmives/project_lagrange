"""Use the engine without the server: force on a magnetic ball under one coil.

The current at which the coil carries the ball's weight, from the closed-form
on-axis gradient, and the net force the engine computes at that current.

    uv run python examples/ball_force.py
"""

from __future__ import annotations

import numpy as np

from fluxlab_engine import presets, target_force
from fluxlab_engine.reference import analytic

scene = presets.coil_above_ball()
coil, ball = scene.coils[0], scene.target
assert ball is not None
weight = float(np.linalg.norm(ball.weight()))
print(f"{ball.name}: {1e3 * ball.diameter:.1f} mm, Br {ball.remanence:.2f} T, moment {ball.moment:.4f} A·m², "
      f"mass {1e3 * ball.mass:.3f} g, weight {1e3 * weight:.2f} mN")

# Forces are in newtons; z is up and gravity is along -z.
at_preset = target_force(scene.coils, ball)
print(f"At {coil.current:g} A: magnetic force {1e3 * at_preset.force[2]:.2f} mN "
      f"({at_preset.force[2] / weight:.4f} × weight), net {1e3 * at_preset.net_force[2]:.2f} mN")

# On the axis a ball that is free to turn feels |m| N I |d b_z/dz|, b_z being the field per ampere-turn.
z = float(np.dot(ball.position - coil.pose.position, coil.axis))
per_ampere = abs(analytic.thick_coil_on_axis_dBz_dz(z, coil.inner_radius, coil.outer_radius, coil.length,
                                                    coil.turns, 1.0))
balance = weight / (ball.moment * per_ampere)
balanced = target_force([coil.with_drive(current=balance)], ball)
print(f"Closed-form balance current: {balance:.4f} A")
print(f"Net force at that current: {np.linalg.norm(balanced.net_force) / weight:.1e} × weight "
      "(a balance point, not a stable hold)")
