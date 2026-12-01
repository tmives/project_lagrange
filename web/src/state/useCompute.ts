// Keeps server-computed results in step with the scene and view settings.
//
// Every request carries the scene, is debounced, and is latest-wins: a newer
// edit aborts the request in flight. After an error the previous result is
// dropped rather than left on screen as if it were current.
import { useEffect, useMemo } from "react";

import { api, ApiError } from "../api/client";
import { findCoil, slicePlane } from "./scene";
import { type Results, useApp } from "./store";

const DEBOUNCE_MS = 80;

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
  const probePosition = useApp((s) => s.probePosition_m);
  const selection = useApp((s) => s.selection);
  const setResult = useApp((s) => s.setResult);

  const coils = scene?.coils;
  const { plane: planeName, offset_m, halfExtent_m, resolution, visible, source } = sliceView;

  // The plane as a string: a stable dependency that changes only when the
  // sampled grid does (workspace edits that leave the grid alone do not refetch).
  const planeKey = useMemo(
    () => (scene ? JSON.stringify(slicePlane(scene, { plane: planeName, offset_m, halfExtent_m, resolution })) : null),
    [scene, planeName, offset_m, halfExtent_m, resolution],
  );

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils || planeKey === null || !visible) {
      setResult("slice", { data: null, status: "idle", error: null });
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    return run("slice", (signal) => api.slice(current, JSON.parse(planeKey), coilIds, signal));
  }, [coils, planeKey, visible, source, setResult]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils) return;
    return run("probe", (signal) => api.probe(current, [probePosition], signal));
  }, [coils, probePosition]);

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
