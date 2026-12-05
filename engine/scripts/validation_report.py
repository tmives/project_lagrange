"""Write the validation report: docs/validation/report.md and its plots.

The numbers are measured when the script runs; nothing in the report is typed
in by hand. The pass/fail gates themselves live in engine/tests/gates and run
in CI; this report shows the margins behind them and the timings.

    uv run python engine/scripts/validation_report.py
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import math
import os
import platform
import time
from pathlib import Path

import magpylib as magpy
import numpy as np
from scipy.constants import mu_0

import fluxlab_engine
from fluxlab_engine import (
    AdaptiveDiscretization,
    BasisCache,
    CircularCoil,
    Discretization,
    HoldLimits,
    LayoutSpace,
    LineEnd,
    MagneticSphere,
    PlaneGrid,
    Pose,
    SearchSettings,
    TableCache,
    TabulatedField,
    TraceSettings,
    Winding,
    WindingRule,
    Workspace,
    bore_seeds,
    default_trace_bounds,
    evaluate,
    field_B,
    field_gradient,
    field_hessian,
    hold_map,
    hold_solve,
    keepout_clearance,
    on_axis_profile,
    optimise_layout,
    probe,
    quick_hold,
    reduced_accuracy,
    region_grid,
    region_slice,
    rewind,
    section_inductance,
    target_force,
    trace_field_lines,
    validity,
    winding_clearance,
    winding_copper,
    winding_gap,
    winding_heat,
    winding_report,
    winding_resistance,
)
from fluxlab_engine import presets as P
from fluxlab_engine.analysis.optimise import Objective
from fluxlab_engine.analysis.quickhold import FEASIBLE
from fluxlab_engine.assumptions import ACCURACY_TARGET, FIELD_LINE_ACCURACY_TARGET, reduced_accuracy_fraction
from fluxlab_engine.reference import analytic as ref

OUT = Path(__file__).resolve().parents[2] / "docs" / "validation"

R1, R2, L, N, I = 0.030, 0.050, 0.030, 200, 3.0
BENCH = CircularCoil.from_diameters("bench", (0, 0, 0), (0, 0, 1), 2 * R1, 2 * R2, L, N, I)
LOOP = CircularCoil.filament("loop", (0, 0, 0), (0, 0, 1), 0.05, N, I)
CONVERGED = AdaptiveDiscretization(tolerance=1e-12, max_order=256)

SHAPES = {
    "Bench coil 60/100 × 30": (0.030, 0.050, 0.030),
    "Pancake 20/100 × 5": (0.010, 0.050, 0.005),
    "Long thin solenoid 40/44 × 100": (0.020, 0.022, 0.100),
    "Solid block 10/100 × 100": (0.005, 0.050, 0.100),
    "Thin ring 90/100 × 5": (0.045, 0.050, 0.005),
}

# Windings with one dimension of zero size, which the field table handles as sheets.
SHEET_SHAPES = {
    "Single-layer solenoid 80/80 × 60": (0.040, 0.040, 0.060),
    "Flat spiral 20/100 × 0": (0.010, 0.050, 0.0),
}

LINE_COUNT = 48
LINE_CASES = [
    ("Single coil", "single", None),
    ("Opposing pair", "opposing-pair", None),
    ("Helmholtz pair", "helmholtz", None),
    ("Anti-Helmholtz pair", "anti-helmholtz", None),
    ("Six-coil cube, gradient", "six-coil-cube", "gradient"),
    ("Six-coil cube, uniform_x", "six-coil-cube", "uniform_x"),
]
# Ten times finer than the default in every step limit: the yardstick for the tracer's own error.
FINE_TRACE = TraceSettings(turn=math.radians(0.3), max_step=1 / 400, min_step=1 / 40000)


def axis_points(z):
    return np.column_stack([np.zeros_like(z), np.zeros_like(z), z])


def rel_err(b, b_ref):
    return np.linalg.norm(b - b_ref, axis=1) / np.linalg.norm(b_ref, axis=1)


def near_winding_sample(coil, n, seed):
    """Random points within 1.5 winding sizes of the copper, clearance > 2 % of the larger winding dimension."""
    size = max(coil.outer_radius - coil.inner_radius, coil.length)
    rng = np.random.default_rng(seed)
    ext, zext = coil.outer_radius + 1.5 * size, coil.length / 2 + 1.5 * size
    pts = np.column_stack([rng.uniform(-ext, ext, n), rng.uniform(-ext, ext, n), rng.uniform(-zext, zext, n)])
    c = winding_clearance(coil, pts) / size
    return pts[c > 0.02]


def best_of(fn, repeat=3):
    best = np.inf
    for _ in range(repeat):
        t = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - t)
    return best


def accuracy_rows():
    rows = []
    z = np.linspace(-0.25, 0.25, 2001)

    b = field_B([LOOP], axis_points(z))[:, 2]
    exact = ref.loop_on_axis_Bz(z, 0.05, N * I)
    rows.append(("G1", "Filament loop on axis vs closed form (2001 points, ±5 R)", np.max(np.abs(b - exact) / exact)))

    rng = np.random.default_rng(0)
    pts = rng.uniform(-0.15, 0.15, size=(20000, 3))
    pts = pts[winding_clearance(LOOP, pts) > 5e-5]
    rows.append(("G2", f"Filament loop off axis vs independent SciPy elliptic-integral formula ({len(pts)} points)",
                 rel_err(field_B([LOOP], pts), ref.loop_B_cartesian(pts, 0.05, N * I)).max()))

    directions = rng.normal(size=(2000, 3))
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    moment = np.array([0.0, 0.0, N * I * np.pi * 0.05**2])
    for radii in (20, 200):
        far = directions * radii * 0.05
        rows.append(("G3", f"Filament loop at {radii} R vs point dipole of the same moment (2000 directions)",
                     rel_err(field_B([LOOP], far), ref.dipole_B(far, moment)).max()))

    thick = ref.thick_coil_on_axis_Bz(z, R1, R2, L, N, I)
    bt = field_B([BENCH], axis_points(z))[:, 2]
    rows.append(("G4", "Bench coil on axis vs closed form for uniform current density (2001 points)",
                 np.max(np.abs(bt - thick)) / np.max(thick)))
    return rows, z, b, exact, bt, thick


def shape_rows():
    rows = []
    for name, (r1, r2, length) in SHAPES.items():
        coil = CircularCoil("c", Pose.identity(), r1, r2, length, 100, 1.0)
        pts = near_winding_sample(coil, 20000, 42)
        reference = field_B([coil], pts, CONVERGED)
        fixed = rel_err(field_B([coil], pts, Discretization(4, 4)), reference).max()
        err = rel_err(field_B([coil], pts), reference)
        flagged = reduced_accuracy(coil, pts)
        rows.append((name, fixed, err[~flagged].max(), err[flagged].max(), flagged.mean()))
    return rows


def independent_solenoid():
    length, turns, radius = 0.08, 400, 0.05
    sol = CircularCoil("S", Pose.identity(), radius, radius, length, turns, 3.0)
    cylinder = magpy.magnet.Cylinder(polarization=(0, 0, mu_0 * turns * 3.0 / length), dimension=(2 * radius, length))
    pts = near_winding_sample(sol, 20000, 43)
    flagged = reduced_accuracy(sol, pts)
    err = rel_err(field_B([sol], pts), cylinder.getB(pts))
    return err[~flagged].max(), int((~flagged).sum()), err[flagged].max(), int(flagged.sum())


def preset_rows():
    rows = []
    centre = np.zeros((1, 3))
    for preset_id, mode in [("single", None), ("opposing-pair", None), ("helmholtz", None), ("anti-helmholtz", None),
                            ("six-coil-cube", "gradient"), ("six-coil-cube", "uniform_x"),
                            ("six-coil-cube", "uniform_y"), ("six-coil-cube", "uniform_z")]:
        scene = P.build_preset(preset_id, drive_mode=mode)
        b = probe(scene.coils, centre).B[0]
        label = P.PRESETS[preset_id].name + (f", {mode}" if mode else "")
        rows.append((label, sum(c.enabled for c in scene.coils), len(scene.coils), b))
    return rows


def timing_rows():
    rows = []
    # Half-widths are the UI's default (auto-fitted) slice extent for each preset.
    cases = [
        ("Single coil", P.build_preset("single"), 0.08),
        ("Six-coil cube", P.build_preset("six-coil-cube"), 0.19),
    ]
    for label, scene, half in cases:
        grid = PlaneGrid.axis_aligned("xz", 0.0, half, 128)
        points, key = grid.points(), grid.key()
        view = f"{label}, 128 × 128 slice ±{half * 1e3:.0f} mm"
        cold = best_of(lambda s=scene, p=points, k=key: evaluate(s.coils, p, BasisCache(), k), repeat=3)
        cache = BasisCache()
        evaluate(scene.coils, points, cache, key)
        edited = tuple(c.with_drive(current=1.7) for c in scene.coils)
        warm = best_of(lambda e=edited, c=cache, p=points, k=key: evaluate(e, p, c, k), repeat=20)
        mask = best_of(lambda s=scene, p=points: validity(s.coils, p), repeat=5)
        rows.append((f"{view}: geometry changed (basis computed)", cold))
        rows.append((f"{view}: current, polarity or enable changed (cached basis)", warm))
        rows.append((f"{view}: validity masks", mask))
        rows.append((f"{label}: probe, one point with per-coil breakdown",
                     best_of(lambda s=scene: probe(s.coils, np.zeros((1, 3))), repeat=5)))

    cube = P.build_preset("six-coil-cube")
    tight = PlaneGrid.axis_aligned("xz", 0.0, 0.10, 128)
    points, key = tight.points(), tight.key()
    rows.append(("Six-coil cube, 128 × 128 slice ±100 mm (a larger share of samples near copper): geometry changed",
                 best_of(lambda: evaluate(cube.coils, points, BasisCache(), key), repeat=3)))

    direct = field_B(cube.coils, points.reshape(-1, 3))
    cached = evaluate(cube.coils, points, BasisCache(), key).B.reshape(-1, 3)
    mismatch = np.abs(cached - direct).max() / np.abs(direct).max()
    return rows, mismatch


def table_rows():
    """Field table against the quadrature it interpolates, near the copper and out to several coil sizes."""
    rows = []
    for name, (r1, r2, length) in {**SHAPES, **SHEET_SHAPES}.items():
        coil = CircularCoil("c", Pose.identity(), r1, r2, length, 100, 1.0)
        reach = 6 * r2 + length
        far = np.random.default_rng(12).uniform(-reach, reach, (5000, 3))
        pts = np.concatenate([near_winding_sample(coil, 20000, 11), far])
        cache = TableCache()
        sample = TabulatedField([coil], pts.min(axis=0), pts.max(axis=0), cache=cache).sample(pts)
        outside = sample.margin > 0
        trusted = outside & ~sample.reduced_accuracy
        error = rel_err(sample.B[trusted], field_B([coil], pts[trusted]))
        rows.append((name, error.max(), int(trusted.sum()), sample.reduced_accuracy[outside].mean(),
                     cache.nbytes / 1e6))
    return rows


def polyline_deviation(line, yardstick):
    """Largest distance from a vertex of `line` to the polyline `yardstick`."""
    a, b = yardstick[:-1], yardstick[1:]
    ab = b - a
    worst = 0.0
    for chunk in np.array_split(line, max(1, len(line) // 200)):
        ap = chunk[:, None, :] - a[None]
        t = np.clip(np.einsum("ijk,jk->ij", ap, ab) / np.maximum(np.einsum("jk,jk->j", ab, ab), 1e-300), 0, 1)
        worst = max(worst, np.linalg.norm(ap - t[..., None] * ab[None], axis=2).min(axis=1).max())
    return worst


def line_row(label, scene):
    lower, upper = default_trace_bounds(scene)
    seeds = bore_seeds(scene.coils, LINE_COUNT)

    def build(cache):
        return TabulatedField(scene.coils, lower, upper, cache=cache)

    cold = best_of(lambda: build(TableCache()), repeat=2)
    cache = TableCache()
    field = build(cache)
    warm = best_of(lambda: trace_field_lines(build(cache), seeds, lower, upper), repeat=5)
    lines = trace_field_lines(field, seeds, lower, upper)
    fine = trace_field_lines(field, seeds, lower, upper, FINE_TRACE)
    deviation = np.array([polyline_deviation(lines.line(k), fine.line(k)) for k in range(lines.n_lines)])
    worst = int(deviation.argmax())
    cut_off = (lines.ends == LineEnd.LENGTH_LIMIT).any(axis=1)
    return {
        "label": label, "side": float((upper - lower).max()), "lines": lines.n_lines,
        "vertices": len(lines.points), "closed": int(lines.closed.sum()),
        "ends": {end: int((lines.ends == end).sum()) for end in LineEnd},
        "table": cold, "trace": warm, "tables": len(cache), "median": float(np.median(deviation)),
        "worst": float(deviation[worst]), "within": int((deviation < 1e-3).sum()),
        "graze": grazing_clearance(field, lines.line(worst), fine, worst),
        "cut_off": int(cut_off.sum()), "cut_off_worst": float(deviation[cut_off].max()) if cut_off.any() else 0.0,
    }


def line_rows():
    """The UI's default field lines for each preset: what they are, what they cost, how well they are traced."""
    return [line_row(label, P.build_preset(preset_id, drive_mode=mode)) for label, preset_id, mode in LINE_CASES]


def grazing_clearance(field, line, fine, k):
    """Where the finer trace of line `k` ends on a winding and `line` carries on: the clearance of `line` there."""
    margin = field.sample(line).margin
    found = None
    for end, reason in zip(fine.line(k)[[0, -1]], fine.ends[k], strict=True):
        if reason != LineEnd.WINDING:
            continue
        nearest = int(np.linalg.norm(line - end, axis=1).argmin())
        if 0 < nearest < len(line) - 1:
            found = margin[nearest] if found is None else min(found, margin[nearest])
    return found


def gate_helpers():
    """The reference integrals of gates G13 and G14, from the tests, so that the
    report and the gates cannot drift apart."""
    path = Path(__file__).resolve().parents[1] / "tests" / "helpers.py"
    spec = importlib.util.spec_from_file_location("gate_helpers", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def gradient_norm_err(g, g_ref):
    return np.linalg.norm(g - g_ref, axis=(1, 2)) / np.linalg.norm(g_ref, axis=(1, 2))


def gradient_rows():
    """G12: the gradient of B against closed forms, an independent kernel and differences of B."""
    helpers = gate_helpers()
    rows = []
    z = np.linspace(-0.25, 0.25, 2001)

    exact = ref.loop_on_axis_dBz_dz(z, 0.05, N * I)
    g = field_gradient([LOOP], axis_points(z))[:, 2, 2]
    rows.append(("Filament loop on axis, dBz/dz vs closed form (2001 points, ±5 R)",
                 np.max(np.abs(g - exact)) / np.max(np.abs(exact))))

    rng = np.random.default_rng(5)
    rho, zz = rng.uniform(0.001, 0.15, 20000), rng.uniform(-0.15, 0.15, 20000)
    keep = np.hypot(rho - 0.05, zz) > 0.001
    rho, zz = rho[keep], zz[keep]
    pts = np.column_stack([rho, np.zeros_like(rho), zz])
    d_rr, d_rz, d_zr, d_zz = ref.loop_jacobian_cylindrical(rho, zz, 0.05, N * I)
    g = field_gradient([LOOP], pts)
    scale = np.sqrt(d_rr**2 + d_rz**2 + d_zr**2 + d_zz**2)
    worst = max(np.max(np.abs(ours - theirs) / scale) for ours, theirs in (
        (g[:, 0, 0], d_rr), (g[:, 0, 2], d_rz), (g[:, 2, 0], d_zr), (g[:, 2, 2], d_zz)))
    rows.append((f"Filament loop off axis vs independent explicit derivative formulas ({len(pts)} points)", worst))

    exact = ref.thick_coil_on_axis_dBz_dz(z, R1, R2, L, N, I)
    g = field_gradient([BENCH], axis_points(z))[:, 2, 2]
    rows.append(("Bench coil on axis, dBz/dz vs closed form for uniform current density (2001 points)",
                 np.max(np.abs(g - exact)) / np.max(np.abs(exact))))

    tilted = CircularCoil.from_diameters("tilted", (0.01, -0.02, 0.03), (1, 1, 0.5), 2 * R1, 2 * R2, L, N, I)
    pts = rng.uniform(-0.12, 0.12, size=(2000, 3))
    pts = pts[winding_clearance(tilted, pts) > 0.01]
    differences = helpers.numerical_jacobian_4th(lambda p: field_B([tilted], p, CONVERGED), pts, 1e-4)
    rows.append((f"Tilted, offset bench coil vs fourth-order differences of B, both converged ({len(pts)} points)",
                 gradient_norm_err(field_gradient([tilted], pts, CONVERGED), differences).max()))
    g = field_gradient([tilted], pts)
    rows.append(("The same points at default settings vs the same differences",
                 gradient_norm_err(g, differences).max()))
    norm = np.linalg.norm(g, axis=(1, 2))
    rows.append(("Asymmetry |G − Gᵀ| / |G| at those points (curl of B)",
                 np.max(np.abs(g - g.transpose(0, 2, 1)).max(axis=(1, 2)) / norm)))
    rows.append(("Trace |tr G| / |G| at those points (divergence of B)",
                 np.max(np.abs(np.trace(g, axis1=1, axis2=2)) / norm)))
    return rows


def gradient_shape_rows():
    rows = []
    for name, (r1, r2, length) in SHAPES.items():
        coil = CircularCoil("c", Pose.identity(), r1, r2, length, 100, 1.0)
        pts = near_winding_sample(coil, 20000, 42)
        err = gradient_norm_err(field_gradient([coil], pts), field_gradient([coil], pts, CONVERGED))
        flagged = reduced_accuracy(coil, pts)
        rows.append((name, err[~flagged].max(), err[flagged].max()))
    return rows


def force_rows():
    """G13 and G14: force and torque on a dipole and on a sphere."""
    helpers = gate_helpers()
    rows = []
    radius, current, moment_size = 0.05, 40.0, 1.11
    loop = CircularCoil.filament("loop", (0, 0, 0), (0, 0, 1), radius, current=current)

    z = np.linspace(-0.2, 0.2, 401)
    ball = MagneticSphere("b", np.zeros(3), measured_moment=moment_size, moment_direction=np.array([0.0, 0.0, 1.0]))
    force = target_force([loop], ball, axis_points(z)).force[:, 2]
    exact = ref.loop_dipole_axial_force(z, radius, current, moment_size)
    rows.append(("G13", "Dipole on the axis of a loop, moment along the axis, vs closed form (401 points)",
                 np.max(np.abs(force - exact)) / np.max(np.abs(exact))))

    rng = np.random.default_rng(6)
    worst_force = worst_torque = 0.0
    count = 0
    while count < 200:
        position = rng.uniform(-2 * radius, 2 * radius, 3)
        if np.hypot(np.hypot(position[0], position[1]) - radius, position[2]) < 0.3 * radius:
            continue
        count += 1
        direction = rng.normal(size=3)
        fixed = MagneticSphere("b", position, measured_moment=moment_size, moment_direction=direction)
        result = target_force([loop], fixed)
        loop_force, loop_torque = helpers.loop_reaction(radius, current, position, result.moment)
        worst_force = max(worst_force, np.linalg.norm(result.force + loop_force) / np.linalg.norm(result.force))
        total = result.torque + np.cross(position, result.force) + loop_torque
        worst_torque = max(worst_torque, np.linalg.norm(total)
                           / (np.linalg.norm(result.torque) + np.linalg.norm(loop_torque)))
    rows.append(("G13", "Force on a dipole anywhere near a loop vs minus the force of its field on the loop "
                        "(I dl × B around the wire; 200 positions and directions)", worst_force))
    rows.append(("G13", "Torque balance of the same pairs about a common point", worst_torque))

    cases = [((0.0, 0.0, 0.035), (0.0, 0.0, 1.0)), ((0.012, -0.008, 0.03), (0.6, 0.0, 0.8)),
             ((0.066, 0.01, 0.004), (0.0, 1.0, 0.0)), ((0.012, 0.006, -0.004), (1.0, 2.0, -0.5))]
    nodes, weights = helpers.sphere_quadrature(0.00635)
    for label, disc in (("field converged", CONVERGED), ("default settings", None)):
        kwargs = {} if disc is None else {"disc": disc}
        worst_force = worst_torque = 0.0
        for centre, direction in cases:
            sphere = MagneticSphere("b", np.array(centre), moment_direction=np.array(direction))
            point = target_force([BENCH], sphere, **kwargs)
            pts = sphere.position + nodes
            magnetisation = sphere.moment * sphere.moment_direction / sphere.volume
            density = np.einsum("i,nij->nj", magnetisation, field_gradient([BENCH], pts, **kwargs))
            volume_force = (weights[:, None] * density).sum(axis=0)
            torque_density = np.cross(nodes, density) + np.cross(magnetisation, field_B([BENCH], pts, **kwargs))
            volume_torque = (weights[:, None] * torque_density).sum(axis=0)
            worst_force = max(worst_force, np.linalg.norm(volume_force - point.force) / np.linalg.norm(point.force))
            worst_torque = max(worst_torque, np.linalg.norm(volume_torque - point.torque)
                               / (sphere.moment * np.linalg.norm(point.B)))
        rows.append(("G14", f"12.7 mm sphere near the bench coil: volume integral of the force density vs the "
                            f"point dipole at its centre, {label} (4 positions)", worst_force))
        rows.append(("G14", f"The same for the torque, {label}", worst_torque))
    return rows


def lift_check():
    """G15: the single coil above the ball, and what a force map costs."""
    scene = P.coil_above_ball()
    (coil,) = scene.coils
    ball = scene.target
    assert ball is not None
    weight = float(np.linalg.norm(ball.weight()))
    z = float(np.dot(ball.position - coil.pose.position, coil.axis))
    per_ampere = abs(ref.thick_coil_on_axis_dBz_dz(z, coil.inner_radius, coil.outer_radius, coil.length,
                                                    coil.turns, 1.0))
    current = weight / (ball.moment * per_ampere)
    balanced = target_force([coil.with_drive(current=current)], ball)
    preset = target_force(scene.coils, ball)

    grid = PlaneGrid.axis_aligned("xz", 0.0, 0.16, 15)
    cube = P.six_coil_cube()

    def force_map(coils, cache):
        return target_force(coils, ball, grid.points().reshape(-1, 3), cache, grid.key())

    timings = []
    for label, coils in (("Single coil above the ball", scene.coils), ("Six-coil cube", cube.coils)):
        timings.append((f"{label}, force map on a 15 × 15 slice ±160 mm: geometry changed (field and gradient "
                        "basis computed)", best_of(lambda coils=coils: force_map(coils, BasisCache()))))
        cache = BasisCache()
        force_map(coils, cache)
        timings.append((f"{label}, force map on a 15 × 15 slice ±160 mm: current or ball changed (cached basis)",
                        best_of(lambda coils=coils, cache=cache: force_map(coils, cache))))
        timings.append((f"{label}: force on the ball where it is, with per-coil shares",
                        best_of(lambda coils=coils: target_force(coils, ball))))
    return {
        "ball": ball, "weight": weight, "current": current, "gap": abs(z) - coil.length / 2,
        "net": float(np.linalg.norm(balanced.net_force)) / weight,
        "field": float(np.linalg.norm(balanced.B)),
        "gradient": float(abs(balanced.gradient[2, 2])),
        "preset_current": scene.coils[0].current,
        "preset_share": float(preset.force[2]) / weight,
        "timings": timings,
    }


HOLD_GRID = np.linspace(-0.04, 0.04, 5)
HOLD_AXIS = np.arange(-40, 41, 5) * 1e-3
HOLD_MAP = np.linspace(-0.04, 0.04, 17)


def _hold_row(result, weight):
    """What the tables show of one hold result."""
    return {
        "status": result.status + (", a coil at the limit" if result.limit_active else ""),
        "peak": result.max_current,
        "least_peak": result.least_peak_current,
        "power": result.total_power,
        "field": float(np.linalg.norm(result.B)),
        "tau": result.stiffness.time_constant,
        "unstable": result.stiffness.n_unstable,
        "net": float(np.linalg.norm(result.net_force)) / weight,
    }


def hold_check():
    """G16-G19: hold currents on the six-coil cube and under one coil, and what a hold solve costs."""
    cube = P.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    weight = float(np.linalg.norm(ball.weight()))
    limits = HoldLimits()
    cache = BasisCache()

    centre = hold_solve(cube, ball, limits=limits, cache=cache)
    commanded = hold_solve(cube, dataclasses.replace(ball, moment_direction=(0, 0, 1)), limits=limits, cache=cache)
    single_scene = P.coil_above_ball()
    assert single_scene.target is not None
    single = hold_solve(single_scene.coils, single_scene.target, limits=limits)

    # Net force of the solved currents, from `target_force`: not the routine the solver iterates on.
    def applied_net(result, position):
        placed = dataclasses.replace(ball, position=tuple(position))
        return float(np.linalg.norm(target_force(result.drive(cube), placed).net_force)) / weight

    grid, worst_net, worst_trace = [], 0.0, -np.inf
    for x in HOLD_GRID:
        for y in HOLD_GRID:
            for z in HOLD_GRID:
                result = hold_solve(cube, ball, (x, y, z), limits, reserve=False, cache=cache)
                grid.append(((x, y, z), result))
                if result.solved:
                    worst_net = max(worst_net, applied_net(result, (x, y, z)))
                    worst_trace = max(worst_trace, result.stiffness.trace)
    solved = [r for _, r in grid if r.solved]
    feasible = [r for r in solved if r.status == "feasible"]
    over = [(pos, r) for pos, r in grid if r.status == "over_current"]
    powers = np.array([r.total_power for r in solved])
    taus = np.array([r.stiffness.time_constant for r in solved if r.stiffness.time_constant is not None])

    axis = [(z, _hold_row(hold_solve(cube, ball, (0, 0, z), limits, reserve=False, cache=cache), weight))
            for z in HOLD_AXIS]

    peak_map = np.full((HOLD_MAP.size, HOLD_MAP.size), np.nan)
    over_map = np.zeros(peak_map.shape, dtype=bool)
    for k, z in enumerate(HOLD_MAP):
        for j, x in enumerate(HOLD_MAP):
            result = hold_solve(cube, ball, (x, 0, z), limits, reserve=False, cache=cache)
            if result.solved:
                # Where 5 A is not enough, the smallest peak current found that still balances the ball.
                beyond = result.status == "over_current"
                peak_map[k, j] = result.least_peak_current if beyond else result.max_current
                over_map[k, j] = beyond

    # Second derivative of B_z on the axis of a filament loop against its closed form.
    radius, turns, current = 0.05, N, I
    z = np.linspace(-0.12, 0.12, 49)
    hessian = field_hessian([LOOP], axis_points(z))[:, 2, 2, 2]
    exact = 1.5 * mu_0 * turns * current * radius**2 * (4 * z**2 - radius**2) / (radius**2 + z**2) ** 3.5
    hessian_err = float(np.max(np.abs(hessian - exact)) / np.max(np.abs(exact)))

    # The same hold wound with other turn counts, at the same ampere-turn limit.
    by_turns = []
    for n in (50, 200, 800):
        coils = P.six_coil_cube(dataclasses.replace(P.DEFAULT_TEMPLATE, turns=n)).coils
        result = hold_solve(coils, ball, (0.02, 0.01, -0.01), HoldLimits(max_current=1000 / n), reserve=False)
        by_turns.append((n, result.max_current, result.total_power, coils[0]))

    timings = [
        ("Six-coil cube, hold at the centre, free ball, with the 26-direction force reserve",
         best_of(lambda: hold_solve(cube, ball, limits=limits, cache=cache))),
        ("Six-coil cube, hold at the centre, free ball, without the reserve",
         best_of(lambda: hold_solve(cube, ball, limits=limits, reserve=False, cache=cache))),
        ("Six-coil cube, hold at the centre, commanded along Z, with the reserve",
         best_of(lambda: hold_solve(cube, dataclasses.replace(ball, moment_direction=(0, 0, 1)), limits=limits,
                                    cache=cache))),
        ("Six-coil cube, hold at a new position (field, gradient and second-derivative basis computed), "
         "without the reserve",
         best_of(lambda: hold_solve(cube, ball, (0.013, -0.021, 0.017), limits, reserve=False))),
    ]
    return {
        "ball": ball, "weight": weight, "limits": limits, "cube": cube, "copper": winding_copper(cube[0], 5.0),
        "centre": centre, "commanded": commanded, "single": single, "single_coil": single_scene.coils[0],
        "grid_count": len(grid), "solved": len(solved), "feasible": len(feasible),
        "limit_active": sum(r.limit_active for r in feasible), "over": over,
        "worst_net": worst_net, "worst_trace": worst_trace,
        "power": (float(np.min(powers)), float(np.median(powers)), float(np.max(powers))),
        "tau": (float(np.min(taus)), float(np.max(taus))),
        "axis": axis, "peak_map": peak_map, "over_map": over_map,
        "hessian_err": hessian_err, "by_turns": by_turns, "timings": timings,
    }


MAP_LAYOUTS = (("Six-coil cube", "six-coil-cube"), ("Eight coils on the corners", "eight-coil-corners"))
# Half-width s of the positions (-s, s, -s/2) along which the cube's worst case is approached [m].
MAP_EDGE = np.array([30.0, 35.0, 38.0, 39.25, 40.0, 40.5, 41.0, 41.45]) * 1e-3


def map_check():
    """G20, G21: scorecards of two layouts over the ball-centre region, and what a map costs."""
    ball = MagneticSphere("Ball", (0, 0, 0))
    weight = float(np.linalg.norm(ball.weight()))
    limits = HoldLimits()
    layouts = []
    for label, preset in MAP_LAYOUTS:
        scene = P.build_preset(preset)
        grid = region_grid(scene.workspace, ball.radius, (5, 5, 5))
        start = time.perf_counter()
        result = hold_map(scene.coils, ball, grid, limits, reserve=True, reserve_stride=2)
        elapsed = time.perf_counter() - start
        layouts.append({
            "label": label, "scene": scene, "grid": grid, "map": result, "card": result.scorecard(),
            "elapsed": elapsed, "clearance": float(np.min(keepout_clearance(scene.coils, scene.workspace))),
            "gap": min(winding_gap(a, b) for k, a in enumerate(scene.coils) for b in scene.coils[k + 1:]),
        })

    cube = layouts[0]["scene"]
    edge = [(s, hold_solve(cube.coils, ball, (-s, s, -s / 2), limits, reserve=False)) for s in MAP_EDGE]

    # A looser limit leaves the least-power hold alone almost everywhere, so the jumps are those of the
    # hold itself and not of the limit.
    loose = hold_map(cube.coils, ball, layouts[0]["grid"], HoldLimits(max_current=20.0))

    slice_grid = region_slice(cube.workspace, ball.radius, "y", 0.0, (9, 9))
    cache = BasisCache()
    hold_map(cube.coils, ball, slice_grid, limits, cache=cache)
    timings = [
        ("Six-coil cube, map on a 9 × 9 cut of the region, without the reserve (cached basis)",
         best_of(lambda: hold_map(cube.coils, ball, slice_grid, limits, cache=cache), repeat=1)),
        ("Six-coil cube, the same without the jump check",
         best_of(lambda: hold_map(cube.coils, ball, slice_grid, limits, detect_jumps=False, cache=cache), repeat=1)),
        ("Six-coil cube, the same with the reserve on 6 directions at every node",
         best_of(lambda: hold_map(cube.coils, ball, slice_grid, limits, reserve=True, cache=cache), repeat=1)),
        *[(f"{layout['label']}, scorecard on 5 × 5 × 5 positions with the reserve at 27 of them",
           layout["elapsed"]) for layout in layouts],
    ]
    return {"ball": ball, "weight": weight, "limits": limits, "layouts": layouts, "edge": edge,
            "loose": loose.scorecard(), "timings": timings}


def search_check(maps):
    """G22-G24: the planted problem, the quick bound against the hold map, and what one layout costs to judge."""
    ball = maps["ball"]

    # One thin loop on the vertical above the ball; the closed form puts it at half its radius.
    radius, turns = 0.060, 200
    flat = Workspace.box(np.array([-0.1, -0.1, -0.01]), np.array([0.1, 0.1, 0.01]))
    loop = Winding(inner_radius=radius - 0.001, outer_radius=radius + 0.001, length=0.002, turns=turns)
    space = LayoutSpace(flat, (loop,), "rot4", on_axis=1)
    settings = SearchSettings(counts=(1, 1, 1), reserve_requirement=0.0, fine_counts=None, detect_jumps=False,
                              islands=1, population=10, generations=12, polish_evaluations=60, results=1)
    found = optimise_layout(space, MagneticSphere("Ball", flat.center), settings)
    coil = found.layouts[0].coils[0]
    height = radius / 2
    lift = ball.moment * turns * 1.5 * mu_0 * radius**2 * height / (radius**2 + height**2) ** 2.5
    current = maps["weight"] / lift
    planted = {
        "radius": radius, "range": [float(space.decode(np.array([s]), exact=True)[0].pose.position[2])
                                    for s in space.bounds],
        "height": (float(coil.pose.position[2]), height),
        "current": (found.layouts[0].scorecard.peak_current.worst, current),
        "power": (found.layouts[0].scorecard.objective, current**2 * winding_copper(coil, 0.0).resistance),
        "evaluations": found.evaluations, "seconds": found.seconds,
    }

    # The bound of the search against the map, at the same nodes of the two reference layouts.
    bound = []
    for layout in maps["layouts"]:
        coils, card = layout["scene"].coils, layout["card"]
        points = layout["grid"].points().reshape(-1, 3)
        start = time.perf_counter()
        quick = quick_hold(coils, ball, points, maps["limits"])
        elapsed = time.perf_counter() - start
        held = quick.status == FEASIBLE
        exact = layout["map"].feasible.ravel()
        power = layout["map"].power.ravel()
        both = held & exact
        bound.append({
            "label": layout["label"], "held": int(held.sum()), "exact": int(exact.sum()), "n": len(points),
            "wrongly_held": int((held & ~exact).sum()),
            "excess": float(np.max(quick.power[both] / power[both] - 1.0)),
            "below": float(np.min(quick.power[both] / power[both] - 1.0)),
            "worst": float(np.nanmax(quick.power[quick.solved])), "objective": card.objective,
            "seconds": elapsed, "map_seconds": layout["elapsed"],
        })

    # What the search pays per layout: eight coils with a fourfold symmetry on the scorecard's lattice.
    scene = maps["layouts"][1]["scene"]
    ring = LayoutSpace(scene.workspace, (Winding(),) * 8, "rot4")
    objective = Objective(ring, ball, SearchSettings())
    rng = np.random.default_rng(0)
    xs = [ring.encode(scene.coils)] + [rng.uniform(*ring.bounds) for _ in range(11)]
    start = time.perf_counter()
    estimates = [objective.evaluate(x) for x in xs]
    per_layout = (time.perf_counter() - start) / len(xs)
    cost = {"per_layout": per_layout, "solved": objective.n_hold, "positions": objective.n_positions,
            "variables": ring.size, "collide": sum(e.violation > 0 for e in estimates), "tried": len(xs)}
    return {"planted": planted, "bound": bound, "cost": cost}


# Sections wound for 5 A in the table of the winding rule: label, inner radius, outer radius, length [m].
WOUND_SECTIONS = [
    ("Placeholder: ID 60, OD 100, 30 mm long", 0.030, 0.050, 0.030),
    ("Half its size: ID 30, OD 50, 15 mm long", 0.015, 0.025, 0.015),
    ("Thin and wide: ID 60, OD 160, 12 mm long", 0.030, 0.080, 0.012),
    ("Long: ID 40, OD 70, 80 mm long", 0.020, 0.035, 0.080),
    ("Large: ID 80, OD 180, 60 mm long", 0.040, 0.090, 0.060),
]
DESIGN = Path(__file__).resolve().parents[2] / "examples" / "layouts" / "eight-coils-wound.json"


def winding_check(maps):
    """G25-G27: a wound coil and the heat model against hand calculations, the winding rule on a few sections,
    and the design of examples/layouts scored as its documents say."""
    placeholder = P.six_coil_cube().coils[0]
    limits = HoldLimits(5.0, peak_current=7.5)
    rule = WindingRule.for_limits(limits)

    # G25. 173 turns of AWG 14 in the placeholder section, from the wire table (ASTM B258): 1.628 mm, 8.286 ohm/km.
    wound = rewind(placeholder, rule)
    spec = winding_report([wound], limits).coils[0]
    wire = 173 * math.pi * 0.080
    area = math.pi / 4 * 1.628e-3**2
    by_hand = [
        ("Turns, gauge", f"{spec.turns} of AWG {spec.awg}", "173 of AWG 14", None),
        ("Wire length [m]", spec.wire_length, wire, 4),
        ("Resistance at 20 °C [Ω]", spec.resistance, wire * 8.286e-3, 4),
        ("Copper mass [kg]", spec.copper_mass, wire * area * 8960.0, 4),
        ("Fill factor", spec.fill_factor, 173 * area / (0.020 * 0.030), 4),
        ("Voltage at 5 A [V]", winding_copper(wound, 5.0).voltage, 5.0 * wire * 8.286e-3, 4),
        ("Power at 5 A [W]", winding_copper(wound, 5.0).power, 25.0 * wire * 8.286e-3, 4),
    ]

    # G26. The placeholder coil (200 turns) at 5 A in still air at 25 degrees C, by the balance of the model.
    surface = 2 * math.pi * ((0.050 + 0.030) * 0.030 + 0.050**2 - 0.030**2)
    resistance = 1.7241e-8 * 200**2 * 2 * math.pi * 0.040 / (0.6 * 0.020 * 0.030)
    power = 25.0 * resistance
    rise = power * (1 + 0.00393 * 5.0) / (12.0 * surface - 0.00393 * power)
    allowed = 12.0 * surface * 40.0 / (1 + 0.00393 * 5.0 + 0.00393 * 40.0)
    found = winding_heat(placeholder, 5.0)
    heat = [
        ("Surface [cm²]", found.surface_area * 1e4, surface * 1e4, 5),
        ("Resistance at 20 °C [Ω]", winding_resistance(placeholder), resistance, 5),
        ("Rise at 5 A [K]", found.rise, rise, 4),
        ("Power of the warm coil at 5 A [W]", found.power, 12.0 * surface * rise, 5),
        ("Continuous power, 20 °C figure [W]", found.continuous_power, allowed, 4),
        ("Continuous current [A]", found.continuous_current, math.sqrt(allowed / resistance), 4),
    ]

    # The rule on a few sections: what it winds for 5 A, and whether the room or the heat decided.
    sections = []
    for label, inner, outer, length in WOUND_SECTIONS:
        coil = rewind(dataclasses.replace(placeholder, inner_radius=inner, outer_radius=outer, length=length), rule)
        row = winding_report([coil], limits).coils[0]
        room = (row.turns + 1) * row.wire_area > rule.max_fill * (outer - inner) * length
        sections.append((label, row, "room" if room else "heat"))

    cells = [(n, section_inductance(0.030, 0.050, 0.030, n)) for n in (6, 12, 24, 48)]

    # The design: its spec, and its scorecard on the lattice of the reference layouts.
    scene = json.loads(DESIGN.read_text())
    coils = tuple(
        CircularCoil(c["name"], Pose.from_quat(g["position_m"], g["orientation_quat_xyzw"]), g["inner_radius_m"],
                     g["outer_radius_m"], g["length_m"], g["turns"], c["drive"]["current_A"], 1, True,
                     g["fill_factor"])
        for c in scene["coils"] for g in [c["geometry"]])
    report = winding_report(coils, limits)
    grid = maps["layouts"][0]["grid"]
    start = time.perf_counter()
    card = hold_map(coils, maps["ball"], grid, limits, reserve=True, reserve_stride=2, detect_jumps=False).scorecard()
    elapsed = time.perf_counter() - start
    return {"by_hand": by_hand, "heat": heat, "sections": sections, "cells": cells, "report": report,
            "card": card, "elapsed": elapsed, "limits": limits}


def map_plot(maps):
    """Hold power on the five horizontal layers of the scorecard lattice, for both layouts."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm

    layouts = maps["layouts"]
    powers = np.concatenate([layout["map"].power.ravel() for layout in layouts])
    norm = LogNorm(vmin=float(np.nanmin(powers)), vmax=float(np.nanmax(powers)))
    fig, axes = plt.subplots(len(layouts), 5, figsize=(12.5, 5.4), sharex=True, sharey=True)
    mesh = None
    for row, layout in zip(axes, layouts, strict=True):
        result, grid = layout["map"], layout["grid"]
        x, y, z = (c * 1e3 for c in grid.coordinates())
        for k, ax in enumerate(row):
            mesh = ax.pcolormesh(x, y, result.power[k], shading="nearest", cmap="viridis", norm=norm)
            jj, ii = np.nonzero(~result.feasible[k])
            ax.plot(x[ii], y[jj], "x", color="#ff4040", ms=8, mew=2)
            ax.set(aspect="equal", title=f"z = {z[k]:+.1f} mm")
            ax.title.set_fontsize(9)
        row[0].set_ylabel(f"{layout['label']}\ny [mm]", fontsize=9)
    for ax in axes[-1]:
        ax.set_xlabel("x [mm]")
    fig.suptitle(f"Least copper power to hold the ball [W]; ×: not held within {maps['limits'].max_current:g} A "
                 "(the power is then that of a hold over the limit)", fontsize=10)
    fig.colorbar(mesh, ax=axes, label="copper power [W]", shrink=0.9)
    fig.savefig(OUT / "scorecard_power.png", dpi=110)
    plt.close(fig)


def hold_plot(hold):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    limit = hold["limits"].max_current
    fig, ax = plt.subplots(figsize=(6.4, 5.4))
    mesh = ax.pcolormesh(HOLD_MAP * 1e3, HOLD_MAP * 1e3, hold["peak_map"], shading="nearest", cmap="viridis")
    fig.colorbar(mesh, label="peak coil current of the hold [A]")
    zz, xx = np.nonzero(hold["over_map"])
    ax.plot(HOLD_MAP[xx] * 1e3, HOLD_MAP[zz] * 1e3, "x", color="#ff4040", ms=7, mew=2,
            label=f"no hold found within {limit:g} A")
    if zz.size:
        ax.legend(loc="upper right", fontsize=8)
    ax.set(xlabel="x [mm]", ylabel="z [mm]", aspect="equal",
           title=f"Six-coil cube, y = 0: peak current to hold the ball\n(least power within {limit:g} A; "
                 "where marked, the least peak found)")
    fig.tight_layout()
    fig.savefig(OUT / "hold_xz.png", dpi=130)
    plt.close(fig)


def plots(z, b, exact, bt, thick):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm

    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    ax[0].plot(z * 1e3, exact * 1e3, "k-", lw=2, label="closed form (filament loop Ø100)")
    ax[0].plot(z[::80] * 1e3, b[::80] * 1e3, "o", ms=4, label="engine (loop)")
    ax[0].plot(z * 1e3, thick * 1e3, "C3-", lw=2, label="closed form (bench coil)")
    ax[0].plot(z[::80] * 1e3, bt[::80] * 1e3, "s", ms=4, color="C1", label="engine (bench coil)")
    one = field_B([BENCH], axis_points(z), Discretization(1, 1))[:, 2]
    ax[0].plot(z * 1e3, one * 1e3, "C2--", label="bench coil as one mean-radius filament")
    ax[0].set(xlabel="z [mm]", ylabel="B_z on axis [mT]", title="On-axis B_z, 200 turns × 3 A")
    ax[0].legend(fontsize=8)
    ax[1].semilogy(z * 1e3, np.abs(b - exact) / exact + 1e-17, label="loop: engine vs closed form")
    ax[1].semilogy(z * 1e3, np.abs(bt - thick) / np.max(thick) + 1e-17, label="bench coil: engine vs closed form")
    ax[1].semilogy(z * 1e3, np.abs(one - thick) / np.max(thick), label="bench coil: one filament vs closed form")
    ax[1].axhline(ACCURACY_TARGET, color="0.5", ls=":", label="accuracy target 1e-4")
    ax[1].set(xlabel="z [mm]", ylabel="relative error", title="Error")
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "on_axis.png", dpi=130)
    plt.close(fig)

    grid = PlaneGrid.axis_aligned("xz", 0.0, 0.10, 256)
    sample = evaluate([BENCH], grid.points())
    magnitude = np.ma.array(sample.magnitude, mask=sample.inside_winding)
    u, v = grid.coordinates()
    fig, ax = plt.subplots(figsize=(6.4, 5.4))
    cmap = plt.get_cmap("viridis").copy()
    cmap.set_bad("0.6")
    mesh = ax.pcolormesh(u * 1e3, v * 1e3, magnitude * 1e3, norm=LogNorm(vmin=magnitude.min() * 1e3,
                                                                           vmax=magnitude.max() * 1e3),
                         shading="auto", cmap=cmap)
    fig.colorbar(mesh, label="|B| [mT], log scale")
    ax.contour(u * 1e3, v * 1e3, sample.reduced_accuracy.astype(float), levels=[0.5], colors="#ff40a0",
               linewidths=0.8)
    ax.set(xlabel="x [mm]", ylabel="z [mm]", aspect="equal",
           title="Bench coil, y = 0 slice\ngrey: inside winding (no data); magenta: reduced-accuracy boundary")
    fig.tight_layout()
    fig.savefig(OUT / "xz_slice.png", dpi=130)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    acc, z, b, exact, bt, thick = accuracy_rows()
    profile = on_axis_profile(BENCH)
    centre = probe([BENCH], np.zeros((1, 3))).B[0, 2]
    shapes = shape_rows()
    sol = independent_solenoid()
    presets = preset_rows()
    timings, mismatch = timing_rows()
    tables = table_rows()
    traced = line_rows()
    gradients = gradient_rows()
    gradient_shapes = gradient_shape_rows()
    forces = force_rows()
    lift = lift_check()
    ball = lift["ball"]
    hold = hold_check()
    held, single = hold["centre"], hold["single"]
    cube_names = [c.name for c in hold["cube"]]
    weight = hold["weight"]
    maps = map_check()
    search = search_check(maps)
    planted = search["planted"]
    wound = winding_check(maps)
    design, design_card = wound["report"], wound["card"]
    design_coil = design.coils[0]
    region_lower, region_upper = maps["layouts"][0]["grid"].lower, maps["layouts"][0]["grid"].upper
    plots(z, b, exact, bt, thick)
    hold_plot(hold)
    map_plot(maps)

    def statistic(card, name, scale=1.0, digits=4):
        value = getattr(card, name)
        if value.count == 0:
            return "— | —"
        return f"{value.worst * scale:.{digits}g} | {value.median * scale:.{digits}g}"

    def millimetres(position):
        return "(" + ", ".join(f"{v * 1e3:+.2f}" for v in position) + ") mm"

    def against(rows):
        out = []
        for label, value, hand, digits in rows:
            if digits is None:
                out.append(f"| {label} | {value} | {hand} | {'same' if value == hand else 'differs'} |")
            else:
                out.append(f"| {label} | {value:.{digits}g} | {hand:.{digits}g} | {value / hand - 1:+.1e} |")
        return out

    def currents(result):
        return ", ".join(f"{name} {value:+.4f}" for name, value in zip(cube_names, result.currents, strict=True))

    def eigenvalues(result):
        return ", ".join(f"{v:+.4f}" for v in result.stiffness.eigenvalues)

    lines = [
        "# FluxLab V0.1 validation report",
        "",
        "Generated by `engine/scripts/validation_report.py`; every number below was measured by that run.",
        "The pass/fail gates are the tests in `engine/tests/gates` (G1–G8 and G11–G19), which CI runs on every "
        "change.",
        "",
        f"- Engine {fluxlab_engine.__version__}, Magpylib {magpy.__version__}, NumPy {np.__version__}, "
        f"Python {platform.python_version()}",
        f"- Accuracy target: relative error below {ACCURACY_TARGET:.0e} with respect to the stated model "
        "(uniform current density over a rectangular winding section, in vacuum)",
        f"- Reduced-accuracy zone: closer to the copper than {reduced_accuracy_fraction() * 100:.2f} % of the "
        "winding's larger dimension",
        "",
        "## Reference coil",
        "",
        "Bench coil: ID 60 mm, OD 100 mm, length 30 mm, 200 turns, 3 A.",
        "",
        f"- B at the centre: {centre * 1e3:.4f} mT (engine), "
        f"{ref.thick_coil_on_axis_Bz(np.zeros(1), R1, R2, L, N, I)[0] * 1e3:.4f} mT (closed form)",
        f"- On-axis profile as shown in the UI ({len(profile.s)} points): maximum deviation from the closed form "
        f"{profile.max_rel_deviation:.1e} of the peak",
        "",
        "## Analytic and independent checks",
        "",
        "| Gate | Check | Maximum relative error |",
        "|---|---|---|",
        *[f"| {gate} | {name} | {value:.1e} |" for gate, name, value in acc],
        "",
        "G3 compares against an approximation: the dipole formula's own error is of order (R/r)², so G3 checks "
        "that the difference shrinks with distance as it should, not the 1e-4 target.",
        "",
        "![On-axis field and error](on_axis.png)",
        "",
        "## Off-axis accuracy near the winding (G5)",
        "",
        "Maximum local relative error |ΔB|/|B| against a converged reference (tolerance 1e-12, order cap 256) at",
        "20 000 random points within 1.5 winding sizes of the copper. *Unflagged* points are those the engine reports",
        "at full accuracy; *flagged* points are the ones the UI marks as reduced accuracy.",
        "",
        "| Shape (ID/OD × length, mm) | Fixed 4 × 4 Gauss, for comparison | Default, unflagged | Default, flagged "
        "| Share flagged |",
        "|---|---|---|---|---|",
        *[f"| {name} | {fixed:.1e} | {ok:.1e} | {bad:.1e} | {share * 100:.1f} % |"
          for name, fixed, ok, bad, share in shapes],
        "",
        "Independent of the engine's own quadrature: a single-layer solenoid Ø100 × 80 mm against Magpylib's",
        f"closed-form axially magnetised cylinder gives {sol[0]:.1e} on {sol[1]} unflagged points and {sol[2]:.1e} "
        f"on {sol[3]} flagged points.",
        "",
        "![Field magnitude on the y = 0 plane](xz_slice.png)",
        "",
        "## Presets and drive modes (G8)",
        "",
        "Field at the workspace centre for each preset as shipped (default coil, 3 A).",
        "",
        "| Preset | Coils enabled | Bx [mT] | By [mT] | Bz [mT] |",
        "|---|---|---|---|---|",
        *[f"| {label} | {on} of {total} | " + " | ".join(f"{0.0 if abs(v) < 1e-15 else v * 1e3:.4f}" for v in bvec)
          + " |" for label, on, total, bvec in presets],
        "",
        "## Timing",
        "",
        f"Measured by this run ({platform.machine()}, {platform.system()}, {os.cpu_count()} CPUs), single process, "
        "best of several runs. Engine time only: no HTTP, encoding or rendering.",
        "",
        "| Workload | Time |",
        "|---|---|",
        *[f"| {label} | {seconds * 1e3:.2f} ms |" for label, seconds in timings],
        "",
        f"Six-coil slice from the cached basis versus direct summation: maximum difference {mismatch:.1e} of the "
        "peak field.",
        "",
        "The plan's budget for a full-resolution slice after a geometry change is 500 ms. The cube view the UI opens",
        "with is inside it; a tighter slice with a larger share of samples near copper is not, because those",
        "samples need high quadrature orders.",
        "",
        "## Field lines (G11)",
        "",
        "Field lines are traced on a table of each winding shape's field, interpolated, not on the quadrature.",
        f"The table's target is {FIELD_LINE_ACCURACY_TARGET:.0e} relative to the quadrature at every point it does "
        "not flag: ten times looser",
        f"than the {ACCURACY_TARGET:.0e} target of slices, arrows and the probe, which do not use the table.",
        "",
        "Maximum local relative error |ΔB|/|B| of the table against the default quadrature, at random points within",
        "1.5 winding sizes of the copper plus 5 000 points out to six coil radii. *Flagged* is the share of the",
        "points outside the winding that the table marks as reduced accuracy.",
        "",
        "| Shape (ID/OD × length, mm) | Table, unflagged | Points | Flagged | Table size |",
        "|---|---|---|---|---|",
        *[f"| {name} | {error:.1e} | {count} | {share * 100:.1f} % | {megabytes:.1f} MB |"
          for name, error, count, share, megabytes in tables],
        "",
        f"The UI's default lines for each preset as shipped: {LINE_COUNT} start points spread over the coil bores, "
        "traced in a cube around",
        "the scene. *Table* is the one-off cost of building the field tables, paid again only when a winding's",
        "shape changes or the scene grows well beyond what the table covers; *trace* is every later request (moved",
        "coils, currents, polarity, other start points).",
        "",
        "| Preset | Cube side | Lines | Vertices | Closed loops | Ends: bounds / winding / length limit / null "
        "| Tables | Table | Trace |",
        "|---|---|---|---|---|---|---|---|---|",
        *[f"| {r['label']} | {r['side'] * 1e3:.0f} mm | {r['lines']} | {r['vertices']} | {r['closed']} | "
          f"{r['ends'][LineEnd.BOUNDS]} / {r['ends'][LineEnd.WINDING]} / {r['ends'][LineEnd.LENGTH_LIMIT]} / "
          f"{r['ends'][LineEnd.FIELD_NULL]} | {r['tables']} | {r['table'] * 1e3:.0f} ms | {r['trace'] * 1e3:.0f} ms |"
          for r in traced],
        "",
        "The plan's budget for field lines is 1 s; the prototype tracer took about 5 s for the six-coil cube.",
        "",
        "Error of the tracer's steps: the distance from each line to the same line traced with every step limit ten",
        "times finer, on the same table.",
        "",
        "| Preset | Median over lines | Lines within 1 mm | Worst line |",
        "|---|---|---|---|",
        *[f"| {r['label']} | {r['median'] * 1e3:.3f} mm | {r['within']} of {r['lines']} | {r['worst'] * 1e3:.2f} mm |"
          for r in traced],
        "",
        "Where the worst line is far from the median:",
        "",
        *[f"- {r['label']}: the worst line passes {r['graze'] * 1e3:.3f} mm from the copper at the point where the "
          "finer trace ends on the winding. Which side of a winding corner such a line passes is decided by less "
          "than a step."
          for r in traced if r["worst"] > 1e-3 and r["graze"] is not None],
        *[f"- {r['label']}: the {r['cut_off']} lines that wind around the scene without closing, and are cut off "
          f"at the length limit, accumulate error over their whole length: up to {r['cut_off_worst'] * 1e3:.2f} mm."
          for r in traced if r["cut_off"] and r["cut_off_worst"] > 1e-3],
        "",
        "## Force on a magnetic ball (G12–G15)",
        "",
        "The force on the ball is F_j = m_i ∂B_i/∂x_j, with m the dipole moment of the ball, so it rests on the",
        "gradient of B. The gradient is a sum of closed-form loop derivatives over the same winding quadrature as",
        "B, at a tighter setting (a hundredth of the tolerance, the next order cap), not a difference of field values.",
        "",
        "### Gradient of B (G12)",
        "",
        "Errors are relative to the size of the gradient, |G| = (Σ G_ij²)^½.",
        "",
        "| Check | Maximum relative error |",
        "|---|---|",
        *[f"| {name} | {value:.1e} |" for name, value in gradients],
        "",
        "Near the copper, on the points and against the converged reference of the G5 table above:",
        "",
        "| Shape (ID/OD × length, mm) | Default, unflagged | Default, flagged |",
        "|---|---|---|",
        *[f"| {name} | {ok:.1e} | {bad:.1e} |" for name, ok, bad in gradient_shapes],
        "",
        f"Unflagged points meet the {ACCURACY_TARGET:.0e} target for the gradient as they do for B. The flags are "
        "those of B: the same points are flagged for both.",
        "",
        "### Force and torque (G13, G14)",
        "",
        "| Gate | Check | Maximum relative error |",
        "|---|---|---|",
        *[f"| {gate} | {name} | {value:.1e} |" for gate, name, value in forces],
        "",
        "The loop-reaction check uses the field of a dipole and the Lorentz force on the wire only: no loop field and",
        "no gradient, so it is independent of the kernel under test. The volume integral shows that the point dipole",
        "is exact for a uniformly magnetised sphere clear of the copper, however strongly the field varies across it.",
        "",
        "### One coil above the ball (G15)",
        "",
        f"The default ball: {ball.diameter * 1e3:.1f} mm, Br {ball.remanence:.2f} T, {ball.density:.0f} kg/m³, so "
        f"moment {ball.moment:.4f} A·m², mass {ball.mass * 1e3:.3f} g, weight {lift['weight'] * 1e3:.2f} mN. "
        f"The gradient that carries its weight is {ball.lift_gradient():.4f} T/m, whatever its size.",
        "",
        f"Preset “Coil above a ball”: the bench coil with its near face {lift['gap'] * 1e3:.1f} mm above the ball's "
        "centre, axis down, the ball free to turn.",
        "",
        f"- Balance current from the closed-form on-axis gradient, W / (|m| N |∂b_z/∂z|): **{lift['current']:.4f} A**",
        f"- Net force computed by the engine at that current: {lift['net']:.1e} of the weight",
        f"- Field at the ball at that current: {lift['field'] * 1e3:.3f} mT; gradient {lift['gradient']:.4f} T/m",
        f"- At the preset's {lift['preset_current']:.0f} A the coil carries {lift['preset_share']:.4f} of the weight "
        "and the ball falls.",
        "",
        "Zero net force is a balance point, not a stable hold (Earnshaw's theorem): this checks the force, not",
        "levitation.",
        "",
        "| Workload | Time |",
        "|---|---|",
        *[f"| {label} | {seconds * 1e3:.2f} ms |" for label, seconds in lift["timings"]],
        "",
        "## Holding the ball (G16–G19)",
        "",
        "The hold solve finds the coil currents that balance the ball at a position (zero net force), keep |B| at",
        f"the ball at or above {hold['limits'].min_field * 1e3:g} mT and stay within "
        f"{hold['limits'].max_current:g} A per coil, at the least copper power found. Six-coil cube of placeholder",
        f"coils ({hold['cube'][0].turns} turns, fill factor {hold['cube'][0].fill_factor:g}: "
        f"{hold['copper'].resistance:.4f} Ω, {hold['copper'].power:.2f} W and "
        f"{hold['copper'].current_density / 1e6:.2f} A/mm² at 5 A), the default ball, free to turn unless stated.",
        "",
        "### Centre of the cube (G19)",
        "",
        "| Quantity | Free ball | Commanded along +Z |",
        "|---|---|---|",
        f"| Status | {held.status} | {hold['commanded'].status} |",
        f"| Currents [A] | {currents(held)} | {currents(hold['commanded'])} |",
        f"| Copper power | {held.total_power:.4f} W | {hold['commanded'].total_power:.4f} W |",
        f"| \\|B\\| at the ball | {np.linalg.norm(held.B) * 1e3:.4f} mT | "
        f"{np.linalg.norm(hold['commanded'].B) * 1e3:.4f} mT |",
        f"| Net force with the currents applied | {held.net_force_ratio:.1e} × weight | "
        f"{hold['commanded'].net_force_ratio:.1e} × weight |",
        f"| Stiffness eigenvalues [N/m] | {eigenvalues(held)} | {eigenvalues(hold['commanded'])} |",
        f"| Time constant of the fastest escape | {held.stiffness.time_constant * 1e3:.2f} ms | "
        f"{hold['commanded'].stiffness.time_constant * 1e3:.2f} ms |",
        f"| Force per ampere, moment frozen (best, second, third direction) [× weight/A] | "
        f"{', '.join(f'{v / weight:.4f}' for v in held.authority.direct_principal[0])} | "
        f"{', '.join(f'{v / weight:.4f}' for v in hold['commanded'].authority.direct_principal[0])} |",
        f"| Force per ampere, ball turning with the field [× weight/A] | "
        f"{', '.join(f'{v / weight:.4f}' for v in held.authority.turning_principal[0])} | "
        f"{', '.join(f'{v / weight:.4f}' for v in hold['commanded'].authority.turning_principal[0])} |",
        f"| Force reserve over 26 directions | {held.reserve.force / weight:.3f} × weight | "
        f"{hold['commanded'].reserve.force / weight:.3f} × weight |",
        f"| Force reserve with the moment frozen | {held.reserve.frozen_force / weight:.3f} × weight | "
        f"{hold['commanded'].reserve.frozen_force / weight:.3f} × weight |",
        "",
        "A negative stiffness eigenvalue pushes the ball away from the hold point; the time constant is",
        "√(mass / |most negative eigenvalue|). With the moment frozen, the coils at the centre can change the force",
        "along one direction only, so the frozen reserve is zero: sideways force there comes from tilting the field,",
        "which the ball follows. The reserve of a free ball counts that, and is the best found (a lower bound).",
        "A ball commanded along Z keeps the field along Z, so it has no such sideways force at the centre.",
        "",
        "### One coil above the ball (G19)",
        "",
        f"Preset “Coil above a ball”: status {single.status}, {single.max_current:.4f} A (the closed-form "
        f"balance current of G15), {single.total_power:.2f} W, {np.linalg.norm(single.B) * 1e3:.3f} mT at the ball. "
        f"Stiffness eigenvalues {eigenvalues(single)} N/m: unstable along the coil axis, time constant "
        f"{single.stiffness.time_constant * 1e3:.2f} ms.",
        "",
        "### Balance, limits and stiffness on a grid (G16, G17)",
        "",
        f"{hold['grid_count']} positions, 5 × 5 × 5 over ±40 mm about the centre of the cube:",
        "",
        f"- a balance exists at {hold['solved']}; {hold['feasible']} are within "
        f"{hold['limits'].max_current:g} A, {hold['limit_active']} of those only with a coil at the limit;",
        *[f"- at ({pos[0] * 1e3:g}, {pos[1] * 1e3:g}, {pos[2] * 1e3:g}) mm no hold was found within the limit: "
          f"{r.max_current:.3f} A at least power, {r.least_peak_current:.3f} A at the least peak found;"
          for pos, r in hold["over"]],
        f"- net force with the solved currents applied, from the force routine of G12–G15: at most "
        f"{hold['worst_net']:.1e} of the weight (gate: 1e-6);",
        f"- trace of the stiffness: at most {hold['worst_trace']:.3f} N/m, never positive (Earnshaw's theorem);",
        f"- copper power {hold['power'][0]:.2f} W to {hold['power'][2]:.1f} W, median {hold['power'][1]:.2f} W; "
        f"time constant {hold['tau'][0] * 1e3:.1f} ms to {hold['tau'][1] * 1e3:.1f} ms;",
        f"- second derivative of B_z on the axis of a filament loop against its closed form: "
        f"{hold['hessian_err']:.1e} of its peak.",
        "",
        "### Where the hold stops being feasible (Stage 2 exit check)",
        "",
        "The ball moved along the vertical axis of the cube:",
        "",
        "| z [mm] | Status | Peak current [A] | Least peak found [A] | Power [W] | \\|B\\| [mT] | "
        "Unstable directions | Time constant [ms] |",
        "|---|---|---|---|---|---|---|---|",
        *[f"| {z * 1e3:+.0f} | {row['status']} | {row['peak']:.3f} | "
          f"{'' if row['least_peak'] is None else format(row['least_peak'], '.3f')} | {row['power']:.2f} | "
          f"{row['field'] * 1e3:.3f} | {row['unstable']} | {row['tau'] * 1e3:.1f} |"
          for z, row in hold["axis"]],
        "",
        "![Peak current to hold the ball over the y = 0 plane of the six-coil cube](hold_xz.png)",
        "",
        "For a free ball the search has several local solutions and reports the best it finds. The least peak",
        "current comes from a scan over the direction of the field at the ball (gate G16 checks it against a wider",
        "scan); a position marked as needing more than the limit is one where no hold within the limit was found,",
        "not a proof that none exists.",
        "",
        "### Copper power does not depend on the turn count (G18)",
        "",
        "The hold at (20, 10, −10) mm with the cube wound with other turn counts, limit 1000 ampere-turns:",
        "",
        "| Turns | Coil resistance [Ω] | Peak current [A] | Peak ampere-turns | Copper power [W] |",
        "|---|---|---|---|---|",
        *[f"| {n} | {winding_copper(coil).resistance:.5f} | {peak:.4f} | {n * peak:.2f} | {power:.6f} |"
          for n, peak, power, coil in hold["by_turns"]],
        "",
        "| Workload | Time |",
        "|---|---|",
        *[f"| {label} | {seconds * 1e3:.1f} ms |" for label, seconds in hold["timings"]],
        "",
        "## Maps and the layout scorecard (G20, G21)",
        "",
        "A map is the hold solve with the ball's centre at every node of a lattice in the ball-centre region: the",
        f"workspace less the ball's radius and a clearance, {region_lower[0] * 1e3:+.2f} mm to "
        f"{region_upper[0] * 1e3:+.2f} mm on each axis for the default ball. A scorecard is the worst and the median",
        "over the nodes. Below: 5 × 5 × 5 nodes, faces included, the default ball free to turn, "
        f"{maps['limits'].max_current:g} A and {maps['limits'].min_field * 1e3:g} mT, the force reserve on 6 "
        "directions at every second node (27 nodes).",
        "",
        "| | " + " | | ".join(layout["label"] for layout in maps["layouts"]) + " | |",
        "|---|" + "---|---|" * len(maps["layouts"]),
        "| Coils | " + " | | ".join(str(len(layout["scene"].coils)) for layout in maps["layouts"]) + " | |",
        "| Least clearance of a winding to the keep-out [mm] | "
        + " | | ".join(f"{abs(round(layout['clearance'] * 1e3, 3)):.3f}" for layout in maps["layouts"]) + " | |",
        "| Smallest gap between two windings [mm] | "
        + " | | ".join(f"{layout['gap'] * 1e3:.2f}" for layout in maps["layouts"]) + " | |",
        "| Held within the limit | "
        + " | | ".join(f"{layout['card'].n_feasible} of {layout['card'].n_positions}" for layout in maps["layouts"])
        + " | |",
        "| Of those, with a coil at the limit | "
        + " | | ".join(str(layout["card"].n_limit_active) for layout in maps["layouts"]) + " | |",
        "| Balance only above the limit | "
        + " | | ".join(str(layout["card"].n_over_current) for layout in maps["layouts"]) + " | |",
        "| No balance, or the ball touching a winding | "
        + " | | ".join(str(layout["card"].n_no_balance + layout["card"].n_touches_winding)
                       for layout in maps["layouts"]) + " | |",
        "| | " + " | ".join("worst | median" for _ in maps["layouts"]) + " |",
        "| Copper power [W] | " + " | ".join(statistic(layout["card"], "power") for layout in maps["layouts"]) + " |",
        "| Peak current [A] | " + " | ".join(statistic(layout["card"], "peak_current")
                                             for layout in maps["layouts"]) + " |",
        "| Fall-away time constant [ms] | " + " | ".join(statistic(layout["card"], "time_constant", 1e3)
                                                         for layout in maps["layouts"]) + " |",
        "| \\|B\\| at the ball [mT] | " + " | ".join(statistic(layout["card"], "field", 1e3)
                                                    for layout in maps["layouts"]) + " |",
        "| Force reserve [× weight] | " + " | ".join(statistic(layout["card"], "reserve", 1 / maps["weight"], 3)
                                                     for layout in maps["layouts"]) + " |",
        "| Reserve below 0.5 × weight | "
        + " | | ".join(f"{layout['card'].n_reserve_short} of {layout['card'].reserve.count}"
                       for layout in maps["layouts"]) + " | |",
        "| Jumps of the hold between neighbouring nodes | "
        + " | | ".join(f"{layout['card'].n_jump_pairs} of {layout['card'].n_pairs} pairs"
                       for layout in maps["layouts"]) + " | |",
        "| Flags | " + " | | ".join(", ".join(layout["card"].flags) or "none" for layout in maps["layouts"]) + " | |",
        "",
        "The worst is the largest power and peak current, the shortest time constant and the smallest field and",
        "reserve. Power, peak current, time constant and field are over every node with a balance. A node that",
        "balances only above the current limit is not held; it enters with the least power found ignoring the limit",
        "and with the least peak current found, so the worst peak current is the limit the layout would need to hold",
        "everywhere sampled. The reserve is over the held nodes where it was evaluated.",
        "",
        "Layouts are ranked on the worst-case power. Neither of these holds everywhere within the limit, so both are",
        "flagged; ranked all the same, the order is: "
        + ", ".join(f"{layout['label']} ({layout['card'].objective:.1f} W)"
                    for layout in sorted(maps["layouts"], key=lambda layout: layout["card"].rank_key())) + ".",
        "",
        "![Hold power on the layers of the scorecard lattice](scorecard_power.png)",
        "",
        "### The worst case sits on the edge of the region",
        "",
        f"The cube's worst power is at {millimetres(maps['layouts'][0]['card'].power.position)}, on a lower side",
        "edge of the region next to two windings. Along the line (−s, s, −s/2) through it:",
        "",
        "| s [mm] | Status | Power [W] | Peak current [A] | Least peak found [A] |",
        "|---|---|---|---|---|",
        *[f"| {half * 1e3:g} | {r.status}{', a coil at the limit' if r.limit_active else ''} | {r.total_power:.2f} | "
          f"{r.max_current:.3f} | {'' if r.least_peak_current is None else format(r.least_peak_current, '.3f')} |"
          for half, r in maps["edge"]],
        "",
        "The power is not monotonic along the line, and over the last 2 mm before the face of the region it rises",
        "from its smallest value on the line to its largest. The worst-case figure of a layout therefore depends on",
        "how far the region reaches toward the copper (the ball clearance) and on where the lattice has nodes. The",
        f"lattice of gate G19, ±40 mm, has a worst case of {hold['power'][2]:.0f} W for the same coils.",
        "",
        "### Jumps (G20)",
        "",
        "For a ball that is free to turn, the least-power hold can change solution branch between two neighbouring",
        "nodes. A pair is flagged when the hold of neither node is carried to the other, in four steps that can each",
        "be retraced, onto a hold as good as the one found there. Gate G20 checks the flags against the definition",
        "on lines of the cube, by stepping the hold of one node to the other in 0.5 mm steps. On the cube's",
        f"5 × 5 × 5 lattice at {maps['limits'].max_current:g} A, {maps['layouts'][0]['card'].n_jump_pairs} of "
        f"{maps['layouts'][0]['card'].n_pairs} pairs are flagged; at 20 A, where the limit shapes almost no hold, "
        f"{maps['loose'].n_jump_pairs} of {maps['loose'].n_pairs}. For the eight corner coils at "
        f"{maps['limits'].max_current:g} A it is {maps['layouts'][1]['card'].n_jump_pairs} of "
        f"{maps['layouts'][1]['card'].n_pairs}.",
        "",
        "The flags are a lower bound and the counts are not exact to the pair (em-model.md §8). In a comparison run",
        "once, not part of this report, following every pair of the cube's lattice in 0.26 mm steps found 152 jumps;",
        "the 136 flagged at the time were all among them.",
        "",
        "| Workload | Time |",
        "|---|---|",
        *[f"| {label} | {seconds:.1f} s |" for label, seconds in maps["timings"]],
        "",
        "## Layout search (G22–G24)",
        "",
        "A search over coil layouts cannot be checked against a known best layout of six or eight coils: there is",
        "none. Three things about it can be checked, and are gated: that it finds the answer where the answer is",
        "known (G22), that no layout it shows or returns breaks the rules of placement (G23), and that the",
        "scorecard of a layout it returns is the scorecard of that layout (G24).",
        "",
        "### A planted problem (G22)",
        "",
        f"One thin loop of radius {planted['radius'] * 1e3:g} mm on the vertical above the ball, its height the only",
        "variable. A ball that is free to turn is lifted by m·N·|dBz/dz| per ampere, which on the axis of a loop",
        "is largest at a height of half the radius, so that is where the least power holds the ball. The search",
        f"may put the loop anywhere from {planted['range'][0] * 1e3:.1f} mm to {planted['range'][1] * 1e3:.1f} mm "
        "above the ball and starts from random heights.",
        "",
        "| | Found | Closed form | Difference |",
        "|---|---|---|---|",
        f"| Height above the ball [mm] | {planted['height'][0] * 1e3:.4f} | {planted['height'][1] * 1e3:.4f} | "
        f"{(planted['height'][0] - planted['height'][1]) * 1e3:+.4f} mm |",
        f"| Current [A] | {planted['current'][0]:.5f} | {planted['current'][1]:.5f} | "
        f"{planted['current'][0] / planted['current'][1] - 1:+.1e} |",
        f"| Copper power [W] | {planted['power'][0]:.3f} | {planted['power'][1]:.3f} | "
        f"{planted['power'][0] / planted['power'][1] - 1:+.1e} |",
        "",
        f"The search scored {planted['evaluations']} layouts in {planted['seconds']:.1f} s. The winding is 2 mm by "
        "2 mm, not a line, which accounts for a difference of about (1 mm / 60 mm)². The gate repeats this from",
        "three seeds, and a second problem with a thick coil and three ball positions, whose answer is at a kink",
        "of the worst-case power and is found by scanning the height with the hold map.",
        "",
        "### The bound a search ranks with (G24)",
        "",
        "While it runs, a search does not use the hold solve but a bound on it that solves all positions of a",
        "layout together (em-model.md §9). Every hold the bound reports is a set of currents that balances the",
        "ball within the limits, so it can only miss holds, and can only overstate the power. Against the maps of",
        "the two reference layouts above, at the same 125 nodes:",
        "",
        "| | " + " | ".join(row["label"] for row in search["bound"]) + " |",
        "|---|" + "---|" * len(search["bound"]),
        "| Held, by the map | " + " | ".join(f"{row['exact']} of {row['n']}" for row in search["bound"]) + " |",
        "| Held, by the bound | " + " | ".join(f"{row['held']} of {row['n']}" for row in search["bound"]) + " |",
        "| Held by the bound and not by the map | "
        + " | ".join(str(row["wrongly_held"]) for row in search["bound"]) + " |",
        "| Power of the bound over the map's, largest, where both hold | "
        + " | ".join(f"{row['excess']:+.1e}" for row in search["bound"]) + " |",
        "| The same, smallest | " + " | ".join(f"{row['below']:+.1e}" for row in search["bound"]) + " |",
        "| Worst-case power, by the map [W] | "
        + " | ".join(f"{row['objective']:.2f}" for row in search["bound"]) + " |",
        "| Worst-case power, by the bound [W] | " + " | ".join(f"{row['worst']:.2f}" for row in search["bound"]) + " |",
        "| Time, map with reserve and jumps [s] | "
        + " | ".join(f"{row['map_seconds']:.1f}" for row in search["bound"]) + " |",
        "| Time, bound [s] | " + " | ".join(f"{row['seconds']:.2f}" for row in search["bound"]) + " |",
        "",
        "A negative smallest difference is the bound finding a hold of slightly lower power than the map did: both",
        "are local searches, and the hold solve's result is the least power *found*.",
        "",
        "### What a layout costs to judge",
        "",
        f"Eight placeholder coils placed with a fourfold symmetry have {search['cost']['variables']} variables, and "
        f"of the {search['cost']['positions']} positions of the scorecard's lattice {search['cost']['solved']} "
        "need solving, the others being their images. Judging one such layout (placing the coils, the gaps",
        "between windings, the bound at those positions and the reserve) took "
        f"{search['cost']['per_layout'] * 1e3:.0f} ms on average over the eight corner coils and "
        f"{search['cost']['tried'] - 1} layouts of random variables, "
        f"{search['cost']['collide']} of which had windings through each other and were not solved. A search of "
        "10 000 layouts is then a matter of minutes on a few processor cores, where 10 000 scorecards at some",
        "20 s each would take more than two days.",
        "",
        "The searches for six and eight coils themselves are not rerun for this report. Their results, and what",
        "they were run with, are in [status.md](../status.md); `engine/scripts/layout_study.py` reruns them.",
        "",
        "## Windings and heat (G25–G27)",
        "",
        "Stage 5 turns a layout into coils that can be wound: a heat limit, a rule that chooses turns and wire for",
        "a driver, and the winding shape as a variable of the search (em-model.md §10). What can be checked without",
        "a wound coil is checked: the resistance and the power of a wound coil against a hand calculation (G25),",
        "that the heat model computes what its document says (G26), and that the search over shapes finds answers",
        "that are known (G27).",
        "",
        "### A wound coil by hand (G25)",
        "",
        "The placeholder section (ID 60 mm, OD 100 mm, 30 mm long) wound by the rule for 5 A. By hand, from the",
        "wire table (ASTM B258: AWG 14 is 1.628 mm bare, 8.286 Ω/km) and the mean turn of π × 80 mm, with none of",
        "the engine's copper model:",
        "",
        "| | Engine | By hand | Difference |",
        "|---|---|---|---|",
        *against(wound["by_hand"]),
        "",
        "The differences are the digits of the wire table: the engine takes the diameter of a gauge from the",
        "formula of the AWG and the resistivity of annealed copper (1.7241 × 10⁻⁸ Ω m).",
        "",
        "### The heat model by hand (G26)",
        "",
        "The placeholder coil as drawn (200 turns, fill 0.6) in still air at 25 °C: copper power of the warm coil",
        "= 12 W/(m² K) × surface × rise, with the resistance of copper rising 0.393 % per kelvin.",
        "",
        "| | Engine | By hand | Difference |",
        "|---|---|---|---|",
        *against(wound["heat"]),
        "",
        "The continuous power is the \"about 10 W\" that ADR 0003 gave for this size. **The film coefficient is an",
        "estimate. No coil has been wound, and no temperature here has been measured**: the gate shows that the",
        "engine computes the documented model, not that the model is right for a coil on a bench. With the",
        "placeholder winding the two reference layouts above are held above the heat limit at "
        f"{maps['layouts'][0]['card'].n_over_temperature} and {maps['layouts'][1]['card'].n_over_temperature} of the "
        "positions they hold within 5 A.",
        "",
        "### What the rule winds (G25, G26)",
        "",
        "For drivers of 5 A continuous, a heat limit of +40 K and a fill of at most 0.6: the most turns of one",
        "gauge that fit the section and keep the coil within the heat limit at 5 A. \"Decided by\" says which of",
        "the two stopped the turn count.",
        "",
        "| Section | Turns | Wire | Fill | Resistance, 20 °C | Heat limit | Rise at 5 A | Copper | Inductance "
        "| Decided by |",
        "|---|---|---|---|---|---|---|---|---|---|",
        *[f"| {label} | {row.turns} | AWG {row.awg} | {row.fill_factor:.3f} | {row.resistance:.3f} Ω | "
          f"{row.continuous_current:.2f} A = {row.continuous_ampere_turns:.0f} A·t | +{row.hold_rise:.1f} K | "
          f"{row.copper_mass:.2f} kg | {row.inductance * 1e3:.2f} mH | {decided} |"
          for label, row, decided in wound["sections"]],
        "",
        "Every row is within the heat limit at 5 A, which is what makes a hold within the current limit one that",
        "can be kept up. Where the room decides, the rise is below the limit; where the heat decides, the fill is",
        "below 0.6. The turn count moves in steps of a gauge, so neither is met exactly.",
        "",
        "The inductance is that of the section as a lattice of filaments. For the placeholder section, per turn",
        "squared, against the number of cells per side:",
        "",
        "| Cells per side | " + " | ".join(str(n) for n, _ in wound["cells"]) + " |",
        "|---|" + "---|" * len(wound["cells"]),
        "| L / N² [nH] | " + " | ".join(f"{value * 1e9:.3f}" for _, value in wound["cells"]) + " |",
        "",
        "The engine uses 12.",
        "",
        "### The design this stage ends on",
        "",
        "`examples/layouts/eight-coils-wound.json`, found by `engine/scripts/winding_study.py` (not rerun here):",
        "eight identical coils, 5 A continuous and 7.5 A peak. Its winding spec, recomputed:",
        "",
        "| | |",
        "|---|---|",
        f"| Section | Bore {design_coil.inner_radius * 2e3:.1f} mm, outer diameter "
        f"{design_coil.outer_radius * 2e3:.1f} mm, length {design_coil.length * 1e3:.1f} mm |",
        f"| Winding | {design_coil.turns} turns of AWG {design_coil.awg}"
        f"{'' if design_coil.awg_exact else ' (nearest)'}, fill {design_coil.fill_factor:.3f} |",
        f"| Per coil | {design_coil.wire_length:.0f} m of wire, {design_coil.copper_mass:.2f} kg; "
        f"{design_coil.resistance:.3f} Ω at 20 °C, {design_coil.resistance_hot:.3f} Ω at the heat limit; "
        f"{design_coil.inductance * 1e3:.1f} mH |",
        f"| Heat limit | {design_coil.continuous_current:.2f} A = {design_coil.continuous_ampere_turns:.0f} A·t; "
        f"+{design_coil.hold_rise:.1f} K at 5 A |",
        f"| Drivers | {design.driver.channels} bipolar channels, {design.driver.continuous_current:g} A continuous, "
        f"{design.driver.peak_current:g} A peak; {design.driver.resistive_voltage:.2f} V across a warm coil at the "
        f"peak; {design.driver.supply_voltage:g} V supply{' (suggested)' if design.driver.supply_suggested else ''}, "
        f"{design.driver.ampere_turn_rate / 1e3:.0f} kA·t/s; at most {design.driver.peak_power:.0f} W |",
        f"| Copper, all coils | {design.copper_mass:.1f} kg |",
        "",
        "Its scorecard on the 5 × 5 × 5 positions of the reference layouts above, with the reserve at every second",
        f"position taken within 7.5 A ({wound['elapsed']:.0f} s):",
        "",
        "| | |",
        "|---|---|",
        f"| Held within 5 A | {design_card.n_feasible} of {design_card.n_positions} |",
        f"| Power, worst and median [W] | {design_card.power.worst:.2f} and {design_card.power.median:.2f} |",
        f"| Peak current, worst [A] | {design_card.peak_current.worst:.3f} |",
        f"| Force reserve, worst [× weight] | {design_card.reserve.worst / weight:.3f} "
        f"(short of 0.5 at {design_card.n_reserve_short} of {design_card.reserve.count}) |",
        f"| Hottest coil, worst [K] | +{design_card.temperature_rise.worst:.1f} |",
        f"| Held above the heat limit | {design_card.n_over_temperature} |",
        f"| Flags | {', '.join(design_card.flags) or 'none'} |",
        "",
        "The same scene on 7 × 7 × 7 and 9 × 9 × 9 positions, and the other designs of the study, are in",
        "[status.md](../status.md) and em-model.md §10.",
        "",
        "## Not yet validated",
        "",
        "- G9, cross-check against an axisymmetric FEM solve (FEMM), has not been run.",
        "- G10, comparison with a Hall-probe measurement of a wound coil, has not been run. Until it is, the",
        "  accuracy statement is about the model, not about a physical coil.",
        "- No force has been measured. The moment of a real ball differs from Br·V/μ0 by a few percent, and the",
        "  force with it; a measured moment can be entered in its place.",
        "- Copper figures are for a homogenised winding at 20 °C with an assumed fill factor. No coil has been",
        "  wound or measured.",
        "- **The heat model has not been measured.** Its film coefficient, 12 W/(m² K), is an estimate for a small",
        "  body in still air; every temperature, every heat limit and every turn count the rule chooses follow",
        "  it. The rise of one wound coil at a known current would settle it.",
        "- Hold results are balance points of the model. No hold has been tried on hardware, and nothing here",
        "  closes a control loop.",
        "- A scorecard is over the nodes of its lattice. Positions between nodes are not checked, and the worst case",
        "  is steep near the faces of the region.",
        "- A layout search is not shown to find the best layout, only good ones: no best layout of six or eight",
        "  coils is known to compare with. No searched layout has been built.",
        "",
    ]
    (OUT / "report.md").write_text("\n".join(lines))
    print(f"wrote {OUT / 'report.md'}")


if __name__ == "__main__":
    main()
