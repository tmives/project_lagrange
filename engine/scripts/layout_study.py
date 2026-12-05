"""Search for coil layouts from the command line and compare them with the six-coil cube.

    uv run python engine/scripts/layout_study.py --coils 8 --symmetry rot4 --out study/8-rot4.json
    uv run python engine/scripts/layout_study.py --coils 6 --symmetry rot4 --on-axis 2
    uv run python engine/scripts/layout_study.py --coils 8 --start study/8-rot4.json   # refine without symmetry
    uv run python engine/scripts/layout_study.py --coils 6 --symmetry rot4 --on-axis 2 --workspace sphere

The default workspace (4 in cube, or with `--workspace sphere` the sphere
of that diameter), ball (12.7 mm N42, free to turn) and placeholder
winding are used. The layouts found are printed with their
scorecards, and written to `--out` as JSON with the settings they were
scored with, each layout also as a scene document that the app opens.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np

from fluxlab_engine import (
    CircularCoil,
    HoldLimits,
    LayoutSpace,
    MagneticSphere,
    Opening,
    Pose,
    Scorecard,
    SearchProgress,
    SearchSettings,
    Sphere,
    Winding,
    Workspace,
    design_key,
    optimise_layout,
)
from fluxlab_engine.presets import eight_coil_corners, six_coil_cube

EFFORT = {"quick": (1, 24, 20, 150), "standard": (3, 40, 80, 600), "thorough": (6, 48, 160, 1200)}
MEETS = ("all", "reserve_short", "not_covered")


def card_summary(card: Scorecard) -> dict:
    def number(value: float) -> float | None:
        return float(value) if np.isfinite(value) else None

    return {
        "meets": MEETS[int(design_key(card)[0])],
        "n_positions": card.n_positions,
        "n_held": card.n_feasible,
        "n_limit_active": card.n_limit_active,
        "n_over_current": card.n_over_current,
        "n_no_balance": card.n_no_balance,
        "worst_power_W": number(card.objective),
        "median_power_W": number(card.power.median) if card.power.count else None,
        "worst_peak_A": number(card.peak_current.worst) if card.peak_current.count else None,
        "reserve_checked": card.reserve.count,
        "reserve_short": card.n_reserve_short,
        "worst_reserve_per_weight": number(card.reserve.worst / card.weight) if card.reserve.count else None,
        "jump_pairs": card.n_jump_pairs,
        "pairs": card.n_pairs,
        "flags": list(card.flags),
    }


def card_line(card: Scorecard) -> str:
    s = card_summary(card)
    reserve = "not checked" if not s["reserve_checked"] else \
        f"short at {s['reserve_short']} of {s['reserve_checked']}, worst {s['worst_reserve_per_weight']:.3f} x weight"
    power = "no balance somewhere" if s["worst_power_W"] is None else f"{s['worst_power_W']:.2f} W"
    return (f"held {s['n_held']}/{s['n_positions']}, worst-case power {power}, median {s['median_power_W']:.2f} W, "
            f"peak {s['worst_peak_A']:.2f} A, reserve {reserve}, jumps {s['jump_pairs']}/{s['pairs']}")


def coil_summary(coil: CircularCoil) -> dict:
    return {"name": coil.name, "position_m": coil.pose.position.tolist(), "axis": coil.axis.tolist()}


#: The workspaces a study can be run on: the default 4 in cube, and the sphere inside it.
WORKSPACES = {"box": Workspace.cube, "sphere": Workspace.sphere}


def workspace_document(workspace: Workspace) -> dict:
    volume = workspace.volume
    if isinstance(volume, Sphere):
        return {"shape": "sphere", "center_m": volume.center.tolist(), "radius_m": volume.radius}
    return {"shape": "box", "bounds_m": [volume.lower.tolist(), volume.upper.tolist()]}


def scene_document(coils, workspace: Workspace, target: MagneticSphere) -> dict:
    """The layout as a scene document of schema version 1, as the app saves and opens it."""
    return {
        "schema_version": 1,
        "workspace": {**workspace_document(workspace),
                      "grid_spacing_m": workspace.grid_spacing, "ball_clearance_m": workspace.ball_clearance,
                      "coil_keepout_m": workspace.coil_keepout},
        "coils": [{
            "id": f"c{k + 1}", "name": coil.name,
            "geometry": {"position_m": coil.pose.position.tolist(),
                         "orientation_quat_xyzw": coil.pose.quat_xyzw.tolist(),
                         "inner_radius_m": coil.inner_radius, "outer_radius_m": coil.outer_radius,
                         "length_m": coil.length, "turns": coil.turns, "fill_factor": coil.fill_factor},
            "drive": {"current_A": coil.current, "polarity": coil.polarity, "enabled": coil.enabled},
        } for k, coil in enumerate(coils)],
        "drive_mode": None,
        "target": {"name": target.name, "position_m": target.position.tolist(), "diameter_m": target.diameter,
                   "remanence_T": target.remanence, "density_kg_m3": target.density,
                   "moment_A_m2": target.measured_moment, "mass_kg": target.measured_mass,
                   "moment_direction": None if target.moment_direction is None
                   else target.moment_direction.tolist()},
    }


def coils_of(document: dict, winding: Winding) -> tuple[CircularCoil, ...]:
    return tuple(winding.coil(c["name"], c["geometry"]["position_m"],
                              Pose.from_quat(c["geometry"]["position_m"], c["geometry"]["orientation_quat_xyzw"]).axis)
                 for c in document["coils"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--coils", type=int, required=True)
    parser.add_argument("--workspace", choices=sorted(WORKSPACES), default="box",
                        help="the default 4 in cube, or the sphere of that diameter")
    parser.add_argument("--symmetry", default="none")
    parser.add_argument("--on-axis", type=int, default=0)
    parser.add_argument("--opening", action="append", default=[], metavar="FACE:WIDTH_MM",
                        help="keep a square passage clear, for example +z:40; may be repeated")
    parser.add_argument("--max-current", type=float, default=5.0, help="current limit [A]")
    parser.add_argument("--reserve", type=float, default=0.5, help="force reserve asked for [x weight]; 0: none")
    parser.add_argument("--nodes", type=int, default=5, help="nodes per side of the lattice")
    parser.add_argument("--fine-nodes", type=int, default=7, help="nodes per side of the check; 0: no check")
    parser.add_argument("--effort", choices=sorted(EFFORT), default="standard")
    parser.add_argument("--islands", type=int)
    parser.add_argument("--population", type=int)
    parser.add_argument("--generations", type=int)
    parser.add_argument("--polish", type=int)
    parser.add_argument("--results", type=int, default=3)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=min(os.cpu_count() or 1, 8))
    parser.add_argument("--start", type=Path, action="append", default=[],
                        help="a file written by --out, or a saved scene: its layouts are among those the search "
                             "starts from")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    workspace = WORKSPACES[args.workspace]()
    target = MagneticSphere("Ball", workspace.center)
    winding = Winding()
    islands, population, generations, polish = EFFORT[args.effort]
    settings = SearchSettings(
        counts=(args.nodes,) * 3, limits=HoldLimits(max_current=args.max_current), reserve_requirement=args.reserve,
        fine_counts=(args.fine_nodes,) * 3 if args.fine_nodes else None,
        islands=args.islands or islands, population=args.population or population,
        generations=generations if args.generations is None else args.generations,
        polish_evaluations=polish if args.polish is None else args.polish,
        results=args.results, seed=args.seed, workers=args.workers)
    openings = tuple(Opening(face, float(width) * 1e-3) for face, width in (o.split(":") for o in args.opening))
    space = LayoutSpace(workspace, (winding,) * args.coils, args.symmetry, args.on_axis, openings)

    cube = six_coil_cube(workspace=workspace).coils
    seeds = [cube, eight_coil_corners(workspace=workspace).coils]
    for path in args.start:
        document = json.loads(path.read_text())
        scenes = [layout["scene"] for layout in document["layouts"]] if "layouts" in document else [document]
        seeds = [coils_of(scene, winding) for scene in scenes] + seeds
    seeds = [coils for coils in seeds if len(coils) == args.coils]
    usable = sum(space.encode(coils) is not None for coils in seeds)
    print(f"{args.coils} coils, symmetry {args.symmetry}, {args.on_axis} on the axis: {space.size} variables; "
          f"{usable} of {len(seeds)} starting layouts fit the symmetry")
    print(f"lattice {args.nodes}^3, {args.max_current:g} A, reserve {args.reserve:g} x weight; "
          f"{settings.islands} starts x {settings.population} layouts x {settings.generations} generations, "
          f"polish {settings.polish_evaluations}; {args.workers} worker processes")

    started = time.perf_counter()

    def progress(at: SearchProgress) -> None:
        if not at.improved or at.best is None:
            return
        best = at.best
        print(f"  {time.perf_counter() - started:7.1f} s  {at.stage:6s} start {at.island} generation "
              f"{at.generation:3d}: held {best.n_held}/{best.n_positions}, {best.worst_power:.2f} W, "
              f"peak {best.worst_peak:.2f} A, reserve short {best.n_reserve_short}/{best.n_reserve_checked}",
              flush=True)

    result = optimise_layout(space, target, settings, seeds=seeds, reference=cube, progress=progress)
    print(f"{result.evaluations} layouts scored in {result.seconds:.0f} s")
    assert result.reference is not None
    print(f"six-coil cube: {card_line(result.reference)}")
    if result.reference_fine is not None:
        print(f"    on {args.fine_nodes}^3: {card_line(result.reference_fine)}")
    for k, layout in enumerate(result.layouts):
        verdict = "beats the cube" if result.beats_reference(layout) else "does not beat the cube"
        print(f"layout {k + 1} ({verdict}): {card_line(layout.scorecard)}")
        if layout.fine is not None:
            print(f"    on {args.fine_nodes}^3: {card_line(layout.fine)}")
        print(f"    clearance to the keep-out {layout.check.keepout.min() * 1e3:.2f} mm, least gap between windings "
              f"{layout.check.gap * 1e3:.2f} mm, rules kept: {layout.check.ok}")
        for coil in layout.coils:
            position = ", ".join(f"{v * 1e3:7.1f}" for v in coil.pose.position)
            axis = ", ".join(f"{v:6.3f}" for v in coil.axis)
            print(f"      {coil.name}: centre ({position}) mm, axis ({axis})")

    if args.out is not None:
        document = {
            "settings": {
                "coils": args.coils, "symmetry": args.symmetry, "on_axis": args.on_axis,
                "openings": [{"face": o.face, "width_m": o.width} for o in openings],
                "max_current_A": args.max_current, "min_field_T": settings.limits.min_field,
                "reserve_requirement": args.reserve, "counts": list(settings.counts),
                "fine_counts": None if settings.fine_counts is None else list(settings.fine_counts),
                "reserve_stride": settings.reserve_stride, "ball_clearance_m": workspace.ball_clearance,
                "coil_keepout_m": workspace.coil_keepout, "islands": settings.islands,
                "population": settings.population, "generations": settings.generations,
                "polish_evaluations": settings.polish_evaluations, "seed": settings.seed,
            },
            "evaluations": result.evaluations,
            "seconds": result.seconds,
            "reference": {"name": "Six-coil cube", "scorecard": card_summary(result.reference),
                          "fine": None if result.reference_fine is None else card_summary(result.reference_fine)},
            "layouts": [{
                "beats_reference": result.beats_reference(layout),
                "scorecard": card_summary(layout.scorecard),
                "fine": None if layout.fine is None else card_summary(layout.fine),
                "keepout_clearance_m": float(layout.check.keepout.min()),
                "gap_m": float(layout.check.gap) if np.isfinite(layout.check.gap) else None,
                "rules_kept": layout.check.ok,
                "coils": [coil_summary(coil) for coil in layout.coils],
                "scene": scene_document(layout.coils, workspace, target),
            } for layout in result.layouts],
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(document, indent=1) + "\n")
        print(f"written to {args.out}")


if __name__ == "__main__":
    main()
