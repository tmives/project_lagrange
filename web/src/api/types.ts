// Friendly names for the generated API types. `schema.d.ts` is generated from
// `openapi.json` (tools/gen-types.sh); never edit it by hand.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Scene = Schemas["Scene"];
export type Coil = Schemas["Coil"];
export type CoilGeometry = Schemas["CoilGeometry"];
export type CoilDrive = Schemas["CoilDrive"];
export type BoxWorkspace = Schemas["BoxWorkspace"];
export type SphereWorkspace = Schemas["SphereWorkspace"];
/** The control volume: a box or a sphere, told apart by `shape`. */
export type Workspace = Scene["workspace"];
export type WorkspaceShape = Workspace["shape"];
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
export type HeatModel = Schemas["HeatModel"];
export type WindingRule = Schemas["WindingRule"];
export type WindingReport = Schemas["WindingReport"];
export type WindingSpecResponse = Schemas["WindingSpecResponse"];
export type CoilWinding = Schemas["CoilWinding"];
export type DriverRequirements = Schemas["DriverRequirements"];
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
export type BoxRegion = Schemas["BoxRegion"];
export type SphereRegion = Schemas["SphereRegion"];
/** A region derived from the workspace; it has the workspace's shape. */
export type Region = WorkspaceRegions["keepout_m"];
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
export type OptimiseWinding = Schemas["OptimiseWinding"];
export type JobStatus = Schemas["JobStatus"];
export type JobState = JobStatus["state"];
export type Symmetry = OptimiseRequest["symmetry"];
export type Face = OptimiseOpening["face"];
export type Effort = OptimiseRequest["effort"];
export type LayoutMeets = OptimisedLayout["meets"];

export type GuidedRequest = Schemas["GuidedRequest"];
export type GuidedEstimate = Schemas["GuidedEstimate"];
export type GuidedProgress = Schemas["GuidedProgress"];
export type GuidedLayout = Schemas["GuidedLayout"];
export type GuidedReference = Schemas["GuidedReference"];
export type GuidedResult = Schemas["GuidedResult"];
export type GuidedMode = GuidedResult["mode"];
export type GuidedPhase = GuidedProgress["phase_key"];
export type GuidedMeets = GuidedLayout["meets"];
