# ADR 0003: Particle animation

Status: proposed, 2026-12-01. Number 0002 is taken by the field-line ADR, which is in review separately; this
ADR does not depend on it.

## Context

After slices, arrows and field lines, the next field view is motion: charged particles moving in the field of
the coils, in the manner of Falstad's 3D vector-field applets. It is a view of the field, on the same footing
as arrows. It is not a step toward a plasma or beam simulation, and it says nothing about forces on magnetic
objects, which remain outside V0.1.

ADR 0001 fixes the constraints: the browser computes no physics (D2), the wire is SI, every result carries its
validity, and the server holds no state apart from the basis cache.

## Physical model

| # | Assumption | Stops holding when |
|---|---|---|
| P1 | Test particles: each moves in the field of the coils alone. No force between particles, no effect on the field, no collisions, no radiation. | Dense beams and plasmas. |
| P2 | The only force is the magnetic part of the Lorentz force, F = q v × B. No electric field, no gravity. Speed and kinetic energy are constant. | Electrodes or charged surfaces nearby; time-varying currents (induced E); particles slow or heavy enough for gravity to matter. |
| P3 | Vacuum bounded by matter: a particle is followed inside the workspace and removed where it leaves it or reaches a winding, energised or not. | Gas in the way; walls and fixtures not in the scene. |
| P4 | Along a path the field is interpolated on a lattice (32 cells along the longest side). | Close to a winding (flagged); long paths through a field null (chaotic). |
| P5 | Particles start at the chosen points, in directions spread evenly over the sphere, all with one kinetic energy. Momentum is relativistic. | A real source, which has a direction and an energy spread. |

The same table is served by `GET /api/particles/model` and shown in the Assumptions dialog; the source is
`fluxlab_engine.analysis.particles.ASSUMPTIONS`.

**Particle.** Charge q [C], rest mass m [kg], kinetic energy T [J]. The UI offers the electron (default,
100 eV), the positron and the proton, with q and m taken from CODATA through SciPy on the server, and takes the
energy in electronvolts. With E₀ = m c², the engine uses γ = 1 + T/E₀, p c = √(T (T + 2 E₀)), v = p c² / (γ E₀).
A 100 eV electron moves at 5.93 × 10⁶ m/s (2 % of c) and has a rigidity p/|q| of 3.37 × 10⁻⁵ T m, which is a
gyroradius of 3.8 mm in the 8.96 mT at the centre of the default coil, comparable with the bore. That is why
it is the default: its orbits are visible at the scale of the coils.

**Equation of motion.** Because the force does no work, the path depends only on the field, the sign of the
charge and the rigidity. With u the unit tangent and s the path length:

    dx/ds = u,    du/ds = (q/p) u × B(x),    t = s / v.

The engine integrates in s, so one integration serves any particle of the same rigidity, and time is a
relabelling of path length.

## Decisions

| # | Decision | Choice |
|---|---|---|
| D1 | Where paths are computed | In the engine, on the server. The browser receives finished paths and plays them back; it interpolates between stored positions and knows no physics. |
| D2 | Field along a path | Trilinear interpolation of B sampled at the nodes of a lattice over the traced box, through the basis cache. |
| D3 | Integrator | Per step: half a step along u, rotate u about B at the midpoint by the exact gyration angle, half a step along the new u. Second order, time-reversible, speed conserved to rounding, exact gyration phase in a uniform field. |
| D4 | Step size | Stored positions at most 0.4 rad of gyration apart where the field is strongest, and at most one lattice pitch; integration steps at most 0.15 rad. If that needs more positions than a response may carry, the path is cut short, never drawn coarser. |
| D5 | Where a particle stops | At the faces of the box (the last position lies on the face), at the surface of any winding in the scene (found by bisection), or after the requested path length (the UI asks for 8 times the longest side of the workspace). |
| D6 | Which windings are solid | All of them, including coils that are disabled or left out of a per-coil view. Field masks cover contributing coils only (ADR 0001); matter stops a particle whether or not it carries current. |
| D7 | Validity | A position is flagged as reduced accuracy when any corner of its lattice cell is a flagged or in-winding sample of a contributing coil. Each result also reports the largest difference found between the interpolated field and the field itself. |
| D8 | Playback | Each particle repeats its own path from its own start point, each at a different point of its cycle, so the picture is a steady stream. "New particles" changes the random seed. |
| D9 | Wire format | Ragged binary frame: positions, a per-position mask, uint32 offsets per particle, and the reason each stopped. SI: `charge_C`, `mass_kg`, `kinetic_energy_J`. |

### D1: why not integrate in the browser

A browser integrator would be the second physics implementation that ADR 0001 rules out, and it would need the
field on the client. Computing paths on the server costs one request per change of scene or particle, about
0.1 s once the lattice is cached (below), and keeps playback, pausing, speed and trails free of any request.

### D2: why a lattice, and how good it is

Evaluating the quadrature at every integration step is too slow: 200 particles take some 30 000 steps, each
needing the field at a new point, which measures 2.7 s for the single coil and 3.9 s for the six-coil cube. No
cache helps, because a change of current moves every point. On a lattice the field is computed once per coil
and box, cached as a basis, and any change of current, polarity or enabled state is a re-weighting.

The lattice has 32 cells along the longest side of the box (3.2 mm pitch in the 4 in workspace) and is sampled
with a looser quadrature than displayed values (tolerance 1e-4 with fewer nodes close to the copper), because
interpolation, not quadrature, limits its accuracy. Measured on the five presets, at points between the nodes
and away from flagged cells, the interpolated field is within 0.1–0.25 % of the strongest field in the box; the
error falls with the square of the pitch (tested). Each response carries this measurement for its own scene
(`stats.interpolation_error_T` over `stats.n_checked` points), and the legend shows it.

The tracer takes any function of position as its field, so the tabulated field of the field-line work can
replace the lattice later without touching the integrator.

### D3, D4: accuracy of a path

The integrator is tested against closed forms: gyroradius, sense of rotation by charge sign, helix pitch,
constant speed, straight flight without field, time reversal, second-order convergence in a smooth field, and
the turning point of a magnetic mirror from conservation of the magnetic moment.

On the presets, with the default 100 eV electron, the default settings agree with an integration eight times
finer to a median of 1.5–10 µm per path. That holds where motion is regular, a helix following a field line.
Where a particle passes a field null (anti-Helmholtz, opposing pair, cube in gradient mode) motion is
chaotic: in the cube, about one path in five differs by more than 1 mm from the finer integration, and the
longest-lived ones differ by centimetres. This is a property of the motion, not a defect to be tuned away: the
0.1–0.25 % interpolation error has the same effect. Such a path shows the kind of motion the field produces,
not where a particular particle would be found.

### D5, D6: boundaries

The traced box is the workspace. Enlarging the workspace follows particles further; there is no separate
setting. A coil without winding volume (a single filament) stops nothing.

Start points that fall inside a winding or outside the box are drawn again, so the requested count is the
number of particles shown, unless every candidate is rejected (a point source placed inside the copper), in
which case the result says how many were not released.

### D8: what the animation shows

Playback is slowed by about nine orders of magnitude: at speed ×1 a particle crosses the workspace in 4 s, so
for the default electron one second of animation shows about 4 ns of flight. The legend states this scale and
the flight time shown so far. All particles have the same speed, so their relative timing is true; the
re-release of a particle at its start point is a looping device, not a physical event.

## Consequences

- New engine modules `analysis/lattice.py` and `analysis/particles.py`; new endpoints
  `POST /api/compute/particles` and `GET /api/particles/model`; `uint32` arrays in binary frames.
- A first request for a scene samples the lattice: about 0.3 s for the opposing pair, 0.5 s for the six-coil
  cube, 0.9 s for the single coil and 1.3 s for the Helmholtz pairs, whose windings lie inside the workspace.
  With the lattice cached, a request for 200 particles takes 0.1 s (0.25 s for the Helmholtz pair), and one for
  2000 particles in the single-coil scene 0.3 s.
- Limits: 2000 particles, 2048 positions per particle, 1 000 000 positions per response.
- No new validation gate. The particle view inherits the field gates through the basis cache; its own tests
  are unit tests of the lattice and the integrator.

## Not done

- Electric fields, gravity, collisions, space charge.
- A directed source (a beam with a direction and a spread), and a "follow B" tracer mode in which massless
  markers drift along field lines.
- Colour by speed or energy: both are constant under P2.
- Server-side cancellation: as for the other views, a superseded request is aborted by the client and runs to
  completion on the server.
