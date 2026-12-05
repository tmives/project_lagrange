// The Control view's readout: what the coils of a hold draw, as the panel
// shows it. Pure functions of the scene and of a hold response.
import type { HoldCoil, HoldResponse, Scene } from "../api/types";
import { formatCurrent, formatPower, formatSignificant, trimNumber } from "../units/units";

const NONE = "—";
/** A winding without a steady temperature: its voltage and power grow without end. */
const RUNAWAY = "∞";

export interface PlantRow {
  id: string;
  name: string;
  /** False: the coil is disabled, and carries and draws nothing. */
  driven: boolean;
  /** Command current [A], signed. */
  current: string;
  /** Voltage across the warm winding [V], signed like the current. */
  voltage: string;
  /** Power in the warm winding [W]. */
  power: string;
  /** |current| as a share of the current limit, 0 to 1; null without a current. */
  load: number | null;
  overLimit: boolean;
  overTemperature: boolean;
}

export interface PlantReadout {
  rows: PlantRow[];
  /** Sum of the magnitudes of the coil currents [A]. */
  totalCurrent: string;
  /** Power in the warm windings of all coils [W]. */
  totalPower: string;
  /** The same at the resistance of 20 °C [W]. */
  totalPower20: string;
  /** Largest magnitude of a coil voltage [V]. */
  largestVoltage: string;
  /** "2.533 A of 5 A". */
  peakCurrent: string;
  peakOver: boolean;
  /** "34.1 °C: +14.1 K of +60 K". */
  hottest: string;
}

/** A warm figure of a coil: a number, "∞" where the coil carries a current that gives it no steady temperature. */
function warm(coil: HoldCoil, value: number | null | undefined, format: (v: number) => string): string {
  if (coil.current_A === null) return NONE;
  return value == null ? RUNAWAY : format(value);
}

function total(hold: HoldResponse, value: number | null | undefined, format: (v: number) => string): string {
  if (!hold.solved) return NONE;
  return value == null ? RUNAWAY : format(value);
}

const volts = (v: number) => formatSignificant(v, 3);

/** The rows and the totals of the Control panel for `hold`, with the coils named as in `scene`. */
export function plantReadout(scene: Scene, hold: HoldResponse): PlantReadout {
  const names = new Map(scene.coils.map((c) => [c.id, c.name || c.id]));
  const limit = hold.limits.max_current_A;
  const rows = hold.coils.map((coil): PlantRow => ({
    id: coil.coil_id,
    name: names.get(coil.coil_id) ?? coil.coil_id,
    driven: coil.used,
    current: coil.current_A === null ? NONE : formatCurrent(coil.current_A),
    voltage: warm(coil, coil.warm_voltage_V, volts),
    power: warm(coil, coil.warm_power_W, formatPower),
    load: coil.current_A === null ? null : Math.min(Math.abs(coil.current_A) / limit, 1),
    overLimit: coil.over_limit,
    overTemperature: coil.over_temperature,
  }));
  const peak = hold.max_current_A;
  const rise = hold.max_temperature_rise_K;
  return {
    rows,
    totalCurrent: total(hold, hold.total_current_A, formatCurrent),
    totalPower: total(hold, hold.total_warm_power_W, formatPower),
    totalPower20: hold.total_power_W === null ? NONE : formatPower(hold.total_power_W),
    largestVoltage: total(hold, hold.max_warm_voltage_V, volts),
    peakCurrent: `${peak === null ? NONE : formatCurrent(peak)} A of ${trimNumber(limit, 3)} A`,
    peakOver: peak !== null && peak > limit * (1 + 1e-9),
    hottest:
      rise === null
        ? hold.over_temperature
          ? "no steady temperature"
          : NONE
        : `${(hold.heat.ambient_C + rise).toFixed(1)} °C: +${rise.toFixed(1)} K of +${trimNumber(hold.heat.max_rise_K, 1)} K`,
  };
}
