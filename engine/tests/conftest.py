import pytest

from helpers import bench_coil


@pytest.fixture(scope="session")
def thick():
    """Bench coil at the origin, axis +z."""
    return bench_coil()


@pytest.fixture(scope="session")
def cube_hold_grid():
    """Free-orientation hold solves of the default ball on a 5 x 5 x 5 grid
    (+-40 mm) in the six-coil cube, without the force reserve: (coils, ball,
    results), the results in the order of itertools.product over x, y, z."""
    import itertools

    import numpy as np

    from fluxlab_engine import MagneticSphere, hold_solve, presets

    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    axis = np.linspace(-0.04, 0.04, 5)
    results = [hold_solve(coils, ball, position=p, reserve=False) for p in itertools.product(axis, axis, axis)]
    return coils, ball, results


@pytest.fixture(scope="session")
def small_layout_search():
    """A short layout search that gates G23 and G24 share: six placeholder
    coils around the default workspace, four in a ring and two on the
    vertical, with an access opening above and one on the -x side, started
    from the six-coil cube and compared with it. Returns (space, ball,
    settings, result, progress reports)."""
    from fluxlab_engine import LayoutSpace, MagneticSphere, Opening, SearchSettings, Winding, optimise_layout, presets

    scene = presets.six_coil_cube()
    ball = MagneticSphere("Ball", (0, 0, 0))
    space = LayoutSpace(scene.workspace, (Winding(),) * 6, "rot4", on_axis=2,
                        openings=(Opening("+z", 0.04), Opening("-x", 0.03)))
    settings = SearchSettings(counts=(3, 3, 3), fine_counts=(4, 4, 4), islands=1, population=12, generations=8,
                              polish_evaluations=60, results=2, seed=3)
    reports = []
    result = optimise_layout(space, ball, settings, seeds=[scene.coils], reference=scene.coils,
                             progress=reports.append)
    return space, ball, settings, result, reports
