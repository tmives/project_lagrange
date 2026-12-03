"""The layouts in examples/layouts are scenes the app opens, and they score as the docs say they do."""

import json
from pathlib import Path

import pytest

from fluxlab_api.encoding import decode_frame

LAYOUTS = Path(__file__).resolve().parents[2] / "examples" / "layouts"
DESIGNS = LAYOUTS.parent / "designs"
# Each layout with the current limit it was searched for, and on 5 x 5 x 5 positions with the reserve at every
# second one: positions held, worst-case power [W], positions short of a reserve of half the weight, and
# positions where the hold would take a coil above the heat limit. The layouts of Stage 4 are in the
# placeholder winding, which passes its heat limit at 4.61 A: they hold everywhere, but not everywhere for long.
EXPECTED = {
    "six-coils-5A.json": (5.0, 125, 30.49, 12, 33),
    "six-coils-8A.json": (8.0, 125, 50.62, 0, 58),
    "eight-coils-5A.json": (5.0, 125, 50.43, 21, 73),
    "eight-coils-8A.json": (8.0, 125, 42.06, 0, 65),
}
# Searched on 7 x 7 x 7 positions; opened and checked for the rules of placement only.
OPENED_ONLY = {"six-coils-5A-7x7x7.json"}
CUBE = {5.0: (108, 127.84, 0, 23), 8.0: (121, 127.84, 4, 27)}
# The designs of Stage 5: eight identical coils wound for 5 A drivers, with the reserve taken within a peak of
# 7.5 A. Worst-case power [W] on 5 x 5 x 5 positions, turns, wire gauge, copper of all coils [kg], suggested supply [V].
WOUND = {
    "eight-coils-wound.json": (38.92, 379, 13, 24.24, 24.0),
    "eight-coils-wound-compact.json": (47.01, 243, 14, 11.14, 12.0),
}
WOUND_LIMITS = {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": 7.5}


def _scorecard(client, scene: dict, max_current: float, limits: dict | None = None) -> dict:
    r = client.post("/api/compute/hold-map", json={
        "scene": scene, "lattice": {"kind": "volume", "counts": [5, 5, 5]},
        "limits": limits or {"max_current_A": max_current, "min_field_T": 5e-4},
        "reserve": True, "reserve_stride": 2, "detect_jumps": False})
    assert r.status_code == 200, r.text
    return decode_frame(r.content)[0]["scorecard"]


def _same(found, expected, path="") -> None:
    """Two JSON documents with the same structure, and the same numbers to 1e-6."""
    if isinstance(expected, dict):
        assert isinstance(found, dict) and found.keys() == expected.keys(), path
        for key in expected:
            _same(found[key], expected[key], f"{path}.{key}")
    elif isinstance(expected, list):
        assert isinstance(found, list) and len(found) == len(expected), path
        for k, (a, b) in enumerate(zip(found, expected, strict=True)):
            _same(a, b, f"{path}[{k}]")
    elif isinstance(expected, float) and not isinstance(found, bool):
        assert found == pytest.approx(expected, rel=1e-6, abs=1e-12), path
    else:
        assert found == expected, path


def test_every_example_is_accounted_for():
    assert {path.name for path in LAYOUTS.glob("*.json")} == set(EXPECTED) | OPENED_ONLY | set(WOUND)


@pytest.mark.parametrize("name", sorted(set(EXPECTED) | OPENED_ONLY | set(WOUND)))
def test_example_is_a_scene_the_app_opens(client, name):
    scene = json.loads((LAYOUTS / name).read_text())
    assert client.post("/api/scene/validate", json=scene).json() == scene
    r = client.post("/api/compute/hold-map", json={"scene": scene, "lattice": {"kind": "volume", "counts": [1, 1, 1]}})
    assert set(decode_frame(r.content)[0]["scorecard"]["flags"]) <= {"over_current", "over_temperature"}


@pytest.mark.parametrize("max_current", sorted(CUBE))
def test_examples_beat_the_cube_on_the_limit_they_were_searched_for(client, cube, max_current):
    ball = json.loads((LAYOUTS / "six-coils-5A.json").read_text())["target"]
    reference = _scorecard(client, {**cube, "target": ball}, max_current)
    held, power, short, checked = CUBE[max_current]
    assert (reference["n_feasible"], reference["n_reserve_short"]) == (held, short)
    assert reference["reserve_N"]["count"] == checked
    assert reference["objective_W"] == pytest.approx(power, abs=0.01) and not reference["full_coverage"]

    for name, (limit, held, power, short, warm) in EXPECTED.items():
        if limit != max_current:
            continue
        card = _scorecard(client, json.loads((LAYOUTS / name).read_text()), max_current)
        assert card["full_coverage"] and card["n_feasible"] == held == card["n_positions"], name
        assert card["objective_W"] == pytest.approx(power, abs=0.01), name
        assert card["objective_W"] < reference["objective_W"], name
        assert (card["n_reserve_short"], card["reserve_N"]["count"]) == (short, 27), name
        assert card["n_over_temperature"] == warm, name
        assert card["flags"] == ([] if short == 0 else ["reserve_short"]) + ["over_temperature"], name


@pytest.mark.parametrize("name", sorted(WOUND))
def test_wound_designs_hold_everywhere_within_the_heat_limit(client, name):
    scene = json.loads((LAYOUTS / name).read_text())
    power, turns, awg, copper, supply = WOUND[name]

    card = _scorecard(client, scene, 5.0, WOUND_LIMITS)
    assert card["full_coverage"] and card["n_feasible"] == 125 and card["flags"] == []
    assert card["objective_W"] == pytest.approx(power, abs=0.01)
    assert (card["n_over_temperature"], card["n_reserve_short"], card["reserve_N"]["count"]) == (0, 0, 27)
    assert card["temperature_rise_K"]["worst"] < card["max_rise_K"] == 40.0
    assert card["peak_current_A"]["worst"] <= 5.0 + 1e-9

    # What to wind and what the drivers must give: every coil alike, a wire of the table, 5 A without end.
    spec = client.post("/api/winding/spec", json={"scene": scene, "limits": WOUND_LIMITS}).json()
    wound = {(c["turns"], c["awg"], c["awg_exact"], c["within_heat_limit"]) for c in spec["coils"]}
    assert wound == {(turns, awg, True, True)}
    assert all(c["fill_factor"] <= 0.6 and c["continuous_current_A"] >= 5.0 for c in spec["coils"])
    assert spec["copper_mass_kg"] == pytest.approx(copper, abs=0.01)
    driver = spec["driver"]
    assert (driver["channels"], driver["bipolar"], driver["peak_current_A"]) == (8, True, 7.5)
    assert (driver["supply_voltage_V"], driver["supply_suggested"]) == (supply, True)
    assert 2 * driver["resistive_voltage_V"] <= supply

    # Winding the design again for the same drivers changes nothing: it is what the rule gives.
    again = client.post("/api/winding/spec", json={"scene": scene, "limits": WOUND_LIMITS, "rewind": {}}).json()
    assert [c["turns"] for c in again["coils"]] == [turns] * 8


@pytest.mark.parametrize("name", sorted(WOUND))
def test_design_files_are_those_of_the_wound_scenes(client, name):
    """examples/designs: the table and the design file the winding panel exports for the scene."""
    scene = json.loads((LAYOUTS / name).read_text())
    stem = name.removesuffix(".json")
    design = json.loads((DESIGNS / f"{stem}-design.json").read_text())
    assert design["fluxlab_design"] == 1
    _same(design["scene"], scene)
    spec = client.post("/api/winding/spec", json={"scene": scene, "limits": WOUND_LIMITS}).json()
    _same(design["winding"], {key: spec[key] for key in design["winding"]})
    card = design["scorecard"]
    assert (card["n_feasible"], card["flags"], card["n_over_temperature"]) == (125, [], 0)
    assert card["objective_W"] == pytest.approx(WOUND[name][0], abs=0.01)

    header, *rows = (DESIGNS / f"{stem}-windings.csv").read_text().strip().split("\n")
    columns = header.split(",")
    assert len(rows) == 8
    for row, coil, wound in zip(rows, scene["coils"], spec["coils"], strict=True):
        cells = dict(zip(columns, row.split(","), strict=True))
        assert cells["coil"] == coil["name"]
        assert float(cells["x_mm"]) == pytest.approx(coil["geometry"]["position_m"][0] * 1e3, abs=1e-3)
        assert (int(cells["turns"]), int(cells["awg"]), cells["awg_exact"]) == (wound["turns"], wound["awg"], "yes")
        assert float(cells["resistance_20C_ohm"]) == pytest.approx(wound["resistance_ohm"], rel=1e-5)
        assert float(cells["outer_diameter_mm"]) == pytest.approx(wound["outer_diameter_m"] * 1e3, rel=1e-5)
