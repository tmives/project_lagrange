import "./zup";

import { GizmoHelper, GizmoViewport, OrbitControls } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import { Component, type ReactNode, useEffect, useMemo } from "react";
import * as THREE from "three";

import type { FieldLinesResult } from "../api/client";
import type { SliceHeader } from "../api/types";
import { sceneHalfSize, workspaceCenter } from "../state/scene";
import { type CameraPreset, currentsSolved, useApp } from "../state/store";
import { ArrowLayer, ForceArrowLayer } from "../viz/ArrowLayer";
import { FieldLineLayer } from "../viz/FieldLineLayer";
import type { ColorScale } from "../viz/colormaps";
import { type LineColoring, lineColorRange } from "../viz/fieldlines";
import { HoldMapLayer, ScorePositionsLayer } from "../viz/HoldMapLayer";
import { Legend } from "../viz/Legend";
import { SliceLayer } from "../viz/SliceLayer";
import { Axes } from "./Axes";
import { BallMesh } from "./BallMesh";
import { CoilMesh } from "./CoilMesh";
import { DimensionedGrid } from "./DimensionedGrid";
import { RegionOutlines } from "./RegionOutlines";
import { useBallDrag } from "./useBallDrag";
import { WorkspaceOutline } from "./WorkspaceOutline";

const FOV_DEG = 35;
// Unit view directions (from target toward camera). "top" is tilted a hair
// off vertical so that +Y stays up on screen.
const VIEW_DIRECTIONS: Record<CameraPreset, [number, number, number]> = {
  iso: [0.55, -0.72, 0.42],
  front: [0, -1, 0],
  side: [1, 0, 0],
  top: [0, -1e-4, 1],
};

interface OrbitLike {
  target: THREE.Vector3;
  update: () => void;
}

function CameraRig({ target, halfSize }: { target: [number, number, number]; halfSize: number }) {
  const request = useApp((s) => s.camera);
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as OrbitLike | null;
  const [tx, ty, tz] = target;

  // Re-aim only on an explicit request (preset button, scene load), never on
  // ordinary edits, so the user's own view is left alone.
  useEffect(() => {
    if (!controls) return;
    const distance = (halfSize * 2.5) / Math.tan(THREE.MathUtils.degToRad(FOV_DEG / 2));
    const dir = new THREE.Vector3(...VIEW_DIRECTIONS[request.preset]).normalize();
    camera.position.set(tx + dir.x * distance, ty + dir.y * distance, tz + dir.z * distance);
    camera.near = distance / 500;
    camera.far = distance * 50;
    camera.updateProjectionMatrix();
    controls.target.set(tx, ty, tz);
    controls.update();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request.nonce, controls, camera]);

  return null;
}

function ProbeMarker({ position, size }: { position: [number, number, number]; size: number }) {
  return (
    <group position={position} renderOrder={3}>
      <mesh>
        <sphereGeometry args={[size, 20, 12]} />
        <meshBasicMaterial color="#ffffff" depthTest={false} transparent />
      </mesh>
      <mesh>
        <sphereGeometry args={[size * 1.6, 20, 12]} />
        <meshBasicMaterial color="#000000" depthTest={false} transparent opacity={0.35} />
      </mesh>
    </group>
  );
}

function FieldLines({ result, slice, scale, coloring }: {
  result: FieldLinesResult;
  slice: SliceHeader | null;
  scale: ColorScale;
  coloring: LineColoring;
}) {
  const { range } = useMemo(() => lineColorRange(result.header, slice, scale), [result, slice, scale]);
  return <FieldLineLayer result={result} range={range} coloring={coloring} />;
}

function SceneContents() {
  const scene = useApp((s) => s.scene);
  const selection = useApp((s) => s.selection);
  const view = useApp((s) => s.view);
  const unit = useApp((s) => s.units.length);
  const probe = useApp((s) => s.probePosition_m);
  const slice = useApp((s) => s.results.slice.data);
  const arrows = useApp((s) => s.results.arrows.data);
  const forceArrows = useApp((s) => s.results.forceArrows.data);
  const ball = useApp((s) => s.results.ball.data);
  const lines = useApp((s) => s.results.lines.data);
  const holdMap = useApp((s) => s.results.holdMap.data);
  const score = useApp((s) => (s.score.active && s.score.showPositions ? s.results.score.data : null));
  const regions = useApp((s) => s.results.regions.data);
  const unstable = useApp((s) =>
    currentsSolved(s) ? (s.results.hold.data?.stiffness?.unstable_direction ?? null) : null,
  );
  const grabBall = useBallDrag(useApp((s) => s.control !== null));
  const { select, setProbePosition, updateTarget } = useApp.getState();
  const putBall = (position_m: [number, number, number]) => updateTarget({ position_m });
  if (!scene) return null;

  const halfSize = sceneHalfSize(scene);
  const center = workspaceCenter(scene.workspace);

  return (
    <>
      <color attach="background" args={["#15181d"]} />
      <ambientLight intensity={1.1} />
      <directionalLight position={[0.6, -1, 1.8]} intensity={1.8} />
      <directionalLight position={[-1, 0.8, -0.6]} intensity={0.5} />
      <CameraRig target={center} halfSize={halfSize} />
      <OrbitControls makeDefault enableDamping={false} />

      {view.showGrid && <DimensionedGrid workspace={scene.workspace} halfSize={halfSize} unit={unit} />}
      {view.showWorkspace && (
        <WorkspaceOutline
          workspace={scene.workspace}
          unit={unit}
          selected={selection?.kind === "workspace"}
        />
      )}
      {view.showRegions && scene.target && regions && <RegionOutlines regions={regions} dash={halfSize * 0.02} />}
      <Axes length={halfSize * 0.35} />

      {view.slice.visible && view.slice.quantity !== "B" && holdMap && (
        <HoldMapLayer
          result={holdMap}
          quantity={view.slice.quantity}
          scale={view.slice.scale}
          showFlags={view.slice.showFlags}
          opacity={view.slice.opacity}
          onPick={putBall}
        />
      )}
      {score && <ScorePositionsLayer result={score} size={halfSize * 0.02} onPick={putBall} />}
      {view.slice.visible && view.slice.quantity === "B" && slice && (
        <SliceLayer
          result={slice}
          scale={view.slice.scale}
          showFlags={view.slice.showFlags}
          opacity={view.slice.opacity}
          onProbe={setProbePosition}
        />
      )}
      {view.arrows.visible && view.arrows.quantity === "field" && arrows && (
        <ArrowLayer result={arrows} scale={view.arrows.scale} />
      )}
      {view.arrows.visible && view.arrows.quantity !== "field" && forceArrows && (
        <ForceArrowLayer result={forceArrows} scale={view.arrows.scale} />
      )}
      {view.lines.visible && lines && (
        <FieldLines
          result={lines}
          slice={view.slice.visible ? (slice?.header ?? null) : null}
          scale={view.slice.scale}
          coloring={view.lines.color}
        />
      )}
      {scene.coils.map((coil) => (
        <CoilMesh
          key={coil.id}
          coil={coil}
          opacity={view.coilOpacity}
          selected={selection?.kind === "coil" && selection.id === coil.id}
          onSelect={() => select({ kind: "coil", id: coil.id })}
        />
      ))}
      {scene.target && (
        <BallMesh
          target={scene.target}
          forces={ball?.target ?? null}
          unstable={unstable}
          weightLength={halfSize * 0.25}
          selected={selection?.kind === "target"}
          onSelect={() => select({ kind: "target" })}
          onGrab={grabBall}
        />
      )}
      <ProbeMarker position={probe} size={halfSize * 0.022} />

      <GizmoHelper alignment="top-right" margin={[64, 64]}>
        <GizmoViewport axisColors={["#e5534b", "#57ab5a", "#539bf5"]} labelColor="#15181d" />
      </GizmoHelper>
    </>
  );
}

/** Keeps the panels usable if WebGL is unavailable or the 3D view fails. */
class ViewportBoundary extends Component<{ children: ReactNode }, { error: string | null }> {
  state = { error: null as string | null };

  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error.message : String(error) };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="viewport-error" data-testid="viewport-error">
          <strong>The 3D view could not start.</strong>
          <span>{this.state.error}</span>
          <span>The probe and property panels still work. WebGL must be enabled in the browser for the 3D view.</span>
        </div>
      );
    }
    return this.props.children;
  }
}

export function Viewport() {
  const mapShown = useApp((s) => s.view.slice.visible && s.view.slice.quantity !== "B");
  const controlling = useApp((s) => s.control !== null);
  return (
    <main className="viewport" data-testid="viewport">
      <ViewportBoundary>
        <Canvas
          camera={{ up: [0, 0, 1], position: [0.3, -0.4, 0.25], fov: FOV_DEG, near: 0.001, far: 50 }}
          dpr={[1, 2]}
          gl={{ antialias: true }}
        >
          <SceneContents />
        </Canvas>
      </ViewportBoundary>
      <Legend />
      <div className="viewport-hint">
        {controlling ? "Drag the ball: move it · Drag elsewhere: orbit" : "Drag: orbit"} · Right-drag: pan · Wheel: zoom
        {" · "}
        {mapShown ? "Click map: put the ball there" : "Click slice: place probe"}
      </div>
    </main>
  );
}
