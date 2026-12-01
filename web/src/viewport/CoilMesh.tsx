import { Line } from "@react-three/drei";
import { useMemo } from "react";
import * as THREE from "three";

import type { Coil } from "../api/types";
import { ampereTurns, isFilament } from "../state/scene";
import { Label } from "./Label";

const SEGMENTS = 96;
const COPPER = "#c9793a";
const DISABLED = "#737a85";
const SELECTED = "#6cb6ff";

function circle(radius: number, z: number): [number, number, number][] {
  return Array.from({ length: SEGMENTS + 1 }, (_, k) => {
    const a = (k / SEGMENTS) * 2 * Math.PI;
    return [radius * Math.cos(a), radius * Math.sin(a), z];
  });
}

/**
 * A coil drawn to scale as its winding volume: an annular cylinder between
 * the inner and outer radius, in the coil's own frame (+z = axis). The arrow
 * shows the direction of B at the coil centre for the present drive.
 */
export function CoilMesh({ coil, selected, opacity, onSelect }: {
  coil: Coil;
  selected: boolean;
  opacity: number;
  onSelect: () => void;
}) {
  const g = coil.geometry;
  const r1 = g.inner_radius_m;
  const r2 = g.outer_radius_m;
  const length = g.length_m;
  const filament = isFilament(g);
  const enabled = coil.drive.enabled;
  const nI = ampereTurns(coil);

  const quaternion = useMemo(() => {
    const [x, y, z, w] = g.orientation_quat_xyzw;
    return new THREE.Quaternion(x, y, z, w).normalize();
  }, [g.orientation_quat_xyzw]);

  // The label sits just outside the rim, on the coil's highest side, so that
  // coils facing each other across the workspace keep their labels apart.
  const labelPosition = useMemo((): [number, number, number] => {
    const up = new THREE.Vector3(0, 0, 1).applyQuaternion(quaternion.clone().invert()).setZ(0);
    if (up.length() < 1e-6) up.set(-1, -1, 0);
    up.normalize().multiplyScalar(r2 * 1.12);
    return [up.x, up.y, 0];
  }, [quaternion, r2]);

  const rims = useMemo(() => {
    const zs = length > 0 ? [-length / 2, length / 2] : [0];
    const radii = r2 > r1 ? [r1, r2] : [r1];
    return zs.flatMap((z) => radii.map((r) => circle(r, z)));
  }, [r1, r2, length]);

  const color = enabled ? COPPER : DISABLED;
  const alpha = enabled ? opacity : Math.min(opacity, 0.25);
  const material = (
    <meshStandardMaterial
      color={color}
      emissive={selected ? SELECTED : "#000000"}
      emissiveIntensity={selected ? 0.35 : 0}
      metalness={0.35}
      roughness={0.55}
      side={THREE.DoubleSide}
      transparent={alpha < 0.995}
      opacity={alpha}
      depthWrite={alpha >= 0.995}
    />
  );
  // Cylinders are built along +Y; turn them onto the coil axis (+Z).
  const upright: [number, number, number] = [Math.PI / 2, 0, 0];
  const arrowLength = length / 2 + 0.45 * r2;
  const sign = nI >= 0 ? 1 : -1;

  return (
    <group
      position={g.position_m}
      quaternion={quaternion}
      onClick={(e) => {
        if (e.delta > 4) return; // a drag that orbited the camera, not a click
        e.stopPropagation();
        onSelect();
      }}
    >
      <group renderOrder={2}>
        {filament ? (
          <mesh>
            <torusGeometry args={[r1, Math.max(r1 * 0.012, 0.0004), 12, SEGMENTS]} />
            {material}
          </mesh>
        ) : (
          <>
            {length > 0 && (
              <mesh rotation={upright}>
                <cylinderGeometry args={[r2, r2, length, SEGMENTS, 1, true]} />
                {material}
              </mesh>
            )}
            {length > 0 && r2 > r1 && (
              <mesh rotation={upright}>
                <cylinderGeometry args={[r1, r1, length, SEGMENTS, 1, true]} />
                {material}
              </mesh>
            )}
            {r2 > r1 &&
              (length > 0 ? [-length / 2, length / 2] : [0]).map((z) => (
                <mesh key={z} position={[0, 0, z]}>
                  <ringGeometry args={[r1, r2, SEGMENTS]} />
                  {material}
                </mesh>
              ))}
          </>
        )}
      </group>
      {rims.map((points, k) => (
        <Line key={k} points={points} color={selected ? SELECTED : enabled ? "#3d2410" : "#3a3f47"} lineWidth={selected ? 2 : 1} />
      ))}

      {enabled && nI !== 0 && (
        <group rotation={sign > 0 ? [0, 0, 0] : [Math.PI, 0, 0]}>
          <Line points={[[0, 0, 0], [0, 0, arrowLength]]} color="#e6edf3" lineWidth={2} />
          <mesh position={[0, 0, arrowLength]} rotation={upright}>
            <coneGeometry args={[r2 * 0.07, r2 * 0.22, 16]} />
            <meshBasicMaterial color="#e6edf3" />
          </mesh>
        </group>
      )}
      <Label position={labelPosition} className={`coil-label ${selected ? "selected" : ""}`}>
        {coil.name || coil.id}
        {enabled ? "" : " (off)"}
      </Label>
    </group>
  );
}
