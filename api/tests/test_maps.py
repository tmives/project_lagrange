"""Workspace regions, maps of the hold and the layout scorecard over HTTP, and the Stage 3 exit check."""

import asyncio
import copy
import threading

import numpy as np
import pytest

from fluxlab_api.encoding import MEDIA_TYPE, decode_frame
from fluxlab_api.routes.maps import run_cancellable
from fluxlab_engine import MapCancelled

BALL = {"name": "Ball", "position_m": [0, 0, 0], "diameter_m": 0.0127, "remanence_T": 1.3, "density_kg_m3": 7500.0,
        "moment_A_m2": None, "mass_kg": None, "moment_direction": None}
WEIGHT = 7500.0 * np.pi * 0.0127**3 / 6 * 9.80665
REACH = 0.0508 - 0.00635 - 0.003  # half-width of the default ball-centre region


def _with_ball(scene, position=(0, 0, 0), direction=None):
    scene = copy.deepcopy(scene)
    scene["target"] = {**BALL, "position_m": list(position), "moment_direction": direction}
    return scene


def _map(client, scene, lattice, **body):
    r = client.post("/api/compute/hold-map", json={"scene": scene, "lattice": lattice, **body})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MEDIA_TYPE
    return decode_frame(r.content)


def _slice(normal="y", offset=0.0, counts=(3, 3)):
    return {"kind": "slice", "normal": normal, "offset_m": offset, "counts": list(counts)}


def _volume(counts=(3, 3, 3)):
    return {"kind": "volume", "counts": list(counts)}


@pytest.fixture()
def corners(client) -> dict:
    return client.get("/api/presets/eight-coil-corners").json()


def test_workspace_carries_its_two_margins(client, cube):
    assert cube["workspace"]["ball_clearance_m"] == 0.003 and cube["workspace"]["coil_keepout_m"] == 0.005
    # Documents saved before the margins existed still load, with the defaults.
    old = copy.deepcopy(cube)
    del old["workspace"]["ball_clearance_m"], old["workspace"]["coil_keepout_m"]
    r = client.post("/api/scene/validate", json=old)
    assert r.status_code == 200 and r.json() == cube
    kept = copy.deepcopy(cube)
    kept["workspace"].update(ball_clearance_m=0.001, coil_keepout_m=0.0)
    assert client.post("/api/scene/validate", json=kept).json()["workspace"] == kept["workspace"]
    assert client.post("/api/scene/drive-mode", json={"scene": kept, "mode": "uniform_z"}).json()[
        "workspace"] == kept["workspace"]
    for key in ("ball_clearance_m", "coil_keepout_m"):
        bad = copy.deepcopy(cube)
        bad["workspace"][key] = -0.001
        assert client.post("/api/scene/validate", json=bad).status_code == 422


def test_regions_of_the_default_workspace(client, cube):
    r = client.post("/api/workspace/regions", json={"scene": _with_ball(cube)})
    assert r.status_code == 200, r.text
    body = r.json()
    np.testing.assert_allclose(body["ball_centre_region_m"]["upper_m"], [REACH] * 3, atol=1e-12)
    np.testing.assert_allclose(body["ball_centre_region_m"]["lower_m"], [-REACH] * 3, atol=1e-12)
    assert body["ball_centre_region_missing"] is None
    np.testing.assert_allclose(body["keepout_m"]["upper_m"], [0.0558] * 3, atol=1e-12)
    # The cube's windings stand at the keep-out: touching it, not inside.
    assert [c["coil_id"] for c in body["coils"]] == [c["id"] for c in cube["coils"]]
    assert all(abs(c["clearance_m"]) < 1e-7 and not c["inside_keepout"] for c in body["coils"])
    assert body["inside_keepout_coil_ids"] == []


def test_regions_report_what_is_missing_and_what_is_inside(client, cube):
    body = client.post("/api/workspace/regions", json={"scene": cube}).json()
    assert body["ball_centre_region_m"] is None and "no ball" in body["ball_centre_region_missing"]

    small = _with_ball(cube)
    small["workspace"]["bounds_m"] = [[-0.008] * 3, [0.008] * 3]
    body = client.post("/api/workspace/regions", json={"scene": small}).json()
    assert body["ball_centre_region_m"] is None and "no room" in body["ball_centre_region_missing"]

    moved = _with_ball(cube)
    moved["coils"][4]["geometry"]["position_m"][2] -= 0.004  # the top coil, 4 mm down
    moved["coils"][0]["geometry"]["position_m"][0] += 0.010  # the X+ coil, 10 mm out
    body = client.post("/api/workspace/regions", json={"scene": moved}).json()
    by_id = {c["coil_id"]: c for c in body["coils"]}
    assert by_id["c5"]["clearance_m"] == pytest.approx(-0.004, abs=1e-9) and by_id["c5"]["inside_keepout"]
    assert by_id["c1"]["clearance_m"] == pytest.approx(0.010, abs=1e-9) and not by_id["c1"]["inside_keepout"]
    assert body["inside_keepout_coil_ids"] == ["c5"]

    wider = _with_ball(cube)
    wider["workspace"]["coil_keepout_m"] = 0.006
    body = client.post("/api/workspace/regions", json={"scene": wider}).json()
    assert len(body["inside_keepout_coil_ids"]) == 6


def test_slice_map_frame_contents(client, cube):
    scene = _with_ball(cube)
    header, arrays = _map(client, scene, _slice("y", 0.0, (3, 5)), reserve=True)
    assert header["kind"] == "hold_map" and header["shape"] == [5, 1, 3]
    assert header["lattice"] == _slice("y", 0.0, (3, 5))
    np.testing.assert_allclose(header["region_m"]["upper_m"], [REACH] * 3, atol=1e-12)
    np.testing.assert_allclose(header["bounds_m"]["lower_m"], [-REACH, 0, -REACH], atol=1e-12)
    np.testing.assert_allclose(header["bounds_m"]["upper_m"], [REACH, 0, REACH], atol=1e-12)
    np.testing.assert_allclose(header["spacing_m"], [REACH, 0, REACH / 2], atol=1e-12)
    assert header["status_names"] == ["feasible", "over_current", "no_balance", "touches_winding"]
    assert header["orientation"] == "free"
    assert header["limits"] == {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": None}
    assert header["active_coil_ids"] == ["c1", "c2", "c3", "c4", "c5", "c6"]
    assert header["target"]["weight_mag_N"] == pytest.approx(WEIGHT, rel=1e-9)
    assert header["reserve_stride"] == 1 and header["scorecard"]["reserve_count"] == 6
    assert [a["name"] for a in header["arrays"]] == [
        "points_m", "status", "flags", "peak_current_A", "total_power_W", "time_constant_ms", "B_mag_T",
        "reserve_N", "frozen_reserve_N", "temperature_rise_K"]
    n = 15
    assert arrays["points_m"].shape == (n, 3) and arrays["status"].shape == (n,) and arrays["flags"].shape == (n,)
    np.testing.assert_allclose(arrays["points_m"][0], [-REACH, 0, -REACH], atol=1e-7)
    np.testing.assert_allclose(arrays["points_m"][1], [0, 0, -REACH], atol=1e-7)
    np.testing.assert_allclose(arrays["points_m"][-1], [REACH, 0, REACH], atol=1e-7)

    # Each node is the hold solve with the ball there.
    for k in (0, 7, 10, 14):
        hold = client.post("/api/solve/hold", json={
            "scene": _with_ball(cube, arrays["points_m"][k].astype(float).tolist())}).json()
        assert header["status_names"][arrays["status"][k]] == hold["status"]
        assert bool(arrays["flags"][k] & 1) == hold["limit_active"]
        assert arrays["total_power_W"][k] == pytest.approx(hold["total_power_W"], rel=1e-5)
        assert arrays["B_mag_T"][k] == pytest.approx(hold["B_mag_T"], rel=1e-5)
        assert arrays["temperature_rise_K"][k] == pytest.approx(hold["max_temperature_rise_K"], rel=1e-5)
    assert header["heat"] == {"film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": 40.0}
    centre = client.post("/api/solve/hold", json={"scene": scene}).json()
    assert arrays["time_constant_ms"][7] == pytest.approx(centre["stiffness"]["time_constant_ms"], rel=1e-5)
    assert arrays["peak_current_A"][7] == pytest.approx(centre["max_current_A"], rel=1e-5)
    # On 6 directions the reserve is the least of the first 6 of the hold panel's 26.
    assert arrays["reserve_N"][7] == pytest.approx(min(centre["reserve"]["force_N"][:6]), rel=0.02)
    assert arrays["frozen_reserve_N"][7] == pytest.approx(0.0, abs=1e-6)

    card = header["scorecard"]
    assert card["n_positions"] == n
    assert card["n_feasible"] + card["n_over_current"] == n == card["power_W"]["count"]
    assert card["power_W"]["worst"] == pytest.approx(float(np.max(arrays["total_power_W"])), rel=1e-6)
    assert card["power_W"]["median"] == pytest.approx(float(np.median(arrays["total_power_W"])), rel=1e-6)
    assert card["time_constant_ms"]["worst"] == pytest.approx(float(np.min(arrays["time_constant_ms"])), rel=1e-6)
    assert card["B_mag_T"]["worst"] == pytest.approx(5e-4, rel=1e-6)
    worst = int(np.argmax(arrays["total_power_W"]))
    np.testing.assert_allclose(card["power_W"]["worst_position_m"], arrays["points_m"][worst], atol=1e-7)
    assert card["reserve_requirement_N"] == pytest.approx(0.5 * WEIGHT, rel=1e-9)
    assert card["objective_W"] == card["power_W"]["worst"]
    assert header["compute"]["elapsed_ms"] > 0 and header["compute"]["basis_misses"] == 6
    assert all(not c["inside_keepout"] for c in header["keepout"])


def test_map_ignores_currents_and_ball_position_and_reuses_the_basis(client, cube):
    scene = _with_ball(cube)
    first, a = _map(client, scene, _slice(counts=(3, 3)), detect_jumps=False)
    changed = _with_ball(cube, position=(0.01, 0.0, -0.02))
    for coil in changed["coils"]:
        coil["drive"]["current_A"] = 0.5
    again, b = _map(client, changed, _slice(counts=(3, 3)), detect_jumps=False)
    assert again["compute"]["basis_hits"] == 6 and again["compute"]["basis_misses"] == 0
    np.testing.assert_array_equal(a["total_power_W"], b["total_power_W"])
    assert again["scorecard"] == first["scorecard"]


def test_limits_reserve_stride_and_requirement(client, cube):
    scene = _with_ball(cube)
    header, arrays = _map(client, scene, _volume((3, 3, 3)), reserve=True, reserve_stride=2, detect_jumps=False)
    evaluated = np.isfinite(arrays["reserve_N"]).reshape(3, 3, 3)
    expected = np.zeros((3, 3, 3), dtype=bool)
    expected[::2, ::2, ::2] = True
    held = (arrays["status"] == 0).reshape(3, 3, 3)
    np.testing.assert_array_equal(evaluated, expected & held)
    card = header["scorecard"]
    assert card["reserve_N"]["count"] == int((expected & held).sum()) and card["reserve_met"] is True

    # A requirement no layout meets flags the reserve; a tight current limit flags the coverage.
    strict, _ = _map(client, scene, _volume((3, 3, 3)), reserve=True, reserve_stride=2, detect_jumps=False,
                     reserve_requirement=50.0)
    assert "reserve_short" in strict["scorecard"]["flags"] and strict["scorecard"]["reserve_met"] is False
    assert "reserve_short" not in card["flags"]
    assert strict["scorecard"]["n_reserve_short"] == strict["scorecard"]["reserve_N"]["count"]
    tight, _ = _map(client, scene, _volume((3, 3, 3)), detect_jumps=False,
                    limits={"max_current_A": 2.0, "min_field_T": 5e-4})
    card = tight["scorecard"]
    assert card["flags"] == ["over_current"] and card["n_over_current"] > header["scorecard"]["n_over_current"]
    assert card["n_over_current"] > 0 and not card["full_coverage"] and card["coverage"] < 1
    assert card["peak_current_A"]["worst"] > 2.0
    # Still ranked: a position over the limit has a power and a peak current.
    assert card["objective_W"] == card["power_W"]["worst"] and card["power_W"]["count"] == 27

    without, arrays = _map(client, scene, _volume((3, 3, 3)), detect_jumps=False)
    assert without["scorecard"]["reserve_count"] == 0 and without["scorecard"]["reserve_met"] is None
    assert without["scorecard"]["reserve_N"] == {"worst": None, "median": None, "best": None,
                                                "worst_position_m": None, "count": 0}
    assert np.isnan(arrays["reserve_N"]).all()


def test_jumps_are_flagged_per_node(client, cube):
    scene = _with_ball(cube)
    scene["workspace"]["bounds_m"] = [[-0.0508, -0.0508, -0.0508], [0.0508, 0.0508, 0.0508]]
    header, arrays = _map(client, scene, _volume((1, 1, 13)))
    jump = (arrays["flags"] & 4) != 0
    assert jump.tolist() == [False, True, True, True] + [False] * 9
    assert header["scorecard"]["n_jump_pairs"] == 2 and header["scorecard"]["n_jump_positions"] == 3
    assert header["scorecard"]["n_pairs"] == 12
    quiet, arrays = _map(client, scene, _volume((1, 1, 13)), detect_jumps=False)
    assert not (arrays["flags"] & 4).any() and quiet["scorecard"]["n_jump_pairs"] == 0


def test_a_coil_inside_the_keepout_flags_the_scorecard(client, cube):
    scene = _with_ball(cube)
    scene["coils"][4]["geometry"]["position_m"][2] -= 0.004
    header, _ = _map(client, scene, _slice(counts=(2, 2)), detect_jumps=False)
    assert header["scorecard"]["flags"][-1] == "inside_keepout"
    assert [c["coil_id"] for c in header["keepout"] if c["inside_keepout"]] == ["c5"]


def test_nodes_without_a_hold_have_no_numbers(client, cube):
    scene = _with_ball(cube)
    for coil in scene["coils"]:
        coil["drive"]["enabled"] = coil["id"] == "c5"
    header, arrays = _map(client, scene, _slice("y", 0.0, (3, 2)), limits={"max_current_A": 30.0, "min_field_T": 5e-4})
    names = [header["status_names"][k] for k in arrays["status"]]
    # One coil holds the ball only on its axis.
    assert names == ["no_balance", "feasible", "no_balance", "no_balance", "feasible", "no_balance"]
    assert np.isnan(arrays["total_power_W"][[0, 2, 3, 5]]).all()
    card = header["scorecard"]
    # At 30 A the one coil would hold, but not for long.
    assert card["objective_W"] is None and card["flags"] == ["no_balance", "over_temperature"]
    assert card["n_no_balance"] == 4 and card["n_over_temperature"] == 1
    assert np.isnan(arrays["temperature_rise_K"][[0, 2, 3, 5]]).all()
    assert card["power_W"]["count"] == 2
    assert header["active_coil_ids"] == ["c5"]


def test_requests_the_model_rejects(client, cube, single):
    scene = _with_ball(cube)
    r = client.post("/api/compute/hold-map", json={"scene": cube, "lattice": _slice()})
    assert r.status_code == 422 and "no ball" in r.json()["detail"]
    r = client.post("/api/compute/hold-map", json={"scene": scene, "lattice": _slice("z", 0.045)})
    assert r.status_code == 422 and "does not cut" in r.json()["detail"]
    small = copy.deepcopy(scene)
    small["workspace"]["bounds_m"] = [[-0.008] * 3, [0.008] * 3]
    r = client.post("/api/compute/hold-map", json={"scene": small, "lattice": _volume()})
    assert r.status_code == 422 and "no room" in r.json()["detail"]
    thin = _with_ball(single)
    thin["coils"][0]["geometry"].update(inner_radius_m=0.04, outer_radius_m=0.04)
    r = client.post("/api/compute/hold-map", json={"scene": thin, "lattice": _volume()})
    assert r.status_code == 422 and "cross-section" in r.json()["detail"]
    for lattice in (_volume((11, 11, 11)), _slice(counts=(1, 5)), _slice(counts=(40, 5)), _volume((0, 3, 3)),
                    {"kind": "slice", "normal": "w", "offset_m": 0, "counts": [3, 3]}):
        assert client.post("/api/compute/hold-map", json={"scene": scene, "lattice": lattice}).status_code == 422
    for body in ({"reserve_count": 8}, {"reserve_stride": 0}, {"reserve_requirement": 0}):
        r = client.post("/api/compute/hold-map", json={"scene": scene, "lattice": _volume(), **body})
        assert r.status_code == 422


def test_model_info_states_what_a_map_assumes(client):
    model = client.get("/api/model").json()
    assert [a["id"] for a in model["map_assumptions"]] == ["M1", "M2", "M3", "M4", "M5"]
    assert "not held" in model["map_statement"]
    assert model["default_reserve_requirement"] == 0.5


def test_a_map_stops_when_its_client_goes_away():
    started = threading.Event()
    seen = []

    def work(should_stop):
        started.set()
        for _ in range(2000):
            if should_stop():
                seen.append("stopped")
                raise MapCancelled
            threading.Event().wait(0.005)
        return "finished"

    async def gone() -> bool:
        return started.is_set()

    async def here() -> bool:
        return False

    with pytest.raises(MapCancelled):
        asyncio.run(run_cancellable(work, gone))
    assert seen == ["stopped"]
    assert asyncio.run(run_cancellable(lambda should_stop: "finished", here)) == "finished"


def test_exit_check_scorecards_of_the_cube_and_of_eight_coils(client, cube, corners):
    """Stage 3 exit check: a scorecard for the six-coil cube and for one
    eight-coil layout, on the ball-centre region of the 4 in workspace, with
    the default ball and limits (5 A, 0.5 mT); and the score follows a coil
    moved by hand."""
    request = {"lattice": _volume((5, 5, 5)), "reserve": True, "reserve_stride": 2}
    six, _ = _map(client, _with_ball(cube), **request)
    eight, _ = _map(client, _with_ball(corners), **request)
    a, b = six["scorecard"], eight["scorecard"]

    assert (a["n_positions"], a["n_feasible"], a["n_limit_active"], a["n_over_current"]) == (125, 108, 12, 17)
    assert a["power_W"]["worst"] == pytest.approx(127.84, rel=1e-3)
    assert a["power_W"]["median"] == pytest.approx(10.177, rel=1e-3)
    assert a["peak_current_A"]["worst"] == pytest.approx(11.433, rel=1e-3)
    assert a["time_constant_ms"]["worst"] == pytest.approx(9.206, rel=1e-3)
    assert a["reserve_N"]["worst"] / WEIGHT == pytest.approx(0.696, abs=0.03)
    # Held at 5 A is not held for good: the placeholder winding passes its heat limit at 4.61 A.
    assert a["flags"] == ["over_current", "over_temperature"] and a["reserve_met"] is True
    assert a["n_over_temperature"] == 12 and a["max_rise_K"] == 40.0
    assert a["temperature_rise_K"]["worst"] == pytest.approx(48.26, abs=0.01)
    assert a["temperature_rise_K"]["median"] == pytest.approx(17.40, abs=0.01)
    assert a["temperature_rise_K"]["count"] == a["n_feasible"]

    assert (b["n_positions"], b["n_feasible"], b["n_limit_active"], b["n_over_current"]) == (125, 100, 40, 25)
    assert b["power_W"]["worst"] == pytest.approx(84.60, rel=1e-3)
    assert b["power_W"]["median"] == pytest.approx(33.84, rel=1e-3)
    assert b["peak_current_A"]["worst"] == pytest.approx(5.984, rel=1e-3)
    assert b["time_constant_ms"]["worst"] == pytest.approx(12.06, rel=1e-3)
    assert b["reserve_N"]["worst"] / WEIGHT == pytest.approx(0.018, abs=0.03)
    assert b["flags"] == ["over_current", "reserve_short", "over_temperature"] and b["reserve_met"] is False
    assert b["n_over_temperature"] == 48

    # Both miss the 5 A limit somewhere; both are ranked, the corner coils ahead on the worst case.
    assert b["objective_W"] < a["objective_W"]
    assert all(not c["inside_keepout"] for c in six["keepout"] + eight["keepout"])

    # A coil moved by hand changes the score: the top coil of the cube, 30 mm further out.
    moved = _with_ball(cube)
    moved["coils"][4]["geometry"]["position_m"][2] += 0.030
    after, _ = _map(client, moved, **request)
    c = after["scorecard"]
    assert c["n_feasible"] < a["n_feasible"] and c["power_W"]["median"] > 1.5 * a["power_W"]["median"]
    assert after["keepout"][4]["clearance_m"] == pytest.approx(0.030, abs=1e-9)


# --- a spherical workspace -----------------------------------------------------------------------------------


def _in_a_sphere(scene, center=(0, 0, 0), radius=0.0508, **settings):
    scene = _with_ball(scene)
    scene["workspace"] = {"shape": "sphere", "center_m": list(center), "radius_m": radius,
                          "grid_spacing_m": 0.0127, "ball_clearance_m": 0.003, "coil_keepout_m": 0.005, **settings}
    return scene


def test_a_box_names_its_shape_and_an_old_document_still_loads(client, cube):
    assert cube["workspace"]["shape"] == "box"
    old = copy.deepcopy(cube)
    del old["workspace"]["shape"]
    r = client.post("/api/scene/validate", json=old)
    assert r.status_code == 200 and r.json() == cube
    body = client.post("/api/workspace/regions", json={"scene": _with_ball(old)}).json()
    assert body["ball_centre_region_m"]["shape"] == "box" and body["keepout_m"]["shape"] == "box"


def test_regions_of_a_spherical_workspace(client, cube):
    scene = _in_a_sphere(cube)
    assert client.post("/api/scene/validate", json=scene).json() == scene
    body = client.post("/api/workspace/regions", json={"scene": scene}).json()
    assert body["ball_centre_region_m"] == {"shape": "sphere", "center_m": [0, 0, 0],
                                            "radius_m": pytest.approx(REACH, abs=1e-12)}
    assert body["keepout_m"] == {"shape": "sphere", "center_m": [0, 0, 0], "radius_m": pytest.approx(0.0558, abs=1e-12)}
    # The cube's coils stand around the bounding cube: each faces the sphere on its axis, where the sphere
    # bulges toward the bore, so its inner rim is the nearest copper.
    inner = cube["coils"][0]["geometry"]["inner_radius_m"]
    assert all(c["clearance_m"] == pytest.approx(np.hypot(inner, 0.0558) - 0.0558, abs=1e-9) for c in body["coils"])
    assert body["inside_keepout_coil_ids"] == []

    moved = _in_a_sphere(cube, center=(0, 0, 0.012))
    body = client.post("/api/workspace/regions", json={"scene": moved}).json()
    assert body["ball_centre_region_m"]["center_m"] == [0, 0, 0.012]
    assert body["inside_keepout_coil_ids"] == ["c5"]  # the top coil
    assert body["coils"][4]["clearance_m"] == pytest.approx(np.hypot(inner, 0.0438) - 0.0558, abs=1e-9)

    small = _in_a_sphere(cube, radius=0.009)
    body = client.post("/api/workspace/regions", json={"scene": small}).json()
    assert body["ball_centre_region_m"] is None and "no room" in body["ball_centre_region_missing"]
    assert body["keepout_m"]["radius_m"] == pytest.approx(0.014)

    # The preset endpoints and the drive modes carry the workspace through unchanged.
    driven = client.post("/api/scene/drive-mode", json={"scene": scene, "mode": "uniform_z"}).json()
    assert driven["workspace"] == scene["workspace"]


def test_a_map_of_a_spherical_workspace(client, cube):
    scene = _in_a_sphere(cube)
    header, arrays = _map(client, scene, _slice("y", 0.0, (5, 5)))
    assert header["shape"] == [5, 1, 5]
    assert header["region_m"] == {"shape": "sphere", "center_m": [0, 0, 0], "radius_m": pytest.approx(REACH)}
    np.testing.assert_allclose(header["bounds_m"]["lower_m"], [-REACH, 0, -REACH], atol=1e-12)
    np.testing.assert_allclose(header["bounds_m"]["upper_m"], [REACH, 0, REACH], atol=1e-12)
    np.testing.assert_allclose(header["spacing_m"], [REACH / 2, 0, REACH / 2], atol=1e-12)
    points = arrays["points_m"].astype(float)
    radius = np.linalg.norm(points, axis=1).reshape(5, 5)
    # The outer nodes are on the circle, the next ring half way in, and the middle one at the centre.
    rim = np.ones((5, 5), dtype=bool)
    rim[1:-1, 1:-1] = False
    np.testing.assert_allclose(radius[rim], REACH, rtol=1e-6)
    np.testing.assert_allclose(np.delete(radius[1:-1, 1:-1].ravel(), 4), REACH / 2, rtol=1e-6)
    assert radius[2, 2] == 0.0
    np.testing.assert_allclose(points[:, 1], 0.0)
    np.testing.assert_allclose(points[10], [-REACH, 0, 0], atol=1e-7)
    np.testing.assert_allclose(points[0], [-REACH / np.sqrt(2), 0, -REACH / np.sqrt(2)], atol=1e-7)
    for k in (0, 6, 12, 23):
        hold = client.post("/api/solve/hold", json={"scene": _with_ball(scene, points[k].tolist())}).json()
        assert header["status_names"][arrays["status"][k]] == hold["status"]
        assert arrays["total_power_W"][k] == pytest.approx(hold["total_power_W"], rel=1e-5)

    # A cut off the centre is a smaller disc.
    header, arrays = _map(client, scene, _slice("z", 0.02, (3, 3)))
    rim = np.sqrt(REACH**2 - 0.02**2)
    np.testing.assert_allclose(header["bounds_m"]["upper_m"], [rim, rim, 0.02], atol=1e-12)
    np.testing.assert_allclose(arrays["points_m"][:, 2], 0.02, atol=1e-7)
    np.testing.assert_allclose(np.linalg.norm(arrays["points_m"], axis=1), [REACH] * 4 + [0.02] + [REACH] * 4,
                               rtol=1e-6)
    r = client.post("/api/compute/hold-map", json={"scene": scene, "lattice": _slice("z", 0.045)})
    assert r.status_code == 422 and "does not cut" in r.text

    # The volume lattice: as many nodes as in a box, none outside the sphere, and the scorecard over them.
    header, arrays = _map(client, scene, _volume((3, 3, 3)))
    assert header["shape"] == [3, 3, 3] and header["scorecard"]["n_positions"] == 27
    radius = np.linalg.norm(arrays["points_m"].astype(float), axis=1)
    np.testing.assert_allclose(np.delete(radius, 13), REACH, rtol=1e-6)
    assert radius[13] == 0.0
    boxed, _ = _map(client, _with_ball(cube), _volume((3, 3, 3)))
    # The sphere leaves out the corners of the box, where the cube holds worst.
    assert header["scorecard"]["objective_W"] < 0.5 * boxed["scorecard"]["objective_W"]
    assert "inside_keepout" not in header["scorecard"]["flags"]
