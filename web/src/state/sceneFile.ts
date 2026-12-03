// Scenes as files. A scene file is the scene document itself, as JSON: the
// same object every API request carries, with its `schema_version`.
import type { Scene } from "../api/types";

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

export type ParsedSceneFile = { ok: true; document: unknown } | { ok: false; error: string };

/**
 * First reading of a file's text: is it JSON, an object, and a scene of a
 * schema this app reads? What the scene describes is checked by the server
 * (`/api/scene/validate`), which also says what is wrong in the model's terms.
 */
export function parseSceneFile(text: string): ParsedSceneFile {
  let document: unknown;
  try {
    document = JSON.parse(text);
  } catch {
    return { ok: false, error: "The file is not JSON, so it is not a FluxLab scene." };
  }
  if (document === null || typeof document !== "object" || Array.isArray(document)) {
    return { ok: false, error: "The file does not hold a FluxLab scene." };
  }
  const fields = document as Record<string, unknown>;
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
  return { ok: true, document };
}
