// Phrases shared by the legends of the field views.
import type { Scene } from "../api/types";
import { findCoil } from "../state/scene";

/** Whose field a view shows: one coil, or how many of the scene's coils are summed. */
export function sourceText(scene: Scene, source: string, active: readonly string[]): string {
  const coil = source === "combined" ? undefined : findCoil(scene, source);
  if (coil) return `${coil.name || coil.id} only`;
  return `${active.length} of ${scene.coils.length} coil${scene.coils.length === 1 ? "" : "s"}, combined`;
}

export function cachedNote(compute: { basis_misses: number }, active: readonly string[]): string {
  return compute.basis_misses === 0 && active.length > 0 ? " (cached basis)" : "";
}
