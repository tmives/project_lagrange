# ADR 0005: the layout search, the job channel and scene files

Status: proposed with the implementation, 2026-12-03. The choices below were made while building Stage 4 of
[ADR 0003](0003-ball-hold-problem.md) and are open to review; each says what it costs and what the
alternative was.

## Context

Stage 3 gives a coil layout a scorecard. Stage 4 searches for layouts with a better one: where to put six or
eight coils, and how to turn them, so that the ball is held everywhere in the ball-centre region within the
current limit, with a force reserve of half its weight, at the lowest worst-case copper power (T6).

Two things listed as gaps since V0.1 had to exist first. A search runs for minutes, so it needs a way to
run in the background, report progress and be cancelled; and its results are scenes, so scenes need to be
saved and opened as files.

Measured figures quoted here are from `engine/scripts/layout_study.py` (the searches), from the
[validation report](../validation/report.md) and from gates G22 to G24.

## Decisions

### L1. A layout is a vector of variables, and every vector is an allowed placement

A coil is described by where it is seen from the workspace centre and how it is turned: the direction to its
centre (two numbers), the tilt of its axis away from that direction (two angles, zero for a coil that faces
the centre) and its standoff, the gap between its winding and the coil keep-out. Its distance from the
centre is not a variable. The coil sits on its ray as close as its standoff and the access openings allow.

- No winding is inside the keep-out or an opening for any value of the variables, so the search has no
  constraint to learn there, and a standoff of zero, a coil touching the keep-out, is on the boundary of the
  variables' box where a search finds it. With position and axis as variables, most random layouts would
  have a coil inside the workspace.
- What is left to the search is that windings do not run into each other. That is a penalty (L6).
- The tilt is limited (60° unless set). A coil turned edge-on to the workspace is of little use and the
  description breaks down at 90°.
- Price: a coil cannot be placed where its ray passes through an opening it does not surround. Such a
  vector is scored as not placeable.
- Rejected: position and axis as variables with penalties for the keep-out. Tried first; most of the
  search's effort went into getting out of the workspace.

### L2. Symmetry is a choice of the search

With a symmetry the coils come in sets that the symmetry maps onto each other, and one coil of each set
carries the variables: a mirror plane (pairs), two mirror planes (fours), or a turn about the vertical by a
half, a third or a quarter (rings of two, three or four), optionally with one or two coils on the vertical.
The six-coil cube is the quarter turn with two coils on the vertical; the eight corner coils are the quarter
turn, or the two mirror planes.

T7 says no symmetry is imposed. It is not: "none" is one of the choices, and the result of a symmetric
search can be refined without symmetry (it is one of the layouts a search of the scene starts from). But a
symmetric search is the default in the UI, for cost. Eight free coils are 40 variables and 125 positions
to solve per layout; with the quarter turn they are 10 variables, and 35 positions, since a layout with a
symmetry that maps the lattice onto itself holds at a position exactly when it holds at its images. The
vertical is the one direction the problem itself singles out (gravity), so the symmetries offered keep it.

- Price: a layout without one of the offered symmetries is found only by the refinement, which starts
  close to a symmetric one.
- A third turn does not map a cubic lattice onto itself, so it saves variables and not positions.

### L3. Coils are identical unless the scene says otherwise

By default every coil of a search has the winding of the scene's first coil (T7). With the option off, coil
k has the winding of the scene's k-th coil, and the coils of a symmetric set share the winding of the first
of the set. The winding itself is Stage 5's to search.

### L4. An access opening is a square passage from a face outward

The search keeps windings out of a square passage of a given width from the middle of any of the six faces
of the workspace outward. A coil may surround it: the passage may run through a bore. T5 sets no opening,
so the default is none.

- Rejected for now: openings of other shapes or off-centre, and an outer envelope. Nothing asks for them yet.

### L5. The search ranks with a bound on the hold; the hold map scores what it returns

A scorecard takes about 20 s. A search needs thousands of layouts. The search therefore uses a bound on the
hold that solves all positions of a layout together with array arithmetic (`analysis/quickhold.py`): convex
solves over a set of field directions, then an iteration that uses the force on a free ball being
homogeneous of degree one in the currents, then a continuation in the current limit where the least-power
hold is over it. One layout of eight coils takes about 0.1 s.

- It is a bound in one direction. Every hold it reports is an explicit set of currents that balances the
  ball within the limits, checked to the tolerance of the hold solve. So a position it counts as held is
  held, at no more than the power it gives. It can miss a hold, most often one with several coils at the
  current limit.
- The layouts a search returns are placed with the engine's exact clearances and scored by `hold_map`, the
  call behind the layout score of a scene, with the reserve and the jumps. The scorecard of a result is the
  scorecard of its scene (gate G24), and nothing a user is told about a result rests on the bound.
- Price: the best-so-far figures shown while a search runs are the bound's, and can be worse than the final
  ones. The panel says that they are a bound.
- Rejected: the hold solve itself in the search, with fewer positions or layouts. A hundred times fewer
  layouts is not a search in ten or more variables.
- Rejected: a linear surrogate (the least-norm currents for a fixed ball direction). It is far from the
  free ball's least power exactly where layouts differ, at positions near a mirror plane.

### L6. The score is in tiers that follow the ranking

The search minimises one number. Its tiers never overlap: a layout that cannot be placed, one whose windings
collide (by how much), one with a position without any balance (how many), one with a position over the
current limit, one that holds everywhere but is short of the reserve somewhere, and below all of them the
layouts that meet everything. In the last three tiers the score is the worst-case power in watts, with 2 %
of the mean power to break ties, and in the two tiers that miss a limit a term that grows with how far the
peak currents are over it.

- This is S4 of ADR 0004 with coverage first (`rank_key(prefer_coverage=True)`), extended by the reserve:
  ADR 0004 left open whether the reserve is a constraint in the search. It is a tier. A layout that holds
  everywhere with the reserve is preferred to any that does not, whatever their powers.
- The returned layouts are ordered by `design_key` of their scorecards: what is met (everything; coverage
  without the reserve; not even coverage), then worst-case power. A layout "beats" the reference if its key
  is lower, by more than one part in a thousand of the power where both meet the same. The reference found
  again by the search does not beat itself.
- The term for the excess current is what ADR 0004 rejected as a penalty in the scorecard, and it is still
  not in the scorecard or in the ranking of results. It is in the search's score only, where a slope toward
  the layouts that meet the limit is needed: without it the search improved the worst-case power of layouts
  that held three quarters of the positions and never reached one that held all of them.
- The reserve in the search is a bound as well: a net force of 0.5 × weight along a direction is a hold of
  a ball whose weight is shifted against that direction, so the same solve answers it, on the 6 axis
  directions at every second node, as the scorecard does (S6 of ADR 0004).

### L7. Differential evolution from several starts, then Powell's method, both from SciPy

The score has plateaus, cliffs and many local minima, and no derivative. The global step is differential
evolution, run from several independent starts so that results come from different basins; the first start
includes the layouts given to the search (the scene's own, the cube, the corner coils, where they fit the
symmetry), the others are random. The best layouts that differ from each other are then refined with
Powell's method. Two layouts count as the same if their coils, matched one to one, are on average less than
10 mm apart, counting an axis angle at the coil's outer radius and ignoring mirror images and quarter turns
of the whole layout.

- A search is repeatable: the same request and seed give the same layouts, with or without worker
  processes.
- Layouts are scored in parallel in worker processes (as many as there are cores, at most eight). They are
  started fresh, not forked, because the server has threads.
- A search started from a layout returns nothing worse than it by the bound, which is what makes "beats
  the cube" a statement about the search and not about luck.
- Effort is a preset: quick (about 500 layouts), standard (about 10 000) and thorough (about 50 000).
- Rejected: basin hopping and dual annealing (one walker, poor use of several cores); CMA-ES (another
  dependency); a gradient method on a smoothed objective (the tiers are the point of the objective).

### L8. A result comes with a check on a finer lattice

A search places coils so that the nodes of its lattice are cheap. Every returned layout, and the reference,
is therefore scored a second time on a finer lattice (7 × 7 × 7 unless set), without reserve or jumps, and
both sets of figures are shown side by side.

- This is the "steep objective" consequence of ADR 0004 at work, and it is large: see the six-coil result
  below, whose worst-case power is six times higher on the finer lattice.
- Not done: searching on the finer lattice by default. It costs about three times as much per layout, and
  the same effect returns one level down. Searching on 7 × 7 × 7 is a setting.

### L9. Long jobs run on the server and are followed over server-sent events

`POST /api/jobs/optimise` starts a search and returns its id. `GET /api/jobs/{id}` is its state, progress
and, when done, result; `GET /api/jobs/{id}/events` streams the same as server-sent events whenever it
changes; `DELETE /api/jobs/{id}` cancels a job that is queued or running and forgets one that has ended.
One job runs at a time and the rest queue. A cancelled search stops within about a tenth of a second and
keeps nothing but its last progress, which carries the best layout so far.

- The channel carries a state, a fraction, a stage and the best-so-far estimate with its scene. It goes one
  way; cancel is an ordinary request. That is what server-sent events are for, and they need nothing on
  the server beyond a streaming response and nothing in the browser beyond `EventSource`, which reconnects
  by itself. The client falls back to polling the state if the stream fails.
- Rejected: a WebSocket, as V0.1 listed. It needs a second protocol, a library on the server and its own
  tests, for a duplex channel nothing uses.
- The API was stateless until now, and jobs are state: they live in the server's memory, and the last
  eight ended ones are kept so that a reloaded page finds its result. They do not survive a restart. Every
  other request is as before.
- A map of the hold is still one cancellable request (S7 of ADR 0004), not a job. It could become one.

### L10. A scene file is the scene document

Scene → Save writes the scene document as JSON, as the API takes it, with its `schema_version`. Scene →
Open reads a file, has the server validate it (`POST /api/scene/validate`), and loads it. A file that is not
a scene, or is of another schema version, is refused with the server's reason.

- Results of a search open as scenes and are saved the same way. A layout found by the study script is
  written as such a file.
- Not saved: view settings, hold limits, score settings, the kept reference (as S-consequences of ADR 0004
  noted). A file is a layout, not a session.
- Rejected: a wrapper format around the scene with view settings. It would be a second schema to version
  before anyone has asked for a session file.

## Results

Six and eight placeholder coils, a quarter turn of symmetry, standard effort; the tables are in
[status.md](../status.md) and the layouts in `examples/layouts/`.

| Layout, scored at 5 A | Held, 5³ | Worst-case power | Short of reserve | Held, 7³ | Held, 9³ |
|---|---|---|---|---|---|
| Six-coil cube (preset) | 108/125 | 127.8 W | 0/23 | 295/343 | 660/729 |
| Six coils, searched at 5 A | 125/125 | 30.5 W | 12/27 | 335/343 | 705/729 |
| Eight coils, searched at 5 A | 125/125 | 50.4 W | 21/27 | 339/343 | 713/729 |
| Eight coils, searched at 8 A | 125/125 | 42.1 W | 13/27 | 343/343 | 729/729 |

- Both counts beat the cube on the objective of L6: full coverage on the lattice searched, at a lower
  worst-case power.
- No layout has the reserve at 5 A. At 8 A both eight-coil layouts have it at every position checked, and
  hold everywhere on all three lattices.
- The six-coil layouts lose positions between the nodes they were searched on (L8).
- The layout from the 8 A search is ahead of the layout from the 5 A search when both are scored at 5 A:
  a search does not find the best layout (L7).

## Consequences

- **Stage 5 gets layouts to wind coils for,** as scene files, with the rule that a comparison is on the same
  lattice, ball and limits.
- **The current limit, not the layout, is what binds.** The layouts found hold everywhere at exactly 5 A at
  their worst positions. They cannot also have a reserve there: a reserve is force in hand at the limit.
  With the placeholder winding, coverage with a reserve of 0.5 × weight needs a higher limit or more
  copper, which is the winding search: at 8 A the eight-coil layouts have both.
- **Searched layouts are tuned to their lattice** (L8). Any figure quoted for one needs its lattice beside
  it, and the finer check.
- **The server holds state** (L9), in memory only.
- **The bound is an engine facility.** `quick_hold` gives the hold at a hundred positions in a few tenths of
  a second, with a one-sided error. Maps for display could use it as a first pass.

## Not settled here

- **Whether a 5 × 5 × 5 lattice is fine enough to search on.** L8 shows the effect and offers 7 × 7 × 7. A
  lattice that changes during the search, or a penalty on the steepness of the power, are alternatives.
- **The reserve.** No layout of placeholder coils has it at 5 A; eight coils have it at 8 A. Whether T6's
  0.5 × weight stands, and at what current limit, is a question for Stage 5 with the heat limit (T8).
- **Jumps.** The layouts found have about as many jumps between neighbouring positions as the cube. A search
  does not look at them. A controller that moves the ball needs a continuous hold (ADR 0004).
- **Coils of different sizes, and their number as a variable.** The search takes the windings as given.
- **An outer envelope, supports and leads.** Only the keep-out, the openings and the gaps between windings
  are rules.
- **Persistence of jobs.** A restart of the server loses a running search.
