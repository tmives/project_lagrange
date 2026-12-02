import type { Scene } from "../api/types";
import { useParticleClock } from "../state/particleClock";
import { useApp } from "../state/store";
import { energyFromSI, formatPrefixed, formatSignificant, lengthFromSI } from "../units/units";
import { REDUCED_ACCURACY_COLOR } from "./colormaps";
import { cachedNote, sourceText } from "./legendText";
import { endSummary, timeScale } from "./particles";

const SPEED_OF_LIGHT = 299792458; // m/s, exact

/** Flight time the animation has shown so far. */
function FlightClock({ speed_m_per_s }: { speed_m_per_s: number }) {
  const path_m = useParticleClock((s) => s.path_m);
  return <>{formatPrefixed(path_m / speed_m_per_s, "s", 3)}</>;
}

/**
 * What the moving dots are: which particle at which energy, how much the
 * animation slows the flight down, where the particles ended, and how far
 * the field they were followed in is from the field itself.
 */
export function ParticleLegend({ scene, showSource }: { scene: Scene; showSource: boolean }) {
  const particles = useApp((s) => s.results.particles);
  const view = useApp((s) => s.view.particles);
  const source = useApp((s) => s.view.slice.source);
  const species = useApp((s) => s.particleModel?.species);
  const lengthUnit = useApp((s) => s.units.length);

  const data = particles.data;
  if (!data) {
    return (
      <div className="legend-block" data-testid="legend-particles">
        <div className="legend-title">Particles</div>
        <p className={particles.status === "error" ? "badge error" : "hint"} data-testid="legend-particles-state">
          {particles.status === "error" ? `No particles shown: ${particles.error}` : "Computing…"}
        </p>
      </div>
    );
  }

  const header = data.header;
  const { particle, stats, compute, active_coil_ids: active } = header;
  const named = species?.find((s) => s.charge_C === particle.charge_C && s.mass_kg === particle.mass_kg);
  const length = (metres: number) => `${formatSignificant(lengthFromSI(metres, lengthUnit), 3)} ${lengthUnit}`;
  const lightFraction = header.speed_m_per_s / SPEED_OF_LIGHT;
  const ends = endSummary(header, length(header.path_length_m));
  const strongest = stats.B_mag_max_T ?? 0;
  const shortened = header.path_length_m < header.path_length_requested_m;

  return (
    <div className="legend-block" data-testid="legend-particles" aria-busy={particles.status === "loading"}>
      <div className="legend-title" data-testid="legend-particles-title">
        Particles · {named?.name.toLowerCase() ?? "custom"}, {formatPrefixed(energyFromSI(particle.kinetic_energy_J), "eV")}
      </div>
      {showSource && (
        <div className="legend-source" data-testid="legend-particles-source">
          {sourceText(scene, source, active)}
        </div>
      )}

      {active.length === 0 || strongest === 0 ? (
        <p className="badge info" data-testid="legend-particles-state">
          {active.length === 0 ? "No active sources" : "The field is zero here"}: particles fly straight.
        </p>
      ) : null}
      <dl className="arrow-scale" data-testid="legend-particles-facts">
        <dt>Speed</dt>
        <dd data-testid="legend-particles-speed">
          {formatPrefixed(header.speed_m_per_s, "m/s")}
          {lightFraction >= 0.01 ? ` (${formatSignificant(lightFraction * 100, 2)} % of c)` : ""}
        </dd>
        {header.gyroradius_min_m !== null && header.gyroperiod_min_s !== null && (
          <>
            <dt>Tightest orbit</dt>
            <dd data-testid="legend-particles-orbit">
              {length(header.gyroradius_min_m)} radius, {formatPrefixed(header.gyroperiod_min_s, "s")} a turn
            </dd>
          </>
        )}
        <dt>Slowed down</dt>
        <dd data-testid="legend-particles-timescale">
          1 s shows {formatPrefixed(timeScale(header, view.speed), "s")}
        </dd>
        <dt>Shown so far</dt>
        <dd data-testid="legend-particles-clock">
          <FlightClock speed_m_per_s={header.speed_m_per_s} />
          {view.playing ? "" : " (paused)"}
        </dd>
      </dl>

      <div className="legend-keys">
        <div>
          <span className="swatch dot" style={{ background: "#ffb454" }} /> particle, with its trail
        </div>
        {header.n_reduced_accuracy > 0 && (
          <div>
            <span className="swatch dot" style={{ background: `rgb(${REDUCED_ACCURACY_COLOR.join(",")})` }} /> reduced
            accuracy (near copper)
          </div>
        )}
        {ends.length > 0 && <div data-testid="legend-particles-ends">{ends.join(" · ")}</div>}
        {header.n_particles < header.n_requested && (
          <div data-testid="legend-particles-missing">
            {header.n_requested - header.n_particles} of {header.n_requested} not released: no start point outside the
            windings and inside the workspace
          </div>
        )}
        {shortened && (
          <div data-testid="legend-particles-shortened">
            followed for {length(header.path_length_m)} of path only, to keep this many positions manageable
          </div>
        )}
        {stats.n_checked > 0 && strongest > 0 && (
          <div data-testid="legend-particles-error">
            followed in an interpolated field: within{" "}
            {formatSignificant(Math.max((stats.interpolation_error_T / strongest) * 100, 0.01), 1)} % of the strongest
            field
          </div>
        )}
      </div>
      <div className="legend-meta" data-testid="legend-particles-meta">
        {header.n_particles} particle{header.n_particles === 1 ? "" : "s"} · {header.n_vertices} positions ·{" "}
        {formatSignificant(compute.elapsed_ms, 2)} ms
        {cachedNote(compute, active)}
      </div>
    </div>
  );
}
