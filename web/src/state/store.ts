// Application state. The scene document is SI and is the single source of
// truth; display units and view settings live beside it and never alter it.
import { create } from "zustand";

import type { ArrowsResult, FieldLinesResult, ForceArrowsResult, SliceResult } from "../api/client";
import type {
  AxisProfileResponse,
  Coil,
  CoilDrive,
  CoilGeometry,
  ModelInfo,
  PresetInfo,
  ProbeResponse,
  Scene,
  Target,
  Vec3,
  Workspace,
} from "../api/types";
import { DEFAULT_UNITS, type DisplayUnits } from "../units/units";
import type { ArrowScale } from "../viz/arrows";
import type { ColorScale } from "../viz/colormaps";
import {
  defaultCoil,
  defaultTarget,
  duplicateCoil,
  type SlicePlaneName,
  withAddedCoil,
  withAddedTarget,
  withCoilDrive,
  withCoilGeometry,
  withCoilName,
  withoutCoil,
  withoutTarget,
  withTarget,
  withWorkspace,
} from "./scene";

export type Selection = { kind: "coil"; id: string } | { kind: "workspace" } | { kind: "target" } | null;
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

/** What the arrows show: the field, or the force on the ball if its centre were at each sample. */
export type ArrowQuantity = "field" | "net_force" | "magnetic_force";

export interface ArrowView {
  visible: boolean;
  quantity: ArrowQuantity;
  /** "slice": a grid on the slice plane. "volume": a lattice filling the workspace. */
  placement: "slice" | "volume";
  /** Arrows per side on the slice plane. */
  planeDensity: number;
  /** Arrows along the longest side of the workspace. */
  volumeDensity: number;
  /** How arrow length follows the size of what is shown. */
  scale: ArrowScale;
}

/** Bounds of the field-line seed settings; a request traces at most 512 lines. */
export const LINE_SEEDS = {
  coils: { min: 1, max: 256 },
  plane: { min: 2, max: 16 },
  volume: { min: 2, max: 8 },
} as const;

export interface LineView {
  visible: boolean;
  /**
   * Where lines are started. "coils": spread over the bores of the coils whose
   * field is shown. "slice": a grid on the slice plane. "volume": a lattice
   * filling the workspace.
   */
  seeding: "coils" | "slice" | "volume";
  /** Lines in total, shared between the coils. */
  coilCount: number;
  /** Seeds per side of the slice plane. */
  planeDensity: number;
  /** Seeds along the longest side of the workspace. */
  volumeDensity: number;
  /** "magnitude": coloured by |B|. "plain": one colour, for reading over the heatmap. */
  color: "magnitude" | "plain";
}

export interface ViewSettings {
  slice: SliceView;
  arrows: ArrowView;
  lines: LineView;
  coilOpacity: number;
  showGrid: boolean;
  showWorkspace: boolean;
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
    quantity: "field",
    placement: "slice",
    planeDensity: 15,
    volumeDensity: 7,
    scale: "log",
  },
  lines: {
    visible: false,
    seeding: "coils",
    coilCount: 48,
    planeDensity: 6,
    volumeDensity: 4,
    color: "magnitude",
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
  forceArrows: Async<ForceArrowsResult>;
  lines: Async<FieldLinesResult>;
  probe: Async<ProbeResponse>;
  /** The probe response at the centre of the scene's ball: the force on it where it is. */
  ball: Async<ProbeResponse>;
  profile: Async<AxisProfileResponse>;
}

const IDLE = { data: null, status: "idle", error: null } as const;
const EMPTY_RESULTS: Results = {
  slice: IDLE,
  arrows: IDLE,
  forceArrows: IDLE,
  lines: IDLE,
  probe: IDLE,
  ball: IDLE,
  profile: IDLE,
};

export interface AppState {
  scene: Scene | null;
  presetId: string | null;
  presets: PresetInfo[];
  model: ModelInfo | null;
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
  addTarget: () => void;
  updateTarget: (patch: Partial<Target>) => void;
  removeTarget: () => void;
  setUnits: (patch: Partial<DisplayUnits>) => void;
  setSliceView: (patch: Partial<SliceView>) => void;
  setArrowView: (patch: Partial<ArrowView>) => void;
  setLineView: (patch: Partial<LineView>) => void;
  setView: (patch: Partial<Omit<ViewSettings, "slice" | "arrows" | "lines">>) => void;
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
  selection: null,
  units: DEFAULT_UNITS,
  view: DEFAULT_VIEW,
  probePosition_m: [0, 0, 0],
  camera: { preset: "iso", nonce: 0 },
  results: EMPTY_RESULTS,
  fatal: null,
  notice: null,

  loadScene: (loaded, presetId) =>
    set((s) => {
      // A preset is a coil arrangement. One that brings no ball of its own
      // keeps the ball being studied, so arrangements can be compared on it.
      const kept = loaded.target ?? s.scene?.target ?? null;
      const scene: Scene = loaded.target || !kept ? loaded : { ...loaded, target: kept };
      return {
        scene,
        presetId,
        selection: scene.coils[0] ? { kind: "coil", id: scene.coils[0].id } : { kind: "workspace" },
        view: { ...s.view, slice: { ...s.view.slice, source: "combined", offset_m: 0, halfExtent_m: null } },
        probePosition_m: [0, 0, 0],
        camera: { preset: "iso", nonce: s.camera.nonce + 1 },
        results: EMPTY_RESULTS,
        notice: null,
      };
    }),
  replaceScene: (scene) => set({ scene, notice: null }),
  setPresets: (presets) => set({ presets }),
  setModel: (model) => set({ model }),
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

  addTarget: () =>
    set((s) => {
      if (!s.scene || s.scene.target || !s.model) return {};
      return {
        scene: withAddedTarget(s.scene, defaultTarget(s.scene, s.model.default_target)),
        selection: { kind: "target" },
      };
    }),
  updateTarget: (patch) => set((s) => edit(s, (scene) => withTarget(scene, patch))),
  removeTarget: () =>
    set((s) => {
      if (!s.scene) return {};
      const scene = withoutTarget(s.scene);
      const selection: Selection =
        s.selection?.kind === "target"
          ? scene.coils[0]
            ? { kind: "coil", id: scene.coils[0].id }
            : { kind: "workspace" }
          : s.selection;
      // Without a ball there is no force to draw: the arrows go back to the field.
      return { scene, selection, view: { ...s.view, arrows: { ...s.view.arrows, quantity: "field" } } };
    }),

  setUnits: (patch) => set((s) => ({ units: { ...s.units, ...patch } })),
  setSliceView: (patch) => set((s) => ({ view: { ...s.view, slice: { ...s.view.slice, ...patch } } })),
  setArrowView: (patch) => set((s) => ({ view: { ...s.view, arrows: { ...s.view.arrows, ...patch } } })),
  setLineView: (patch) => set((s) => ({ view: { ...s.view, lines: { ...s.view.lines, ...patch } } })),
  setView: (patch) => set((s) => ({ view: { ...s.view, ...patch } })),
  setProbePosition: (probePosition_m) => set({ probePosition_m }),
  setCamera: (preset) => set((s) => ({ camera: { preset, nonce: s.camera.nonce + 1 } })),
  setResult: (kind, patch) =>
    set((s) => ({ results: { ...s.results, [kind]: { ...s.results[kind], ...patch } } })),
}));
