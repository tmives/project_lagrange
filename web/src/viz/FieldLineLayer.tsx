import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import { LineSegments2 } from "three/examples/jsm/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";

import type { FieldLinesResult } from "../api/client";
import type { ColorRange } from "./colormaps";
import { type LineColoring, lineGeometry } from "./fieldlines";

const OUTLINE_COLOR = "#0b0d10";
const LINE_WIDTH_PX = 2.5;
const HALO_WIDTH_PX = 4.9;

// Both materials are pulled toward the camera by a fixed depth, the line
// more than its halo. Lines started on a symmetry plane stay in it, which is
// exactly where the slice is drawn: without the offset the two would fight
// for depth. No slope-scaled factor: it would differ between neighbouring
// segments and let one segment's halo cut into the next segment's line.
const LINE_MATERIAL = new LineMaterial({
  linewidth: LINE_WIDTH_PX,
  vertexColors: true,
  toneMapped: false,
  polygonOffset: true,
  polygonOffsetUnits: -16,
});
const HALO_MATERIAL = new LineMaterial({
  color: OUTLINE_COLOR,
  linewidth: HALO_WIDTH_PX,
  toneMapped: false,
  polygonOffset: true,
  polygonOffsetUnits: -8,
});

// The halo has no end caps. A cap is a disc at the depth of its joint, so
// where a line runs toward the camera the cap would lie in front of the
// neighbouring segment's line and cut a notch into it at every vertex.
HALO_MATERIAL.onBeforeCompile = (shader) => {
  shader.fragmentShader = shader.fragmentShader.replace("if ( len2 > 1.0 ) discard;", "discard;");
};

/** Cone of unit length along +z, centred on the origin; `inflate` grows it on every side. */
function headGeometry(inflate = 0): THREE.BufferGeometry {
  const cone = new THREE.ConeGeometry(0.3 + 1.6 * inflate, 1 + 3.5 * inflate, 14);
  // Cones are built along +y; rotateX turns them onto +z.
  return cone.rotateX(Math.PI / 2).translate(0, 0, 0.75 * inflate);
}

const HEAD = headGeometry();
const HEAD_OUTLINE = headGeometry(0.07);
const Z_AXIS = new THREE.Vector3(0, 0, 1);

const SRGB_TO_LINEAR = Float32Array.from({ length: 256 }, (_, v) => {
  const c = v / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
});

/** 8-bit sRGB triples as the linear floats that vertex colours are given in. */
function linearColors(srgb: Uint8Array): Float32Array {
  const out = new Float32Array(srgb.length);
  for (let k = 0; k < srgb.length; k++) out[k] = SRGB_TO_LINEAR[srgb[k]!]!;
  return out;
}

/**
 * Field lines: curves tangent to B, coloured by |B| on `range` (or plain),
 * with arrowheads pointing along B. Reduced-accuracy stretches are drawn in
 * the flag colour. A dark halo keeps the lines legible over any slice colour.
 * The lines take no pointer events, so clicks reach the slice and the coils.
 */
export function FieldLineLayer({ result, range, coloring }: {
  result: FieldLinesResult;
  range: ColorRange | null;
  coloring: LineColoring;
}) {
  const geometry = useMemo(() => lineGeometry(result, range, coloring), [result, range, coloring]);

  const lines = useMemo(() => {
    if (geometry.nSegments === 0) return null;
    const buffers = new LineSegmentsGeometry();
    buffers.setPositions(geometry.segments);
    buffers.setColors(linearColors(geometry.colors));
    const halo = new LineSegments2(buffers, HALO_MATERIAL);
    const line = new LineSegments2(buffers, LINE_MATERIAL);
    // The halo first, so that a line is never hidden by its own halo.
    line.renderOrder = 1;
    halo.frustumCulled = false;
    line.frustumCulled = false;
    return { buffers, halo, line };
  }, [geometry]);

  useEffect(() => () => lines?.buffers.dispose(), [lines]);

  const heads = useRef<THREE.InstancedMesh>(null);
  const outlines = useRef<THREE.InstancedMesh>(null);

  useLayoutEffect(() => {
    const mesh = heads.current;
    const shell = outlines.current;
    if (!mesh || !shell) return;
    const { count, positions, directions, colors, length_m } = geometry.heads;
    const matrix = new THREE.Matrix4();
    const position = new THREE.Vector3();
    const direction = new THREE.Vector3();
    const rotation = new THREE.Quaternion();
    const size = new THREE.Vector3().setScalar(length_m);
    const color = new THREE.Color();
    for (let k = 0; k < count; k++) {
      position.fromArray(positions, 3 * k);
      direction.fromArray(directions, 3 * k);
      rotation.setFromUnitVectors(Z_AXIS, direction);
      matrix.compose(position, rotation, size);
      mesh.setMatrixAt(k, matrix);
      shell.setMatrixAt(k, matrix);
      color.setRGB(colors[3 * k]! / 255, colors[3 * k + 1]! / 255, colors[3 * k + 2]! / 255, THREE.SRGBColorSpace);
      mesh.setColorAt(k, color);
    }
    mesh.instanceMatrix.needsUpdate = true;
    shell.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  }, [geometry]);

  if (!lines) return null;
  const nHeads = geometry.heads.count;
  return (
    <group>
      <primitive object={lines.halo} />
      <primitive object={lines.line} />
      {nHeads > 0 && (
        // Keyed by count: an instanced mesh cannot change its capacity.
        <group key={nHeads}>
          <instancedMesh ref={outlines} args={[HEAD_OUTLINE, undefined, nHeads]} frustumCulled={false}>
            <meshBasicMaterial color={OUTLINE_COLOR} side={THREE.BackSide} toneMapped={false} />
          </instancedMesh>
          <instancedMesh ref={heads} args={[HEAD, undefined, nHeads]} frustumCulled={false}>
            <meshBasicMaterial toneMapped={false} />
          </instancedMesh>
        </group>
      )}
    </group>
  );
}
