import { useRef } from "react";

import { api, ApiError } from "../api/client";
import { isFinished } from "../api/jobs";
import type { AppliedDriveMode } from "../api/types";
import { labelFromFileName, parseSceneFile, SCENE_FILE_TYPE, sceneFileName, sceneFileText } from "../state/sceneFile";
import { type CameraPreset, useApp } from "../state/store";
import type { FieldUnit, LengthUnit } from "../units/units";

const DRIVE_MODE_LABELS: Record<AppliedDriveMode, string> = {
  gradient: "Gradient (null at centre)",
  uniform_x: "Uniform X",
  uniform_y: "Uniform Y",
  uniform_z: "Uniform Z",
};

/** Values of the drive-mode selector that are not geometric drive modes. */
const HOLD = "hold";
const MANUAL = "manual";

const CAMERA_LABELS: Record<CameraPreset, string> = { iso: "Iso", front: "Front", side: "Side", top: "Top" };

function message(error: unknown): string {
  return error instanceof ApiError || error instanceof Error ? error.message : String(error);
}

function Segmented<T extends string>(props: {
  label: string;
  options: readonly T[];
  value: T;
  onChange: (value: T) => void;
  testId: string;
}) {
  return (
    <div className="segmented" role="group" aria-label={props.label}>
      {props.options.map((option) => (
        <button
          key={option}
          type="button"
          className={option === props.value ? "active" : ""}
          aria-pressed={option === props.value}
          data-testid={`${props.testId}-${option}`}
          onClick={() => props.onChange(option)}
        >
          {option}
        </button>
      ))}
    </div>
  );
}

export function Toolbar({ onShowAssumptions }: { onShowAssumptions: () => void }) {
  const presets = useApp((s) => s.presets);
  const presetId = useApp((s) => s.presetId);
  const scene = useApp((s) => s.scene);
  const units = useApp((s) => s.units);
  const holding = useApp((s) => s.hold.active);
  const scoring = useApp((s) => s.score.active);
  const sceneLabel = useApp((s) => s.sceneLabel);
  const optimising = useApp((s) => s.optimise.open);
  const windingOpen = useApp((s) => s.winding.open);
  const searchState = useApp((s) => s.optimise.job?.state ?? null);
  const fileInput = useRef<HTMLInputElement>(null);
  const controlling = useApp((s) => s.control !== null);
  const {
    loadScene,
    replaceScene,
    setUnits,
    setCamera,
    setNotice,
    setHoldActive,
    setHoldLimits,
    setHeat,
    setScoreActive,
    setOptimiseOpen,
    enterControl,
    leaveControl,
  } = useApp.getState();

  const saveScene = () => {
    if (!scene) return;
    const preset = presets.find((p) => p.id === presetId);
    const url = URL.createObjectURL(new Blob([sceneFileText(scene)], { type: SCENE_FILE_TYPE }));
    const link = document.createElement("a");
    link.href = url;
    link.download = sceneFileName(scene, preset?.name ?? sceneLabel);
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const openScene = async (file: File) => {
    try {
      const parsed = parseSceneFile(await file.text());
      if (!parsed.ok) {
        setNotice(`Could not open ${file.name}: ${parsed.error}`);
        return;
      }
      // The server checks the scene against the schema and the model, and says what is wrong.
      loadScene(await api.validateScene(parsed.document), null, labelFromFileName(file.name));
      // A design is judged, and operated, under the limits and the heat model it was made for.
      const { limits, heat } = parsed.design ?? {};
      if (limits) setHoldLimits({ ...limits, peak_current_A: limits.peak_current_A ?? null });
      if (heat) setHeat(heat);
    } catch (error) {
      setNotice(`Could not open ${file.name}: ${message(error)}`);
    }
  };

  const loadPreset = async (id: string) => {
    try {
      loadScene(await api.preset(id), id);
    } catch (error) {
      setNotice(`Could not load preset: ${message(error)}`);
    }
  };

  const applyDriveMode = async (mode: AppliedDriveMode) => {
    if (!scene) return;
    try {
      replaceScene(await api.setDriveMode(scene, mode));
    } catch (error) {
      setNotice(`Could not apply drive mode: ${message(error)}`);
    }
  };

  const driveMode = scene?.drive_mode ?? null;

  const chooseDrive = (value: string) => {
    if (value === HOLD) {
      setHoldActive(true);
      return;
    }
    // Leaving hold mode keeps the solved currents in the coils.
    setHoldActive(false);
    if (value !== MANUAL) void applyDriveMode(value as AppliedDriveMode);
  };

  return (
    <header className="toolbar">
      <div className="brand">
        FluxLab <span className="version">V0.1</span>
      </div>

      {scene && (
        <div className="tool">
          <span>Mode</span>
          <div className="segmented" role="group" aria-label="Mode">
            <button
              type="button"
              className={controlling ? "" : "active"}
              aria-pressed={!controlling}
              data-testid="mode-design"
              title="Edit the design: coils, workspace, ball, limits"
              onClick={leaveControl}
            >
              Design
            </button>
            <button
              type="button"
              className={controlling ? "active" : ""}
              aria-pressed={controlling}
              data-testid="mode-control"
              title="Operate the design: move the ball and see the current, voltage and power each coil and the whole set draws to hold it there. The design is not changed."
              onClick={enterControl}
            >
              Control
            </button>
          </div>
        </div>
      )}

      <label className="tool">
        <span>Preset</span>
        <select
          data-testid="preset-select"
          value={presetId ?? ""}
          onChange={(e) => void loadPreset(e.currentTarget.value)}
        >
          {presetId === null && <option value="">{sceneLabel ?? "Custom"}</option>}
          {presets.map((p) => (
            <option key={p.id} value={p.id} title={p.description}>
              {p.name}
            </option>
          ))}
        </select>
      </label>

      <div className="tool">
        <span>Scene</span>
        <div className="segmented" role="group" aria-label="Scene file">
          <button
            type="button"
            data-testid="scene-open"
            title="Open a scene or a design saved as a file. It replaces the scene being edited."
            onClick={() => fileInput.current?.click()}
          >
            Open…
          </button>
          <button
            type="button"
            data-testid="scene-save"
            disabled={!scene}
            title="Save the scene as a file: coils, workspace and ball, as JSON with its schema version"
            onClick={saveScene}
          >
            Save
          </button>
        </div>
        <input
          ref={fileInput}
          type="file"
          accept=".json,application/json"
          hidden
          data-testid="scene-file"
          onChange={(e) => {
            const file = e.currentTarget.files?.[0];
            // Reset, so that opening the same file again is a change.
            e.currentTarget.value = "";
            if (file) void openScene(file);
          }}
        />
      </div>

      {scene && !controlling && (
        <label
          className="tool"
          title={
            holding
              ? "The coil currents are solved for, so that the ball is balanced where it is. Choosing another mode keeps them."
              : "A drive mode sets polarity and enabled states from coil geometry; currents are not changed. Hold ball solves for the currents instead."
          }
        >
          <span>Drive mode</span>
          <select
            data-testid="drive-mode-select"
            value={holding ? HOLD : (driveMode ?? MANUAL)}
            onChange={(e) => chooseDrive(e.currentTarget.value)}
          >
            {driveMode === null && <option value={MANUAL}>Manual (currents as entered)</option>}
            {driveMode === "custom" && (
              <option value="custom" disabled>
                Custom (edited by hand)
              </option>
            )}
            {driveMode !== null &&
              (Object.keys(DRIVE_MODE_LABELS) as AppliedDriveMode[]).map((mode) => (
                <option key={mode} value={mode}>
                  {DRIVE_MODE_LABELS[mode]}
                </option>
              ))}
            <option value={HOLD}>Hold ball (solve currents)</option>
          </select>
        </label>
      )}

      {scene && !controlling && (
        <button
          type="button"
          className={scoring ? "active" : ""}
          aria-pressed={scoring}
          data-testid="score-toggle"
          title="Score this coil layout over the whole ball-centre region: where the ball is held, and the worst and the median of power, current, fall-away time and force reserve"
          onClick={() => setScoreActive(!scoring)}
        >
          Score layout
        </button>
      )}

      {scene && !controlling && (
        <button
          type="button"
          className={optimising ? "active" : ""}
          aria-pressed={optimising}
          data-testid="optimise-toggle"
          data-search={searchState ?? ""}
          title="Find the smallest coils that hold the ball over the whole ball-centre region within your limits, or the layout that holds it at the least power"
          onClick={() => setOptimiseOpen(!optimising)}
        >
          Optimise
          {searchState !== null && !isFinished(searchState) ? " · running" : searchState === "done" ? " · done" : ""}
        </button>
      )}

      {scene && !controlling && (
        <button
          type="button"
          className={windingOpen ? "active" : ""}
          aria-pressed={windingOpen}
          data-testid="winding-toggle"
          disabled={scene.coils.length === 0}
          title="The winding spec of the coils: turns, wire gauge, resistance, copper mass, heat limit and what the coils ask of the drivers; as a table to build from"
          onClick={() => useApp.getState().setWindingPanel({ open: !windingOpen })}
        >
          Winding spec
        </button>
      )}

      <div className="spacer" />

      <div className="tool">
        <span>View</span>
        <div className="segmented" role="group" aria-label="Camera view">
          {(Object.keys(CAMERA_LABELS) as CameraPreset[]).map((preset) => (
            <button key={preset} type="button" onClick={() => setCamera(preset)} data-testid={`camera-${preset}`}>
              {CAMERA_LABELS[preset]}
            </button>
          ))}
        </div>
      </div>

      <div className="tool">
        <span>Units</span>
        <Segmented<LengthUnit>
          label="Length unit"
          testId="unit-length"
          options={["mm", "in"]}
          value={units.length}
          onChange={(length) => setUnits({ length })}
        />
        <Segmented<FieldUnit>
          label="Field unit"
          testId="unit-field"
          options={["mT", "G"]}
          value={units.field}
          onChange={(field) => setUnits({ field })}
        />
      </div>

      <button type="button" className="ghost" onClick={onShowAssumptions} data-testid="assumptions-button">
        Assumptions
      </button>
    </header>
  );
}
