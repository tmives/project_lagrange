// Keeps server-computed results in step with the scene and view settings.
//
// Every request carries the scene. While the design is edited a request
// waits until the edits have stopped, and a newer edit aborts the one in
// flight. In the Control view the results that show the ball's position
// follow it instead: see `requests.ts`. After an error the previous result
// is dropped rather than left on screen as if it were current.
import { useEffect, useMemo } from "react";

import { api, type ArrowGrid } from "../api/client";
import type { Bounds, Scene, Seeds } from "../api/types";
import { type ArrowSamples, arrowsWithin } from "../viz/arrows";
import {
  findCoil,
  holdKey,
  layoutKey,
  regionsKey,
  sliceLattice,
  slicePlane,
  targetForceKey,
  traceBounds,
  volumeLattice,
  windingKey,
  workspaceLattice,
  workspaceSeeds,
} from "./scene";
import { Lane, RequestChannel, type Task } from "./requests";
import { type Async, currentsSolved, type Results, useApp } from "./store";

/**
 * On a scorecard the force reserve is evaluated at every second node along
 * each axis (the corners, the edge and face middles and the centre of a
 * 5 x 5 x 5 lattice): it is the costly part of a node.
 */
export const SCORE_RESERVE_STRIDE = 2;

/** Marks the arrow samples outside the sphere `key` describes; leaves them alone if it is null. */
function withinSphere<T extends ArrowSamples>(key: string | null): (samples: T) => T {
  if (key === null) return (samples) => samples;
  const { center_m, radius_m } = JSON.parse(key) as { center_m: number[]; radius_m: number };
  return (samples) => arrowsWithin(samples, center_m, radius_m);
}

type Data<K extends keyof Results> = NonNullable<Results[K]["data"]>;

/** How a result keeps up with its inputs: see `requests.ts`. */
type Policy = "settle" | "follow";

const channels = new Map<keyof Results, RequestChannel<unknown>>();

/** The channel of the requests for one result; it reports to the store. */
function channel<K extends keyof Results>(kind: K): RequestChannel<Data<K>> {
  const found = channels.get(kind);
  if (found) return found as RequestChannel<Data<K>>;
  const set = (patch: Partial<Async<Data<K>>>) => useApp.getState().setResult(kind, patch as Partial<Results[K]>);
  const made = new RequestChannel<Data<K>>({
    loading: () => set({ status: "loading" }),
    // While another request follows, the result shown is not yet that of the scene as it is.
    ready: (data, more) => set({ data, status: more ? "loading" : "ready", error: null }),
    failed: (message, more) =>
      set(more ? { data: null, status: "loading", error: null } : { data: null, status: "error", error: message }),
  });
  channels.set(kind, made as RequestChannel<unknown>);
  return made;
}

function run<K extends keyof Results>(kind: K, task: Task<Data<K>>, policy: Policy = "settle"): () => void {
  return policy === "follow" ? channel(kind).follow(task) : channel(kind).settle(task);
}

/**
 * The pictures that are quick to compute (the slice, the arrows, the forces
 * on the ball) take turns while they follow the ball. Side by side with the
 * hold solve they would take most of the server from it, and the currents
 * are what the pictures wait for. The field lines take much longer than the
 * others, and are left on their own rather than made to hold them up.
 */
const pictures = new Lane();

/** `task` as a request of a picture under `policy`. It gets the scene as it is when the request starts. */
function picture<T>(policy: Policy, task: (scene: Scene, signal: AbortSignal) => Promise<T>): Task<T> {
  const fresh: Task<T> = (signal) => {
    const scene = useApp.getState().scene;
    return scene ? task(scene, signal) : Promise.reject(new Error("There is no scene to compute."));
  };
  return policy === "follow" ? pictures.inTurn(fresh) : fresh;
}

/** The results that follow the ball in the Control view. */
const FOLLOWED: readonly (keyof Results)[] = ["hold", "slice", "arrows", "forceArrows", "lines", "ball"];

/** Nothing to compute for `kind`: a request in flight is dropped with the result. */
function idle(kind: keyof Results): void {
  channel(kind).clear();
  useApp.getState().setResult(kind, { data: null, status: "idle", error: null });
}

export function useCompute(): void {
  const scene = useApp((s) => s.scene);
  const sliceView = useApp((s) => s.view.slice);
  const arrowView = useApp((s) => s.view.arrows);
  const lineView = useApp((s) => s.view.lines);
  const probePosition = useApp((s) => s.probePosition_m);
  const heat = useApp((s) => s.heat);
  const selection = useApp((s) => s.selection);
  // In the Control view the ball is moved and the results are watched while it moves.
  const designing = useApp((s) => s.control === null);
  const policy: Policy = designing ? "settle" : "follow";
  // Loading a scene empties the results, so every one of them is asked for again, also where the loaded
  // scene says what the one before said.
  const loads = useApp((s) => s.loads);

  // A request that follows is let finish because its result is of the same scene with the ball a step
  // behind. Once another scene is loaded, what is in flight is of other coils: it is dropped.
  useEffect(() => () => FOLLOWED.forEach((kind) => channel(kind).clear()), [loads]);

  const coils = scene?.coils;
  const target = scene?.target ?? null;
  const { plane: planeName, offset_m, halfExtent_m, resolution, visible, source } = sliceView;
  const showsField = sliceView.quantity === "B";

  // The plane as a string: a stable dependency that changes only when the
  // sampled grid does (workspace edits that leave the grid alone do not refetch).
  const planeKey = useMemo(
    () => (scene ? JSON.stringify(slicePlane(scene, { plane: planeName, offset_m, halfExtent_m, resolution })) : null),
    [scene, planeName, offset_m, halfExtent_m, resolution],
  );

  useEffect(() => {
    if (!coils || planeKey === null || !visible || !showsField) {
      idle("slice");
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    return run(
      "slice",
      picture(policy, (current, signal) => api.slice(current, JSON.parse(planeKey), coilIds, signal)),
      policy,
    );
  }, [coils, planeKey, visible, showsField, source, policy, loads]);

  const { visible: arrowsVisible, quantity, placement, planeDensity, volumeDensity } = arrowView;

  // As for the slice: the sampled lattice as a string.
  const arrowGridKey = useMemo(() => {
    if (!scene) return null;
    const grid: ArrowGrid =
      placement === "slice"
        ? { plane: slicePlane(scene, { plane: planeName, offset_m, halfExtent_m, resolution: planeDensity }) }
        : { box: workspaceLattice(scene.workspace, volumeDensity) };
    return JSON.stringify(grid);
  }, [scene, placement, planeName, offset_m, halfExtent_m, planeDensity, volumeDensity]);

  // Arrows that fill a spherical workspace are those of the lattice of the cube around it that are
  // inside the sphere. The sphere as a string, since a box turned into a sphere keeps the lattice.
  const workspace = scene?.workspace;
  const arrowSphereKey = useMemo(
    () =>
      placement === "volume" && workspace?.shape === "sphere"
        ? JSON.stringify({ center_m: workspace.center_m, radius_m: workspace.radius_m })
        : null,
    [placement, workspace],
  );

  useEffect(() => {
    if (!coils || arrowGridKey === null || !arrowsVisible || quantity !== "field") {
      idle("arrows");
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    return run(
      "arrows",
      picture(policy, (current, signal) =>
        api.arrows(current, JSON.parse(arrowGridKey) as ArrowGrid, coilIds, signal).then(withinSphere(arrowSphereKey)),
      ),
      policy,
    );
  }, [coils, arrowGridKey, arrowSphereKey, arrowsVisible, quantity, source, policy, loads]);

  // The force map does not depend on where the ball is: each arrow is the
  // force with the ball's centre at that sample.
  const forceKey = targetForceKey(target);

  useEffect(() => {
    if (!coils || arrowGridKey === null || !arrowsVisible || quantity === "field" || forceKey === null) {
      idle("forceArrows");
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    const which = quantity === "net_force" ? "net" : "magnetic";
    return run(
      "forceArrows",
      picture(policy, (current, signal) =>
        api
          .forceArrows(current, JSON.parse(arrowGridKey) as ArrowGrid, which, coilIds, signal)
          .then(withinSphere(arrowSphereKey)),
      ),
      policy,
    );
  }, [coils, forceKey, arrowGridKey, arrowSphereKey, arrowsVisible, quantity, source, policy, loads]);

  const { visible: linesVisible, seeding, coilCount, planeDensity: seedsPerSide, volumeDensity: seedsPerEdge } = lineView;

  // The seeds and the traced region as a string, as for the slice.
  const linesKey = useMemo(() => {
    if (!scene) return null;
    const seeds: Seeds =
      seeding === "coils"
        ? { kind: "coil_bores", count: coilCount }
        : seeding === "slice"
          ? { kind: "plane", plane: slicePlane(scene, { plane: planeName, offset_m, halfExtent_m, resolution: seedsPerSide }) }
          : workspaceSeeds(scene.workspace, seedsPerEdge);
    return JSON.stringify({ seeds, bounds: traceBounds(scene) });
  }, [scene, seeding, coilCount, planeName, offset_m, halfExtent_m, seedsPerSide, seedsPerEdge]);

  useEffect(() => {
    if (!coils || linesKey === null || !linesVisible) {
      idle("lines");
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    const { seeds, bounds } = JSON.parse(linesKey) as { seeds: Seeds; bounds: Bounds };
    return run(
      "lines",
      (signal) => {
        const current = useApp.getState().scene;
        if (!current) throw new Error("There is no scene to trace field lines in.");
        return api.fieldLines(current, seeds, bounds, coilIds, signal);
      },
      policy,
    );
  }, [coils, linesKey, linesVisible, source, policy, loads]);

  // The probe, the copper of the coils and the axis profile are read in panels of the design; the Control
  // view has none of them, and does not ask for them at every step of the ball.
  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils || !designing) {
      idle("probe");
      return;
    }
    return run("probe", (signal) => api.probe(current, [probePosition], signal));
  }, [coils, target, probePosition, designing, loads]);

  useEffect(() => {
    if (!coils || !target) {
      idle("ball");
      return;
    }
    return run(
      "ball",
      picture(policy, (current, signal) => {
        if (!current.target) throw new Error("The scene has no ball to find the force on.");
        return api.probe(current, [current.target.position_m], signal);
      }),
      policy,
    );
  }, [coils, target, policy, loads]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils || coils.length === 0 || !designing) {
      idle("copper");
      return;
    }
    return run("copper", (signal) => api.copper(current, useApp.getState().heat, signal));
  }, [coils, heat, designing, loads]);

  // The currents are solved for (hold mode, the Control view): solve and
  // write them into the scene, which redraws every other view. The key leaves
  // the currents out, so writing them back does not start another solve.
  const solving = useApp(currentsSolved);
  const holdLimits = useApp((s) => s.hold.limits);
  const holdRequest = useMemo(
    () => (scene && solving ? holdKey(scene, holdLimits, heat) : null),
    [scene, solving, holdLimits, heat],
  );

  useEffect(() => {
    if (!useApp.getState().scene || holdRequest === null) {
      idle("hold");
      return;
    }
    // The force reserve takes most of the time of a solve: a hold that follows the ball leaves it out.
    const reserve = policy === "settle";
    return run(
      "hold",
      async (signal) => {
        // The scene as it is when the request starts: its currents say which of a free ball's two holds goes on.
        const { scene: current, hold: mode, heat: model, applyHold } = useApp.getState();
        if (!current) throw new Error("There is no scene to solve a hold for.");
        const hold = await api.hold(current, mode.limits, model, { reserve }, signal);
        if (!signal.aborted) applyHold(hold);
        return hold;
      },
      policy,
    );
  }, [holdRequest, policy, loads]);

  // Maps of the hold and the scorecard depend on the layout, not on the
  // currents or on where the ball is: neither a hold being applied nor the
  // ball being moved over a map asks for them again.
  const layout = useMemo(() => (scene ? layoutKey(scene, holdLimits, heat) : null), [scene, holdLimits, heat]);
  const mapNodes = sliceView.mapNodes;
  // The reserve is the costly part of a map: it is asked for only when it is shown.
  const mapReserve = sliceView.quantity === "reserve";

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || layout === null || !visible || showsField) {
      idle("holdMap");
      return;
    }
    const { limits } = useApp.getState().hold;
    const lattice = sliceLattice(planeName, offset_m, mapNodes);
    return run("holdMap", (signal) =>
      api.holdMap(current, limits, useApp.getState().heat, lattice, { reserve: mapReserve, reserveStride: 1 }, signal),
    );
  }, [layout, visible, showsField, mapReserve, planeName, offset_m, mapNodes, loads]);

  const scoreActive = useApp((s) => s.score.active);
  const scoreNodes = useApp((s) => s.score.nodes);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || layout === null || !scoreActive) {
      idle("score");
      return;
    }
    const { limits } = useApp.getState().hold;
    return run("score", (signal) =>
      api.holdMap(
        current,
        limits,
        useApp.getState().heat,
        volumeLattice(scoreNodes),
        { reserve: true, reserveStride: SCORE_RESERVE_STRIDE },
        signal,
      ),
    );
  }, [layout, scoreActive, scoreNodes, loads]);

  // The winding spec is of the windings, not of their currents: a hold being
  // applied does not ask for it again.
  const windingOpen = useApp((s) => s.winding.open);
  const supply = useApp((s) => s.winding.supply_V);
  const windings = useMemo(() => (scene ? windingKey(scene) : null), [scene]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || windings === null || !windingOpen) {
      idle("winding");
      return;
    }
    const state = useApp.getState();
    return run("winding", (signal) => api.windingSpec(current, state.hold.limits, state.heat, supply, null, signal));
  }, [windings, windingOpen, holdLimits, heat, supply, loads]);

  const regions = useMemo(() => (scene ? regionsKey(scene) : null), [scene]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || regions === null) {
      idle("regions");
      return;
    }
    return run("regions", (signal) => api.regions(current, signal));
  }, [regions, loads]);

  const selectedId = selection?.kind === "coil" ? selection.id : null;
  // The selected coil object: its identity changes only when that coil is edited.
  const selectedCoil = scene ? findCoil(scene, selectedId) : undefined;

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !selectedCoil || !designing) {
      idle("profile");
      return;
    }
    return run("profile", (signal) => api.axisProfile(current, selectedCoil.id, signal));
  }, [selectedCoil, designing, loads]);
}
