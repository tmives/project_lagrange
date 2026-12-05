"""Gate G29: a spherical workspace is sampled, kept clear and searched as a sphere (ADR 0008).

Workspace: the sphere of radius 50.8 mm inside the default 4 in cube, with
the same margins. Its ball-centre region is the sphere of radius 41.45 mm
for the default ball, its keep-out the sphere of radius 55.8 mm.

    nodes of the region's lattice             none outside the region; the outer ones on its surface
    a map of the hold on it                   the hold solve at every node
    nodes it shares with the box's lattice    the same hold as in the map of the box
    scorecard                                 the worst and the median of its own nodes
    clearance of a winding to the keep-out    the least distance of its surface to the sphere
    layouts of any variables                  outside the keep-out and the openings within 0.2 mm,
                                              placed exactly within 1e-7 m; at no standoff they touch it
    layouts a search returns                  all the rules, and the symmetry asked for

The six-coil cube and the eight corner coils stand around the cube that
bounds the sphere, as they do around a box of that size. The scorecards on
5 x 5 x 5 nodes with the reserve at every second node, beside those of the
box (gate G21):

                           six-coil cube        eight corner coils
                           sphere    box        sphere    box
    held within 5 A        120       108        100       100      of 125
    power, worst           48.9 W    127.8 W    75.3 W    84.6 W
    power, median          9.3 W     10.2 W     37.6 W    33.8 W
    peak current, worst    7.59 A    11.43 A    5.34 A    5.98 A
    reserve, worst         0.70      0.70       0.39      0.02     x weight

The sphere leaves out the corners of the box, where the cube's holds cost
the most: its worst node costs 0.38 of the box's. The corner coils are the
other way about at the median, since the nodes that are drawn in from the
corners of the box are still the ones nearest those coils.
"""

import numpy as np
import pytest

from fluxlab_engine import (
    STATUS_NAMES,
    LayoutSpace,
    MagneticSphere,
    Opening,
    SearchSettings,
    Sphere,
    Winding,
    Workspace,
    ball_centre_region,
    design_key,
    hold_map,
    hold_solve,
    keepout_clearance,
    keepout_region,
    optimise_layout,
    presets,
    region_grid,
    region_slice,
    winding_clearance_to,
    winding_gap,
)
from fluxlab_engine.analysis.optimise import LEVEL

SAMPLED = 2e-4  # [m] what the sampled clearances of the search may be off by
EXACT = 1e-7  # [m] KEEPOUT_TOLERANCE

BALL = MagneticSphere("Ball", (0, 0, 0))
SPHERE = Workspace.sphere()
BOX = Workspace.cube()
REACH = 0.04145  # radius of the ball-centre region [m]
CUBE = presets.six_coil_cube(workspace=SPHERE).coils
CORNERS = presets.eight_coil_corners(workspace=SPHERE).coils
OPENINGS = (Opening("+z", 0.04), Opening("-x", 0.03))


@pytest.mark.parametrize("counts", [(5, 5, 5), (7, 7, 7), (9, 9, 9), (10, 10, 10), (7, 5, 9)])
def test_no_node_is_outside_the_region_and_the_outer_ones_are_on_its_surface(counts):
    workspace = Workspace.sphere((0.01, -0.02, 0.005), 0.06, ball_clearance=0.002)
    region = ball_centre_region(workspace, BALL.radius)
    assert isinstance(region, Sphere) and region.radius == pytest.approx(0.06 - 0.00635 - 0.002)
    grid = region_grid(workspace, BALL.radius, counts)
    points = grid.points()
    assert points.shape == (*counts[::-1], 3) and grid.size == np.prod(counts)
    distance = region.distance(points)
    assert distance.max() <= 1e-12 * region.radius
    outer = np.ones(points.shape[:3], dtype=bool)
    outer[1:-1, 1:-1, 1:-1] = False
    np.testing.assert_allclose(distance[outer], 0.0, atol=1e-12 * region.radius)
    assert distance[~outer].max() < -0.1 * region.radius
    # The ball at any node is inside the workspace by the clearance.
    assert (np.linalg.norm(points - workspace.center, axis=-1) + BALL.radius).max() <= 0.06 - 0.002 + 1e-12


@pytest.fixture(scope="module")
def disc():
    return hold_map(CUBE, BALL, region_slice(SPHERE, BALL.radius, "y", 0.0, (7, 7)))


def test_a_map_on_a_sphere_is_the_solve_at_each_node(disc):
    assert disc.status.shape == (7, 1, 7)
    assert np.linalg.norm(disc.points, axis=-1).max() <= REACH * (1 + 1e-12)
    for node in np.ndindex(disc.status.shape):
        one = hold_solve(CUBE, BALL, position=disc.points[node], reserve=False)
        assert STATUS_NAMES[disc.status[node]] == one.status
        assert disc.limit_active[node] == one.limit_active
        assert disc.power[node] == pytest.approx(one.total_power, rel=1e-6)
        if one.status == "over_current":
            assert disc.peak_current[node] == pytest.approx(one.least_peak_current, rel=1e-4)
    # The cube's mirror symmetry, which the lattice has too.
    np.testing.assert_allclose(disc.power, disc.power[:, :, ::-1], rtol=1e-6)
    np.testing.assert_array_equal(disc.status, disc.status[:, :, ::-1])


def test_nodes_shared_with_the_box_lattice_hold_the_same(disc):
    # Both regions reach 41.45 mm along the axes, so the lattices share their nodes there.
    square = hold_map(CUBE, BALL, region_slice(BOX, BALL.radius, "y", 0.0, (7, 7)))
    for node in [(3, 0, i) for i in range(7)] + [(k, 0, 3) for k in range(7)]:
        np.testing.assert_allclose(disc.points[node], square.points[node], atol=1e-15)
        assert disc.status[node] == square.status[node]
        assert disc.power[node] == pytest.approx(square.power[node], rel=1e-6)
    # Off the axes the disc's nodes are drawn in: the corner of the square comes onto the circle.
    assert np.linalg.norm(square.points[0, 0, 0]) == pytest.approx(REACH * np.sqrt(2))
    assert np.linalg.norm(disc.points[0, 0, 0]) == pytest.approx(REACH)


@pytest.fixture(scope="module")
def cards():
    def card(coils, workspace):
        return hold_map(coils, BALL, region_grid(workspace, BALL.radius, (5, 5, 5)), reserve=True, reserve_stride=2)

    return {"cube": card(CUBE, SPHERE), "corners": card(CORNERS, SPHERE)}


def test_scorecard_of_a_sphere_is_over_its_own_nodes(cards):
    held = cards["cube"]
    card = held.scorecard()
    assert (card.n_positions, card.n_pairs) == (125, 300)
    feasible = held.feasible
    assert card.n_feasible == int(feasible.sum())
    assert card.power.worst == pytest.approx(float(np.nanmax(held.power)), rel=1e-12)
    assert card.power.median == pytest.approx(float(np.nanmedian(held.power[np.isfinite(held.power)])), rel=1e-12)
    # The worst position is a node, and it is in the region.
    assert np.linalg.norm(card.power.position) <= REACH * (1 + 1e-12)
    assert np.any(np.all(np.isclose(held.points, card.power.position, atol=1e-12), axis=-1))
    # The reserve is evaluated at every second node, as in a box.
    assert card.reserve.count == int(feasible[::2, ::2, ::2].sum())


def test_scorecards_of_the_two_reference_layouts(cards):
    cube, corners = (cards[name].scorecard() for name in ("cube", "corners"))
    assert (cube.n_feasible, corners.n_feasible) == (120, 100)
    assert cube.power.worst == pytest.approx(48.93, rel=2e-3)
    assert cube.power.median == pytest.approx(9.285, rel=2e-3)
    assert cube.peak_current.worst == pytest.approx(7.59, rel=2e-3)
    assert corners.power.worst == pytest.approx(75.27, rel=2e-3)
    assert corners.power.median == pytest.approx(37.61, rel=2e-3)
    assert corners.peak_current.worst == pytest.approx(5.34, rel=2e-3)
    assert cube.reserve.worst / cube.weight == pytest.approx(0.696, abs=0.01)
    assert corners.reserve.worst / corners.weight == pytest.approx(0.393, abs=0.01)
    # The same coils have an easier worst case in the sphere than in the box around it (127.8 W, gate G21).
    assert cube.power.worst < 0.4 * 127.8
    assert "over_current" in cube.flags and "over_current" in corners.flags


def _surface(coil, n=60000, seed=0):
    """Random points on the surface of a coil's winding."""
    rng = np.random.default_rng(seed)
    a, b, h = coil.inner_radius, coil.outer_radius, coil.length / 2
    phi = rng.uniform(0, 2 * np.pi, n)
    t = rng.uniform(0, 1, n)
    part = rng.integers(0, 4, n)
    rho = np.select([part == 0, part == 1], [a, b], default=a + (b - a) * t)
    z = np.select([part == 0, part == 1, part == 2], [h * (2 * t - 1), h * (2 * t - 1), h], default=-h)
    return coil.pose.to_world(np.stack([rho * np.cos(phi), rho * np.sin(phi), z], axis=1))


def test_clearance_to_the_keepout_is_the_distance_of_the_winding_surface():
    keepout = keepout_region(SPHERE)
    assert isinstance(keepout, Sphere) and keepout.radius == pytest.approx(0.0558)
    space = LayoutSpace(SPHERE, (Winding(), Winding(0.02, 0.045, 0.04, 300)) * 3)
    rng = np.random.default_rng(2)
    for _ in range(3):
        coils = space.decode(rng.uniform(*space.bounds), exact=True)
        assert coils is not None
        clearance = keepout_clearance(coils, SPHERE)
        for coil, clear in zip(coils, clearance, strict=True):
            sampled = keepout.distance(_surface(coil)).min()
            assert clear <= sampled + 1e-12 and clear == pytest.approx(sampled, abs=5e-4)
    # The reference layouts stand around the bounding cube: clear of the sphere with room to spare.
    np.testing.assert_allclose(keepout_clearance(CUBE, SPHERE), np.hypot(CUBE[0].inner_radius, 0.0558) - 0.0558,
                               atol=1e-12)
    assert keepout_clearance(CORNERS, SPHERE).min() > 0.005


@pytest.mark.parametrize(("symmetry", "count", "on_axis"), [
    ("none", 6, 0), ("mirror", 7, 0), ("mirror2", 8, 0), ("rot2", 6, 2), ("rot3", 7, 1), ("rot4", 8, 0),
])
def test_layouts_of_any_variables_are_outside_the_keepout_sphere_and_the_openings(symmetry, count, on_axis):
    windings = (Winding(), Winding(0.02, 0.045, 0.04, 300)) * 4
    space = LayoutSpace(SPHERE, windings[:count], symmetry, on_axis, openings=OPENINGS)
    rng = np.random.default_rng(11)
    lower, upper = space.bounds
    placed = 0
    for k in range(12):
        x = rng.uniform(lower, upper)
        if k % 2:
            at_limit = rng.random(space.size) < 0.5
            x[at_limit] = np.where(rng.random(space.size) < 0.5, lower, upper)[at_limit]
        coils = space.decode(x)
        if coils is None:
            assert space.violation(x) is None
            continue
        placed += 1
        assert keepout_clearance(coils, SPHERE).min() >= -SAMPLED
        assert min(winding_clearance_to(coil, opening.box(SPHERE)) for coil in coils
                   for opening in OPENINGS) >= -SAMPLED
        if placed == 1:
            exact = space.decode(x, exact=True)
            assert exact is not None
            assert keepout_clearance(exact, SPHERE).min() >= -EXACT
            check = space.check(exact)
            assert check.keepout.min() >= -EXACT and check.openings >= -EXACT
    assert placed >= 3


def test_a_coil_with_no_standoff_touches_the_keepout_sphere():
    space = LayoutSpace(SPHERE, (Winding(), Winding(0.02, 0.045, 0.04, 300)) * 3)
    lower, upper = space.bounds
    standoff = np.isclose(lower, 0.0) & (upper < 1.0)  # the one variable of a coil that starts at zero
    assert standoff.sum() == 6
    rng = np.random.default_rng(4)
    for _ in range(3):
        x = rng.uniform(lower, upper)
        x[standoff] = 0.0
        np.testing.assert_allclose(keepout_clearance(space.decode(x, exact=True), SPHERE), 0.0, atol=EXACT)
        np.testing.assert_allclose(keepout_clearance(space.decode(x), SPHERE), 0.0, atol=SAMPLED)
        x[standoff] = 0.012
        np.testing.assert_allclose(keepout_clearance(space.decode(x, exact=True), SPHERE), 0.012, atol=EXACT)


def test_an_opening_of_a_sphere_starts_where_its_corners_meet_it():
    passage = Opening("+z", 0.04).box(SPHERE)
    start = np.sqrt(0.0508**2 - 2 * 0.02**2)
    np.testing.assert_allclose(passage.lower, [-0.02, -0.02, start], atol=1e-15)
    assert np.linalg.norm(passage.lower) == pytest.approx(0.0508)
    assert passage.upper[2] > 1.0
    passage = Opening("-x", 0.03).box(Workspace.sphere((0.01, 0.02, 0.03), 0.05))
    np.testing.assert_allclose(passage.upper, [0.01 - np.sqrt(0.05**2 - 2 * 0.015**2), 0.035, 0.045], atol=1e-15)
    assert passage.lower[0] < -1.0


@pytest.fixture(scope="module")
def search():
    space = LayoutSpace(SPHERE, (Winding(),) * 6, "rot4", on_axis=2, openings=OPENINGS)
    settings = SearchSettings(counts=(3, 3, 3), fine_counts=(4, 4, 4), islands=1, population=10, generations=6,
                              polish_evaluations=40, results=2, seed=3)
    return space, settings, optimise_layout(space, BALL, settings, seeds=[CUBE], reference=CUBE)


def test_layouts_a_search_returns_keep_the_rules_of_a_sphere(search):
    space, settings, result = search
    assert 1 <= len(result.layouts) <= settings.results
    for layout in result.layouts:
        coils = layout.coils
        clearance = keepout_clearance(coils, SPHERE)
        assert clearance.min() >= -EXACT
        openings = min(winding_clearance_to(coil, opening.box(SPHERE)) for coil in coils for opening in OPENINGS)
        assert openings >= -EXACT
        gap = min(winding_gap(a, b) for i, a in enumerate(coils) for b in coils[i + 1:])
        assert gap > 0 and gap >= space.min_gap - SAMPLED
        assert layout.check.ok
        assert np.allclose(layout.check.keepout, clearance, atol=1e-12)
        assert layout.check.openings == pytest.approx(openings, abs=1e-12)
        for operation in space.operations:
            for coil in coils:
                position, axis = coil.pose.position @ operation.T, coil.axis @ operation.T
                assert any(np.allclose(position, other.pose.position, atol=1e-9)
                           and abs(abs(float(axis @ other.axis)) - 1) < 1e-9 for other in coils)
        # Its scorecards are those of its coils on the lattices of the sphere.
        grid = region_grid(SPHERE, BALL.radius, settings.counts)
        card = hold_map(coils, BALL, grid, settings.limits, reserve=True, reserve_count=6,
                        reserve_stride=settings.reserve_stride).scorecard(settings.reserve_requirement)
        assert (layout.scorecard.n_positions, layout.scorecard.n_feasible) == (27, card.n_feasible)
        assert layout.scorecard.power.worst == pytest.approx(card.power.worst, rel=1e-9, nan_ok=True)
        assert layout.scorecard.objective == pytest.approx(card.objective, rel=1e-9)
        fine = hold_map(coils, BALL, region_grid(SPHERE, BALL.radius, settings.fine_counts), settings.limits,
                        detect_jumps=False).scorecard(settings.reserve_requirement)
        assert layout.fine is not None and layout.fine.n_positions == 64
        assert layout.fine.power.worst == pytest.approx(fine.power.worst, rel=1e-9, nan_ok=True)
    # The search started from the cube and compares with it: its best is no worse, to the search's resolution.
    assert result.reference is not None and result.reference.n_positions == 27
    met, power = design_key(result.layouts[0].scorecard)
    reference_met, reference_power = design_key(result.reference)
    assert met <= reference_met and (met < reference_met or power <= reference_power * (1 + LEVEL))
