# ADR 0006: windings, the heat limit and the winding spec

Status: proposed with the implementation, 2026-12-03. The choices below were made while building Stage 5 of
[ADR 0003](0003-ball-hold-problem.md) and are open to review; each says what it costs and what the
alternative was.

## Context

Stage 4 found layouts of six and eight coils that hold the ball everywhere in the ball-centre region within
5 A. Its report ended on three points: the current limit binds more than the layout does; the results are
tuned to the lattice they were searched on; and the coils are a placeholder, 200 turns in a 20 mm × 30 mm
section, credited with 1000 ampere-turns that nothing had checked against what copper can carry.

Stage 5 is to end on something that can be built: where the coils go, the dimensions of each winding, its
turns and wire, what the drivers must give, and the scorecard. ADR 0003 gave the inputs: fill factor 0.6
(T8), natural convection with "about 10 W continuous" for the placeholder size (T8), bipolar current drivers
with one channel per coil and a limit of 5 A (T3), the supply voltage open until it can be derived.

Measured figures quoted here are from `engine/scripts/winding_study.py`, from gates G25 to G27 and from the
[validation report](../validation/report.md). The model is in [em-model.md](../em-model.md) §10.

## Decisions

### W-1. Heat is one balance per coil, with a film coefficient that is stated to be an estimate

Copper power of the warm coil = h × surface × rise, the winding at one temperature, the surface the outer
cylinder, the bore and both end faces, the resistance of copper rising 0.393 % per kelvin. Defaults: h =
12 W/(m² K), air at 25 °C, largest rise 40 K. With them the placeholder coil carries 10.25 W (20 °C figure)
without end, which is the estimate of T8, and 4.61 A.

- This is the simplest model that turns "about 10 W for that size" into a rule for any size, which a search
  over sizes needs. It has one uncertain number and the documents, the assumptions dialog and the winding
  panel all say that it has not been measured.
- The heat model is a field of the requests, not a constant, so that a measured coefficient replaces the
  estimate without a code change.
- Price: no gradient inside the winding (a thick winding is warmer in the middle), no heating of one coil
  by its neighbours, no former or mount, and no temperature against time. Each is named in W1 and W2.
- Rejected: a fixed power per coil (10 W). It would not scale with the surface, and the search would then
  prefer small coils for no physical reason. Rejected for now: a thermal network with a core node. Nothing
  to fit it to until a coil is wound.

### W-2. The hold is not refused for heat; it is flagged

The hold solve keeps enforcing the current limit only. A hold within the current limit that would take a
coil above the heat limit is reported with its temperatures and flagged: in the hold panel, per node of a
map, and in the scorecard (`over_temperature`, with the count of such positions).

- Why not a constraint: a second per-coil limit inside the solve would change every result of Stages 2 to 4
  and their gates, and it is unnecessary once coils are wound for their driver (W-3), where the current
  limit implies the heat limit.
- The flag does not change the order of layouts. Among layouts in given windings the ranking stays that of
  ADR 0004 and 0005. In a search over windings no candidate has the flag.
- Price, stated in the UI: in a winding that was not chosen by the rule, "held" can mean "held for a
  while". The layouts of Stage 4 are such: all of them carry the flag at 33 to 73 of 125 positions.

### W-3. A coil is wound for the driver: one continuous current for every coil

The winding rule takes a section and returns turns and a wire gauge: the most turns of one gauge of the
table (AWG 10 to 40) that fit at no more than the largest fill factor and keep the coil within the heat
limit at the driver's continuous current. Every coil is wound for the same current, the current limit of
the hold.

- This is how ampere-turns and heat are treated together, which Stage 4 asked for. The ampere-turns a coil
  may carry are no longer an input (turns × current limit); they follow from its section through the heat
  balance, and the turn count is whatever makes the driver's current limit and the coil's heat limit the
  same statement.
- It keeps T3 as written: one current limit in amperes, the same for all channels. And it makes a scorecard
  mean what it says: held within the limit is held without end.
- "Most turns" because force goes with ampere-turns and the current is fixed. Where the room decides rather
  than the heat, the coil runs cooler than the limit; where the heat decides, the section is not filled.
- An optional ampere-turn budget per coil (at the peak current) caps the turns further, for a driver or a
  supply that is already chosen.
- Price: the wire table makes the turn count move in steps of a gauge (26 % in area), so the objective is
  not smooth in the shape. The search copes (differential evolution, then a polish); gate G27 uses wire of
  any diameter to have a smooth problem with a known answer.
- Rejected: turns per coil as free variables with a per-coil current limit. More variables, a current limit
  per channel, and the same designs at best, since for a given section and heat limit the turn count only
  trades current for voltage.

### W-4. A peak current above the continuous one, for the reserve only

`HoldLimits` gains an optional peak current. The hold must be within the continuous current; the force
reserve is taken within the peak. Default: equal, which is the behaviour of Stages 2 to 4.

- A reserve is needed for moments, to catch the ball, and a coil takes minutes to warm. Asking for the
  reserve within the continuous current sizes the copper for a load it never carries for long.
- The drivers must then give the peak: it is in the driver requirements, with the voltage and the power at
  the peak.
- Price: how long a peak may last is not computed (W2). The studies use 7.5 A, one and a half times the
  continuous current.

### W-5. The winding shape is searched together with the layout

A design is a layout and the shape of its windings as one vector: the variables of ADR 0005 plus inner
radius, radial build and length, each within a range or kept, for all coils or per set of the symmetry.
Each candidate is wound by the rule (W-3) and then scored exactly as in ADR 0005.

- Jointly, not one after the other: the best place for a coil depends on its size (a bigger coil stands
  further out and crowds its neighbours), and the best size depends on where it is.
- Everything of ADR 0005 is reused: placement by standoff (so no shape can enter the keep-out), the bound
  to rank with, the hold map for what is returned, the ordering, the jobs.
- Copper mass and overall size are not in the objective. They are in the winding spec, and the ranges are
  how a size limit is set. The compact study shows the trade: less than half the copper for up to 74 % more
  worst-case power.
- Rejected for now: mass or size as a second objective. It needs a weight between watts and kilograms that
  nobody has stated.

### W-6. The winding spec and the driver requirements are engine results, exportable

`winding_report` gives, per coil, what to wind and what the coil then is, and for the set what the drivers
must give. The API has it as `POST /api/winding/spec` (optionally rewinding the scene by the rule) and in
every result of a search; the UI shows it as a table with one column per group of coils wound alike, and
exports it as CSV (one line per coil, with its place and axis) and as a design file (scene, spec,
scorecard).

- Inductance by a lattice of filaments over the section (Maxwell's formula), since the rate at which the
  ampere-turns can change is what the supply voltage is for. Coils alone, in air.
- A supply voltage is suggested when none is given: the smallest of 12, 24, 36 and 48 V with twice the
  resistive voltage at the peak. Stated as a starting point; the rate a controller needs is Stage 6's.
- Layers and turns per layer are estimates from the fill factor (square packing), to plan a bobbin with.

### W-7. Search and score on more than one lattice

The study script scores every design it returns on two further lattices, and the design the stage ends on
was searched on 7 × 7 × 7 positions and checked on 5³ and 9³. In the UI a search still runs on one lattice
with one finer check.

- Stage 4 showed that results are tuned to their lattice. The design searched on 7³ is 19 % worse on 9³;
  the one searched on 5³ is 34 % worse.
- Price: a search on 7³ takes about twice as long (12 minutes against 6 to 9 on four cores).

## Result

`examples/layouts/eight-coils-wound.json`, with its winding table and design file in `examples/designs/`:
eight identical coils of 76 mm bore, 140 mm outer diameter and 52 mm length, 379 turns of AWG 13 each
(3.0 kg, 0.85 Ω, 12 mH), on eight bipolar channels of 5 A continuous and 7.5 A peak from 24 V. The ball is
held at every position of the 5³, 7³ and 9³ lattices of the ball-centre region within 5 A, at no more than
46.3 W, with a reserve of at least 0.97 × weight and no coil more than 36 K above the air. The figures and
four other designs are in em-model.md §10.

## Open

- **Measure a coil.** Wind one coil of the design, run it at 5 A until it settles, and set the film
  coefficient from its rise. Gate G26 gains that case. Until then every temperature is the model's.
- The reserve within a peak current assumes the peak is short. How short, and what duty, needs the
  temperature against time.
- Mutual heating, the former and the mount; mutual inductance and the driver's voltage in a transient;
  whether the supply rate is enough is for the dynamics of Stage 6.
- Mass, size and cost as objectives.
