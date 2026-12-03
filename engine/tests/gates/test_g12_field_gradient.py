"""Gate G12: the gradient of B.

The gradient is a sum of closed-form loop derivatives, not a difference of
field values. It is checked against:

- closed forms: a loop on its axis, the centre of an opposed (anti-Helmholtz)
  pair, a thick coil on its axis. Tolerance 1e-12 for filaments (closed forms
  both sides), 1e-6 for the thick coil (adaptive default, measured 1e-8);
- an independent kernel: the explicit derivative expressions of Simpson et
  al., which share no code with the engine's kernel. Tolerance 1e-9, off the
  axis, where those expressions are well conditioned;
- fourth-order central differences of the validated B on a tilted, offset
  thick coil, both run to quadrature convergence. Tolerance 1e-7 of |grad B|
  (the difference stencil; measured 1e-9), and 1e-6 for the adaptive
  default against the same differences (measured 2.5e-7);
- the same quadrature run to convergence, close to the copper of five
  winding shapes. Tolerance 1e-4 on points not flagged `reduced_accuracy`
  (the target for B; measured worst case 2e-6).

Symmetry and zero trace hold by construction (each loop contributes its
three independent derivatives); the first three checks are what show that
the construction is right.
"""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from fluxlab_engine import (
    CircularCoil,
    Discretization,
    Pose,
    field_B,
    field_gradient,
    field_gradient_per_coil,
    reduced_accuracy,
    winding_clearance,
)
from fluxlab_engine.fields.loop_gradient import elliptic_S, loop_field_and_jacobian
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.reference import analytic as ref
from helpers import (
    CONVERGED,
    R1,
    R2,
    SHAPES,
    EllipticBackend,
    I,
    L,
    N,
    axis_points,
    bench_coil,
    near_winding_sample,
    numerical_jacobian_4th,
)

R = 0.05


def _rel(g, g_ref):
    return np.linalg.norm(g - g_ref, axis=(-2, -1)) / np.linalg.norm(g_ref, axis=(-2, -1))


def test_loop_on_axis_matches_closed_form():
    loop = CircularCoil.filament("L", (0, 0, 0), (0, 0, 1), R, turns=N, current=I)
    z = np.linspace(-0.3, 0.3, 601)
    g = field_gradient([loop], axis_points(z))
    expected = ref.loop_on_axis_dBz_dz(z, R, N * I)
    scale = np.abs(expected).max()
    assert np.abs(g[:, 2, 2] - expected).max() / scale < 1e-12
    # Maxwell on the axis: the transverse derivatives are -1/2 of the axial one.
    assert np.abs(g[:, 0, 0] + expected / 2).max() / scale < 1e-12
    assert np.abs(g[:, 1, 1] + expected / 2).max() / scale < 1e-12
    off_diagonal = g[:, ~np.eye(3, dtype=bool)]
    assert np.abs(off_diagonal).max() / scale < 1e-15


def test_loop_kernel_matches_independent_closed_form_derivatives():
    rng = np.random.default_rng(31)
    n = 20000
    rho = rng.uniform(0.02 * R, 3 * R, n)
    z = rng.uniform(-3 * R, 3 * R, n)
    keep = np.hypot(rho - R, z) > 0.02 * R
    rho, z = rho[keep], z[keep]
    a, current = np.full(len(rho), R), np.full(len(rho), N * I)

    (b_rho, b_z), (d_rr, d_rz, d_zz) = loop_field_and_jacobian(a, rho, z, current)
    r_rr, r_rz, r_zr, r_zz = ref.loop_jacobian_cylindrical(rho, z, R, N * I)
    scale = np.sqrt(r_rr**2 + r_rz**2 + r_zr**2 + r_zz**2)
    for ours, theirs in ((d_rr, r_rr), (d_rz, r_rz), (d_rz, r_zr), (d_zz, r_zz)):
        assert np.max(np.abs(ours - theirs) / scale) < 1e-9

    # The kernel's own B agrees with the validated field kernel.
    m_rho, m_z = DEFAULT_BACKEND.loop_B_cyl(a, rho, z, current)
    assert np.max(np.hypot(b_rho - m_rho, b_z - m_z) / np.hypot(m_rho, m_z)) < 1e-11

    # The independent expressions themselves obey div B = 0, which the
    # engine's kernel uses to obtain dB_rho/drho.
    ref_rho, _ = ref.loop_B_cylindrical(rho, z, R, N * I)
    assert np.max(np.abs(r_rr + ref_rho / rho + r_zz) / scale) < 1e-9


def test_loop_kernel_is_well_conditioned_on_the_axis_in_the_plane_and_far_away():
    """Where the textbook expressions divide by rho or cancel: compare with
    limits that are known in closed form."""
    a, current = 0.04, 3.0
    z = np.array([-0.07, -0.01, 0.0, 0.02, 0.09])

    # Approaching the axis the gradient tends to the on-axis closed form,
    # from which it differs by a few (rho/a)^2.
    exact = ref.loop_on_axis_dBz_dz(z, a, current)
    for rho in (0.0, 1e-15, 1e-10, 1e-7):
        _, (d_rr, d_rz, d_zz) = loop_field_and_jacobian(np.full(5, a), np.full(5, rho), z, np.full(5, current))
        tolerance = (1e-12 + 10 * (rho / a) ** 2) * np.abs(exact).max()
        np.testing.assert_allclose(d_zz, exact, rtol=0, atol=tolerance)
        np.testing.assert_allclose(d_rr, -exact / 2, rtol=0, atol=tolerance)
        assert np.abs(d_rz).max() <= 1e-5 * np.abs(exact).max()

    # In the loop's plane B_rho = 0 and B_z is even in z: only dB_rho/dz is non-zero.
    rho = np.array([0.0, 0.01, 0.03, 0.06, 0.2])
    (b_rho, _), (d_rr, d_rz, d_zz) = loop_field_and_jacobian(np.full(5, a), rho, np.zeros(5), np.full(5, current))
    assert np.all(b_rho == 0) and np.all(d_rr == 0) and np.all(d_zz == 0)
    h = 1e-6
    (_, bz_p), _ = loop_field_and_jacobian(np.full(5, a), rho + h, np.zeros(5), np.full(5, current))
    (_, bz_m), _ = loop_field_and_jacobian(np.full(5, a), np.abs(rho - h), np.zeros(5), np.full(5, current))
    np.testing.assert_allclose(d_rz[1:], ((bz_p - bz_m) / (2 * h))[1:], rtol=1e-6)

    # Far away the loop is a dipole of moment I pi a^2 along z.
    far = np.array([[0.7, 0.0, 1.9], [2.5, 0.0, -0.4], [40.0, 0.0, 30.0]])
    loop = CircularCoil.filament("L", (0, 0, 0), (0, 0, 1), a, current=current)
    moment = np.array([0.0, 0.0, current * np.pi * a**2])
    g_dipole = numerical_jacobian_4th(lambda p: ref.dipole_B(p, moment), far, 1e-3 * np.linalg.norm(far, axis=1))
    assert _rel(field_gradient([loop], far), g_dipole).max() < 5 * (a / 0.7) ** 2


def test_series_and_closed_form_of_the_elliptic_function_agree_at_the_switch():
    m = np.array([0.1 - 1e-9, 0.1 + 1e-9])
    s = elliptic_S(m, 1 - m)
    assert abs(s[0] / s[1] - 1) < 1e-8
    assert elliptic_S(np.array([0.0]), np.array([1.0]))[0] == pytest.approx(np.pi / 16, rel=1e-15)


def test_whole_pipeline_agrees_between_two_independent_kernels():
    coil = bench_coil((0.01, -0.02, 0.03), (1, 1, 0.5))
    rng = np.random.default_rng(32)
    pts = rng.uniform(-0.15, 0.15, size=(2000, 3))
    local = coil.pose.to_local(pts)
    pts = pts[np.hypot(local[:, 0], local[:, 1]) > 0.005]
    disc = Discretization(6, 6)
    g = field_gradient([coil], pts, disc)
    assert _rel(g, field_gradient([coil], pts, disc, backend=EllipticBackend())).max() < 1e-9


def test_gradient_matches_differences_of_the_validated_field():
    coil = bench_coil((0.01, -0.02, 0.03), (1, 1, 0.5))
    rng = np.random.default_rng(33)
    pts = rng.uniform(-0.12, 0.12, size=(400, 3))
    pts = pts[winding_clearance(coil, pts) > 0.01]
    g = field_gradient([coil], pts, CONVERGED)
    g_fd = numerical_jacobian_4th(lambda p: field_B([coil], p, CONVERGED), pts, 1e-4)
    assert _rel(g, g_fd).max() < 1e-7
    # The adaptive default against the same differences.
    assert _rel(field_gradient([coil], pts), g_fd).max() < 1e-6


def test_gradient_is_symmetric_and_trace_free():
    coils = [bench_coil((0, 0, 0.07), (0, 0, -1)), bench_coil((0.08, 0, 0), (1, 0.2, 0), current=-2.0)]
    rng = np.random.default_rng(34)
    pts = rng.uniform(-0.1, 0.1, size=(500, 3))
    g = field_gradient(coils, pts)
    scale = np.linalg.norm(g, axis=(1, 2))
    assert np.max(np.abs(g - g.transpose(0, 2, 1)).max(axis=(1, 2)) / scale) < 1e-14
    assert np.max(np.abs(np.trace(g, axis1=1, axis2=2)) / scale) < 1e-14


def test_opposed_pair_centre_gradient_matches_closed_form():
    radius, turns, current, d = 0.1, 100, 1.0, np.sqrt(3) * 0.1
    pair = [
        CircularCoil.filament("a", (0, 0, d / 2), (0, 0, 1), radius, turns, current),
        CircularCoil.filament("b", (0, 0, -d / 2), (0, 0, 1), radius, turns, current, polarity=-1),
    ]
    g = field_gradient(pair, [0.0, 0.0, 0.0])
    expected = ref.opposed_pair_center_gradient(radius, d, turns, current)
    np.testing.assert_allclose(g, np.diag([-expected / 2, -expected / 2, expected]), rtol=1e-12,
                               atol=1e-15 * expected)


def test_thick_coil_on_axis_matches_closed_form(thick):
    z = np.linspace(-0.2, 0.2, 401)
    expected = ref.thick_coil_on_axis_dBz_dz(z, R1, R2, L, N, I)
    g = field_gradient([thick], axis_points(z))
    assert np.abs(g[:, 2, 2] - expected).max() / np.abs(expected).max() < 1e-6
    # The closed form is itself the derivative of the validated on-axis field.
    h = 1e-5
    b_plus, b_minus = (ref.thick_coil_on_axis_Bz(z + s * h, R1, R2, L, N, I) for s in (1, -1))
    fd = (b_plus - b_minus) / (2 * h)
    assert np.abs(fd - expected).max() / np.abs(expected).max() < 1e-7


@pytest.mark.parametrize("r1,r2,length", SHAPES)
def test_adaptive_default_meets_target_near_the_copper(r1, r2, length):
    coil = CircularCoil("C", Pose.identity(), r1, r2, length, 100, 1.0)
    pts, _ = near_winding_sample(coil, 4000, 35)
    flagged = reduced_accuracy(coil, pts)
    err = _rel(field_gradient([coil], pts), field_gradient([coil], pts, CONVERGED))
    assert err[~flagged].max() < 1e-4


def test_rotation_and_translation_covariance():
    rot = Rotation.from_euler("zyx", [30, 50, -20], degrees=True)
    off = np.array([0.03, -0.01, 0.02])
    base = bench_coil()
    moved = CircularCoil(**{**base.__dict__, "pose": Pose(off, rot)})
    pts = np.random.default_rng(36).uniform(-0.1, 0.1, size=(300, 3))
    r = rot.as_matrix()
    expected = np.einsum("ia,nab,jb->nij", r, field_gradient([base], pts), r)
    np.testing.assert_allclose(field_gradient([moved], rot.apply(pts) + off), expected, rtol=1e-10,
                               atol=1e-12 * np.abs(expected).max())


def test_superposition_linearity_and_disabled_coils():
    coils = [bench_coil((0, 0, 0.05)), bench_coil((0, 0, -0.05), current=-1.0),
             bench_coil((0.1, 0, 0), (1, 0, 0), enabled=False)]
    pts = np.random.default_rng(37).uniform(-0.2, 0.2, size=(100, 3))
    per = field_gradient_per_coil(coils, pts)
    assert per.shape == (3, 100, 3, 3)
    assert np.all(per[2] == 0)
    np.testing.assert_allclose(per.sum(axis=0), field_gradient(coils, pts), rtol=1e-14, atol=1e-20)
    doubled = [c.with_drive(current=2 * c.current) for c in coils]
    np.testing.assert_allclose(field_gradient(doubled, pts), 2 * field_gradient(coils, pts), rtol=1e-13, atol=1e-20)


def test_gradient_accepts_arbitrary_grid_shapes():
    grid = np.stack(np.meshgrid(*[np.linspace(-0.1, 0.1, 4)] * 3, indexing="ij"), axis=-1)
    assert field_gradient([bench_coil()], grid, Discretization(2, 2)).shape == (4, 4, 4, 3, 3)
