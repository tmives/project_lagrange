"""Regenerate the golden fixtures in tests/golden/fixtures.json.

Run only after a deliberate, validated change to the physics, and review the
diff: these values are the contract that the API, the UI and any future
second implementation must reproduce.

    python scripts/make_golden.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from fluxlab_engine import CircularCoil, Pose, Scene, probe
from fluxlab_engine import presets as P

OUT = Path(__file__).resolve().parents[1] / "tests" / "golden" / "fixtures.json"


def coil_document(coil: CircularCoil, coil_id: str) -> dict:
    """A coil in the SI scene-document format (unit-suffixed keys)."""
    return {
        "id": coil_id,
        "name": coil.name,
        "geometry": {
            "position_m": coil.pose.position.tolist(),
            "orientation_quat_xyzw": coil.pose.quat_xyzw.tolist(),
            "inner_radius_m": coil.inner_radius,
            "outer_radius_m": coil.outer_radius,
            "length_m": coil.length,
            "turns": coil.turns,
        },
        "drive": {"current_A": coil.current, "polarity": coil.polarity, "enabled": coil.enabled},
    }


def mixed_scene() -> Scene:
    return Scene((
        CircularCoil.from_diameters("tilted", (0.01, -0.02, 0.03), (1, 1, 0.5), 0.06, 0.10, 0.03, 200, 2.0),
        CircularCoil.filament("filament", (-0.04, 0.03, -0.05), (0, 1, 0), 0.035, turns=50, current=1.5, polarity=-1),
        CircularCoil("pancake", Pose.from_axis((0.0, 0.0, -0.09), (0, 0, 1)), 0.01, 0.05, 0.0, 80, -1.0),
        CircularCoil.from_diameters("disabled", (0.08, 0.0, 0.0), (1, 0, 0), 0.06, 0.10, 0.03, 200, 3.0,
                                    enabled=False),
    ))


def cases() -> list[tuple[str, Scene]]:
    out = [(pid, P.build_preset(pid)) for pid in P.PRESETS]
    out += [(f"six-coil-cube/{mode}", P.six_coil_cube(drive_mode=mode)) for mode in P.DRIVE_MODES[1:]]
    out.append(("mixed", mixed_scene()))
    return out


def main() -> None:
    fixtures = []
    for k, (name, scene) in enumerate(cases()):
        rng = np.random.default_rng(1000 + k)
        candidates = np.vstack([np.zeros((1, 3)), rng.uniform(-0.12, 0.12, size=(60, 3))]).round(6)
        result = probe(scene.coils, candidates)
        keep = np.flatnonzero(~(result.inside_winding | result.reduced_accuracy))[:12]
        fixtures.append({
            "name": name,
            "coils": [coil_document(c, f"c{i + 1}") for i, c in enumerate(scene.coils)],
            "points_m": candidates[keep].tolist(),
            "B_T": result.B[keep].tolist(),
            "per_coil_T": result.per_coil[:, keep].tolist(),
        })
    doc = {
        "description": "FluxLab golden fixtures: B [T] at points [m] for scenes in the SI scene-document format. "
                       "All points are outside windings and outside reduced-accuracy zones. "
                       "Regenerate with engine/scripts/make_golden.py.",
        "tolerance": {"relative_to_case_peak": 1e-9},
        "cases": fixtures,
    }
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"wrote {OUT} ({len(fixtures)} cases)")


if __name__ == "__main__":
    main()
