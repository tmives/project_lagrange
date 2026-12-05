import { useEffect, useState } from "react";

import { api, ApiError } from "./api/client";
import { AssumptionsDialog } from "./panels/AssumptionsDialog";
import { AxisProfileChart } from "./panels/AxisProfileChart";
import { BallPanel } from "./panels/BallPanel";
import { Hierarchy } from "./panels/Hierarchy";
import { HoldPanel } from "./panels/HoldPanel";
import { JobBanner } from "./panels/JobBanner";
import { OptimisePanel } from "./panels/OptimisePanel";
import { PlantPanel } from "./panels/PlantPanel";
import { ProbePanel } from "./panels/ProbePanel";
import { Properties } from "./panels/Properties";
import { ScorePanel } from "./panels/ScorePanel";
import { StatusBar } from "./panels/StatusBar";
import { Toolbar } from "./panels/Toolbar";
import { WindingPanel } from "./panels/WindingPanel";
import { resumeOptimise } from "./state/optimiseJob";
import { useApp } from "./state/store";
import { useCompute } from "./state/useCompute";
import { Viewport } from "./viewport/Viewport";

const DEFAULT_PRESET = "single";

export function App() {
  const ready = useApp((s) => s.scene !== null);
  const fatal = useApp((s) => s.fatal);
  const controlling = useApp((s) => s.control !== null);
  const [showAssumptions, setShowAssumptions] = useState(false);
  useCompute();

  useEffect(() => {
    const controller = new AbortController();
    const { setPresets, setModel, loadScene, setFatal } = useApp.getState();
    Promise.all([
      api.presets(controller.signal),
      api.model(controller.signal),
      api.preset(DEFAULT_PRESET, controller.signal),
    ])
      .then(([presets, model, scene]) => {
        setPresets(presets);
        setModel(model);
        loadScene(scene, DEFAULT_PRESET);
        // A search started before a reload is still running on the server, or has finished there.
        void resumeOptimise(controller.signal);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setFatal(error instanceof ApiError || error instanceof Error ? error.message : String(error));
      });
    return () => controller.abort();
  }, []);

  if (fatal) {
    return (
      <div className="splash" data-testid="fatal">
        <h1>FluxLab</h1>
        <p>{fatal}</p>
        <p className="hint">
          Start the server with <code>fluxlab serve</code>, then reload this page.
        </p>
      </div>
    );
  }
  if (!ready) {
    return (
      <div className="splash">
        <h1>FluxLab</h1>
        <p className="hint">Loading…</p>
      </div>
    );
  }

  return (
    <div className={controlling ? "app control" : "app"} data-testid="app-mode" data-mode={controlling ? "control" : "design"}>
      <Toolbar onShowAssumptions={() => setShowAssumptions(true)} />
      <JobBanner />
      <Hierarchy />
      <Viewport />
      {controlling ? (
        <aside className="panel right" aria-label="The design in operation">
          <PlantPanel />
        </aside>
      ) : (
        <aside className="panel right" aria-label="Properties and measurement">
          <OptimisePanel />
          <WindingPanel />
          <ScorePanel />
          <HoldPanel />
          <Properties />
          <BallPanel />
          <ProbePanel />
          <AxisProfileChart />
        </aside>
      )}
      <StatusBar />
      {showAssumptions && <AssumptionsDialog onClose={() => setShowAssumptions(false)} />}
    </div>
  );
}
