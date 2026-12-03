import pytest
from fastapi.testclient import TestClient

from fluxlab_api.main import create_app


@pytest.fixture()
def client(tmp_path) -> TestClient:
    """API-only app with a fresh basis cache (no web UI, even if one is built).
    Layout searches run in the server process: no worker processes to start."""
    return TestClient(create_app(web_dist=None, serve_web=False, optimise_workers=0))


@pytest.fixture()
def single(client) -> dict:
    return client.get("/api/presets/single").json()


@pytest.fixture()
def cube(client) -> dict:
    return client.get("/api/presets/six-coil-cube").json()


def xz_plane(half_extent_m: float = 0.1, resolution: int = 32) -> dict:
    return {"origin_m": [0, 0, 0], "u": [1, 0, 0], "v": [0, 0, 1], "half_extent_u_m": half_extent_m,
            "half_extent_v_m": half_extent_m, "resolution_u": resolution, "resolution_v": resolution}


def box(half_m: float = 0.05, counts: tuple[int, int, int] = (5, 5, 5)) -> dict:
    return {"lower_m": [-half_m] * 3, "upper_m": [half_m] * 3, "counts": list(counts)}
