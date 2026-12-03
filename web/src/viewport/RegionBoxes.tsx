import { useEffect, useMemo } from "react";
import * as THREE from "three";

import type { Bounds, WorkspaceRegions } from "../api/types";

function Box({ bounds, color, dash }: { bounds: Bounds; color: string; dash: number }) {
  const [lx, ly, lz] = bounds.lower_m;
  const [ux, uy, uz] = bounds.upper_m;
  const line = useMemo(() => {
    const geometry = new THREE.EdgesGeometry(new THREE.BoxGeometry(ux - lx, uy - ly, uz - lz));
    const segments = new THREE.LineSegments(
      geometry,
      new THREE.LineDashedMaterial({ color, dashSize: dash, gapSize: dash, transparent: true, opacity: 0.85 }),
    );
    segments.computeLineDistances();
    segments.position.set((lx + ux) / 2, (ly + uy) / 2, (lz + uz) / 2);
    return segments;
  }, [lx, ly, lz, ux, uy, uz, color, dash]);
  useEffect(
    () => () => {
      line.geometry.dispose();
      (line.material as THREE.Material).dispose();
    },
    [line],
  );
  return <primitive object={line} />;
}

/**
 * Outlines of the two regions the workspace defines: where the ball's centre
 * may be (inside the workspace), and the keep-out no winding should enter
 * (around it). The keep-out turns red while a winding is inside it.
 */
export function RegionBoxes({ regions, dash }: { regions: WorkspaceRegions; dash: number }) {
  const violated = regions.inside_keepout_coil_ids.length > 0;
  return (
    <group>
      {regions.ball_centre_region_m && <Box bounds={regions.ball_centre_region_m} color="#57ab5a" dash={dash} />}
      <Box bounds={regions.keepout_m} color={violated ? "#e5534b" : "#c69026"} dash={dash} />
    </group>
  );
}
