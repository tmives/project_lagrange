import numpy as np
import pytest

from fluxlab_engine import CircularCoil, Pose, on_axis_profile
from fluxlab_engine.reference import analytic as ref
from helpers import R1, R2, I, L, N, bench_coil


def test_bench_coil_profile_matches_closed_form_within_target():
    p = on_axis_profile(bench_coil())
    assert p.closed_form.startswith("thick coil")
    assert p.max_rel_deviation < 1e-6
    assert p.s[0] == -p.s[-1] == pytest.approx(-4 * R2)
    centre = len(p.s) // 2
    assert p.s[centre] == 0.0
    assert p.b_axial[centre] == pytest.approx(ref.thick_coil_on_axis_Bz(0.0, R1, R2, L, N, I), rel=1e-6)
    np.testing.assert_allclose(p.b_axial, p.b_axial_closed_form, rtol=1e-5)


def test_profile_follows_a_tilted_offset_coil():
    coil = bench_coil((0.01, 0.02, -0.03), (1, -1, 2))
    p = on_axis_profile(coil, half_length=0.1, n=11)
    np.testing.assert_allclose(p.points[5], coil.pose.position, atol=1e-15)
    np.testing.assert_allclose(p.points[-1] - p.points[0], 0.2 * coil.axis, atol=1e-15)
    np.testing.assert_allclose(p.b_axial, on_axis_profile(bench_coil(), half_length=0.1, n=11).b_axial, rtol=1e-10)


def test_profile_scales_with_drive_and_stays_defined_at_zero_current():
    base = on_axis_profile(bench_coil())
    flipped = on_axis_profile(bench_coil(polarity=-1))
    np.testing.assert_allclose(flipped.b_axial, -base.b_axial, rtol=1e-14)
    off = on_axis_profile(bench_coil(enabled=False))
    assert not off.b_axial.any() and not off.b_axial_closed_form.any()
    assert off.max_rel_deviation == pytest.approx(base.max_rel_deviation)
    assert np.isfinite(on_axis_profile(bench_coil(current=0.0)).max_rel_deviation)


@pytest.mark.parametrize("r1,r2,length,name", [
    (0.05, 0.05, 0.0, "filament loop"),
    (0.05, 0.05, 0.08, "thin solenoid"),
    (0.03, 0.05, 0.0, "flat spiral"),
])
def test_degenerate_windings_use_their_own_closed_form(r1, r2, length, name):
    p = on_axis_profile(CircularCoil("c", Pose.identity(), r1, r2, length, 100, 2.0))
    assert p.closed_form.startswith(name)
    assert p.max_rel_deviation < 1e-5


def test_invalid_arguments():
    with pytest.raises(ValueError):
        on_axis_profile(bench_coil(), n=1)
    with pytest.raises(ValueError):
        on_axis_profile(bench_coil(), half_length=0.0)
