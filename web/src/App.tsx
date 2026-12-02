import { useEffect, useState } from "react";

import { api, ApiError } from "./api/client";
import { AssumptionsDialog } from "./panels/AssumptionsDialog";
import { AxisProfileChart } from "./panels/AxisProfileChart";
import { Hierarchy } from "./panels/Hierarchy";
import { ProbePanel } from "./panels/ProbePanel";
import { Properties } from "./panels/Properties";
import { StatusBar } from "./panels/StatusBar";
import { Toolbar } from "./panels/Toolbar";
import { useApp } from "./state/store";
import { useCompute } from "./state/useCompute";
import { useParticles } from "./state/useParticles";
import { Viewport } from "./viewport/Viewport";

const DEFAULT_PRESET = "single";

export function App() {
  const ready = useApp((s) => s.scene !== null);
  const fatal = useApp((s) => s.fatal);
  const [showAssumptions, setShowAssumptions] = useState(false);
  useCompute();
  useParticles();

  useEffect(() => {
    const controller = new AbortController();
    const { setPresets, setModel, setParticleModel, loadScene, setFatal } = useApp.getState();
    Promise.all([
      api.presets(controller.signal),
      api.model(controller.signal),
      api.preset(DEFAULT_PRESET, controller.signal),
      api.particleModel(controller.signal),
    ])
      .then(([presets, model, scene, particleModel]) => {
        setPresets(presets);
        setModel(model);
        setParticleModel(particleModel);
        loadScene(scene, DEFAULT_PRESET);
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
    <div className="app">
      <Toolbar onShowAssumptions={() => setShowAssumptions(true)} />
      <Hierarchy />
      <Viewport />
      <aside className="panel right" aria-label="Properties and measurement">
        <Properties />
        <ProbePanel />
        <AxisProfileChart />
      </aside>
      <StatusBar />
      {showAssumptions && <AssumptionsDialog onClose={() => setShowAssumptions(false)} />}
    </div>
  );
}
