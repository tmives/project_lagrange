import { useEffect, useMemo } from "react";
import * as THREE from "three";

import type { BoxRegion, Region, WorkspaceRegions } from "../api/types";
import { SphereOutline } from "./SphereOutline";

function BoxOutline({ region, color, dash }: { region: BoxRegion; color: string; dash: number }) {
  const [lx, ly, lz] = region.lower_m;
  const [ux, uy, uz] = region.upper_m;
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

function Outline({ region, color, dash }: { region: Region; color: string; dash: number }) {
  if (region.shape === "box") return <BoxOutline region={region} color={color} dash={dash} />;
  // A region that is a single point has nothing to outline.
  if (!(region.radius_m > 0)) return null;
  return (
    <SphereOutline center={region.center_m} radius={region.radius_m} color={color} circles="level" dash={dash} opacity={0.85} />
  );
}

/**
 * Outlines of the two regions the workspace defines: where the ball's centre
 * may be (inside the workspace), and the keep-out no winding should enter
 * (around it). Boxes for a box, spheres for a sphere. The keep-out turns red
 * while a winding is inside it.
 */
export function RegionOutlines({ regions, dash }: { regions: WorkspaceRegions; dash: number }) {
  const violated = regions.inside_keepout_coil_ids.length > 0;
  return (
    <group>
      {regions.ball_centre_region_m && <Outline region={regions.ball_centre_region_m} color="#57ab5a" dash={dash} />}
      <Outline region={regions.keepout_m} color={violated ? "#e5534b" : "#c69026"} dash={dash} />
    </group>
  );
}
