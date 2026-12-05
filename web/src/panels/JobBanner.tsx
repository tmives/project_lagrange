import { bannerView } from "../state/guided";
import { cancelOptimise, dismissOptimise, restoreScene } from "../state/optimiseJob";
import { useApp } from "../state/store";

/**
 * The band under the toolbar while a design or a search runs on the server:
 * what runs, which phase, how far, the best so far, and the way to stop it.
 * It stays after the job ends until its results are opened or it is closed.
 * Ordinary computing of the scene is reported in the status bar, not here.
 */
export function JobBanner() {
  const job = useApp((s) => s.optimise.job);
  const open = useApp((s) => s.optimise.open);
  const goal = useApp((s) => s.optimise.goal);
  const budget = useApp((s) => s.optimise.guided.budget_W);
  const applied = useApp((s) => s.optimise.beforeApply?.applied ?? null);
  if (!job) return null;

  const view = bannerView(job, budget);
  const { setOptimise, setOptimiseOpen, leaveControl } = useApp.getState();
  const jobGoal = view.kind === "guided" ? "guided" : "layout";
  const shown = open && goal === jobGoal;
  const show = () => {
    // The results are shown beside the design they are of, not beside the Control view.
    leaveControl();
    setOptimise({ goal: jobGoal });
    setOptimiseOpen(true);
  };
  const tone = view.state === "failed" ? "error" : view.state === "done" ? "done" : view.live ? "live" : "idle";

  return (
    <div
      className={`job-banner ${tone}`}
      role="status"
      aria-live="polite"
      aria-label={view.live ? `${view.title} is running` : `${view.title}: ${view.phase}`}
      data-testid="job-banner"
      data-state={view.state}
      data-kind={view.kind}
    >
      <div className="job-banner-main">
        <span className="job-banner-title" data-testid="job-banner-title">
          {view.live && <span className="job-banner-pulse" aria-hidden="true" />}
          {view.live ? "Running · " : ""}
          {view.title}
        </span>
        <span className="job-banner-phase" data-testid="job-banner-phase">
          {view.phase}
        </span>
        {view.detail && (
          <span className="job-banner-detail" data-testid="job-banner-detail">
            {view.detail}
          </span>
        )}
        <span className="spacer" />
        <span className="job-banner-elapsed">{view.elapsed}</span>
        {view.live && (
          <span className="job-banner-percent" data-testid="job-banner-percent">
            {view.percent} %
          </span>
        )}
        {!shown && (
          <button type="button" data-testid="job-banner-show" onClick={show}>
            {view.state === "done" ? "Show results" : "Show"}
          </button>
        )}
        {view.live ? (
          <button type="button" data-testid="job-banner-cancel" onClick={() => void cancelOptimise()}>
            Cancel
          </button>
        ) : (
          <button
            type="button"
            data-testid="job-banner-dismiss"
            title="Drop this result. A design that was applied to the scene stays."
            onClick={dismissOptimise}
          >
            Dismiss
          </button>
        )}
      </div>
      {view.live && (
        <div
          className="job-banner-bar"
          role="progressbar"
          aria-label={`Progress of ${view.title}`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={view.percent}
          data-testid="job-banner-progress"
        >
          <div className="job-banner-fill" style={{ width: `${view.percent}%` }} />
        </div>
      )}
      {view.best && (
        <div className="job-banner-best" data-testid="job-banner-best">
          <strong>Best so far</strong> (search estimate): {view.best}
        </div>
      )}
      {applied && (
        <div className="job-banner-applied" data-testid="job-banner-applied">
          <span>
            <strong>{applied}</strong> is applied to the scene. The scene before it is kept.
          </span>
          <button type="button" data-testid="job-banner-restore" onClick={restoreScene}>
            Restore previous scene
          </button>
        </div>
      )}
    </div>
  );
}
