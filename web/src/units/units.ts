// The only unit-conversion code in the UI. The scene document and everything
// on the wire stay SI (m, A, T); these functions exist for display and input.

export type LengthUnit = "mm" | "in";
export type FieldUnit = "mT" | "G";

export interface DisplayUnits {
  length: LengthUnit;
  field: FieldUnit;
}

export const DEFAULT_UNITS: DisplayUnits = { length: "mm", field: "mT" };

const METRES_PER_INCH = 0.0254; // exact
const TESLA_PER_GAUSS = 1e-4; // exact

export function lengthFromSI(metres: number, unit: LengthUnit): number {
  return unit === "mm" ? metres * 1000 : metres / METRES_PER_INCH;
}

/** Drop the binary rounding residue of a conversion (55.8 mm -> 0.0558 m, not 0.055799999999999995). */
function clean(value: number): number {
  return Number(value.toPrecision(15));
}

export function lengthToSI(value: number, unit: LengthUnit): number {
  return clean(unit === "mm" ? value / 1000 : value * METRES_PER_INCH);
}

export function fieldFromSI(tesla: number, unit: FieldUnit): number {
  return unit === "mT" ? tesla * 1000 : tesla / TESLA_PER_GAUSS;
}

export function fieldToSI(value: number, unit: FieldUnit): number {
  return clean(unit === "mT" ? value / 1000 : value * TESLA_PER_GAUSS);
}

/** Fixed-point string with at most `maxDecimals` decimals and no trailing zeros. */
export function trimNumber(value: number, maxDecimals: number): string {
  if (!Number.isFinite(value)) return "—";
  const text = value.toFixed(maxDecimals);
  const trimmed = text.includes(".") ? text.replace(/\.?0+$/, "") : text;
  return trimmed === "-0" ? "0" : trimmed;
}

const LENGTH_DECIMALS: Record<LengthUnit, number> = { mm: 3, in: 4 };

/** Length for display and for input fields (resolution 1 µm / 0.0001 in). */
export function formatLength(metres: number, unit: LengthUnit): string {
  return trimNumber(lengthFromSI(metres, unit), LENGTH_DECIMALS[unit]);
}

/** Number to `digits` significant figures; scientific notation outside 1e-3..1e6. */
export function formatSignificant(value: number, digits = 4): string {
  if (!Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  const magnitude = Math.abs(value);
  if (magnitude < 1e-3 || magnitude >= 1e6) {
    return value.toExponential(Math.max(0, digits - 2)).replace("e+", "e");
  }
  const decimals = Math.max(0, digits - 1 - Math.floor(Math.log10(magnitude)));
  return value.toFixed(decimals);
}

/**
 * Relative size below which a number is floating-point rounding residue of
 * the sum it came from, not a field value.
 */
export const ROUNDING_FLOOR = 1e-9;

/**
 * Field value in the display unit, 4 significant figures (8.958 mT, 89.58 G).
 * `scale_T` is the size of the terms the value was summed from; a value below
 * ROUNDING_FLOOR of it is shown as 0 instead of as noise such as 3.7e-17.
 */
export function formatField(tesla: number, unit: FieldUnit, scale_T = 0): string {
  if (Math.abs(tesla) < ROUNDING_FLOOR * scale_T) return "0";
  return formatSignificant(fieldFromSI(tesla, unit), 4);
}

/** Unit of a field gradient that goes with a field unit: T/m with mT, G/cm with G. */
export function gradientUnit(unit: FieldUnit): "T/m" | "G/cm" {
  return unit === "mT" ? "T/m" : "G/cm";
}

export function gradientFromSI(teslaPerMetre: number, unit: FieldUnit): number {
  return unit === "mT" ? teslaPerMetre : teslaPerMetre * 100; // 1 T/m = 100 G/cm, exact
}

/**
 * Field gradient in the unit that goes with the field unit, 4 significant
 * figures. `scale` is the size of the terms it was summed from, as for
 * `formatField`.
 */
export function formatGradient(teslaPerMetre: number, unit: FieldUnit, scale = 0): string {
  if (Math.abs(teslaPerMetre) < ROUNDING_FLOOR * scale) return "0";
  return formatSignificant(gradientFromSI(teslaPerMetre, unit), 4);
}

/** Force in millinewtons, 4 significant figures (78.88 mN). `scale_N` as for `formatField`. */
export function formatForce(newtons: number, scale_N = 0): string {
  if (Math.abs(newtons) < ROUNDING_FLOOR * scale_N) return "0";
  return formatSignificant(newtons * 1000, 4);
}

/** Torque in millinewton metres, 4 significant figures. `scale_N_m` as for `formatField`. */
export function formatTorque(newtonMetres: number, scale_N_m = 0): string {
  if (Math.abs(newtonMetres) < ROUNDING_FLOOR * scale_N_m) return "0";
  return formatSignificant(newtonMetres * 1000, 4);
}

/** A force as a multiple of the ball's weight, 4 significant figures. */
export function formatWeights(newtons: number, weight_N: number, scale_N = 0): string {
  if (!(weight_N > 0)) return "—";
  if (Math.abs(newtons) < ROUNDING_FLOOR * scale_N) return "0";
  return formatSignificant(newtons / weight_N, 4);
}

/** Density: kg/m^3 inside, g/cm^3 shown. */
export function densityFromSI(kgPerCubicMetre: number): number {
  return kgPerCubicMetre / 1000;
}

export function densityToSI(gramsPerCubicCentimetre: number): number {
  return clean(gramsPerCubicCentimetre * 1000);
}

/** Mass: kg inside, g shown. */
export function massFromSI(kilograms: number): number {
  return kilograms * 1000;
}

export function massToSI(grams: number): number {
  return clean(grams / 1000);
}

/** Current in amperes to the milliampere (2.533 A). */
export function formatCurrent(amperes: number): string {
  return Number.isFinite(amperes) ? amperes.toFixed(3) : "—";
}

/** Power in watts, 3 significant figures above 1 W and to the milliwatt below. */
export function formatPower(watts: number): string {
  if (!Number.isFinite(watts)) return "—";
  return Math.abs(watts) >= 1 ? formatSignificant(watts, 3) : trimNumber(watts, 3);
}

/** Current density: A/m^2 inside, A/mm^2 shown. */
export function formatCurrentDensity(amperesPerSquareMetre: number): string {
  return formatSignificant(amperesPerSquareMetre / 1e6, 3);
}
