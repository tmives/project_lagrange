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
