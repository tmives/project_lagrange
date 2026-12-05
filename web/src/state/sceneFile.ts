// Scenes as files. A scene file is the scene document itself, as JSON: the
// same object every API request carries, with its `schema_version`. A design
// file (`winding.ts` writes it) holds such a scene, and opens as one.
import type { HeatModel, HoldLimits, Scene } from "../api/types";

/** The scene schema this build of the app writes and reads. */
export const SCENE_SCHEMA_VERSION = 1;

export const SCENE_FILE_TYPE = "application/json";

/** The text of the file a scene is saved as. */
export function sceneFileText(scene: Scene): string {
  return `${JSON.stringify(scene, null, 2)}\n`;
}

/** A file name for a scene: its label in lower case with dashes, or its coil count. */
export function sceneFileName(scene: Scene, label: string | null): string {
  const count = scene.coils.length;
  const base = label ?? `${count} coil${count === 1 ? "" : "s"}`;
  const slug = base
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return `fluxlab-${slug || "scene"}.json`;
}

/** The label of a scene opened from a file: the file's name without its extension. */
export function labelFromFileName(name: string): string {
  return name.replace(/\.json$/i, "").replace(/^fluxlab-/, "") || name;
}

/** The design file format this build of the app writes and reads. */
export const DESIGN_FILE_VERSION = 1;

/**
 * What a design file holds beside its scene and is taken up when it is
 * opened: the limits and the heat model its winding spec was taken under.
 * A part that is missing or not as the app writes it is null, and the app
 * keeps what it has.
 */
export interface DesignSettings {
  limits: HoldLimits | null;
  heat: HeatModel | null;
}

/** `document` is the scene as the file gives it. `design` is null for a scene file. */
export type ParsedSceneFile =
  | { ok: true; document: unknown; design: DesignSettings | null }
  | { ok: false; error: string };

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

const positive = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value) && value > 0;

function limitsOf(value: unknown): HoldLimits | null {
  const fields = record(value);
  if (!fields || !positive(fields.max_current_A) || !positive(fields.min_field_T)) return null;
  const peak = fields.peak_current_A;
  return {
    max_current_A: fields.max_current_A,
    min_field_T: fields.min_field_T,
    peak_current_A: positive(peak) && peak > fields.max_current_A ? peak : null,
  };
}

function heatOf(value: unknown): HeatModel | null {
  const fields = record(value);
  if (!fields) return null;
  const { film_coefficient_W_per_m2_K, ambient_C, max_rise_K } = fields;
  if (!positive(film_coefficient_W_per_m2_K) || !positive(max_rise_K)) return null;
  if (typeof ambient_C !== "number" || !(ambient_C >= -50 && ambient_C <= 150)) return null;
  return { film_coefficient_W_per_m2_K, ambient_C, max_rise_K };
}

/**
 * First reading of a file's text: is it JSON, an object, and a scene of a
 * schema this app reads, or a design file with such a scene in it? What the
 * scene describes is checked by the server (`/api/scene/validate`), which
 * also says what is wrong in the model's terms.
 */
export function parseSceneFile(text: string): ParsedSceneFile {
  let document: unknown;
  try {
    document = JSON.parse(text);
  } catch {
    return { ok: false, error: "The file is not JSON, so it is not a FluxLab scene." };
  }
  if (!record(document)) {
    return { ok: false, error: "The file does not hold a FluxLab scene." };
  }
  let design: DesignSettings | null = null;
  if ("fluxlab_design" in record(document)!) {
    // A design file, as the winding spec saves it: the scene with its winding spec and scorecard.
    const file = record(document)!;
    const version = file.fluxlab_design;
    if (typeof version !== "number" || !Number.isInteger(version) || version < 1) {
      return { ok: false, error: "The design file's format version is not a whole number." };
    }
    if (version > DESIGN_FILE_VERSION) {
      return {
        ok: false,
        error:
          `The file was saved with design format ${version}; this FluxLab reads up to format ` +
          `${DESIGN_FILE_VERSION}. Open it with a newer FluxLab.`,
      };
    }
    if (!record(file.scene)) {
      return { ok: false, error: "The design file holds no scene." };
    }
    const winding = record(file.winding);
    design = { limits: limitsOf(winding?.limits), heat: heatOf(winding?.heat) };
    document = file.scene;
  }
  const fields = record(document)!;
  // A file written by the layout study holds its layouts as scenes: that needs choosing one.
  if (!("schema_version" in fields) || !("coils" in fields) || !("workspace" in fields)) {
    return { ok: false, error: "The file does not hold a FluxLab scene: it has no schema version, workspace and coils." };
  }
  const version = fields.schema_version;
  if (typeof version !== "number" || !Number.isInteger(version) || version < 1) {
    return { ok: false, error: "The file's schema version is not a whole number." };
  }
  if (version > SCENE_SCHEMA_VERSION) {
    return {
      ok: false,
      error:
        `The file was saved with scene schema ${version}; this FluxLab reads up to schema ` +
        `${SCENE_SCHEMA_VERSION}. Open it with a newer FluxLab.`,
    };
  }
  return { ok: true, document, design };
}
