"""Hold solve and copper figures over HTTP, and the Stage 2 exit check."""

import copy

import numpy as np
import pytest

BALL = {"name": "Ball", "position_m": [0, 0, 0], "diameter_m": 0.0127, "remanence_T": 1.3, "density_kg_m3": 7500.0,
        "moment_A_m2": None, "mass_kg": None, "moment_direction": None}
WEIGHT = 7500.0 * np.pi * 0.0127**3 / 6 * 9.80665


def _with_ball(scene, position=(0, 0, 0), direction=None):
    scene = copy.deepcopy(scene)
    scene["target"] = {**BALL, "position_m": list(position), "moment_direction": direction}
    return scene


def _hold(client, scene, **body):
    r = client.post("/api/solve/hold", json={"scene": scene, **body})
    assert r.status_code == 200, r.text
    return r.json()


def _apply(scene, hold):
    scene = copy.deepcopy(scene)
    by_id = {c["coil_id"]: c for c in hold["coils"]}
    for coil in scene["coils"]:
        if by_id[coil["id"]]["used"]:
            coil["drive"]["current_A"] = by_id[coil["id"]]["current_A"]
    return scene


def test_scene_coils_carry_a_fill_factor(client, cube):
    assert all(c["geometry"]["fill_factor"] == 0.6 for c in cube["coils"])
    # Documents saved before the fill factor existed still load, with the default.
    old = copy.deepcopy(cube)
    for coil in old["coils"]:
        del coil["geometry"]["fill_factor"]
    r = client.post("/api/scene/validate", json=old)
    assert r.status_code == 200
    assert all(c["geometry"]["fill_factor"] == 0.6 for c in r.json()["coils"])
    for bad in (0, -0.2, 1.2):
        broken = copy.deepcopy(cube)
        broken["coils"][0]["geometry"]["fill_factor"] = bad
        assert client.post("/api/scene/validate", json=broken).status_code == 422
    kept = copy.deepcopy(cube)
    kept["coils"][2]["geometry"]["fill_factor"] = 0.45
    assert client.post("/api/scene/validate", json=kept).json()["coils"][2]["geometry"]["fill_factor"] == 0.45
    assert client.post("/api/scene/drive-mode", json={"scene": kept, "mode": "uniform_z"}).json()[
        "coils"][2]["geometry"]["fill_factor"] == 0.45


def test_copper_figures(client, cube):
    r = client.post("/api/copper", json={"scene": cube})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["resistivity_ohm_m"] == 1.7241e-8
    assert [c["coil_id"] for c in body["coils"]] == [c["id"] for c in cube["coils"]]
    for row, coil in zip(body["coils"], cube["coils"], strict=True):
        current = coil["drive"]["current_A"]
        assert row["resistance_ohm"] == pytest.approx(0.4815, abs=5e-5)
        assert row["voltage_V"] == pytest.approx(current * row["resistance_ohm"])
        assert row["power_W"] == pytest.approx(current**2 * row["resistance_ohm"])
        assert row["current_density_A_per_m2"] == pytest.approx(current * 200 / (0.6 * 0.02 * 0.03))
        assert row["copper_area_m2"] == pytest.approx(0.6 * 0.02 * 0.03 / 200)
        assert row["wire_length_m"] == pytest.approx(200 * 2 * np.pi * 0.04)
    assert body["total_power_W"] == pytest.approx(sum(c["power_W"] for c in body["coils"]))

    # Disabled coils keep their figures but do not count; a filament has none.
    scene = copy.deepcopy(cube)
    scene["coils"][0]["drive"]["enabled"] = False
    scene["coils"][1]["geometry"].update(inner_radius_m=0.04, outer_radius_m=0.04, length_m=0.0)
    body = client.post("/api/copper", json={"scene": scene}).json()
    assert body["coils"][0]["enabled"] is False and body["coils"][0]["power_W"] > 0
    assert body["coils"][1] == {"coil_id": scene["coils"][1]["id"], "enabled": True, "resistance_ohm": None,
                                "voltage_V": None, "power_W": None, "current_density_A_per_m2": None,
                                "copper_area_m2": None, "wire_length_m": None, "temperature_rise_K": None,
                                "continuous_current_A": None, "over_temperature": False}
    assert body["total_power_W"] == pytest.approx(sum(c["power_W"] for c in body["coils"][2:]))


def test_hold_at_the_cube_centre(client, cube):
    scene = _with_ball(cube)
    hold = _hold(client, scene)
    assert hold["status"] == "feasible" and hold["solved"] and hold["orientation"] == "free"
    assert hold["limits"] == {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": None}
    assert hold["position_m"] == [0, 0, 0]
    assert hold["properties"]["weight_mag_N"] == pytest.approx(WEIGHT, rel=1e-12)
    assert [c["coil_id"] for c in hold["coils"]] == [c["id"] for c in cube["coils"]]
    assert [c["current_A"] for c in hold["coils"]] == pytest.approx(
        [0.9451, 0.9451, 0.9451, 0.9451, -2.5334, -1.2470], abs=2e-4)
    assert all(c["used"] and not c["over_limit"] for c in hold["coils"])
    assert hold["max_current_A"] == pytest.approx(2.5334, abs=2e-4)
    assert hold["total_power_W"] == pytest.approx(5.559, abs=2e-3)
    assert hold["total_power_W"] == pytest.approx(sum(c["power_W"] for c in hold["coils"]))
    for c in hold["coils"]:
        assert c["voltage_V"] == pytest.approx(c["current_A"] * c["resistance_ohm"])
        assert c["power_W"] == pytest.approx(c["current_A"] ** 2 * c["resistance_ohm"])
    assert hold["B_T"] == pytest.approx([0, 0, 5e-4], abs=1e-9) and hold["B_mag_T"] == pytest.approx(5e-4)
    assert hold["net_force_per_weight"] < 1e-9
    assert not hold["limit_active"] and hold["least_peak_current_A"] is None and not hold["reduced_accuracy"]

    stiffness = hold["stiffness"]
    assert stiffness["eigenvalues_N_per_m"] == pytest.approx([-2.4523, -2.4523, -0.7039], abs=5e-4)
    assert stiffness["trace_N_per_m"] <= 0 and stiffness["unstable_count"] == 3
    assert stiffness["time_constant_ms"] == pytest.approx(57.27, abs=0.02)
    assert np.linalg.norm(stiffness["unstable_direction"]) == pytest.approx(1.0)
    assert np.allclose(np.array(stiffness["matrix_N_per_m"]) @ stiffness["eigenvectors"][0],
                       stiffness["eigenvalues_N_per_m"][0] * np.array(stiffness["eigenvectors"][0]), atol=1e-9)

    authority = hold["authority"]
    assert set(authority["direct_N_per_A"]) == set(authority["turning_N_per_A"]) == {c["id"] for c in cube["coils"]}
    assert np.array(authority["direct_principal_N_per_A"]) / WEIGHT == pytest.approx([0.3054, 0, 0], abs=2e-4)
    assert np.array(authority["turning_principal_N_per_A"]) / WEIGHT == pytest.approx(
        [0.5496, 0.5496, 0.3054], abs=2e-4)

    reserve = hold["reserve"]
    assert len(reserve["directions"]) == len(reserve["force_N"]) == len(reserve["frozen_force_N"]) == 26
    assert reserve["directions"][:6] == [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]
    assert reserve["reserve_N"] == min(reserve["force_N"]) and reserve["reserve_N"] > 1.4 * WEIGHT
    assert reserve["frozen_reserve_N"] == pytest.approx(0.0, abs=1e-9 * WEIGHT)
    assert hold["compute"]["elapsed_ms"] > 0 and hold["compute"]["candidates"] > 0

    # Stage 2 gate over HTTP: the solved currents, applied to the scene, leave no net force on the ball.
    probe = client.post("/api/probe", json={"scene": _apply(scene, hold), "points_m": [[0, 0, 0]]}).json()
    assert np.linalg.norm(probe["target"]["net_force_N"][0]) < 1e-6 * WEIGHT
    assert probe["B_mag_T"][0] >= 5e-4 * (1 - 1e-9)


def test_hold_without_reserve_and_with_other_limits(client, cube):
    scene = _with_ball(cube)
    hold = _hold(client, scene, reserve=False)
    assert hold["reserve"] is None and hold["status"] == "feasible"
    tight = _hold(client, scene, limits={"max_current_A": 2.2, "min_field_T": 5e-4}, reserve=False)
    assert tight["status"] == "feasible" and tight["limit_active"]
    assert tight["max_current_A"] == pytest.approx(2.2)
    assert tight["total_power_W"] > hold["total_power_W"]
    strong = _hold(client, scene, limits={"max_current_A": 5.0, "min_field_T": 2e-3}, reserve=False)
    assert strong["B_mag_T"] == pytest.approx(2e-3, rel=1e-8)
    for bad in ({"max_current_A": 0}, {"min_field_T": -1e-3}, {"max_current": 5}):
        r = client.post("/api/solve/hold", json={"scene": scene, "limits": bad})
        assert r.status_code == 422


def test_commanded_direction(client, cube):
    hold = _hold(client, _with_ball(cube, (0.02, 0.01, 0.01), [0, 0, 2]))
    assert hold["status"] == "feasible" and hold["orientation"] == "commanded"
    assert hold["properties"]["orientation"] == "fixed"
    assert np.array(hold["B_T"]) / hold["B_mag_T"] == pytest.approx([0, 0, 1], abs=1e-9)
    assert hold["net_force_per_weight"] < 1e-9
    assert hold["compute"]["candidates"] == 0
    sideways = _hold(client, _with_ball(cube, (0, 0, 0), [1, 0, 0]))
    assert sideways["status"] == "no_balance" and not sideways["solved"]
    assert sideways["total_power_W"] is None and sideways["B_T"] is None and sideways["stiffness"] is None
    assert all(c["current_A"] is None and c["power_W"] is None and c["resistance_ohm"] is not None
               for c in sideways["coils"])


def test_mirror_solution_follows_the_scene_currents(client, cube):
    scene = _with_ball(cube)
    up = _hold(client, scene, reserve=False)
    assert up["B_T"][2] > 0
    flipped = _apply(scene, up)
    for coil in flipped["coils"]:
        coil["drive"]["current_A"] *= -1
    down = _hold(client, flipped, reserve=False, near_scene_currents=True)
    assert down["B_T"][2] < 0
    assert [c["current_A"] for c in down["coils"]] == pytest.approx([-c["current_A"] for c in up["coils"]], rel=1e-8)
    # Without the flag the scene's currents play no part.
    assert _hold(client, flipped, reserve=False)["B_T"][2] > 0
    # The preset's equal currents are as far from one mirror solution as from the other: north pole up.
    assert _hold(client, scene, reserve=False, near_scene_currents=True)["B_T"][2] > 0


def test_disabled_coils_are_left_out(client, cube):
    scene = _with_ball(cube)
    scene["coils"][5]["drive"]["enabled"] = False
    hold = _hold(client, scene, reserve=False)
    assert hold["status"] == "feasible"
    last = hold["coils"][5]
    assert last == {"coil_id": scene["coils"][5]["id"], "used": False, "current_A": None, "resistance_ohm": None,
                    "voltage_V": None, "power_W": None, "current_density_A_per_m2": None, "over_limit": False,
                    "temperature_rise_K": None, "over_temperature": False}
    assert hold["authority"]["direct_N_per_A"][scene["coils"][5]["id"]] == [0, 0, 0]
    probe = client.post("/api/probe", json={"scene": _apply(scene, hold), "points_m": [[0, 0, 0]]}).json()
    assert np.linalg.norm(probe["target"]["net_force_N"][0]) < 1e-6 * WEIGHT


def test_single_coil_needs_more_than_the_limit(client):
    scene = client.get("/api/presets/coil-above-ball").json()
    hold = _hold(client, scene, near_scene_currents=True)
    assert hold["status"] == "over_current" and hold["solved"]
    assert hold["coils"][0]["current_A"] == pytest.approx(5.6706, abs=1e-4)
    assert hold["coils"][0]["over_limit"]
    assert hold["least_peak_current_A"] == pytest.approx(5.6706, abs=1e-4)
    assert hold["reserve"] is None
    assert hold["stiffness"]["eigenvalues_N_per_m"] == pytest.approx([-3.1027, 0.9152, 0.9152], abs=5e-4)
    assert np.abs(hold["stiffness"]["unstable_direction"]) == pytest.approx([0, 0, 1], abs=1e-6)


def test_requests_the_model_rejects(client, cube, single):
    r = client.post("/api/solve/hold", json={"scene": cube})
    assert r.status_code == 422 and "no ball" in r.json()["detail"]
    filament = _with_ball(single, (0, 0, -0.05))
    filament["coils"][0]["geometry"].update(inner_radius_m=0.04, outer_radius_m=0.04, length_m=0.0)
    r = client.post("/api/solve/hold", json={"scene": filament})
    assert r.status_code == 422 and "no cross-section" in r.json()["detail"]
    # Disabled, the filament is not in the way.
    filament["coils"][0]["drive"]["enabled"] = False
    assert _hold(client, filament)["status"] == "no_balance"
    touching = _with_ball(cube, (0.04, 0, 0.05))
    assert _hold(client, touching)["status"] == "touches_winding"


def test_exit_check_where_the_cube_stops_holding_at_5_A(client, cube):
    """Stage 2 exit check: move the ball through the workspace of the six-coil
    cube and see where the hold stops being feasible at 5 A."""
    def status(z_mm):
        return _hold(client, _with_ball(cube, (0, 0, z_mm * 1e-3)), reserve=False)

    column = {z: status(z) for z in (40, 20, 0, -10, -20, -30, -40)}
    assert [column[z]["status"] for z in (40, 20, 0, -10)] == ["feasible"] * 4
    assert column[-20]["status"] == "over_current"
    assert column[-20]["max_current_A"] == pytest.approx(6.462, abs=2e-3)
    assert column[-20]["least_peak_current_A"] == pytest.approx(5.2345, abs=5e-4)
    top = next(c for c in column[-20]["coils"] if c["over_limit"])
    assert top["coil_id"] == cube["coils"][4]["id"]  # the coil above the ball
    # Off the axis at the same height the cube holds again.
    assert _hold(client, _with_ball(cube, (0.02, 0, -0.02)), reserve=False)["status"] == "feasible"


def test_model_info_has_hold_defaults_and_assumptions(client):
    model = client.get("/api/model").json()
    assert model["default_hold_limits"] == {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": None}
    assert model["copper_resistivity_ohm_m"] == 1.7241e-8
    assert [a["id"] for a in model["hold_assumptions"]] == ["H1", "H2", "H3", "H4", "H5"]
    assert "balance point" in model["hold_statement"]
