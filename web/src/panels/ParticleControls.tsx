import { PARTICLE_COUNT, PARTICLE_ENERGY_EV, PARTICLE_SPEEDS, type ParticleView, useApp } from "../state/store";
import { Row } from "../ui/fields";
import { NumberInput } from "../ui/NumberInput";
import { trimNumber } from "../units/units";
import type { TrailName } from "../viz/particles";

/** Energy as typed: plain digits, as many as were given. */
function formatEnergy(electronvolts: number): string {
  return String(Number(electronvolts.toPrecision(6)));
}

/** Settings of the particle animation: what is released where, and how it is played. */
export function ParticleControls() {
  const particles = useApp((s) => s.view.particles);
  const species = useApp((s) => s.particleModel?.species) ?? [];
  const { setParticleView } = useApp.getState();

  return (
    <>
      <h2>Particles</h2>
      <label className="check">
        <input
          type="checkbox"
          checked={particles.visible}
          onChange={(e) => setParticleView({ visible: e.currentTarget.checked })}
          data-testid="particles-visible"
        />
        Show moving particles
      </label>
      <div className="button-row">
        <button
          type="button"
          onClick={() => setParticleView({ playing: !particles.playing })}
          disabled={!particles.visible}
          aria-pressed={!particles.playing}
          data-testid="particles-play"
        >
          {particles.playing ? "Pause" : "Play"}
        </button>
        <button
          type="button"
          onClick={() => setParticleView({ randomSeed: particles.randomSeed + 1 })}
          disabled={!particles.visible}
          title="Release other particles: new random start points and directions"
          data-testid="particles-reseed"
        >
          New particles
        </button>
      </div>
      <Row label="Particle">
        <select
          value={particles.species}
          onChange={(e) => setParticleView({ species: e.currentTarget.value })}
          data-testid="particles-species"
        >
          {species.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </Row>
      <Row label="Energy" unit="eV">
        <NumberInput
          label="Kinetic energy of each particle (eV)"
          testId="particles-energy"
          value={particles.energy_eV}
          format={formatEnergy}
          step={10}
          validate={(v) =>
            v >= PARTICLE_ENERGY_EV.min && v <= PARTICLE_ENERGY_EV.max
              ? null
              : `Between ${PARTICLE_ENERGY_EV.min} and ${PARTICLE_ENERGY_EV.max.toExponential(0).replace("e+", "e")}`
          }
          onCommit={(energy_eV) => setParticleView({ energy_eV })}
        />
      </Row>
      <Row label="Start from">
        <select
          value={particles.seeding}
          onChange={(e) => setParticleView({ seeding: e.currentTarget.value as ParticleView["seeding"] })}
          data-testid="particles-seeding"
        >
          <option value="workspace">Workspace</option>
          <option value="slice">Slice plane</option>
          <option value="probe">Probe point</option>
        </select>
      </Row>
      <Row label="Count">
        <NumberInput
          label="Number of particles"
          testId="particles-count"
          integer
          value={particles.count}
          format={(v) => trimNumber(v, 0)}
          step={10}
          validate={(v) =>
            v >= PARTICLE_COUNT.min && v <= PARTICLE_COUNT.max
              ? null
              : `Between ${PARTICLE_COUNT.min} and ${PARTICLE_COUNT.max}`
          }
          onCommit={(count) => setParticleView({ count })}
        />
      </Row>
      <Row label="Speed">
        <select
          value={particles.speed}
          onChange={(e) => setParticleView({ speed: Number(e.currentTarget.value) })}
          data-testid="particles-speed"
        >
          {PARTICLE_SPEEDS.map((speed) => (
            <option key={speed} value={speed}>
              × {speed}
            </option>
          ))}
        </select>
      </Row>
      <Row label="Trail">
        <select
          value={particles.trail}
          onChange={(e) => setParticleView({ trail: e.currentTarget.value as TrailName })}
          data-testid="particles-trail"
        >
          <option value="off">Off</option>
          <option value="short">Short</option>
          <option value="long">Long</option>
        </select>
      </Row>
      <p className="hint">
        Charged particles moving under the magnetic force q v × B of the coils chosen under “Field of”, in vacuum, with
        no electric field. They start in random directions, stop at a winding or at the workspace boundary, and are
        released again from where they started.
      </p>
    </>
  );
}
