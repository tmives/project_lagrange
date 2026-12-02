// Friendly names for the generated API types. `schema.d.ts` is generated from
// `openapi.json` (tools/gen-types.sh); never edit it by hand.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Scene = Schemas["Scene"];
export type Coil = Schemas["Coil"];
export type CoilGeometry = Schemas["CoilGeometry"];
export type CoilDrive = Schemas["CoilDrive"];
export type Workspace = Schemas["Workspace"];
export type DriveMode = NonNullable<Scene["drive_mode"]>;
export type AppliedDriveMode = Schemas["DriveModeRequest"]["mode"];
export type Plane = Schemas["Plane"];
export type Box = Schemas["Box"];
export type PresetInfo = Schemas["PresetInfo"];
export type ProbeResponse = Schemas["ProbeResponse"];
export type AxisProfileResponse = Schemas["AxisProfileResponse"];
export type SliceHeader = Schemas["SliceHeader"];
export type ArrowsHeader = Schemas["ArrowsHeader"];
export type ModelInfo = Schemas["ModelInfo"];
export type Particle = Schemas["Particle"];
export type ParticleStarts = Schemas["ParticlesRequest"]["starts"];
export type ParticlesHeader = Schemas["ParticlesHeader"];
export type ParticleModelInfo = Schemas["ParticleModelInfo"];
export type SpeciesInfo = Schemas["SpeciesInfo"];
export type Health = Schemas["Health"];

export type Vec3 = [number, number, number];
export type Quat = [number, number, number, number];
