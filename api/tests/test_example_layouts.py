"""The layouts in examples/layouts are scenes the app opens, and they score as the docs say they do."""

import json
from pathlib import Path

import pytest

from fluxlab_api.encoding import decode_frame

LAYOUTS = Path(__file__).resolve().parents[2] / "examples" / "layouts"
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


def _scorecard(client, scene: dict, max_current: float) -> dict:
    r = client.post("/api/compute/hold-map", json={
        "scene": scene, "lattice": {"kind": "volume", "counts": [5, 5, 5]},
        "limits": {"max_current_A": max_current, "min_field_T": 5e-4},
        "reserve": True, "reserve_stride": 2, "detect_jumps": False})
    assert r.status_code == 200, r.text
    return decode_frame(r.content)[0]["scorecard"]


def test_every_example_is_accounted_for():
    assert {path.name for path in LAYOUTS.glob("*.json")} == set(EXPECTED) | OPENED_ONLY


@pytest.mark.parametrize("name", sorted(set(EXPECTED) | OPENED_ONLY))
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
