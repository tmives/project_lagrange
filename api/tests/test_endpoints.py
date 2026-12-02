"""Endpoint contracts, including the M3 acceptance checks that do not need a browser."""

import copy

import numpy as np
import pytest
from conftest import box, xz_plane

from fluxlab_api.encoding import MEDIA_TYPE, decode_frame

B_CENTRE = 8.9585e-3  # closed form for the default coil: 8.9585 mT


def _probe(client, scene, points):
    r = client.post("/api/probe", json={"scene": scene, "points_m": points})
    assert r.status_code == 200, r.text
    return r.json()


def _slice(client, scene, plane=None, coil_ids=None):
    r = client.post("/api/compute/slice", json={"scene": scene, "plane": plane or xz_plane(), "coil_ids": coil_ids})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MEDIA_TYPE
    return decode_frame(r.content)


def _arrows(client, scene, plane=None, box=None, coil_ids=None):
    r = client.post("/api/compute/arrows", json={"scene": scene, "plane": plane, "box": box, "coil_ids": coil_ids})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MEDIA_TYPE
    return decode_frame(r.content)


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["schema_version"] == 1
    assert "magpylib" in body["backend"]


def test_model_info_states_assumptions_and_accuracy(client):
    body = client.get("/api/model").json()
    assert [a["id"] for a in body["assumptions"]] == ["A1", "A2", "A3", "A4", "A5"]
    assert body["accuracy_target"] == 1e-4
    assert body["reduced_accuracy_fraction"] == pytest.approx(0.054, abs=5e-4)
    assert body["quadrature"] == {"tolerance": 1e-6, "max_order": 64}


def test_presets_listing(client):
    presets = client.get("/api/presets").json()
    assert [p["id"] for p in presets] == ["single", "opposing-pair", "helmholtz", "anti-helmholtz", "six-coil-cube"]
    cube = presets[-1]
    assert cube["drive_modes"] == ["gradient", "uniform_x", "uniform_y", "uniform_z"]
    assert cube["default_drive_mode"] == "gradient"
    assert all(p["drive_modes"] == [] and p["default_drive_mode"] is None for p in presets[:-1])


@pytest.mark.parametrize("preset_id,n_coils", [("single", 1), ("opposing-pair", 2), ("helmholtz", 2),
                                                ("anti-helmholtz", 2), ("six-coil-cube", 6)])
def test_presets_are_valid_scenes_in_a_4_inch_workspace(client, preset_id, n_coils):
    scene = client.get(f"/api/presets/{preset_id}").json()
    assert scene["schema_version"] == 1
    assert scene["workspace"]["bounds_m"] == [[-0.0508] * 3, [0.0508] * 3]
    assert [c["id"] for c in scene["coils"]] == [f"c{k + 1}" for k in range(n_coils)]
    assert client.post("/api/scene/validate", json=scene).json() == scene


def test_default_coil_is_the_bench_coil(single):
    coil = single["coils"][0]
    assert coil["geometry"] == {"position_m": [0, 0, 0], "orientation_quat_xyzw": [0, 0, 0, 1],
                                "inner_radius_m": 0.03, "outer_radius_m": 0.05, "length_m": 0.03, "turns": 200}
    assert coil["drive"] == {"current_A": 3.0, "polarity": 1, "enabled": True}
    assert single["drive_mode"] is None


def test_unknown_preset_and_drive_mode(client):
    assert client.get("/api/presets/nope").status_code == 404
    assert client.get("/api/presets/single", params={"drive_mode": "gradient"}).status_code == 422
    assert client.get("/api/presets/six-coil-cube", params={"drive_mode": "spin"}).status_code == 422


def test_cube_drive_modes(client, cube):
    assert cube["drive_mode"] == "gradient"
    assert np.linalg.norm(_probe(client, cube, [[0, 0, 0]])["B_T"][0]) < 1e-12 * B_CENTRE

    r = client.post("/api/scene/drive-mode", json={"scene": cube, "mode": "uniform_z"})
    assert r.status_code == 200, r.text
    driven = r.json()
    assert driven["drive_mode"] == "uniform_z"
    assert [c["drive"]["enabled"] for c in driven["coils"]] == [False] * 4 + [True] * 2
    assert [c["geometry"] for c in driven["coils"]] == [c["geometry"] for c in cube["coils"]]
    assert [c["id"] for c in driven["coils"]] == [c["id"] for c in cube["coils"]]
    b = _probe(client, driven, [[0, 0, 0]])["B_T"][0]
    assert b[2] > 1e-3 and abs(b[0]) < 1e-15 and abs(b[1]) < 1e-15
    assert driven == client.get("/api/presets/six-coil-cube", params={"drive_mode": "uniform_z"}).json()

    back = client.post("/api/scene/drive-mode", json={"scene": driven, "mode": "gradient"}).json()
    assert back == cube


def test_drive_mode_undefined_for_a_scene_is_a_clear_error(client, single):
    r = client.post("/api/scene/drive-mode", json={"scene": single, "mode": "uniform_x"})
    assert r.status_code == 422 and "axis along X" in r.json()["detail"]


def test_validate_normalises_quaternions_and_keeps_ids(client, single):
    scene = copy.deepcopy(single)
    scene["coils"][0]["id"] = "my-coil"
    scene["coils"][0]["geometry"]["orientation_quat_xyzw"] = [0, 0, 0, -2]
    scene["drive_mode"] = "custom"
    out = client.post("/api/scene/validate", json=scene).json()
    assert out["coils"][0]["id"] == "my-coil" and out["drive_mode"] == "custom"
    assert out["coils"][0]["geometry"]["orientation_quat_xyzw"] == [0, 0, 0, 1]


def test_validate_reports_model_errors(client, single):
    single["coils"][0]["geometry"]["inner_radius_m"] = 0.06
    r = client.post("/api/scene/validate", json=single)
    assert r.status_code == 422 and "inner_radius" in r.json()["detail"]


def test_probe_at_centre_of_default_coil(client, single):
    """M3 acceptance: 8.958 mT at the coil centre (closed form 8.9585 mT)."""
    body = _probe(client, single, [[0, 0, 0]])
    assert body["units"] == "T"
    assert body["B_T"][0][2] == pytest.approx(B_CENTRE, abs=5e-8)
    assert f"{body['B_mag_T'][0] * 1e3:.3f}" == "8.958"
    assert body["per_coil_T"] == {"c1": body["B_T"]}
    assert body["active_coil_ids"] == ["c1"]
    assert body["inside_winding"] == [False] and body["reduced_accuracy"] == [False]


def test_flipping_polarity_negates_every_component(client, single):
    pts = [[0.01, 0.02, 0.03], [0.07, -0.01, -0.02]]
    before = np.array(_probe(client, single, pts)["B_T"])
    single["coils"][0]["drive"]["polarity"] = -1
    after = np.array(_probe(client, single, pts)["B_T"])
    np.testing.assert_array_equal(after, -before)
    assert np.all(np.abs(before) > 0)


def test_disabled_coil_gives_zero_field_and_no_active_sources(client, single):
    single["coils"][0]["drive"]["enabled"] = False
    body = _probe(client, single, [[0, 0, 0], [0.04, 0, 0]])
    assert body["B_T"] == [[0, 0, 0], [0, 0, 0]]
    assert body["active_coil_ids"] == []
    assert body["inside_winding"] == [False, False]
    header, arrays = _slice(client, single)
    assert header["active_coil_ids"] == [] and not arrays["B_T"].any() and not arrays["mask"].any()


def test_probe_flags_inside_winding_and_near_copper(client, single):
    """M3 acceptance: within about 1.6 mm of the default coil's copper the value is flagged."""
    pts = [[0.04, 0, 0], [0.051, 0, 0], [0.0515, 0, 0], [0.052, 0, 0], [0.029, 0, 0], [0, 0, 0.0165]]
    body = _probe(client, single, pts)
    assert body["inside_winding"] == [True, False, False, False, False, False]
    assert body["reduced_accuracy"] == [False, True, True, False, True, False]
    # Inside the winding there is no number to misread; flagged points keep theirs.
    assert body["B_T"][0] is None and body["B_mag_T"][0] is None and body["per_coil_T"]["c1"][0] is None
    assert all(v is not None for v in body["B_T"][1:] + body["B_mag_T"][1:] + body["per_coil_T"]["c1"][1:])


def test_slice_has_no_numbers_inside_the_winding(client, single):
    header, arrays = _slice(client, single, xz_plane(0.1, 96))
    inside = (arrays["mask"] & 1).astype(bool)
    assert inside.any()
    assert np.isnan(arrays["B_mag_T"][inside]).all() and np.isnan(arrays["B_T"][inside]).all()
    assert np.isfinite(arrays["B_mag_T"][~inside]).all() and np.isfinite(arrays["B_T"][~inside]).all()
    assert np.isfinite([header["stats"]["B_mag_min_T"], header["stats"]["B_mag_max_T"]]).all()


def test_probe_limits(client, single):
    assert client.post("/api/probe", json={"scene": single, "points_m": []}).status_code == 422
    assert client.post("/api/probe", json={"scene": single, "points_m": [[0, 0, 0]] * 1001}).status_code == 422
    assert client.post("/api/probe", json={"scene": single, "points_m": [[0, 0, None]]}).status_code == 422


def test_slice_frame_contents(client, single):
    header, arrays = _slice(client, single, xz_plane(0.1, 64))
    assert header["kind"] == "slice" and header["units"] == "T"
    assert header["shape"] == [64, 64] and header["active_coil_ids"] == ["c1"]
    assert header["plane"] == xz_plane(0.1, 64)
    assert arrays["B_T"].shape == (64, 64, 3) and arrays["B_T"].dtype == np.float32
    assert arrays["B_mag_T"].shape == (64, 64) and arrays["mask"].dtype == np.uint8
    np.testing.assert_allclose(arrays["B_mag_T"], np.linalg.norm(arrays["B_T"].astype(float), axis=-1), rtol=1e-6)

    # Sample values equal the float64 probe at the cell centres (float32 transport).
    step = 0.2 / 64
    cells = [(40, 10), (5, 60), (32, 32)]
    pts = [[-0.1 + (i + 0.5) * step, 0.0, -0.1 + (j + 0.5) * step] for j, i in cells]
    exact = np.array(_probe(client, single, pts)["B_T"])
    got = np.array([arrays["B_T"][j, i] for j, i in cells])
    np.testing.assert_allclose(got, exact, rtol=1e-6, atol=1e-12)


def test_slice_masks_the_winding_instead_of_showing_zero(client, single):
    """M3 acceptance: the winding section is 'no data' (mask bit 0), with a flagged rim (bit 1)."""
    header, arrays = _slice(client, single, xz_plane(0.08, 96))
    mask = arrays["mask"]
    inside, reduced = (mask & 1).astype(bool), (mask & 2).astype(bool)
    assert not (inside & reduced).any() and mask.max() <= 2
    step = 0.16 / 96
    x = -0.08 + (np.arange(96) + 0.5) * step
    xx, zz = np.meshgrid(x, x)
    np.testing.assert_array_equal(inside, (np.abs(xx) >= 0.03) & (np.abs(xx) <= 0.05) & (np.abs(zz) <= 0.015))
    assert reduced.any()
    stats = header["stats"]
    assert stats["n_inside_winding"] == int(inside.sum()) > 0
    assert stats["n_reduced_accuracy"] == int(reduced.sum())
    assert stats["n_valid"] == 96 * 96 - stats["n_inside_winding"]
    valid = arrays["B_mag_T"][~inside]
    assert stats["B_mag_min_T"] == pytest.approx(valid.min(), rel=1e-6)
    assert stats["B_mag_max_T"] == pytest.approx(valid.max(), rel=1e-6)


def test_current_edit_reuses_the_cached_basis(client, single):
    plane = xz_plane(0.1, 48)
    first, a1 = _slice(client, single, plane)
    assert (first["compute"]["basis_hits"], first["compute"]["basis_misses"]) == (0, 1)

    edited = copy.deepcopy(single)
    edited["coils"][0]["drive"].update(current_A=-1.5, polarity=-1)
    edited["coils"][0]["geometry"]["turns"] = 100
    second, a2 = _slice(client, edited, plane)
    assert (second["compute"]["basis_hits"], second["compute"]["basis_misses"]) == (1, 0)
    np.testing.assert_allclose(a2["B_T"], a1["B_T"] * (100 * 1.5 / 600), rtol=1e-5, atol=1e-12)
    np.testing.assert_array_equal(a2["mask"], a1["mask"])

    moved = copy.deepcopy(single)
    moved["coils"][0]["geometry"]["position_m"] = [0, 0, 0.001]
    third, _ = _slice(client, moved, plane)
    assert (third["compute"]["basis_hits"], third["compute"]["basis_misses"]) == (0, 1)


def test_cached_six_coil_slice_current_edit_is_fast(client, cube):
    """M2 exit criterion: a current edit on a cached six-coil 128^2 slice takes < 20 ms server-side."""
    plane = xz_plane(0.12, 128)
    _slice(client, cube, plane)
    cube["coils"][2]["drive"]["current_A"] = 1.0
    header, _ = _slice(client, cube, plane)
    assert header["compute"]["basis_misses"] == 0 and header["compute"]["basis_hits"] == 6
    assert header["compute"]["elapsed_ms"] < 20


def test_slice_of_selected_coils(client, cube):
    plane = xz_plane(0.12, 24)
    _, combined = _slice(client, cube, plane)
    parts = [_slice(client, cube, plane, [c["id"]]) for c in cube["coils"]]
    assert [h["active_coil_ids"] for h, _ in parts] == [[c["id"]] for c in cube["coils"]]
    total = sum(a["B_T"].astype(float) for _, a in parts)
    valid = (combined["mask"] & 1) == 0
    np.testing.assert_allclose(total[valid], combined["B_T"][valid], rtol=1e-4, atol=1e-9)
    # The mask of a per-coil view covers that coil only.
    assert sum(int((a["mask"] & 1).sum()) for _, a in parts) == int((combined["mask"] & 1).sum())

    r = client.post("/api/compute/slice", json={"scene": cube, "plane": plane, "coil_ids": ["c1", "zz"]})
    assert r.status_code == 422 and "zz" in r.json()["detail"]


@pytest.mark.parametrize("change", [
    {"u": [1, 0, 0], "v": [1, 0, 1]},
    {"u": [0, 0, 0]},
    {"half_extent_u_m": 0},
    {"resolution_u": 1},
    {"resolution_v": 513},
])
def test_invalid_planes_are_rejected(client, single, change):
    r = client.post("/api/compute/slice", json={"scene": single, "plane": {**xz_plane(), **change}})
    assert r.status_code == 422


def test_arrows_on_a_plane_are_the_slice_samples_with_their_positions(client, single):
    plane = xz_plane(0.08, 16)
    header, arrays = _arrows(client, single, plane=plane)
    assert header["kind"] == "arrows" and header["units"] == "T"
    assert header["plane"] == plane and header["box"] is None
    assert header["shape"] == [16, 16] and header["spacing_m"] == pytest.approx(0.01)
    assert header["active_coil_ids"] == ["c1"]
    assert arrays["points_m"].shape == (256, 3) and arrays["points_m"].dtype == np.float32
    assert arrays["B_T"].shape == (256, 3) and arrays["B_mag_T"].shape == (256,)
    assert arrays["mask"].shape == (256,) and arrays["mask"].dtype == np.uint8

    slice_header, slice_arrays = _slice(client, single, plane)
    np.testing.assert_array_equal(arrays["B_T"], slice_arrays["B_T"].reshape(-1, 3))
    np.testing.assert_array_equal(arrays["mask"], slice_arrays["mask"].reshape(-1))
    assert header["stats"] == slice_header["stats"]

    # Row 0 is the lowest v (z), column 0 the lowest u (x); x runs fastest.
    np.testing.assert_allclose(arrays["points_m"][0], [-0.075, 0, -0.075], atol=1e-7)
    np.testing.assert_allclose(arrays["points_m"][1], [-0.065, 0, -0.075], atol=1e-7)
    np.testing.assert_allclose(arrays["points_m"][16], [-0.075, 0, -0.065], atol=1e-7)


def test_arrows_in_a_box_match_the_probe_at_their_own_points(client, single):
    region = box(0.05, (4, 3, 5))
    header, arrays = _arrows(client, single, box=region)
    assert header["box"] == region and header["plane"] is None
    assert header["shape"] == [5, 3, 4] and header["spacing_m"] == pytest.approx(0.02)
    assert arrays["points_m"].shape == (60, 3)
    np.testing.assert_allclose(arrays["points_m"][0], [-0.0375, -0.1 / 3, -0.04], atol=1e-7)
    np.testing.assert_allclose(arrays["points_m"][1] - arrays["points_m"][0], [0.025, 0, 0], atol=1e-7)

    valid = (arrays["mask"] & 1) == 0
    assert valid.any()
    exact = _probe(client, single, arrays["points_m"][valid].astype(float).tolist())
    np.testing.assert_allclose(arrays["B_T"][valid], np.array(exact["B_T"], dtype=float), rtol=2e-4, atol=1e-9)
    np.testing.assert_allclose(arrays["B_mag_T"][valid], np.linalg.norm(arrays["B_T"][valid].astype(float), axis=1),
                               rtol=1e-6)


def test_arrows_have_no_vector_inside_the_winding_and_flag_the_rim(client, single):
    """No arrow can be drawn in the copper: those samples carry NaN and mask bit 0."""
    header, arrays = _arrows(client, single, box=box(0.06, (40, 40, 9)))
    mask = arrays["mask"]
    inside, reduced = (mask & 1).astype(bool), (mask & 2).astype(bool)
    x, y, z = arrays["points_m"].astype(float).T
    rho = np.hypot(x, y)
    # Compared away from the winding surface, where float32 positions could round across it.
    clear = (np.abs(rho - 0.03) > 1e-6) & (np.abs(rho - 0.05) > 1e-6) & (np.abs(np.abs(z) - 0.015) > 1e-6)
    expected = (rho >= 0.03) & (rho <= 0.05) & (np.abs(z) <= 0.015)
    np.testing.assert_array_equal(inside[clear], expected[clear])
    assert inside.any() and reduced.any() and not (inside & reduced).any() and mask.max() <= 2
    assert np.isnan(arrays["B_T"][inside]).all() and np.isnan(arrays["B_mag_T"][inside]).all()
    assert np.isfinite(arrays["B_T"][~inside]).all() and np.isfinite(arrays["points_m"]).all()
    stats = header["stats"]
    assert stats["n_inside_winding"] == int(inside.sum())
    assert stats["n_reduced_accuracy"] == int(reduced.sum())
    assert stats["n_valid"] == mask.size - int(inside.sum())
    assert stats["B_mag_max_T"] == pytest.approx(float(arrays["B_mag_T"][~inside].max()), rel=1e-6)


def test_arrows_reuse_the_cached_basis_and_follow_coil_selection(client, cube):
    region = box(0.05, (6, 6, 6))
    first, a1 = _arrows(client, cube, box=region)
    assert (first["compute"]["basis_hits"], first["compute"]["basis_misses"]) == (0, 6)

    edited = copy.deepcopy(cube)
    for coil in edited["coils"]:
        coil["drive"]["current_A"] *= 0.5
    second, a2 = _arrows(client, edited, box=region)
    assert (second["compute"]["basis_hits"], second["compute"]["basis_misses"]) == (6, 0)
    np.testing.assert_allclose(a2["B_T"], a1["B_T"] * 0.5, rtol=1e-5, atol=1e-12)

    only, a3 = _arrows(client, cube, box=region, coil_ids=["c2"])
    assert only["active_coil_ids"] == ["c2"] and only["compute"]["basis_misses"] == 0
    exact = _probe(client, cube, a3["points_m"].astype(float).tolist())["per_coil_T"]["c2"]
    np.testing.assert_allclose(a3["B_T"], np.array(exact, dtype=float), rtol=2e-4, atol=1e-9)

    r = client.post("/api/compute/arrows", json={"scene": cube, "box": region, "coil_ids": ["zz"]})
    assert r.status_code == 422 and "zz" in r.json()["detail"]


def test_arrows_without_active_sources_are_zero_not_missing(client, single):
    single["coils"][0]["drive"]["enabled"] = False
    header, arrays = _arrows(client, single, box=box())
    assert header["active_coil_ids"] == [] and not arrays["B_T"].any() and not arrays["mask"].any()
    assert header["stats"]["B_mag_max_T"] == 0


@pytest.mark.parametrize("body", [
    {},
    {"plane": xz_plane(0.1, 8), "box": box()},
    {"plane": xz_plane(0.1, 256)},
    {"box": box(0.05, (33, 32, 32))},
    {"box": box(0.05, (65, 2, 2))},
    {"box": box(0.05, (0, 2, 2))},
    {"box": {"lower_m": [0, 0, 0], "upper_m": [0.1, 0.1, 0], "counts": [2, 2, 2]}},
    {"box": {"lower_m": [0, 0, 0], "upper_m": [0.1, 0.1, 0.1], "counts": [2, 2]}},
])
def test_invalid_arrow_grids_are_rejected(client, single, body):
    r = client.post("/api/compute/arrows", json={"scene": single, **body})
    assert r.status_code == 422


def test_on_axis_profile_overlays_engine_and_closed_form(client, single):
    """M3 acceptance: engine and closed-form curves coincide; deviation < 1e-4."""
    r = client.post("/api/profile/on-axis", json={"scene": single, "coil_id": "c1"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["closed_form"].startswith("thick coil") and body["accuracy_target"] == 1e-4
    assert body["max_rel_deviation"] < 1e-6
    assert len(body["s_m"]) == len(body["B_axial_T"]) == len(body["B_axial_closed_form_T"]) == 201
    assert body["s_m"][0] == pytest.approx(-0.2) and body["s_m"][100] == 0
    assert body["B_axial_T"][100] == pytest.approx(B_CENTRE, abs=5e-8)
    np.testing.assert_allclose(body["B_axial_T"], body["B_axial_closed_form_T"], rtol=1e-5)

    r = client.post("/api/profile/on-axis", json={"scene": single, "coil_id": "c1", "half_length_m": 0.05,
                                                  "samples": 11})
    assert r.json()["s_m"][-1] == pytest.approx(0.05) and len(r.json()["s_m"]) == 11
    assert client.post("/api/profile/on-axis", json={"scene": single, "coil_id": "nope"}).status_code == 422


def test_server_keeps_no_scene_state(client, single, cube):
    """Requests are self-contained: interleaving scenes does not change results."""
    a = _probe(client, single, [[0, 0, 0.01]])
    _probe(client, cube, [[0, 0, 0.01]])
    assert _probe(client, single, [[0, 0, 0.01]]) == a
