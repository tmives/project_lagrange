"""The job channel (start, follow, cancel) and the layout search over HTTP."""

import copy
import json
import threading
import time

import pytest

from fluxlab_api.encoding import decode_frame
from fluxlab_api.jobs import JobCancelled, JobFailed, JobRegistry

# A search small enough for a test: six coils, four of them a set under quarter turns and two on the
# axis (seven variables), on a 3 x 3 x 3 lattice.
SMALL = {"coil_count": 6, "symmetry": "rot4", "on_axis": 2, "counts": [3, 3, 3], "fine_counts": None,
         "detect_jumps": False, "islands": 1, "population": 6, "generations": 2, "polish_evaluations": 12,
         "results": 1, "reference": "none"}


def _wait(registry: JobRegistry, job, states=("done", "failed", "cancelled"), seconds=10.0) -> dict:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        at = registry.snapshot(job)
        if at["state"] in states:
            return at
        time.sleep(0.005)
    raise AssertionError(f"job still {registry.snapshot(job)['state']} after {seconds} s")


def _finished(client, job_id: str, seconds=120.0) -> dict:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["state"] in ("done", "failed", "cancelled"):
            return status
        time.sleep(0.05)
    raise AssertionError(f"job not finished after {seconds} s")


def test_a_job_reports_progress_and_ends_with_its_result():
    registry = JobRegistry()
    release = threading.Event()

    def work(job, report):
        report({"step": 1})
        release.wait(5)
        report({"step": 2})
        return "found"

    job = registry.submit("optimise", work)
    running = _wait(registry, job, states=("running",))
    assert running["result"] is None and running["error"] is None
    release.set()
    done = _wait(registry, job)
    assert (done["state"], done["result"], done["progress"]) == ("done", "found", {"step": 2})
    assert done["version"] > running["version"]
    assert done["elapsed"] >= 0
    assert [j.id for j in registry.jobs()] == [job.id]


def test_a_job_that_fails_says_why():
    registry = JobRegistry()

    def refuses(job, report):
        raise JobFailed("no layout fits")

    def breaks(job, report):
        raise ZeroDivisionError("division by zero")

    assert _wait(registry, registry.submit("optimise", refuses))["error"] == "no layout fits"
    broken = _wait(registry, registry.submit("optimise", breaks))
    assert (broken["state"], broken["error"]) == ("failed", "ZeroDivisionError: division by zero")


def test_jobs_run_one_at_a_time_and_can_be_cancelled_running_or_waiting():
    registry = JobRegistry(max_running=1)

    def work(job, report):
        while not job.should_stop():
            time.sleep(0.005)
        raise JobCancelled

    first = registry.submit("optimise", work)
    second = registry.submit("optimise", work)
    third = registry.submit("optimise", lambda job, report: "ran")
    _wait(registry, first, states=("running",))
    time.sleep(0.1)
    assert registry.snapshot(second)["state"] == "queued"

    registry.cancel(second.id)
    assert _wait(registry, second)["state"] == "cancelled"
    assert registry.snapshot(first)["state"] == "running"
    registry.cancel(first.id)
    assert _wait(registry, first)["state"] == "cancelled"
    assert _wait(registry, third)["result"] == "ran"

    # Cancelling a job that has ended changes nothing; removing it forgets it.
    registry.cancel(third.id)
    assert registry.snapshot(third)["state"] == "done"
    registry.remove(third.id)
    assert registry.get(third.id) is None
    assert registry.cancel("no such job") is None


def test_only_the_last_finished_jobs_are_kept():
    registry = JobRegistry(max_running=2, keep_finished=2)
    jobs = []
    for k in range(4):
        jobs.append(registry.submit("optimise", lambda job, report, k=k: k))
        _wait(registry, jobs[-1])
    assert [j.id for j in registry.jobs()] == [j.id for j in jobs[2:]]


def test_a_search_runs_as_a_job_and_its_scorecard_is_that_of_its_scene(client, cube):
    started = client.post("/api/jobs/optimise", json={"scene": cube, **SMALL})
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["kind"] == "optimise" and job["state"] in ("queued", "running") and job["result"] is None
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job["id"]]

    done = _finished(client, job["id"])
    assert done["state"] == "done" and done["error"] is None
    progress, result = done["progress"], done["result"]
    assert progress["fraction"] == 1.0 and progress["stage"] == "score"
    assert (progress["islands"], progress["generations"]) == (1, 2)
    assert progress["evaluations"] == result["evaluations"] >= 18
    assert (result["counts"], result["fine_counts"], result["reserve_stride"], result["reserve_count"]) == \
        ([3, 3, 3], None, 2, 6)
    assert result["limits"] == {"max_current_A": 5.0, "min_field_T": 5e-4, "peak_current_A": None}
    assert result["reference"] is None

    (layout,) = result["layouts"]
    assert layout["beats_reference"] is None and layout["fine"] is None
    assert layout["clearance"]["ok"] and layout["clearance"]["keepout_m"] > -1e-9
    assert layout["clearance"]["gap_m"] >= 0.002 - 1e-6 and layout["clearance"]["openings_m"] is None
    scene = layout["scene"]
    assert len(scene["coils"]) == 6 and scene["target"] is not None
    assert scene["workspace"] == cube["workspace"]
    assert {c["geometry"]["turns"] for c in scene["coils"]} == {200}

    # The result is an ordinary scene: it validates, and the hold map of it gives the same scorecard.
    assert client.post("/api/scene/validate", json=scene).json() == scene
    r = client.post("/api/compute/hold-map", json={
        "scene": scene, "lattice": {"kind": "volume", "counts": [3, 3, 3]}, "reserve": True, "reserve_stride": 2,
        "reserve_count": 6, "detect_jumps": False})
    header, _ = decode_frame(r.content)
    again, card = header["scorecard"], layout["scorecard"]
    for key in ("n_positions", "n_feasible", "n_limit_active", "n_over_current", "n_no_balance", "full_coverage",
                "n_reserve_short", "flags"):
        assert again[key] == card[key], key
    assert again["objective_W"] == pytest.approx(card["objective_W"], rel=1e-9)
    assert again["peak_current_A"]["worst"] == pytest.approx(card["peak_current_A"]["worst"], rel=1e-9)
    # The search's bound is a hold: the map holds at least where the bound did, at no more power.
    assert layout["estimate"]["n_held"] <= card["n_feasible"]
    assert layout["estimate"]["worst_power_W"] >= card["objective_W"] * (1 - 1e-6)

    # A finished job is kept until it is deleted.
    assert client.delete(f"/api/jobs/{job['id']}").json()["state"] == "done"
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert client.get("/api/jobs").json() == []


def test_events_follow_a_job_to_its_end(client, cube):
    job = client.post("/api/jobs/optimise", json={"scene": cube, **SMALL, "reference": "cube"}).json()
    statuses = []
    with client.stream("GET", f"/api/jobs/{job['id']}/events") as stream:
        assert stream.headers["content-type"].startswith("text/event-stream")
        event = None
        for line in stream.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                assert event == "status"
                statuses.append(json.loads(line[5:]))
    assert statuses[-1]["state"] == "done" and all(s["state"] != "done" for s in statuses[:-1])
    fractions = [s["progress"]["fraction"] for s in statuses if s["progress"] is not None]
    assert fractions == sorted(fractions) and fractions[-1] == 1.0
    assert {s["progress"]["stage"] for s in statuses if s["progress"] is not None} >= {"score"}
    best = [s["progress"] for s in statuses if s["progress"] is not None and s["progress"]["best"] is not None]
    assert best and len(best[0]["best_scene"]["coils"]) == 6 and best[0]["best"]["n_positions"] == 27

    result = statuses[-1]["result"]
    reference = result["reference"]
    assert reference["name"] == "Six-coil cube" and reference["meets"] == "not_covered"
    assert reference["scorecard"]["objective_W"] == pytest.approx(76.85, rel=1e-3)
    # The cube is one of the layouts the search starts from, so what it returns is at least as good.
    (layout,) = result["layouts"]
    assert layout["scorecard"]["objective_W"] <= reference["scorecard"]["objective_W"] * (1 + 1e-6)
    assert layout["beats_reference"] == \
        (layout["scorecard"]["objective_W"] < reference["scorecard"]["objective_W"] * (1 - 1e-3))
    # Following a job that has ended gives its last status at once.
    with client.stream("GET", f"/api/jobs/{job['id']}/events") as stream:
        data = [line for line in stream.iter_lines() if line.startswith("data:")]
    assert len(data) == 1 and json.loads(data[0][5:])["state"] == "done"


def test_a_running_search_can_be_cancelled(client, cube):
    job = client.post("/api/jobs/optimise", json={
        "scene": cube, **SMALL, "generations": 1000, "population": 20}).json()
    waiting = client.post("/api/jobs/optimise", json={"scene": cube, **SMALL}).json()
    end = time.monotonic() + 60
    while client.get(f"/api/jobs/{job['id']}").json()["progress"] is None:
        assert time.monotonic() < end
        time.sleep(0.05)
    assert client.get(f"/api/jobs/{waiting['id']}").json()["state"] == "queued"
    assert client.delete(f"/api/jobs/{waiting['id']}").json()["state"] in ("queued", "cancelled")

    started = time.monotonic()
    assert client.delete(f"/api/jobs/{job['id']}").json()["state"] in ("running", "cancelled")
    cancelled = _finished(client, job["id"], seconds=30)
    assert cancelled["state"] == "cancelled" and cancelled["result"] is None
    assert time.monotonic() - started < 10
    assert cancelled["progress"]["generation"] < 1000
    assert _finished(client, waiting["id"], seconds=30)["state"] == "cancelled"


def test_requests_that_cannot_be_searched_are_refused_before_a_job_starts(client, cube, single):
    def refused(**body) -> str:
        r = client.post("/api/jobs/optimise", json={"scene": cube, **SMALL, **body})
        assert r.status_code == 422, r.text
        return json.dumps(r.json()["detail"])

    assert "do not divide into sets of 4" in refused(coil_count=7, on_axis=0)
    assert "need the symmetry" in refused(symmetry="mirror", on_axis=1)
    assert "at most 1100 nodes" in refused(counts=[11, 11, 11])
    assert "coil_count" in refused(coil_count=0)
    assert "face" in refused(openings=[{"face": "top", "width_m": 0.02}])
    thin = copy.deepcopy(cube)
    for coil in thin["coils"]:
        coil["geometry"]["outer_radius_m"] = coil["geometry"]["inner_radius_m"]
    assert "no cross-section" in refused(scene=thin)
    small = copy.deepcopy(cube)
    small["workspace"]["bounds_m"] = [[-0.005] * 3, [0.005] * 3]
    refused(scene=small)
    wide = copy.deepcopy(cube)
    for coil in wide["coils"]:
        coil["geometry"]["outer_radius_m"] = 0.09
    assert "six-coil cube does not fit" in refused(scene=wide, reference="cube")
    assert "no coils to compare with" in refused(scene={**cube, "coils": []}, reference="scene")
    assert client.get("/api/jobs").json() == []

    for method, path in (("GET", "/api/jobs/nope"), ("DELETE", "/api/jobs/nope"), ("GET", "/api/jobs/nope/events")):
        assert client.request(method, path).status_code == 404


def test_the_scene_gives_the_windings_and_the_openings_are_kept_clear(client, cube):
    scene = copy.deepcopy(cube)
    scene["coils"] = scene["coils"][:2]
    scene["coils"][1]["geometry"]["turns"] = 120
    body = {**SMALL, "openings": [{"face": "+z", "width_m": 0.03}], "symmetry": "mirror2", "coil_count": 6,
            "on_axis": 2}
    different = client.post("/api/jobs/optimise", json={"scene": scene, **body, "identical_coils": False}).json()
    same = client.post("/api/jobs/optimise", json={"scene": scene, **body}).json()
    (a,) = _finished(client, different["id"])["result"]["layouts"]
    (b,) = _finished(client, same["id"])["result"]["layouts"]
    assert sorted(c["geometry"]["turns"] for c in a["scene"]["coils"]) == [120, 200, 200, 200, 200, 200]
    assert {c["geometry"]["turns"] for c in b["scene"]["coils"]} == {200}
    for layout in (a, b):
        assert layout["clearance"]["ok"] and layout["clearance"]["openings_m"] >= -1e-9


def test_a_search_around_a_spherical_workspace(client, cube):
    scene = copy.deepcopy(cube)
    scene["workspace"] = {"shape": "sphere", "center_m": [0, 0, 0], "radius_m": 0.0508, "grid_spacing_m": 0.0127,
                          "ball_clearance_m": 0.003, "coil_keepout_m": 0.005}
    body = {**SMALL, "reference": "cube", "openings": [{"face": "+z", "width_m": 0.03}]}
    job = client.post("/api/jobs/optimise", json={"scene": scene, **body}).json()
    done = _finished(client, job["id"])
    assert done["state"] == "done", done["error"]
    result = done["result"]
    # The reference is the six-coil cube around the cube that bounds the sphere, scored on the sphere's lattice.
    reference = result["reference"]
    assert reference["name"] == "Six-coil cube" and reference["scorecard"]["n_positions"] == 27
    assert [c["geometry"]["position_m"] for c in reference["scene"]["coils"]] == [
        c["geometry"]["position_m"] for c in cube["coils"]]
    (layout,) = result["layouts"]
    assert layout["scene"]["workspace"] == scene["workspace"]
    assert layout["clearance"]["ok"] and layout["clearance"]["keepout_m"] > -1e-9
    assert layout["clearance"]["openings_m"] >= -1e-9

    # The layout's scorecard is that of the hold map of its scene, on the lattice of the sphere.
    r = client.post("/api/compute/hold-map", json={
        "scene": layout["scene"], "lattice": {"kind": "volume", "counts": [3, 3, 3]}, "reserve": True,
        "reserve_stride": 2, "reserve_count": 6, "detect_jumps": False})
    header, arrays = decode_frame(r.content)
    assert header["region_m"]["shape"] == "sphere"
    assert header["scorecard"]["n_feasible"] == layout["scorecard"]["n_feasible"]
    assert header["scorecard"]["objective_W"] == pytest.approx(layout["scorecard"]["objective_W"], rel=1e-9)
    # No winding is inside the keep-out sphere.
    regions = client.post("/api/workspace/regions", json={"scene": layout["scene"]}).json()
    assert regions["inside_keepout_coil_ids"] == []
    assert min(c["clearance_m"] for c in regions["coils"]) == pytest.approx(layout["clearance"]["keepout_m"], abs=1e-12)


def test_model_info_states_what_a_search_assumes(client):
    model = client.get("/api/model").json()
    assert [a["id"] for a in model["search_assumptions"]] == ["L1", "L2", "L3", "L4", "L5"]
    assert "does not show that no better layout exists" in model["search_statement"]
