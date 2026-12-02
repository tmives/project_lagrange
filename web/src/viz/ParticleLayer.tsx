import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";

import type { ParticlesResult } from "../api/client";
import { clock, publishClock } from "../state/particleClock";
import { REDUCED_ACCURACY_COLOR } from "./colormaps";
import {
  createSprites,
  DOT_SIZE,
  fillSprites,
  playbackRate,
  preparePlayback,
  regionLongestSide,
  spriteCapacity,
  type TrailName,
  trailLayout,
} from "./particles";

const PARTICLE_COLOR = new THREE.Color("#ffb454");
const FLAG_COLOR = new THREE.Color().setRGB(
  REDUCED_ACCURACY_COLOR[0] / 255,
  REDUCED_ACCURACY_COLOR[1] / 255,
  REDUCED_ACCURACY_COLOR[2] / 255,
  THREE.SRGBColorSpace,
);
const OUTLINE_COLOR = new THREE.Color("#0b0d10");

/** Longest frame the clock follows: a tab left in the background resumes where it was. */
const MAX_FRAME_SECONDS = 0.1;
/** Seconds between updates of the displayed clock. */
const PUBLISH_SECONDS = 0.2;

// Round dots of a size given in the scene's own units, so that they shrink
// with distance like everything else. They are opaque and write depth: a
// particle in front of the slice hides it, one behind it is seen through it
// only as far as the slice is transparent.
const VERTEX_SHADER = /* glsl */ `
  attribute float aSize;
  attribute float aShade;
  attribute float aFlag;
  uniform float uDiameter;
  uniform float uHalfHeight;
  varying float vShade;
  varying float vFlag;
  varying float vPixels;

  void main() {
    vShade = aShade;
    vFlag = aFlag;
    vec4 eye = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * eye;
    float pixels = aSize * uDiameter * projectionMatrix[1][1] * uHalfHeight / max(-eye.z, 1e-9);
    vPixels = max(pixels, aShade > 0.0 ? 1.5 : 4.0);
    gl_PointSize = vPixels;
    if (aSize <= 0.0) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
  }
`;

const FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uColor;
  uniform vec3 uFlagColor;
  uniform vec3 uOutline;
  varying float vShade;
  varying float vFlag;
  varying float vPixels;

  void main() {
    float r = 2.0 * length(gl_PointCoord - 0.5);
    if (r > 1.0) discard;
    vec3 color = mix(uColor, uFlagColor, step(0.5, vFlag));
    // The trail darkens away from the particle; the particle itself has a dark rim.
    color = mix(color, 0.45 * color, vShade);
    float rim = 1.0 - min(0.3, 2.4 / vPixels);
    if (vShade == 0.0 && r > rim) color = uOutline;
    gl_FragColor = vec4(color, 1.0);
    #include <colorspace_fragment>
  }
`;

/**
 * Particles in flight along the paths the server computed: a dot for each
 * and a trail of smaller dots behind it. The scene is redrawn on every
 * frame; positions are read off the paths, never computed here. Dots at
 * positions of reduced accuracy are drawn in the flag colour. The dots take
 * no pointer events, so clicks reach the slice and the coils behind them.
 */
export function ParticleLayer({ result, playing, speed, trail }: {
  result: ParticlesResult;
  playing: boolean;
  speed: number;
  trail: TrailName;
}) {
  const playback = useMemo(() => preparePlayback(result), [result]);
  const layout = useMemo(() => trailLayout(result.header, trail), [result, trail]);
  const capacity = spriteCapacity(playback, layout);

  const { geometry, sprites } = useMemo(() => {
    const data = createSprites(capacity);
    const buffers = new THREE.BufferGeometry();
    for (const [name, array, itemSize] of [
      ["position", data.position, 3],
      ["aSize", data.size, 1],
      ["aShade", data.shade, 1],
      ["aFlag", data.flag, 1],
    ] as const) {
      buffers.setAttribute(name, new THREE.BufferAttribute(array, itemSize).setUsage(THREE.DynamicDrawUsage));
    }
    return { geometry: buffers, sprites: data };
  }, [capacity]);
  useEffect(() => () => geometry.dispose(), [geometry]);

  const material = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: VERTEX_SHADER,
        fragmentShader: FRAGMENT_SHADER,
        uniforms: {
          uColor: { value: PARTICLE_COLOR },
          uFlagColor: { value: FLAG_COLOR },
          uOutline: { value: OUTLINE_COLOR },
          uDiameter: { value: 1 },
          uHalfHeight: { value: 1 },
        },
      }),
    [],
  );
  useEffect(() => () => material.dispose(), [material]);

  const drawn = useRef<{ path_m: number; playback: unknown; layout: unknown; sprites: unknown } | null>(null);
  const sincePublish = useRef(0);

  useFrame((state, delta) => {
    if (playing) clock.path_m += Math.min(delta, MAX_FRAME_SECONDS) * playbackRate(result.header, speed);
    sincePublish.current += delta;
    if (!playing || sincePublish.current >= PUBLISH_SECONDS) {
      sincePublish.current = 0;
      publishClock();
    }

    material.uniforms["uDiameter"]!.value = DOT_SIZE * regionLongestSide(result.header.region);
    material.uniforms["uHalfHeight"]!.value = state.gl.domElement.height / 2;

    const last = drawn.current;
    if (last?.path_m === clock.path_m && last.playback === playback && last.layout === layout && last.sprites === sprites) {
      return;
    }
    drawn.current = { path_m: clock.path_m, playback, layout, sprites };
    fillSprites(result, playback, clock.path_m / result.header.step_m, layout, sprites);
    for (const name of ["position", "aSize", "aShade", "aFlag"]) geometry.getAttribute(name).needsUpdate = true;
  });

  if (capacity === 0) return null;
  return <points geometry={geometry} material={material} frustumCulled={false} raycast={() => null} />;
}
