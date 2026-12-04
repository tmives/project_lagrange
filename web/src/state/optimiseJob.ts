// Running the layout search and the guided design: starting the job,
// following it, cancelling it, and opening or applying what it found. The job lives on the server; this module keeps
// the store's copy of its status current, whether or not the panel is shown.
import { api, ApiError } from "../api/client";
import { followJob, isFinished } from "../api/jobs";
import type { JobStatus, OptimiseResult } from "../api/types";
import { designLabel, guidedError, guidedRequest } from "./guided";
import { jobToResume, layoutLabel, layoutShapeError, optimiseRequest, windingError } from "./optimise";
import { SCORE_NODES, useApp } from "./store";

let stopFollowing: (() => void) | null = null;

function message(error: unknown): string {
  return error instanceof ApiError || error instanceof Error ? error.message : String(error);
}

function follow(job: JobStatus): void {
  stopFollowing?.();
  stopFollowing = null;
  const { setOptimise } = useApp.getState();
  setOptimise({ job, error: null });
  if (isFinished(job.state)) return;
  stopFollowing = followJob(
    job.id,
    (status) => {
      // A status of a job that has been replaced or dismissed is not shown.
      if (useApp.getState().optimise.job?.id === status.id) setOptimise({ job: status });
    },
    {
      fetchStatus: (id) => api.job(id),
      onLost: (reason) => {
        if (useApp.getState().optimise.job?.id !== job.id) return;
        setOptimise({ job: null, error: `The search can no longer be followed: ${reason}` });
      },
    },
  );
}

/** Start a search on the present scene with the panel's settings. */
export async function startOptimise(): Promise<void> {
  const { scene, optimise, hold, heat, setOptimise } = useApp.getState();
  if (!scene || optimise.starting) return;
  if (optimise.job && !isFinished(optimise.job.state)) return;
  const { settings } = optimise;
  const problem =
    layoutShapeError(settings.coilCount, settings.symmetry, settings.onAxis) ?? windingError(settings.winding);
  if (problem) {
    setOptimise({ error: problem });
    return;
  }
  const previous = optimise.job;
  setOptimise({ starting: true, error: null });
  try {
    const job = await api.startOptimise(optimiseRequest(scene, settings, hold.limits, heat));
    setOptimise({ starting: false, beforeApply: null });
    follow(job);
    // The server keeps a finished job until it is fetched and dropped; the one this replaces is done with.
    if (previous) void api.cancelJob(previous.id).catch(() => undefined);
  } catch (error) {
    setOptimise({ starting: false, error: message(error) });
  }
}

/** Start a guided design on the present scene with the panel's settings. The scene is not changed. */
export async function startGuided(): Promise<void> {
  const { scene, optimise, hold, heat, setOptimise } = useApp.getState();
  if (!scene || optimise.starting) return;
  if (optimise.job && !isFinished(optimise.job.state)) return;
  const problem = guidedError(optimise.guided, optimise.settings, scene);
  if (problem) {
    setOptimise({ error: problem });
    return;
  }
  const previous = optimise.job;
  setOptimise({ starting: true, error: null });
  try {
    const job = await api.startGuided(guidedRequest(scene, optimise.guided, optimise.settings, hold.limits, heat));
    setOptimise({ starting: false, beforeApply: null });
    follow(job);
    if (previous) void api.cancelJob(previous.id).catch(() => undefined);
  } catch (error) {
    setOptimise({ starting: false, error: message(error) });
  }
}

/** Ask the server to stop the search. Its status turns "cancelled" when it has. */
export async function cancelOptimise(): Promise<void> {
  const { optimise, setOptimise } = useApp.getState();
  const job = optimise.job;
  if (!job || isFinished(job.state)) return;
  try {
    const status = await api.cancelJob(job.id);
    if (useApp.getState().optimise.job?.id === status.id) setOptimise({ job: status });
  } catch (error) {
    setOptimise({ error: message(error) });
  }
}

/** Drop a search that has ended, here and on the server. */
export function dismissOptimise(): void {
  const { optimise, setOptimise } = useApp.getState();
  const job = optimise.job;
  if (!job || !isFinished(job.state)) return;
  stopFollowing?.();
  stopFollowing = null;
  setOptimise({ job: null, error: null, beforeApply: null });
  void api.cancelJob(job.id).catch(() => undefined);
}

/** After a reload: pick up the search the server is still running, or the last one it finished. */
export async function resumeOptimise(signal?: AbortSignal): Promise<void> {
  try {
    const job = jobToResume(await api.jobs(signal));
    if (job && !signal?.aborted && useApp.getState().optimise.job === null) {
      useApp.getState().setOptimise({ goal: job.kind === "guided" ? "guided" : "layout" });
      follow(job);
    }
  } catch {
    // Without the list there is nothing to resume; starting a search will say what is wrong.
  }
}

/**
 * Make the scorecard of an opened layout comparable with the search's: the
 * search's limits and lattice, with the search's reference kept beside it.
 */
function compareWithReference(result: OptimiseResult): void {
  const { setHoldLimits, setHeat, setScore, setScoreReference, clearScoreReference, setScoreActive } =
    useApp.getState();
  const nodes = result.counts[0];
  setHoldLimits(result.limits);
  setHeat(result.heat);
  if ((SCORE_NODES as readonly number[]).includes(nodes)) setScore({ nodes });
  if (result.reference) {
    setScoreReference({
      label: result.reference.name,
      card: result.reference.scorecard,
      limits: result.limits,
      nodes,
    });
  } else {
    clearScoreReference();
  }
  setScoreActive(true);
}

/** Open a layout the search found as the scene being edited, scored beside the search's reference. */
export function openLayout(index: number): void {
  const { optimise, loadScene } = useApp.getState();
  const result = optimise.job?.result;
  const layout = result?.layouts[index];
  if (!result || !layout) return;
  loadScene(layout.scene, null, layoutLabel(index, layout));
  compareWithReference(result);
}

/** Open the layout the search was compared with. */
export function openReference(): void {
  const { optimise, loadScene } = useApp.getState();
  const reference = optimise.job?.result?.reference;
  if (!reference) return;
  loadScene(reference.scene, null, reference.name);
}

/** Open the best layout a running (or cancelled) search has found so far. The search goes on. */
export function openBestSoFar(): void {
  const { optimise, loadScene } = useApp.getState();
  const best = optimise.job?.progress?.best_scene;
  if (!best) return;
  loadScene(best, null, `Best so far, ${best.coils.length} coils`);
}

/** Keep the scene as it is, once, so that what is applied over it can be taken back. */
function snapshot(applied: string): void {
  const { scene, presetId, sceneLabel, hold, heat, optimise, setOptimise } = useApp.getState();
  if (!scene) return;
  const before = optimise.beforeApply;
  setOptimise({
    beforeApply: before
      ? { ...before, applied }
      : { scene, presetId, label: sceneLabel, limits: hold.limits, heat, applied },
  });
}

/**
 * Apply a design the guided design found: it becomes the scene being edited,
 * with the limits it was wound for, scored beside the scene it replaces. The
 * scene it replaces is kept and can be restored.
 */
export function applyDesign(index: number): void {
  const { optimise, loadScene, setHoldLimits, setHeat, setScore, setScoreReference, clearScoreReference } =
    useApp.getState();
  const result = optimise.job?.guided_result;
  const design = result?.layouts[index];
  if (!result || !design) return;
  snapshot(`Design ${index + 1}`);
  loadScene(design.scene, null, designLabel(index, design));
  setHoldLimits(design.limits);
  setHeat(result.heat);
  const nodes = result.counts[0];
  if ((SCORE_NODES as readonly number[]).includes(nodes)) setScore({ nodes });
  if (result.reference) {
    setScoreReference({
      label: result.reference.name,
      card: result.reference.scorecard,
      limits: result.reference.limits,
      nodes,
    });
  } else {
    clearScoreReference();
  }
  useApp.getState().setScoreActive(true);
}

/** Look at the best design a running (or cancelled) guided design has so far. The scene it replaces is kept. */
export function applyBestSoFar(): void {
  const { optimise, loadScene } = useApp.getState();
  const best = optimise.job?.guided_progress?.best_scene;
  if (!best) return;
  snapshot("Best so far");
  loadScene(best, null, `Best so far, ${best.coils.length} coils`);
}

/** Put back the scene as it was before a design was applied to it. */
export function restoreScene(): void {
  const { optimise, loadScene, setHoldLimits, setHeat, setOptimise, clearScoreReference } = useApp.getState();
  const before = optimise.beforeApply;
  if (!before) return;
  loadScene(before.scene, before.presetId, before.label);
  setHoldLimits(before.limits);
  setHeat(before.heat);
  clearScoreReference();
  setOptimise({ beforeApply: null });
}
