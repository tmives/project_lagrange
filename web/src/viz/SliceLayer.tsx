import { useEffect, useMemo } from "react";
import * as THREE from "three";

import type { SliceResult } from "../api/client";
import type { Vec3 } from "../api/types";
import { type ColorScale, colorRange, sliceImage } from "./colormaps";

/**
 * The field slice as a textured rectangle. Placement comes from the plane
 * recorded in the result itself, so the picture is always where its data was
 * sampled, even while settings are changing. Cells are drawn unsmoothed: one
 * texel is one sample.
 */
export function SliceLayer({ result, scale, showFlags, opacity, onProbe }: {
  result: SliceResult;
  scale: ColorScale;
  showFlags: boolean;
  opacity: number;
  onProbe: (point: Vec3) => void;
}) {
  const { plane, shape, stats } = result.header;
  const height = shape[0]!;
  const width = shape[1]!;

  const texture = useMemo(() => {
    const range = colorRange(stats.B_mag_min_T, stats.B_mag_max_T, scale);
    const pixels = sliceImage(result.magnitude, result.mask, width, height, { range, showFlags });
    const tex = new THREE.DataTexture(pixels, width, height, THREE.RGBAFormat);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.magFilter = THREE.NearestFilter;
    tex.minFilter = THREE.NearestFilter;
    tex.needsUpdate = true;
    return tex;
  }, [result, stats, width, height, scale, showFlags]);

  useEffect(() => () => texture.dispose(), [texture]);

  const matrix = useMemo(() => {
    const u = new THREE.Vector3(...plane.u).normalize();
    const v = new THREE.Vector3(...plane.v).normalize();
    const n = new THREE.Vector3().crossVectors(u, v);
    return new THREE.Matrix4().makeBasis(u, v, n).setPosition(...plane.origin_m);
  }, [plane]);

  return (
    <mesh
      matrix={matrix}
      matrixAutoUpdate={false}
      renderOrder={1}
      onClick={(e) => {
        if (e.delta > 4) return;
        e.stopPropagation();
        // Round to 1 µm so the probe inputs show tidy numbers.
        onProbe(e.point.toArray().map((c) => Math.round(c * 1e6) / 1e6) as Vec3);
      }}
    >
      <planeGeometry args={[2 * plane.half_extent_u_m, 2 * plane.half_extent_v_m]} />
      <meshBasicMaterial
        map={texture}
        side={THREE.DoubleSide}
        transparent={opacity < 0.995}
        opacity={opacity}
        toneMapped={false}
      />
    </mesh>
  );
}
