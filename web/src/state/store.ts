// Application state. The scene document is SI and is the single source of
// truth; display units and view settings live beside it and never alter it.
import { create } from "zustand";

import type { ArrowsResult, ParticlesResult, SliceResult } from "../api/client";
import type {
  AxisProfileResponse,
  Coil,
  CoilDrive,
  CoilGeometry,
  ModelInfo,
  ParticleModelInfo,
  PresetInfo,
  ProbeResponse,
  Scene,
  Vec3,
  Workspace,
} from "../api/types";
import { DEFAULT_UNITS, type DisplayUnits } from "../units/units";
import type { ArrowScale } from "../viz/arrows";
import type { ColorScale } from "../viz/colormaps";
import type { TrailName } from "../viz/particles";
import {
  defaultCoil,
  duplicateCoil,
  type SlicePlaneName,
  withAddedCoil,
  withCoilDrive,
  withCoilGeometry,
  withCoilName,
  withoutCoil,
  withWorkspace,
} from "./scene";

export type Selection = { kind: "coil"; id: string } | { kind: "workspace" } | null;
export type CameraPreset = "iso" | "front" | "side" | "top";

export interface SliceView {
  visible: boolean;
  plane: SlicePlaneName;
  offset_m: number;
  /** null: fit to the scene. */
  halfExtent_m: number | null;
  resolution: number;
  opacity: number;
  scale: ColorScale;
  showFlags: boolean;
  /** "combined" or the id of the single coil whose field is shown. */
  source: string;
}

/** Bounds of the arrow density settings (arrows along one side of the grid). */
export const ARROW_DENSITY = { plane: { min: 3, max: 41 }, volume: { min: 3, max: 21 } } as const;

export interface ArrowView {
  visible: boolean;
  /** "slice": a grid on the slice plane. "volume": a lattice filling the workspace. */
  placement: "slice" | "volume";
  /** Arrows per side on the slice plane. */
  planeDensity: number;
  /** Arrows along the longest side of the workspace. */
  volumeDensity: number;
  /** How arrow length follows |B|. */
  scale: ArrowScale;
}

/** Bounds of the particle settings. */
export const PARTICLE_COUNT = { min: 1, max: 2000 } as const;
export const PARTICLE_ENERGY_EV = { min: 1e-3, max: 1e9 } as const;
export const PARTICLE_SPEEDS = [0.25, 0.5, 1, 2, 4] as const;

export interface ParticleView {
  visible: boolean;
  /** false: the animation is paused where it is. */
  playing: boolean;
  /** Playback speed, relative to one crossing of the workspace in a few seconds. */
  speed: number;
  count: number;
  /** Where particles are released: anywhere in the workspace, on the slice plane, or at the probe. */
  seeding: "workspace" | "slice" | "probe";
  /** Id of one of the species the server names. */
  species: string;
  /** Kinetic energy in electronvolts: a display unit, converted to joules for the wire. */
  energy_eV: number;
  trail: TrailName;
  /** Seed of the start positions and directions; changing it releases other particles. */
  randomSeed: number;
}

export interface ViewSettings {
  slice: SliceView;
  arrows: ArrowView;
  particles: ParticleView;
  coilOpacity: number;
  showGrid: boolean;
  showWorkspace: boolean;
}

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false);
}

export const DEFAULT_VIEW: ViewSettings = {
  slice: {
    visible: true,
    plane: "xz",
    offset_m: 0,
    halfExtent_m: null,
    resolution: 128,
    opacity: 0.95,
    scale: "log",
    showFlags: true,
    source: "combined",
  },
  arrows: {
    visible: false,
    placement: "slice",
    planeDensity: 15,
    volumeDensity: 7,
    scale: "log",
  },
  particles: {
    visible: false,
    playing: !prefersReducedMotion(),
    speed: 1,
    count: 200,
    seeding: "workspace",
    species: "electron",
    energy_eV: 100,
    trail: "short",
    randomSeed: 0,
  },
  coilOpacity: 0.45,
  showGrid: true,
  showWorkspace: true,
};

export type Status = "idle" | "loading" | "ready" | "error";

/** A server-computed result. `data` is null while unknown or after an error, never stale-after-error. */
export interface Async<T> {
  data: T | null;
  status: Status;
  error: string | null;
}

export interface Results {
  slice: Async<SliceResult>;
  arrows: Async<ArrowsResult>;
  particles: Async<ParticlesResult>;
  probe: Async<ProbeResponse>;
  profile: Async<AxisProfileResponse>;
}

const IDLE = { data: null, status: "idle", error: null } as const;
const EMPTY_RESULTS: Results = { slice: IDLE, arrows: IDLE, particles: IDLE, probe: IDLE, profile: IDLE };

export interface AppState {
  scene: Scene | null;
  presetId: string | null;
  presets: PresetInfo[];
  model: ModelInfo | null;
  /** What the particle view assumes and the particles the server names. */
  particleModel: ParticleModelInfo | null;
  selection: Selection;
  units: DisplayUnits;
  view: ViewSettings;
  probePosition_m: Vec3;
  camera: { preset: CameraPreset; nonce: number };
  results: Results;
  /** Set when the app cannot start (server unreachable). */
  fatal: string | null;
  /** Outcome of the last user action that failed (preset load, drive mode). */
  notice: string | null;

  loadScene: (scene: Scene, presetId: string | null) => void;
  replaceScene: (scene: Scene) => void;
  setPresets: (presets: PresetInfo[]) => void;
  setModel: (model: ModelInfo) => void;
  setParticleModel: (particleModel: ParticleModelInfo) => void;
  setFatal: (message: string | null) => void;
  setNotice: (message: string | null) => void;
  select: (selection: Selection) => void;
  updateGeometry: (id: string, patch: Partial<CoilGeometry>) => void;
  updateDrive: (id: string, patch: Partial<CoilDrive>) => void;
  renameCoil: (id: string, name: string) => void;
  updateWorkspace: (patch: Partial<Workspace>) => void;
  addCoil: () => void;
  duplicateSelected: () => void;
  deleteCoil: (id: string) => void;
  setUnits: (patch: Partial<DisplayUnits>) => void;
  setSliceView: (patch: Partial<SliceView>) => void;
  setArrowView: (patch: Partial<ArrowView>) => void;
  setParticleView: (patch: Partial<ParticleView>) => void;
  setView: (patch: Partial<Omit<ViewSettings, "slice" | "arrows" | "particles">>) => void;
  setProbePosition: (position: Vec3) => void;
  setCamera: (preset: CameraPreset) => void;
  setResult: <K extends keyof Results>(kind: K, patch: Partial<Results[K]>) => void;
}

function edit(state: AppState, change: (scene: Scene) => Scene): Partial<AppState> {
  return state.scene ? { scene: change(state.scene) } : {};
}

export const useApp = create<AppState>()((set) => ({
  scene: null,
  presetId: null,
  presets: [],
  model: null,
  particleModel: null,
  selection: null,
  units: DEFAULT_UNITS,
  view: DEFAULT_VIEW,
  probePosition_m: [0, 0, 0],
  camera: { preset: "iso", nonce: 0 },
  results: EMPTY_RESULTS,
  fatal: null,
  notice: null,

  loadScene: (scene, presetId) =>
    set((s) => ({
      scene,
      presetId,
      selection: scene.coils[0] ? { kind: "coil", id: scene.coils[0].id } : { kind: "workspace" },
      view: { ...s.view, slice: { ...s.view.slice, source: "combined", offset_m: 0, halfExtent_m: null } },
      probePosition_m: [0, 0, 0],
      camera: { preset: "iso", nonce: s.camera.nonce + 1 },
      results: EMPTY_RESULTS,
      notice: null,
    })),
  replaceScene: (scene) => set({ scene, notice: null }),
  setPresets: (presets) => set({ presets }),
  setModel: (model) => set({ model }),
  setParticleModel: (particleModel) => set({ particleModel }),
  setFatal: (fatal) => set({ fatal }),
  setNotice: (notice) => set({ notice }),
  select: (selection) => set({ selection }),

  updateGeometry: (id, patch) => set((s) => edit(s, (scene) => withCoilGeometry(scene, id, patch))),
  updateDrive: (id, patch) => set((s) => edit(s, (scene) => withCoilDrive(scene, id, patch))),
  renameCoil: (id, name) => set((s) => edit(s, (scene) => withCoilName(scene, id, name))),
  updateWorkspace: (patch) => set((s) => edit(s, (scene) => withWorkspace(scene, patch))),

  addCoil: () =>
    set((s) => {
      if (!s.scene) return {};
      const coil: Coil = defaultCoil(s.scene);
      return { scene: withAddedCoil(s.scene, coil), selection: { kind: "coil", id: coil.id } };
    }),
  duplicateSelected: () =>
    set((s) => {
      if (!s.scene || s.selection?.kind !== "coil") return {};
      const copy = duplicateCoil(s.scene, s.selection.id);
      return copy ? { scene: withAddedCoil(s.scene, copy), selection: { kind: "coil", id: copy.id } } : {};
    }),
  deleteCoil: (id) =>
    set((s) => {
      if (!s.scene) return {};
      const scene = withoutCoil(s.scene, id);
      const selection: Selection =
        s.selection?.kind === "coil" && s.selection.id === id
          ? scene.coils[0]
            ? { kind: "coil", id: scene.coils[0].id }
            : { kind: "workspace" }
          : s.selection;
      const slice = s.view.slice.source === id ? { ...s.view.slice, source: "combined" } : s.view.slice;
      return { scene, selection, view: { ...s.view, slice } };
    }),

  setUnits: (patch) => set((s) => ({ units: { ...s.units, ...patch } })),
  setSliceView: (patch) => set((s) => ({ view: { ...s.view, slice: { ...s.view.slice, ...patch } } })),
  setArrowView: (patch) => set((s) => ({ view: { ...s.view, arrows: { ...s.view.arrows, ...patch } } })),
  setParticleView: (patch) =>
    set((s) => ({ view: { ...s.view, particles: { ...s.view.particles, ...patch } } })),
  setView: (patch) => set((s) => ({ view: { ...s.view, ...patch } })),
  setProbePosition: (probePosition_m) => set({ probePosition_m }),
  setCamera: (preset) => set((s) => ({ camera: { preset, nonce: s.camera.nonce + 1 } })),
  setResult: (kind, patch) =>
    set((s) => ({ results: { ...s.results, [kind]: { ...s.results[kind], ...patch } } })),
}));
