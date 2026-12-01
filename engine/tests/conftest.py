import pytest

from helpers import bench_coil


@pytest.fixture(scope="session")
def thick():
    """Bench coil at the origin, axis +z."""
    return bench_coil()
