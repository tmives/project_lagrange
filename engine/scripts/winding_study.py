"""Search for a coil layout together with the shape of its windings, and write down how to wind it.

    uv run python engine/scripts/winding_study.py --start examples/layouts/eight-coils-8A.json \\
        --symmetry rot4 --continuous 5 --peak 7.5 --inner 15:45 --build 10:45 --length 15:60 --out study/8.json
    uv run python engine/scripts/winding_study.py --start study/8.json --symmetry rot4 --per-set ...
    uv run python engine/scripts/winding_study.py --start study/8.json --score-only --check-nodes 9

The default workspace (4 in cube) and ball (12.7 mm N42, free to turn) are
used. Every candidate's coils are wound by the winding rule: as many turns
of the best wire gauge as the heat limit and the room in the section allow
at the continuous current, which is the current limit of the hold; the
force reserve is taken within the peak current. A dimension given as one
number is kept; given as LOW:HIGH [mm] it is searched.

The designs found are printed with their scorecards and winding specs, and
written to `--out` as JSON with the settings they were found with, each
also as a scene document that the app opens. With `--score-only` nothing
is searched: the first starting layout is scored as it is wound.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import time
from pathlib import Path

import numpy as np
from layout_study import EFFORT, card_line, card_summary, scene_document

from fluxlab_engine import (
    CircularCoil,
    DesignSpace,
    HeatModel,
    LayoutSpace,
    MagneticSphere,
    Pose,
    Scorecard,
    SearchProgress,
    SearchSettings,
    ShapeRange,
    Winding,
    WindingReport,
    WindingRule,
    Workspace,
    hold_map,
    optimise_layout,
    region_grid,
    winding_report,
)
from fluxlab_engine.presets import six_coil_cube


def coils_of(document: dict) -> tuple[CircularCoil, ...]:
    """The coils of a scene document, as they are wound in it."""
    out = []
    for c in document["coils"]:
        g = c["geometry"]
        out.append(CircularCoil(c["name"], Pose.from_quat(g["position_m"], g["orientation_quat_xyzw"]),
                                g["inner_radius_m"], g["outer_radius_m"], g["length_m"], g["turns"],
                                c["drive"]["current_A"], 1, True, g["fill_factor"]))
    return tuple(out)


def span(text: str) -> tuple[float, float]:
    low, _, high = text.partition(":")
    return float(low) * 1e-3, float(high or low) * 1e-3


def heat_summary(card: Scorecard) -> dict:
    rise = card.temperature_rise
    return {"worst_rise_K": float(rise.worst) if rise.count and math.isfinite(rise.worst) else None,
            "median_rise_K": float(rise.median) if rise.count and math.isfinite(rise.median) else None,
            "n_over_temperature": card.n_over_temperature}


def full_summary(card: Scorecard) -> dict:
    return {**card_summary(card), **heat_summary(card)}


def full_line(card: Scorecard) -> str:
    rise = card.temperature_rise
    return (f"{card_line(card)}, hottest coil +{rise.worst:.1f} K (median +{rise.median:.1f} K), "
            f"over the heat limit at {card.n_over_temperature}")


def spec_summary(report: WindingReport) -> dict:
    driver = report.driver
    return {
        "limits": {"continuous_current_A": report.limits.max_current, "peak_current_A": report.limits.reserve_current},
        "heat": {"film_coefficient_W_m2K": report.heat.film_coefficient, "ambient_C": report.heat.ambient,
                 "max_rise_K": report.heat.max_rise},
        "driver": {"channels": driver.channels, "bipolar": driver.bipolar,
                   "continuous_current_A": driver.continuous_current, "peak_current_A": driver.peak_current,
                   "resistive_voltage_V": driver.resistive_voltage, "supply_voltage_V": driver.supply_voltage,
                   "supply_suggested": driver.supply_suggested, "peak_power_W": driver.peak_power,
                   "ampere_turn_rate_A_per_s": driver.ampere_turn_rate},
        "copper_mass_kg": report.copper_mass,
        "coils": [{
            "name": s.name, "inner_diameter_m": 2 * s.inner_radius, "outer_diameter_m": 2 * s.outer_radius,
            "length_m": s.length, "turns": s.turns, "awg": s.awg, "awg_exact": s.awg_exact,
            "wire_diameter_m": s.wire_diameter, "fill_factor": s.fill_factor, "layers": s.layers,
            "turns_per_layer": s.turns_per_layer, "wire_length_m": s.wire_length, "copper_mass_kg": s.copper_mass,
            "resistance_ohm": s.resistance, "resistance_hot_ohm": s.resistance_hot, "inductance_H": s.inductance,
            "time_constant_s": s.time_constant, "continuous_current_A": s.continuous_current,
            "continuous_ampere_turns": s.continuous_ampere_turns, "continuous_power_W": s.continuous_power,
            "hold_rise_K": s.hold_rise if math.isfinite(s.hold_rise) else None,
            "peak_ampere_turns": s.peak_ampere_turns, "peak_voltage_V": s.peak_voltage,
            "peak_power_W": s.peak_power, "ampere_turn_rate_A_per_s": s.ampere_turn_rate,
        } for s in report.coils],
    }


def print_spec(report: WindingReport) -> None:
    driver = report.driver
    seen = set()
    for s in report.coils:
        key = (round(s.inner_radius, 7), round(s.outer_radius, 7), round(s.length, 7), s.turns)
        same = [o.name for o in report.coils
                if (round(o.inner_radius, 7), round(o.outer_radius, 7), round(o.length, 7), o.turns) == key]
        if key in seen:
            continue
        seen.add(key)
        gauge = "wire outside the table" if s.awg is None else f"AWG {s.awg}" + ("" if s.awg_exact else " (nearest)")
        print(f"    {', '.join(same)}:")
        print(f"      ID {2e3 * s.inner_radius:.1f} mm, OD {2e3 * s.outer_radius:.1f} mm, "
              f"length {1e3 * s.length:.1f} mm; {s.turns} turns of {gauge} ({1e3 * s.wire_diameter:.3f} mm), "
              f"fill {s.fill_factor:.3f}, about {s.layers:.1f} layers of {s.turns_per_layer:.1f}")
        print(f"      {s.wire_length:.1f} m of wire, {1e3 * s.copper_mass:.0f} g copper; R {s.resistance:.3f} ohm "
              f"(20 C), {s.resistance_hot:.3f} ohm warm; L {1e3 * s.inductance:.2f} mH, L/R "
              f"{1e3 * s.time_constant:.1f} ms")
        print(f"      heat limit {s.continuous_current:.2f} A = {s.continuous_ampere_turns:.0f} A turns at "
              f"{s.continuous_power:.1f} W; at the hold limit {s.hold_current:g} A it settles +{s.hold_rise:.1f} K; "
              f"peak {s.peak_current:g} A = {s.peak_ampere_turns:.0f} A turns, {s.peak_voltage:.2f} V, "
              f"{s.peak_power:.1f} W; {s.ampere_turn_rate / 1e3:.0f} kA turns/s from {s.supply_voltage:g} V")
    print(f"    drivers: {driver.channels} bipolar channels, {driver.continuous_current:g} A continuous, "
          f"{driver.peak_current:g} A peak, resistive voltage {driver.resistive_voltage:.2f} V, supply "
          f"{driver.supply_voltage:g} V{' (suggested)' if driver.supply_suggested else ''}, at most "
          f"{driver.peak_power:.0f} W; copper {report.copper_mass:.2f} kg")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", type=Path, action="append", required=True,
                        help="a saved scene, or a file written by --out: the search starts from its layouts")
    parser.add_argument("--symmetry", default="none")
    parser.add_argument("--on-axis", type=int, default=0)
    parser.add_argument("--continuous", type=float, default=5.0, help="continuous driver current [A]")
    parser.add_argument("--peak", type=float, help="peak driver current [A]; default: the continuous current")
    parser.add_argument("--inner", type=span, default=span("30"), metavar="MM or LOW:HIGH", help="inner radius")
    parser.add_argument("--build", type=span, default=span("20"), metavar="MM or LOW:HIGH",
                        help="radial build: outer minus inner radius")
    parser.add_argument("--length", type=span, default=span("30"), metavar="MM or LOW:HIGH")
    parser.add_argument("--per-set", action="store_true", help="one shape per set of coils instead of one for all")
    parser.add_argument("--wire", choices=("awg", "ideal"), default="awg")
    parser.add_argument("--max-fill", type=float, default=0.6)
    parser.add_argument("--budget", type=float, help="ampere-turn budget per coil at the peak current")
    parser.add_argument("--film", type=float, default=HeatModel().film_coefficient, help="[W/(m^2 K)]")
    parser.add_argument("--ambient", type=float, default=HeatModel().ambient, help="[deg C]")
    parser.add_argument("--max-rise", type=float, default=HeatModel().max_rise, help="[K]")
    parser.add_argument("--supply", type=float, help="supply voltage [V]; default: suggested")
    parser.add_argument("--reserve", type=float, default=0.5, help="force reserve asked for [x weight]; 0: none")
    parser.add_argument("--nodes", type=int, default=5, help="nodes per side of the lattice")
    parser.add_argument("--fine-nodes", type=int, default=7, help="nodes per side of the check; 0: no check")
    parser.add_argument("--check-nodes", type=int, action="append", default=[],
                        help="score the designs on this lattice as well (no reserve, no jumps); may be repeated")
    parser.add_argument("--max-standoff", type=float, default=60.0, help="[mm]")
    parser.add_argument("--effort", choices=sorted(EFFORT), default="standard")
    parser.add_argument("--islands", type=int)
    parser.add_argument("--population", type=int)
    parser.add_argument("--generations", type=int)
    parser.add_argument("--polish", type=int)
    parser.add_argument("--results", type=int, default=3)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=min(os.cpu_count() or 1, 8))
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    workspace = Workspace.cube()
    target = MagneticSphere("Ball", workspace.center)
    heat = HeatModel(args.film, args.ambient, args.max_rise)
    rule = WindingRule(args.continuous, args.peak, args.max_fill, heat, args.wire, args.budget)
    limits = rule.limits()
    islands, population, generations, polish = EFFORT[args.effort]
    settings = SearchSettings(
        counts=(args.nodes,) * 3, limits=limits, reserve_requirement=args.reserve,
        fine_counts=(args.fine_nodes,) * 3 if args.fine_nodes else None,
        islands=args.islands or islands, population=args.population or population,
        generations=generations if args.generations is None else args.generations,
        polish_evaluations=polish if args.polish is None else args.polish,
        results=args.results, seed=args.seed, workers=args.workers, heat=heat)

    seeds = []
    for path in args.start:
        document = json.loads(path.read_text())
        scenes = [layout["scene"] for layout in document["layouts"]] if "layouts" in document else [document]
        seeds += [coils_of(scene) for scene in scenes]
    count = len(seeds[0])
    seeds = [coils for coils in seeds if len(coils) == count]

    def checks(coils) -> dict[int, Scorecard]:
        return {n: hold_map(coils, target, region_grid(workspace, target.radius, (n,) * 3), limits,
                            detect_jumps=False, heat=heat).scorecard(args.reserve) for n in args.check_nodes}

    def report_of(coils) -> WindingReport:
        return winding_report(coils, limits, heat, args.supply)

    if args.score_only:
        coils = seeds[0]
        started = time.perf_counter()
        card = hold_map(coils, target, region_grid(workspace, target.radius, settings.counts), limits,
                        reserve=args.reserve > 0, reserve_stride=settings.reserve_stride, heat=heat).scorecard(
                            args.reserve)
        print(f"{count} coils as wound, {limits.max_current:g} A continuous, {limits.reserve_current:g} A peak "
              f"({time.perf_counter() - started:.0f} s)")
        print(f"  on {args.nodes}^3: {full_line(card)}")
        extra = checks(coils)
        for n, other in extra.items():
            print(f"  on {n}^3: {full_line(other)}")
        print_spec(report_of(coils))
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps({
                "scorecard": full_summary(card), "checks": {str(n): full_summary(c) for n, c in extra.items()},
                "winding": spec_summary(report_of(coils)), "scene": scene_document(coils, workspace, target),
            }, indent=1) + "\n")
            print(f"written to {args.out}")
        return

    layout = LayoutSpace(workspace, (Winding(),) * count, args.symmetry, args.on_axis,
                         max_standoff=args.max_standoff * 1e-3)
    shapes = ShapeRange(args.inner, args.build, args.length)
    space = DesignSpace(layout, rule, shapes, args.per_set)
    usable = sum(space.encode(coils) is not None for coils in seeds)
    print(f"{count} coils, symmetry {args.symmetry}, {args.on_axis} on the axis: {space.size} variables "
          f"({', '.join(shapes.varied) or 'no'} of {space.groups} shape{'s' if space.groups > 1 else ''} varied); "
          f"{usable} of {len(seeds)} starting layouts fit")
    print(f"lattice {args.nodes}^3, {limits.max_current:g} A continuous, {limits.reserve_current:g} A peak, reserve "
          f"{args.reserve:g} x weight; heat limit +{heat.max_rise:g} K at {heat.film_coefficient:g} W/(m^2 K); "
          f"{args.wire} wire, fill <= {args.max_fill:g}; {settings.islands} starts x {settings.population} x "
          f"{settings.generations} generations, polish {settings.polish_evaluations}; {args.workers} workers")

    started = time.perf_counter()

    def progress(at: SearchProgress) -> None:
        if not at.improved or at.best is None:
            return
        best = at.best
        print(f"  {time.perf_counter() - started:7.1f} s  {at.stage:6s} start {at.island} generation "
              f"{at.generation:3d}: held {best.n_held}/{best.n_positions}, {best.worst_power:.2f} W, "
              f"peak {best.worst_peak:.2f} A, reserve short {best.n_reserve_short}/{best.n_reserve_checked}",
              flush=True)

    cube = six_coil_cube(workspace=workspace).coils
    result = optimise_layout(space, target, settings, seeds=seeds, reference=cube, progress=progress)
    print(f"{result.evaluations} designs scored in {result.seconds:.0f} s")
    written = []
    for k, found in enumerate(result.layouts):
        print(f"design {k + 1}: {full_line(found.scorecard)}")
        if found.fine is not None:
            print(f"    on {args.fine_nodes}^3: {full_line(found.fine)}")
        extra = checks(found.coils)
        for n, other in extra.items():
            print(f"    on {n}^3: {full_line(other)}")
        print(f"    clearance to the keep-out {found.check.keepout.min() * 1e3:.2f} mm, least gap between windings "
              f"{found.check.gap * 1e3:.2f} mm, rules kept: {found.check.ok}")
        for coil in found.coils:
            position = ", ".join(f"{v * 1e3:7.1f}" for v in coil.pose.position)
            axis = ", ".join(f"{v:6.3f}" for v in coil.axis)
            print(f"      {coil.name}: centre ({position}) mm, axis ({axis})")
        report = report_of(found.coils)
        print_spec(report)
        written.append({
            "scorecard": full_summary(found.scorecard),
            "fine": None if found.fine is None else full_summary(found.fine),
            "checks": {str(n): full_summary(c) for n, c in extra.items()},
            "keepout_clearance_m": float(found.check.keepout.min()),
            "gap_m": float(found.check.gap) if np.isfinite(found.check.gap) else None,
            "rules_kept": found.check.ok,
            "winding": spec_summary(report),
            "scene": scene_document(found.coils, workspace, target),
        })

    if args.out is not None:
        document = {
            "settings": {
                "coils": count, "symmetry": args.symmetry, "on_axis": args.on_axis,
                "continuous_current_A": limits.max_current, "peak_current_A": limits.reserve_current,
                "min_field_T": limits.min_field, "reserve_requirement": args.reserve,
                "inner_radius_m": list(args.inner), "build_m": list(args.build), "length_m": list(args.length),
                "per_set": args.per_set, "wire": args.wire, "max_fill": args.max_fill,
                "max_ampere_turns": args.budget, "film_coefficient_W_m2K": heat.film_coefficient,
                "ambient_C": heat.ambient, "max_rise_K": heat.max_rise, "counts": list(settings.counts),
                "fine_counts": None if settings.fine_counts is None else list(settings.fine_counts),
                "max_standoff_m": args.max_standoff * 1e-3, "islands": settings.islands,
                "population": settings.population, "generations": settings.generations,
                "polish_evaluations": settings.polish_evaluations, "seed": settings.seed,
            },
            "evaluations": result.evaluations,
            "seconds": result.seconds,
            "layouts": written,
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(document, indent=1) + "\n")
        print(f"written to {args.out}")


if __name__ == "__main__":
    main()
