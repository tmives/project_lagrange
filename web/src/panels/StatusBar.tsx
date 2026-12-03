import { useApp } from "../state/store";

export function StatusBar() {
  const results = useApp((s) => s.results);
  const notice = useApp((s) => s.notice);
  const scene = useApp((s) => s.scene);

  const error =
    results.slice.error ??
    results.arrows.error ??
    results.forceArrows.error ??
    results.lines.error ??
    results.probe.error ??
    results.ball.error ??
    results.hold.error ??
    results.holdMap.error ??
    results.score.error ??
    results.regions.error ??
    results.copper.error ??
    results.profile.error;
  const busy = Object.values(results).some((r) => r.status === "loading");
  const enabled = scene?.coils.filter((c) => c.drive.enabled).length ?? 0;

  return (
    <footer className="statusbar" role="status">
      {notice ? (
        <span className="status-error" data-testid="status-notice">
          {notice}
        </span>
      ) : error ? (
        <span className="status-error" data-testid="status-error">
          Scene not computed: {error}
        </span>
      ) : (
        <span data-testid="status-ok">{busy ? "Computing…" : "Up to date"}</span>
      )}
      <span className="spacer" />
      <span>
        {scene ? `${scene.coils.length} coil${scene.coils.length === 1 ? "" : "s"}, ${enabled} enabled` : ""}
      </span>
      <span>Magnetostatic · air-core · SI internally</span>
    </footer>
  );
}
