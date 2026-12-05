// Application state. The scene document is SI and is the single source of
// truth; display units and view settings live beside it and never alter it.
import { create } from "zustand";

import type { ArrowsResult, FieldLinesResult, ForceArrowsResult, HoldMapResult, SliceResult } from "../api/client";
import type {
  AxisProfileResponse,
  Coil,
  CoilDrive,
  CoilGeometry,
  CopperResponse,
  HeatModel,
  HoldLimits,
  HoldResponse,
  JobStatus,
  ModelInfo,
  PresetInfo,
  ProbeResponse,
  Scene,
  Scorecard,
  Target,
  Vec3,
  WindingSpecResponse,
  Workspace,
  WorkspaceRegions,
} from "../api/types";
import { DEFAULT_UNITS, type DisplayUnits } from "../units/units";
import type { ArrowScale } from "../viz/arrows";
import type { ColorScale } from "../viz/colormaps";
import type { MapQuantity } from "../viz/holdmap";
import { DEFAULT_GUIDED, type GuidedSettings } from "./guided";
import { DEFAULT_OPTIMISE, fitShape, type OptimiseSettings, type WindingSettings } from "./optimise";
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
  withHoldCurrents,
  withoutCoil,
  withoutTarget,
  withTarget,
  withWorkspace,
  withWorkspaceSettings,
  type WorkspaceSettings,
} from "./scene";
import { DEFAULT_HEAT } from "./winding";

export type Selection = { kind: "coil"; id: string } | { kind: "workspace" } | { kind: "target" } | null;
export type CameraPreset = "iso" | "front" | "side" | "top";

/** What the slice shows: the field, or a quantity of the hold with the ball's centre at each position. */
export type SliceQuantity = "B" | MapQuantity;

/** Nodes per side of a map of the hold on the slice. Every node is a hold solve. */
export const MAP_NODES = [5, 7, 9, 13, 17] as const;

/** Nodes per side of the lattice a layout is scored on. */
export const SCORE_NODES = [3, 5, 7, 9] as const;

export interface SliceView {
  visible: boolean;
  quantity: SliceQuantity;
  /** Nodes per side of the map of the hold. */
  mapNodes: number;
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
  /** Outlines of the ball-centre region and the coil keep-out, drawn while the scene has a ball. */
  showRegions: boolean;
}

export const DEFAULT_VIEW: ViewSettings = {
  slice: {
    visible: true,
    quantity: "B",
    mapNodes: 9,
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
  showRegions: true,
};

/**
 * Hold mode: the coil currents are not entered but solved for, so that the
 * ball is balanced where it is. View state, not part of the scene document.
 */
export interface HoldMode {
  active: boolean;
  limits: HoldLimits;
  /** Distance the nudge buttons move the ball [m]. */
  step_m: number;
}

export const DEFAULT_HOLD: HoldMode = {
  active: false,
  limits: { max_current_A: 5, min_field_T: 5e-4 },
  step_m: 0.005,
};

/**
 * The Control view: the design is not edited but operated. The ball is put
 * somewhere, the currents that hold it there are solved for, and what the
 * coils then draw is shown. View state, not part of the scene document.
 */
export interface ControlMode {
  /** The design as it was when the view was entered. Leaving gives it back. */
  design: Scene;
  selection: Selection;
  /** The view settings that entering changes, as they were. */
  arrows: Pick<ArrowView, "visible" | "quantity">;
  linesVisible: boolean;
}

/** A scorecard kept to compare the present layout against. */
export interface ScoreReference {
  label: string;
  card: Scorecard;
  limits: HoldLimits;
  /** Nodes per side of the lattice it was scored on. */
  nodes: number;
}

/**
 * Score mode: the layout is scored over the whole ball-centre region, and
 * again after every edit. View state, not part of the scene document.
 */
export interface ScoreMode {
  active: boolean;
  /** Nodes per side of the lattice. */
  nodes: number;
  /** Draw the scored positions in the 3D view. */
  showPositions: boolean;
  reference: ScoreReference | null;
}

export const DEFAULT_SCORE: ScoreMode = { active: false, nodes: 5, showPositions: true, reference: null };

/**
 * The layout search: its settings and the job that runs it on the server.
 * View state, not part of the scene document. The job goes on while the
 * panel is closed.
 */
/** The scene as it was before a design was applied to it, so that the apply can be undone. */
export interface SceneSnapshot {
  scene: Scene;
  presetId: string | null;
  label: string | null;
  limits: HoldLimits;
  heat: HeatModel;
  /** What was applied over it: "Design 1". */
  applied: string;
}

/** What the panel designs: the smallest coils that hold the ball (guided), or the layout of least power. */
export type OptimiseGoal = "guided" | "layout";

export interface OptimiseMode {
  /** Whether the panel is shown. */
  open: boolean;
  goal: OptimiseGoal;
  settings: OptimiseSettings;
  guided: GuidedSettings;
  /** Set while a design is applied to the scene and the scene before it can be restored. */
  beforeApply: SceneSnapshot | null;
  /** The search that is waiting, running or has ended, as the server last reported it. */
  job: JobStatus | null;
  /** True between asking for a search and the server's answer. */
  starting: boolean;
  /** Why a search could not be started or followed. */
  error: string | null;
}

export const DEFAULT_OPTIMISE_MODE: OptimiseMode = {
  open: false,
  goal: "guided",
  settings: DEFAULT_OPTIMISE,
  guided: DEFAULT_GUIDED,
  beforeApply: null,
  job: null,
  starting: false,
  error: null,
};

/**
 * The winding spec of the scene's coils: turns, wire, resistance, heat limit
 * and what the coils ask of the drivers. View state, not part of the scene.
 */
export interface WindingPanelState {
  /** Whether the panel is shown. */
  open: boolean;
  /** Supply voltage of the drivers [V]; null: one is suggested. */
  supply_V: number | null;
  /** True while the scene's coils are being rewound for the drivers. */
  rewinding: boolean;
  /** Why the coils could not be rewound. */
  error: string | null;
}

export const DEFAULT_WINDING_PANEL: WindingPanelState = { open: false, supply_V: null, rewinding: false, error: null };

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
  /** Resistance, power and current density of every coil at its present current. */
  copper: Async<CopperResponse>;
  /** The hold solve for the ball where it is; idle unless hold mode is on. */
  hold: Async<HoldResponse>;
  /** The hold over the cut of the ball-centre region on the slice plane; idle unless the slice shows a hold quantity. */
  holdMap: Async<HoldMapResult>;
  /** The hold over the whole ball-centre region, with the layout's scorecard; idle unless score mode is on. */
  score: Async<HoldMapResult>;
  /** The ball-centre region, the coil keep-out and each coil's clearance to it. */
  regions: Async<WorkspaceRegions>;
  /** The winding spec of the scene's coils; idle unless the winding panel is open. */
  winding: Async<WindingSpecResponse>;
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
  copper: IDLE,
  hold: IDLE,
  holdMap: IDLE,
  score: IDLE,
  regions: IDLE,
  winding: IDLE,
};

/** The coil geometry of a scene as a string, to tell whether a loaded arrangement has been edited. */
function arrangement(scene: Scene): string {
  return JSON.stringify(scene.coils.map((c) => [c.geometry, c.drive.polarity, c.drive.enabled]));
}

export interface AppState {
  scene: Scene | null;
  presetId: string | null;
  /** What a scene that is not a preset is: the file it was opened from, or the search that found it. */
  sceneLabel: string | null;
  /** The arrangement as it was loaded; null before a scene is loaded. */
  loadedArrangement: string | null;
  /** How many scenes have been loaded. A load empties the results, so each is computed again for it. */
  loads: number;
  presets: PresetInfo[];
  model: ModelInfo | null;
  selection: Selection;
  units: DisplayUnits;
  view: ViewSettings;
  hold: HoldMode;
  /** Set while the Control view is on; null while the design is edited. */
  control: ControlMode | null;
  /** How a winding loses heat and how warm it may get. One model for the whole app, like the limits. */
  heat: HeatModel;
  score: ScoreMode;
  optimise: OptimiseMode;
  winding: WindingPanelState;
  probePosition_m: Vec3;
  camera: { preset: CameraPreset; nonce: number };
  results: Results;
  /** Set when the app cannot start (server unreachable). */
  fatal: string | null;
  /** Outcome of the last user action that failed (preset load, drive mode). */
  notice: string | null;

  /** Make `scene` the scene being edited. `label` names one that is not a preset. */
  loadScene: (scene: Scene, presetId: string | null, label?: string | null) => void;
  replaceScene: (scene: Scene) => void;
  setPresets: (presets: PresetInfo[]) => void;
  setModel: (model: ModelInfo) => void;
  setFatal: (message: string | null) => void;
  setNotice: (message: string | null) => void;
  select: (selection: Selection) => void;
  updateGeometry: (id: string, patch: Partial<CoilGeometry>) => void;
  updateDrive: (id: string, patch: Partial<CoilDrive>) => void;
  renameCoil: (id: string, name: string) => void;
  /** Replace the workspace: its shape or its extent. */
  setWorkspace: (workspace: Workspace) => void;
  /** Change the grid or the margins of the workspace. */
  updateWorkspace: (patch: Partial<WorkspaceSettings>) => void;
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
  /** Switch hold mode on (adding the default ball if the scene has none) or off (the currents stay as solved). */
  setHoldActive: (active: boolean) => void;
  /** Change limits of the hold. A peak current that is not above the current limit is dropped. */
  setHoldLimits: (patch: Partial<HoldLimits>) => void;
  setHeat: (patch: Partial<HeatModel>) => void;
  setWindingPanel: (patch: Partial<WindingPanelState>) => void;
  /** Change how the search winds the coils. */
  setOptimiseWinding: (patch: Partial<WindingSettings>) => void;
  setHoldStep: (step_m: number) => void;
  /** Switch score mode on (adding the default ball if the scene has none) or off. */
  setScoreActive: (active: boolean) => void;
  setScore: (patch: Partial<Pick<ScoreMode, "nodes" | "showPositions">>) => void;
  /** Keep the present scorecard as the reference to compare against; nothing happens without one. */
  keepScoreReference: () => void;
  clearScoreReference: () => void;
  setScoreReference: (reference: ScoreReference) => void;
  setOptimiseOpen: (open: boolean) => void;
  /** Change settings of the search; the symmetry and the coils on the axis are fitted to the coil count. */
  setOptimiseSettings: (patch: Partial<OptimiseSettings>) => void;
  setGuidedSettings: (patch: Partial<GuidedSettings>) => void;
  setOptimise: (patch: Partial<Omit<OptimiseMode, "settings" | "guided">>) => void;
  /**
   * Go to the Control view: the ball is selected (the default ball is added if the scene has none), and the
   * field lines and the arrows of the net force are shown. Nothing happens if the view is on.
   */
  enterControl: () => void;
  /** Go back to editing the design, as it was when the Control view was entered. */
  leaveControl: () => void;
  /** Write the currents of a hold solve into the scene, if the currents are still solved for. */
  applyHold: (hold: HoldResponse) => void;
  setProbePosition: (position: Vec3) => void;
  setCamera: (preset: CameraPreset) => void;
  setResult: <K extends keyof Results>(kind: K, patch: Partial<Results[K]>) => void;
}

/** Whether the coil currents are solved for, so that the ball is balanced where it is, instead of entered. */
export function currentsSolved(state: Pick<AppState, "hold" | "control">): boolean {
  return state.hold.active || state.control !== null;
}

function edit(state: AppState, change: (scene: Scene) => Scene): Partial<AppState> {
  return state.scene ? { scene: change(state.scene) } : {};
}

export const useApp = create<AppState>()((set) => ({
  scene: null,
  presetId: null,
  loadedArrangement: null,
  loads: 0,
  presets: [],
  model: null,
  selection: null,
  units: DEFAULT_UNITS,
  view: DEFAULT_VIEW,
  hold: DEFAULT_HOLD,
  control: null,
  heat: DEFAULT_HEAT,
  score: DEFAULT_SCORE,
  optimise: DEFAULT_OPTIMISE_MODE,
  winding: DEFAULT_WINDING_PANEL,
  sceneLabel: null,
  probePosition_m: [0, 0, 0],
  camera: { preset: "iso", nonce: 0 },
  results: EMPTY_RESULTS,
  fatal: null,
  notice: null,

  loadScene: (loaded, presetId, label = null) =>
    set((s) => {
      // A preset is a coil arrangement. One that brings no ball of its own
      // keeps the ball being studied, so arrangements can be compared on it.
      const kept = loaded.target ?? s.scene?.target ?? null;
      const scene: Scene = loaded.target || !kept ? loaded : { ...loaded, target: kept };
      const selection: Selection = scene.coils[0] ? { kind: "coil", id: scene.coils[0].id } : { kind: "workspace" };
      return {
        scene,
        presetId,
        sceneLabel: presetId === null ? label : null,
        loadedArrangement: arrangement(scene),
        loads: s.loads + 1,
        // In the Control view the loaded scene is the design that is operated from here on.
        selection: s.control && scene.target ? { kind: "target" } : selection,
        control: s.control && scene.target ? { ...s.control, design: scene, selection } : null,
        view: {
          ...s.view,
          slice: {
            ...s.view.slice,
            source: "combined",
            offset_m: 0,
            halfExtent_m: null,
            quantity: scene.target ? s.view.slice.quantity : "B",
          },
        },
        // A loaded arrangement comes with its own currents: hold mode starts off.
        hold: { ...s.hold, active: false },
        // Score mode stays on, so that arrangements can be compared; it needs a ball.
        score: scene.target ? s.score : { ...s.score, active: false },
        probePosition_m: [0, 0, 0],
        camera: { preset: "iso", nonce: s.camera.nonce + 1 },
        results: EMPTY_RESULTS,
        notice: null,
      };
    }),
  replaceScene: (scene) => set({ scene, notice: null }),
  setPresets: (presets) => set({ presets }),
  setModel: (model) =>
    set((s) => ({
      model,
      hold: { ...s.hold, limits: model.default_hold_limits },
      heat: model.default_heat ?? s.heat,
    })),
  setFatal: (fatal) => set({ fatal }),
  setNotice: (notice) => set({ notice }),
  select: (selection) => set({ selection }),

  updateGeometry: (id, patch) => set((s) => edit(s, (scene) => withCoilGeometry(scene, id, patch))),
  updateDrive: (id, patch) => set((s) => edit(s, (scene) => withCoilDrive(scene, id, patch))),
  renameCoil: (id, name) => set((s) => edit(s, (scene) => withCoilName(scene, id, name))),
  setWorkspace: (workspace) => set((s) => edit(s, (scene) => withWorkspace(scene, workspace))),
  updateWorkspace: (patch) => set((s) => edit(s, (scene) => withWorkspaceSettings(scene, patch))),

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
      // Without a ball there is no force to draw and nothing to hold: the
      // arrows and the slice go back to the field, and the coils keep their currents.
      return {
        scene,
        selection,
        view: {
          ...s.view,
          arrows: { ...s.view.arrows, quantity: "field" },
          slice: { ...s.view.slice, quantity: "B" },
        },
        hold: { ...s.hold, active: false },
        control: null,
        score: { ...s.score, active: false },
      };
    }),

  setHoldActive: (active) =>
    set((s) => {
      if (!s.scene || active === s.hold.active) return {};
      // The solved currents stay in the coils, to be changed by hand from there.
      if (!active) return { hold: { ...s.hold, active: false } };
      let scene = s.scene;
      let selection = s.selection;
      if (!scene.target) {
        if (!s.model) return {};
        scene = withAddedTarget(scene, defaultTarget(scene, s.model.default_target));
        selection = { kind: "target" };
      }
      return { scene, selection, hold: { ...s.hold, active: true } };
    }),
  setScoreActive: (active) =>
    set((s) => {
      if (!s.scene || active === s.score.active) return {};
      if (!active) return { score: { ...s.score, active: false } };
      let scene = s.scene;
      if (!scene.target) {
        if (!s.model) return {};
        scene = withAddedTarget(scene, defaultTarget(scene, s.model.default_target));
      }
      return { scene, score: { ...s.score, active: true } };
    }),
  setScore: (patch) => set((s) => ({ score: { ...s.score, ...patch } })),
  keepScoreReference: () =>
    set((s) => {
      const result = s.results.score.data;
      if (!s.scene || !result || s.results.score.status !== "ready") return {};
      const preset = s.presets.find((p) => p.id === s.presetId);
      const edited = s.loadedArrangement !== arrangement(s.scene);
      const count = `${s.scene.coils.length} coil${s.scene.coils.length === 1 ? "" : "s"}`;
      const named = preset?.name ?? s.sceneLabel;
      const label = named ? `${named}${edited ? ", edited" : ""}` : `Custom layout, ${count}`;
      const reference: ScoreReference = {
        label,
        card: result.header.scorecard,
        limits: result.header.limits,
        nodes: s.score.nodes,
      };
      return { score: { ...s.score, reference } };
    }),
  clearScoreReference: () => set((s) => ({ score: { ...s.score, reference: null } })),
  setScoreReference: (reference) => set((s) => ({ score: { ...s.score, reference } })),
  setOptimiseOpen: (open) => set((s) => ({ optimise: { ...s.optimise, open } })),
  setOptimiseSettings: (patch) =>
    set((s) => {
      const settings = { ...s.optimise.settings, ...patch };
      const reshaped = "coilCount" in patch || "symmetry" in patch || "onAxis" in patch;
      const shape = reshaped ? fitShape(settings.coilCount, settings.symmetry, settings.onAxis) : {};
      return { optimise: { ...s.optimise, settings: { ...settings, ...shape } } };
    }),
  setGuidedSettings: (patch) => set((s) => ({ optimise: { ...s.optimise, guided: { ...s.optimise.guided, ...patch } } })),
  setOptimise: (patch) => set((s) => ({ optimise: { ...s.optimise, ...patch } })),
  setHoldLimits: (patch) =>
    set((s) => {
      const limits = { ...s.hold.limits, ...patch };
      const peak = limits.peak_current_A ?? null;
      if (peak !== null && !(peak > limits.max_current_A)) limits.peak_current_A = null;
      return { hold: { ...s.hold, limits } };
    }),
  setHeat: (patch) => set((s) => ({ heat: { ...s.heat, ...patch } })),
  setWindingPanel: (patch) => set((s) => ({ winding: { ...s.winding, ...patch } })),
  setOptimiseWinding: (patch) =>
    set((s) => ({
      optimise: {
        ...s.optimise,
        settings: { ...s.optimise.settings, winding: { ...s.optimise.settings.winding, ...patch } },
      },
    })),
  setHoldStep: (step_m) => set((s) => ({ hold: { ...s.hold, step_m } })),
  enterControl: () =>
    set((s) => {
      if (!s.scene || s.control) return {};
      let scene = s.scene;
      if (!scene.target) {
        if (!s.model) return {};
        scene = withAddedTarget(scene, defaultTarget(scene, s.model.default_target));
      }
      const { arrows, lines } = s.view;
      return {
        scene,
        selection: { kind: "target" },
        control: {
          design: s.scene,
          selection: s.selection,
          arrows: { visible: arrows.visible, quantity: arrows.quantity },
          linesVisible: lines.visible,
        },
        view: {
          ...s.view,
          arrows: { ...arrows, visible: true, quantity: "net_force" },
          lines: { ...lines, visible: true },
        },
      };
    }),
  leaveControl: () =>
    set((s) => {
      if (!s.control) return {};
      const { design, selection, arrows, linesVisible } = s.control;
      return {
        scene: design,
        selection,
        control: null,
        view: {
          ...s.view,
          arrows: { ...s.view.arrows, ...arrows },
          lines: { ...s.view.lines, visible: linesVisible },
          // A map of the hold needs a ball, and the design may have none.
          slice: design.target ? s.view.slice : { ...s.view.slice, quantity: "B" },
        },
      };
    }),
  applyHold: (hold) => set((s) => (currentsSolved(s) ? edit(s, (scene) => withHoldCurrents(scene, hold)) : {})),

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
