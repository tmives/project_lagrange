"""Use the engine without the server: score coil layouts on how they hold a magnetic ball.

The scorecard of the six-coil cube and of eight coils on the corners of the
workspace, and what moving one coil of the cube does to it.

    uv run python examples/layout_score.py

The lattice here is 3 x 3 x 3 positions, which takes a few seconds per layout.
The figures quoted in docs/em-model.md are on 5 x 5 x 5.
"""

from __future__ import annotations

import dataclasses

import numpy as np

from fluxlab_engine import (
    HoldLimits,
    MagneticSphere,
    Pose,
    hold_map,
    keepout_clearance,
    presets,
    region_grid,
)

ball = MagneticSphere("Ball", (0.0, 0.0, 0.0))  # 12.7 mm N42, free to turn; its position is not used
limits = HoldLimits(max_current=5.0, min_field=0.5e-3)  # amperes per coil, tesla at the ball


def score(label, scene):
    """Solve the hold over the ball-centre region of the scene's workspace and print the scorecard."""
    grid = region_grid(scene.workspace, ball.radius, (3, 3, 3))
    card = hold_map(scene.coils, ball, grid, limits, reserve=True, reserve_stride=2).scorecard()
    clearance = float(np.min(keepout_clearance(scene.coils, scene.workspace)))
    print(f"{label}")
    print(f"  held within {limits.max_current:g} A at {card.n_feasible} of {card.n_positions} positions "
          f"({card.n_limit_active} with a coil at the limit), {card.n_over_current} balance only above it")
    print(f"  power         worst {card.power.worst:7.2f} W   median {card.power.median:6.2f} W   "
          f"worst at {np.round(1e3 * card.power.position, 2)} mm")
    print(f"  peak current  worst {card.peak_current.worst:7.2f} A   median {card.peak_current.median:6.2f} A")
    print(f"  fall-away     worst {1e3 * card.time_constant.worst:7.2f} ms  "
          f"median {1e3 * card.time_constant.median:6.2f} ms")
    print(f"  reserve       worst {card.reserve.worst / card.weight:7.2f}      "
          f"median {card.reserve.median / card.weight:6.2f}  x weight, at {card.reserve.count} positions")
    print(f"  jumps between neighbours: {card.n_jump_pairs} of {card.n_pairs} pairs")
    print(f"  windings clear of the keep-out by {round(1e3 * clearance, 2) + 0.0:.2f} mm")
    print(f"  flags: {', '.join(card.flags) or 'none'}")
    return card


cube = presets.six_coil_cube()
cards = {
    "Six-coil cube": score("Six-coil cube", cube),
    "Eight coils on the corners": score("Eight coils on the corners", presets.eight_coil_corners()),
}

# Move one coil: the top coil of the cube (Z+), 30 mm further out along its axis.
coils = list(cube.coils)
top = coils[4]
coils[4] = dataclasses.replace(top, pose=Pose(top.pose.position + np.array([0.0, 0.0, 0.03]), top.pose.rotation))
moved = dataclasses.replace(cube, coils=tuple(coils))
cards["Cube, top coil 30 mm out"] = score("Cube, top coil 30 mm out", moved)

# A layout that misses the current limit somewhere is ranked all the same, on its worst-case power.
# `rank_key(prefer_coverage=True)` puts layouts that hold everywhere within the limit first.
print("\nRanked on worst-case power:")
for label, card in sorted(cards.items(), key=lambda item: item[1].rank_key()):
    print(f"  {card.objective:7.2f} W  {label}{'  (flagged)' if card.flags else ''}")
