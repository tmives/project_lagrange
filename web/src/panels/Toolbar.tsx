import { api, ApiError } from "../api/client";
import type { AppliedDriveMode } from "../api/types";
import { type CameraPreset, useApp } from "../state/store";
import type { FieldUnit, LengthUnit } from "../units/units";

const DRIVE_MODE_LABELS: Record<AppliedDriveMode, string> = {
  gradient: "Gradient (null at centre)",
  uniform_x: "Uniform X",
  uniform_y: "Uniform Y",
  uniform_z: "Uniform Z",
};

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
  const { loadScene, replaceScene, setUnits, setCamera, setNotice } = useApp.getState();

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

  return (
    <header className="toolbar">
      <div className="brand">
        FluxLab <span className="version">V0.1</span>
      </div>

      <label className="tool">
        <span>Preset</span>
        <select
          data-testid="preset-select"
          value={presetId ?? ""}
          onChange={(e) => void loadPreset(e.currentTarget.value)}
        >
          {presetId === null && <option value="">Custom</option>}
          {presets.map((p) => (
            <option key={p.id} value={p.id} title={p.description}>
              {p.name}
            </option>
          ))}
        </select>
      </label>

      {driveMode !== null && (
        <label className="tool" title="Sets polarity and enabled states from coil geometry. Currents are not changed.">
          <span>Drive mode</span>
          <select
            data-testid="drive-mode-select"
            value={driveMode}
            onChange={(e) => void applyDriveMode(e.currentTarget.value as AppliedDriveMode)}
          >
            {driveMode === "custom" && (
              <option value="custom" disabled>
                Custom (edited by hand)
              </option>
            )}
            {(Object.keys(DRIVE_MODE_LABELS) as AppliedDriveMode[]).map((mode) => (
              <option key={mode} value={mode}>
                {DRIVE_MODE_LABELS[mode]}
              </option>
            ))}
          </select>
        </label>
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
