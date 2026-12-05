import type { Coil, Target, Vec3, WorkspaceShape } from "../api/types";
import { axisFromQuat, quatFromAxis } from "../state/geometry";
import {
  ampereTurns,
  findCoil,
  geometryProblem,
  isFilament,
  sizeLabel,
  unitVector,
  workspaceWithShape,
} from "../state/scene";
import { useApp } from "../state/store";
import { LengthInput, PositionInput, Row } from "../ui/fields";
import { NumberInput } from "../ui/NumberInput";
import {
  densityFromSI,
  densityToSI,
  formatCurrentDensity,
  formatForce,
  formatGradient,
  formatLength,
  formatPower,
  formatSignificant,
  gradientUnit,
  massFromSI,
  massToSI,
  trimNumber,
} from "../units/units";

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
  const holding = useApp((s) => s.hold.active);
  const copper = useApp((s) => s.results.copper.data?.coils.find((c) => c.coil_id === coil.id) ?? null);
  const heat = useApp((s) => s.heat);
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
      {!filament && (
        <Row label="Copper fill">
          <NumberInput
            label="Copper fill factor"
            testId="coil-fill-factor"
            value={g.fill_factor}
            format={(v) => trimNumber(v, 3)}
            step={0.05}
            validate={(v) => (v > 0 && v <= 1 ? null : "Between 0 and 1")}
            onCommit={(fill_factor) => updateGeometry(coil.id, { fill_factor })}
          />
        </Row>
      )}

      <h3>Drive</h3>
      <Row label="Current" unit="A">
        <NumberInput
          label="Current (A)"
          testId="coil-current"
          value={d.current_A}
          format={(v) => trimNumber(v, 4)}
          step={0.1}
          disabled={holding}
          onCommit={(current_A) => updateDrive(coil.id, { current_A })}
        />
      </Row>
      {holding && (
        <p className="hint" data-testid="coil-current-held">
          Hold mode is on: the current is solved for, not entered.
        </p>
      )}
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
        {!filament && (
          <>
            <dt title="Copper at 20 °C, from the winding section, the turns and the fill factor">Resistance</dt>
            <dd data-testid="coil-resistance">
              {copper?.resistance_ohm != null ? `${formatSignificant(copper.resistance_ohm, 4)} Ω` : "—"}
            </dd>
            <dt>Voltage</dt>
            <dd data-testid="coil-voltage">
              {copper?.voltage_V != null ? `${formatSignificant(Math.abs(copper.voltage_V), 3)} V` : "—"}
            </dd>
            <dt>Copper power</dt>
            <dd data-testid="coil-power">{copper?.power_W != null ? `${formatPower(copper.power_W)} W` : "—"}</dd>
            <dt title="The temperature the winding settles at if this current is kept up, and the largest current it carries within the heat limit">
              Steady temperature
            </dt>
            <dd data-testid="coil-temperature" className={copper?.over_temperature ? "over" : ""}>
              {copper?.continuous_current_A == null
                ? "—"
                : `${
                    copper.temperature_rise_K == null
                      ? "none (runs away)"
                      : `${(heat.ambient_C + copper.temperature_rise_K).toFixed(1)} °C`
                  }; heat limit ${formatSignificant(copper.continuous_current_A, 3)} A`}
            </dd>
            <dt title="Current over the copper cross-section">Current density</dt>
            <dd data-testid="coil-current-density">
              {copper?.current_density_A_per_m2 != null
                ? `${formatCurrentDensity(Math.abs(copper.current_density_A_per_m2))} A/mm²`
                : "—"}
            </dd>
          </>
        )}
      </dl>
      {!filament && (
        <p className="hint">
          The fill factor is the share of the winding section that is copper. Resistance scales with turns², so at a
          given ampere-turns the power does not depend on the number of turns.
        </p>
      )}
    </>
  );
}

function TargetProperties({ target }: { target: Target }) {
  const lengthUnit = useApp((s) => s.units.length);
  const fieldUnit = useApp((s) => s.units.field);
  // What follows from the description (moment, mass, weight) is the engine's
  // statement about the ball, read from the last force result.
  const forces = useApp((s) => s.results.ball.data?.target ?? null);
  const { updateTarget } = useApp.getState();
  const derived = forces?.properties ?? null;
  const direction = target.moment_direction ?? null;
  const settled = (forces?.moment_A_m2[0] ?? null) as Vec3 | null;
  const positive = (v: number) => (v > 0 ? null : "Must be greater than zero");

  const setDirection = (next: Vec3) => {
    const unit = unitVector(next);
    if (unit) updateTarget({ moment_direction: unit });
  };

  return (
    <>
      <h2>Ball</h2>
      <p className="hint">
        A uniformly magnetised sphere: the object the coils act on. The force on it is shown under “Force on the ball”.
      </p>
      <Row label="Name">
        <input
          type="text"
          value={target.name}
          maxLength={120}
          aria-label="Ball name"
          data-testid="target-name"
          onChange={(e) => updateTarget({ name: e.currentTarget.value })}
        />
      </Row>
      <PositionInput
        label="Position"
        testId="target-position"
        value_m={target.position_m}
        onCommit_m={(position_m) => updateTarget({ position_m })}
      />

      <h3>Magnet</h3>
      <Row label="Diameter" unit={lengthUnit}>
        <LengthInput
          label="Ball diameter"
          testId="target-diameter"
          value_m={target.diameter_m}
          validate_m={positive}
          onCommit_m={(diameter_m) => updateTarget({ diameter_m })}
        />
      </Row>
      <Row label="Remanence Br" unit="T">
        <NumberInput
          label="Remanence Br (T)"
          testId="target-remanence"
          value={target.remanence_T}
          format={(v) => trimNumber(v, 4)}
          step={0.01}
          validate={positive}
          disabled={target.moment_A_m2 != null}
          onCommit={(remanence_T) => updateTarget({ remanence_T })}
        />
      </Row>
      <Row label="Density" unit="g/cm³">
        <NumberInput
          label="Density (g/cm³)"
          testId="target-density"
          value={Number(trimNumber(densityFromSI(target.density_kg_m3), 4))}
          format={(v) => trimNumber(v, 4)}
          step={0.1}
          validate={positive}
          disabled={target.mass_kg != null}
          onCommit={(v) => updateTarget({ density_kg_m3: densityToSI(v) })}
        />
      </Row>
      <label className="check">
        <input
          type="checkbox"
          checked={target.moment_A_m2 != null}
          disabled={target.moment_A_m2 == null && !derived}
          data-testid="target-use-moment"
          onChange={(e) =>
            updateTarget({
              moment_A_m2: e.currentTarget.checked && derived ? Number(derived.moment_A_m2.toPrecision(4)) : null,
            })
          }
        />
        Use a measured moment instead of Br × volume
      </label>
      {target.moment_A_m2 != null && (
        <Row label="Moment" unit="A·m²">
          <NumberInput
            label="Measured moment (A·m²)"
            testId="target-moment"
            value={target.moment_A_m2}
            format={(v) => trimNumber(v, 5)}
            step={0.01}
            validate={positive}
            onCommit={(moment_A_m2) => updateTarget({ moment_A_m2 })}
          />
        </Row>
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={target.mass_kg != null}
          disabled={target.mass_kg == null && !derived}
          data-testid="target-use-mass"
          onChange={(e) =>
            updateTarget({
              mass_kg: e.currentTarget.checked && derived ? Number(derived.mass_kg.toPrecision(4)) : null,
            })
          }
        />
        Use a measured mass instead of density × volume
      </label>
      {target.mass_kg != null && (
        <Row label="Mass" unit="g">
          <NumberInput
            label="Measured mass (g)"
            testId="target-mass"
            value={Number(trimNumber(massFromSI(target.mass_kg), 4))}
            format={(v) => trimNumber(v, 4)}
            step={0.1}
            validate={positive}
            onCommit={(v) => updateTarget({ mass_kg: massToSI(v) })}
          />
        </Row>
      )}

      <h3>Orientation</h3>
      <Row label="Moment">
        <div className="segmented" role="group" aria-label="Orientation of the moment">
          <button
            type="button"
            className={direction === null ? "active" : ""}
            aria-pressed={direction === null}
            data-testid="target-orientation-free"
            onClick={() => updateTarget({ moment_direction: null })}
          >
            Free
          </button>
          <button
            type="button"
            className={direction !== null ? "active" : ""}
            aria-pressed={direction !== null}
            data-testid="target-orientation-fixed"
            onClick={() => {
              // Start from the direction the free ball has now, so nothing jumps.
              if (direction === null) updateTarget({ moment_direction: (settled && unitVector(settled)) ?? [0, 0, 1] });
            }}
          >
            Fixed
          </button>
        </div>
      </Row>
      {direction !== null ? (
        <>
          <Row label="Direction">
            <span className="triple">
              {(["X", "Y", "Z"] as const).map((name, k) => (
                <NumberInput
                  key={name}
                  label={`Moment direction ${name}`}
                  testId={`target-direction-${name.toLowerCase()}`}
                  value={Number(trimNumber(direction[k]!, 4))}
                  format={(v) => trimNumber(v, 4)}
                  step={0.1}
                  validate={(v) => {
                    const next: Vec3 = [direction[0], direction[1], direction[2]];
                    next[k] = v;
                    return unitVector(next) ? null : "Direction cannot be the zero vector";
                  }}
                  onCommit={(v) => {
                    const next: Vec3 = [direction[0], direction[1], direction[2]];
                    next[k] = v;
                    setDirection(next);
                  }}
                />
              ))}
            </span>
          </Row>
          <div className="button-row tight" role="group" aria-label="Moment direction">
            {AXIS_PRESETS.map((p) => (
              <button key={p.label} type="button" onClick={() => setDirection(p.axis)} data-testid={`target-direction-${p.label}`}>
                {p.label}
              </button>
            ))}
          </div>
          <p className="hint">
            The moment (south to north pole) is held in this direction, as for a ball fixed in a holder. The force is
            then linear in the coil currents, and the coils also put a torque on the ball. Normalised on entry.
          </p>
        </>
      ) : (
        <p className="hint">
          The ball is free to turn, so its moment lies along B at its centre and it is pulled toward stronger field,
          whatever the sign of the currents.
        </p>
      )}

      <dl className="derived">
        <dt>Dipole moment</dt>
        <dd data-testid="target-derived-moment">{derived ? `${formatSignificant(derived.moment_A_m2, 4)} A·m²` : "—"}</dd>
        <dt>Mass</dt>
        <dd data-testid="target-derived-mass">{derived ? `${formatSignificant(massFromSI(derived.mass_kg), 4)} g` : "—"}</dd>
        <dt>Weight</dt>
        <dd data-testid="target-derived-weight">{derived ? `${formatForce(derived.weight_mag_N)} mN` : "—"}</dd>
        <dt>Gradient that carries the weight</dt>
        <dd data-testid="target-derived-lift">
          {derived ? `${formatGradient(derived.lift_gradient_T_per_m, fieldUnit)} ${gradientUnit(fieldUnit)}` : "—"}
        </dd>
      </dl>
    </>
  );
}

const WORKSPACE_SHAPES: { shape: WorkspaceShape; label: string }[] = [
  { shape: "box", label: "Box" },
  { shape: "sphere", label: "Sphere" },
];

function WorkspaceProperties() {
  const workspace = useApp((s) => s.scene?.workspace);
  const lengthUnit = useApp((s) => s.units.length);
  const regions = useApp((s) => s.results.regions.data);
  const coils = useApp((s) => s.scene?.coils);
  const { setWorkspace, updateWorkspace } = useApp.getState();
  if (!workspace) return null;
  const region = regions?.ball_centre_region_m ?? null;
  const inside = regions?.inside_keepout_coil_ids ?? [];
  const coilName = (id: string) => coils?.find((c) => c.id === id)?.name || id;
  const notNegative = (v: number) => (v >= 0 ? null : "Cannot be negative");
  const sphere = workspace.shape === "sphere";

  return (
    <>
      <h2>Workspace</h2>
      <p className="hint">
        The control volume: the region of interest and the reference for default views. Coils may sit outside it, and
        the field is computed wherever a view asks for it.
      </p>
      <Row label="Shape">
        <div className="segmented" role="group" aria-label="Shape of the workspace">
          {WORKSPACE_SHAPES.map(({ shape, label }) => (
            <button
              key={shape}
              type="button"
              className={workspace.shape === shape ? "active" : ""}
              aria-pressed={workspace.shape === shape}
              onClick={() => setWorkspace(workspaceWithShape(workspace, shape))}
              data-testid={`workspace-shape-${shape}`}
            >
              {label}
            </button>
          ))}
        </div>
      </Row>
      {workspace.shape === "sphere" ? (
        <>
          <PositionInput
            label="Centre"
            testId="workspace-center"
            value_m={workspace.center_m}
            onCommit_m={(center_m) => setWorkspace({ ...workspace, center_m })}
          />
          <Row label="Radius" unit={lengthUnit}>
            <LengthInput
              label="Radius of the workspace"
              testId="workspace-radius"
              value_m={workspace.radius_m}
              validate_m={(v) => (v > 0 ? null : "Must be greater than zero")}
              onCommit_m={(radius_m) => setWorkspace({ ...workspace, radius_m })}
            />
          </Row>
        </>
      ) : (
        <>
          <PositionInput
            label="Lower corner"
            testId="workspace-lower"
            value_m={workspace.bounds_m[0]}
            onCommit_m={(next) => {
              const upper = workspace.bounds_m[1];
              if (next.every((v, k) => v < upper[k]!)) setWorkspace({ ...workspace, bounds_m: [next, upper] });
            }}
          />
          <PositionInput
            label="Upper corner"
            testId="workspace-upper"
            value_m={workspace.bounds_m[1]}
            onCommit_m={(next) => {
              const lower = workspace.bounds_m[0];
              if (next.every((v, k) => v > lower[k]!)) setWorkspace({ ...workspace, bounds_m: [lower, next] });
            }}
          />
        </>
      )}
      <Row label="Grid spacing" unit={lengthUnit}>
        <LengthInput
          label="Grid spacing"
          testId="workspace-grid"
          value_m={workspace.grid_spacing_m}
          validate_m={(v) => (v > 0 ? null : "Must be greater than zero")}
          onCommit_m={(grid_spacing_m) => updateWorkspace({ grid_spacing_m })}
        />
      </Row>
      <Row label="Ball clearance" unit={lengthUnit}>
        <LengthInput
          label={`Clearance between the ball and the ${sphere ? "surface of the workspace" : "workspace faces"}`}
          testId="workspace-ball-clearance"
          value_m={workspace.ball_clearance_m}
          validate_m={notNegative}
          onCommit_m={(ball_clearance_m) => updateWorkspace({ ball_clearance_m })}
        />
      </Row>
      <Row label="Coil keep-out" unit={lengthUnit}>
        <LengthInput
          label="Margin around the workspace that windings stay out of"
          testId="workspace-coil-keepout"
          value_m={workspace.coil_keepout_m}
          validate_m={notNegative}
          onCommit_m={(coil_keepout_m) => updateWorkspace({ coil_keepout_m })}
        />
      </Row>
      <dl className="derived">
        <dt>Size</dt>
        <dd data-testid="workspace-size">{sizeLabel(workspace, lengthUnit)}</dd>
        <dt title="Where the ball's centre may be: the workspace less the ball's radius and the clearance">
          Ball-centre region
        </dt>
        <dd data-testid="workspace-ball-region">
          {region
            ? sizeLabel(region, lengthUnit)
            : regions
              ? `none: ${regions.ball_centre_region_missing ?? "no ball"}`
              : "—"}
        </dd>
        <dt title="The workspace grown by the keep-out margin">Keep-out</dt>
        <dd data-testid="workspace-keepout">{regions ? sizeLabel(regions.keepout_m, lengthUnit) : "—"}</dd>
      </dl>
      {inside.length > 0 && (
        <p className="badge warn" data-testid="workspace-keepout-violation">
          Inside the keep-out: {inside.map(coilName).join(", ")}.
        </p>
      )}
      <p className="hint">
        Maps of the hold and the layout score sample the ball-centre region (green outline). Windings are meant to
        stay outside the keep-out (amber outline); one that enters it is reported, not prevented.
      </p>
      {sphere && (
        <p className="hint" data-testid="workspace-sphere-hint">
          In a sphere the positions sampled are a box lattice drawn in to fill the ball: as many as in a box, the outer
          ones on the surface of the region. The presets stand around the cube that bounds the sphere; a search or a
          guided design draws the coils in to the keep-out sphere.
        </p>
      )}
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
      ) : selection?.kind === "target" && scene?.target ? (
        <TargetProperties target={scene.target} />
      ) : (
        <>
          <h2>Properties</h2>
          <p className="hint">Select a coil, the ball or the workspace to edit it.</p>
        </>
      )}
    </section>
  );
}
