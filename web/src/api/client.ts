// Typed client for the FluxLab API. Everything on the wire is SI.
import { decodeFrame } from "./frame";
import type {
  AppliedDriveMode,
  ArrowsHeader,
  AxisProfileResponse,
  Box,
  Health,
  ModelInfo,
  Particle,
  ParticleModelInfo,
  ParticlesHeader,
  ParticleStarts,
  Plane,
  PresetInfo,
  ProbeResponse,
  Scene,
  SliceHeader,
  Vec3,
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

/** What to release for a particle view; the scene and the coil selection are passed beside it. */
export interface ParticleQuery {
  particle: Particle;
  starts: ParticleStarts;
  count: number;
  path_length_m: number;
  random_seed: number;
}

/**
 * Paths of charged particles. Particle k is vertices offsets[k] to
 * offsets[k + 1] - 1, in the order it passes them, `header.step_m` of path
 * and `header.frame_interval_s` of time apart.
 */
export interface ParticlesResult {
  header: ParticlesHeader;
  /** Positions [m], [n_vertices, 3]. */
  points: Float32Array;
  /** Per vertex. Bit 1: reduced accuracy. */
  mask: Uint8Array;
  /** [n_particles + 1]. */
  offsets: Uint32Array;
  /** Per particle: why it stopped, as an index into `header.end_names`. */
  end: Uint8Array;
}

export const MASK_INSIDE_WINDING = 1;
export const MASK_REDUCED_ACCURACY = 2;

export const api = {
  health: (signal?: AbortSignal) => getJson<Health>("/api/health", signal),
  model: (signal?: AbortSignal) => getJson<ModelInfo>("/api/model", signal),
  particleModel: (signal?: AbortSignal) => getJson<ParticleModelInfo>("/api/particles/model", signal),
  presets: (signal?: AbortSignal) => getJson<PresetInfo[]>("/api/presets", signal),
  preset: (id: string, signal?: AbortSignal) =>
    getJson<Scene>(`/api/presets/${encodeURIComponent(id)}`, signal),

  async setDriveMode(scene: Scene, mode: AppliedDriveMode, signal?: AbortSignal): Promise<Scene> {
    return (await post("/api/scene/drive-mode", { scene, mode }, signal)).json() as Promise<Scene>;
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

  async particles(
    scene: Scene,
    query: ParticleQuery,
    coilIds: string[] | null,
    signal?: AbortSignal,
  ): Promise<ParticlesResult> {
    const response = await post("/api/compute/particles", { scene, ...query, coil_ids: coilIds }, signal);
    const { header, arrays } = decodeFrame<ParticlesHeader>(await response.arrayBuffer());
    const points = arrays["points_m"];
    const mask = arrays["mask"];
    const offsets = arrays["particle_offsets"];
    const end = arrays["particle_end"];
    if (
      !(points instanceof Float32Array) ||
      !(mask instanceof Uint8Array) ||
      !(offsets instanceof Uint32Array) ||
      !(end instanceof Uint8Array)
    ) {
      throw new ApiError("Particle frame is missing an expected array", 200);
    }
    return { header, points, mask, offsets, end };
  },
};
