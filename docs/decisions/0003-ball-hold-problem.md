# ADR 0003: problem definition for holding a magnetic ball

Status: accepted, 2026-12-02. Tyler accepted the four corrections in the next section. The values under
"Decisions" are the defaults proposed in the coil optimisation plan (a Project Lagrange planning document of
2026-12-02, kept outside this repository), adopted unchanged. Each is an editable setting, not a constant in
the code.

## Context

FluxLab's next purpose after field visualisation is to design coil arrangements that hold a neodymium ball
at any position in a work area. The work is staged, and this ADR is Stage 0: it fixes what is to be solved
before anything is built. It adds no code.

| Stage | Adds |
|---|---|
| 1 | Field gradient, a magnetic-sphere target, and the force and torque on it (the roadmap's V0.2) |
| 2 | Hold solve: the coil currents for one ball position, with copper power |
| 3 | Maps of the hold solve over the work area, and a scorecard for a layout |
| 4 | Search over coil positions and axes |
| 5 | Search over winding shape, then turns and wire gauge |

The closed-loop controller that makes a hold stable comes after these (roadmap V0.4–V0.5).

## Corrections to the original goals

The request was to find coil positions, then coil attributes including wire gauge and turns, then the
currents that keep the ball at each position. Four points changed.

**C1. A hold is a balance point, and its instability is reported.** For a ball position there are currents
that make the magnetic force cancel the weight. No arrangement of steady currents makes that balance stable
(Earnshaw's theorem): the ball falls away along at least one direction, within tens of milliseconds for the
hardware considered here. "Hold" in FluxLab therefore means zero net force, not a ball that stays in place
without feedback. Every hold result carries the stiffness at the point (the unstable direction and its time
constant) and the force the coils have in reserve, and a layout is judged on those as well as on power.
Without them a search returns layouts that balance on paper and cannot be controlled.

**C2. The current solve comes first.** A layout is scored by solving the currents at many positions, so the
order of work is current solve, layout score, layout search. Coil attributes are searched together with coil
positions, not after them, because a larger coil further away and a smaller one closer are alternatives.

**C3. Turns and wire gauge are derived last.** The field depends on each coil's ampere-turns NI and on its
winding section. So does the copper power: P = (NI)² · ρ_cu · 2π R_mean / (k · A), for section area A, mean
radius R_mean and fill factor k. Neither the turn count nor the wire diameter appears in it. The design
variables are therefore the section geometry and the ampere-turns, under a heat limit. Turns and gauge are
then chosen to suit the driver: they set its voltage and current, and how fast the ampere-turns can change
for a given supply voltage.

**C4. Free and commanded orientation are separate modes.** A ball that is free to turn aligns its moment
with the local field within a fraction of a second. Letting it turn as it moves and commanding its direction
are different problems with different coil requirements (T2).

## Decisions

| # | Decision | Value | First needed |
|---|---|---|---|
| T1 | Target | Neodymium sphere, 12.7 mm (1/2 in) diameter, grade N42: remanence Br = 1.30 T, density 7.5 g/cm³. That gives a moment of 1.11 A·m², a mass of 8.0 g and a weight of 79 mN | Stage 1 |
| T2 | Orientation policy | Free by default: the ball turns with the field as it moves. Commanded direction is a second mode | Stage 2 |
| T3 | Minimum field at the ball | \|B\| ≥ 0.5 mT | Stage 2 |
| T4 | Electrical limits | 5 A peak per coil (the placeholder of decision D7), either sign, so drivers are bipolar. Supply voltage not set | Stage 2; voltage by Stage 5 |
| T5 | Work area | The ball's centre may be anywhere in the workspace box shrunk on every face by the ball radius plus 3 mm (±41.45 mm for the default 4 in workspace). No part of a winding may be inside the workspace box grown by 5 mm (±55.8 mm). No side is reserved for access and there is no outer envelope. Gravity is along −Z | Stage 3 |
| T6 | Objective | Lowest worst-case hold power over the ball-centre region, with the current limit, the field floor and a force reserve of 0.5 × the ball's weight in every direction met at every position | Stage 3 |
| T7 | Coil counts and symmetry | Study 6 and 8 coils. Coils are identical. No symmetry is imposed | Stage 4 |
| T8 | Heat limit | Natural convection, about 10 W continuous per coil of the placeholder size. This is a rough estimate, to be replaced by a measurement | Stage 5 |
| T9 | Wire | Standard AWG table, fill factor 0.6 | Stage 5 |
| T10 | Bench checks | A scale test of the force on the ball under one wound coil against current, before wire is bought for a full design. A Hall-probe scan of a wound coil (gate G10) | Stage 1 onward |

## What the terms mean

**Target.** A uniformly magnetised sphere in the field of sources outside it feels exactly the force and
torque of a point dipole at its centre: F = ∇(m·B) with m held fixed, torque = m × B, and \|m\| = Br·V/μ0.
The coil fields are millitesla, far below the ball's coercivity, so \|m\| does not change. Carrying the
weight needs a field gradient of ρ·g·μ0/Br = 0.071 T/m along the moment, whatever the ball's size.

**Orientation modes.** In the free mode the moment is taken parallel to B at the ball. The force is then
\|m\|·∇\|B\|, which is not linear in the currents, and the hold is a small nonlinear solve. In the commanded
mode the user gives a direction, B at the ball is required to lie along it, and the force equations are
linear in the currents. The floor on \|B\| (T3) serves both: at a field null the ball has no preferred
direction, and a weak field lets Earth's field (25–65 µT, not modelled) steer it.

**Hold solve.** For a ball position: the coil currents that give zero net force (magnetic plus weight) with
\|B\| at or above the floor and every current within its limit, and among those the currents with the least
total copper power.

**Stiffness.** K is the second derivative with respect to ball position of U = −\|m\|·\|B\| + M·g·z, at fixed
currents, the ball staying aligned with the field. This is the same in both modes, because the ball is free
to turn in both. In current-free space ∇²\|B\| ≥ 0, so trace K = −\|m\|·∇²\|B\| ≤ 0 and K always has an
eigenvalue that is not positive. A hold result reports the most negative eigenvalue λ, its direction, and
the fall-away time constant √(M/\|λ\|).

**Force reserve.** The largest f such that, for every direction, currents within the limits and above the
field floor give a net force of magnitude f in that direction at that position, in the solve's orientation
mode. In the free mode this counts force obtained by tilting the field so that the ball turns.

**Force authority.** The force per ampere of each coil with the moment direction frozen. It is what the
coils can do faster than the ball can turn, and it is reported next to the reserve.

**Ball-centre region and keep-out.** Both are derived from the scene's workspace as in T5. They constrain
the hold maps and the layout search. They are not rules about which scenes are valid.

**Objective.** For each layout, take the hold power at every position of the ball-centre region and keep
the largest. The best layout has the smallest such value, among layouts that meet the current limit, the
field floor and the force reserve at every position.

## Consequences

- **Stage 1 can start.** It needs T1 and the existing conventions only (Z up, SI, gravity along −Z with
  g = 9.80665 m/s²).
- **Earnshaw's theorem becomes a test.** Stage 2 gates on trace K ≤ 0 at every solved point.
- **The coil count is a result.** A point offers eight independent field quantities (three of B, five of its
  gradient). The free mode asks for three force equations and the field floor. The commanded mode adds two
  equations for the field's direction. Free is the default because six coils then balance the ball at every
  position tried, and six coils in the commanded mode do not (see "Evidence"). Stage 3 shows where a chosen
  count fails.
- **The 5 A limit is tied to the placeholder winding.** Stages 2 to 4 keep the coil fixed at 200 turns, so
  5 A is 1000 ampere-turns per coil. From Stage 5 a design is limited by ampere-turns and heat, and 5 A
  returns as a driver limit when turns and gauge are derived (C3).
- **The heat and current limits are close.** A placeholder coil (0.48 Ω at fill 0.6 and 20 °C) dissipates
  12 W at 5 A, above the 10 W of T8, which corresponds to 4.6 A continuous. Until Stage 5 the hold solve
  enforces the current limit and reports power.
- **The workspace keeps its meaning.** It stays the region of interest (ADR 0001) and does not restrict
  where coils may be placed or where B is evaluated. The Helmholtz and anti-Helmholtz presets put windings
  inside the keep-out; they remain valid scenes for field views and would be reported as violating it.
- **D7's 5 A is now also the default limit of the hold solve.** The presets' 3 A command current and the
  no-background-field default are unchanged.
- **Accuracy statements do not carry over.** The 1e-4 target (D5) is for B. The gradient and the force get
  their own gates in Stage 1, and nothing here claims an accuracy for them.
- **New assumptions arrive with Stage 1** and go into `fluxlab_engine.assumptions`: the point-dipole target,
  no effect of the ball's field on the coil currents (A3), and no steel near the ball (A2). Steel within
  about 10 cm adds a force that the vacuum model does not see.

## Not settled here

- **Supply voltage** (T4), needed by Stage 5.
- **Access openings and an outer envelope** (T5). The default has neither.
- **A measured heat limit** (T8).
- **Which sense of force T6's reserve uses.** The plan does not say. This ADR takes the solve mode's own
  sense (see "Force reserve"), because the frozen-moment sense fails at the centre of the six-coil cube for
  any currents: there the coils' force on a ball of fixed direction spans at most two directions. To be
  confirmed when Stage 2 produces both figures.
- **How to rank layouts that miss a limit somewhere.** T6 defines "best" among layouts that meet every
  limit. The six-coil cube preset does not (see "Evidence"), and Stage 4 compares against it, so the
  Stage 3 scorecard has to define the comparison. Settled in [ADR 0004](0004-maps-and-scorecard.md), S3 and
  S4: such a layout is ranked on the same worst-case power, and flagged.

## Evidence

The figures below come from a scratch calculation on the engine at `72c4cd5`, with gradients by finite
differences. It is not in this repository and no gate covers it; Stage 2 turns the centre figures into a
regression anchor. Ball as in T1, the six-coil cube preset as it ships, ball centre on a 5 × 5 × 5 grid
over ±40 mm.

| Case | Positions solved | Peak coil current | Total copper power | Fall-away time constant |
|---|---|---|---|---|
| Centre, B = 0.5 mT up | 1 of 1 | 2.5 A | 5.5 W | 57 ms |
| Grid, free mode, \|B\| ≥ 0.5 mT | 125 of 125 | median 3.4 A, worst 6.5 A | median 9 W, worst 46 W | 10–69 ms |
| Grid, moment commanded vertical, B = 1 mT | 101 of 125 | median 15 A | median 140 W | 3–78 ms |

In the free mode 103 of the 125 positions are within 5 A. The free-mode figures are the best of twelve local
solves per position, so they are upper bounds. The commanded case fixed the field's magnitude as well as its
direction, which is six equations for six coils. The force reserve of T6 was not evaluated.
