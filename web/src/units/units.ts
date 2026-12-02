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

const JOULES_PER_ELECTRONVOLT = 1.602176634e-19; // exact (SI 2019)

export function energyFromSI(joules: number): number {
  return joules / JOULES_PER_ELECTRONVOLT;
}

export function energyToSI(electronvolts: number): number {
  return electronvolts * JOULES_PER_ELECTRONVOLT;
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

const SI_PREFIXES: readonly (readonly [number, string])[] = [
  [1e9, "G"],
  [1e6, "M"],
  [1e3, "k"],
  [1, ""],
  [1e-3, "m"],
  [1e-6, "µ"],
  [1e-9, "n"],
  [1e-12, "p"],
  [1e-15, "f"],
];

/** Quantity with an SI prefix chosen so that the number reads between 1 and 1000: 4.21 ns, 100 eV, 2.5 keV. */
export function formatPrefixed(value: number, unit: string, digits = 3): string {
  if (!Number.isFinite(value)) return "—";
  if (value === 0) return `0 ${unit}`;
  const magnitude = Math.abs(value);
  const [scale, prefix] =
    SI_PREFIXES.find(([s]) => magnitude >= s * (1 - 1e-12)) ?? SI_PREFIXES[SI_PREFIXES.length - 1]!;
  return `${Number((value / scale).toPrecision(digits))} ${prefix}${unit}`;
}
