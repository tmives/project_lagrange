// Typed client for the FluxLab API. Everything on the wire is SI.
import { decodeFrame } from "./frame";
import type {
  AppliedDriveMode,
  ArrowsHeader,
  AxisProfileResponse,
  Bounds,
  Box,
  CopperResponse,
  FieldLinesHeader,
  ForceArrowsHeader,
  ForceQuantity,
  GuidedRequest,
  Health,
  HeatModel,
  HoldLimits,
  HoldMapHeader,
  HoldResponse,
  JobStatus,
  MapLattice,
  ModelInfo,
  OptimiseRequest,
  Plane,
  PresetInfo,
  ProbeResponse,
  Scene,
  Seeds,
  SliceHeader,
  Vec3,
  WindingRule,
  WindingSpecResponse,
  WorkspaceRegions,
} from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface ValidationItem {
  loc?: (string | number)[];
  msg?: string;
}

/** Turn a FastAPI error body into one readable line. */
export function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return (detail as ValidationItem[])
      .map((item) => {
        const where = (item.loc ?? []).filter((part) => part !== "body").join(".");
        return where ? `${where}: ${item.msg ?? "invalid"}` : (item.msg ?? "invalid");
      })
      .join("; ");
  }
  return `Request failed (HTTP ${status})`;
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError("Cannot reach the FluxLab server. Is `fluxlab serve` running?", 0);
  }
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // Non-JSON error body: fall through to the generic message.
    }
    throw new ApiError(errorMessage(body, response.status), response.status);
  }
  return response;
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await request(path, { signal })).json() as Promise<T>;
}

function post(path: string, body: unknown, signal?: AbortSignal): Promise<Response> {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
}

export interface SliceResult {
  header: SliceHeader;
  /** |B| [T], row-major [n_v, n_u]. */
  magnitude: Float32Array;
  /** B [T], row-major [n_v, n_u, 3]. */
  vector: Float32Array;
  /** Bit 0: inside a winding (no value). Bit 1: reduced accuracy. */
  mask: Uint8Array;
}

/** Where an arrow grid is sampled: a plane (as for a slice) or a box. */
export type ArrowGrid = { plane: Plane } | { box: Box };

export interface ArrowsResult {
  header: ArrowsHeader;
  /** Sample positions [m], [n, 3]. */
  points: Float32Array;
  /** B [T] at each sample, [n, 3]; NaN inside a winding. */
  vector: Float32Array;
  /** |B| [T], [n]; NaN inside a winding. */
  magnitude: Float32Array;
  /** Bit 0: inside a winding (no value). Bit 1: reduced accuracy. */
  mask: Uint8Array;
}

export interface ForceArrowsResult {
  header: ForceArrowsHeader;
  /** Ball centres [m], [n, 3]. */
  points: Float32Array;
  /** Force on the ball [N] with its centre at each sample, [n, 3]; NaN where there is no value. */
  vector: Float32Array;
  /** |F| [N], [n]; NaN where there is no value. */
  magnitude: Float32Array;
  /** Bit 0: the ball would touch a winding (no value). Bit 1: reduced accuracy. Bit 2: no direction (no value). */
  mask: Uint8Array;
}

export interface FieldLinesResult {
  header: FieldLinesHeader;
  /** Vertices of all lines back to back [m], [n, 3]. */
  points: Float32Array;
  /** |B| [T] at each vertex, [n]. */
  magnitude: Float32Array;
  /** Bit 1: reduced accuracy. No vertex is inside a winding. */
  mask: Uint8Array;
  /** Line k is vertices lineOffsets[k] to lineOffsets[k + 1] - 1, in the direction of B. */
  lineOffsets: Uint32Array;
  /** Why each line stopped at its upstream and downstream end: indices into header.line_end_names, [nLines, 2]. */
  lineEnds: Uint8Array;
}

/**
 * The hold with the ball's centre at every node of a lattice in the
 * ball-centre region. Arrays are per node, X fastest, then Y, then Z.
 */
export interface HoldMapResult {
  header: HoldMapHeader;
  /** Ball centres [m], [n, 3]. */
  points: Float32Array;
  /** Index into header.status_names. */
  status: Uint8Array;
  /** Bit 0: a coil at the current limit. Bit 1: reduced accuracy. Bit 2: the hold changes abruptly next to this node. */
  flags: Uint8Array;
  /** Largest coil current [A]; where the hold is over the limit, the least peak current found. NaN without a balance. */
  peakCurrent: Float32Array;
  /** Copper power of the least-power balance [W]; NaN without a balance. */
  power: Float32Array;
  /** Fall-away time constant [ms]; NaN without a balance, Infinity where the hold is stable. */
  timeConstant: Float32Array;
  /** |B| at the ball [T]; NaN without a balance. */
  field: Float32Array;
  /** Force reserve [N] with the ball turning; NaN where it was not evaluated. */
  reserve: Float32Array;
  /** Force reserve [N] with the moment frozen; NaN where it was not evaluated. */
  frozenReserve: Float32Array;
  /**
   * Steady rise [K] above ambient of the hottest coil if the hold is kept up;
   * NaN without a balance, Infinity where a coil has no steady temperature.
   */
  temperatureRise: Float32Array;
}

export interface HoldMapOptions {
  reserve: boolean;
  /** Evaluate the reserve at every `reserveStride`-th node along each axis. */
  reserveStride: number;
}

export const MAP_FLAG_LIMIT_ACTIVE = 1;
export const MAP_FLAG_REDUCED_ACCURACY = 2;
export const MAP_FLAG_JUMP = 4;

export const MASK_INSIDE_WINDING = 1;
export const MASK_REDUCED_ACCURACY = 2;
/** Force frames: the ball would touch a winding there (same bit as "inside winding"). */
export const MASK_TOUCHES_WINDING = 1;
/** Force frames: a ball that is free to turn has no direction there (field null). */
export const MASK_ORIENTATION_UNDEFINED = 4;
/**
 * Arrow samples outside a spherical workspace, which get no arrow. Set here
 * by `arrowsWithin`, never by the server: an arrow lattice is a box, and a
 * sphere fills only part of the one around it.
 */
export const MASK_OUTSIDE_WORKSPACE = 128;

export const api = {
  health: (signal?: AbortSignal) => getJson<Health>("/api/health", signal),
  model: (signal?: AbortSignal) => getJson<ModelInfo>("/api/model", signal),
  presets: (signal?: AbortSignal) => getJson<PresetInfo[]>("/api/presets", signal),
  preset: (id: string, signal?: AbortSignal) =>
    getJson<Scene>(`/api/presets/${encodeURIComponent(id)}`, signal),

  /**
   * Check a scene from outside the app (a file) against the schema and the
   * model. Returns the scene as the server reads it; rejects with what is wrong.
   */
  async validateScene(document: unknown, signal?: AbortSignal): Promise<Scene> {
    return (await post("/api/scene/validate", document, signal)).json() as Promise<Scene>;
  },

  /** Start a layout search as a job on the server; returns at once. Follow it with `followJob`. */
  async startOptimise(body: OptimiseRequest, signal?: AbortSignal): Promise<JobStatus> {
    return (await post("/api/jobs/optimise", body, signal)).json() as Promise<JobStatus>;
  },

  /** Start a guided design as a job on the server; returns at once. Follow it with `followJob`. */
  async startGuided(body: GuidedRequest, signal?: AbortSignal): Promise<JobStatus> {
    return (await post("/api/jobs/guided", body, signal)).json() as Promise<JobStatus>;
  },

  jobs: (signal?: AbortSignal) => getJson<JobStatus[]>("/api/jobs", signal),
  job: (id: string, signal?: AbortSignal) => getJson<JobStatus>(`/api/jobs/${encodeURIComponent(id)}`, signal),

  /** Cancel a job that is waiting or running; make the server forget one that has ended. */
  async cancelJob(id: string, signal?: AbortSignal): Promise<JobStatus> {
    const response = await request(`/api/jobs/${encodeURIComponent(id)}`, { method: "DELETE", signal });
    return response.json() as Promise<JobStatus>;
  },

  async setDriveMode(scene: Scene, mode: AppliedDriveMode, signal?: AbortSignal): Promise<Scene> {
    return (await post("/api/scene/drive-mode", { scene, mode }, signal)).json() as Promise<Scene>;
  },

  /**
   * The currents that hold the scene's ball where it is. Of a free ball's two
   * mirror solutions the one closer to the scene's present currents is
   * returned, so a hold that follows a moving ball does not flip. The force
   * reserve takes most of the time of a solve; without it the response has none.
   */
  async hold(
    scene: Scene,
    limits: HoldLimits,
    heat: HeatModel,
    options: { reserve: boolean },
    signal?: AbortSignal,
  ): Promise<HoldResponse> {
    const body = { scene, limits, heat, reserve: options.reserve, near_scene_currents: true };
    return (await post("/api/solve/hold", body, signal)).json() as Promise<HoldResponse>;
  },

  /** The ball-centre region and the coil keep-out of the workspace, and each coil's clearance to the keep-out. */
  async regions(scene: Scene, signal?: AbortSignal): Promise<WorkspaceRegions> {
    return (await post("/api/workspace/regions", { scene }, signal)).json() as Promise<WorkspaceRegions>;
  },

  /**
   * The hold at every node of `lattice`, with the scorecard over the nodes in
   * the header. Takes seconds; aborting the request stops the computation.
   */
  async holdMap(
    scene: Scene,
    limits: HoldLimits,
    heat: HeatModel,
    lattice: MapLattice,
    options: HoldMapOptions,
    signal?: AbortSignal,
  ): Promise<HoldMapResult> {
    const body = { scene, limits, heat, lattice, reserve: options.reserve, reserve_stride: options.reserveStride };
    const response = await post("/api/compute/hold-map", body, signal);
    const { header, arrays } = decodeFrame<HoldMapHeader>(await response.arrayBuffer());
    const float = (name: string): Float32Array => {
      const array = arrays[name];
      if (!(array instanceof Float32Array)) throw new ApiError(`Hold-map frame is missing ${name}`, 200);
      return array;
    };
    const bytes = (name: string): Uint8Array => {
      const array = arrays[name];
      if (!(array instanceof Uint8Array)) throw new ApiError(`Hold-map frame is missing ${name}`, 200);
      return array;
    };
    return {
      header,
      points: float("points_m"),
      status: bytes("status"),
      flags: bytes("flags"),
      peakCurrent: float("peak_current_A"),
      power: float("total_power_W"),
      timeConstant: float("time_constant_ms"),
      field: float("B_mag_T"),
      reserve: float("reserve_N"),
      frozenReserve: float("frozen_reserve_N"),
      temperatureRise: float("temperature_rise_K"),
    };
  },

  async copper(scene: Scene, heat: HeatModel, signal?: AbortSignal): Promise<CopperResponse> {
    return (await post("/api/copper", { scene, heat }, signal)).json() as Promise<CopperResponse>;
  },

  /**
   * The winding spec of the scene's coils and what they ask of the drivers.
   * With `rewind`, the turns and the wire of every coil are chosen first by
   * that rule, and the scene so rewound comes back with the spec.
   */
  async windingSpec(
    scene: Scene,
    limits: HoldLimits,
    heat: HeatModel,
    supplyVoltage_V: number | null,
    rewind: WindingRule | null,
    signal?: AbortSignal,
  ): Promise<WindingSpecResponse> {
    const body = { scene, limits, heat, supply_voltage_V: supplyVoltage_V, rewind };
    return (await post("/api/winding/spec", body, signal)).json() as Promise<WindingSpecResponse>;
  },

  async probe(scene: Scene, points_m: Vec3[], signal?: AbortSignal): Promise<ProbeResponse> {
    return (await post("/api/probe", { scene, points_m }, signal)).json() as Promise<ProbeResponse>;
  },

  async axisProfile(scene: Scene, coilId: string, signal?: AbortSignal): Promise<AxisProfileResponse> {
    const response = await post("/api/profile/on-axis", { scene, coil_id: coilId }, signal);
    return response.json() as Promise<AxisProfileResponse>;
  },

  async slice(
    scene: Scene,
    plane: Plane,
    coilIds: string[] | null,
    signal?: AbortSignal,
  ): Promise<SliceResult> {
    const response = await post("/api/compute/slice", { scene, plane, coil_ids: coilIds }, signal);
    const { header, arrays } = decodeFrame<SliceHeader>(await response.arrayBuffer());
    const magnitude = arrays["B_mag_T"];
    const vector = arrays["B_T"];
    const mask = arrays["mask"];
    if (!(magnitude instanceof Float32Array) || !(vector instanceof Float32Array) || !(mask instanceof Uint8Array)) {
      throw new ApiError("Slice frame is missing an expected array", 200);
    }
    return { header, magnitude, vector, mask };
  },

  async arrows(
    scene: Scene,
    grid: ArrowGrid,
    coilIds: string[] | null,
    signal?: AbortSignal,
  ): Promise<ArrowsResult> {
    const response = await post("/api/compute/arrows", { scene, ...grid, coil_ids: coilIds }, signal);
    const { header, arrays } = decodeFrame<ArrowsHeader>(await response.arrayBuffer());
    const points = arrays["points_m"];
    const vector = arrays["B_T"];
    const magnitude = arrays["B_mag_T"];
    const mask = arrays["mask"];
    if (
      !(points instanceof Float32Array) ||
      !(vector instanceof Float32Array) ||
      !(magnitude instanceof Float32Array) ||
      !(mask instanceof Uint8Array)
    ) {
      throw new ApiError("Arrow frame is missing an expected array", 200);
    }
    return { header, points, vector, magnitude, mask };
  },

  async forceArrows(
    scene: Scene,
    grid: ArrowGrid,
    quantity: ForceQuantity,
    coilIds: string[] | null,
    signal?: AbortSignal,
  ): Promise<ForceArrowsResult> {
    const body = { scene, ...grid, quantity, coil_ids: coilIds };
    const response = await post("/api/compute/force-arrows", body, signal);
    const { header, arrays } = decodeFrame<ForceArrowsHeader>(await response.arrayBuffer());
    const points = arrays["points_m"];
    const vector = arrays["F_N"];
    const magnitude = arrays["F_mag_N"];
    const mask = arrays["mask"];
    if (
      !(points instanceof Float32Array) ||
      !(vector instanceof Float32Array) ||
      !(magnitude instanceof Float32Array) ||
      !(mask instanceof Uint8Array)
    ) {
      throw new ApiError("Force-arrow frame is missing an expected array", 200);
    }
    return { header, points, vector, magnitude, mask };
  },

  async fieldLines(
    scene: Scene,
    seeds: Seeds,
    bounds: Bounds | null,
    coilIds: string[] | null,
    signal?: AbortSignal,
  ): Promise<FieldLinesResult> {
    const body = { scene, seeds, bounds_m: bounds, coil_ids: coilIds };
    const response = await post("/api/compute/fieldlines", body, signal);
    const { header, arrays } = decodeFrame<FieldLinesHeader>(await response.arrayBuffer());
    const points = arrays["points_m"];
    const magnitude = arrays["B_mag_T"];
    const mask = arrays["mask"];
    const lineOffsets = arrays["line_offsets"];
    const lineEnds = arrays["line_ends"];
    if (
      !(points instanceof Float32Array) ||
      !(magnitude instanceof Float32Array) ||
      !(mask instanceof Uint8Array) ||
      !(lineOffsets instanceof Uint32Array) ||
      !(lineEnds instanceof Uint8Array)
    ) {
      throw new ApiError("Field-line frame is missing an expected array", 200);
    }
    return { header, points, magnitude, mask, lineOffsets, lineEnds };
  },
};
