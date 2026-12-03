"""Coil temperatures, the winding spec and the search over winding shapes over HTTP."""

import copy
import math
import time

import numpy as np
import pytest

BALL = {"name": "Ball", "position_m": [0, 0, 0], "diameter_m": 0.0127, "remanence_T": 1.3, "density_kg_m3": 7500.0,
        "moment_A_m2": None, "mass_kg": None, "moment_direction": None}
RHO = 1.7241e-8
ALPHA = 0.00393
# The placeholder winding: bore 60 mm, outside 100 mm, 30 mm long.
SURFACE = 2 * math.pi * (0.05 + 0.03) * 0.03 + 2 * math.pi * (0.05**2 - 0.03**2)
SECTION = 0.02 * 0.03
TURN = 2 * math.pi * 0.04


def _rise(power_20c: float, film=12.0, ambient=25.0) -> float:
    """Steady rise by hand: film x surface x rise = power at 20 C x (1 + alpha (ambient + rise - 20))."""
    return power_20c * (1 + ALPHA * (ambient - 20)) / (film * SURFACE - ALPHA * power_20c)


def _spec(client, scene, **body):
    r = client.post("/api/winding/spec", json={"scene": scene, **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_copper_figures_carry_the_steady_temperature(client, cube):
    scene = copy.deepcopy(cube)
    for coil, current in zip(scene["coils"], (0.0, 1.0, 3.0, 4.0, 5.0, 14.0), strict=True):
        coil["drive"]["current_A"] = current
    body = client.post("/api/copper", json={"scene": scene}).json()
    assert body["heat"] == {"film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": 40.0}
    for row in body["coils"][:5]:
        assert row["temperature_rise_K"] == pytest.approx(_rise(row["power_W"]), rel=1e-9)
        assert row["continuous_current_A"] == pytest.approx(4.6142, abs=1e-4)
    assert [row["over_temperature"] for row in body["coils"]] == [False, False, False, False, True, True]
    assert body["coils"][4]["temperature_rise_K"] == pytest.approx(48.26, abs=0.01)
    # At 14 A the copper warms faster than the surface sheds: no steady temperature.
    assert body["coils"][5]["temperature_rise_K"] is None

    # A fan (three times the film coefficient) and a cooler room change the temperature, not the copper.
    cooled = client.post("/api/copper", json={
        "scene": scene, "heat": {"film_coefficient_W_per_m2_K": 36.0, "ambient_C": 20.0, "max_rise_K": 40.0}}).json()
    row = cooled["coils"][4]
    assert row["power_W"] == body["coils"][4]["power_W"]
    assert row["temperature_rise_K"] == pytest.approx(_rise(row["power_W"], 36.0, 20.0), rel=1e-9)
    assert row["temperature_rise_K"] < 15 and not row["over_temperature"]


def test_hold_carries_the_temperature_of_each_coil(client, cube):
    scene = {**copy.deepcopy(cube), "target": {**BALL, "position_m": [0.02, 0.0, -0.03]}}
    hold = client.post("/api/solve/hold", json={"scene": scene, "reserve": False}).json()
    assert hold["status"] == "feasible"
    for row in hold["coils"]:
        assert row["temperature_rise_K"] == pytest.approx(_rise(row["power_W"]), rel=1e-9)
        assert row["over_temperature"] == (row["temperature_rise_K"] > 40.0)
    hottest = max(row["temperature_rise_K"] for row in hold["coils"])
    assert hold["max_temperature_rise_K"] == hottest
    assert hold["over_temperature"] == (hottest > 40.0)

    # A lower heat limit flags the same hold; the currents do not change.
    strict = client.post("/api/solve/hold", json={
        "scene": scene, "reserve": False,
        "heat": {"film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": hottest / 2}}).json()
    assert strict["over_temperature"] and strict["status"] == "feasible"
    assert [row["current_A"] for row in strict["coils"]] == [row["current_A"] for row in hold["coils"]]


def test_the_reserve_is_taken_within_the_peak_current(client, cube):
    scene = {**copy.deepcopy(cube), "target": BALL}
    plain = client.post("/api/solve/hold", json={"scene": scene}).json()
    brief = client.post("/api/solve/hold", json={
        "scene": scene, "limits": {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": 7.5}}).json()
    assert brief["limits"]["peak_current_A"] == 7.5
    assert [row["current_A"] for row in brief["coils"]] == pytest.approx([row["current_A"] for row in plain["coils"]])
    assert brief["reserve"]["reserve_N"] > 1.3 * plain["reserve"]["reserve_N"]
    bad = client.post("/api/solve/hold", json={
        "scene": scene, "limits": {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": 4.0}})
    assert bad.status_code == 422 and "peak current" in bad.text


def test_winding_spec_of_the_coils_as_they_are(client, cube):
    spec = _spec(client, cube)
    assert spec["rewound"] is False and spec["scene"] == cube
    assert [row["coil_id"] for row in spec["coils"]] == [coil["id"] for coil in cube["coils"]]
    row = spec["coils"][0]
    # By hand, for 200 turns in the placeholder section at a fill factor of 0.6.
    area = 0.6 * SECTION / 200
    resistance = RHO * 200 * TURN / area
    assert (row["inner_diameter_m"], row["outer_diameter_m"], row["length_m"], row["turns"]) == \
        pytest.approx((0.06, 0.10, 0.03, 200))
    assert row["wire_area_m2"] == pytest.approx(area, rel=1e-12)
    assert row["wire_diameter_m"] == pytest.approx(math.sqrt(4 * area / math.pi), rel=1e-12)
    assert row["wire_length_m"] == pytest.approx(200 * TURN, rel=1e-12)
    assert row["copper_mass_kg"] == pytest.approx(8960 * 200 * TURN * area, rel=1e-12)
    assert row["resistance_ohm"] == pytest.approx(resistance, rel=1e-12) == pytest.approx(0.4815, abs=5e-5)
    assert row["resistance_hot_ohm"] == pytest.approx(resistance * (1 + ALPHA * 45), rel=1e-12)
    assert row["time_constant_ms"] == pytest.approx(1e3 * row["inductance_H"] / resistance, rel=1e-12)
    # The wire is between two gauges: 1.514 mm, where AWG 15 is 1.450 mm.
    assert (row["awg"], row["awg_exact"]) == (15, False)
    # Heat limit by hand: the power the surface sheds at 40 K, in copper that is 45 K above 20 C.
    power = 12.0 * SURFACE * 40.0
    assert row["continuous_power_W"] == pytest.approx(power, rel=1e-12)
    assert row["continuous_current_A"] == pytest.approx(math.sqrt(power / row["resistance_hot_ohm"]), rel=1e-12)
    assert row["continuous_ampere_turns_A"] == pytest.approx(200 * row["continuous_current_A"], rel=1e-12)
    assert row["hold_rise_K"] == pytest.approx(_rise(25 * resistance), rel=1e-9) == pytest.approx(48.26, abs=0.01)
    assert row["within_heat_limit"] is False
    assert row["peak_ampere_turns_A"] == 1000.0
    assert row["peak_voltage_V"] == pytest.approx(5 * row["resistance_hot_ohm"], rel=1e-12)
    assert row["peak_power_W"] == pytest.approx(25 * row["resistance_hot_ohm"], rel=1e-12)

    driver = spec["driver"]
    assert (driver["channels"], driver["bipolar"]) == (6, True)
    assert (driver["continuous_current_A"], driver["peak_current_A"]) == (5.0, 5.0)
    assert driver["resistive_voltage_V"] == pytest.approx(row["peak_voltage_V"])
    assert (driver["supply_voltage_V"], driver["supply_suggested"]) == (12.0, True)
    assert driver["peak_power_W"] == pytest.approx(6 * row["peak_power_W"])
    # What the supply leaves over the inductance per turn.
    rate = (12.0 - row["peak_voltage_V"]) / (200 * row["inductance_H"] / 200**2)
    assert row["ampere_turn_rate_A_per_s"] == pytest.approx(rate, rel=1e-9) == driver["ampere_turn_rate_A_per_s"]
    assert spec["copper_mass_kg"] == pytest.approx(6 * row["copper_mass_kg"])

    # A given supply is used as it is; a peak current raises the voltage and the power asked of it.
    given = _spec(client, cube, supply_voltage_V=48.0,
                  limits={"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": 8.0})
    assert (given["driver"]["supply_voltage_V"], given["driver"]["supply_suggested"]) == (48.0, False)
    assert given["coils"][0]["peak_voltage_V"] == pytest.approx(8 * row["resistance_hot_ohm"], rel=1e-12)
    assert given["coils"][0]["ampere_turn_rate_A_per_s"] > 4 * rate


def test_winding_spec_rewinds_for_the_drivers(client, cube):
    spec = _spec(client, cube, rewind={})
    assert spec["rewound"] is True
    row = spec["coils"][0]
    # The most turns of one gauge that fit at a fill factor of 0.6 and stay within the heat limit at 5 A.
    assert (row["turns"], row["awg"], row["awg_exact"]) == (173, 14, True)
    wire = math.pi / 4 * (0.127e-3 * 92 ** ((36 - 14) / 39)) ** 2
    assert row["wire_area_m2"] == pytest.approx(wire, rel=1e-12)
    assert row["fill_factor"] == pytest.approx(173 * wire / SECTION, rel=1e-12) and row["fill_factor"] <= 0.6
    assert 174 * wire / SECTION > 0.6
    assert row["resistance_ohm"] == pytest.approx(RHO * 173 * TURN / wire, rel=1e-12)
    assert row["within_heat_limit"] and row["continuous_current_A"] > 5.0
    assert row["hold_rise_K"] == pytest.approx(_rise(25 * row["resistance_ohm"]), rel=1e-9)
    assert row["hold_rise_K"] == pytest.approx(34.50, abs=0.01)

    # The scene comes back rewound, each coil in its place with its ampere-turns.
    for before, after in zip(cube["coils"], spec["scene"]["coils"], strict=True):
        assert after["id"] == before["id"]
        assert after["geometry"]["turns"] == 173
        assert after["geometry"]["fill_factor"] == pytest.approx(row["fill_factor"], rel=1e-12)
        assert after["geometry"]["position_m"] == before["geometry"]["position_m"]
        assert after["drive"]["current_A"] * 173 == pytest.approx(before["drive"]["current_A"] * 200, rel=1e-12)
    # The spec of the scene that came back is the same spec, and nothing is left to rewind.
    again = _spec(client, spec["scene"])
    assert again["coils"] == spec["coils"] and again["driver"] == spec["driver"]

    # An ampere-turn budget at the peak current caps the turns; ideal wire takes what the heat allows.
    capped = _spec(client, cube, rewind={"max_ampere_turns_A": 600.0})["coils"][0]
    assert capped["turns"] == 120 and capped["peak_ampere_turns_A"] == 600.0
    ideal = _spec(client, cube, rewind={"wire": "ideal"})["coils"][0]
    assert ideal["fill_factor"] == pytest.approx(0.6) and ideal["awg_exact"] is False
    assert ideal["continuous_current_A"] >= 5.0 and ideal["turns"] > 173


def test_winding_spec_rejects_what_it_cannot_wind(client, cube, single):
    thin = copy.deepcopy(single)
    thin["coils"][0]["geometry"].update(inner_radius_m=0.04, outer_radius_m=0.04, length_m=0.0)
    r = client.post("/api/winding/spec", json={"scene": thin})
    assert r.status_code == 422 and "no winding spec" in r.json()["detail"]
    small = copy.deepcopy(single)
    small["coils"][0]["geometry"].update(inner_radius_m=0.004, outer_radius_m=0.0045, length_m=0.0005)
    r = client.post("/api/winding/spec", json={
        "scene": small, "rewind": {}, "limits": {"max_current_A": 60.0, "min_field_T": 5e-4}})
    assert r.status_code == 422 and "takes no turn" in r.json()["detail"]
    for bad in ({"max_fill": 0.0}, {"max_fill": 1.2}, {"wire": "litz"}, {"max_ampere_turns_A": 0.0}):
        assert client.post("/api/winding/spec", json={"scene": cube, "rewind": bad}).status_code == 422


def test_model_info_has_the_heat_model_and_its_assumptions(client):
    model = client.get("/api/model").json()
    assert [a["id"] for a in model["winding_assumptions"]] == ["W1", "W2", "W3", "W4", "W5"]
    assert "has not been measured" in model["winding_statement"]
    assert model["default_heat"] == {"film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": 40.0}
    assert model["copper_temperature_coefficient_per_K"] == 0.00393
    assert model["copper_density_kg_m3"] == 8960.0
    assert (model["awg_gauges"][0], model["awg_gauges"][-1]) == (10, 40)


def _finished(client, job_id: str, seconds=180.0) -> dict:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["state"] in ("done", "failed", "cancelled"):
            return status
        time.sleep(0.05)
    raise AssertionError(f"job not finished after {seconds} s")


# Six coils, four of them a set under quarter turns and two on the axis, on a 3 x 3 x 3 lattice.
SMALL = {"coil_count": 6, "symmetry": "rot4", "on_axis": 2, "counts": [3, 3, 3], "fine_counts": None,
         "detect_jumps": False, "islands": 1, "population": 8, "generations": 3, "polish_evaluations": 16,
         "results": 1, "reference": "cube"}


def test_a_search_over_winding_shapes_returns_coils_wound_for_the_drivers(client, cube):
    winding = {"shapes": "per_set", "inner_radius_m": [0.02, 0.04], "build_m": [0.01, 0.03],
               "length_m": [0.02, 0.05], "max_fill": 0.6, "wire": "awg", "max_ampere_turns_A": None}
    limits = {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": 7.5}
    job = client.post("/api/jobs/optimise", json={"scene": cube, **SMALL, "limits": limits, "winding": winding})
    assert job.status_code == 202, job.text
    done = _finished(client, job.json()["id"])
    assert done["state"] == "done", done["error"]
    result = done["result"]
    assert result["limits"] == limits and result["winding"] == winding
    assert result["heat"] == {"film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": 40.0}

    (layout,) = result["layouts"]
    coils = layout["scene"]["coils"]
    report = layout["winding"]
    assert [row["coil_id"] for row in report["coils"]] == [coil["id"] for coil in coils]
    assert report["driver"]["channels"] == 6 and report["driver"]["peak_current_A"] == 7.5
    for coil, row in zip(coils, report["coils"], strict=True):
        geometry = coil["geometry"]
        assert 0.02 - 1e-9 <= geometry["inner_radius_m"] <= 0.04 + 1e-9
        assert 0.01 - 1e-9 <= geometry["outer_radius_m"] - geometry["inner_radius_m"] <= 0.03 + 1e-9
        assert 0.02 - 1e-9 <= geometry["length_m"] <= 0.05 + 1e-9
        assert geometry["fill_factor"] <= 0.6 and geometry["turns"] == row["turns"]
        # Wound for the drivers: a gauge of the table, within the heat limit at the current limit of the hold.
        assert row["awg_exact"] and row["within_heat_limit"] and row["continuous_current_A"] >= 5.0
        assert row["peak_ampere_turns_A"] == pytest.approx(7.5 * row["turns"])
    # One shape per set: the four coils of the set alike, the two on the axis each their own.
    shapes = [(c["geometry"]["inner_radius_m"], c["geometry"]["outer_radius_m"], c["geometry"]["length_m"])
              for c in coils]
    assert len({shapes[k] for k in range(4)}) == 1
    # No hold within the current limit overheats a coil wound for it.
    card = layout["scorecard"]
    assert card["n_over_temperature"] == 0 and "over_temperature" not in card["flags"]
    assert card["temperature_rise_K"]["count"] == card["n_feasible"]
    if card["n_feasible"]:
        assert card["temperature_rise_K"]["worst"] <= 40.0 * (1 + 1e-9)

    # The cube it is compared with is wound for the same drivers, in the scene's section.
    reference = result["reference"]
    assert {c["geometry"]["turns"] for c in reference["scene"]["coils"]} == {173}
    assert reference["scorecard"]["n_over_temperature"] == 0
    assert {row["awg"] for row in reference["winding"]["coils"]} == {14}
    assert reference["winding"]["driver"]["channels"] == 6

    # The spec of the layout is the spec of its scene.
    spec = client.post("/api/winding/spec", json={"scene": layout["scene"], "limits": limits}).json()
    assert spec["coils"] == report["coils"] and spec["driver"] == report["driver"]
    assert np.isclose(spec["copper_mass_kg"], report["copper_mass_kg"])


def test_a_search_with_a_winding_rule_and_no_ranges_keeps_the_shape(client, cube):
    job = client.post("/api/jobs/optimise", json={
        "scene": cube, **SMALL, "reference": "none", "generations": 1, "polish_evaluations": 6, "winding": {}})
    done = _finished(client, job.json()["id"])
    assert done["state"] == "done", done["error"]
    (layout,) = done["result"]["layouts"]
    for coil in layout["scene"]["coils"]:
        geometry = coil["geometry"]
        assert (geometry["inner_radius_m"], geometry["outer_radius_m"], geometry["length_m"]) == \
            pytest.approx((0.03, 0.05, 0.03))
        assert geometry["turns"] == 173
    assert done["result"]["winding"]["shapes"] == "identical"


def test_winding_options_the_search_rejects(client, cube):
    for winding in ({"inner_radius_m": [0.04, 0.02]}, {"build_m": [0.0, 0.0]}, {"length_m": [0.02, 2.0]},
                    {"shapes": "each"}, {"max_fill": 0.0}):
        r = client.post("/api/jobs/optimise", json={"scene": cube, **SMALL, "winding": winding})
        assert r.status_code == 422, winding
    # A section too small to take a turn of any gauge at this current.
    r = client.post("/api/jobs/optimise", json={
        "scene": cube, **SMALL, "limits": {"max_current_A": 60.0, "min_field_T": 5e-4},
        "winding": {"inner_radius_m": [0.02, 0.02], "build_m": [0.0005, 0.0005], "length_m": [0.0005, 0.0005]}})
    assert r.status_code == 422, r.text
    assert client.get("/api/jobs").json() == []
