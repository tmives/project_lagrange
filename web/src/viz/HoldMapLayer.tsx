import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";

import type { HoldMapResult } from "../api/client";
import type { Vec3 } from "../api/types";
import type { ColorScale } from "./colormaps";
import {
  holdMapImage,
  MAP_CLASS_COLORS,
  mapCells,
  type MapQuantity,
  mapRange,
  mapValues,
  nearestNode,
  nodeClass,
  nodePosition,
} from "./holdmap";

/**
 * A map of the hold as a picture on the cut of the ball-centre region: one
 * cell per position of the ball's centre, around it. The cells are placed
 * from the positions recorded in the result, so the picture is where its
 * data was solved: a rectangle of square cells on the cut of a box, a disc
 * of bent ones on the cut of a sphere. A click puts the ball at the
 * position of the cell.
 */
export function HoldMapLayer({ result, quantity, scale, showFlags, opacity, onPick }: {
  result: HoldMapResult;
  quantity: MapQuantity;
  scale: ColorScale;
  showFlags: boolean;
  opacity: number;
  onPick: (position: Vec3) => void;
}) {
  const texture = useMemo(() => {
    const values = mapValues(result, quantity);
    const range = values ? mapRange(values, scale) : null;
    const { pixels, width, height } = holdMapImage(result, { quantity, range, showFlags });
    const tex = new THREE.DataTexture(pixels, width, height, THREE.RGBAFormat);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.magFilter = THREE.NearestFilter;
    tex.minFilter = THREE.LinearFilter;
    tex.needsUpdate = true;
    return tex;
  }, [result, quantity, scale, showFlags]);

  useEffect(() => () => texture.dispose(), [texture]);

  const geometry = useMemo(() => {
    const cells = mapCells(result);
    const made = new THREE.BufferGeometry();
    made.setAttribute("position", new THREE.BufferAttribute(cells.positions, 3));
    made.setAttribute("uv", new THREE.BufferAttribute(cells.uvs, 2));
    made.setIndex(new THREE.BufferAttribute(cells.indices, 1));
    made.computeBoundingSphere();
    return made;
  }, [result]);

  useEffect(() => () => geometry.dispose(), [geometry]);

  return (
    <mesh
      geometry={geometry}
      renderOrder={1}
      onClick={(e) => {
        if (e.delta > 4) return;
        e.stopPropagation();
        onPick(nodePosition(result, nearestNode(result, e.point.toArray())));
      }}
    >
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

/**
 * The positions a layout was scored on, as dots coloured by whether the ball
 * is held there. A click puts the ball at the position.
 */
export function ScorePositionsLayer({ result, size, onPick }: {
  result: HoldMapResult;
  size: number;
  onPick: (position: Vec3) => void;
}) {
  const mesh = useRef<THREE.InstancedMesh>(null);
  const count = result.status.length;

  useLayoutEffect(() => {
    const target = mesh.current;
    if (!target) return;
    const matrix = new THREE.Matrix4();
    const color = new THREE.Color();
    for (let k = 0; k < count; k++) {
      matrix.makeTranslation(result.points[3 * k]!, result.points[3 * k + 1]!, result.points[3 * k + 2]!);
      target.setMatrixAt(k, matrix);
      const [r, g, b] = MAP_CLASS_COLORS[nodeClass(result, k)];
      target.setColorAt(k, color.setRGB(r / 255, g / 255, b / 255, THREE.SRGBColorSpace));
    }
    target.instanceMatrix.needsUpdate = true;
    if (target.instanceColor) target.instanceColor.needsUpdate = true;
    target.computeBoundingSphere();
  }, [result, count]);

  return (
    <instancedMesh
      // Keyed by the count: an instanced mesh cannot grow in place.
      key={count}
      ref={mesh}
      args={[undefined, undefined, count]}
      renderOrder={2}
      onClick={(e) => {
        if (e.delta > 4 || e.instanceId === undefined) return;
        e.stopPropagation();
        onPick(nodePosition(result, e.instanceId));
      }}
    >
      <sphereGeometry args={[size, 12, 8]} />
      <meshBasicMaterial toneMapped={false} />
    </instancedMesh>
  );
}
