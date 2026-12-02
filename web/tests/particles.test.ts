import { afterEach, describe, expect, it, vi } from "vitest";

import { api, type ParticlesResult } from "../src/api/client";
import type { ParticlesHeader, Scene, SpeciesInfo, Vec3 } from "../src/api/types";
import { DEFAULT_VIEW, useApp } from "../src/state/store";
import { particleQuery, PATH_LENGTH_SIDES } from "../src/state/useParticles";
import { energyFromSI, energyToSI, formatPrefixed } from "../src/units/units";
import {
  createSprites,
  CROSSING_SECONDS,
  DOT_SIZE,
  endSummary,
  fillSprites,
  pathPosition,
  playbackRate,
  preparePlayback,
  regionLongestSide,
  spriteCapacity,
  timeScale,
  TRAIL_LENGTH,
  trailLayout,
} from "../src/viz/particles";

const STEP = 0.001;
const SPEED = 5.93e6;

/** A result holding the given paths; `ends` index into ["box", "winding", "path_limit"]. */
function result(paths: Vec3[][], ends: number[] = paths.map(() => 0), flagged: number[] = []): ParticlesResult {
  const offsets = new Uint32Array(paths.length + 1);
  paths.forEach((path, k) => (offsets[k + 1] = offsets[k]! + path.length));
  const mask = new Uint8Array(offsets[paths.length]!);
  for (const vertex of flagged) mask[vertex] = 2;
  const header = {
    kind: "particles",
    region: { lower_m: [-0.05, -0.05, -0.05], upper_m: [0.05, 0.05, 0.03] },
    step_m: STEP,
    frame_interval_s: STEP / SPEED,
    speed_m_per_s: SPEED,
    n_particles: paths.length,
    n_vertices: mask.length,
    end_names: ["box", "winding", "path_limit"],
    end_counts: { box: 3, winding: 2, path_limit: 1 },
  } as unknown as ParticlesHeader;
  return { header, points: new Float32Array(paths.flat(2)), mask, offsets, end: new Uint8Array(ends) };
}

/** Vertices one step apart along +x from the origin; the last one `lastSpan` of a step on. */
function straight(vertices: number, lastSpan = 1, y = 0): Vec3[] {
  return Array.from({ length: vertices }, (_, f) => [
    STEP * (f < vertices - 1 ? f : vertices - 2 + lastSpan),
    y,
    0,
  ]);
}

const NO_TRAIL = { dots: 0, spacing: 1 };

describe("energy and prefixes", () => {
  it("converts electronvolts exactly", () => {
    expect(energyToSI(1)).toBe(1.602176634e-19);
    expect(energyToSI(100)).toBeCloseTo(1.602176634e-17, 30);
    expect(energyFromSI(energyToSI(2500))).toBeCloseTo(2500, 9);
  });

  it("picks the prefix that leaves a number between 1 and 1000", () => {
    expect(formatPrefixed(4.2134e-9, "s")).toBe("4.21 ns");
    expect(formatPrefixed(5.93e6, "m/s")).toBe("5.93 Mm/s");
    expect(formatPrefixed(100, "eV")).toBe("100 eV");
    expect(formatPrefixed(2500, "eV")).toBe("2.5 keV");
    expect(formatPrefixed(1e-3, "s")).toBe("1 ms");
    expect(formatPrefixed(0.05, "eV")).toBe("50 meV");
    expect(formatPrefixed(0, "s")).toBe("0 s");
    expect(formatPrefixed(Number.NaN, "s")).toBe("—");
    expect(formatPrefixed(3e-18, "s")).toBe("0.003 fs");
  });
});

describe("playback rate", () => {
  const { header } = result([straight(3)]);

  it("crosses the longest side of the region in a fixed time at speed 1", () => {
    expect(regionLongestSide(header.region)).toBeCloseTo(0.1, 12);
    expect(playbackRate(header, 1) * CROSSING_SECONDS).toBeCloseTo(0.1, 12);
    expect(playbackRate(header, 4)).toBeCloseTo(4 * playbackRate(header, 1), 12);
  });

  it("states how much flight time a second of animation shows", () => {
    expect(timeScale(header, 1)).toBeCloseTo(0.025 / SPEED, 20);
    expect(timeScale(header, 0.5)).toBeCloseTo(0.0125 / SPEED, 20);
  });

  it("lays trails out in dots that overlap", () => {
    expect(trailLayout(header, "off").dots).toBe(0);
    const short = trailLayout(header, "short");
    const long = trailLayout(header, "long");
    expect(short.spacing * STEP).toBeLessThan(0.5 * DOT_SIZE * 0.1);
    expect(short.dots * short.spacing * STEP).toBeCloseTo(TRAIL_LENGTH.short * 0.1, 3);
    expect(long.dots / short.dots).toBeCloseTo(3, 0);
  });
});

describe("prepared paths", () => {
  it("measures each path in steps, the last segment by its length", () => {
    const playback = preparePlayback(result([straight(5), straight(4, 0.25), straight(2, 0.5), [[0, 0, 0]]], [0, 1, 0, 2]));
    expect(playback.count).toBe(4);
    expect(Array.from(playback.first)).toEqual([0, 5, 9, 11]);
    expect(Array.from(playback.vertices)).toEqual([5, 4, 2, 1]);
    expect(playback.duration[0]).toBeCloseTo(4, 5);
    expect(playback.duration[1]).toBeCloseTo(2.25, 5);
    expect(playback.duration[2]).toBeCloseTo(0.5, 5);
    // A particle with a single vertex never moved.
    expect(playback.duration[3]).toBe(0);
    expect(Array.from(playback.dropped)).toEqual([0, 0, 0, 1]);
    expect(playback.fade).toBeCloseTo(2, 5);
  });

  it("starts every particle at its own point of its cycle", () => {
    const playback = preparePlayback(result(Array.from({ length: 50 }, () => straight(3))));
    const phases = Array.from(playback.phase).sort((a, b) => a - b);
    expect(phases[0]).toBe(0);
    expect(phases.every((p) => p >= 0 && p < 1)).toBe(true);
    const gaps = phases.slice(1).map((p, k) => p - phases[k]!);
    expect(Math.min(...gaps)).toBeGreaterThan(0.005);
    expect(Math.max(...gaps)).toBeLessThan(0.05);
  });

  it("interpolates between vertices and takes the short last segment at the same speed", () => {
    const data = result([straight(4, 0.25)]);
    const playback = preparePlayback(data);
    const out = new Float32Array(3);
    expect(pathPosition(data, playback, 0, 0, out, 0)).toBe(0);
    expect(out[0]).toBe(0);
    expect(pathPosition(data, playback, 0, 1.5, out, 0)).toBe(1);
    expect(out[0]).toBeCloseTo(1.5 * STEP, 9);
    // 0.125 steps into the last segment, which is 0.25 steps long.
    expect(pathPosition(data, playback, 0, 2.125, out, 0)).toBe(2);
    expect(out[0]).toBeCloseTo(2.125 * STEP, 9);
    pathPosition(data, playback, 0, playback.duration[0]!, out, 0);
    expect(out[0]).toBeCloseTo(2.25 * STEP, 9);
  });
});

describe("sprites", () => {
  it("moves a particle along its path and starts it again from its start point", () => {
    const data = result([straight(11)]);
    const playback = preparePlayback(data);
    const sprites = createSprites(spriteCapacity(playback, NO_TRAIL));
    expect(sprites.size.length).toBe(1);

    expect(fillSprites(data, playback, 0, NO_TRAIL, sprites)).toBe(1);
    expect(sprites.position[0]).toBe(0);
    fillSprites(data, playback, 2.5, NO_TRAIL, sprites);
    expect(sprites.position[0]).toBeCloseTo(2.5 * STEP, 9);
    expect(sprites.size[0]).toBe(1);
    // The path is 10 steps long: 12.5 steps on, the particle is 2.5 steps into its next flight.
    fillSprites(data, playback, 12.5, NO_TRAIL, sprites);
    expect(sprites.position[0]).toBeCloseTo(2.5 * STEP, 9);
    fillSprites(data, playback, -7.5, NO_TRAIL, sprites);
    expect(sprites.position[0]).toBeCloseTo(2.5 * STEP, 9);
  });

  it("grows a particle in, and shrinks one away only if it was dropped in flight", () => {
    const data = result([straight(21), straight(21, 1, 0.01)], [0, 2]);
    const playback = preparePlayback(data);
    playback.phase.fill(0);
    const sprites = createSprites(2);
    fillSprites(data, playback, 0, NO_TRAIL, sprites);
    expect(sprites.size[0]).toBeGreaterThan(0.2);
    expect(sprites.size[0]).toBeLessThan(0.5);
    fillSprites(data, playback, 10, NO_TRAIL, sprites);
    expect(Array.from(sprites.size)).toEqual([1, 1]);
    fillSprites(data, playback, 19.5, NO_TRAIL, sprites);
    expect(sprites.size[0]).toBe(1);
    expect(sprites.size[1]).toBeLessThan(0.2);
    expect(sprites.size[1]).toBeGreaterThan(0);
  });

  it("draws the trail behind the particle, tapering, and drains it where the particle stopped", () => {
    const data = result([straight(11)]);
    const playback = preparePlayback(data);
    const trail = { dots: 4, spacing: 0.5 };
    const sprites = createSprites(spriteCapacity(playback, trail));
    expect(sprites.size.length).toBe(5);

    expect(fillSprites(data, playback, 6, trail, sprites)).toBe(1);
    expect(Array.from(sprites.position.filter((_, k) => k % 3 === 0)).map((x) => x / STEP)).toEqual(
      [6, 5.5, 5, 4.5, 4].map((x) => expect.closeTo(x, 4)),
    );
    const sizes = Array.from(sprites.size);
    expect(sizes[0]).toBe(1);
    expect(sizes.slice(1).every((size, k) => size < sizes[k]!)).toBe(true);
    expect(Array.from(sprites.shade)).toEqual([0, 0.2, 0.4, 0.6, 0.8].map((s) => expect.closeTo(s, 6)));

    // Just released: the trail does not reach back before the start point.
    fillSprites(data, playback, 0.75, trail, sprites);
    expect(Array.from(sprites.size).map((size) => size > 0)).toEqual([true, true, false, false, false]);

    // The cycle is the path (10 steps) plus the trail (2): at 11, the particle is gone and its trail follows it out.
    expect(fillSprites(data, playback, 11, trail, sprites)).toBe(0);
    expect(Array.from(sprites.size).map((size) => size > 0)).toEqual([false, false, true, true, true]);
    expect(sprites.position[6]! / STEP).toBeCloseTo(10, 4);
    fillSprites(data, playback, 12.25, trail, sprites);
    expect(sprites.position[0]! / STEP).toBeCloseTo(0.25, 4);
  });

  it("hides particles that never moved and flags positions of reduced accuracy", () => {
    const data = result([[[0.01, 0, 0]], straight(6)], [1, 0], [3, 4]);
    const playback = preparePlayback(data);
    playback.phase.fill(0);
    const sprites = createSprites(2);
    expect(fillSprites(data, playback, 1.5, NO_TRAIL, sprites)).toBe(1);
    expect(sprites.size[0]).toBe(0);
    // Vertices 3 and 4 of the frame are vertices 2 and 3 of the second particle.
    expect(sprites.flag[1]).toBe(0);
    fillSprites(data, playback, 2.5, NO_TRAIL, sprites);
    expect(sprites.flag[1]).toBe(1);
    fillSprites(data, playback, 4.5, NO_TRAIL, sprites);
    expect(sprites.flag[1]).toBe(0);
  });
});

describe("legend", () => {
  it("says where the particles ended, leaving out what did not happen", () => {
    const { header } = result([straight(3)]);
    expect(endSummary(header, "813 mm")).toEqual([
      "3 leave the workspace",
      "2 hit a winding",
      "1 still in flight after 813 mm",
    ]);
    expect(endSummary({ ...header, end_counts: { box: 5, winding: 0, path_limit: 0 } }, "813 mm")).toEqual([
      "5 leave the workspace",
    ]);
  });
});

describe("particle request", () => {
  const scene = {
    workspace: { bounds_m: [[-0.05, -0.05, -0.05], [0.05, 0.05, 0.03]], grid_spacing_m: 0.0127 },
    coils: [],
  } as unknown as Scene;
  const electron: SpeciesInfo = { id: "electron", name: "Electron", charge_C: -1.602176634e-19, mass_kg: 9.1093837e-31 };
  const release = { count: 150, seeding: "workspace", energy_eV: 100, randomSeed: 7 } as const;
  const slice = { plane: "xz", offset_m: 0.01, halfExtent_m: 0.08 } as const;

  it("is SI: joules on the wire, with the species' charge and mass as the server gave them", () => {
    const query = particleQuery(scene, release, electron, slice, [0, 0, 0]);
    expect(query.particle).toEqual({
      charge_C: electron.charge_C,
      mass_kg: electron.mass_kg,
      kinetic_energy_J: 100 * 1.602176634e-19,
    });
    expect(query.count).toBe(150);
    expect(query.random_seed).toBe(7);
    expect(query.path_length_m).toBeCloseTo(PATH_LENGTH_SIDES * 0.1, 12);
    expect(query.starts).toEqual({ kind: "region" });
  });

  it("starts particles on the slice's rectangle or at the probe", () => {
    expect(particleQuery(scene, { ...release, seeding: "slice" }, electron, slice, [0, 0, 0]).starts).toEqual({
      kind: "plane",
      origin_m: [0, 0.01, expect.closeTo(-0.01, 12)],
      u: [1, 0, 0],
      v: [0, 0, 1],
      half_extent_u_m: 0.08,
      half_extent_v_m: 0.08,
    });
    expect(particleQuery(scene, { ...release, seeding: "probe" }, electron, slice, [0.01, 0.02, 0.03]).starts).toEqual({
      kind: "point",
      point_m: [0.01, 0.02, 0.03],
    });
  });
});

describe("particle view state", () => {
  it("is off until asked for", () => {
    expect(DEFAULT_VIEW.particles.visible).toBe(false);
    expect(DEFAULT_VIEW.particles).toMatchObject({ species: "electron", energy_eV: 100, count: 200, speed: 1 });
  });

  it("changes one setting at a time and leaves the other views alone", () => {
    const before = useApp.getState().view;
    useApp.getState().setParticleView({ visible: true, count: 50 });
    const after = useApp.getState().view;
    expect(after.particles).toEqual({ ...before.particles, visible: true, count: 50 });
    expect(after.slice).toBe(before.slice);
    expect(after.arrows).toBe(before.arrows);
    useApp.getState().setParticleView(before.particles);
  });
});

describe("particle frames", () => {
  afterEach(() => vi.unstubAllGlobals());

  /** A frame as api/src/fluxlab_api/encoding.py writes it. */
  function frame(header: object, arrays: [string, Float32Array | Uint8Array | Uint32Array][]): ArrayBuffer {
    const pad = (n: number) => (8 - (n % 8)) % 8;
    let offset = 0;
    const specs = arrays.map(([name, data]) => {
      const dtype = data instanceof Float32Array ? "float32" : data instanceof Uint32Array ? "uint32" : "uint8";
      const spec = { name, dtype, shape: [data.length], offset, nbytes: data.byteLength };
      offset += data.byteLength + pad(data.byteLength);
      return spec;
    });
    const json = new TextEncoder().encode(JSON.stringify({ ...header, arrays: specs }));
    const headLength = json.length + pad(8 + json.length);
    const out = new Uint8Array(8 + headLength + offset).fill(0x20, 8, 8 + headLength);
    out.set([0x46, 0x4c, 0x58, 0x42]);
    new DataView(out.buffer).setUint32(4, headLength, true);
    out.set(json, 8);
    arrays.forEach(([, data], k) => {
      out.set(new Uint8Array(data.buffer, data.byteOffset, data.byteLength), 8 + headLength + specs[k]!.offset);
    });
    return out.buffer;
  }

  const scene = { coils: [] } as unknown as Scene;
  const query = {
    particle: { charge_C: -1.602176634e-19, mass_kg: 9.1093837e-31, kinetic_energy_J: 1.602176634e-17 },
    starts: { kind: "region" },
    count: 2,
    path_length_m: 0.8,
    random_seed: 0,
  } as const;

  function respondWith(body: ArrayBuffer) {
    const fetchMock = vi.fn(async () => new Response(body, { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it("posts the request beside the scene and reads paths with their uint32 offsets", async () => {
    const fetchMock = respondWith(
      frame({ kind: "particles", n_particles: 2 }, [
        ["points_m", new Float32Array([0, 0, 0, 1, 0, 0, 2, 0, 0, 5, 5, 5, 6, 5, 5])],
        ["mask", new Uint8Array([0, 0, 2, 0, 0])],
        ["particle_offsets", new Uint32Array([0, 3, 5])],
        ["particle_end", new Uint8Array([1, 0])],
      ]),
    );
    const data = await api.particles(scene, query, ["c1"]);
    expect(data.header.n_particles).toBe(2);
    expect(data.offsets).toBeInstanceOf(Uint32Array);
    expect(Array.from(data.offsets)).toEqual([0, 3, 5]);
    expect(Array.from(data.end)).toEqual([1, 0]);
    expect(Array.from(data.mask)).toEqual([0, 0, 2, 0, 0]);
    expect(data.points.length).toBe(15);

    const [path, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(path).toBe("/api/compute/particles");
    expect(JSON.parse(init.body as string)).toEqual({ scene, ...query, coil_ids: ["c1"] });
  });

  it("rejects a frame without the arrays of a particle view", async () => {
    respondWith(frame({ kind: "particles" }, [["points_m", new Float32Array(3)]]));
    await expect(api.particles(scene, query, null)).rejects.toThrow(/missing an expected array/);
  });
});
