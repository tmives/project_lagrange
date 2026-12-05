"""The guided design over HTTP: its four modes, what a design reports, and what is refused."""

import copy
import json
import time

import pytest

from fluxlab_api.encoding import decode_frame
from fluxlab_api.schema import GuidedRequest

# Small enough for a test: the six-coil cube on a 3 x 3 x 3 lattice, a few designs per generation.
SMALL = {"counts": [3, 3, 3], "fine_counts": None, "detect_jumps": False, "islands": 1, "population": 8,
         "generations": 3, "polish_evaluations": 16, "results": 2}
SIX = {"coil_count": 6, "symmetry": "rot4", "on_axis": 2}


def _finished(client, job_id: str, seconds=180.0) -> dict:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["state"] in ("done", "failed", "cancelled"):
            return status
        time.sleep(0.05)
    raise AssertionError(f"job not finished after {seconds} s")


def _volume(scene: dict) -> float:
    import math
    return sum(math.pi * (c["geometry"]["outer_radius_m"] ** 2 - c["geometry"]["inner_radius_m"] ** 2)
               * c["geometry"]["length_m"] for c in scene["coils"])


def test_a_kept_layout_is_sized_as_a_job_and_a_design_says_what_it_needs(client, cube):
    started = client.post("/api/jobs/guided", json={"scene": cube, **SMALL})
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["kind"] == "guided" and job["state"] in ("queued", "running")
    assert job["result"] is None and job["guided_result"] is None

    done = _finished(client, job["id"])
    assert done["state"] == "done" and done["error"] is None
    # A guided job reports in its own fields; those of the layout search stay empty.
    assert done["progress"] is None and done["result"] is None
    progress, result = done["guided_progress"], done["guided_result"]
    assert (progress["phase"], progress["phases"], progress["phase_key"]) == (2, 2, "score")
    assert progress["mode"] == "size"
    assert progress["fraction"] == 1.0 and progress["evaluations"] == result["evaluations"] > 0
    assert progress["best"]["volume_m3"] > 0 and len(progress["best_scene"]["coils"]) == 6

    assert result["mode"] == "size" and result["symmetry"] == "rot4" and result["shape_count"] == 1
    assert (result["power_budget_W"], result["max_current_A"], result["max_voltage_V"], result["peak_ratio"]) == \
        (100.0, None, None, 1.5)
    assert (result["counts"], result["fine_counts"], result["reserve_stride"], result["reserve_count"]) == \
        ([3, 3, 3], None, 2, 6)
    layouts = result["layouts"]
    assert 1 <= len(layouts) <= 2
    order = ["all", "reserve_short", "over_budget", "check_short", "not_covered"]
    keys = [(order.index(layout["meets"]), layout["volume_m3"]) for layout in layouts]
    assert keys == sorted(keys)

    names = [c["name"] for c in cube["coils"]]
    for layout in layouts:
        scene = layout["scene"]
        assert [c["name"] for c in scene["coils"]] == names and scene["workspace"] == cube["workspace"]
        assert layout["volume_m3"] == pytest.approx(_volume(scene), rel=1e-9)
        assert len({(c["geometry"]["inner_radius_m"], c["geometry"]["outer_radius_m"], c["geometry"]["length_m"],
                     c["geometry"]["turns"]) for c in scene["coils"]}) == 1
        assert layout["clearance"]["ok"]
        # What it asks of the drivers: the current it is wound for, half as much again for the reserve,
        # and no more than the nominal coil voltage at that.
        limits = layout["limits"]
        assert limits["peak_current_A"] == pytest.approx(1.5 * limits["max_current_A"], rel=1e-9)
        assert 0 < layout["peak_voltage_V"] <= 12.0 * (1 + 1e-9)
        winding = layout["winding"]
        assert winding["limits"] == limits and all(c["within_heat_limit"] for c in winding["coils"])
        assert winding["driver"]["resistive_voltage_V"] == layout["peak_voltage_V"]
        assert layout["copper_mass_kg"] == pytest.approx(winding["copper_mass_kg"])
        card = layout["scorecard"]
        assert card["n_over_temperature"] == 0
        if layout["meets"] == "all":
            assert card["full_coverage"] and card["n_reserve_short"] == 0 and layout["within_budget"]
            assert layout["hold_current_A"] <= limits["max_current_A"] * (1 + 1e-9)
        if layout["supply_power_W"] is not None:
            assert layout["within_budget"] == (layout["supply_power_W"] <= 100.0)
        if card["full_coverage"]:
            # The warm copper takes more than the 20 degree figure of the scorecard.
            assert card["objective_W"] < layout["supply_power_W"] <= card["objective_W"] * 1.18

        # A design is an ordinary scene: the hold map of it within its limits gives the same scorecard.
        assert client.post("/api/scene/validate", json=scene).json() == scene
        r = client.post("/api/compute/hold-map", json={
            "scene": scene, "lattice": {"kind": "volume", "counts": [3, 3, 3]}, "limits": limits, "reserve": True,
            "reserve_stride": 2, "reserve_count": 6, "detect_jumps": False})
        header, _ = decode_frame(r.content)
        again = header["scorecard"]
        for key in ("n_positions", "n_feasible", "n_over_current", "n_no_balance", "full_coverage",
                    "n_reserve_short", "n_over_temperature"):
            assert again[key] == card[key], key
        assert again["objective_W"] == pytest.approx(card["objective_W"], rel=1e-9)

    # The scene as it is, beside them: held within 5 A, since no current limit was given.
    reference = result["reference"]
    assert reference["name"] == "Current scene" and reference["scene"]["coils"] == cube["coils"]
    assert reference["limits"] == {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": None}
    assert reference["volume_m3"] == pytest.approx(_volume(cube), rel=1e-9)
    assert reference["meets"] in order
    best = layouts[0]
    ahead = (order.index(best["meets"]), best["volume_m3"]) < (order.index(reference["meets"]),
                                                              reference["volume_m3"] * (1 - 1e-3))
    assert best["beats_reference"] == ahead

    assert client.delete(f"/api/jobs/{job['id']}").json()["state"] == "done"
    assert client.get("/api/jobs").json() == []


@pytest.mark.parametrize("poses, same, mode, phases, shapes", [
    (False, False, "size_each", ["size", "score"], 3),
    (True, True, "layout_then_size", ["layout", "size", "score"], 1),
    (True, False, "joint", ["layout", "size", "joint", "score"], 3),
])
def test_the_two_switches_choose_the_mode_and_the_events_name_its_phases(client, cube, poses, same, mode, phases,
                                                                        shapes):
    body = {"scene": cube, **SMALL, **SIX, "results": 1, "search_poses": poses, "identical_coils": same,
            "max_current_A": 6.0, "max_voltage_V": 24.0, "reference_limits": {"max_current_A": 3.0}}
    job = client.post("/api/jobs/guided", json=body).json()
    statuses = []
    with client.stream("GET", f"/api/jobs/{job['id']}/events") as stream:
        for line in stream.iter_lines():
            if line.startswith("data:"):
                statuses.append(json.loads(line[5:]))
    assert statuses[-1]["state"] == "done", statuses[-1]["error"]
    seen = [s["guided_progress"] for s in statuses if s["guided_progress"] is not None]
    assert all(s["progress"] is None for s in statuses)
    order = []
    for at in seen:
        if not order or order[-1] != at["phase_key"]:
            order.append(at["phase_key"])
    # A stream may miss a status between two polls, never their order.
    assert order == [key for key in phases if key in order] and order[-1] == "score"
    assert {at["phases"] for at in seen} == {len(phases)}
    fractions = [at["fraction"] for at in seen]
    assert fractions == sorted(fractions) and fractions[-1] == 1.0

    result = statuses[-1]["guided_result"]
    assert result["mode"] == mode and result["shape_count"] == shapes and result["symmetry"] == "rot4"
    (layout,) = result["layouts"]
    assert len(layout["scene"]["coils"]) == 6
    # With a current limit every design is held within it over the peak ratio, and so is the scene.
    limits = {"max_current_A": 4.0, "min_field_T": 5e-4, "peak_current_A": 6.0}
    assert layout["limits"] == limits and result["reference"]["limits"] == limits
    assert layout["peak_voltage_V"] <= 24.0 * (1 + 1e-9)
    sizes = {(c["geometry"]["inner_radius_m"], c["geometry"]["outer_radius_m"], c["geometry"]["length_m"])
             for c in layout["scene"]["coils"]}
    assert len(sizes) == 1 if same else len(sizes) <= 3


def test_a_design_is_checked_on_a_finer_lattice_and_ranked_on_it(client, cube):
    # The smallest coils only just hold the positions searched; what lies between them is the check's to find.
    asked = GuidedRequest.model_validate({"scene": cube})
    assert asked.counts == (7, 7, 7) and asked.fine_counts == (9, 9, 9)
    started = client.post("/api/jobs/guided", json={"scene": cube, **SMALL, "fine_counts": [5, 5, 5]})
    assert started.status_code == 202, started.text
    result = _finished(client, started.json()["id"])["guided_result"]
    assert result["counts"] == [3, 3, 3] and result["fine_counts"] == [5, 5, 5]
    order = ["all", "reserve_short", "over_budget", "check_short", "not_covered"]
    for entry in (*result["layouts"], result["reference"]):
        card, fine = entry["scorecard"], entry["fine"]
        assert fine["n_positions"] == 125 and card["n_positions"] == 27
        if not card["full_coverage"]:
            assert entry["meets"] == "not_covered"
        elif not fine["full_coverage"]:
            assert entry["meets"] == "check_short"
        else:
            assert entry["meets"] in order[:3]
    keys = [(order.index(layout["meets"]), layout["volume_m3"]) for layout in result["layouts"]]
    assert keys == sorted(keys)


def test_a_running_guided_design_can_be_cancelled_and_keeps_its_best(client, cube):
    job = client.post("/api/jobs/guided", json={"scene": cube, **SMALL, "generations": 1000, "population": 20}).json()
    end = time.monotonic() + 60
    while (client.get(f"/api/jobs/{job['id']}").json()["guided_progress"] or {}).get("best") is None:
        assert time.monotonic() < end
        time.sleep(0.05)
    assert client.delete(f"/api/jobs/{job['id']}").json()["state"] in ("running", "cancelled")
    cancelled = _finished(client, job["id"], seconds=30)
    assert cancelled["state"] == "cancelled" and cancelled["guided_result"] is None
    assert len(cancelled["guided_progress"]["best_scene"]["coils"]) == 6


def test_requests_that_cannot_be_designed_are_refused_before_a_job_starts(client, cube):
    def refused(**body) -> str:
        r = client.post("/api/jobs/guided", json={"scene": cube, **SMALL, **body})
        assert r.status_code == 422, r.text
        return json.dumps(r.json()["detail"])

    assert "no coils whose layout could be kept" in refused(scene={**cube, "coils": []})
    assert "how many coils" in refused(scene={**cube, "coils": []}, search_poses=True)
    assert "do not divide into sets of 4" in refused(search_poses=True, coil_count=7)
    assert "smallest to its largest" in refused(length_m=[0.05, 0.02])
    assert "nothing is left to size" in refused(inner_radius_m=[0.03, 0.03], build_m=[0.02, 0.02],
                                                length_m=[0.03, 0.03])
    assert "power_budget_W" in refused(power_budget_W=0)
    assert "max_current_A" in refused(max_current_A=-1)
    assert "peak_ratio" in refused(peak_ratio=0.5)
    assert "at most 1100 nodes" in refused(counts=[11, 11, 11])
    thin = copy.deepcopy(cube)
    thin["coils"][0]["geometry"]["outer_radius_m"] = thin["coils"][0]["geometry"]["inner_radius_m"]
    assert "no cross-section" in refused(scene=thin)
    middle = copy.deepcopy(cube)
    middle["coils"][0]["geometry"]["position_m"] = [0.0, 0.0, 0.0]
    assert "centre of the workspace" in refused(scene=middle)
    assert client.get("/api/jobs").json() == []


def test_a_design_for_a_spherical_workspace_is_checked_on_the_sphere(client, cube):
    scene = copy.deepcopy(cube)
    scene["workspace"] = {"shape": "sphere", "center_m": [0, 0, 0], "radius_m": 0.0508, "grid_spacing_m": 0.0127,
                          "ball_clearance_m": 0.003, "coil_keepout_m": 0.005}
    job = client.post("/api/jobs/guided", json={"scene": scene, **SMALL, "results": 1}).json()
    done = _finished(client, job["id"])
    assert done["state"] == "done", done["error"]
    result = done["guided_result"]
    assert result["mode"] == "size"
    (layout,) = result["layouts"]
    assert layout["scene"]["workspace"] == scene["workspace"]
    assert layout["clearance"]["ok"] and layout["clearance"]["keepout_m"] > -1e-9
    # The poses are kept; the coils stand where the cube's stand, off the sphere.
    r = client.post("/api/compute/hold-map", json={
        "scene": layout["scene"], "lattice": {"kind": "volume", "counts": [3, 3, 3]}, "limits": layout["limits"],
        "reserve": True, "reserve_stride": 2, "reserve_count": 6, "detect_jumps": False})
    header, arrays = decode_frame(r.content)
    assert header["region_m"]["shape"] == "sphere"
    assert float(abs(arrays["points_m"]).max()) <= 0.04145 * (1 + 1e-6)
    assert header["scorecard"]["n_feasible"] == layout["scorecard"]["n_feasible"]
    assert header["scorecard"]["objective_W"] == pytest.approx(layout["scorecard"]["objective_W"], rel=1e-6)


def test_model_info_states_what_a_guided_design_assumes(client):
    model = client.get("/api/model").json()
    assert [a["id"] for a in model["guided_assumptions"]] == ["V1", "V2", "V3", "V4", "V5", "V6", "V7"]
    assert "does not change the scene until a design is applied" in model["guided_statement"]
    assert model["nominal_coil_voltage_V"] == 12.0
