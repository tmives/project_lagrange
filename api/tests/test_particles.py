"""The particle endpoint: what a request releases, what the frame carries, and what stops a particle."""

import copy

import numpy as np
import pytest
from scipy import constants

from fluxlab_api import schema as S
from fluxlab_api.encoding import MEDIA_TYPE, decode_frame
from fluxlab_api.schema.particles import MAX_PARTICLE_FRAMES, MAX_PARTICLE_VERTICES, MAX_PARTICLES
from fluxlab_engine.analysis import particles as P

EV = constants.e
ELECTRON = {"charge_C": -constants.e, "mass_kg": constants.m_e, "kinetic_energy_J": 100 * EV}
HALF = 0.0508


def _request(scene, **overrides) -> dict:
    return {"scene": scene, "particle": ELECTRON, "starts": {"kind": "region"}, "count": 60, "path_length_m": 0.4,
            **overrides}


def _particles(client, scene, **overrides):
    r = client.post("/api/compute/particles", json=_request(scene, **overrides))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MEDIA_TYPE
    return decode_frame(r.content)


def _paths(arrays) -> list[np.ndarray]:
    offsets = arrays["particle_offsets"]
    return [arrays["points_m"][a:b] for a, b in zip(offsets[:-1], offsets[1:], strict=True)]


def _inside_bench_winding(points, margin: float = 1e-6) -> np.ndarray:
    """The default coil: ID 60 mm, OD 100 mm, 30 mm long, at the origin, axis +Z.
    True for points deeper in the copper than `margin` (positions arrive as float32)."""
    points = np.asarray(points, dtype=float)
    rho = np.hypot(points[:, 0], points[:, 1])
    return (rho >= 0.03 + margin) & (rho <= 0.05 - margin) & (np.abs(points[:, 2]) <= 0.015 - margin)


def test_particle_model_states_assumptions_and_species(client):
    body = client.get("/api/particles/model").json()
    assert [a["id"] for a in body["assumptions"]] == ["P1", "P2", "P3", "P4", "P5"]
    assert all(a["statement"] and a["breaks_when"] for a in body["assumptions"])
    assert "F = q v × B" in body["assumptions"][1]["statement"]
    assert "no electric field" in body["assumptions"][1]["statement"].lower()
    assert "test charge" in body["result_statement"]
    species = {s["id"]: s for s in body["species"]}
    assert list(species) == ["electron", "positron", "proton"]
    assert species["electron"]["charge_C"] == -constants.e and species["electron"]["mass_kg"] == constants.m_e
    assert species["proton"]["charge_C"] == constants.e and species["proton"]["mass_kg"] == constants.m_p
    assert body["default_lattice_cells"] == P.DEFAULT_LATTICE_CELLS == 32
    assert body["default_lattice_cells"] == S.ParticlesRequest.model_fields["lattice_cells"].default
    assert body["max_particles"] == MAX_PARTICLES


def test_frame_layout_and_header(client, single):
    header, arrays = _particles(client, single)
    assert header["kind"] == "particles" and header["units"] == "m"
    assert [a["name"] for a in header["arrays"]] == ["points_m", "mask", "particle_offsets", "particle_end"]
    assert [a["dtype"] for a in header["arrays"]] == ["float32", "uint8", "uint32", "uint8"]
    n, n_vertices = header["n_particles"], header["n_vertices"]
    assert n == header["n_requested"] == 60
    assert arrays["points_m"].shape == (n_vertices, 3) and arrays["mask"].shape == (n_vertices,)
    assert arrays["particle_offsets"].shape == (n + 1,) and arrays["particle_end"].shape == (n,)
    offsets = arrays["particle_offsets"]
    assert offsets[0] == 0 and offsets[-1] == n_vertices and np.all(np.diff(offsets.astype(int)) >= 1)

    assert header["particle"] == ELECTRON
    assert header["region"] == {"lower_m": [-HALF] * 3, "upper_m": [HALF] * 3}
    assert header["starts"] == {"kind": "region"} and header["random_seed"] == 0
    assert header["lattice"] == {"cells": [32, 32, 32], "pitch_m": pytest.approx(2 * HALF / 32)}
    assert header["active_coil_ids"] == ["c1"]
    assert header["end_names"] == ["box", "winding", "path_limit"]
    assert sum(header["end_counts"].values()) == n
    for code, name in enumerate(header["end_names"]):
        assert int(np.count_nonzero(arrays["particle_end"] == code)) == header["end_counts"][name]
    assert header["n_reduced_accuracy"] == int(np.count_nonzero(arrays["mask"] & 2))
    assert not (arrays["mask"] & 1).any()
    assert header["compute"]["elapsed_ms"] > 0


def test_kinematics_of_a_100_eV_electron_in_the_default_coil(client, single):
    header, _ = _particles(client, single)
    assert header["speed_m_per_s"] == pytest.approx(5.930e6, rel=1e-3)
    assert header["rigidity_T_m"] == pytest.approx(3.372e-5, rel=1e-3)
    stats = header["stats"]
    # About 13 mT next to the winding; 8.96 mT at the centre.
    assert 0.011 < stats["B_mag_max_T"] < 0.015 and 0 < stats["B_mag_min_T"] < 0.002
    assert header["gyroradius_min_m"] == pytest.approx(header["rigidity_T_m"] / stats["B_mag_max_T"])
    assert header["gyroperiod_min_s"] == pytest.approx(
        2 * np.pi * header["gyroradius_min_m"] / header["speed_m_per_s"], rel=1e-9)
    # Vertices are close enough to draw the tightest orbit, and no further apart than the lattice nodes.
    assert header["step_m"] == pytest.approx(0.4 * header["gyroradius_min_m"])
    assert header["step_m"] <= header["lattice"]["pitch_m"] and header["substeps"] == 3
    assert header["frame_interval_s"] == pytest.approx(header["step_m"] / header["speed_m_per_s"])
    assert 0.4 <= header["path_length_m"] < 0.4 + header["step_m"] and header["path_length_requested_m"] == 0.4
    # The interpolated field was checked against the field itself: within 1 % of the strongest field.
    assert stats["n_checked"] > 100
    assert 0 < stats["interpolation_error_T"] < 0.01 * stats["B_mag_max_T"]


def test_paths_stay_in_the_region_and_out_of_the_copper(client, single):
    header, arrays = _particles(client, single, count=300)
    points = arrays["points_m"]
    assert np.all(np.abs(points) <= HALF * (1 + 1e-6))
    assert not _inside_bench_winding(points).any()
    step = header["step_m"]
    ends = arrays["particle_end"]
    for path, end in zip(_paths(arrays), ends, strict=True):
        chords = np.linalg.norm(np.diff(path.astype(float), axis=0), axis=1)
        assert chords.max(initial=0.0) <= step * (1 + 1e-3)
        last = path[-1].astype(float)
        if end == 0:  # left the region: the last vertex is on a face
            assert np.abs(last).max() == pytest.approx(HALF, rel=1e-6)
        elif end == 1:  # reached the winding: the last vertex is on its surface
            rho, z = np.hypot(last[0], last[1]), abs(last[2])
            on_side = min(abs(rho - 0.03), abs(rho - 0.05)) < 1e-6 and z <= 0.015 + 1e-6
            on_face = abs(z - 0.015) < 1e-6 and 0.03 - 1e-6 <= rho <= 0.05 + 1e-6
            assert on_side or on_face
        else:
            assert len(path) == round(header["path_length_m"] / step) + 1
    assert header["end_counts"]["box"] > 150 and header["end_counts"]["winding"] > 5
    # Start points drawn in the copper were drawn again; frames next to it are flagged.
    assert header["starts_rejected"]["inside_winding"] > 10 and header["starts_rejected"]["outside_region"] == 0
    assert 0 < header["n_reduced_accuracy"] < 0.3 * header["n_vertices"]
    flagged = points[(arrays["mask"] & 2) > 0].astype(float)
    rho, z = np.hypot(flagged[:, 0], flagged[:, 1]), np.abs(flagged[:, 2])
    clearance = np.hypot(np.maximum.reduce([0.03 - rho, rho - 0.05, np.zeros_like(rho)]), np.maximum(z - 0.015, 0))
    assert clearance.max() < 0.012


def test_same_seed_repeats_a_run_and_another_seed_does_not(client, cube):
    _, a = _particles(client, cube, random_seed=5)
    _, b = _particles(client, cube, random_seed=5)
    _, c = _particles(client, cube, random_seed=6)
    np.testing.assert_array_equal(a["points_m"], b["points_m"])
    assert not np.array_equal(a["points_m"][:3], c["points_m"][:3])


def test_currents_reuse_the_cached_basis_and_reversal_swaps_the_sense(client, single):
    centre = {"kind": "point", "point_m": [0, 0, 0]}
    first, a = _particles(client, single, starts=centre, count=20)
    assert first["compute"]["basis_misses"] == 2 and first["compute"]["basis_hits"] == 0

    reversed_scene = copy.deepcopy(single)
    reversed_scene["coils"][0]["drive"]["polarity"] = -1
    second, b = _particles(client, reversed_scene, starts=centre, count=20)
    assert second["compute"]["basis_misses"] == 0 and second["compute"]["basis_hits"] == 2

    positron = {**ELECTRON, "charge_C": constants.e}
    _, c = _particles(client, single, starts=centre, count=20, particle=positron)
    np.testing.assert_allclose(b["points_m"], c["points_m"], atol=1e-7)
    assert not np.allclose(a["points_m"][:40], b["points_m"][:40], atol=1e-5)
    # All particles of a point source leave from that point.
    for path in _paths(a):
        np.testing.assert_array_equal(path[0], [0, 0, 0])


def test_no_active_source_means_straight_flight_past_solid_copper(client, single):
    off = copy.deepcopy(single)
    off["coils"][0]["drive"]["enabled"] = False
    header, arrays = _particles(client, off, count=200)
    assert header["active_coil_ids"] == []
    assert header["stats"]["B_mag_max_T"] == 0 and header["stats"]["interpolation_error_T"] == 0
    assert header["gyroradius_min_m"] is None and header["gyroperiod_min_s"] is None
    assert header["step_m"] == pytest.approx(header["lattice"]["pitch_m"]) and header["substeps"] == 1
    for path in _paths(arrays):
        if len(path) > 2:
            path = path.astype(float)
            assert np.abs(np.cross(path[1:] - path[0], path[1] - path[0])).max() < 1e-9
    # The winding of a switched-off coil is still solid, but flags no field value.
    assert header["end_counts"]["winding"] > 0 and header["n_reduced_accuracy"] == 0
    assert not _inside_bench_winding(arrays["points_m"]).any()


def test_cube_gradient_mode_has_free_flight_through_the_null(client, cube):
    header, arrays = _particles(client, cube, count=100)
    assert header["active_coil_ids"] == [f"c{k}" for k in range(1, 7)]
    # The coils sit outside the workspace: nothing to hit, nothing flagged, no start redrawn.
    assert header["end_counts"]["winding"] == 0 and header["n_reduced_accuracy"] == 0
    assert header["starts_rejected"] == {"outside_region": 0, "inside_winding": 0}
    assert header["stats"]["B_mag_min_T"] < 1e-9 < header["stats"]["B_mag_max_T"]

    one, _ = _particles(client, cube, count=100, coil_ids=["c1"])
    assert one["active_coil_ids"] == ["c1"]
    assert one["stats"]["B_mag_max_T"] != header["stats"]["B_mag_max_T"]


def test_starts_on_a_plane_and_at_a_point(client, single):
    plane = {"kind": "plane", "origin_m": [0, 0, 0.03], "u": [1, 0, 0], "v": [0, 1, 0],
             "half_extent_u_m": 0.08, "half_extent_v_m": 0.08}
    header, arrays = _particles(client, single, starts=plane, count=80)
    assert header["starts"] == plane and header["n_particles"] == 80
    firsts = np.array([path[0] for path in _paths(arrays)])
    np.testing.assert_allclose(firsts[:, 2], 0.03, atol=1e-7)
    assert np.abs(firsts[:, :2]).max() <= HALF and len(np.unique(firsts[:, 0])) == 80
    # The rectangle is larger than the region: candidates beyond it were drawn again.
    assert header["starts_rejected"]["outside_region"] > 20

    buried, arrays = _particles(client, single, starts={"kind": "point", "point_m": [0.04, 0, 0]}, count=25)
    assert buried["n_particles"] == 0 and buried["n_vertices"] == 0 and buried["n_requested"] == 25
    assert buried["starts_rejected"] == {"outside_region": 0, "inside_winding": 25}
    assert arrays["points_m"].shape == (0, 3) and list(arrays["particle_offsets"]) == [0]

    away, _ = _particles(client, single, starts={"kind": "point", "point_m": [0.2, 0, 0]}, count=25)
    assert away["n_particles"] == 0 and away["starts_rejected"] == {"outside_region": 25, "inside_winding": 0}


def test_region_and_lattice_can_be_chosen(client, single):
    region = {"lower_m": [-0.02, -0.02, 0.02], "upper_m": [0.02, 0.02, 0.06]}
    header, arrays = _particles(client, single, region=region, lattice_cells=16)
    assert header["region"] == region
    assert header["lattice"] == {"cells": [16, 16, 16], "pitch_m": pytest.approx(0.04 / 16)}
    points = arrays["points_m"]
    assert np.all(np.abs(points[:, :2]) <= 0.02 * (1 + 1e-6))
    assert points[:, 2].min() >= 0.02 * (1 - 1e-6) and points[:, 2].max() <= 0.06 * (1 + 1e-6)
    # A box clear of the winding: nothing to hit.
    assert header["end_counts"]["winding"] == 0


def test_a_slow_particle_is_followed_for_a_shorter_path_not_a_coarser_one(client, single):
    slow = {**ELECTRON, "kinetic_energy_J": 0.05 * EV}
    header, arrays = _particles(client, single, particle=slow, count=40, path_length_m=5.0)
    assert header["step_m"] == pytest.approx(0.4 * header["gyroradius_min_m"])
    assert header["path_length_m"] == pytest.approx((MAX_PARTICLE_FRAMES - 1) * header["step_m"])
    assert header["path_length_m"] < header["path_length_requested_m"] == 5.0
    assert max(len(path) for path in _paths(arrays)) <= MAX_PARTICLE_FRAMES

    # Many particles share the vertex budget.
    many, arrays = _particles(client, single, particle=slow, count=MAX_PARTICLES, path_length_m=5.0)
    frames = MAX_PARTICLE_VERTICES // MAX_PARTICLES
    assert many["path_length_m"] == pytest.approx((frames - 1) * many["step_m"])
    assert many["n_vertices"] <= MAX_PARTICLE_VERTICES and many["n_particles"] == MAX_PARTICLES


@pytest.mark.parametrize("change,fragment", [
    ({"count": 0}, "count"),
    ({"count": MAX_PARTICLES + 1}, "count"),
    ({"path_length_m": 0}, "path_length_m"),
    ({"lattice_cells": 3}, "lattice_cells"),
    ({"lattice_cells": 65}, "lattice_cells"),
    ({"random_seed": -1}, "random_seed"),
    ({"starts": {"kind": "bores"}}, "starts"),
    ({"starts": {"kind": "point"}}, "point_m"),
    ({"starts": {"kind": "region", "point_m": [0, 0, 0]}}, "point_m"),
    ({"particle": {**ELECTRON, "mass_kg": 0}}, "mass_kg"),
    ({"particle": {**ELECTRON, "kinetic_energy_J": -1}}, "kinetic_energy_J"),
    ({"particle": {"charge_C": 1e-19, "mass_kg": 1e-30, "kinetic_energy_eV": 100}}, "kinetic_energy"),
    ({"speed": 2}, "speed"),
])
def test_malformed_requests_are_rejected_by_the_schema(client, single, change, fragment):
    r = client.post("/api/compute/particles", json=_request(single, **change))
    assert r.status_code == 422
    assert fragment in r.text


@pytest.mark.parametrize("change,fragment", [
    ({"particle": {**ELECTRON, "charge_C": 0}}, "charge must not be zero"),
    ({"region": {"lower_m": [0, 0, 0], "upper_m": [0.1, 0.1, 0]}}, "upper corner"),
    ({"starts": {"kind": "plane", "origin_m": [0, 0, 0], "u": [1, 0, 0], "v": [1, 1, 0],
                 "half_extent_u_m": 0.05, "half_extent_v_m": 0.05}}, "perpendicular"),
    ({"coil_ids": ["nope"]}, "unknown coil id"),
])
def test_requests_the_model_rejects_say_why(client, single, change, fragment):
    r = client.post("/api/compute/particles", json=_request(single, **change))
    assert r.status_code == 422
    assert fragment in r.json()["detail"]


def test_empty_scene_is_free_flight(client, single):
    empty = {**single, "coils": []}
    header, arrays = _particles(client, empty, count=10)
    assert header["active_coil_ids"] == [] and header["end_counts"]["box"] == 10
    assert header["n_particles"] == 10
