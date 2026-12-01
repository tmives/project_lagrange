import type { Coil, Vec3 } from "../api/types";
import { axisFromQuat, quatFromAxis } from "../state/geometry";
import { ampereTurns, findCoil, geometryProblem, isFilament } from "../state/scene";
import { useApp } from "../state/store";
import { LengthInput, PositionInput, Row } from "../ui/fields";
import { NumberInput } from "../ui/NumberInput";
import { formatLength, formatSignificant, trimNumber } from "../units/units";

const AXIS_PRESETS: { label: string; axis: Vec3 }[] = [
  { label: "+X", axis: [1, 0, 0] },
  { label: "−X", axis: [-1, 0, 0] },
  { label: "+Y", axis: [0, 1, 0] },
  { label: "−Y", axis: [0, -1, 0] },
  { label: "+Z", axis: [0, 0, 1] },
  { label: "−Z", axis: [0, 0, -1] },
];

function CoilProperties({ coil }: { coil: Coil }) {
  const lengthUnit = useApp((s) => s.units.length);
  const { updateGeometry, updateDrive, renameCoil } = useApp.getState();
  const g = coil.geometry;
  const d = coil.drive;
  const axis = axisFromQuat(g.orientation_quat_xyzw);
  const filament = isFilament(g);
  const problemWith = (patch: Partial<typeof g>) => geometryProblem({ ...g, ...patch });

  const setAxis = (next: Vec3) => {
    const quat = quatFromAxis(next);
    if (quat) updateGeometry(coil.id, { orientation_quat_xyzw: quat });
  };

  return (
    <>
      <h2>Coil</h2>
      <Row label="Name">
        <input
          type="text"
          value={coil.name}
          maxLength={120}
          aria-label="Coil name"
          data-testid="coil-name"
          onChange={(e) => renameCoil(coil.id, e.currentTarget.value)}
        />
      </Row>
      <label className="check">
        <input
          type="checkbox"
          checked={d.enabled}
          data-testid="coil-enabled"
          onChange={(e) => updateDrive(coil.id, { enabled: e.currentTarget.checked })}
        />
        Enabled
      </label>

      <h3>Placement</h3>
      <PositionInput
        label="Position"
        testId="coil-position"
        value_m={g.position_m}
        onCommit_m={(position_m) => updateGeometry(coil.id, { position_m })}
      />
      <Row label="Axis">
        <span className="triple">
          {(["X", "Y", "Z"] as const).map((name, k) => (
            <NumberInput
              key={name}
              label={`Axis ${name}`}
              testId={`coil-axis-${name.toLowerCase()}`}
              value={Number(trimNumber(axis[k]!, 4))}
              format={(v) => trimNumber(v, 4)}
              step={0.1}
              validate={(v) => {
                const next: Vec3 = [axis[0], axis[1], axis[2]];
                next[k] = v;
                return quatFromAxis(next) ? null : "Axis cannot be the zero vector";
              }}
              onCommit={(v) => {
                const next: Vec3 = [axis[0], axis[1], axis[2]];
                next[k] = v;
                setAxis(next);
              }}
            />
          ))}
        </span>
      </Row>
      <div className="button-row tight" role="group" aria-label="Axis direction">
        {AXIS_PRESETS.map((p) => (
          <button key={p.label} type="button" onClick={() => setAxis(p.axis)} data-testid={`coil-axis-${p.label}`}>
            {p.label}
          </button>
        ))}
      </div>
      <p className="hint">Direction of B at the coil centre for positive current and polarity. Normalised on entry.</p>

      <h3>Winding</h3>
      <Row label="Model">
        <select
          value={filament ? "filament" : "section"}
          data-testid="coil-model"
          onChange={(e) => {
            const mean = g.inner_radius_m + g.outer_radius_m;
            if (e.currentTarget.value === "filament") {
              updateGeometry(coil.id, { inner_radius_m: mean / 2, outer_radius_m: mean / 2, length_m: 0 });
            } else {
              const halfThickness = Math.min(0.01, mean / 4);
              updateGeometry(coil.id, {
                inner_radius_m: mean / 2 - halfThickness,
                outer_radius_m: mean / 2 + halfThickness,
                length_m: 0.03,
              });
            }
          }}
        >
          <option value="section">Rectangular section (ID / OD / length)</option>
          <option value="filament">Filament (mean diameter)</option>
        </select>
      </Row>
      {filament ? (
        <>
          <Row label="Mean diameter" unit={lengthUnit}>
            <LengthInput
              label="Mean diameter"
              testId="coil-mean-diameter"
              value_m={2 * g.inner_radius_m}
              validate_m={(v) => (v > 0 ? null : "Must be greater than zero")}
              onCommit_m={(v) => updateGeometry(coil.id, { inner_radius_m: v / 2, outer_radius_m: v / 2 })}
            />
          </Row>
          <p className="hint warn">
            A single filament ignores winding thickness and length. For a thick coil it can be several percent wrong
            near the coil (5 % at the centre of a 60/100 mm × 30 mm coil).
          </p>
        </>
      ) : (
        <>
          <Row label="Inner diameter" unit={lengthUnit}>
            <LengthInput
              label="Inner diameter"
              testId="coil-id"
              value_m={2 * g.inner_radius_m}
              validate_m={(v) => problemWith({ inner_radius_m: v / 2 })}
              onCommit_m={(v) => updateGeometry(coil.id, { inner_radius_m: v / 2 })}
            />
          </Row>
          <Row label="Outer diameter" unit={lengthUnit}>
            <LengthInput
              label="Outer diameter"
              testId="coil-od"
              value_m={2 * g.outer_radius_m}
              validate_m={(v) => problemWith({ outer_radius_m: v / 2 })}
              onCommit_m={(v) => updateGeometry(coil.id, { outer_radius_m: v / 2 })}
            />
          </Row>
          <Row label="Length" unit={lengthUnit}>
            <LengthInput
              label="Winding length"
              testId="coil-length"
              value_m={g.length_m}
              validate_m={(v) => problemWith({ length_m: v })}
              onCommit_m={(v) => updateGeometry(coil.id, { length_m: v })}
            />
          </Row>
        </>
      )}
      <Row label="Turns">
        <NumberInput
          label="Turns"
          testId="coil-turns"
          integer
          value={g.turns}
          format={(v) => trimNumber(v, 0)}
          validate={(v) => (v >= 1 ? null : "At least 1 turn")}
          onCommit={(turns) => updateGeometry(coil.id, { turns })}
        />
      </Row>

      <h3>Drive</h3>
      <Row label="Current" unit="A">
        <NumberInput
          label="Current (A)"
          testId="coil-current"
          value={d.current_A}
          format={(v) => trimNumber(v, 4)}
          step={0.1}
          onCommit={(current_A) => updateDrive(coil.id, { current_A })}
        />
      </Row>
      <Row label="Polarity">
        <div className="segmented" role="group" aria-label="Polarity">
          {([1, -1] as const).map((p) => (
            <button
              key={p}
              type="button"
              className={d.polarity === p ? "active" : ""}
              aria-pressed={d.polarity === p}
              data-testid={`coil-polarity-${p > 0 ? "pos" : "neg"}`}
              onClick={() => updateDrive(coil.id, { polarity: p })}
            >
              {p > 0 ? "+1" : "−1"}
            </button>
          ))}
        </div>
      </Row>

      <dl className="derived">
        <dt>Effective ampere-turns</dt>
        <dd data-testid="coil-ampere-turns">
          {d.enabled ? `${formatSignificant(ampereTurns(coil), 4)} A·t` : "0 (disabled)"}
        </dd>
        <dt>Mean diameter</dt>
        <dd>
          {formatLength(g.inner_radius_m + g.outer_radius_m, lengthUnit)} {lengthUnit}
        </dd>
      </dl>
    </>
  );
}

function WorkspaceProperties() {
  const workspace = useApp((s) => s.scene?.workspace);
  const lengthUnit = useApp((s) => s.units.length);
  const { updateWorkspace } = useApp.getState();
  if (!workspace) return null;
  const [lower, upper] = workspace.bounds_m;

  return (
    <>
      <h2>Workspace</h2>
      <p className="hint">
        The control volume: the region of interest and the reference for default views. Coils may sit outside it, and
        the field is computed wherever a view asks for it.
      </p>
      <PositionInput
        label="Lower corner"
        testId="workspace-lower"
        value_m={lower}
        onCommit_m={(next) => {
          if (next.every((v, k) => v < upper[k]!)) updateWorkspace({ bounds_m: [next, upper] });
        }}
      />
      <PositionInput
        label="Upper corner"
        testId="workspace-upper"
        value_m={upper}
        onCommit_m={(next) => {
          if (next.every((v, k) => v > lower[k]!)) updateWorkspace({ bounds_m: [lower, next] });
        }}
      />
      <Row label="Grid spacing" unit={lengthUnit}>
        <LengthInput
          label="Grid spacing"
          testId="workspace-grid"
          value_m={workspace.grid_spacing_m}
          validate_m={(v) => (v > 0 ? null : "Must be greater than zero")}
          onCommit_m={(grid_spacing_m) => updateWorkspace({ grid_spacing_m })}
        />
      </Row>
      <dl className="derived">
        <dt>Size</dt>
        <dd data-testid="workspace-size">
          {[0, 1, 2].map((k) => formatLength(upper[k]! - lower[k]!, lengthUnit)).join(" × ")} {lengthUnit}
        </dd>
      </dl>
    </>
  );
}

export function Properties() {
  const scene = useApp((s) => s.scene);
  const selection = useApp((s) => s.selection);
  const coil = scene && selection?.kind === "coil" ? findCoil(scene, selection.id) : undefined;

  return (
    <section className="panel-section" aria-label="Properties">
      {coil ? (
        // Keyed by coil so half-typed values never carry over to another coil.
        <CoilProperties key={coil.id} coil={coil} />
      ) : selection?.kind === "workspace" ? (
        <WorkspaceProperties />
      ) : (
        <>
          <h2>Properties</h2>
          <p className="hint">Select a coil or the workspace to edit it.</p>
        </>
      )}
    </section>
  );
}
