import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import type { ArrowsResult, ForceArrowsResult } from "../api/client";
import { type ArrowGlyphs, arrowLayout, type ArrowScale, forceArrowLayout } from "./arrows";
import { REDUCED_ACCURACY_COLOR } from "./colormaps";

const ARROW_COLOR = new THREE.Color("#f4f6f8");
/** Colour of force arrows, and of the net-force arrow on the ball. */
export const FORCE_COLOR = "#ffb454";
const FORCE_ARROW_COLOR = new THREE.Color(FORCE_COLOR);
const FLAG_COLOR = new THREE.Color().setRGB(
  REDUCED_ACCURACY_COLOR[0] / 255,
  REDUCED_ACCURACY_COLOR[1] / 255,
  REDUCED_ACCURACY_COLOR[2] / 255,
  THREE.SRGBColorSpace,
);
const OUTLINE_COLOR = "#0b0d10";

/**
 * Arrow of unit length along +z, centred on the origin. `inflate` grows it
 * outward by that much on every side (used for the outline shell).
 */
function arrowGeometry(inflate = 0): THREE.BufferGeometry {
  const shaftRadius = 0.045 + inflate;
  const headRadius = 0.15 + 1.6 * inflate;
  const tail = -0.5 - inflate;
  const neck = 0.12 - inflate;
  const tip = 0.5 + 2.5 * inflate;
  // Cylinders and cones are built along +y; rotateX turns them onto +z.
  const shaft = new THREE.CylinderGeometry(shaftRadius, shaftRadius, neck - tail, 8);
  shaft.rotateX(Math.PI / 2).translate(0, 0, (neck + tail) / 2);
  const head = new THREE.ConeGeometry(headRadius, tip - neck, 12);
  head.rotateX(Math.PI / 2).translate(0, 0, (tip + neck) / 2);
  const merged = mergeGeometries([shaft, head]);
  shaft.dispose();
  head.dispose();
  return merged;
}

const ARROW = arrowGeometry();
const OUTLINE = arrowGeometry(0.022);
const Z_AXIS = new THREE.Vector3(0, 0, 1);

/**
 * Arrows: one per glyph, centred on its sample. Reduced-accuracy values are
 * drawn in the flag colour. A dark shell keeps the arrows legible over any
 * slice colour. The arrows take no pointer events, so clicks reach the slice
 * and the coils behind them.
 */
function GlyphLayer({ glyphs, color }: { glyphs: ArrowGlyphs; color: THREE.Color }) {
  const arrows = useRef<THREE.InstancedMesh>(null);
  const outlines = useRef<THREE.InstancedMesh>(null);

  useLayoutEffect(() => {
    const mesh = arrows.current;
    const shell = outlines.current;
    if (!mesh || !shell) return;
    const matrix = new THREE.Matrix4();
    const position = new THREE.Vector3();
    const direction = new THREE.Vector3();
    const rotation = new THREE.Quaternion();
    const size = new THREE.Vector3();
    for (let k = 0; k < glyphs.count; k++) {
      position.fromArray(glyphs.positions, 3 * k);
      direction.fromArray(glyphs.directions, 3 * k);
      rotation.setFromUnitVectors(Z_AXIS, direction);
      matrix.compose(position, rotation, size.setScalar(glyphs.lengths[k]!));
      mesh.setMatrixAt(k, matrix);
      shell.setMatrixAt(k, matrix);
      mesh.setColorAt(k, glyphs.flagged[k] ? FLAG_COLOR : color);
    }
    mesh.instanceMatrix.needsUpdate = true;
    shell.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  }, [glyphs, color]);

  if (glyphs.count === 0) return null;
  // Keyed by count: an instanced mesh cannot change its capacity.
  return (
    <group key={glyphs.count}>
      <instancedMesh ref={outlines} args={[OUTLINE, undefined, glyphs.count]} frustumCulled={false}>
        <meshBasicMaterial color={OUTLINE_COLOR} side={THREE.BackSide} toneMapped={false} />
      </instancedMesh>
      <instancedMesh ref={arrows} args={[ARROW, undefined, glyphs.count]} frustumCulled={false}>
        <meshBasicMaterial toneMapped={false} />
      </instancedMesh>
    </group>
  );
}

/**
 * The field as arrows: one per sample, pointing along B, with length
 * following |B| on the chosen scale. Samples inside a winding get no arrow.
 */
export function ArrowLayer({ result, scale }: { result: ArrowsResult; scale: ArrowScale }) {
  const { glyphs } = useMemo(() => arrowLayout(result, scale), [result, scale]);
  return <GlyphLayer glyphs={glyphs} color={ARROW_COLOR} />;
}

/**
 * The force on the ball as arrows: one per sample, pointing along the force
 * the ball would feel with its centre there, with length following its size.
 * Samples where the ball would touch a winding or has no direction get no arrow.
 */
export function ForceArrowLayer({ result, scale }: { result: ForceArrowsResult; scale: ArrowScale }) {
  const { glyphs } = useMemo(() => forceArrowLayout(result, scale), [result, scale]);
  return <GlyphLayer glyphs={glyphs} color={FORCE_ARROW_COLOR} />;
}
