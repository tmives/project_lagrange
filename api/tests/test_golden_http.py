"""The engine's golden fixtures, reproduced through the HTTP API."""

import json
from pathlib import Path

import numpy as np
import pytest

DOC = json.loads((Path(__file__).resolve().parents[2] / "engine" / "tests" / "golden" / "fixtures.json").read_text())
WORKSPACE = {"bounds_m": [[-0.0508] * 3, [0.0508] * 3], "grid_spacing_m": 0.0127}


@pytest.mark.parametrize("case", DOC["cases"], ids=lambda c: c["name"])
def test_golden_over_http(client, case):
    scene = {"schema_version": 1, "workspace": WORKSPACE, "coils": case["coils"]}
    r = client.post("/api/probe", json={"scene": scene, "points_m": case["points_m"]})
    assert r.status_code == 200, r.text
    body = r.json()
    per_coil = np.array(case["per_coil_T"])
    tol = DOC["tolerance"]["relative_to_case_peak"] * np.abs(per_coil).max()
    np.testing.assert_allclose(body["B_T"], case["B_T"], rtol=0, atol=tol)
    for k, coil in enumerate(case["coils"]):
        np.testing.assert_allclose(body["per_coil_T"][coil["id"]], per_coil[k], rtol=0, atol=tol)
    assert not any(body["inside_winding"]) and not any(body["reduced_accuracy"])
