import { beforeEach, describe, expect, it } from "vitest";

import type { HoldCoil, HoldResponse, ModelInfo, Scene, Target } from "../src/api/types";
import { directionName, formatDirection, holdSummary } from "../src/panels/HoldPanel";
import { holdKey, nudgedPosition, withCoilCurrents, withHoldCurrents } from "../src/state/scene";
import { DEFAULT_HOLD, DEFAULT_VIEW, useApp } from "../src/state/store";
import { formatCurrent, formatCurrentDensity, formatPower } from "../src/units/units";

const BALL: Target = {
  name: "Ball",
  position_m: [0, 0, 0],
  diameter_m: 0.0127,
  remanence_T: 1.3,
  density_kg_m3: 7500,
  moment_A_m2: null,
  mass_kg: null,
  moment_direction: null,
};

const LIMITS = { max_current_A: 5, min_field_T: 5e-4 };

function scene(target: Target | null = BALL): Scene {
  const coil = (id: string, z: number, enabled: boolean) => ({
    id,
    name: id,
    geometry: {
      position_m: [0, 0, z] as [number, number, number],
      orientation_quat_xyzw: [0, 0, 0, 1] as [number, number, number, number],
      inner_radius_m: 0.03,
      outer_radius_m: 0.05,
      length_m: 0.03,
      turns: 200,
      fill_factor: 0.6,
    },
    drive: { current_A: 3, polarity: 1 as const, enabled },
  });
  return {
    schema_version: 1,
    workspace: { shape: "box", bounds_m: [[-0.05, -0.05, -0.05], [0.05, 0.05, 0.05]], grid_spacing_m: 0.0127, ball_clearance_m: 0.003, coil_keepout_m: 0.005 },
    coils: [coil("top", 0.07, true), coil("bottom", -0.07, true), coil("spare", 0.2, false)],
    drive_mode: null,
    target,
  };
}

function holdCoil(coil_id: string, current_A: number | null, used = true, over_limit = false): HoldCoil {
  const solved = current_A !== null;
  return {
    coil_id,
    used,
    current_A,
    resistance_ohm: used ? 0.4815 : null,
    voltage_V: solved ? 0.4815 * current_A : null,
    power_W: solved ? 0.4815 * current_A ** 2 : null,
    warm_resistance_ohm: solved ? 0.5 : null,
    warm_voltage_V: solved ? 0.5 * current_A : null,
    warm_power_W: solved ? 0.5 * current_A ** 2 : null,
    current_density_A_per_m2: solved ? current_A * 5.5e5 : null,
    over_limit,
    temperature_rise_K: solved ? 1.7 * current_A ** 2 : null,
    over_temperature: solved && 1.7 * current_A ** 2 > 40,
  };
}

function response(patch: Partial<HoldResponse> = {}): HoldResponse {
  return {
    status: "feasible",
    solved: true,
    orientation: "free",
    position_m: [0, 0, 0],
    limits: LIMITS,
    properties: { moment_A_m2: 1.1095, mass_kg: 0.008044, weight_N: [0, 0, -0.07888], weight_mag_N: 0.07888 },
    coils: [holdCoil("top", -2.5334), holdCoil("bottom", -1.247), holdCoil("spare", null, false)],
    limit_active: false,
    max_current_A: 2.5334,
    least_peak_current_A: null,
    total_power_W: 3.84,
    B_T: [0, 0, 5e-4],
    B_mag_T: 5e-4,
    moment_A_m2: [0, 0, 1.1095],
    net_force_N: [0, 0, 1e-12],
    net_force_per_weight: 1.3e-11,
    reduced_accuracy: false,
    stiffness: null,
    authority: null,
    reserve: null,
    compute: { elapsed_ms: 40, candidates: 10 },
    ...patch,
  } as HoldResponse;
}

describe("hold: what a solve depends on", () => {
  it("does not change when the solved currents are written back", () => {
    const before = scene();
    const after = withHoldCurrents(before, response());
    expect(after).not.toBe(before);
    expect(holdKey(after, LIMITS)).toBe(holdKey(before, LIMITS));
  });

  it("changes with the ball, the coils and the limits", () => {
    const base = scene();
    const key = holdKey(base, LIMITS);
    expect(holdKey({ ...base, target: { ...BALL, position_m: [0, 0, 0.01] } }, LIMITS)).not.toBe(key);
    expect(holdKey({ ...base, target: { ...BALL, moment_direction: [0, 0, 1] } }, LIMITS)).not.toBe(key);
    expect(holdKey(base, { ...LIMITS, max_current_A: 4 })).not.toBe(key);
    const moved = base.coils.map((c, k) => (k === 0 ? { ...c, geometry: { ...c.geometry, turns: 100 } } : c));
    expect(holdKey({ ...base, coils: moved }, LIMITS)).not.toBe(key);
    const flipped = base.coils.map((c, k) => (k === 1 ? { ...c, drive: { ...c.drive, polarity: -1 as const } } : c));
    expect(holdKey({ ...base, coils: flipped }, LIMITS)).not.toBe(key);
  });

  it("is null without a ball", () => {
    expect(holdKey(scene(null), LIMITS)).toBeNull();
  });
});

describe("hold: writing currents into the scene", () => {
  it("sets the currents of the coils the solve used and leaves the others", () => {
    const next = withHoldCurrents(scene(), response());
    expect(next.coils.map((c) => c.drive.current_A)).toEqual([-2.5334, -1.247, 3]);
    expect(next.coils.map((c) => c.drive.enabled)).toEqual([true, true, false]);
    expect(next.drive_mode).toBeNull();
  });

  it("applies currents over the limit: they do balance the ball", () => {
    const over = response({
      status: "over_current",
      coils: [holdCoil("top", -6.462, true, true), holdCoil("bottom", 1.2), holdCoil("spare", null, false)],
    });
    expect(withHoldCurrents(scene(), over).coils[0]!.drive.current_A).toBe(-6.462);
  });

  it("leaves the scene as it is when there is no solution", () => {
    const base = scene();
    const none = response({
      status: "no_balance",
      solved: false,
      coils: [holdCoil("top", null), holdCoil("bottom", null), holdCoil("spare", null, false)],
    });
    expect(withHoldCurrents(base, none)).toBe(base);
  });

  it("returns the same scene when the currents are already there", () => {
    const base = scene();
    expect(withCoilCurrents(base, { top: 3, bottom: 3 })).toBe(base);
    expect(withCoilCurrents(base, { nobody: 1 })).toBe(base);
  });
});

describe("hold: nudging the ball", () => {
  it("moves one coordinate by the step without binary residue", () => {
    expect(nudgedPosition([0, 0, 0.1], 2, 0.005)).toEqual([0, 0, 0.105]);
    expect(nudgedPosition([0.1, 0, 0], 0, 0.2)).toEqual([0.3, 0, 0]);
    expect(nudgedPosition([0, 0.015, 0], 1, -0.005)).toEqual([0, 0.01, 0]);
  });
});

describe("store: hold mode", () => {
  const model = { default_target: BALL, default_hold_limits: { max_current_A: 4, min_field_T: 1e-3 } } as ModelInfo;

  beforeEach(() => {
    useApp.setState({ scene: null, presetId: null, selection: null, view: DEFAULT_VIEW, hold: DEFAULT_HOLD, model });
    useApp.getState().loadScene(scene(null), "cube");
  });

  it("starts off, at 5 A and 0.5 mT, and takes its limits from the engine", () => {
    expect(useApp.getState().hold).toEqual({ active: false, limits: LIMITS, step_m: 0.005 });
    useApp.getState().setModel(model);
    expect(useApp.getState().hold.limits).toEqual({ max_current_A: 4, min_field_T: 1e-3 });
  });

  it("adds the default ball when switched on without one", () => {
    useApp.getState().setHoldActive(true);
    expect(useApp.getState().hold.active).toBe(true);
    expect(useApp.getState().scene?.target).toEqual(BALL);
    expect(useApp.getState().selection).toEqual({ kind: "target" });
  });

  it("writes a solve into the scene only while it is on", () => {
    useApp.getState().applyHold(response());
    expect(useApp.getState().scene?.coils[0]?.drive.current_A).toBe(3);

    useApp.getState().setHoldActive(true);
    useApp.getState().applyHold(response());
    expect(useApp.getState().scene?.coils.map((c) => c.drive.current_A)).toEqual([-2.5334, -1.247, 3]);

    // Switched off, the coils keep the solved currents.
    useApp.getState().setHoldActive(false);
    expect(useApp.getState().hold.active).toBe(false);
    expect(useApp.getState().scene?.coils[0]?.drive.current_A).toBe(-2.5334);
  });

  it("switches off when the ball is removed or another arrangement is loaded", () => {
    useApp.getState().setHoldActive(true);
    useApp.getState().removeTarget();
    expect(useApp.getState().hold.active).toBe(false);

    useApp.getState().setHoldActive(true);
    useApp.getState().loadScene(scene(), "cube");
    expect(useApp.getState().hold.active).toBe(false);
  });

  it("keeps the limits and the nudge step that were entered", () => {
    useApp.getState().setHoldLimits({ max_current_A: 3 });
    useApp.getState().setHoldStep(0.002);
    expect(useApp.getState().hold.limits).toEqual({ max_current_A: 3, min_field_T: 5e-4 });
    expect(useApp.getState().hold.step_m).toBe(0.002);
  });
});

describe("hold: what the panel says", () => {
  it("states the outcome in one sentence", () => {
    expect(holdSummary(response())).toBe("Holds within 5 A.");
    expect(holdSummary(response({ limit_active: true }))).toBe("Holds within 5 A, with at least one coil at the limit.");
    expect(holdSummary(response({ status: "over_current", max_current_A: 6.4621, least_peak_current_A: 5.23454 }))).toBe(
      "Not feasible at 5 A: the least-power hold needs 6.462 A, and no hold was found below 5.235 A.",
    );
    expect(holdSummary(response({ status: "no_balance", solved: false }))).toContain("No currents balance the ball");
    expect(holdSummary(response({ status: "touches_winding", solved: false }))).toContain("touch a winding");
  });

  it("names directions by their signs", () => {
    expect(directionName([0, 0, 1])).toBe("+Z");
    expect(directionName([-1, 0, 0])).toBe("−X");
    expect(directionName([Math.SQRT1_2, 0, -Math.SQRT1_2])).toBe("+X−Z");
    expect(directionName([-0.57735, 0.57735, 0.57735])).toBe("−X+Y+Z");
    expect(formatDirection([0, Math.SQRT1_2, -Math.SQRT1_2])).toBe("(0, 0.707, -0.707)");
  });

  it("shows currents to the milliampere, power and current density to three figures", () => {
    expect(formatCurrent(-2.53342)).toBe("-2.533");
    expect(formatCurrent(0.9451)).toBe("0.945");
    expect(formatPower(5.5594)).toBe("5.56");
    expect(formatPower(0.6442)).toBe("0.644");
    expect(formatPower(12.04)).toBe("12.0");
    expect(formatPower(0.43)).toBe("0.430");
    expect(formatPower(0)).toBe("0");
    expect(formatCurrentDensity(2.7778e6)).toBe("2.78");
  });
});
