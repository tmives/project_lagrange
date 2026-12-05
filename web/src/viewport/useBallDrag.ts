import { type ThreeEvent, useThree } from "@react-three/fiber";
import { useCallback, useEffect, useRef } from "react";
import * as THREE from "three";

import type { Vec3 } from "../api/types";
import { planeNormalAxis } from "../state/scene";
import { useApp } from "../state/store";
import { dragPlaneNormal, dragPosition, rayPlanePoint } from "./drag";

const vec = (v: THREE.Vector3): Vec3 => [v.x, v.y, v.z];

/**
 * Dragging the ball in the 3D view. Returns what the ball calls when it is
 * pressed, or undefined while the ball is not to be dragged.
 *
 * The ball moves in the plane through its centre that `drag.ts` chooses, by
 * as much as the pointer does, and stays inside the ball-centre region. The
 * camera is not orbited while the drag lasts.
 */
export function useBallDrag(enabled: boolean): ((event: ThreeEvent<PointerEvent>) => void) | undefined {
  const camera = useThree((s) => s.camera);
  const canvas = useThree((s) => s.gl.domElement);
  const controls = useThree((s) => s.controls) as { enabled: boolean } | null;
  const release = useRef<(() => void) | null>(null);

  useEffect(() => () => release.current?.(), []);

  const grab = useCallback(
    (event: ThreeEvent<PointerEvent>) => {
      const state = useApp.getState();
      const start = state.scene?.target?.position_m as Vec3 | undefined;
      if (event.button !== 0 || !start || release.current) return;

      const sliceNormal: Vec3 = [0, 0, 0];
      sliceNormal[planeNormalAxis(state.view.slice.plane)] = 1;
      const normal = dragPlaneNormal(sliceNormal, vec(camera.getWorldDirection(new THREE.Vector3())));
      const held = rayPlanePoint(vec(event.ray.origin), vec(event.ray.direction), start, normal);
      if (!held) return;
      // The ball keeps the point it was taken by under the pointer.
      const offset: Vec3 = [start[0] - held[0], start[1] - held[1], start[2] - held[2]];

      event.stopPropagation();
      const pointerId = event.pointerId;
      const raycaster = new THREE.Raycaster();
      const wasEnabled = controls?.enabled ?? true;
      if (controls) controls.enabled = false;
      canvas.setPointerCapture(pointerId);

      const move = (e: PointerEvent) => {
        if (e.pointerId !== pointerId) return;
        const box = canvas.getBoundingClientRect();
        const pointer = new THREE.Vector2(
          ((e.clientX - box.left) / box.width) * 2 - 1,
          1 - ((e.clientY - box.top) / box.height) * 2,
        );
        raycaster.setFromCamera(pointer, camera);
        const point = rayPlanePoint(vec(raycaster.ray.origin), vec(raycaster.ray.direction), start, normal);
        if (!point) return;
        const { scene, results, updateTarget } = useApp.getState();
        const now = scene?.target?.position_m;
        if (!now) return;
        const next = dragPosition(
          [point[0] + offset[0], point[1] + offset[1], point[2] + offset[2]],
          results.regions.data?.ball_centre_region_m,
        );
        if (next[0] !== now[0] || next[1] !== now[1] || next[2] !== now[2]) updateTarget({ position_m: next });
      };
      const end = (e: PointerEvent) => {
        if (e.pointerId === pointerId) release.current?.();
      };
      release.current = () => {
        release.current = null;
        canvas.removeEventListener("pointermove", move);
        canvas.removeEventListener("pointerup", end);
        canvas.removeEventListener("pointercancel", end);
        if (canvas.hasPointerCapture(pointerId)) canvas.releasePointerCapture(pointerId);
        if (controls) controls.enabled = wasEnabled;
      };
      canvas.addEventListener("pointermove", move);
      canvas.addEventListener("pointerup", end);
      canvas.addEventListener("pointercancel", end);
    },
    [camera, canvas, controls],
  );

  return enabled ? grab : undefined;
}
