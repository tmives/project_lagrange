import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { beforeEach, describe, expect, it } from "vitest";

import type { BoxWorkspace, Coil, Quat, Scene, SphereWorkspace, Vec3 } from "../src/api/types";
import { axisFromQuat, quatFromAxis } from "../src/state/geometry";
import {
  ampereTurns,
  autoSliceHalfExtent,
  defaultCoil,
  geometryProblem,
  isFilament,
  layoutKey,
  regionSize,
  regionsKey,
  sceneHalfSize,
  sizeLabel,
  slicePlane,
  traceBounds,
  withCoilDrive,
  withCoilGeometry,
  withWorkspace,
  withWorkspaceSettings,
  workspaceBounds,
  workspaceCenter,
  workspaceLattice,
  workspaceSeeds,
  workspaceSize,
  workspaceWithShape,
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
    workspace: { shape: "box", bounds_m: [[-0.0508, -0.0508, -0.0508], [0.0508, 0.0508, 0.0508]], grid_spacing_m: 0.0127, ball_clearance_m: 0.003, coil_keepout_m: 0.005 },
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
    const ws = scene().workspace as BoxWorkspace;
    expect(workspaceLattice(ws, 7)).toEqual({ lower_m: ws.bounds_m[0], upper_m: ws.bounds_m[1], counts: [7, 7, 7] });
  });

  it("keeps cells near cubic in a flat workspace and never drops an axis", () => {
    const flat = {
      shape: "box",
      bounds_m: [[-0.1, -0.05, -0.001], [0.1, 0.05, 0.001]],
      grid_spacing_m: 0.01,
    } as Scene["workspace"];
    expect(workspaceLattice(flat, 9).counts).toEqual([9, 5, 1]);
    expect(workspaceLattice(flat, 21).counts).toEqual([21, 11, 1]);
  });
});

describe("workspace shape", () => {
  const SPHERE: SphereWorkspace = {
    shape: "sphere",
    center_m: [0.01, 0, -0.02],
    radius_m: 0.04,
    grid_spacing_m: 0.0127,
    ball_clearance_m: 0.002,
    coil_keepout_m: 0.004,
  };

  it("has the bounds, the centre and the size of the cube around a sphere", () => {
    const [lower, upper] = workspaceBounds(SPHERE);
    lower.forEach((v, k) => expect(v).toBeCloseTo([-0.03, -0.04, -0.06][k]!, 12));
    upper.forEach((v, k) => expect(v).toBeCloseTo([0.05, 0.04, 0.02][k]!, 12));
    expect(workspaceCenter(SPHERE)).toEqual([0.01, 0, -0.02]);
    workspaceSize(SPHERE).forEach((v) => expect(v).toBeCloseTo(0.08, 12));
    const box = scene().workspace as BoxWorkspace;
    expect(workspaceBounds(box)).toBe(box.bounds_m);
    expect(regionSize({ shape: "sphere", center_m: [0, 0, 0], radius_m: 0.04145 })).toEqual([0.0829, 0.0829, 0.0829]);
    expect(regionSize({ shape: "box", lower_m: [-0.01, 0, 0], upper_m: [0.03, 0.02, 0.01] })).toEqual([0.04, 0.02, 0.01]);
  });

  it("says its size in words", () => {
    expect(sizeLabel(scene().workspace, "mm")).toBe("101.6 × 101.6 × 101.6 mm");
    expect(sizeLabel(SPHERE, "mm")).toBe("sphere ⌀ 80 mm");
    expect(sizeLabel({ ...SPHERE, radius_m: 0.0508 }, "in")).toBe("sphere ⌀ 4 in");
    expect(sizeLabel({ shape: "sphere", center_m: [0, 0, 0], radius_m: 0.04145 }, "mm")).toBe("sphere ⌀ 82.9 mm");
    expect(sizeLabel({ shape: "box", lower_m: [-0.0558, -0.0558, -0.0558], upper_m: [0.0558, 0.0558, 0.0558] }, "mm")).toBe(
      "111.6 × 111.6 × 111.6 mm",
    );
  });

  it("turns a box into the largest sphere inside it and a sphere into the cube around it", () => {
    const box = scene().workspace;
    const sphere = workspaceWithShape(box, "sphere");
    expect(sphere).toEqual({
      shape: "sphere",
      center_m: [0, 0, 0],
      radius_m: 0.0508,
      grid_spacing_m: 0.0127,
      ball_clearance_m: 0.003,
      coil_keepout_m: 0.005,
    });
    // A cube comes back as it was, and asking for the shape it has changes nothing.
    expect(workspaceWithShape(sphere, "box")).toEqual(box);
    expect(workspaceWithShape(box, "box")).toBe(box);
    expect(workspaceWithShape(sphere, "sphere")).toBe(sphere);

    const slab: BoxWorkspace = { ...(box as BoxWorkspace), bounds_m: [[-0.05, -0.02, 0], [0.07, 0.04, 0.03]] };
    const inside = workspaceWithShape(slab, "sphere") as SphereWorkspace;
    expect(inside.center_m).toEqual([0.01, 0.01, 0.015]);
    expect(inside.radius_m).toBe(0.015);
    expect((workspaceWithShape(SPHERE, "box") as BoxWorkspace).bounds_m).toEqual([
      [-0.03, -0.04, -0.06],
      [0.05, 0.04, 0.02],
    ]);
    expect(workspaceWithShape(SPHERE, "box")).toMatchObject({ ball_clearance_m: 0.002, coil_keepout_m: 0.004 });
  });

  it("edits the workspace without touching the rest of the scene", () => {
    const before = scene([coil("c1")]);
    const after = withWorkspace(before, SPHERE);
    expect(after.workspace).toBe(SPHERE);
    expect(after.coils).toBe(before.coils);
    expect(withWorkspace(before, before.workspace)).toBe(before);
    const wider = withWorkspaceSettings(after, { coil_keepout_m: 0.01 });
    expect(wider.workspace).toEqual({ ...SPHERE, coil_keepout_m: 0.01 });
    expect(after.workspace.coil_keepout_m).toBe(0.004);
  });

  it("recomputes maps and regions when the shape or the extent changes, not when the grid does", () => {
    const boxed: Scene = {
      ...scene([coil("c1")]),
      target: { name: "Ball", position_m: [0, 0, 0], diameter_m: 0.0127, remanence_T: 1.3, density_kg_m3: 7500 },
    };
    const round = withWorkspace(boxed, workspaceWithShape(boxed.workspace, "sphere"));
    const limits = { max_current_A: 5, min_field_T: 5e-4 };
    expect(layoutKey(round, limits)).not.toBe(layoutKey(boxed, limits));
    expect(regionsKey(round)).not.toBe(regionsKey(boxed));
    const smaller = withWorkspace(round, { ...(round.workspace as SphereWorkspace), radius_m: 0.04 });
    expect(layoutKey(smaller, limits)).not.toBe(layoutKey(round, limits));
    expect(regionsKey(smaller)).not.toBe(regionsKey(round));
    const moved = withWorkspace(round, { ...(round.workspace as SphereWorkspace), center_m: [0, 0, 0.01] });
    expect(regionsKey(moved)).not.toBe(regionsKey(round));
    const regridded = withWorkspaceSettings(round, { grid_spacing_m: 0.02 });
    expect(layoutKey(regridded, limits)).toBe(layoutKey(round, limits));
    expect(regionsKey(regridded)).toBe(regionsKey(round));
  });

  it("fills the cube around a sphere with the arrow lattice and starts lines only inside the sphere", () => {
    const { lower_m, upper_m, counts } = workspaceLattice(SPHERE, 6);
    expect(counts).toEqual([6, 6, 6]);
    lower_m.forEach((v, k) => expect(v).toBeCloseTo([-0.03, -0.04, -0.06][k]!, 12));
    upper_m.forEach((v, k) => expect(v).toBeCloseTo([0.05, 0.04, 0.02][k]!, 12));

    expect(workspaceSeeds(scene().workspace, 4)).toEqual({ kind: "box", box: workspaceLattice(scene().workspace, 4) });
    const seeds = workspaceSeeds(SPHERE, 6);
    if (seeds.kind !== "points") throw new Error("expected points");
    // 6 x 6 x 6 cell centres, of which those within 40 mm of the centre.
    expect(seeds.points_m.length).toBe(136);
    for (const [x, y, z] of seeds.points_m) {
      expect(Math.hypot(x - 0.01, y, z + 0.02)).toBeLessThanOrEqual(0.04);
    }
    // One start point in a sphere is its centre.
    const one = workspaceSeeds(SPHERE, 1);
    expect(one.kind === "points" && one.points_m.length).toBe(1);
    if (one.kind === "points") one.points_m[0]!.forEach((v, k) => expect(v).toBeCloseTo(SPHERE.center_m[k]!, 12));
  });
});

describe("traced region of field lines", () => {
  it("is the cube that the fitted slice spans", () => {
    expect(traceBounds(scene())).toEqual({ lower_m: [-0.08, -0.08, -0.08], upper_m: [0.08, 0.08, 0.08] });
  });

  it("follows the workspace centre and grows with the coils", () => {
    const s = scene([coil("c1", [0.0708, 0, 0])]);
    s.workspace = { ...(s.workspace as BoxWorkspace), bounds_m: [[0, -0.05, -0.05], [0.1, 0.05, 0.05]] };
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
