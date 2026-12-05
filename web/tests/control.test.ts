import { beforeEach, describe, expect, it } from "vitest";

import type { BoxRegion, HoldCoil, HoldResponse, ModelInfo, SphereRegion, Target, Vec3 } from "../src/api/types";
import { plantReadout } from "../src/state/control";
import { parseSceneFile } from "../src/state/sceneFile";
import { currentsSolved, DEFAULT_HOLD, DEFAULT_VIEW, useApp } from "../src/state/store";
import { designFileText } from "../src/state/winding";
import {
  clampToRegion,
  DRAG_RESOLUTION_M,
  dragPlaneNormal,
  dragPosition,
  EDGE_ON_COSINE,
  rayPlanePoint,
} from "../src/viewport/drag";
import { report, scene, scorecard } from "./fixtures";

const BALL: Target = scene().target!;
const LIMITS = { max_current_A: 5, min_field_T: 5e-4 };
const HEAT = { film_coefficient_W_per_m2_K: 12, ambient_C: 25, max_rise_K: 40 };

/** A coil of a hold at 0.5 Ω cold; warm it has 4 % more, or no steady temperature at all. */
function holdCoil(coil_id: string, current_A: number | null, patch: Partial<HoldCoil> = {}): HoldCoil {
  const solved = current_A !== null;
  return {
    coil_id,
    used: true,
    current_A,
    resistance_ohm: 0.5,
    voltage_V: solved ? 0.5 * current_A : null,
    power_W: solved ? 0.5 * current_A ** 2 : null,
    warm_resistance_ohm: solved ? 0.52 : null,
    warm_voltage_V: solved ? 0.52 * current_A : null,
    warm_power_W: solved ? 0.52 * current_A ** 2 : null,
    current_density_A_per_m2: solved ? current_A * 5.5e5 : null,
    over_limit: false,
    temperature_rise_K: solved ? 2 * current_A ** 2 : null,
    over_temperature: false,
    ...patch,
  };
}

function hold(coils: HoldCoil[], patch: Partial<HoldResponse> = {}): HoldResponse {
  const currents = coils.map((c) => c.current_A).filter((v): v is number => v !== null);
  const sum = (values: (number | null | undefined)[]) =>
    values.every((v) => v != null) ? values.reduce<number>((total, v) => total + v!, 0) : null;
  const driven = coils.filter((c) => c.current_A !== null);
  return {
    status: "feasible",
    solved: true,
    limits: LIMITS,
    heat: HEAT,
    coils,
    max_current_A: Math.max(...currents.map(Math.abs)),
    total_power_W: sum(driven.map((c) => c.power_W)),
    total_current_A: currents.reduce((total, v) => total + Math.abs(v), 0),
    total_warm_power_W: sum(driven.map((c) => c.warm_power_W)),
    max_warm_voltage_V: driven.every((c) => c.warm_voltage_V != null)
      ? Math.max(...driven.map((c) => Math.abs(c.warm_voltage_V!)))
      : null,
    max_temperature_rise_K: driven.every((c) => c.temperature_rise_K != null)
      ? Math.max(...driven.map((c) => c.temperature_rise_K!))
      : null,
    over_temperature: coils.some((c) => c.over_temperature),
    ...patch,
  } as HoldResponse;
}

describe("the Control view's readout", () => {
  it("gives each coil's current, and the voltage and power of its warm winding", () => {
    const readout = plantReadout(scene(2), hold([holdCoil("c1", -2.5), holdCoil("c2", 1.25)]));
    expect(readout.rows).toEqual([
      { id: "c1", name: "Coil 1", driven: true, current: "-2.500", voltage: "-1.30", power: "3.25", load: 0.5, overLimit: false, overTemperature: false },
      { id: "c2", name: "Coil 2", driven: true, current: "1.250", voltage: "0.650", power: "0.813", load: 0.25, overLimit: false, overTemperature: false },
    ]);
  });

  it("adds up the system: the magnitudes of the currents, and the power warm and at 20 °C", () => {
    const readout = plantReadout(scene(2), hold([holdCoil("c1", -2.5), holdCoil("c2", 1.25)]));
    expect(readout.totalCurrent).toBe("3.750");
    expect(readout.totalPower).toBe("4.06");
    expect(readout.totalPower20).toBe("3.91");
    expect(readout.largestVoltage).toBe("1.30");
    expect(readout.peakCurrent).toBe("2.500 A of 5 A");
    expect(readout.peakOver).toBe(false);
    expect(readout.hottest).toBe("37.5 °C: +12.5 K of +40 K");
  });

  it("flags a coil over the current limit, and shows no more than a full meter for it", () => {
    const readout = plantReadout(
      scene(2),
      hold([holdCoil("c1", -6.5, { over_limit: true, over_temperature: true }), holdCoil("c2", 1)], { status: "over_current" }),
    );
    expect(readout.rows[0]).toMatchObject({ load: 1, overLimit: true, overTemperature: true });
    expect(readout.peakCurrent).toBe("6.500 A of 5 A");
    expect(readout.peakOver).toBe(true);
  });

  it("leaves a disabled coil without figures, and out of the sums", () => {
    const idle = holdCoil("c2", null, { used: false, resistance_ohm: null });
    const readout = plantReadout(scene(2), hold([holdCoil("c1", 2), idle]));
    expect(readout.rows[1]).toMatchObject({ driven: false, current: "—", voltage: "—", power: "—", load: null });
    expect(readout.totalCurrent).toBe("2.000");
    expect(readout.totalPower).toBe("2.08");
  });

  it("says that a winding without a steady temperature draws without end", () => {
    const runaway = holdCoil("c1", 4.8, {
      warm_resistance_ohm: null,
      warm_voltage_V: null,
      warm_power_W: null,
      temperature_rise_K: null,
      over_temperature: true,
    });
    const readout = plantReadout(scene(2), hold([runaway, holdCoil("c2", 1)]));
    expect(readout.rows[0]).toMatchObject({ current: "4.800", voltage: "∞", power: "∞", overTemperature: true });
    expect(readout.rows[1]).toMatchObject({ power: "0.520" });
    expect(readout.totalCurrent).toBe("5.800");
    expect(readout.totalPower).toBe("∞");
    expect(readout.largestVoltage).toBe("∞");
    expect(readout.totalPower20).toBe("12.0");
    expect(readout.hottest).toBe("no steady temperature");
  });

  it("has no figures where nothing holds the ball", () => {
    const none = hold([holdCoil("c1", null), holdCoil("c2", null)], {
      status: "no_balance",
      solved: false,
      max_current_A: null,
      total_power_W: null,
      total_current_A: null,
      total_warm_power_W: null,
      max_warm_voltage_V: null,
      max_temperature_rise_K: null,
    });
    const readout = plantReadout(scene(2), none);
    expect(readout.rows.map((row) => [row.current, row.voltage, row.power, row.load])).toEqual([
      ["—", "—", "—", null],
      ["—", "—", "—", null],
    ]);
    expect(readout).toMatchObject({ totalCurrent: "—", totalPower: "—", totalPower20: "—", largestVoltage: "—", hottest: "—" });
    expect(readout.peakCurrent).toBe("— A of 5 A");
  });

  it("names a coil the scene does not have by its id", () => {
    expect(plantReadout(scene(1), hold([holdCoil("ghost", 1)])).rows[0]?.name).toBe("ghost");
  });
});

describe("the Control view in the store", () => {
  const model = { default_target: BALL, default_hold_limits: LIMITS } as ModelInfo;
  const withoutBall = () => ({ ...scene(2), target: null });
  const state = () => useApp.getState();

  beforeEach(() => {
    useApp.setState({ scene: null, presetId: null, selection: null, view: DEFAULT_VIEW, hold: DEFAULT_HOLD, control: null, model });
    state().loadScene(scene(2), "pair");
  });

  it("is off to begin with, and the currents are then entered, not solved for", () => {
    expect(state().control).toBeNull();
    expect(currentsSolved(state())).toBe(false);
    state().setHoldActive(true);
    expect(currentsSolved(state())).toBe(true);
  });

  it("selects the ball and shows the field lines and the net force when it is entered", () => {
    const design = state().scene;
    state().enterControl();
    expect(state().control).toEqual({
      design,
      selection: { kind: "coil", id: "c1" },
      arrows: { visible: false, quantity: "field" },
      linesVisible: false,
    });
    expect(state().control?.design).toBe(design);
    expect(currentsSolved(state())).toBe(true);
    expect(state().hold.active).toBe(false);
    expect(state().selection).toEqual({ kind: "target" });
    expect(state().view.arrows).toMatchObject({ visible: true, quantity: "net_force", placement: "slice" });
    expect(state().view.lines).toMatchObject({ visible: true, seeding: "coils" });
  });

  it("gives the design back as it was when it is left", () => {
    const design = state().scene;
    state().setLineView({ color: "plain" });
    state().enterControl();
    state().updateTarget({ position_m: [0.01, 0, -0.02] });
    state().applyHold(hold([holdCoil("c1", -2.5), holdCoil("c2", 1.25)]));
    state().select({ kind: "coil", id: "c2" });
    expect(state().scene?.coils.map((c) => c.drive.current_A)).toEqual([-2.5, 1.25]);
    expect(state().scene?.target?.position_m).toEqual([0.01, 0, -0.02]);

    state().leaveControl();
    expect(state().control).toBeNull();
    expect(state().scene).toBe(design);
    expect(state().selection).toEqual({ kind: "coil", id: "c1" });
    expect(state().view.arrows).toEqual(DEFAULT_VIEW.arrows);
    // Only what entering changed is put back: a setting of the user's stays.
    expect(state().view.lines).toEqual({ ...DEFAULT_VIEW.lines, color: "plain" });
    // A solve that lands after leaving does not touch the design.
    state().applyHold(hold([holdCoil("c1", -4), holdCoil("c2", 4)]));
    expect(state().scene).toBe(design);
  });

  it("adds the default ball to a scene without one, and takes it away again on leaving", () => {
    state().loadScene(withoutBall(), "bare");
    useApp.setState({ scene: withoutBall() });
    state().enterControl();
    expect(state().scene?.target).toEqual(BALL);
    expect(state().control?.design.target).toBeNull();

    state().setSliceView({ quantity: "power" });
    state().leaveControl();
    expect(state().scene?.target).toBeNull();
    // A map of the hold needs a ball: the slice goes back to the field.
    expect(state().view.slice.quantity).toBe("B");
  });

  it("does nothing without a scene, without a model for the ball, or twice", () => {
    state().enterControl();
    const entered = state().control;
    state().enterControl();
    expect(state().control).toBe(entered);
    state().leaveControl();
    state().leaveControl();
    expect(state().control).toBeNull();

    useApp.setState({ scene: withoutBall(), model: null });
    state().enterControl();
    expect(state().control).toBeNull();
    useApp.setState({ scene: null, model });
    state().enterControl();
    expect(state().control).toBeNull();
  });

  it("goes on with a scene that is loaded while it is on, as the design to operate", () => {
    state().enterControl();
    const loaded = { ...scene(3), target: null };
    state().loadScene(loaded, "triple");
    // The ball being moved is kept, as a loaded arrangement keeps the ball being studied.
    expect(state().scene?.coils).toHaveLength(3);
    expect(state().scene?.target).toEqual(BALL);
    expect(state().control?.design).toBe(state().scene);
    expect(state().selection).toEqual({ kind: "target" });
    expect(state().view.arrows.quantity).toBe("net_force");

    state().leaveControl();
    expect(state().scene?.coils).toHaveLength(3);
    expect(state().selection).toEqual({ kind: "coil", id: "c1" });
    expect(state().view.arrows).toEqual(DEFAULT_VIEW.arrows);
  });

  it("ends when the ball is removed", () => {
    state().enterControl();
    state().removeTarget();
    expect(state().control).toBeNull();
    expect(currentsSolved(state())).toBe(false);
  });

  it("keeps hold mode as it was, so that leaving goes back to it", () => {
    state().setHoldActive(true);
    state().applyHold(hold([holdCoil("c1", 2), holdCoil("c2", -2)]));
    const design = state().scene;
    state().enterControl();
    state().applyHold(hold([holdCoil("c1", 3), holdCoil("c2", -3)]));
    state().leaveControl();
    expect(state().hold.active).toBe(true);
    expect(state().scene).toBe(design);
    expect(currentsSolved(state())).toBe(true);
  });
});

describe("dragging the ball", () => {
  const X: Vec3 = [1, 0, 0];
  const Y: Vec3 = [0, 1, 0];
  const box: BoxRegion = { shape: "box", lower_m: [-0.04145, -0.04145, -0.04145], upper_m: [0.04145, 0.04145, 0.04145] };
  const sphere: SphereRegion = { shape: "sphere", center_m: [0, 0, 0.01], radius_m: 0.03 };

  it("moves it parallel to the slice plane, unless that plane is seen nearly edge-on", () => {
    const tilted: Vec3 = [0.55, -0.72, 0.42];
    expect(dragPlaneNormal(Y, tilted)).toBe(Y);
    // Looking along X the XZ plane is edge-on: the ball moves in the plane that faces the camera.
    expect(dragPlaneNormal(Y, X)).toBe(X);
    const justOff: Vec3 = [Math.sqrt(1 - (EDGE_ON_COSINE - 0.01) ** 2), EDGE_ON_COSINE - 0.01, 0];
    const justOn: Vec3 = [Math.sqrt(1 - (EDGE_ON_COSINE + 0.01) ** 2), -(EDGE_ON_COSINE + 0.01), 0];
    expect(dragPlaneNormal(Y, justOff)).toBe(justOff);
    expect(dragPlaneNormal(Y, justOn)).toBe(Y);
  });

  it("finds where the pointer's ray meets the plane", () => {
    expect(rayPlanePoint([0, -1, 0], [0, 1, 0], [0, 0, 0], Y)).toEqual([0, 0, 0]);
    const hit = rayPlanePoint([0.1, -0.5, 0.2], [0.6, 0.8, 0], [0, 0.3, 0], Y)!;
    expect(hit[0]).toBeCloseTo(0.7, 12);
    expect(hit[1]).toBeCloseTo(0.3, 12);
    expect(hit[2]).toBeCloseTo(0.2, 12);
    // A ray along the plane, and a plane behind the camera, give no point.
    expect(rayPlanePoint([0, -1, 0], X, [0, 0, 0], Y)).toBeNull();
    expect(rayPlanePoint([0, -1, 0], [0, -1, 0], [0, 0, 0], Y)).toBeNull();
  });

  it("keeps the ball's centre inside its region", () => {
    const inside: Vec3 = [0.01, -0.02, 0.03];
    expect(clampToRegion(inside, box)).toEqual(inside);
    expect(clampToRegion(inside, null)).toBe(inside);
    expect(clampToRegion([0.1, -0.02, -0.5], box)).toEqual([0.04145, -0.02, -0.04145]);

    expect(clampToRegion([0, 0, 0.03], sphere)).toEqual([0, 0, 0.03]);
    const out = clampToRegion([0.06, 0, 0.01], sphere);
    expect(out[0]).toBeCloseTo(0.03, 12);
    expect(out[2]).toBeCloseTo(0.01, 12);
    const diagonal = clampToRegion([0.05, 0.05, 0.06], sphere);
    expect(Math.hypot(diagonal[0], diagonal[1], diagonal[2] - 0.01)).toBeCloseTo(0.03, 12);
  });

  it("sets positions to a tenth of a millimetre, and never outside the region", () => {
    expect(DRAG_RESOLUTION_M).toBe(1e-4);
    expect(dragPosition([0.012345, -0.00004, 0.02], null)).toEqual([0.0123, 0, 0.02]);
    expect(dragPosition([0.01238, 0, 0], box)).toEqual([0.0124, 0, 0]);
    // The region ends at 41.45 mm: the nearest tenth outside it is not taken.
    expect(dragPosition([0.2, -0.2, 0.04144], box)).toEqual([0.0414, -0.0414, 0.0414]);
    for (const wanted of [[0.06, 0, 0.01], [0.05, 0.05, 0.06], [-0.0212, 0.0212, 0.0101]] as Vec3[]) {
      const [x, y, z] = dragPosition(wanted, sphere);
      expect(Math.hypot(x, y, z - 0.01)).toBeLessThanOrEqual(0.03);
      expect(Math.hypot(x, y, z - 0.01)).toBeGreaterThan(0.03 - 2 * DRAG_RESOLUTION_M);
    }
  });
});

describe("a design file", () => {
  const design = () => JSON.parse(designFileText(scene(2), report(2), scorecard(125, 4))) as Record<string, unknown>;
  const read = (document: unknown) => parseSceneFile(JSON.stringify(document));

  it("opens as its scene, with the limits and the heat model it was designed under", () => {
    const parsed = read(design());
    expect(parsed).toEqual({
      ok: true,
      document: scene(2),
      design: { limits: { ...report(2).limits, peak_current_A: report(2).limits.peak_current_A ?? null }, heat: report(2).heat },
    });
  });

  it("keeps a peak current only where it is above the limit", () => {
    const file = design();
    (file.winding as Record<string, unknown>).limits = { max_current_A: 4, min_field_T: 1e-3, peak_current_A: 6 };
    expect(read(file)).toMatchObject({ design: { limits: { max_current_A: 4, min_field_T: 1e-3, peak_current_A: 6 } } });
    (file.winding as Record<string, unknown>).limits = { max_current_A: 4, min_field_T: 1e-3, peak_current_A: 3 };
    expect(read(file)).toMatchObject({ design: { limits: { peak_current_A: null } } });
  });

  it("opens without settings that are missing or not as the app writes them", () => {
    const file = design();
    (file.winding as Record<string, unknown>).limits = { max_current_A: -1, min_field_T: 5e-4 };
    (file.winding as Record<string, unknown>).heat = { film_coefficient_W_per_m2_K: 12, ambient_C: 400, max_rise_K: 40 };
    expect(read(file)).toMatchObject({ ok: true, design: { limits: null, heat: null } });
    delete file.winding;
    expect(read(file)).toEqual({ ok: true, document: scene(2), design: { limits: null, heat: null } });
  });

  it("is refused if it is of a newer format, or holds no scene this app reads", () => {
    const error = (document: unknown) => {
      const parsed = read(document);
      return parsed.ok ? null : parsed.error;
    };
    expect(error({ ...design(), fluxlab_design: 2 })).toContain("saved with design format 2; this FluxLab reads up to format 1");
    expect(error({ ...design(), fluxlab_design: "1" })).toContain("not a whole number");
    expect(error({ fluxlab_design: 1 })).toContain("holds no scene");
    expect(error({ fluxlab_design: 1, scene: [] })).toContain("holds no scene");
    expect(error({ fluxlab_design: 1, scene: { layouts: [] } })).toContain("no schema version, workspace and coils");
    expect(error({ fluxlab_design: 1, scene: { ...scene(), schema_version: 2 } })).toContain("saved with scene schema 2");
    expect(error(design())).toBeNull();
  });
});
