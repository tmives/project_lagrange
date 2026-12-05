import { beforeEach, describe, expect, it } from "vitest";

import type { ForceArrowsResult } from "../src/api/client";
import type { ForceArrowsHeader, ModelInfo, Scene, Target } from "../src/api/types";
import { defaultTarget, targetForceKey, unitVector, withAddedTarget, withoutTarget, withTarget } from "../src/state/scene";
import { DEFAULT_VIEW, useApp } from "../src/state/store";
import {
  densityFromSI,
  densityToSI,
  formatForce,
  formatGradient,
  formatTorque,
  formatWeights,
  gradientFromSI,
  gradientUnit,
  massFromSI,
  massToSI,
} from "../src/units/units";
import { ARROW_FILL, forceArrowLayout } from "../src/viz/arrows";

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

function scene(target: Target | null = null): Scene {
  return {
    schema_version: 1,
    workspace: { shape: "box", bounds_m: [[-0.05, -0.05, 0], [0.05, 0.05, 0.1]], grid_spacing_m: 0.0127, ball_clearance_m: 0.003, coil_keepout_m: 0.005 },
    coils: [
      {
        id: "c1",
        name: "Coil 1",
        geometry: {
          position_m: [0, 0, 0.0708],
          orientation_quat_xyzw: [0, 0, 0, 1],
          inner_radius_m: 0.03,
          outer_radius_m: 0.05,
          length_m: 0.03,
          turns: 200,
          fill_factor: 0.6,
        },
        drive: { current_A: 3, polarity: 1, enabled: true },
      },
    ],
    drive_mode: null,
    target,
  };
}

describe("units of force, gradient, mass and density", () => {
  it("shows forces in millinewtons and torques in millinewton metres", () => {
    expect(formatForce(0.0788845)).toBe("78.88");
    expect(formatForce(-0.03715112)).toBe("-37.15");
    expect(formatTorque(2.44e-3)).toBe("2.440");
  });

  it("shows a force far below the terms it was summed from as zero", () => {
    expect(formatForce(3e-17, 0.0789)).toBe("0");
    expect(formatForce(6.18e-8, 0.0789)).toBe("6.18e-5");
    expect(formatTorque(1e-20, 2.4e-3)).toBe("0");
  });

  it("states a force as a multiple of the weight", () => {
    expect(formatWeights(0.0417, 0.0789)).toBe("0.5285");
    expect(formatWeights(0.0789, 0.0789)).toBe("1.000");
    expect(formatWeights(1e-15, 0.0789, 0.0789)).toBe("0");
    expect(formatWeights(0.01, 0)).toBe("—");
  });

  it("pairs T/m with mT and G/cm with G: 1 T/m = 100 G/cm", () => {
    expect(gradientUnit("mT")).toBe("T/m");
    expect(gradientUnit("G")).toBe("G/cm");
    expect(gradientFromSI(0.0711, "mT")).toBe(0.0711);
    expect(gradientFromSI(0.0711, "G")).toBeCloseTo(7.11, 12);
    expect(formatGradient(-0.07109648, "mT")).toBe("-0.07110");
    expect(formatGradient(-0.07109648, "G")).toBe("-7.110");
    expect(formatGradient(4e-17, "mT", 9e-3)).toBe("0");
  });

  it("converts density and mass exactly", () => {
    expect(densityFromSI(7500)).toBe(7.5);
    expect(densityToSI(7.5)).toBe(7500);
    expect(densityToSI(7.4)).toBe(7400);
    expect(massFromSI(0.008044)).toBeCloseTo(8.044, 12);
    expect(massToSI(8.044)).toBe(0.008044);
  });
});

describe("the ball in the scene document", () => {
  it("is placed at the workspace centre when added", () => {
    const added = defaultTarget(scene(), { ...BALL, position_m: [9, 9, 9] });
    expect(added.position_m).toEqual([0, 0, 0.05]);
    expect(added.diameter_m).toBe(0.0127);
  });

  it("is edited without touching coils or workspace", () => {
    const before = scene(BALL);
    const after = withTarget(before, { position_m: [0, 0, 0.01], moment_direction: [0, 0, 1] });
    expect(after.target).toEqual({ ...BALL, position_m: [0, 0, 0.01], moment_direction: [0, 0, 1] });
    expect(after.coils).toBe(before.coils);
    expect(after.workspace).toBe(before.workspace);
    expect(before.target).toEqual(BALL);
    expect(withTarget(scene(), { diameter_m: 0.02 }).target ?? null).toBeNull();
    expect(withoutTarget(before).target).toBeNull();
    expect(withAddedTarget(scene(), BALL).target).toBe(BALL);
  });

  it("has a force key that ignores where the ball is and what it is called", () => {
    const key = targetForceKey(BALL);
    expect(targetForceKey({ ...BALL, position_m: [0.01, 0, 0], name: "N42" })).toBe(key);
    expect(targetForceKey({ ...BALL, remanence_T: 1.2 })).not.toBe(key);
    expect(targetForceKey({ ...BALL, mass_kg: 0.009 })).not.toBe(key);
    expect(targetForceKey({ ...BALL, moment_direction: [0, 0, 1] })).not.toBe(key);
    expect(targetForceKey(null)).toBeNull();
  });

  it("normalises a direction and rejects the zero vector", () => {
    expect(unitVector([0, 3, 4])).toEqual([0, 0.6, 0.8]);
    expect(unitVector([0, 0, 0])).toBeNull();
    expect(unitVector([Number.NaN, 0, 1])).toBeNull();
  });
});

describe("store: the ball", () => {
  const model = { default_target: BALL } as ModelInfo;

  beforeEach(() => {
    useApp.setState({ scene: null, presetId: null, selection: null, view: DEFAULT_VIEW, model });
    useApp.getState().loadScene(scene(), "single");
  });

  it("adds the default ball at the workspace centre, selects it, and removes it again", () => {
    useApp.getState().addTarget();
    expect(useApp.getState().scene?.target).toEqual({ ...BALL, position_m: [0, 0, 0.05] });
    expect(useApp.getState().selection).toEqual({ kind: "target" });

    useApp.getState().addTarget(); // a scene has one ball
    useApp.getState().updateTarget({ diameter_m: 0.02 });
    expect(useApp.getState().scene?.target?.diameter_m).toBe(0.02);

    useApp.getState().setArrowView({ quantity: "net_force" });
    useApp.getState().removeTarget();
    expect(useApp.getState().scene?.target).toBeNull();
    expect(useApp.getState().selection).toEqual({ kind: "coil", id: "c1" });
    expect(useApp.getState().view.arrows.quantity).toBe("field");
  });

  it("keeps the ball when a preset without one is loaded, and takes the preset's when it has one", () => {
    useApp.getState().addTarget();
    useApp.getState().updateTarget({ remanence_T: 1.2 });
    useApp.getState().loadScene(scene(), "helmholtz");
    expect(useApp.getState().scene?.target?.remanence_T).toBe(1.2);

    useApp.getState().loadScene(scene(BALL), "coil-above-ball");
    expect(useApp.getState().scene?.target).toEqual(BALL);
  });

  it("loads a scene without a ball unchanged when there was none", () => {
    const loaded = scene();
    useApp.getState().loadScene(loaded, "single");
    expect(useApp.getState().scene).toBe(loaded);
  });
});

describe("force arrow layout", () => {
  const WEIGHT = 0.0789;

  function result(vectors: [number, number, number][], mask: number[]): ForceArrowsResult {
    const magnitude = vectors.map((v) => Math.hypot(...v));
    const valid = magnitude.filter((_, k) => (mask[k]! & 5) === 0);
    const header = {
      spacing_m: 0.01,
      stats: {
        F_mag_min_N: valid.length ? Math.min(...valid) : null,
        F_mag_max_N: valid.length ? Math.max(...valid) : null,
        n_valid: valid.length,
        n_touching_winding: mask.filter((m) => m & 1).length,
        n_reduced_accuracy: mask.filter((m) => m & 2).length,
        n_orientation_undefined: mask.filter((m) => m & 4).length,
      },
    } as ForceArrowsHeader;
    return {
      header,
      points: new Float32Array(vectors.flatMap((_, k) => [0.01 * k, 0, 0])),
      vector: new Float32Array(vectors.flat()),
      magnitude: new Float32Array(magnitude),
      mask: new Uint8Array(mask),
    };
  }

  const NAN3: [number, number, number] = [Number.NaN, Number.NaN, Number.NaN];

  it("draws one arrow per sample that has a force, along it, the longest filling the spacing", () => {
    const layout = forceArrowLayout(
      result([[0, 0, -WEIGHT], [0, 0, WEIGHT / 2], [0.3 * WEIGHT, 0, 0.4 * WEIGHT]], [0, 0, 2]),
      "linear",
    );
    expect(layout.glyphs.count).toBe(3);
    expect(Array.from(layout.glyphs.directions.slice(0, 6))).toEqual([0, 0, -1, 0, 0, 1]);
    expect(layout.glyphs.lengths[0]).toBeCloseTo(ARROW_FILL * 0.01, 9);
    expect(layout.glyphs.lengths[1]).toBeCloseTo((ARROW_FILL * 0.01) / 2, 9);
    expect(layout.glyphs.nFlagged).toBe(1);
    expect(layout.range?.max).toBeCloseTo(WEIGHT, 9);
    expect(layout.nUndefined).toBe(0);
    expect(layout.nZero).toBe(0);
  });

  it("draws nothing where the ball would touch a winding or has no direction, and counts why", () => {
    const layout = forceArrowLayout(
      result([[0, 0, -WEIGHT], NAN3, NAN3, NAN3, [0, 0, 0]], [0, 1, 4, 5, 0]),
      "log",
    );
    expect(layout.glyphs.count).toBe(1);
    expect(layout.glyphs.nInsideWinding).toBe(2); // touching, with or without a direction
    expect(layout.nUndefined).toBe(1);
    expect(layout.nZero).toBe(1);
  });

  it("has no range when no sample has a force", () => {
    const layout = forceArrowLayout(result([NAN3, NAN3], [1, 4]), "log");
    expect(layout.range).toBeNull();
    expect(layout.glyphs.count).toBe(0);
    expect(layout.nUndefined).toBe(1);
    expect(layout.nZero).toBe(0);
  });
});
