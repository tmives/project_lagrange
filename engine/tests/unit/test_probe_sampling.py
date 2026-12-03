import numpy as np
from pytest import approx

from fluxlab_engine import CircularCoil, field_B, field_B_per_coil, field_gradient, probe, validity
from fluxlab_engine import presets as P
from helpers import R1, R2, bench_coil


def test_probe_returns_combined_per_coil_and_magnitude():
    scene = P.six_coil_cube(drive_mode="uniform_z")
    pts = np.array([[0.0, 0.0, 0.0], [0.01, -0.02, 0.03]])
    result = probe(scene.coils, pts)
    assert result.B.shape == (2, 3) and result.per_coil.shape == (6, 2, 3)
    np.testing.assert_allclose(result.B, field_B(scene.coils, pts), rtol=1e-14, atol=1e-20)
    np.testing.assert_allclose(result.per_coil, field_B_per_coil(scene.coils, pts), rtol=1e-14, atol=1e-20)
    np.testing.assert_allclose(result.magnitude, np.linalg.norm(result.B, axis=1))
    assert not result.per_coil[:4].any()  # disabled pairs keep their slot with zeros
    assert not result.inside_winding.any() and not result.reduced_accuracy.any()


def test_probe_accepts_a_single_point():
    assert probe([bench_coil()], [0, 0, 0]).B.shape == (1, 3)


def test_probe_returns_the_gradient_of_the_combined_field():
    scene = P.anti_helmholtz()
    pts = np.array([[0.0, 0.0, 0.0], [0.01, -0.02, 0.03]])
    result = probe(scene.coils, pts)
    assert result.gradient.shape == (2, 3, 3)
    np.testing.assert_array_equal(result.gradient, field_gradient(scene.coils, pts))
    # An opposed pair: the centre is a field null with a gradient along the pair's axis.
    assert np.abs(result.B[0]).max() < 1e-15
    g = result.gradient[0]
    axial = np.abs(np.diag(g)).argmax()
    assert abs(g[axial, axial]) > 1e-2
    assert np.trace(g) == approx(0, abs=1e-14 * abs(g[axial, axial]))


def test_validity_inside_near_and_clear():
    coil = bench_coil()
    pts = np.array([
        [0.04, 0, 0],  # inside the winding
        [R2 + 0.001, 0, 0],  # 1 mm outside: flagged
        [R1 - 0.001, 0, 0],  # 1 mm inside the bore: flagged
        [0.04, 0, 0.015 + 0.001],  # 1 mm above the end face: flagged
        [R2 + 0.003, 0, 0],  # 3 mm outside: clear
        [0, 0, 0],
    ])
    v = validity([coil], pts)
    np.testing.assert_array_equal(v.inside_winding, [True, False, False, False, False, False])
    np.testing.assert_array_equal(v.reduced_accuracy, [False, True, True, True, False, False])


def test_validity_ignores_disabled_coils_and_combines_enabled_ones():
    a, b = bench_coil(), bench_coil((0, 0, 0.1))
    pts = np.array([[0.04, 0, 0], [0.04, 0, 0.1]])
    np.testing.assert_array_equal(validity([a, b], pts).inside_winding, [True, True])
    np.testing.assert_array_equal(validity([a, b.with_drive(enabled=False)], pts).inside_winding, [True, False])
    assert validity([], pts).inside_winding.shape == (2,)


def test_point_on_a_filament_is_invalid_not_zero():
    loop = CircularCoil.filament("f", (0, 0, 0), (0, 0, 1), 0.05)
    v = validity([loop], np.array([[0.05, 0, 0], [0.0501, 0, 0]]))
    np.testing.assert_array_equal(v.inside_winding, [True, False])
    np.testing.assert_array_equal(v.reduced_accuracy, [False, False])


def test_validity_keeps_grid_shape():
    grid = np.zeros((4, 5, 3))
    v = validity([bench_coil()], grid)
    assert v.inside_winding.shape == (4, 5) and v.reduced_accuracy.shape == (4, 5)
