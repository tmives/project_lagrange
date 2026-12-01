"""Frozen (scene, points, B) fixtures.

Purpose: catch unintended changes to computed fields. Tolerance 1e-9 of each
case's peak |B|: values come from the same closed-form kernel in float64, so
only library-version rounding differences are expected.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from fluxlab_engine import CircularCoil, Pose, probe

DOC = json.loads((Path(__file__).parent / "fixtures.json").read_text())
REL = DOC["tolerance"]["relative_to_case_peak"]


def _coil(doc: dict) -> CircularCoil:
    g, d = doc["geometry"], doc["drive"]
    return CircularCoil(doc["name"], Pose.from_quat(g["position_m"], g["orientation_quat_xyzw"]),
                        g["inner_radius_m"], g["outer_radius_m"], g["length_m"], g["turns"],
                        d["current_A"], d["polarity"], d["enabled"])


def test_fixture_set_covers_every_preset_and_drive_mode():
    names = {c["name"] for c in DOC["cases"]}
    assert {"single", "opposing-pair", "helmholtz", "anti-helmholtz", "six-coil-cube", "six-coil-cube/uniform_x",
            "six-coil-cube/uniform_y", "six-coil-cube/uniform_z", "mixed"} <= names


@pytest.mark.parametrize("case", DOC["cases"], ids=lambda c: c["name"])
def test_golden(case):
    coils = [_coil(c) for c in case["coils"]]
    result = probe(coils, case["points_m"])
    expected = np.array(case["B_T"])
    per_coil = np.array(case["per_coil_T"])
    assert len(expected) >= 8
    assert not result.inside_winding.any() and not result.reduced_accuracy.any()
    peak = np.abs(per_coil).max()
    np.testing.assert_allclose(result.B, expected, rtol=0, atol=REL * peak)
    np.testing.assert_allclose(result.per_coil, per_coil, rtol=0, atol=REL * peak)
