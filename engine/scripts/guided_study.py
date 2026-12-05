"""Run the guided design on a preset: the smallest coils that hold the ball within a watt budget.

    uv run python engine/scripts/guided_study.py --preset six --mode size
    uv run python engine/scripts/guided_study.py --preset six --mode size_each --out study/six-each.json
    uv run python engine/scripts/guided_study.py --preset eight --mode layout_then_size --budget 100
    uv run python engine/scripts/guided_study.py --preset eight --mode joint --amps 6 --volts 24
    uv run python engine/scripts/guided_study.py --preset six --mode size --workspace sphere

The default workspace (4 in cube, or with `--workspace sphere` the sphere
of that diameter) and ball (12.7 mm N42, free to turn) are used, with the
coils of the six-coil cube or of the eight coils at the corners. `--mode`
is what the two switches of the Optimise panel choose: `size` and
`size_each` keep the layout of the preset, `layout_then_size` and `joint`
search it. A current or a voltage that is not given is left open, and each
design says what it needs.

The designs found are printed with what they meet, their volume, their
power in the warm copper and their windings, and written to `--out` as
JSON, each also as a scene document that the app opens.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from pathlib import Path

from layout_study import EFFORT, WORKSPACES, card_line, scene_document

from fluxlab_engine import (
    GUIDED_MODES,
    DriveLimits,
    GuidedProgress,
    GuidedSettings,
    HeatModel,
    HoldLimits,
    MagneticSphere,
    SearchSettings,
    ShapeRange,
    guided_design,
    presets,
    winding_report,
)

PRESETS = {"six": (presets.six_coil_cube, 2), "eight": (presets.eight_coil_corners, 0)}


def span(text: str) -> tuple[float, float]:
    low, _, high = text.partition(":")
    return float(low) * 1e-3, float(high or low) * 1e-3


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--preset", choices=sorted(PRESETS), default="six")
    parser.add_argument("--workspace", choices=sorted(WORKSPACES), default="box",
                        help="the default 4 in cube, or the sphere of that diameter; the preset's coils stand "
                             "around the cube either way")
    parser.add_argument("--mode", choices=GUIDED_MODES, default="size")
    parser.add_argument("--budget", type=float, default=100.0, help="watt budget [W]; 0: none")
    parser.add_argument("--amps", type=float, help="largest current of a driver channel [A]; default: open")
    parser.add_argument("--volts", type=float, help="largest steady voltage across a coil [V]; default: open")
    parser.add_argument("--peak-ratio", type=float, default=1.5)
    parser.add_argument("--inner", type=span, default=span("10:50"), metavar="LOW:HIGH", help="inner radius [mm]")
    parser.add_argument("--build", type=span, default=span("8:50"), metavar="LOW:HIGH", help="radial build [mm]")
    parser.add_argument("--length", type=span, default=span("10:70"), metavar="LOW:HIGH", help="[mm]")
    parser.add_argument("--wire", choices=("awg", "ideal"), default="awg")
    parser.add_argument("--reserve", type=float, default=0.5, help="force reserve asked for [x weight]; 0: none")
    parser.add_argument("--nodes", type=int, default=7, help="nodes per side of the lattice")
    parser.add_argument("--fine-nodes", type=int, default=9, help="nodes per side of the check; 0: no check")
    parser.add_argument("--effort", choices=sorted(EFFORT), default="quick")
    parser.add_argument("--results", type=int, default=3)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=min(os.cpu_count() or 1, 8))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    make, on_axis = PRESETS[args.preset]
    scene = make(workspace=WORKSPACES[args.workspace]())
    target = MagneticSphere("Ball", scene.workspace.center)
    heat = HeatModel()
    guided = GuidedSettings(
        search_poses=args.mode in ("layout_then_size", "joint"), identical=args.mode in ("size", "layout_then_size"),
        power_budget=args.budget or None, drive=DriveLimits(args.amps, args.volts, args.peak_ratio),
        shapes=ShapeRange(args.inner, args.build, args.length), wire=args.wire, count=len(scene.coils),
        symmetry="rot4", on_axis=on_axis)
    islands, population, generations, polish = EFFORT[args.effort]
    fine = (args.fine_nodes,) * 3 if args.fine_nodes else None
    settings = SearchSettings(
        counts=(args.nodes,) * 3, fine_counts=fine, reserve_requirement=args.reserve, heat=heat, islands=islands,
        population=population, generations=generations, polish_evaluations=polish, results=args.results,
        seed=args.seed, workers=args.workers)

    shown = [-1.0]

    def progress(at: GuidedProgress) -> None:
        if at.fraction - shown[0] < 0.1 and at.fraction < 1:
            return
        shown[0] = at.fraction
        best = "" if at.best is None or at.best.volume is None else f", best {at.best.volume * 1e6:.0f} cm3"
        print(f"  phase {at.phase}/{at.phases} {at.key:<6} {at.fraction:5.0%}  {at.evaluations} tried{best}",
              flush=True)

    started = time.perf_counter()
    found = guided_design(scene.workspace, target, scene.coils, guided, settings, seeds=[scene.coils],
                          reference=scene.coils, reference_limits=HoldLimits(5.0), progress=progress)
    elapsed = time.perf_counter() - started
    print(f"{found.mode}: {found.result.evaluations} designs tried in {elapsed:.0f} s, symmetry {found.symmetry}, "
          f"{found.shapes} sizes")

    reference = found.result.scored_reference
    if reference is not None:
        print(f"scene as it is: {reference.meets}, {reference.volume * 1e6:.0f} cm3, "
              f"{reference.supply_power:.1f} W warm at 5 A")
    designs = []
    for k, design in enumerate(found.result.layouts):
        report = winding_report(design.coils, design.limits, heat)
        peak = design.limits.peak_current or design.limits.max_current
        print(f"design {k + 1}: {design.meets}, {design.volume * 1e6:.0f} cm3, {report.copper_mass:.2f} kg copper, "
              f"{design.supply_power:.1f} W warm, drivers {design.limits.max_current:.2f} A continuous, "
              f"{peak:.2f} A and {report.driver.resistive_voltage:.1f} V peak")
        print(f"    {card_line(design.scorecard)}")
        if design.fine is not None:
            print(f"    check on {args.fine_nodes}^3: held {design.fine.n_feasible}/{design.fine.n_positions}")
        sizes = sorted({(round(2e3 * c.inner_radius, 1), round(2e3 * c.outer_radius, 1), round(1e3 * c.length, 1),
                         c.turns) for c in design.coils})
        for bore, outer, length, turns in sizes:
            print(f"    bore {bore} mm, outer {outer} mm, length {length} mm, {turns} turns")
        designs.append({
            "meets": design.meets, "volume_m3": design.volume, "copper_mass_kg": report.copper_mass,
            "supply_power_W": design.supply_power if math.isfinite(design.supply_power) else None,
            "continuous_current_A": design.limits.max_current, "peak_current_A": peak,
            "peak_voltage_V": report.driver.resistive_voltage,
            "held": [design.scorecard.n_feasible, design.scorecard.n_positions],
            "check_held": None if design.fine is None else [design.fine.n_feasible, design.fine.n_positions],
            "scene": scene_document(design.coils, scene.workspace, target),
        })
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"mode": found.mode, "arguments": {k: str(v) for k, v in vars(args).items()},
                                        "evaluations": found.result.evaluations, "elapsed_s": elapsed,
                                        "designs": designs}, indent=2) + "\n")
        print(f"written to {args.out}")


if __name__ == "__main__":
    main()
