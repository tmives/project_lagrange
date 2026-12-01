import { Line } from "@react-three/drei";

import { Label } from "./Label";

const AXES: { name: string; dir: [number, number, number]; color: string; rotation: [number, number, number] }[] = [
  { name: "X", dir: [1, 0, 0], color: "#e5534b", rotation: [0, 0, -Math.PI / 2] },
  { name: "Y", dir: [0, 1, 0], color: "#57ab5a", rotation: [0, 0, 0] },
  { name: "Z", dir: [0, 0, 1], color: "#539bf5", rotation: [Math.PI / 2, 0, 0] },
];

/** World axes at the origin (the control-volume centre). Z is vertical. */
export function Axes({ length }: { length: number }) {
  const head = length * 0.12;
  return (
    <group>
      {AXES.map(({ name, dir, color, rotation }) => {
        const tip: [number, number, number] = [dir[0] * length, dir[1] * length, dir[2] * length];
        return (
          <group key={name}>
            <Line points={[[0, 0, 0], tip]} color={color} lineWidth={2} />
            {/* Cones point along +Y by default; rotate onto the axis. */}
            <mesh position={tip} rotation={rotation}>
              <coneGeometry args={[head * 0.35, head, 16]} />
              <meshBasicMaterial color={color} />
            </mesh>
            <Label
              position={[dir[0] * (length + head * 1.6), dir[1] * (length + head * 1.6), dir[2] * (length + head * 1.6)]}
              className="axis-label"
            >
              <span style={{ color }}>{name}</span>
            </Label>
          </group>
        );
      })}
    </group>
  );
}
