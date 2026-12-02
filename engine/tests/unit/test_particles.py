"""Charged test particles: kinematics, the integrator on fields with known
orbits, stopping at the box and at windings, start points, and whole runs."""

import math

import numpy as np
import pytest
from scipy import constants

from fluxlab_engine import BasisCache, CircularCoil, presets, winding_clearance
from fluxlab_engine.analysis import particles as P
from helpers import bench_coil

EV = constants.e
ELECTRON, POSITRON, PROTON = P.SPECIES
BIG = ([-10.0] * 3, [10.0] * 3)


def electron(energy_eV: float = 100.0) -> P.ChargedParticle:
    return P.ChargedParticle(ELECTRON.charge, ELECTRON.mass, energy_eV * EV)


def uniform(b) -> P.Field:
    b = np.asarray(b, dtype=float)
    return lambda points: np.broadcast_to(b, points.shape)


def test_species_are_the_codata_particles():
    assert [s.id for s in P.SPECIES] == ["electron", "positron", "proton"]
    assert ELECTRON.charge == -constants.e and POSITRON.charge == constants.e == PROTON.charge
    assert ELECTRON.mass == POSITRON.mass == constants.m_e and PROTON.mass == constants.m_p


def test_slow_particle_kinematics_are_newtonian():
    e = electron(100.0)
    v = math.sqrt(2 * e.kinetic_energy / e.mass)
    assert e.speed == pytest.approx(v, rel=3e-4)  # 5.93e6 m/s, 2 % of c
    assert e.momentum == pytest.approx(e.mass * v, rel=1e-4)
    assert e.rigidity == pytest.approx(3.372e-5, rel=1e-3)
    assert e.gyroradius(8.9585e-3) == pytest.approx(3.764e-3, rel=1e-3)
    assert e.gyroperiod(8.9585e-3) == pytest.approx(2 * math.pi * e.mass / (constants.e * 8.9585e-3), rel=3e-4)
    assert e.curvature == pytest.approx(-1 / e.rigidity)
    assert e.gyroradius(0.0) == math.inf and e.gyroperiod(0.0) == math.inf


def test_fast_particle_kinematics_are_relativistic():
    e = electron(1e6)  # 1 MeV: gamma about 2.96
    assert e.gamma == pytest.approx(1 + 1e6 * EV / (constants.m_e * constants.c**2))
    assert e.speed == pytest.approx(constants.c * math.sqrt(1 - 1 / e.gamma**2), rel=1e-12)
    assert e.speed / constants.c == pytest.approx(0.9411, abs=1e-4)
    assert e.momentum == pytest.approx(e.gamma * e.mass * e.speed, rel=1e-12)
    # The orbit closes after one gyroperiod: circumference over speed.
    assert e.gyroperiod(0.01) == pytest.approx(2 * math.pi * e.gyroradius(0.01) / e.speed, rel=1e-12)
    assert electron(1e9).speed < constants.c and electron(1e15).speed <= constants.c


def test_a_proton_is_stiffer_than_an_electron_of_the_same_energy():
    p = P.ChargedParticle(PROTON.charge, PROTON.mass, 100 * EV)
    assert p.rigidity / electron(100).rigidity == pytest.approx(math.sqrt(constants.m_p / constants.m_e), rel=1e-3)
    assert p.curvature > 0


@pytest.mark.parametrize("charge,mass,energy", [(0.0, 1e-30, 1e-17), (1e-19, 0.0, 1e-17), (1e-19, -1e-30, 1e-17),
                                                (1e-19, 1e-30, 0.0), (1e-19, 1e-30, -1.0), (math.nan, 1e-30, 1e-17),
                                                (1e-19, math.inf, 1e-17)])
def test_unphysical_particles_are_rejected(charge, mass, energy):
    with pytest.raises(ValueError):
        P.ChargedParticle(charge, mass, energy)


def test_uniform_field_orbit_is_a_circle_of_the_gyroradius():
    e = electron()
    r = e.gyroradius(0.01)
    turn = 0.1
    tr = P.trace(uniform([0, 0, 0.01]), [[0, 0, 0]], [[1, 0, 0]], e.curvature, turn * r, 400, *BIG)
    path = tr.points[0]
    assert tr.frame_count[0] == 400 and tr.end[0] == P.END_PATH
    np.testing.assert_allclose(path[:, 2], 0.0, atol=1e-18)
    # Vertices lie on a circle through the start whose radius is short by turn^2 / 12.
    radius = r * (turn / 2) / math.tan(turn / 2)
    np.testing.assert_allclose(np.hypot(path[:, 0], path[:, 1] - radius), radius, rtol=1e-12)
    assert radius / r == pytest.approx(1 - turn**2 / 12, rel=1e-5)


@pytest.mark.parametrize("species,side", [(ELECTRON, +1), (POSITRON, -1), (PROTON, -1)])
def test_sense_of_gyration_follows_the_sign_of_the_charge(species, side):
    """F = q v x B: with B along +z and v along +x, a negative charge is pushed towards +y."""
    particle = P.ChargedParticle(species.charge, species.mass, 100 * EV)
    r = particle.gyroradius(0.01)
    tr = P.trace(uniform([0, 0, 0.01]), [[0, 0, 0]], [[1, 0, 0]], particle.curvature, 0.05 * r, 32, *BIG)
    path = tr.points[0]
    assert np.all(side * path[1:, 1] > 0)
    # Seen from the tip of B, a negative charge circles counter-clockwise.
    assert side * (path[1, 0] * path[2, 1] - path[1, 1] * path[2, 0]) > 0


def test_gyration_phase_is_exact_in_a_uniform_field_at_any_step():
    e = electron()
    b = np.array([0.003, -0.004, 0.012])
    strength = np.linalg.norm(b)
    for turn in (0.05, 0.7, 2.5):
        step = turn * e.gyroradius(strength)
        tr = P.trace(uniform(b), [[0, 0, 0]], [[1, 2, -0.5]], e.curvature, step, 21, *BIG)
        u0 = np.array([1, 2, -0.5]) / np.linalg.norm([1, 2, -0.5])
        axis = b / strength
        # du/ds = k u x B turns u about B by -k |B| per metre.
        angle = -e.curvature * strength * step * 20
        expected = (u0 * math.cos(angle) + np.cross(axis, u0) * math.sin(angle)
                    + axis * np.dot(axis, u0) * (1 - math.cos(angle)))
        np.testing.assert_allclose(tr.direction[0], expected, atol=1e-12)


def test_helix_keeps_its_pitch_and_advances_along_the_field():
    e = electron()
    b0 = 0.01
    r = e.gyroradius(b0)
    pitch = math.radians(60)
    u0 = [math.sin(pitch), 0.0, math.cos(pitch)]
    step = 0.05 * r
    tr = P.trace(uniform([0, 0, b0]), [[0, 0, 0]], [u0], e.curvature, step, 1001, *BIG, substeps=2)
    path = tr.points[0]
    np.testing.assert_allclose(np.diff(path[:, 2]), step * math.cos(pitch), rtol=1e-12)
    centre = [0.0, r * math.sin(pitch)]
    np.testing.assert_allclose(np.hypot(path[:, 0] - centre[0], path[:, 1] - centre[1]), r * math.sin(pitch),
                               rtol=1e-3)


def test_speed_is_conserved_in_a_strongly_varying_field():
    def field(points):
        x, y, z = points.T
        return 0.02 * np.column_stack([np.sin(40 * y), np.cos(55 * z) + x * 30, np.sin(35 * x * y * 1e2) + 1.0])

    rng = np.random.default_rng(2)
    starts = rng.uniform(-0.02, 0.02, size=(50, 3))
    tr = P.trace(field, starts, P.isotropic_directions(50, rng), electron().curvature, 2e-4, 400, *BIG, substeps=3)
    np.testing.assert_allclose(np.linalg.norm(tr.direction, axis=1), 1.0, atol=1e-12)
    # Chords are never longer than the path between their ends.
    chords = np.linalg.norm(np.diff(tr.points, axis=1), axis=2)
    assert chords.max() <= 2e-4 * (1 + 1e-12) and chords.min() > 1e-4


def test_no_field_gives_straight_lines_that_end_on_the_box():
    lower, upper = [-0.05] * 3, [0.05] * 3
    starts = [[0.0, 0.0, 0.0], [0.01, -0.02, 0.03], [0.04, 0.04, 0.04]]
    directions = [[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [1.0, 1.0, 0.5]]
    tr = P.trace(uniform([0, 0, 0]), starts, directions, electron().curvature, 0.003, 200, lower, upper)
    assert list(tr.end) == [P.END_BOX] * 3
    ends = tr.points[np.arange(3), tr.frame_count - 1]
    np.testing.assert_allclose(ends[0], [0.05, 0, 0], atol=1e-15)
    np.testing.assert_allclose(ends[1], [0.01, -0.02, -0.05], atol=1e-15)
    np.testing.assert_allclose(ends[2], [0.05, 0.05, 0.045], atol=1e-15)
    assert tr.frame_count[0] == math.ceil(0.05 / 0.003) + 1
    for k in range(3):
        path = tr.points[k, :tr.frame_count[k]]
        direction = np.array(directions[k]) / np.linalg.norm(directions[k])
        np.testing.assert_allclose(np.cross(path - path[0], direction), 0.0, atol=1e-15)
        # Frames after the last one repeat it.
        held = tr.points[k, tr.frame_count[k]:]
        np.testing.assert_array_equal(held, np.broadcast_to(ends[k], held.shape))
    np.testing.assert_array_equal(tr.valid.sum(axis=1), tr.frame_count)
    assert tr.n_particles == 3 and tr.n_frames == 200


def test_a_trapped_particle_runs_to_the_path_limit():
    e = electron()
    r = e.gyroradius(0.01)
    tr = P.trace(uniform([0, 0, 0.01]), [[0, 0, 0]], [[1, 0, 0]], e.curvature, 0.2 * r, 64, [-0.05] * 3, [0.05] * 3)
    assert tr.end[0] == P.END_PATH and tr.frame_count[0] == 64


def test_path_is_retraced_by_the_opposite_charge_going_backwards():
    """The scheme is time-reversible: reversing the velocity and the sign of the charge undoes a path."""
    scene = presets.six_coil_cube()
    ws = scene.workspace
    lattice = P.FieldLattice.sample(scene.coils, ws.lower, ws.upper, (16, 16, 16))
    e = electron(30.0)
    start, direction = [[0.01, -0.015, 0.02]], [[0.3, 0.5, -0.4]]
    out = P.trace(lattice, start, direction, e.curvature, 5e-4, 61, ws.lower, ws.upper, substeps=2)
    assert out.frame_count[0] == 61
    back = P.trace(lattice, out.points[:, -1], -out.direction, -e.curvature, 5e-4, 61, ws.lower, ws.upper, substeps=2)
    np.testing.assert_allclose(back.points[0, ::-1], out.points[0], atol=1e-13)
    assert np.linalg.norm(out.points[0, -1] - out.points[0, 0]) > 5e-3


def _bottle(b0: float, length: float) -> P.Field:
    """B_z = B0 (1 + z^2 / L^2) with the radial part that makes it divergence-free."""
    def field(points):
        x, y, z = points.T
        return b0 * np.column_stack([-x * z / length**2, -y * z / length**2, 1 + (z / length) ** 2])
    return field


def test_integration_converges_at_second_order():
    e = electron()
    field = _bottle(0.01, 0.02)
    r = e.gyroradius(0.01)

    def end_point(substeps: int) -> np.ndarray:
        tr = P.trace(field, [[0.002, -0.001, 0.003]], [[0.3, 0.5, 0.4]], e.curvature, 0.5 * r, 41, *BIG,
                     substeps=substeps)
        return tr.points[0, -1]

    reference = end_point(512)
    errors = [np.linalg.norm(end_point(n) - reference) for n in (2, 4, 8)]
    assert 3.6 < errors[0] / errors[1] < 4.4 and 3.6 < errors[1] / errors[2] < 4.4
    assert errors[2] < 0.01 * r


def test_magnetic_mirror_reflects_where_the_adiabatic_invariant_says():
    """A particle leaving the mid-plane of a magnetic bottle at pitch angle a
    turns back where B = B0 / sin^2 a, as long as its orbit is small against
    the length over which the field changes."""
    b0, length = 0.01, 0.1
    bottle = _bottle(b0, length)
    e = electron()
    r = e.gyroradius(b0)
    assert r / length < 0.04
    pitch = math.radians(60)
    # Start one perpendicular gyroradius off the axis, so the orbit circles the axis.
    start = [[0.0, -r * math.sin(pitch), 0.0]]
    tr = P.trace(bottle, start, [[math.sin(pitch), 0.0, math.cos(pitch)]], e.curvature, 0.1 * r, 4000, *BIG)
    z = tr.points[0, :, 2]
    turning = length * math.sqrt(1 / math.sin(pitch) ** 2 - 1)
    assert z.max() == pytest.approx(turning, rel=0.02)
    assert z.min() == pytest.approx(-turning, rel=0.02)  # and it bounces at the other end too


def test_particles_stop_on_the_winding_surface_never_inside_it():
    coil = bench_coil()
    windings = P.Windings([coil])
    rng = np.random.default_rng(4)
    starts = rng.uniform(-0.07, 0.07, size=(400, 3))
    starts = starts[winding_clearance(coil, starts) > 1e-3]
    aim = rng.uniform(-1, 1, size=starts.shape) * [0.05, 0.05, 0.015]
    tr = P.trace(uniform([0, 0, 0]), starts, aim - starts, electron().curvature, 4e-3, 100, [-0.08] * 3, [0.08] * 3,
                 windings=windings)
    hit = tr.end == P.END_WINDING
    assert hit.sum() > 200 and (tr.end == P.END_BOX).sum() > 20
    assert (winding_clearance(coil, tr.points[tr.valid]) > 0).all()
    last = tr.points[np.arange(len(starts)), tr.frame_count - 1]
    assert winding_clearance(coil, last[hit]).max() < 1e-8
    # Stopped particles never step further.
    assert tr.frame_count[hit].max() < 100


def test_a_step_longer_than_a_thin_winding_does_not_jump_it():
    sheet = CircularCoil.from_diameters("thin", (0, 0, 0), (0, 0, 1), 0.040, 0.044, 0.1, 100, 1.0)
    windings = P.Windings([sheet])
    assert windings.thinnest == pytest.approx(0.002)
    angles = np.linspace(0, 2 * np.pi, 60, endpoint=False)
    starts = np.column_stack([0.001 * np.cos(angles), 0.001 * np.sin(angles), np.linspace(-0.03, 0.03, 60)])
    outward = np.column_stack([np.cos(angles + 0.3), np.sin(angles + 0.3), 0.2 * np.sin(3 * angles)])
    tr = P.trace(uniform([0, 0, 0]), starts, outward, 1.0, 0.007, 30, [-0.06] * 3, [0.06] * 3, windings=windings)
    assert list(tr.end) == [P.END_WINDING] * 60
    last = tr.points[np.arange(60), tr.frame_count - 1]
    np.testing.assert_allclose(np.hypot(last[:, 0], last[:, 1]), 0.020, atol=1e-8)


def test_windings_agree_with_the_engine_clearance_and_ignore_drive():
    coils = [bench_coil(position=(0.01, 0.0, 0.0), axis=(1, 2, 0.5)),
             bench_coil(position=(-0.06, 0.03, 0.0), axis=(0, 0, 1), enabled=False),
             CircularCoil.filament("loop", (0, 0, 0.05), (0, 0, 1), 0.03)]
    windings = P.Windings(coils)
    rng = np.random.default_rng(6)
    points = rng.uniform(-0.12, 0.12, size=(20_000, 3))
    expected = np.zeros(len(points), dtype=bool)
    for coil in coils:
        expected |= winding_clearance(coil, points) <= 0
    np.testing.assert_array_equal(windings.inside(points), expected)
    assert expected.sum() > 300
    # The disabled coil still stops particles; the filament has no volume.
    assert windings.inside([[-0.06 + 0.04, 0.03, 0.0]])[0]
    assert len(windings) == 3 and len(P.Windings([])) == 0 and P.Windings([coils[2]]).thinnest == math.inf


def test_only_windings_that_reach_the_box_are_kept():
    cube = presets.six_coil_cube()
    ws = cube.workspace
    assert len(P.Windings(cube.coils).near(ws.lower, ws.upper)) == 0
    assert len(P.Windings(cube.coils).near(ws.lower - 0.03, ws.upper + 0.03)) == 6
    single = presets.single_coil()
    assert len(P.Windings(single.coils).near(single.workspace.lower, single.workspace.upper)) == 1


def test_starts_outside_the_box_or_in_copper_do_not_move():
    windings = P.Windings([bench_coil()])
    tr = P.trace(uniform([0, 0, 0.01]), [[0.2, 0, 0], [0.04, 0, 0], [0, 0, 0]], [[1, 0, 0]] * 3, 1.0, 1e-3, 10,
                 [-0.1] * 3, [0.1] * 3, windings=windings)
    assert list(tr.frame_count) == [1, 1, 10]
    assert list(tr.end) == [P.END_BOX, P.END_WINDING, P.END_PATH]


def test_trace_rejects_bad_input():
    args = dict(curvature=1.0, step=1e-3, n_frames=4, lower=[-1] * 3, upper=[1] * 3)
    field = uniform([0, 0, 1])
    with pytest.raises(ValueError, match="same shape"):
        P.trace(field, [[0, 0, 0]], [[1, 0, 0], [0, 1, 0]], **args)
    with pytest.raises(ValueError, match="non-zero"):
        P.trace(field, [[0, 0, 0]], [[0, 0, 0]], **args)
    with pytest.raises(ValueError, match="finite"):
        P.trace(field, [[0, np.nan, 0]], [[1, 0, 0]], **args)
    for bad in (dict(step=0.0), dict(n_frames=0), dict(substeps=0)):
        with pytest.raises(ValueError):
            P.trace(field, [[0, 0, 0]], [[1, 0, 0]], **{**args, **bad})
    empty = P.trace(field, np.empty((0, 3)), np.empty((0, 3)), **args)
    assert empty.points.shape == (0, 4, 3) and empty.n_particles == 0


def test_directions_are_isotropic_unit_vectors():
    u = P.isotropic_directions(20_000, np.random.default_rng(0))
    np.testing.assert_allclose(np.linalg.norm(u, axis=1), 1.0, atol=1e-14)
    assert np.abs(u.mean(axis=0)).max() < 0.02
    # Uniform on the sphere: each component is uniform on [-1, 1], so its square averages 1/3.
    np.testing.assert_allclose((u**2).mean(axis=0), 1 / 3, atol=0.01)


def test_samplers_cover_their_shapes():
    rng = np.random.default_rng(1)
    box = P.BoxSampler([0, 0, 0], [0.1, 0.2, 0.3])(5000, rng)
    assert box.min(axis=0) == pytest.approx([0, 0, 0], abs=2e-3)
    assert box.max(axis=0) == pytest.approx([0.1, 0.2, 0.3], abs=2e-3)

    plane = P.PlaneSampler([0.01, 0.02, 0.03], [2, 0, 0], [0, 0, 3], 0.05, 0.02)(5000, rng)
    np.testing.assert_allclose(plane[:, 1], 0.02)
    assert plane[:, 0].min() == pytest.approx(-0.04, abs=1e-3) and plane[:, 0].max() == pytest.approx(0.06, abs=1e-3)
    assert plane[:, 2].min() == pytest.approx(0.01, abs=1e-3) and plane[:, 2].max() == pytest.approx(0.05, abs=1e-3)

    np.testing.assert_array_equal(P.PointSampler([1, 2, 3])(4, rng), [[1, 2, 3]] * 4)
    for bad in (dict(u=[0, 0, 0]), dict(u=[1, 0, 1]), dict(half_extent_u=0.0), dict(v=[0, np.nan, 1])):
        with pytest.raises(ValueError):
            P.PlaneSampler(**{**dict(origin=[0, 0, 0], u=[1, 0, 0], v=[0, 0, 1], half_extent_u=1, half_extent_v=1),
                              **bad})


def test_start_points_are_redrawn_until_they_are_in_the_box_and_out_of_the_copper():
    coil = bench_coil()
    windings = P.Windings([coil])
    lower, upper = [-0.0508] * 3, [0.0508] * 3
    starts = P.draw_starts(P.BoxSampler(lower, upper), 500, np.random.default_rng(0), lower, upper, windings)
    assert starts.points.shape == (500, 3)
    assert (winding_clearance(coil, starts.points) > 0).all()
    # The winding fills 14 % of the box.
    assert starts.rejected_outside == 0 and 40 < starts.rejected_inside_winding < 140

    wide = P.PlaneSampler([0, 0, 0.03], [1, 0, 0], [0, 1, 0], 0.2, 0.2)
    starts = P.draw_starts(wide, 300, np.random.default_rng(0), lower, upper, windings)
    assert len(starts.points) == 300 and starts.rejected_outside > 1000 and starts.rejected_inside_winding == 0
    assert np.all(np.abs(starts.points) <= 0.0508)


def test_impossible_start_points_give_no_particles_and_say_why():
    windings = P.Windings([bench_coil()])
    lower, upper = [-0.0508] * 3, [0.0508] * 3
    rng = np.random.default_rng(0)
    buried = P.draw_starts(P.PointSampler([0.04, 0, 0]), 50, rng, lower, upper, windings)
    assert len(buried.points) == 0 and buried.rejected_inside_winding == 50 and buried.rejected_outside == 0
    away = P.draw_starts(P.PointSampler([0.2, 0, 0]), 50, rng, lower, upper, windings)
    assert len(away.points) == 0 and away.rejected_outside == 50 and away.rejected_inside_winding == 0
    fine = P.draw_starts(P.PointSampler([0, 0, 0]), 50, rng, lower, upper, windings)
    assert len(fine.points) == 50 and fine.rejected_outside == fine.rejected_inside_winding == 0


def test_step_plan_resolves_the_tightest_orbit_and_the_lattice():
    e = electron()
    tight = e.gyroradius(0.013)
    plan = P.plan_steps(e, 0.013, pitch=0.003175, path_length=0.8, max_frames=4096)
    assert plan.step == pytest.approx(P.MAX_TURN_PER_FRAME * tight)
    assert plan.substeps == 3 and plan.step / plan.substeps <= P.MAX_TURN_PER_STEP * tight
    assert plan.n_frames == math.ceil(0.8 / plan.step) + 1
    assert plan.path_length >= 0.8 and plan.path_length - 0.8 < plan.step

    # A weak field: the lattice pitch, not the orbit, sets the frame spacing.
    weak = P.plan_steps(e, 1e-4, pitch=0.003175, path_length=0.8, max_frames=4096)
    assert weak.step == 0.003175 and weak.substeps == 1 and weak.n_frames == 253
    # No field at all.
    none = P.plan_steps(e, 0.0, pitch=0.003175, path_length=0.8, max_frames=4096)
    assert none.step == 0.003175 and none.substeps == 1
    # A short path is one step.
    assert P.plan_steps(e, 1e-4, pitch=0.003175, path_length=0.001, max_frames=4096).n_frames == 2


def test_step_plan_shortens_the_path_rather_than_coarsening_it():
    e = electron(1.0)  # 1 eV: orbits of a third of a millimetre in 13 mT
    plan = P.plan_steps(e, 0.013, pitch=0.003175, path_length=0.8, max_frames=1000)
    assert plan.step == pytest.approx(P.MAX_TURN_PER_FRAME * e.gyroradius(0.013))
    assert plan.n_frames == 1000 and plan.path_length < 0.2
    with pytest.raises(ValueError):
        P.plan_steps(e, 0.013, pitch=0.003, path_length=0.0, max_frames=100)
    with pytest.raises(ValueError):
        P.plan_steps(e, 0.013, pitch=0.003, path_length=0.8, max_frames=1)


def _run(scene, particle=None, count=120, **kw) -> P.ParticleRun:
    ws = scene.workspace
    return P.simulate(scene.coils, particle or electron(), ws.lower, ws.upper, P.BoxSampler(ws.lower, ws.upper),
                      count, 0.5, **kw)


def test_run_in_the_single_coil_preset():
    scene = presets.single_coil()
    coil, ws = scene.coils[0], scene.workspace
    run = _run(scene)
    tr = run.trajectories
    assert tr.n_particles == 120 and run.starts.rejected_inside_winding > 0
    assert run.plan.substeps == 3 and tr.n_frames == run.plan.n_frames
    # About 13 mT next to the winding, 8.96 mT at the centre.
    assert 0.011 < run.strongest_field < 0.015 and 0 < run.weakest_field < 0.002
    assert run.frame_interval == pytest.approx(run.plan.step / electron().speed)

    path = tr.points[tr.valid]
    assert np.all(path >= ws.lower) and np.all(path <= ws.upper)
    assert (winding_clearance(coil, path) > 0).all()
    counts = run.end_counts()
    assert sum(counts.values()) == 120 and counts["box"] > 60 and counts["winding"] > 0
    # Flags mark frames next to the copper, and only frames on a path.
    assert 0 < run.reduced_accuracy.sum() < 0.3 * tr.valid.sum()
    assert not (run.reduced_accuracy & ~tr.valid).any()
    assert winding_clearance(coil, tr.points[run.reduced_accuracy]).max() < 0.012


def test_run_is_repeatable_and_the_seed_changes_it():
    scene = presets.six_coil_cube()
    a, b, c = _run(scene, seed=7), _run(scene, seed=7), _run(scene, seed=8)
    np.testing.assert_array_equal(a.trajectories.points, b.trajectories.points)
    assert not np.array_equal(a.starts.points, c.starts.points)
    assert a.end_counts()["winding"] == 0 and not a.reduced_accuracy.any()
    assert a.starts.rejected_inside_winding == 0


def test_run_orbits_have_the_local_gyroradius():
    """Near the centre of the Helmholtz pair the field is uniform: a particle
    launched across it circles with rigidity / |B|."""
    scene = presets.build_preset("helmholtz")
    ws = scene.workspace
    e = electron(20.0)
    lattice = P.FieldLattice.sample(scene.coils, ws.lower, ws.upper, (32, 32, 32))
    b = lattice([[0.0, 0.0, 0.0]])[0]
    r = e.gyroradius(float(np.linalg.norm(b)))
    assert 0.5e-3 < r < 2e-3
    tr = P.trace(lattice, [[0.0, -r, 0.0]], [[1, 0, 0]], e.curvature, 0.05 * r, 400, ws.lower, ws.upper)
    path = tr.points[0]
    assert tr.end[0] == P.END_PATH
    np.testing.assert_allclose(np.hypot(path[:, 0], path[:, 1]), r, rtol=5e-3)
    assert np.abs(path[:, 2]).max() < 0.02 * r


def test_stronger_current_tightens_orbits_and_reversal_mirrors_them():
    scene = presets.single_coil()
    ws = scene.workspace
    coil = scene.coils[0]
    cache = BasisCache()

    def run(current: float, charge: float = ELECTRON.charge) -> P.ParticleRun:
        particle = P.ChargedParticle(charge, ELECTRON.mass, 100 * EV)
        return P.simulate([coil.with_drive(current=current)], particle, ws.lower, ws.upper,
                          P.PointSampler([0.0, 0.0, 0.0]), 40, 0.3, cache=cache)

    base, double = run(3.0), run(6.0)
    # The lattice and the check points are each computed once; the second current re-weights both.
    assert cache.misses == 2 and cache.hits == 2
    assert double.strongest_field == pytest.approx(2 * base.strongest_field)
    assert double.plan.step == pytest.approx(base.plan.step / 2)
    # Reversing the current is the same as reversing the charge.
    np.testing.assert_allclose(run(-3.0).trajectories.points, run(3.0, POSITRON.charge).trajectories.points, atol=1e-12)


def test_no_active_coil_means_straight_flight_past_solid_copper():
    scene = presets.single_coil()
    off = [scene.coils[0].with_drive(enabled=False)]
    ws = scene.workspace
    run = P.simulate(off, electron(), ws.lower, ws.upper, P.BoxSampler(ws.lower, ws.upper), 200, 0.5)
    assert run.strongest_field == 0.0 and run.lattice.contributing == ()
    tr = run.trajectories
    for k in range(tr.n_particles):
        path = tr.points[k, :tr.frame_count[k]]
        if len(path) > 2:
            np.testing.assert_allclose(np.cross(path[1:] - path[0], path[1] - path[0]), 0.0, atol=1e-12)
    # The copper of a coil that is switched off still stops particles, but flags no field values.
    assert run.end_counts()["winding"] > 0 and not run.reduced_accuracy.any()
    assert (winding_clearance(off[0], tr.points[tr.valid]) > 0).all()


def test_field_of_selected_coils_only():
    scene = presets.six_coil_cube()
    one = _run(scene, include=[0], count=20)
    assert one.lattice.contributing == (0,)
    assert one.strongest_field < _run(scene, count=20).strongest_field * 1.5
    assert not np.array_equal(one.trajectories.points, _run(scene, count=20).trajectories.points)


def test_simulate_needs_particles_and_reports_none_when_starts_are_impossible():
    scene = presets.single_coil()
    ws = scene.workspace
    with pytest.raises(ValueError):
        P.simulate(scene.coils, electron(), ws.lower, ws.upper, P.BoxSampler(ws.lower, ws.upper), 0, 0.5)
    run = P.simulate(scene.coils, electron(), ws.lower, ws.upper, P.PointSampler([0.04, 0, 0]), 10, 0.5)
    assert run.trajectories.n_particles == 0 and run.starts.rejected_inside_winding == 10
    assert run.end_counts() == {"box": 0, "winding": 0, "path_limit": 0}
    assert run.reduced_accuracy.shape == (0, run.plan.n_frames)
