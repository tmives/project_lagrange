// Keeps the particle paths in step with the scene and the particle settings.
// Playback settings (playing, speed, trail) are not part of the request.
import { useEffect, useMemo } from "react";

import { api, type ParticleQuery } from "../api/client";
import type { ParticleStarts, Scene, SpeciesInfo, Vec3 } from "../api/types";
import { energyToSI } from "../units/units";
import { slicePlane, type SliceSpec, workspaceSize } from "./scene";
import { type ParticleView, useApp } from "./store";
import { run } from "./useCompute";

/** Particles still in flight are followed for this many longest sides of the workspace. */
export const PATH_LENGTH_SIDES = 8;

/** The settings that decide which particles are released. */
export type ParticleRelease = Pick<ParticleView, "count" | "seeding" | "energy_eV" | "randomSeed">;

/** The request for a particle setting. Start points on the slice use the slice's own rectangle. */
export function particleQuery(
  scene: Scene,
  release: ParticleRelease,
  species: SpeciesInfo,
  slice: Omit<SliceSpec, "resolution">,
  probe_m: Vec3,
): ParticleQuery {
  let starts: ParticleStarts = { kind: "region" };
  if (release.seeding === "slice") {
    const { origin_m, u, v, half_extent_u_m, half_extent_v_m } = slicePlane(scene, { ...slice, resolution: 1 });
    starts = { kind: "plane", origin_m, u, v, half_extent_u_m, half_extent_v_m };
  } else if (release.seeding === "probe") {
    starts = { kind: "point", point_m: probe_m };
  }
  return {
    particle: {
      charge_C: species.charge_C,
      mass_kg: species.mass_kg,
      kinetic_energy_J: energyToSI(release.energy_eV),
    },
    starts,
    count: release.count,
    path_length_m: PATH_LENGTH_SIDES * Math.max(...workspaceSize(scene.workspace)),
    random_seed: release.randomSeed,
  };
}

export function useParticles(): void {
  const scene = useApp((s) => s.scene);
  const view = useApp((s) => s.view.particles);
  const slice = useApp((s) => s.view.slice);
  const probePosition = useApp((s) => s.probePosition_m);
  const speciesList = useApp((s) => s.particleModel?.species);
  const setResult = useApp((s) => s.setResult);

  const coils = scene?.coils;
  const { visible, count, seeding, species: speciesId, energy_eV, randomSeed } = view;
  const { plane, offset_m, halfExtent_m, source } = slice;
  // The probe matters only to particles that start there.
  const probe = seeding === "probe" ? probePosition : null;

  // The request as a string, with the box the particles are followed in: a
  // stable dependency that changes only when the released particles do.
  const queryKey = useMemo(() => {
    const species = speciesList?.find((s) => s.id === speciesId);
    if (!scene || !species) return null;
    const release = { count, seeding, energy_eV, randomSeed };
    const query = particleQuery(scene, release, species, { plane, offset_m, halfExtent_m }, probe ?? [0, 0, 0]);
    return JSON.stringify({ query, bounds_m: scene.workspace.bounds_m });
  }, [scene, speciesList, speciesId, count, seeding, energy_eV, randomSeed, plane, offset_m, halfExtent_m, probe]);

  useEffect(() => {
    const current = useApp.getState().scene;
    if (!current || !coils || queryKey === null || !visible) {
      setResult("particles", { data: null, status: "idle", error: null });
      return;
    }
    const coilIds = source === "combined" ? null : [source];
    const { query } = JSON.parse(queryKey) as { query: ParticleQuery };
    return run("particles", (signal) => api.particles(current, query, coilIds, signal));
  }, [coils, queryKey, visible, source, setResult]);
}
