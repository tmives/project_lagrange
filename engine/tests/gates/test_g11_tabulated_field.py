"""Gate G11: the tabulated field used for tracing field lines.

Reference: the engine's own quadrature, `field_B`, which gates G1 to G8
validate. The table is an interpolated copy of it, so this gate measures
interpolation error only.

Tolerance 1e-3 relative, at every point the table does not flag: ten times
looser than the engine's target, because a field line is a drawing whose
position is not read to four digits. Measured maxima are 9e-4 (bench coil,
flat spiral) down to 7e-5 (long solenoids); they are reported by
`engine/scripts/validation_report.py`.
"""

import numpy as np
import pytest

from fluxlab_engine import (
    CircularCoil,
    Pose,
    TableCache,
    TabulatedField,
    field_B,
    field_B_per_coil,
    presets,
    reduced_accuracy,
)
from fluxlab_engine.assumptions import FIELD_LINE_ACCURACY_TARGET
from helpers import SHAPES, near_winding_sample, rel_err

# Sheet solenoid and flat spiral: one winding dimension is zero.
SHEETS = [(0.040, 0.040, 0.060), (0.010, 0.050, 0.0)]


def _coil(shape) -> CircularCoil:
    return CircularCoil("c", Pose.identity(), *shape, 100, 2.0)


def _far_sample(coil: CircularCoil, n: int, seed: int) -> np.ndarray:
    reach = 6 * coil.outer_radius + coil.length
    return np.random.default_rng(seed).uniform(-reach, reach, (n, 3))


@pytest.mark.parametrize("shape", SHAPES + SHEETS)
def test_unflagged_table_values_match_the_quadrature(shape):
    coil = _coil(shape)
    near, _ = near_winding_sample(coil, 6000, seed=11)
    pts = np.concatenate([near, _far_sample(coil, 2000, seed=12)])
    field = TabulatedField([coil], pts.min(axis=0), pts.max(axis=0))
    sample = field.sample(pts)
    trusted = (sample.margin > 0) & ~sample.reduced_accuracy
    assert trusted.sum() > 2000
    error = rel_err(sample.B[trusted], field_B([coil], pts[trusted]))
    assert error.max() < FIELD_LINE_ACCURACY_TARGET


@pytest.mark.parametrize("shape", SHAPES + SHEETS)
def test_the_table_flags_at_least_what_the_quadrature_flags(shape):
    coil = _coil(shape)
    pts, _ = near_winding_sample(coil, 6000, seed=13)
    sample = TabulatedField([coil], pts.min(axis=0), pts.max(axis=0)).sample(pts)
    outside = sample.margin > 0
    engine_flag = reduced_accuracy(coil, pts)
    assert not (engine_flag & outside & ~sample.reduced_accuracy).any()
    # The band is a few cells wide: most of the near-winding sample stays usable.
    assert sample.reduced_accuracy[outside].mean() < 0.5


@pytest.mark.parametrize("preset", ["six-coil-cube", "anti-helmholtz", "opposing-pair"])
def test_posed_scenes_match_the_quadrature(preset):
    scene = presets.build_preset(preset)
    half = 0.12
    pts = np.random.default_rng(14).uniform(-half, half, (4000, 3))
    field = TabulatedField(scene.coils, [-half] * 3, [half] * 3, cache=TableCache())
    sample = field.sample(pts)
    trusted = (sample.margin > 0) & ~sample.reduced_accuracy
    per_coil = field_B_per_coil(scene.coils, pts[trusted])
    # Each coil's table is within the target of that coil's field, so the sum
    # is within the target of the sum of the coils' magnitudes. Relative to
    # the magnitude of the sum the error has no bound: the sum has nulls.
    bound = FIELD_LINE_ACCURACY_TARGET * np.linalg.norm(per_coil, axis=2).sum(axis=0)
    assert np.all(np.linalg.norm(sample.B[trusted] - per_coil.sum(axis=0), axis=1) < bound)
