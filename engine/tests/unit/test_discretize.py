import numpy as np
import pytest

from fluxlab_engine import AdaptiveDiscretization, CircularCoil, Discretization, Pose, filament_loops


def _coil(r1=0.03, r2=0.05, length=0.03):
    return CircularCoil("c", Pose.identity(), r1, r2, length, 200, 3.0, polarity=-1)


@pytest.mark.parametrize("rule", ["gauss", "midpoint"])
def test_filament_currents_sum_to_the_ampere_turns(rule):
    r, z, i = filament_loops(_coil(), Discretization(5, 7, rule))
    assert len(r) == len(z) == len(i) == 35
    assert i.sum() == pytest.approx(-600.0, rel=1e-14)
    assert np.all((r > 0.03) & (r < 0.05)) and np.all(np.abs(z) < 0.015)


def test_degenerate_dimensions_collapse():
    assert len(filament_loops(_coil(0.05, 0.05, 0.03), Discretization(4, 6))[0]) == 6  # sheet
    assert len(filament_loops(_coil(0.03, 0.05, 0.0), Discretization(4, 6))[0]) == 4  # pancake
    r, z, i = filament_loops(_coil(0.05, 0.05, 0.0), Discretization(4, 6))  # filament
    assert (r.tolist(), z.tolist(), i.tolist()) == ([0.05], [0.0], [-600.0])


def test_invalid_settings():
    for bad in (dict(n_radial=0), dict(n_axial=0), dict(rule="simpson")):
        with pytest.raises(ValueError):
            Discretization(**bad)
    for bad in (dict(tolerance=0.0), dict(tolerance=1.0), dict(max_order=1), dict(inside_order=0)):
        with pytest.raises(ValueError):
            AdaptiveDiscretization(**bad)


def test_adaptive_order_grows_toward_the_winding_and_caps():
    d = AdaptiveDiscretization()
    size = 0.03
    clearance = np.array([10.0, 1.0, 0.3, 0.1, 0.06, 0.05, 0.01]) * size
    orders = d.orders(clearance, size)
    assert np.all(np.diff(orders) >= 0)
    assert orders[0] == 2 and orders[-1] == 64
    np.testing.assert_array_equal(d.is_capped(clearance, size), [False] * 5 + [True, True])


def test_adaptive_order_meets_its_own_rule():
    d = AdaptiveDiscretization()
    size = 0.02
    clearance = np.geomspace(0.06, 20, 50) * size
    required = 0.5 * np.log(1 / d.tolerance) / np.arcsinh(2 * clearance / size)
    assert np.all(d.orders(clearance, size) >= required)


def test_adaptive_inside_and_zero_size():
    d = AdaptiveDiscretization(inside_order=16)
    assert d.orders(np.array([0.0]), 0.03)[0] == 16
    assert d.orders(np.array([0.0, 0.01]), 0.0).tolist() == [1, 1]
    assert not d.is_capped(np.array([0.0]), 0.0).any()


def test_gradient_rule_is_tighter_and_has_the_next_cap():
    d = AdaptiveDiscretization()
    g = d.for_gradient()
    assert g.tolerance == pytest.approx(d.tolerance / 100) and g.max_order == 96
    assert g.inside_order == d.inside_order
    clearance = np.geomspace(0.02, 20, 40) * 0.03
    assert np.all(g.orders(clearance, 0.03) >= d.orders(clearance, 0.03))
    # At the top of the order table there is nothing higher to move to.
    assert AdaptiveDiscretization(max_order=256).for_gradient().max_order == 256
