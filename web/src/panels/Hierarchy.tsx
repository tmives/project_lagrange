import type { Workspace } from "../api/types";
import { autoSliceHalfExtent, planeNormalAxis, sizeLabel, type SlicePlaneName, workspaceSize } from "../state/scene";
import {
  ARROW_DENSITY,
  type ArrowQuantity,
  type ArrowView,
  LINE_SEEDS,
  type LineView,
  MAP_NODES,
  type SliceQuantity,
  useApp,
} from "../state/store";
import { LengthInput, Row } from "../ui/fields";
import { NumberInput } from "../ui/NumberInput";
import { formatLength, type LengthUnit, trimNumber } from "../units/units";
import type { ArrowScale } from "../viz/arrows";
import type { ColorScale } from "../viz/colormaps";
import { MAP_QUANTITIES, MAP_QUANTITY_LABELS } from "../viz/holdmap";

const PLANE_LABELS: Record<SlicePlaneName, string> = {
  xz: "XZ (vertical, through Y)",
  yz: "YZ (vertical, through X)",
  xy: "XY (horizontal, through Z)",
};
const AXIS_NAMES = ["X", "Y", "Z"] as const;

/** The one number that sets how many lines are started, per way of starting them. */
const LINE_SEED_SETTINGS = {
  coils: {
    key: "coilCount",
    label: "Lines",
    unit: undefined,
    description: "Number of field lines, shared between the coils",
    limits: LINE_SEEDS.coils,
  },
  slice: {
    key: "planeDensity",
    label: "Density",
    unit: "/side",
    description: "Start points per side of the slice",
    limits: LINE_SEEDS.plane,
  },
  volume: {
    key: "volumeDensity",
    label: "Density",
    unit: "/side",
    description: "Start points along the longest workspace side",
    limits: LINE_SEEDS.volume,
  },
} as const;

function workspaceSummary(workspace: Workspace, unit: LengthUnit): string {
  if (workspace.shape === "sphere") return sizeLabel(workspace, unit);
  const sides = workspaceSize(workspace).map((v) => formatLength(v, unit));
  return sides.every((side) => side === sides[0]) ? `${sides[0]} ${unit} cube` : sizeLabel(workspace, unit);
}

function SceneTree() {
  const scene = useApp((s) => s.scene);
  const selection = useApp((s) => s.selection);
  const units = useApp((s) => s.units);
  // In the Control view the design is operated, not edited: the objects can be selected, nothing else.
  const editable = useApp((s) => s.control === null);
  const { select, addCoil, duplicateSelected, deleteCoil, updateDrive, addTarget, removeTarget } = useApp.getState();
  if (!scene) return null;
  const selectedCoil = selection?.kind === "coil" ? selection.id : null;

  return (
    <section className="panel-section">
      <h2>Scene</h2>
      <ul className="tree" role="listbox" aria-label="Scene objects">
        <li
          role="option"
          aria-selected={selection?.kind === "workspace"}
          className={selection?.kind === "workspace" ? "selected" : ""}
          onClick={() => select({ kind: "workspace" })}
          data-testid="tree-workspace"
        >
          <span className="tree-icon workspace-icon" />
          <span className="tree-name">Workspace</span>
          <span className="tree-meta">{workspaceSummary(scene.workspace, units.length)}</span>
        </li>
        {scene.coils.map((coil) => (
          <li
            key={coil.id}
            role="option"
            aria-selected={coil.id === selectedCoil}
            className={`${coil.id === selectedCoil ? "selected" : ""} ${coil.drive.enabled ? "" : "disabled"}`}
            onClick={() => select({ kind: "coil", id: coil.id })}
            data-testid={`tree-coil-${coil.id}`}
          >
            <input
              type="checkbox"
              checked={coil.drive.enabled}
              title={coil.drive.enabled ? "Enabled: contributes to the field" : "Disabled: contributes nothing"}
              aria-label={`${coil.name} enabled`}
              disabled={!editable}
              onClick={(e) => e.stopPropagation()}
              onChange={(e) => updateDrive(coil.id, { enabled: e.currentTarget.checked })}
            />
            <span className="tree-name">{coil.name || coil.id}</span>
            <span className="tree-meta">
              {effectiveSign(coil.drive.polarity, coil.drive.current_A)}
              {trimNumber(Math.abs(coil.drive.current_A), 3)} A
            </span>
          </li>
        ))}
        {scene.target && (
          <li
            role="option"
            aria-selected={selection?.kind === "target"}
            className={selection?.kind === "target" ? "selected" : ""}
            onClick={() => select({ kind: "target" })}
            data-testid="tree-target"
          >
            <span className="tree-icon ball-icon" />
            <span className="tree-name">{scene.target.name || "Ball"}</span>
            <span className="tree-meta">
              {formatLength(scene.target.diameter_m, units.length)} {units.length} magnet
            </span>
          </li>
        )}
      </ul>
      {editable && (
        <>
          <div className="button-row">
            <button type="button" onClick={addCoil} data-testid="add-coil">
              Add coil
            </button>
            <button type="button" onClick={duplicateSelected} disabled={!selectedCoil} data-testid="duplicate-coil">
              Duplicate
            </button>
            <button
              type="button"
              onClick={() => selectedCoil && deleteCoil(selectedCoil)}
              disabled={!selectedCoil}
              data-testid="delete-coil"
            >
              Delete
            </button>
          </div>
          <div className="button-row">
            {scene.target ? (
              <button type="button" onClick={removeTarget} data-testid="remove-target">
                Remove ball
              </button>
            ) : (
              <button
                type="button"
                onClick={addTarget}
                data-testid="add-target"
                title="A magnetic ball at the workspace centre, to see the force the coils put on it"
              >
                Add ball
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

function SliceControls() {
  const scene = useApp((s) => s.scene);
  const slice = useApp((s) => s.view.slice);
  const view = useApp((s) => s.view);
  const arrows = view.arrows;
  const lines = view.lines;
  const lengthUnit = useApp((s) => s.units.length);
  const { setSliceView, setArrowView, setLineView, setView } = useApp.getState();
  if (!scene) return null;
  const hasBall = scene.target != null;
  const showsMap = slice.quantity !== "B";
  const normal = AXIS_NAMES[planeNormalAxis(slice.plane)];
  const autoExtent = autoSliceHalfExtent(scene);
  const onPlane = arrows.placement === "slice";
  const densityLimits = onPlane ? ARROW_DENSITY.plane : ARROW_DENSITY.volume;
  const seedSetting = LINE_SEED_SETTINGS[lines.seeding];
  const seedLimits = seedSetting.limits;

  return (
    <section className="panel-section">
      <h2>Field slice</h2>
      <label className="check">
        <input
          type="checkbox"
          checked={slice.visible}
          onChange={(e) => setSliceView({ visible: e.currentTarget.checked })}
          data-testid="slice-visible"
        />
        Show slice
      </label>

      <Row label="Quantity">
        <select
          value={slice.quantity}
          onChange={(e) => setSliceView({ quantity: e.currentTarget.value as SliceQuantity })}
          data-testid="slice-quantity"
          title={hasBall ? undefined : "Add a ball to the scene to map its hold"}
        >
          <option value="B">Field |B|</option>
          <optgroup label="Hold, by ball position">
            {MAP_QUANTITIES.map((quantity) => (
              <option key={quantity} value={quantity} disabled={!hasBall}>
                {MAP_QUANTITY_LABELS[quantity]}
              </option>
            ))}
          </optgroup>
        </select>
      </Row>
      {showsMap && (
        <>
          <Row label="Positions">
            <select
              value={slice.mapNodes}
              onChange={(e) => setSliceView({ mapNodes: Number(e.currentTarget.value) })}
              data-testid="slice-map-nodes"
            >
              {MAP_NODES.map((n) => (
                <option key={n} value={n}>
                  {n} × {n}
                </option>
              ))}
            </select>
          </Row>
          <p className="hint" data-testid="slice-map-hint">
            The hold is solved with the ball&apos;s centre at each position on the cut of the ball-centre region, with
            the limits of the hold panel. Each position is a solve, so a map takes seconds. Click a cell to put the
            ball there.
          </p>
        </>
      )}

      <Row label="Field of">
        <select
          value={slice.source}
          onChange={(e) => setSliceView({ source: e.currentTarget.value })}
          data-testid="slice-source"
        >
          <option value="combined">All enabled coils</option>
          {scene.coils.map((coil) => (
            <option key={coil.id} value={coil.id}>
              {coil.name || coil.id} only
            </option>
          ))}
        </select>
      </Row>
      <Row label="Plane">
        <select
          value={slice.plane}
          onChange={(e) => setSliceView({ plane: e.currentTarget.value as SlicePlaneName, offset_m: 0 })}
          data-testid="slice-plane"
        >
          {(Object.keys(PLANE_LABELS) as SlicePlaneName[]).map((plane) => (
            <option key={plane} value={plane}>
              {PLANE_LABELS[plane]}
            </option>
          ))}
        </select>
      </Row>
      <Row label={`${normal} position`} unit={lengthUnit}>
        <LengthInput
          label={`Slice ${normal} position`}
          value_m={slice.offset_m}
          onCommit_m={(offset_m) => setSliceView({ offset_m })}
          testId="slice-offset"
        />
      </Row>
      <Row label="Half width" unit={lengthUnit}>
        <LengthInput
          label="Slice half width"
          value_m={slice.halfExtent_m ?? autoExtent}
          validate_m={(v) => (v > 0 ? null : "Must be greater than zero")}
          onCommit_m={(halfExtent_m) => setSliceView({ halfExtent_m })}
          testId="slice-half-width"
        />
      </Row>
      <div className="button-row">
        <button type="button" onClick={() => setSliceView({ halfExtent_m: null })} disabled={slice.halfExtent_m === null}>
          Fit to scene
        </button>
      </div>
      <Row label="Resolution">
        <select
          value={slice.resolution}
          onChange={(e) => setSliceView({ resolution: Number(e.currentTarget.value) })}
          data-testid="slice-resolution"
        >
          {[64, 128, 256].map((n) => (
            <option key={n} value={n}>
              {n} × {n}
            </option>
          ))}
        </select>
      </Row>
      <Row label="Colour scale">
        <select
          value={slice.scale}
          onChange={(e) => setSliceView({ scale: e.currentTarget.value as ColorScale })}
          data-testid="slice-scale"
        >
          <option value="log">Logarithmic</option>
          <option value="linear">Linear</option>
        </select>
      </Row>
      <Row label="Opacity" unit="%">
        <NumberInput
          label="Slice opacity (%)"
          value={Math.round(slice.opacity * 100)}
          format={(v) => trimNumber(v, 0)}
          step={5}
          validate={(v) => (v >= 5 && v <= 100 ? null : "Between 5 and 100")}
          onCommit={(v) => setSliceView({ opacity: v / 100 })}
        />
      </Row>
      <label className="check">
        <input
          type="checkbox"
          checked={slice.showFlags}
          onChange={(e) => setSliceView({ showFlags: e.currentTarget.checked })}
          data-testid="slice-flags"
        />
        Mark reduced-accuracy cells
      </label>

      <h2>Arrows</h2>
      <label className="check">
        <input
          type="checkbox"
          checked={arrows.visible}
          onChange={(e) => setArrowView({ visible: e.currentTarget.checked })}
          data-testid="arrows-visible"
        />
        Show arrows
      </label>
      <Row label="Quantity">
        <select
          value={arrows.quantity}
          onChange={(e) => setArrowView({ quantity: e.currentTarget.value as ArrowQuantity })}
          data-testid="arrows-quantity"
          title={hasBall ? undefined : "Add a ball to the scene to see the force on it"}
        >
          <option value="field">Field B</option>
          <option value="net_force" disabled={!hasBall}>
            Net force on the ball
          </option>
          <option value="magnetic_force" disabled={!hasBall}>
            Magnetic force on the ball
          </option>
        </select>
      </Row>
      <Row label="Placement">
        <select
          value={arrows.placement}
          onChange={(e) => setArrowView({ placement: e.currentTarget.value as ArrowView["placement"] })}
          data-testid="arrows-placement"
        >
          <option value="slice">Slice plane</option>
          <option value="volume">Workspace</option>
        </select>
      </Row>
      <Row label="Density" unit="/side">
        <NumberInput
          // Keyed by placement so a half-typed value never carries over to the other setting.
          key={arrows.placement}
          label={onPlane ? "Arrows per side of the slice" : "Arrows along the longest workspace side"}
          testId="arrows-density"
          integer
          value={onPlane ? arrows.planeDensity : arrows.volumeDensity}
          format={(v) => trimNumber(v, 0)}
          validate={(v) =>
            v >= densityLimits.min && v <= densityLimits.max
              ? null
              : `Between ${densityLimits.min} and ${densityLimits.max}`
          }
          onCommit={(v) => setArrowView(onPlane ? { planeDensity: v } : { volumeDensity: v })}
        />
      </Row>
      <Row label="Length scale">
        <select
          value={arrows.scale}
          onChange={(e) => setArrowView({ scale: e.currentTarget.value as ArrowScale })}
          data-testid="arrows-scale"
        >
          <option value="log">Logarithmic</option>
          <option value="linear">Linear</option>
        </select>
      </Row>
      {arrows.quantity === "field" ? (
        <p className="hint">
          Direction and strength of B for the coils chosen under “Field of”. No arrow is drawn inside a winding.
        </p>
      ) : (
        <p className="hint">
          Each arrow is the force the ball would feel with its centre there, from the coils chosen under “Field of”
          {arrows.quantity === "net_force" ? ", plus its weight" : ""}. No arrow is drawn where the ball would touch a
          winding.
        </p>
      )}

      <h2>Field lines</h2>
      <label className="check">
        <input
          type="checkbox"
          checked={lines.visible}
          onChange={(e) => setLineView({ visible: e.currentTarget.checked })}
          data-testid="lines-visible"
        />
        Show field lines
      </label>
      <Row label="Start from">
        <select
          value={lines.seeding}
          onChange={(e) => setLineView({ seeding: e.currentTarget.value as LineView["seeding"] })}
          data-testid="lines-seeding"
        >
          <option value="coils">Coil bores</option>
          <option value="slice">Slice plane</option>
          <option value="volume">Workspace</option>
        </select>
      </Row>
      <Row label={seedSetting.label} unit={seedSetting.unit}>
        <NumberInput
          // Keyed by seeding so a half-typed value never carries over to the other setting.
          key={lines.seeding}
          label={seedSetting.description}
          testId="lines-density"
          integer
          value={lines[seedSetting.key]}
          format={(v) => trimNumber(v, 0)}
          validate={(v) =>
            v >= seedLimits.min && v <= seedLimits.max ? null : `Between ${seedLimits.min} and ${seedLimits.max}`
          }
          onCommit={(v) => setLineView({ [seedSetting.key]: v })}
        />
      </Row>
      <Row label="Colour">
        <select
          value={lines.color}
          onChange={(e) => setLineView({ color: e.currentTarget.value as LineView["color"] })}
          data-testid="lines-color"
        >
          <option value="magnitude">By |B|</option>
          <option value="plain">Plain</option>
        </select>
      </Row>
      <p className="hint">
        Curves that follow B both ways from each start point, for the coils chosen under “Field of”. They stop at a
        winding. How close the lines are depends on where they start, not on field strength: read strength from the
        colour.
      </p>

      <h2>Display</h2>
      <Row label="Coil opacity" unit="%">
        <NumberInput
          label="Coil opacity (%)"
          value={Math.round(view.coilOpacity * 100)}
          format={(v) => trimNumber(v, 0)}
          step={5}
          validate={(v) => (v >= 5 && v <= 100 ? null : "Between 5 and 100")}
          onCommit={(v) => setView({ coilOpacity: v / 100 })}
        />
      </Row>
      <label className="check">
        <input type="checkbox" checked={view.showGrid} onChange={(e) => setView({ showGrid: e.currentTarget.checked })} />
        Dimensioned grid
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={view.showWorkspace}
          onChange={(e) => setView({ showWorkspace: e.currentTarget.checked })}
        />
        Workspace outline
      </label>
      <label className="check" title="Drawn while the scene has a ball">
        <input
          type="checkbox"
          checked={view.showRegions}
          onChange={(e) => setView({ showRegions: e.currentTarget.checked })}
          data-testid="show-regions"
        />
        Ball-centre region and coil keep-out
      </label>
    </section>
  );
}

/** Sign of polarity × current: the sense in which the coil is driven. A coil at zero shows its polarity. */
function effectiveSign(polarity: number, current_A: number): string {
  const signed = polarity * current_A;
  return signed < 0 || (signed === 0 && polarity < 0) ? "−" : "+";
}

export function Hierarchy() {
  return (
    <aside className="panel left" aria-label="Scene and view">
      <SceneTree />
      <SliceControls />
    </aside>
  );
}
