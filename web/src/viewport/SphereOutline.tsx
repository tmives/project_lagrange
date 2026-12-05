import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import * as THREE from "three";

import type { Vec3 } from "../api/types";

const SEGMENTS = 128;

/** A circle of radius 1 about the origin in the XY plane, closed, with the distances a dashed line needs. */
const UNIT_CIRCLE = (() => {
  const points: number[] = [];
  for (let k = 0; k <= SEGMENTS; k++) {
    const angle = (2 * Math.PI * k) / SEGMENTS;
    points.push(Math.cos(angle), Math.sin(angle), 0);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  new THREE.Line(geometry).computeLineDistances();
  return geometry;
})();

const Z = new THREE.Vector3(0, 0, 1);

const GREAT_CIRCLES = {
  axes: [new THREE.Euler(0, 0, 0), new THREE.Euler(Math.PI / 2, 0, 0), new THREE.Euler(0, Math.PI / 2, 0)],
  level: [new THREE.Euler(0, 0, 0)],
};

/**
 * The outline of a sphere in lines: great circles, which show where it is
 * and how large, and its rim as the camera sees it, which makes it read as
 * a sphere from any side. The rim is the circle where lines of sight touch
 * the sphere; it follows the camera. `circles` is "axes" for the three great
 * circles in the coordinate planes or "level" for the horizontal one alone,
 * which keeps several spheres about one centre apart. `dash` [m] draws all
 * of it dashed.
 */
export function SphereOutline({ center, radius, color, circles: which = "axes", dash, opacity = 1 }: {
  center: Vec3;
  radius: number;
  color: string;
  circles?: keyof typeof GREAT_CIRCLES;
  dash?: number;
  opacity?: number;
}) {
  const { group, rim, material } = useMemo(() => {
    const made = dash
      ? // The circles are unit circles scaled to size, so the dashes are given in radii.
        new THREE.LineDashedMaterial({ color, dashSize: dash / radius, gapSize: dash / radius, transparent: true, opacity })
      : new THREE.LineBasicMaterial({ color, transparent: opacity < 1, opacity });
    const circles = new THREE.Group();
    circles.scale.setScalar(radius);
    for (const turn of GREAT_CIRCLES[which]) {
      const circle = new THREE.Line(UNIT_CIRCLE, made);
      circle.rotation.copy(turn);
      circles.add(circle);
    }
    const seen = new THREE.Line(UNIT_CIRCLE, made);
    seen.scale.setScalar(radius);
    const all = new THREE.Group();
    all.add(circles, seen);
    return { group: all, rim: seen, material: made };
  }, [radius, color, which, dash, opacity]);

  useEffect(() => () => material.dispose(), [material]);

  const toCamera = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera }) => {
    toCamera.copy(camera.position).sub(group.position);
    const distance = toCamera.length();
    if ((camera as THREE.PerspectiveCamera).isPerspectiveCamera) {
      // From inside the sphere there is no rim to see.
      rim.visible = distance > radius;
      if (!rim.visible) return;
      toCamera.divideScalar(distance);
      // Lines of sight touch the sphere on a circle a little toward the camera from its centre.
      rim.position.copy(toCamera).multiplyScalar((radius * radius) / distance);
      rim.scale.setScalar(radius * Math.sqrt(1 - (radius / distance) ** 2));
    } else {
      camera.getWorldDirection(toCamera).negate();
      rim.position.set(0, 0, 0);
      rim.scale.setScalar(radius);
    }
    rim.quaternion.setFromUnitVectors(Z, toCamera);
  });

  return <primitive object={group} position={center} />;
}
