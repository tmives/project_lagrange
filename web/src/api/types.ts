// Friendly names for the generated API types. `schema.d.ts` is generated from
// `openapi.json` (tools/gen-types.sh); never edit it by hand.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Scene = Schemas["Scene"];
export type Coil = Schemas["Coil"];
export type CoilGeometry = Schemas["CoilGeometry"];
export type CoilDrive = Schemas["CoilDrive"];
export type Workspace = Schemas["Workspace"];
export type Target = Schemas["Target"];
export type TargetForces = Schemas["TargetForces"];
export type TargetProperties = Schemas["TargetProperties"];
export type DriveMode = NonNullable<Scene["drive_mode"]>;
export type AppliedDriveMode = Schemas["DriveModeRequest"]["mode"];
export type Plane = Schemas["Plane"];
export type Box = Schemas["Box"];
export type PresetInfo = Schemas["PresetInfo"];
export type ProbeResponse = Schemas["ProbeResponse"];
export type AxisProfileResponse = Schemas["AxisProfileResponse"];
export type SliceHeader = Schemas["SliceHeader"];
export type ArrowsHeader = Schemas["ArrowsHeader"];
export type ForceArrowsHeader = Schemas["ForceArrowsHeader"];
export type ForceQuantity = ForceArrowsHeader["quantity"];
export type FieldLinesHeader = Schemas["FieldLinesHeader"];
export type Seeds = Schemas["FieldLinesRequest"]["seeds"];
export type Bounds = Schemas["Bounds"];
export type LineEndName = FieldLinesHeader["line_end_names"][number];
export type SeedStatusName = FieldLinesHeader["seed_status_names"][number];
export type ModelInfo = Schemas["ModelInfo"];
export type HoldLimits = Schemas["HoldLimits"];
export type HoldResponse = Schemas["HoldResponse"];
export type HoldCoil = Schemas["HoldCoil"];
export type HoldStatus = HoldResponse["status"];
export type HoldStiffness = Schemas["HoldStiffness"];
export type CopperResponse = Schemas["CopperResponse"];
export type CoilCopper = Schemas["CoilCopper"];
export type Health = Schemas["Health"];
export type MapLattice = Schemas["HoldMapRequest"]["lattice"];
export type HoldMapHeader = Schemas["HoldMapHeader"];
export type Scorecard = Schemas["Scorecard"];
export type ScoreStatistic = Schemas["ScoreStatistic"];
export type ScoreFlag = Scorecard["flags"][number];
export type WorkspaceRegions = Schemas["WorkspaceRegions"];
export type CoilClearance = Schemas["CoilClearance"];

export type Vec3 = [number, number, number];
export type Quat = [number, number, number, number];

export type OptimiseRequest = Schemas["OptimiseRequest"];
export type OptimiseEstimate = Schemas["OptimiseEstimate"];
export type OptimiseProgress = Schemas["OptimiseProgress"];
export type OptimisedLayout = Schemas["OptimisedLayout"];
export type OptimiseReference = Schemas["OptimiseReference"];
export type OptimiseResult = Schemas["OptimiseResult"];
export type OptimiseOpening = Schemas["OptimiseOpening"];
export type JobStatus = Schemas["JobStatus"];
export type JobState = JobStatus["state"];
export type Symmetry = OptimiseRequest["symmetry"];
export type Face = OptimiseOpening["face"];
export type Effort = OptimiseRequest["effort"];
export type LayoutMeets = OptimisedLayout["meets"];
