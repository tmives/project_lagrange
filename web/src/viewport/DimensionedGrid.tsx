import { useMemo } from "react";
import * as THREE from "three";

import type { Workspace } from "../api/types";
import { workspaceBounds, workspaceCenter } from "../state/scene";
import { formatLength, type LengthUnit } from "../units/units";
import { Label } from "./Label";

const MAX_LINES_PER_SIDE = 60;
const MAJOR_EVERY = 4;

interface GridLayout {
  /** Distance between drawn lines [m]: the grid spacing, or a multiple if that would be too dense. */
  pitch: number;
  /** Line offsets from the centre [m]. */
  offsets: number[];
  half: number;
}

export function gridLayout(spacing: number, halfSize: number): GridLayout {
  let pitch = spacing;
  while (halfSize / pitch > MAX_LINES_PER_SIDE) pitch *= 2;
  const n = Math.ceil(halfSize / pitch - 1e-9);
  const offsets = Array.from({ length: 2 * n + 1 }, (_, k) => (k - n) * pitch);
  return { pitch, offsets, half: n * pitch };
}

/**
 * Horizontal grid on the workspace floor (under the lowest point of a sphere), centred under the workspace, with
 * coordinates labelled along two edges in the display unit.
 */
export function DimensionedGrid({ workspace, halfSize, unit }: {
  workspace: Workspace;
  halfSize: number;
  unit: LengthUnit;
}) {
  const [cx, cy] = workspaceCenter(workspace);
  const z = workspaceBounds(workspace)[0][2];
  const layout = useMemo(() => gridLayout(workspace.grid_spacing_m, halfSize), [workspace.grid_spacing_m, halfSize]);

  const { minor, major } = useMemo(() => {
    const minorPts: number[] = [];
    const majorPts: number[] = [];
    const n = (layout.offsets.length - 1) / 2;
    layout.offsets.forEach((offset, k) => {
      const target = (k - n) % MAJOR_EVERY === 0 ? majorPts : minorPts;
      target.push(cx + offset, cy - layout.half, z, cx + offset, cy + layout.half, z);
      target.push(cx - layout.half, cy + offset, z, cx + layout.half, cy + offset, z);
    });
    const make = (pts: number[]) => {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
      return geometry;
    };
    return { minor: make(minorPts), major: make(majorPts) };
  }, [layout, cx, cy, z]);

  const n = (layout.offsets.length - 1) / 2;
  const labelled = layout.offsets.filter((_, k) => (k - n) % MAJOR_EVERY === 0);
  const edge = layout.half + layout.pitch * 0.9;

  return (
    <group>
      <lineSegments geometry={minor}>
        <lineBasicMaterial color="#343a44" />
      </lineSegments>
      <lineSegments geometry={major}>
        <lineBasicMaterial color="#56606e" />
      </lineSegments>
      {labelled.map((offset) => (
        <Label key={`x${offset}`} position={[cx + offset, cy - edge, z]} className="grid-label">
          {formatLength(cx + offset, unit)}
        </Label>
      ))}
      {labelled.map((offset) => (
        <Label key={`y${offset}`} position={[cx - edge, cy + offset, z]} className="grid-label">
          {formatLength(cy + offset, unit)}
        </Label>
      ))}
      <Label position={[cx + layout.half, cy - edge - layout.pitch * 1.2, z]} className="grid-label strong">
        X, Y [{unit}] · grid {formatLength(layout.pitch, unit)} {unit}
      </Label>
    </group>
  );
}
