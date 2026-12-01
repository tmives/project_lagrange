"""Use the engine without the server: field of the default coil.

    uv run python examples/single_coil.py
"""

from __future__ import annotations

import numpy as np

from fluxlab_engine import PlaneGrid, evaluate, on_axis_profile, presets, probe

scene = presets.single_coil()
coil = scene.coils[0]
print(f"{coil.name}: ID {2e3 * coil.inner_radius:.0f} mm, OD {2e3 * coil.outer_radius:.0f} mm, "
      f"length {1e3 * coil.length:.0f} mm, {coil.turns} turns, {coil.current:g} A")

# Points are in metres, fields in tesla.
points = np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.05], [0.029, 0.0, 0.0], [0.04, 0.0, 0.0]])
result = probe(scene.coils, points)
for point, b, inside, reduced in zip(points, result.B, result.inside_winding, result.reduced_accuracy, strict=True):
    where = ", ".join(f"{1e3 * c:g}" for c in point)
    if inside:
        print(f"B at ({where}) mm: no value, the point is inside the winding")
    else:
        note = "  (reduced accuracy: close to the copper)" if reduced else ""
        print(f"B at ({where}) mm: |B| = {1e3 * np.linalg.norm(b):.4f} mT{note}")

profile = on_axis_profile(coil)
print(f"On-axis deviation from the closed form ({profile.closed_form}): {profile.max_rel_deviation:.1e}")

grid = PlaneGrid.axis_aligned("xz", offset=0.0, half_extent=0.08, resolution=64)
sample = evaluate(scene.coils, grid.points())
valid = ~sample.inside_winding
print(f"XZ slice {grid.shape}: |B| from {1e3 * sample.magnitude[valid].min():.3f} to "
      f"{1e3 * sample.magnitude[valid].max():.3f} mT over {valid.sum()} valid samples; "
      f"{(~valid).sum()} inside the winding, {sample.reduced_accuracy.sum()} flagged as reduced accuracy")
