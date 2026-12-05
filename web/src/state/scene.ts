// Pure functions over the scene document (SI). No React, no three.js.
import type {
  Bounds,
  Box,
  Coil,
  CoilDrive,
  CoilGeometry,
  HeatModel,
  HoldLimits,
  HoldResponse,
  MapLattice,
  Plane,
  Region,
  Scene,
  Seeds,
  Target,
  Vec3,
  Workspace,
  WorkspaceShape,
} from "../api/types";
import { formatLength, type LengthUnit } from "../units/units";

export type SlicePlaneName = "xy" | "xz" | "yz";

const PLANE_AXES: Record<SlicePlaneName, { u: Vec3; v: Vec3; normalAxis: 0 | 1 | 2 }> = {
  xy: { u: [1, 0, 0], v: [0, 1, 0], normalAxis: 2 },
  xz: { u: [1, 0, 0], v: [0, 0, 1], normalAxis: 1 },
  yz: { u: [0, 1, 0], v: [0, 0, 1], normalAxis: 0 },
};

export function planeNormalAxis(plane: SlicePlaneName): 0 | 1 | 2 {
  return PLANE_AXES[plane].normalAxis;
}

/**
 * [lower corner, upper corner] of the box around the workspace: the
 * workspace itself if it is a box, the cube around it if it is a sphere.
 * What views, grids and lattices of field arrows are laid out by.
 */
export function workspaceBounds(ws: Workspace): [Vec3, Vec3] {
  if (ws.shape === "box") return ws.bounds_m;
  const [x, y, z] = ws.center_m;
  const r = ws.radius_m;
  return [
    [x - r, y - r, z - r],
    [x + r, y + r, z + r],
  ];
}

export function workspaceCenter(ws: Workspace): Vec3 {
  if (ws.shape === "sphere") return [ws.center_m[0], ws.center_m[1], ws.center_m[2]];
  const [lo, hi] = ws.bounds_m;
  return [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2];
}

/** Extent along X, Y and Z of the box around the workspace. */
export function workspaceSize(ws: Workspace): Vec3 {
  const [lo, hi] = workspaceBounds(ws);
  return [hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]];
}

/** Extent along X, Y and Z of the box around a region derived from the workspace. */
export function regionSize(region: Region): Vec3 {
  if (region.shape === "sphere") return [2 * region.radius_m, 2 * region.radius_m, 2 * region.radius_m];
  const { lower_m: lo, upper_m: hi } = region;
  return [hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]];
}

/** The size of the workspace, or of a region derived from it, in words: the sides of a box, the diameter of a sphere. */
export function sizeLabel(volume: Workspace | Region, unit: LengthUnit): string {
  if (volume.shape === "sphere") return `sphere ⌀ ${formatLength(2 * volume.radius_m, unit)} ${unit}`;
  const size = "bounds_m" in volume ? workspaceSize(volume) : regionSize(volume);
  return `${size.map((side) => formatLength(side, unit)).join(" × ")} ${unit}`;
}

// Lengths are entered in millimetres or inches; a conversion should not leave binary noise in the document.
const tidy = (value: number) => Number(value.toPrecision(12));

/**
 * The workspace as a box or as a sphere, keeping its centre, its grid and
 * its margins. A box becomes the largest sphere inside it, so that nothing
 * that was clear of the box comes to be inside the sphere; a sphere becomes
 * the cube around it, which is the box the presets stand around either way.
 * A cube therefore comes back unchanged from being a sphere.
 */
export function workspaceWithShape(ws: Workspace, shape: WorkspaceShape): Workspace {
  if (ws.shape === shape) return ws;
  const { grid_spacing_m, ball_clearance_m, coil_keepout_m } = ws;
  const settings = { grid_spacing_m, ball_clearance_m, coil_keepout_m };
  if (ws.shape === "box") {
    const center = workspaceCenter(ws).map(tidy) as Vec3;
    return { shape: "sphere", center_m: center, radius_m: tidy(Math.min(...workspaceSize(ws)) / 2), ...settings };
  }
  const [lower, upper] = workspaceBounds(ws);
  return { shape: "box", bounds_m: [lower.map(tidy) as Vec3, upper.map(tidy) as Vec3], ...settings };
}

/**
 * Half-size of a cube, centred on the workspace centre, that contains the
 * workspace and every coil (each coil bounded by a sphere, so the result
 * does not depend on coil orientation).
 */
export function sceneHalfSize(scene: Scene): number {
  const center = workspaceCenter(scene.workspace);
  let half = Math.max(...workspaceSize(scene.workspace)) / 2;
  for (const coil of scene.coils) {
    const g = coil.geometry;
    const reach = Math.hypot(g.outer_radius_m, g.length_m / 2);
    for (let k = 0; k < 3; k++) {
      half = Math.max(half, Math.abs(g.position_m[k]! - center[k]!) + reach);
    }
  }
  return half;
}

/** Default slice half-extent: 1.5x the scene half-size, rounded up to 10 mm. */
export function autoSliceHalfExtent(scene: Scene): number {
  return Math.ceil((sceneHalfSize(scene) * 1.5) / 0.01 - 1e-9) * 0.01;
}

/**
 * Region in which field lines are followed: the cube that the fitted slice
 * spans, so lines and heatmap end at the same edge.
 */
export function traceBounds(scene: Scene): Bounds {
  const center = workspaceCenter(scene.workspace);
  const half = autoSliceHalfExtent(scene);
  return {
    lower_m: [center[0] - half, center[1] - half, center[2] - half],
    upper_m: [center[0] + half, center[1] + half, center[2] + half],
  };
}

export interface SliceSpec {
  plane: SlicePlaneName;
  offset_m: number;
  /** null: fit to the scene. */
  halfExtent_m: number | null;
  resolution: number;
}

/** The wire-format plane for a slice setting: a square centred on the workspace centre. */
export function slicePlane(scene: Scene, spec: SliceSpec): Plane {
  const { u, v, normalAxis } = PLANE_AXES[spec.plane];
  const origin = workspaceCenter(scene.workspace);
  origin[normalAxis] = spec.offset_m;
  const half = spec.halfExtent_m ?? autoSliceHalfExtent(scene);
  return {
    origin_m: origin,
    u,
    v,
    half_extent_u_m: half,
    half_extent_v_m: half,
    resolution_u: spec.resolution,
    resolution_v: spec.resolution,
  };
}

/**
 * Arrow lattice filling the workspace (the cube around a spherical one):
 * `density` samples along its longest side and as many along the others as
 * keeps the cells closest to cubes.
 */
export function workspaceLattice(ws: Workspace, density: number): Box {
  const size = workspaceSize(ws);
  const pitch = Math.max(...size) / density;
  const count = (k: 0 | 1 | 2) => Math.max(1, Math.round(size[k] / pitch));
  const [lower_m, upper_m] = workspaceBounds(ws);
  return { lower_m, upper_m, counts: [count(0), count(1), count(2)] };
}

/**
 * Start points of field lines filling the workspace: the centres of the
 * cells of `workspaceLattice`, and of those only the ones inside a
 * spherical workspace.
 */
export function workspaceSeeds(ws: Workspace, density: number): Seeds {
  const box = workspaceLattice(ws, density);
  if (ws.shape === "box") return { kind: "box", box };
  const points: Vec3[] = [];
  const at = (k: 0 | 1 | 2, index: number) =>
    box.lower_m[k] + ((index + 0.5) * (box.upper_m[k] - box.lower_m[k])) / box.counts[k];
  for (let iz = 0; iz < box.counts[2]; iz++) {
    for (let iy = 0; iy < box.counts[1]; iy++) {
      for (let ix = 0; ix < box.counts[0]; ix++) {
        const point: Vec3 = [at(0, ix), at(1, iy), at(2, iz)];
        const distance = Math.hypot(point[0] - ws.center_m[0], point[1] - ws.center_m[1], point[2] - ws.center_m[2]);
        if (distance <= ws.radius_m) points.push(point);
      }
    }
  }
  return { kind: "points", points_m: points };
}

export function findCoil(scene: Scene, id: string | null): Coil | undefined {
  return id === null ? undefined : scene.coils.find((c) => c.id === id);
}

function mapCoil(scene: Scene, id: string, change: (coil: Coil) => Coil): Scene {
  return { ...scene, coils: scene.coils.map((c) => (c.id === id ? change(c) : c)) };
}

export function withCoilGeometry(scene: Scene, id: string, patch: Partial<CoilGeometry>): Scene {
  return mapCoil(scene, id, (c) => ({ ...c, geometry: { ...c.geometry, ...patch } }));
}

/**
 * Drive edit. A hand edit of polarity or enabled leaves the arrangement's
 * drive mode, so a scene that had one becomes "custom". Current edits keep
 * the mode: modes only prescribe polarity and enabled.
 */
export function withCoilDrive(scene: Scene, id: string, patch: Partial<CoilDrive>): Scene {
  const next = mapCoil(scene, id, (c) => ({ ...c, drive: { ...c.drive, ...patch } }));
  const leavesMode = "polarity" in patch || "enabled" in patch;
  return leavesMode && scene.drive_mode != null ? { ...next, drive_mode: "custom" } : next;
}

export function withCoilName(scene: Scene, id: string, name: string): Scene {
  return mapCoil(scene, id, (c) => ({ ...c, name }));
}

/** What a workspace of either shape has: its grid and its two margins. */
export type WorkspaceSettings = Pick<Workspace, "grid_spacing_m" | "ball_clearance_m" | "coil_keepout_m">;

/** The scene with its workspace replaced. */
export function withWorkspace(scene: Scene, workspace: Workspace): Scene {
  return workspace === scene.workspace ? scene : { ...scene, workspace };
}

/** The scene with the grid or the margins of its workspace changed; its shape and extent stay. */
export function withWorkspaceSettings(scene: Scene, patch: Partial<WorkspaceSettings>): Scene {
  return { ...scene, workspace: { ...scene.workspace, ...patch } };
}

export function nextCoilId(scene: Scene): string {
  const used = new Set(scene.coils.map((c) => c.id));
  let n = scene.coils.length + 1;
  while (used.has(`c${n}`)) n++;
  return `c${n}`;
}

/** Placeholder coil (about 100 mm OD, 3 A) at the workspace centre, axis +Z. */
export function defaultCoil(scene: Scene): Coil {
  const id = nextCoilId(scene);
  return {
    id,
    name: `Coil ${id.slice(1)}`,
    geometry: {
      position_m: workspaceCenter(scene.workspace),
      orientation_quat_xyzw: [0, 0, 0, 1],
      inner_radius_m: 0.03,
      outer_radius_m: 0.05,
      length_m: 0.03,
      turns: 200,
      fill_factor: 0.6,
    },
    drive: { current_A: 3, polarity: 1, enabled: true },
  };
}

export function withAddedCoil(scene: Scene, coil: Coil): Scene {
  return { ...scene, coils: [...scene.coils, coil] };
}

export function duplicateCoil(scene: Scene, id: string): Coil | undefined {
  const source = findCoil(scene, id);
  if (!source) return undefined;
  return {
    ...source,
    id: nextCoilId(scene),
    name: `${source.name} copy`,
    geometry: { ...source.geometry },
    drive: { ...source.drive },
  };
}

export function withoutCoil(scene: Scene, id: string): Scene {
  return { ...scene, coils: scene.coils.filter((c) => c.id !== id) };
}

export function ampereTurns(coil: Coil): number {
  return coil.geometry.turns * coil.drive.current_A * coil.drive.polarity;
}

export function isFilament(g: CoilGeometry): boolean {
  return g.inner_radius_m === g.outer_radius_m && g.length_m === 0;
}

/** Problems the UI can state in the user's terms before asking the server. */
export function geometryProblem(g: CoilGeometry): string | null {
  if (!(g.inner_radius_m > 0)) return "Inner diameter must be greater than zero.";
  if (g.outer_radius_m < g.inner_radius_m) return "Outer diameter must be at least the inner diameter.";
  if (g.length_m < 0) return "Length cannot be negative.";
  if (!Number.isInteger(g.turns) || g.turns < 1) return "Turns must be a whole number of at least 1.";
  return null;
}

/** A ball like `template` (the server's default ball) at the workspace centre. */
export function defaultTarget(scene: Scene, template: Target): Target {
  return { ...template, position_m: workspaceCenter(scene.workspace) };
}

export function withTarget(scene: Scene, patch: Partial<Target>): Scene {
  return scene.target ? { ...scene, target: { ...scene.target, ...patch } } : scene;
}

export function withAddedTarget(scene: Scene, target: Target): Scene {
  return { ...scene, target };
}

export function withoutTarget(scene: Scene): Scene {
  return { ...scene, target: null };
}

/**
 * What fixes the force on the ball apart from where it is: a stable string
 * that changes only when a force map has to be recomputed.
 */
export function targetForceKey(target: Target | null | undefined): string | null {
  if (!target) return null;
  const { diameter_m, remanence_T, density_kg_m3, moment_A_m2, mass_kg, moment_direction } = target;
  return JSON.stringify({ diameter_m, remanence_T, density_kg_m3, moment_A_m2, mass_kg, moment_direction });
}

/** Unit vector along `direction`, or null if it has no direction. */
export function unitVector(direction: readonly number[]): Vec3 | null {
  const norm = Math.hypot(direction[0] ?? 0, direction[1] ?? 0, direction[2] ?? 0);
  if (!(norm > 0) || !Number.isFinite(norm)) return null;
  return [direction[0]! / norm, direction[1]! / norm, direction[2]! / norm];
}

/**
 * What a hold solve depends on: the coils without their currents, the ball
 * and the limits. A stable string that does not change when the solved
 * currents are written back to the scene, so applying a result does not ask
 * for another solve.
 */
export function holdKey(scene: Scene, limits: HoldLimits, heat?: HeatModel): string | null {
  if (!scene.target) return null;
  const coils = scene.coils.map((c) => ({
    id: c.id,
    geometry: c.geometry,
    polarity: c.drive.polarity,
    enabled: c.drive.enabled,
  }));
  return JSON.stringify({ coils, target: scene.target, limits, heat });
}

/** The workspace without its display grid: what its regions, and so the maps and scores over them, depend on. */
function workspaceVolume(ws: Workspace): object {
  const { ball_clearance_m, coil_keepout_m } = ws;
  return ws.shape === "sphere"
    ? { shape: ws.shape, center_m: ws.center_m, radius_m: ws.radius_m, ball_clearance_m, coil_keepout_m }
    : { shape: ws.shape, bounds_m: ws.bounds_m, ball_clearance_m, coil_keepout_m };
}

/**
 * What a map of the hold or a scorecard depends on: the coils without their
 * currents, the ball without its position, the workspace and the limits. A
 * stable string, so moving the ball over a map or applying a hold does not
 * ask for the map again.
 */
export function layoutKey(scene: Scene, limits: HoldLimits, heat?: HeatModel): string | null {
  if (!scene.target) return null;
  const coils = scene.coils.map((c) => ({
    id: c.id,
    geometry: c.geometry,
    polarity: c.drive.polarity,
    enabled: c.drive.enabled,
  }));
  return JSON.stringify({
    coils,
    target: targetForceKey(scene.target),
    workspace: workspaceVolume(scene.workspace),
    limits,
    heat,
  });
}

/**
 * What a winding spec depends on: the windings, not their currents and not
 * the ball. A stable string, so a hold being applied does not ask again.
 */
export function windingKey(scene: Scene): string | null {
  if (scene.coils.length === 0) return null;
  return JSON.stringify(scene.coils.map((c) => [c.id, c.name, c.geometry]));
}

/** What the workspace regions and the coils' clearance to the keep-out depend on. */
export function regionsKey(scene: Scene): string {
  return JSON.stringify({
    coils: scene.coils.map((c) => c.geometry),
    diameter_m: scene.target?.diameter_m ?? null,
    workspace: workspaceVolume(scene.workspace),
  });
}

const NORMAL_NAMES = ["x", "y", "z"] as const;

/** The cut of the ball-centre region on the plane of the slice, with `nodes` nodes along each side. */
export function sliceLattice(plane: SlicePlaneName, offset_m: number, nodes: number): MapLattice {
  return { kind: "slice", normal: NORMAL_NAMES[PLANE_AXES[plane].normalAxis], offset_m, counts: [nodes, nodes] };
}

/** The whole ball-centre region, with `nodes` nodes along each side. */
export function volumeLattice(nodes: number): MapLattice {
  return { kind: "volume", counts: [nodes, nodes, nodes] };
}

/**
 * The scene with the given command currents; coils not named keep theirs.
 * Returns the same object if nothing changes, and leaves the drive mode
 * alone: modes prescribe polarity and enabled, not current.
 */
export function withCoilCurrents(scene: Scene, currents: Record<string, number>): Scene {
  let changed = false;
  const coils = scene.coils.map((c) => {
    const current = currents[c.id];
    if (current === undefined || current === c.drive.current_A) return c;
    changed = true;
    return { ...c, drive: { ...c.drive, current_A: current } };
  });
  return changed ? { ...scene, coils } : scene;
}

/**
 * The scene driven with the currents of a hold solve. A solve without a
 * solution (no balance, or the ball touching a winding) leaves the scene as
 * it is; currents over the limit are applied, since they do balance the ball.
 */
export function withHoldCurrents(scene: Scene, hold: HoldResponse): Scene {
  if (!hold.solved) return scene;
  const currents: Record<string, number> = {};
  for (const coil of hold.coils) {
    if (coil.used && coil.current_A != null) currents[coil.coil_id] = coil.current_A;
  }
  return withCoilCurrents(scene, currents);
}

/** The ball moved by `step_m` along axis `axis` (0, 1, 2). */
export function nudgedPosition(position: readonly number[], axis: 0 | 1 | 2, step_m: number): Vec3 {
  const next: Vec3 = [position[0]!, position[1]!, position[2]!];
  // Round away binary noise from repeated stepping.
  next[axis] = Number((next[axis] + step_m).toPrecision(12));
  return next;
}
