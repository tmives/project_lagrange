import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { beforeEach, describe, expect, it } from "vitest";

import type { Coil, Quat, Scene, Vec3 } from "../src/api/types";
import { axisFromQuat, quatFromAxis } from "../src/state/geometry";
import {
  ampereTurns,
  autoSliceHalfExtent,
  defaultCoil,
  geometryProblem,
  isFilament,
  sceneHalfSize,
  slicePlane,
  traceBounds,
  withCoilDrive,
  withCoilGeometry,
  workspaceLattice,
} from "../src/state/scene";
import { DEFAULT_VIEW, useApp } from "../src/state/store";

function coil(id: string, position: Vec3 = [0, 0, 0], quat: Quat = [0, 0, 0, 1]): Coil {
  return {
    id,
    name: `Coil ${id}`,
    geometry: {
      position_m: position,
      orientation_quat_xyzw: quat,
      inner_radius_m: 0.03,
      outer_radius_m: 0.05,
      length_m: 0.03,
      turns: 200,
      fill_factor: 0.6,
    },
    drive: { current_A: 3, polarity: 1, enabled: true },
  };
}

function scene(coils: Coil[] = [coil("c1")], drive_mode: Scene["drive_mode"] = null): Scene {
  return {
    schema_version: 1,
    workspace: { bounds_m: [[-0.0508, -0.0508, -0.0508], [0.0508, 0.0508, 0.0508]], grid_spacing_m: 0.0127, ball_clearance_m: 0.003, coil_keepout_m: 0.005 },
    coils,
    drive_mode,
  };
}

describe("axis and quaternion", () => {
  it("round-trips arbitrary axes", () => {
    const axes: Vec3[] = [[0, 0, 1], [0, 0, -1], [1, 0, 0], [0, -1, 0], [1, 2, 3], [-0.2, 0.1, -0.9], [0, 1e-9, 1]];
    for (const axis of axes) {
      const n = Math.hypot(...axis);
      const back = axisFromQuat(quatFromAxis(axis)!);
      back.forEach((component, k) => expect(component).toBeCloseTo(axis[k]! / n, 12));
    }
  });

  it("rejects the zero vector", () => {
    expect(quatFromAxis([0, 0, 0])).toBeNull();
    expect(quatFromAxis([Number.NaN, 0, 1])).toBeNull();
  });

  it("agrees with the engine's convention (golden fixture coil tilted to (1, 1, 0.5))", () => {
    const path = resolve(__dirname, "../../engine/tests/golden/fixtures.json");
    const fixtures = JSON.parse(readFileSync(path, "utf8")) as {
      cases: { name: string; coils: { name: string; geometry: { orientation_quat_xyzw: Quat } }[] }[];
    };
    const tilted = fixtures.cases.find((c) => c.name === "mixed")!.coils.find((c) => c.name === "tilted")!;
    const engineQuat = tilted.geometry.orientation_quat_xyzw;
    const ours = quatFromAxis([1, 1, 0.5])!;
    ours.forEach((component, k) => expect(component).toBeCloseTo(engineQuat[k]!, 12));
    axisFromQuat(engineQuat).forEach((component, k) => expect(component).toBeCloseTo([1, 1, 0.5][k]! / 1.5, 12));
  });

  it("tolerates unnormalised quaternions", () => {
    axisFromQuat([0, 0, 0, -2]).forEach((component, k) => expect(component).toBeCloseTo([0, 0, 1][k]!, 12));
  });
});

describe("scene extents and slice plane", () => {
  it("fits the default single coil", () => {
    const s = scene();
    expect(sceneHalfSize(s)).toBeCloseTo(Math.hypot(0.05, 0.015), 12);
    expect(autoSliceHalfExtent(s)).toBeCloseTo(0.08, 12);
  });

  it("grows with coils outside the workspace", () => {
    const s = scene([coil("c1", [0.0708, 0, 0]), coil("c2", [0, 0, -0.0708])]);
    expect(sceneHalfSize(s)).toBeCloseTo(0.0708 + Math.hypot(0.05, 0.015), 12);
  });

  it("builds an XZ plane through the requested Y", () => {
    const plane = slicePlane(scene(), { plane: "xz", offset_m: 0.01, halfExtent_m: null, resolution: 128 });
    expect(plane).toEqual({
      origin_m: [0, 0.01, 0],
      u: [1, 0, 0],
      v: [0, 0, 1],
      half_extent_u_m: autoSliceHalfExtent(scene()),
      half_extent_v_m: autoSliceHalfExtent(scene()),
      resolution_u: 128,
      resolution_v: 128,
    });
    const xy = slicePlane(scene(), { plane: "xy", offset_m: -0.02, halfExtent_m: 0.05, resolution: 64 });
    expect(xy.origin_m).toEqual([0, 0, -0.02]);
    expect(xy.half_extent_u_m).toBe(0.05);
    expect(slicePlane(scene(), { plane: "yz", offset_m: 0, halfExtent_m: 0.05, resolution: 64 }).u).toEqual([0, 1, 0]);
  });
});

describe("arrow lattice in the workspace", () => {
  it("fills a cubic workspace with the same count on every axis", () => {
    const ws = scene().workspace;
    expect(workspaceLattice(ws, 7)).toEqual({ lower_m: ws.bounds_m[0], upper_m: ws.bounds_m[1], counts: [7, 7, 7] });
  });

  it("keeps cells near cubic in a flat workspace and never drops an axis", () => {
    const flat = { bounds_m: [[-0.1, -0.05, -0.001], [0.1, 0.05, 0.001]], grid_spacing_m: 0.01 } as Scene["workspace"];
    expect(workspaceLattice(flat, 9).counts).toEqual([9, 5, 1]);
    expect(workspaceLattice(flat, 21).counts).toEqual([21, 11, 1]);
  });
});

describe("traced region of field lines", () => {
  it("is the cube that the fitted slice spans", () => {
    expect(traceBounds(scene())).toEqual({ lower_m: [-0.08, -0.08, -0.08], upper_m: [0.08, 0.08, 0.08] });
  });

  it("follows the workspace centre and grows with the coils", () => {
    const s = scene([coil("c1", [0.0708, 0, 0])]);
    s.workspace = { ...s.workspace, bounds_m: [[0, -0.05, -0.05], [0.1, 0.05, 0.05]] };
    const half = autoSliceHalfExtent(s);
    const { lower_m, upper_m } = traceBounds(s);
    expect(lower_m).toEqual([0.05 - half, -half, -half]);
    expect(upper_m).toEqual([0.05 + half, half, half]);
  });
});

describe("scene edits", () => {
  it("are immutable and leave other coils untouched", () => {
    const before = scene([coil("c1"), coil("c2")]);
    const after = withCoilGeometry(before, "c2", { length_m: 0.02 });
    expect(before.coils[1]!.geometry.length_m).toBe(0.03);
    expect(after.coils[1]!.geometry.length_m).toBe(0.02);
    expect(after.coils[0]).toBe(before.coils[0]);
  });

  it("hand edits of polarity or enabled turn a drive mode into custom; current edits do not", () => {
    const cube = scene([coil("c1"), coil("c2")], "gradient");
    expect(withCoilDrive(cube, "c1", { current_A: 1 }).drive_mode).toBe("gradient");
    expect(withCoilDrive(cube, "c1", { polarity: -1 }).drive_mode).toBe("custom");
    expect(withCoilDrive(cube, "c1", { enabled: false }).drive_mode).toBe("custom");
    expect(withCoilDrive(scene(), "c1", { polarity: -1 }).drive_mode).toBeNull();
  });

  it("computes effective ampere-turns and recognises filaments", () => {
    const c = coil("c1");
    expect(ampereTurns(c)).toBe(600);
    expect(ampereTurns({ ...c, drive: { ...c.drive, polarity: -1 } })).toBe(-600);
    expect(isFilament(c.geometry)).toBe(false);
    expect(isFilament({ ...c.geometry, inner_radius_m: 0.04, outer_radius_m: 0.04, length_m: 0 })).toBe(true);
  });

  it("states geometry problems in the user's terms", () => {
    const g = coil("c1").geometry;
    expect(geometryProblem(g)).toBeNull();
    expect(geometryProblem({ ...g, inner_radius_m: 0.06 })).toMatch(/Outer diameter/);
    expect(geometryProblem({ ...g, inner_radius_m: 0 })).toMatch(/Inner diameter/);
    expect(geometryProblem({ ...g, turns: 1.5 })).toMatch(/Turns/);
    expect(geometryProblem({ ...g, length_m: -1 })).toMatch(/Length/);
  });

  it("new coils get unused ids", () => {
    const s = scene([coil("c1"), coil("c3")]);
    expect(defaultCoil(s).id).toBe("c4");
    expect(defaultCoil(scene([coil("c2")])).id).toBe("c3");
  });
});

describe("store", () => {
  beforeEach(() => {
    useApp.setState({ scene: null, presetId: null, selection: null, view: DEFAULT_VIEW });
    useApp.getState().setUnits({ length: "mm", field: "mT" });
    useApp.getState().loadScene(scene([coil("c1"), coil("c2")], "gradient"), "six-coil-cube");
  });

  it("changing display units leaves the scene document byte-identical", () => {
    const before = JSON.stringify(useApp.getState().scene);
    const reference = useApp.getState().scene;
    useApp.getState().setUnits({ length: "in" });
    useApp.getState().setUnits({ field: "G" });
    expect(useApp.getState().units).toEqual({ length: "in", field: "G" });
    expect(JSON.stringify(useApp.getState().scene)).toBe(before);
    expect(useApp.getState().scene).toBe(reference);
  });

  it("view settings never alter the scene document", () => {
    const reference = useApp.getState().scene;
    useApp.getState().setSliceView({ plane: "xy", scale: "linear", opacity: 0.5 });
    useApp.getState().setProbePosition([0.01, 0, 0]);
    useApp.getState().setCamera("top");
    expect(useApp.getState().scene).toBe(reference);
  });

  it("arrow settings never alter the scene document, and each placement keeps its own density", () => {
    const reference = useApp.getState().scene;
    const slice = useApp.getState().view.slice;
    expect(useApp.getState().view.arrows).toEqual(DEFAULT_VIEW.arrows);
    expect(DEFAULT_VIEW.arrows.visible).toBe(false);
    useApp.getState().setArrowView({ visible: true, scale: "linear", planeDensity: 21 });
    useApp.getState().setArrowView({ placement: "volume" });
    expect(useApp.getState().view.arrows).toEqual({
      visible: true,
      quantity: "field",
      placement: "volume",
      planeDensity: 21,
      volumeDensity: DEFAULT_VIEW.arrows.volumeDensity,
      scale: "linear",
    });
    expect(useApp.getState().view.slice).toBe(slice);
    expect(useApp.getState().scene).toBe(reference);
  });

  it("field-line settings never alter the scene document, and each kind of start point keeps its own count", () => {
    const reference = useApp.getState().scene;
    const { slice, arrows } = useApp.getState().view;
    expect(useApp.getState().view.lines).toEqual(DEFAULT_VIEW.lines);
    expect(DEFAULT_VIEW.lines).toMatchObject({ visible: false, seeding: "coils", color: "magnitude" });
    useApp.getState().setLineView({ visible: true, coilCount: 96 });
    useApp.getState().setLineView({ seeding: "slice", color: "plain" });
    expect(useApp.getState().view.lines).toEqual({
      visible: true,
      seeding: "slice",
      coilCount: 96,
      planeDensity: DEFAULT_VIEW.lines.planeDensity,
      volumeDensity: DEFAULT_VIEW.lines.volumeDensity,
      color: "plain",
    });
    expect(useApp.getState().view.slice).toBe(slice);
    expect(useApp.getState().view.arrows).toBe(arrows);
    expect(useApp.getState().scene).toBe(reference);
  });

  it("loading a scene selects its first coil and resets per-scene view state", () => {
    const s = useApp.getState();
    expect(s.selection).toEqual({ kind: "coil", id: "c1" });
    expect(s.view.slice.source).toBe("combined");
    expect(s.probePosition_m).toEqual([0, 0, 0]);
  });

  it("add, duplicate and delete keep ids unique and selection valid", () => {
    useApp.getState().addCoil();
    expect(useApp.getState().selection).toEqual({ kind: "coil", id: "c3" });
    useApp.getState().updateDrive("c3", { current_A: 1.5 });
    useApp.getState().duplicateSelected();
    const coils = useApp.getState().scene!.coils;
    expect(coils.map((c) => c.id)).toEqual(["c1", "c2", "c3", "c4"]);
    expect(coils[3]!.drive.current_A).toBe(1.5);
    expect(coils[3]!.geometry).not.toBe(coils[2]!.geometry);

    useApp.getState().setSliceView({ source: "c4" });
    useApp.getState().deleteCoil("c4");
    expect(useApp.getState().selection).toEqual({ kind: "coil", id: "c1" });
    expect(useApp.getState().view.slice.source).toBe("combined");
    for (const id of ["c1", "c2", "c3"]) useApp.getState().deleteCoil(id);
    expect(useApp.getState().scene!.coils).toEqual([]);
    expect(useApp.getState().selection).toEqual({ kind: "workspace" });
  });

  it("an error drops the previous result instead of leaving it on screen", () => {
    const { setResult } = useApp.getState();
    setResult("probe", { data: { units: "T" } as never, status: "ready", error: null });
    setResult("probe", { data: null, status: "error", error: "Coil 1: invalid" });
    expect(useApp.getState().results.probe).toEqual({ data: null, status: "error", error: "Coil 1: invalid" });
    expect(useApp.getState().results.slice.status).toBe("idle");
  });
});
