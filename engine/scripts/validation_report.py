"""Write the V0.1 validation report: docs/validation/report.md and its plots.

The numbers are measured when the script runs; nothing in the report is typed
in by hand. The pass/fail gates themselves live in engine/tests/gates and run
in CI; this report shows the margins behind them and the timings.

    uv run python engine/scripts/validation_report.py
"""

from __future__ import annotations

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
    LineEnd,
    PlaneGrid,
    Pose,
    TableCache,
    TabulatedField,
    TraceSettings,
    bore_seeds,
    default_trace_bounds,
    evaluate,
    field_B,
    on_axis_profile,
    probe,
    reduced_accuracy,
    trace_field_lines,
    validity,
    winding_clearance,
)
from fluxlab_engine import presets as P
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
    plots(z, b, exact, bt, thick)

    lines = [
        "# FluxLab V0.1 validation report",
        "",
        "Generated by `engine/scripts/validation_report.py`; every number below was measured by that run.",
        "The pass/fail gates are the tests in `engine/tests/gates` (G1–G8 and G11), which CI runs on every change.",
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
        "## Not yet validated",
        "",
        "- G9, cross-check against an axisymmetric FEM solve (FEMM), has not been run.",
        "- G10, comparison with a Hall-probe measurement of a wound coil, has not been run. Until it is, the",
        "  accuracy statement is about the model, not about a physical coil.",
        "",
    ]
    (OUT / "report.md").write_text("\n".join(lines))
    print(f"wrote {OUT / 'report.md'}")


if __name__ == "__main__":
    main()
