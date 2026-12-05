// Keeps server-computed results in step with the scene and view settings.
//
// Every request carries the scene, is debounced, and is latest-wins: a newer
// edit aborts the request in flight. After an error the previous result is
// dropped rather than left on screen as if it were current.
import { useEffect, useMemo } from "react";

import { api, ApiError, type ArrowGrid } from "../api/client";
import type { Bounds, Seeds } from "../api/types";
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
import { type Results, useApp } from "./store";

const DEBOUNCE_MS = 80;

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

function run<K extends keyof Results>(
  kind: K,
  task: (signal: AbortSignal) => Promise<NonNullable<Results[K]["data"]>>,
): () => void {
  const { setResult } = useApp.getState();
  const controller = new AbortController();
  setResult(kind, { status: "loading" } as Partial<Results[K]>);
  const timer = setTimeout(() => {
    task(controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setResult(kind, { data, status: "ready", error: null } as Partial<Results[K]>);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const message = error instanceof ApiError || error instanceof Error ? error.message : String(error);
        setResult(kind, { data: null, status: "error", error: message } as Partial<Results[K]>);
      });
  }, DEBOUNCE_MS);
  return () => {
    clearTimeout(timer);
    controller.abort();
  };
}

export function useCompute(): void {
  const scene = useApp((s) => s.scene);
  const sliceView = useApp((s) => s.view.slice);
  const arrowView = useApp((s) => s.view.arrows);
  const lineView = useApp((s) => s.view.lines);
  const probePosition = useApp((s) => s.probePosition_m);
  const heat = useApp((s) => s.heat);
  const selection = useApp((s) => s.selection);
  const setResult = useApp((s) => s.setResult);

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
    const current = useApp.getState().scene;
    if (!current || !coils || planeKey === null || !visible || !showsField) {
      setResult("slice", { data: null, status: "idle", error: null });
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    return run("slice", (signal) => api.slice(current, JSON.parse(planeKey), coilIds, signal));
  }, [coils, planeKey, visible, showsField, source, setResult]);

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
    const current = useApp.getState().scene;
    if (!current || !coils || arrowGridKey === null || !arrowsVisible || quantity !== "field") {
      setResult("arrows", { data: null, status: "idle", error: null });
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    return run("arrows", (signal) =>
      api.arrows(current, JSON.parse(arrowGridKey) as ArrowGrid, coilIds, signal).then(withinSphere(arrowSphereKey)),
    );
  }, [coils, arrowGridKey, arrowSphereKey, arrowsVisible, quantity, source, setResult]);

  // The force map does not depend on where the ball is: each arrow is the
  // force with the ball's centre at that sample.
  const forceKey = targetForceKey(target);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils || arrowGridKey === null || !arrowsVisible || quantity === "field" || forceKey === null) {
      setResult("forceArrows", { data: null, status: "idle", error: null });
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    const which = quantity === "net_force" ? "net" : "magnetic";
    return run("forceArrows", (signal) =>
      api
        .forceArrows(current, JSON.parse(arrowGridKey) as ArrowGrid, which, coilIds, signal)
        .then(withinSphere(arrowSphereKey)),
    );
  }, [coils, forceKey, arrowGridKey, arrowSphereKey, arrowsVisible, quantity, source, setResult]);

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
    const current = useApp.getState().scene;
    if (!current || !coils || linesKey === null || !linesVisible) {
      setResult("lines", { data: null, status: "idle", error: null });
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    const { seeds, bounds } = JSON.parse(linesKey) as { seeds: Seeds; bounds: Bounds };
    return run("lines", (signal) => api.fieldLines(current, seeds, bounds, coilIds, signal));
  }, [coils, linesKey, linesVisible, source, setResult]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils) return;
    return run("probe", (signal) => api.probe(current, [probePosition], signal));
  }, [coils, target, probePosition]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils || !target) {
      setResult("ball", { data: null, status: "idle", error: null });
      return;
    }
    return run("ball", (signal) => api.probe(current, [target.position_m], signal));
  }, [coils, target, setResult]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils || coils.length === 0) {
      setResult("copper", { data: null, status: "idle", error: null });
      return;
    }
    return run("copper", (signal) => api.copper(current, useApp.getState().heat, signal));
  }, [coils, heat, setResult]);

  // Hold mode: solve for the currents and write them into the scene, which
  // redraws every other view. The key leaves the currents out, so writing
  // them back does not start another solve.
  const holdActive = useApp((s) => s.hold.active);
  const holdLimits = useApp((s) => s.hold.limits);
  const holdRequest = useMemo(
    () => (scene && holdActive ? holdKey(scene, holdLimits, heat) : null),
    [scene, holdActive, holdLimits, heat],
  );

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || holdRequest === null) {
      setResult("hold", { data: null, status: "idle", error: null });
      return;
    }
    const { limits } = useApp.getState().hold;
    return run("hold", async (signal) => {
      const hold = await api.hold(current, limits, useApp.getState().heat, signal);
      if (!signal.aborted) useApp.getState().applyHold(hold);
      return hold;
    });
  }, [holdRequest, setResult]);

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
      setResult("holdMap", { data: null, status: "idle", error: null });
      return;
    }
    const { limits } = useApp.getState().hold;
    const lattice = sliceLattice(planeName, offset_m, mapNodes);
    return run("holdMap", (signal) =>
      api.holdMap(current, limits, useApp.getState().heat, lattice, { reserve: mapReserve, reserveStride: 1 }, signal),
    );
  }, [layout, visible, showsField, mapReserve, planeName, offset_m, mapNodes, setResult]);

  const scoreActive = useApp((s) => s.score.active);
  const scoreNodes = useApp((s) => s.score.nodes);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || layout === null || !scoreActive) {
      setResult("score", { data: null, status: "idle", error: null });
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
  }, [layout, scoreActive, scoreNodes, setResult]);

  // The winding spec is of the windings, not of their currents: a hold being
  // applied does not ask for it again.
  const windingOpen = useApp((s) => s.winding.open);
  const supply = useApp((s) => s.winding.supply_V);
  const windings = useMemo(() => (scene ? windingKey(scene) : null), [scene]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || windings === null || !windingOpen) {
      setResult("winding", { data: null, status: "idle", error: null });
      return;
    }
    const state = useApp.getState();
    return run("winding", (signal) => api.windingSpec(current, state.hold.limits, state.heat, supply, null, signal));
  }, [windings, windingOpen, holdLimits, heat, supply, setResult]);

  const regions = useMemo(() => (scene ? regionsKey(scene) : null), [scene]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || regions === null) {
      setResult("regions", { data: null, status: "idle", error: null });
      return;
    }
    return run("regions", (signal) => api.regions(current, signal));
  }, [regions, setResult]);

  const selectedId = selection?.kind === "coil" ? selection.id : null;
  // The selected coil object: its identity changes only when that coil is edited.
  const selectedCoil = scene ? findCoil(scene, selectedId) : undefined;

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !selectedCoil) {
      setResult("profile", { data: null, status: "idle", error: null });
      return;
    }
    return run("profile", (signal) => api.axisProfile(current, selectedCoil.id, signal));
  }, [selectedCoil, setResult]);
}
