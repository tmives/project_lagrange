"""The ball: scene target, forces in the probe, force arrows, and the Stage 1 exit check over HTTP."""

import copy

import numpy as np
import pytest
from conftest import box, xz_plane
from scipy.constants import mu_0

from fluxlab_api.encoding import MEDIA_TYPE, decode_frame
from fluxlab_engine.reference import analytic as ref

BALL = {"name": "Ball", "position_m": [0, 0, 0], "diameter_m": 0.0127, "remanence_T": 1.3, "density_kg_m3": 7500.0,
        "moment_A_m2": None, "mass_kg": None, "moment_direction": None}
VOLUME = np.pi * 0.0127**3 / 6
MOMENT = 1.3 * VOLUME / mu_0
WEIGHT = 7500.0 * VOLUME * 9.80665


@pytest.fixture()
def lift(client) -> dict:
    return client.get("/api/presets/coil-above-ball").json()


def _probe(client, scene, points):
    r = client.post("/api/probe", json={"scene": scene, "points_m": points})
    assert r.status_code == 200, r.text
    return r.json()


def _force_arrows(client, scene, plane=None, box=None, quantity="net", coil_ids=None):
    body = {"scene": scene, "plane": plane, "box": box, "quantity": quantity, "coil_ids": coil_ids}
    r = client.post("/api/compute/force-arrows", json=body)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == MEDIA_TYPE
    return decode_frame(r.content)


def _balance_current(scene) -> float:
    """Closed form: weight = |m| N I |d b_z/dz| on the axis of a thick coil."""
    g = scene["coils"][0]["geometry"]
    z = g["position_m"][2] - scene["target"]["position_m"][2]
    per_ampere = ref.thick_coil_on_axis_dBz_dz(z, g["inner_radius_m"], g["outer_radius_m"], g["length_m"],
                                               g["turns"], 1.0)
    return WEIGHT / (MOMENT * abs(per_ampere))


def test_preset_has_one_coil_above_the_default_ball(client, lift):
    assert lift["target"] == BALL
    assert lift["coils"][0]["geometry"]["position_m"] == pytest.approx([0, 0, 0.0708])
    assert lift["coils"][0]["drive"]["current_A"] == 3.0
    for other in ("single", "six-coil-cube"):
        assert client.get(f"/api/presets/{other}").json()["target"] is None


def test_exit_check_zero_net_force_at_the_closed_form_current(client, lift):
    """Stage 1 exit check: one coil above the ball carries its weight at 5.67 A."""
    current = _balance_current(lift)
    assert f"{current:.2f}" == "5.67"

    lift["coils"][0]["drive"]["current_A"] = current
    force = _probe(client, lift, [[0, 0, 0]])["target"]
    net = np.array(force["net_force_N"][0])
    assert np.linalg.norm(net) < 1e-6 * WEIGHT
    assert force["force_N"][0][2] == pytest.approx(WEIGHT, rel=1e-6)
    assert force["torque_N_m"][0] == pytest.approx([0, 0, 0], abs=1e-15)
    assert force["per_coil_force_N"] == {"c1": force["force_N"]}

    # At the preset's 3 A the ball falls; a little above the balance current it rises.
    lift["coils"][0]["drive"]["current_A"] = 3.0
    assert _probe(client, lift, [[0, 0, 0]])["target"]["net_force_N"][0][2] == pytest.approx(
        -(1 - 3.0 / current) * WEIGHT, rel=1e-6)
    lift["coils"][0]["drive"]["current_A"] = 6.0
    assert _probe(client, lift, [[0, 0, 0]])["target"]["net_force_N"][0][2] > 0


def test_probe_reports_the_properties_of_the_ball(client, lift):
    properties = _probe(client, lift, [[0, 0, 0]])["target"]["properties"]
    assert properties["radius_m"] == 0.00635
    assert properties["moment_A_m2"] == pytest.approx(MOMENT, rel=1e-12)
    assert properties["mass_kg"] == pytest.approx(7500.0 * VOLUME, rel=1e-12)
    assert properties["weight_N"] == pytest.approx([0, 0, -WEIGHT], rel=1e-12)
    assert properties["weight_mag_N"] == pytest.approx(78.9e-3, abs=5e-5)
    assert properties["lift_gradient_T_per_m"] == pytest.approx(0.0711, abs=5e-5)
    assert properties["orientation"] == "free"

    lift["target"].update(moment_A_m2=1.0, mass_kg=0.01, moment_direction=[0, 0, -1])
    properties = _probe(client, lift, [[0, 0, 0]])["target"]["properties"]
    assert properties["moment_A_m2"] == 1.0 and properties["mass_kg"] == 0.01
    assert properties["lift_gradient_T_per_m"] == pytest.approx(0.0980665, rel=1e-12)
    assert properties["orientation"] == "fixed"


def test_probe_gradient_is_symmetric_trace_free_and_matches_the_closed_form(client, single):
    points = [[0, 0, 0.04], [0.01, 0.005, 0.06], [0, 0, 0]]
    body = _probe(client, single, points)
    assert body["target"] is None
    for g in (np.array(row) for row in body["grad_B_T_per_m"]):
        assert g.shape == (3, 3)
        np.testing.assert_allclose(g, g.T, atol=1e-14)
        assert abs(np.trace(g)) < 1e-14
    geometry = single["coils"][0]["geometry"]
    expected = ref.thick_coil_on_axis_dBz_dz(0.04, geometry["inner_radius_m"], geometry["outer_radius_m"],
                                             geometry["length_m"], geometry["turns"], 3.0)
    assert body["grad_B_T_per_m"][0][2][2] == pytest.approx(expected, rel=1e-6)
    assert body["grad_B_T_per_m"][0][0][0] == pytest.approx(-expected / 2, rel=1e-6)
    np.testing.assert_allclose(body["grad_B_T_per_m"][2], 0, atol=1e-12)  # centre of a symmetric coil


def test_no_gradient_inside_a_winding_and_no_force_where_the_ball_would_touch_one(client, single):
    single["target"] = copy.deepcopy(BALL)
    points = [[0.04, 0, 0], [0.0245, 0, 0], [0.02, 0, 0], [0, 0, 0.04]]
    body = _probe(client, single, points)
    assert body["inside_winding"] == [True, False, False, False]
    assert body["grad_B_T_per_m"][0] is None and body["grad_B_T_per_m"][1] is not None
    force = body["target"]
    assert force["touches_winding"] == [True, True, False, False]
    for key in ("force_N", "net_force_N", "torque_N_m", "moment_A_m2"):
        assert force[key][0] is None and force[key][1] is None
        assert force[key][2] is not None and force[key][3] is not None
    assert force["per_coil_force_N"]["c1"][:2] == [None, None]


def test_a_free_ball_at_a_field_null_has_no_force_value(client):
    scene = client.get("/api/presets/anti-helmholtz").json()
    scene["target"] = copy.deepcopy(BALL)
    force = _probe(client, scene, [[0, 0, 0], [0, 0, 0.01]])["target"]
    assert force["orientation_undefined"] == [True, False]
    assert force["force_N"][0] is None and force["net_force_N"][0] is None and force["moment_A_m2"][0] is None
    assert force["torque_N_m"][0] == [0, 0, 0]
    assert force["force_N"][1] is not None

    scene["target"]["moment_direction"] = [0, 0, 1]
    fixed = _probe(client, scene, [[0, 0, 0]])["target"]
    assert fixed["orientation_undefined"] == [False]
    g = _probe(client, scene, [[0, 0, 0]])["grad_B_T_per_m"][0]
    assert fixed["force_N"][0][2] == pytest.approx(MOMENT * g[2][2], rel=1e-12)


def test_per_coil_forces_add_up(client, cube):
    cube["target"] = {**BALL, "position_m": [0.01, 0.02, -0.015]}
    force = _probe(client, cube, [[0.01, 0.02, -0.015]])["target"]
    total = np.sum([force["per_coil_force_N"][c["id"]][0] for c in cube["coils"]], axis=0)
    np.testing.assert_allclose(total, force["force_N"][0], rtol=1e-10, atol=1e-12)
    np.testing.assert_allclose(np.array(force["net_force_N"][0]) - force["force_N"][0], [0, 0, -WEIGHT], rtol=1e-9,
                               atol=1e-12)


def test_validate_and_drive_mode_keep_the_ball(client, cube):
    cube["target"] = {**BALL, "moment_direction": [0, 3, 4]}
    out = client.post("/api/scene/validate", json=cube).json()
    assert out["target"] == {**BALL, "moment_direction": [0, 0.6, 0.8]}
    driven = client.post("/api/scene/drive-mode", json={"scene": cube, "mode": "uniform_z"}).json()
    assert driven["target"] == out["target"]

    cube["target"]["moment_direction"] = [0, 0, 0]
    r = client.post("/api/scene/validate", json=cube)
    assert r.status_code == 422 and "direction" in r.json()["detail"]


def test_force_arrows_on_a_plane(client, lift):
    header, arrays = _force_arrows(client, lift, plane=xz_plane(0.05, 8))
    assert header["kind"] == "force_arrows" and header["units"] == "N" and header["quantity"] == "net"
    assert header["shape"] == [8, 8] and header["box"] is None
    assert header["active_coil_ids"] == ["c1"]
    assert header["target"]["weight_mag_N"] == pytest.approx(WEIGHT, rel=1e-12)
    assert arrays["points_m"].shape == (64, 3) and arrays["F_N"].shape == (64, 3)
    assert arrays["F_mag_N"].shape == (64,) and arrays["mask"].shape == (64,)

    # The same numbers as the probe gives with the ball centred at each sample.
    points = arrays["points_m"].astype(float).tolist()
    probed = _probe(client, lift, points)["target"]["net_force_N"]
    valid = arrays["mask"] & 5 == 0
    assert valid.sum() == header["stats"]["n_valid"] > 0
    expected = np.array([row for row, ok in zip(probed, valid, strict=True) if ok])
    np.testing.assert_allclose(arrays["F_N"][valid], expected, rtol=2e-3, atol=2e-6)  # float32 sample positions
    np.testing.assert_allclose(arrays["F_mag_N"][valid], np.linalg.norm(arrays["F_N"][valid], axis=1), rtol=1e-6)
    assert header["stats"]["F_mag_max_N"] == pytest.approx(float(arrays["F_mag_N"][valid].max()), rel=1e-6)

    magnetic, m_arrays = _force_arrows(client, lift, plane=xz_plane(0.05, 8), quantity="magnetic")
    assert magnetic["quantity"] == "magnetic"
    np.testing.assert_allclose((arrays["F_N"] - m_arrays["F_N"])[valid], [[0, 0, -WEIGHT]] * int(valid.sum()),
                               rtol=1e-4, atol=1e-7)


def test_force_arrows_mark_samples_without_a_value(client, single):
    single["target"] = copy.deepcopy(BALL)
    header, arrays = _force_arrows(client, single, plane=xz_plane(0.06, 24))
    touching = arrays["mask"] & 1 == 1
    assert 0 < header["stats"]["n_touching_winding"] == touching.sum()
    assert np.isnan(arrays["F_N"][touching]).all() and np.isnan(arrays["F_mag_N"][touching]).all()
    assert np.isfinite(arrays["F_N"][~touching]).all()
    # The ball has a radius: more samples are excluded than lie inside the copper.
    r = client.post("/api/compute/arrows", json={"scene": single, "plane": xz_plane(0.06, 24)})
    assert header["stats"]["n_touching_winding"] > decode_frame(r.content)[0]["stats"]["n_inside_winding"]

    null = client.get("/api/presets/anti-helmholtz").json()
    null["target"] = copy.deepcopy(BALL)
    header, arrays = _force_arrows(client, null, box=box(0.02, (3, 3, 3)))
    assert header["plane"] is None and header["shape"] == [3, 3, 3]
    assert header["stats"]["n_orientation_undefined"] == 1
    centre = int(np.argmin(np.linalg.norm(arrays["points_m"], axis=1)))
    assert arrays["mask"][centre] == 4 and np.isnan(arrays["F_N"][centre]).all()


def test_force_arrows_reuse_the_basis_when_only_the_drive_or_the_ball_changes(client, lift):
    first, _ = _force_arrows(client, lift, box=box(0.03, (4, 4, 4)))
    assert (first["compute"]["basis_hits"], first["compute"]["basis_misses"]) == (0, 1)

    lift["coils"][0]["drive"]["current_A"] = 5.0
    lift["target"].update(remanence_T=1.2, mass_kg=0.009)
    again, arrays = _force_arrows(client, lift, box=box(0.03, (4, 4, 4)))
    assert (again["compute"]["basis_hits"], again["compute"]["basis_misses"]) == (1, 0)
    assert np.isfinite(arrays["F_N"]).all()

    # Field arrows on the same lattice are served by the same entry.
    r = client.post("/api/compute/arrows", json={"scene": lift, "box": box(0.03, (4, 4, 4))})
    compute = decode_frame(r.content)[0]["compute"]
    assert (compute["basis_hits"], compute["basis_misses"]) == (1, 0)


def test_force_arrows_per_coil_view_and_errors(client, cube):
    r = client.post("/api/compute/force-arrows", json={"scene": cube, "box": box()})
    assert r.status_code == 422 and "no ball" in r.json()["detail"]

    cube["target"] = copy.deepcopy(BALL)
    header, _ = _force_arrows(client, cube, box=box(0.02, (2, 2, 2)), coil_ids=["c5"])
    assert header["active_coil_ids"] == ["c5"]

    for body in ({"scene": cube}, {"scene": cube, "plane": xz_plane(), "box": box()},
                 {"scene": cube, "box": box(), "quantity": "sideways"},
                 {"scene": cube, "box": box(counts=(64, 64, 64))}):
        assert client.post("/api/compute/force-arrows", json=body).status_code == 422
    r = client.post("/api/compute/force-arrows", json={"scene": cube, "box": box(), "coil_ids": ["nope"]})
    assert r.status_code == 422 and "unknown coil" in r.json()["detail"]


def test_no_active_coils_leaves_the_weight(client, lift):
    lift["coils"][0]["drive"]["enabled"] = False
    force = _probe(client, lift, [[0, 0, 0]])["target"]
    assert force["force_N"][0] == [0, 0, 0] and force["orientation_undefined"] == [False]
    assert force["net_force_N"][0] == pytest.approx([0, 0, -WEIGHT], rel=1e-12)
    header, arrays = _force_arrows(client, lift, box=box(0.02, (2, 2, 2)))
    assert header["active_coil_ids"] == []
    np.testing.assert_allclose(arrays["F_N"], [[0, 0, -WEIGHT]] * 8, rtol=1e-6)
