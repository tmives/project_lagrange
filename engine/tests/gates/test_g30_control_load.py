"""Gate G30: what the coils of a hold draw is a hand calculation, and following the ball does not change it (ADR 0009).

The Control view shows, for the ball where it is, the current of each coil
and the voltage and power of its winding at the temperature it settles at,
with the total current and the total power of the set. Checked here:

- One coil by hand, and the hold of the six-coil cube at the centre by
  hand: the figures in the comments, to the digits given.
- The sums: the total current is the sum of the magnitudes, the total
  power the sum of the coils', the largest voltage that of one coil.
- A hold solved without the force reserve, as it is while the ball is
  followed, has the currents of the hold solved with it.
- Along a path in steps of about a millimetre, with each solve told the
  currents of the one before, the currents change by small steps.

The coil is the placeholder of the presets (ID 60 mm, OD 100 mm, 30 mm
long, 200 turns at a fill of 0.6): 0.48146 ohm at 20 C. In still air of
25 C at 12 W/m^2K its surface of 251.33 cm^2 loses h S = 0.30159 W/K, and
a winding that takes P20 at 20 C settles at

    dT = P20 c / (h S - a P20),    c = 1 + a (25 - 20) = 1.01965,   a = 0.00393 /K

with the power h S dT in it (em-model.md, section 10).
"""

import numpy as np
import pytest

from fluxlab_engine import (
    HeatModel,
    HoldLimits,
    MagneticSphere,
    drive_load,
    hold_solve,
    presets,
)

CUBE = presets.six_coil_cube().coils
BALL = MagneticSphere("Ball", (0.0, 0.0, 0.0))
LIMITS = HoldLimits(5.0)


def test_one_coil_at_five_amperes_by_hand():
    """P20 = 25 x 0.48146 = 12.036 W. dT = 12.036 x 1.01965 / (0.30159 - 0.00393 x 12.036) = 48.26 K.

    Warm: 0.48146 x (1 + 0.00393 x 53.26) = 0.58224 ohm, so 2.911 V and 14.556 W at 5 A,
    against 2.407 V and 12.036 W at 20 C; and 0.30159 x 48.26 = 14.555 W leaves the surface.
    """
    load = drive_load([CUBE[0]], [5.0]).coils[0]
    assert load is not None
    assert load.current == 5.0
    assert load.resistance_20c == pytest.approx(0.48146, abs=1e-5)
    assert load.voltage_20c == pytest.approx(2.407, abs=1e-3)
    assert load.power_20c == pytest.approx(12.036, abs=1e-3)
    assert load.rise == pytest.approx(48.26, abs=0.01)
    assert load.resistance == pytest.approx(0.58224, abs=1e-4)
    assert load.voltage == pytest.approx(2.911, abs=1e-3)
    assert load.power == pytest.approx(14.556, abs=2e-3)
    assert not load.runaway


def test_the_hold_of_the_cube_at_the_centre_by_hand():
    """The hold of gate G17 at the centre: 2.5334 A in the top coil, 1.2470 A in the bottom one, 0.9451 A in each
    of the four at the sides; 5.559 W at 20 C.

                  I [A]     P20 [W]   dT [K]    P [W]     U = P / I [V]
        top       2.5334    3.0901    10.886    3.2831    1.2959
        bottom    1.2470    0.7487     2.556    0.7709    0.6182
        side      0.9451    0.4300     1.462    0.4409    0.4666

    Total current 2.5334 + 1.2470 + 4 x 0.9451 = 7.5608 A. Total power 3.2831 + 0.7709 + 4 x 0.4409 = 5.818 W,
    4.7 % above the figure at 20 C.
    """
    hold = hold_solve(CUBE, BALL, limits=LIMITS, reserve=False)
    assert hold.status == "feasible"
    load = drive_load(CUBE, hold.currents, HeatModel(), driven=hold.contributing)
    by_size = sorted(load.driven, key=lambda coil: -abs(coil.current))
    top, bottom, sides = by_size[0], by_size[1], by_size[2:]

    assert abs(top.current) == pytest.approx(2.5334, abs=1e-4)
    assert (top.power_20c, top.rise, top.power) == pytest.approx((3.0901, 10.886, 3.2831), abs=2e-3)
    assert abs(top.voltage) == pytest.approx(1.2959, abs=2e-4)
    assert abs(bottom.current) == pytest.approx(1.2470, abs=1e-4)
    assert (bottom.power_20c, bottom.rise, bottom.power) == pytest.approx((0.7487, 2.556, 0.7709), abs=2e-3)
    assert abs(bottom.voltage) == pytest.approx(0.6182, abs=2e-4)
    assert len(sides) == 4
    for side in sides:
        assert abs(side.current) == pytest.approx(0.9451, abs=1e-4)
        assert (side.power_20c, side.rise, side.power) == pytest.approx((0.4300, 1.462, 0.4409), abs=2e-3)
        assert abs(side.voltage) == pytest.approx(0.4666, abs=2e-4)

    assert load.total_current == pytest.approx(7.5608, abs=2e-4)
    assert load.total_power == pytest.approx(5.818, abs=2e-3)
    assert load.total_power_20c == pytest.approx(5.559, abs=1e-3)
    assert load.total_power / load.total_power_20c == pytest.approx(1.047, abs=1e-3)
    assert load.max_voltage == abs(top.voltage)
    assert load.max_rise == top.rise


@pytest.mark.parametrize("position", [(0.0, 0.0, 0.0), (0.01, -0.02, 0.015), (-0.025, 0.005, -0.012)])
def test_the_figures_of_a_hold_add_up(position):
    hold = hold_solve(CUBE, BALL, position=position, limits=LIMITS, reserve=False)
    assert hold.status == "feasible"
    heat = HeatModel()
    load = drive_load(CUBE, hold.currents, heat, driven=hold.contributing)
    coils = load.driven
    assert len(coils) == 6
    # The hold's own figures are those at 20 C.
    np.testing.assert_allclose([c.power_20c for c in coils], hold.power, rtol=1e-13)
    np.testing.assert_allclose([c.resistance_20c for c in coils], hold.resistance, rtol=1e-13)
    assert load.total_power_20c == pytest.approx(hold.total_power, rel=1e-13)
    # The totals are sums over the coils, and each coil's power is its voltage times its current.
    assert load.total_current == pytest.approx(float(np.abs(hold.currents).sum()), rel=1e-14)
    assert load.total_power == pytest.approx(sum(c.power for c in coils), rel=1e-14)
    assert load.max_voltage == max(abs(c.voltage) for c in coils)
    for coil in coils:
        assert coil.voltage * coil.current == pytest.approx(coil.power, rel=1e-13)
    # Within the heat limit the warm copper takes 2 to 18 % more than the 20 degree figure.
    assert load.max_rise < heat.max_rise
    assert 1.02 < load.total_power / load.total_power_20c < 1.18


@pytest.mark.parametrize("position", [(0.0, 0.0, 0.0), (0.01, -0.02, 0.015), (0.0, 0.0, -0.02)])
def test_a_hold_without_the_reserve_is_the_hold_with_it(position):
    """Following the ball leaves out the reserve, which takes most of the time of a solve and none of the currents."""
    quick = hold_solve(CUBE, BALL, position=position, limits=LIMITS, reserve=False)
    full = hold_solve(CUBE, BALL, position=position, limits=LIMITS, reserve=True)
    assert quick.status == full.status
    assert quick.reserve is None
    np.testing.assert_allclose(quick.currents, full.currents, rtol=0, atol=1e-12)
    assert quick.total_power == pytest.approx(full.total_power, rel=1e-12)


def test_the_currents_follow_a_ball_that_is_moved_in_small_steps():
    """Twelve steps of 1.35 mm from the centre of the cube, each solve told the currents of the one before."""
    step = np.array([1.0e-3, -0.5e-3, 0.75e-3])
    currents = hold_solve(CUBE, BALL, limits=LIMITS, reserve=False).currents
    changes = []
    for k in range(1, 13):
        hold = hold_solve(CUBE, BALL, position=tuple(k * step), limits=LIMITS, near=currents, reserve=False)
        assert hold.status == "feasible"
        changes.append(float(np.abs(hold.currents - currents).max()))
        currents = hold.currents
    # About 0.1 A per step at most: no coil changes by more than a twentieth of the largest current.
    assert max(changes) < 0.15
    assert min(changes) > 0.01
