import { Line } from "@react-three/drei";
import type { ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useState } from "react";
import * as THREE from "three";

import type { Target, TargetForces, Vec3 } from "../api/types";
import { FORCE_COLOR } from "../viz/ArrowLayer";
import { Label } from "./Label";

const NORTH = "#d9534f";
const SOUTH = "#e8eaed";
const PLAIN = "#aeb4be";
const SELECTED = "#6cb6ff";
/** Colour of the line along which the ball leaves a hold. */
export const UNSTABLE_COLOR = "#c678dd";
const Z_AXIS = new THREE.Vector3(0, 0, 1);
/** Longest net-force arrow drawn, in multiples of the ball's weight. */
export const NET_FORCE_ARROW_CAP = 3;

function circle(radius: number): [number, number, number][] {
  return Array.from({ length: 65 }, (_, k) => {
    const a = (k / 64) * 2 * Math.PI;
    return [radius * Math.cos(a), radius * Math.sin(a), 0];
  });
}

/**
 * The ball, drawn to scale where it is. With a known moment its north half
 * is red and its south half white. The orange arrow from its centre is the
 * net force (magnetic force plus weight): `weightLength` long for a force
 * equal to the weight, and no longer than NET_FORCE_ARROW_CAP times that.
 * In a hold, the purple line with a head at each end is the direction along
 * which the ball leaves the hold point fastest. With `onGrab` the ball can be
 * taken with the pointer, and shows it under the pointer.
 */
export function BallMesh({ target, forces, unstable, weightLength, selected, onSelect, onGrab }: {
  target: Target;
  /** Forces at the ball's centre (point 0 of the response), once computed. */
  forces: TargetForces | null;
  /** Unit vector of a hold's most unstable direction (either sign), if there is one. */
  unstable?: Vec3 | null;
  /** Arrow length [m] that stands for a force equal to the weight. */
  weightLength: number;
  selected: boolean;
  onSelect: () => void;
  /** The ball was pressed, to be dragged. */
  onGrab?: (event: ThreeEvent<PointerEvent>) => void;
}) {
  const radius = target.diameter_m / 2;
  const [hovered, setHovered] = useState(false);
  const grabbable = onGrab !== undefined && hovered;
  useEffect(() => {
    if (!grabbable) return;
    document.body.style.cursor = "grab";
    return () => {
      document.body.style.cursor = "";
    };
  }, [grabbable]);
  const moment = (forces?.moment_A_m2[0] ?? null) as Vec3 | null;
  const net = (forces?.net_force_N[0] ?? null) as Vec3 | null;
  const weight = forces?.properties.weight_mag_N ?? 0;

  const poles = useMemo(() => {
    if (!moment) return null;
    const direction = new THREE.Vector3(...moment);
    if (!(direction.length() > 0)) return null;
    return new THREE.Quaternion().setFromUnitVectors(Z_AXIS, direction.normalize());
  }, [moment]);

  const arrow = useMemo(() => {
    if (!net || !(weight > 0)) return null;
    const size = Math.hypot(...net);
    // Below a millionth of the weight there is no direction worth drawing.
    if (!(size > 1e-6 * weight)) return null;
    const length = weightLength * Math.min(size / weight, NET_FORCE_ARROW_CAP);
    const direction = new THREE.Vector3(...net).normalize();
    return { length, quaternion: new THREE.Quaternion().setFromUnitVectors(Z_AXIS, direction) };
  }, [net, weight, weightLength]);

  const escape = useMemo(() => {
    if (!unstable) return null;
    const direction = new THREE.Vector3(...unstable);
    if (!(direction.length() > 0)) return null;
    return new THREE.Quaternion().setFromUnitVectors(Z_AXIS, direction.normalize());
  }, [unstable]);
  // Long enough to clear the ball, whatever the size of the scene.
  const reach = Math.max(weightLength * 0.8, radius * 2.4);
  const tip = Math.min(radius * 0.8, reach * 0.3);

  const ring = useMemo(() => circle(radius * 1.25), [radius]);
  // Spheres are built around +Y; turn the hemispheres onto +Z.
  const upright: [number, number, number] = [Math.PI / 2, 0, 0];
  const head = Math.min(radius * 0.9, (arrow?.length ?? 0) * 0.45);

  return (
    <group
      position={target.position_m}
      onClick={(e) => {
        if (e.delta > 4) return; // a drag that orbited the camera, not a click
        e.stopPropagation();
        onSelect();
      }}
      onPointerDown={onGrab}
      onPointerOver={onGrab ? () => setHovered(true) : undefined}
      onPointerOut={onGrab ? () => setHovered(false) : undefined}
    >
      {poles ? (
        <group quaternion={poles}>
          <mesh rotation={upright}>
            <sphereGeometry args={[radius, 40, 20, 0, 2 * Math.PI, 0, Math.PI / 2]} />
            <meshStandardMaterial color={NORTH} metalness={0.5} roughness={0.35} />
          </mesh>
          <mesh rotation={upright}>
            <sphereGeometry args={[radius, 40, 20, 0, 2 * Math.PI, Math.PI / 2, Math.PI / 2]} />
            <meshStandardMaterial color={SOUTH} metalness={0.5} roughness={0.35} />
          </mesh>
        </group>
      ) : (
        <mesh>
          <sphereGeometry args={[radius, 40, 20]} />
          <meshStandardMaterial color={PLAIN} metalness={0.5} roughness={0.35} />
        </mesh>
      )}
      {selected && <Line points={ring} color={SELECTED} lineWidth={3} />}

      {arrow && (
        <group quaternion={arrow.quaternion} renderOrder={4}>
          <Line
            points={[[0, 0, 0], [0, 0, Math.max(arrow.length - head, 0)]]}
            color={FORCE_COLOR}
            lineWidth={4}
            depthTest={false}
            transparent
          />
          <mesh position={[0, 0, arrow.length - head / 2]} rotation={upright}>
            <coneGeometry args={[head * 0.45, head, 20]} />
            <meshBasicMaterial color={FORCE_COLOR} depthTest={false} transparent toneMapped={false} />
          </mesh>
        </group>
      )}
      {escape && (
        <group quaternion={escape} renderOrder={3}>
          <Line
            points={[[0, 0, -(reach - tip)], [0, 0, reach - tip]]}
            color={UNSTABLE_COLOR}
            lineWidth={3}
            dashed
            dashSize={radius * 0.5}
            gapSize={radius * 0.3}
            depthTest={false}
            transparent
          />
          {([1, -1] as const).map((side) => (
            <mesh
              key={side}
              position={[0, 0, side * (reach - tip / 2)]}
              rotation={[(side * Math.PI) / 2, 0, 0]}
            >
              <coneGeometry args={[tip * 0.45, tip, 20]} />
              <meshBasicMaterial color={UNSTABLE_COLOR} depthTest={false} transparent toneMapped={false} />
            </mesh>
          ))}
        </group>
      )}
      {/* The label sits on the side the net force does not point to, clear of the arrow. */}
      <Label
        position={[0, 0, (net && net[2] < 0 ? 1 : -1) * radius * 2.2]}
        className={`coil-label ${selected ? "selected" : ""}`}
      >
        {target.name || "Ball"}
      </Label>
    </group>
  );
}
