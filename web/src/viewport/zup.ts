// FluxLab's world frame is right-handed with Z up. three.js defaults to Y up,
// so the default is changed once, before any camera or object exists. Data is
// never axis-swapped to suit the renderer.
import * as THREE from "three";

THREE.Object3D.DEFAULT_UP.set(0, 0, 1);
