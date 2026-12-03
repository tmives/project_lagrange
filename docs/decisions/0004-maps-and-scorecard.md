# ADR 0004: maps of the hold and the layout scorecard

Status: proposed with the implementation, 2026-12-03. The choices below were made while building Stage 3 of
[ADR 0003](0003-ball-hold-problem.md) and are open to review; each says what it costs and what the
alternative was.

## Context

Stage 2 solves the coil currents that hold the ball at one position. Stage 3 asks the same question over the
work area, and reduces the answer to figures by which two coil layouts can be compared: the layout search of
Stage 4 needs one number per layout, and a person moving coils by hand needs to see what a move did.

ADR 0003 left one point open for this stage: how to rank a layout that misses a limit somewhere. Its
objective (T6) is defined among layouts that meet every limit at every position, and the six-coil cube that
Stage 4 compares against does not.

Measured figures quoted here are from the [validation report](../validation/report.md), which
`engine/scripts/validation_report.py` regenerates, and from gates G20 and G21.

## Decisions

### S1. The regions are margins on the workspace

The workspace gets two fields, `ball_clearance_m` (3 mm) and `coil_keepout_m` (5 mm). The ball-centre region
is the workspace shrunk by the ball's radius plus the first; the coil keep-out is the workspace grown by the
second (T5 of ADR 0003). Both are computed, not stored, so they follow the ball's diameter and the
workspace's size.

- A winding inside the keep-out is reported per coil and flags the scorecard. It does not make a scene
  invalid: the Helmholtz and anti-Helmholtz presets put windings there, and ADR 0003 keeps them valid.
- The existing `grid_spacing_m` of the workspace is the spacing of the drawn grid and is not used for maps.
- Rejected: separate region objects in the scene document. Nothing yet needs a region that is not the
  workspace with a margin (T5 reserves no side and sets no envelope).

### S2. A map is the hold solve at the nodes of a lattice, faces included

Nodes lie on the faces, edges and corners of the region as well as inside it, because the worst positions
are there. Nothing is interpolated: a cell of a drawn map is one solve, and the scorecard's worst case is
the worst node.

- Price: the worst-case figure depends on the lattice and on the ball clearance. The cube's worst power is
  32 W on 5 × 5 × 5 nodes over ±40 mm, 76.9 W on 3 × 3 × 3 over the region (±41.45 mm) and 127.8 W on
  5 × 5 × 5 over the region. Along a line through the worst node the power goes from 2 W to 128 W in the
  last 2 mm. A scorecard is a statement about its lattice, and layouts are compared on the same one.
- Rejected: cell-centred samples, as slices of the field use. They would never sample a face, and the
  figure would improve as the lattice got coarser.

### S3. A position over the current limit is not held, and still has a power and a peak current

`over_current` from the hold solve means that no hold was found within the limit. On a map such a node
counts as not held. It keeps two numbers the solve already returns: the least power found with the limit
ignored, and the least peak current found that balances the ball.

- The scorecard's worst-case power is then defined for every layout that balances the ball everywhere, and
  its worst peak current is the limit the layout would need to hold everywhere sampled (11.4 A for the cube,
  6.0 A for the eight corner coils).
- Price: the worst-case power of a flagged layout is not achievable at the limit. The UI and the result
  statement say so.
- Rejected: dropping such nodes from the statistics. A layout would then score better by failing at its
  expensive positions.

### S4. Layouts are ranked on worst-case power; a layout that misses a limit is ranked and flagged

The objective is the largest hold power over the nodes (T6). A layout is flagged with each reason for which
it does not hold everywhere within the limits: no balance, the ball touching a winding, over the current
limit, reserve short of 0.5 × weight, a winding inside the keep-out. A flagged layout is ranked on the same
objective. Only a node with no balance at all makes the objective infinite.

- `Scorecard.rank_key(prefer_coverage=True)` orders every layout that holds at all nodes within the current
  limit ahead of every one that does not, and by the objective within each group. Stage 4 uses that. The
  default key is the objective alone, which is what the UI's comparison states, with both layouts' flags and
  held counts beside it.
- The reserve does not enter the rank key. It is reported, and a shortfall is a flag.
- Rejected: a penalty added to the objective for each missed node. It needs a weight that nothing in
  ADR 0003 fixes, and it hides which of the two things changed.
- Price: one figure does not order layouts in every respect. The eight corner coils rank ahead of the cube
  (84.6 W against 127.8 W) while holding fewer positions at 5 A (100 against 108 of 125), at three times the
  median power and with a worst reserve of 0.02 × weight. Moving the cube's top coil 30 mm outward lowers
  the worst case on the 3 × 3 × 3 lattice (61.6 W against 76.9 W) and raises the median from 5.8 W to 14.8 W. The scorecard shows
  the median, the counts and the flags for that reason.

### S5. Neighbouring nodes are tied by continuation, and jumps are flagged by following the hold

Each node is solved from scratch and also from the hold of a solved neighbour, outward from the middle of
the lattice. The mirror solution that continues the neighbour's is kept.

A pair of neighbouring nodes is a jump when the hold of neither is carried to the other on its own solution
branch onto a hold as good as the best found there. The hold is carried in four steps, each a local solve
from the hold of the step before, and each step is followed back: a step that does not return to where it
started has left the branch. Holds are compared like with like: within the limit between two held nodes,
with the limit ignored between two nodes over it, and not at all between a hold at the limit and one over
it.

- This is a definition by the solver's own local search, checked in gate G20 against following the hold in
  0.5 mm steps. On the cube at 5 A, 136 of 300 neighbouring pairs of the 5 × 5 × 5 lattice are jumps, and
  86 of 300 for the eight corner coils.
- The step back is what makes the test mean something. A local solve whose branch ends at a fold or at the
  current limit often lands on another branch, sometimes on the best one. The first version followed the
  hold without stepping back and called a pair connected if either direction arrived: it flagged 23 pairs
  on the cube where following in 0.26 mm steps finds 152, and its count changed between Python versions
  (22, 23 or 24), because where a failing solve lands depends on rounding.
- The flags are a lower bound: a branch that ends and one that begins within the same 5 mm step are taken
  for one. On the cube 136 of the 152 are flagged and none wrongly. On the corner coils the fine steps do
  not separate the cases as cleanly, about 16 of the 86 flagged pairs are connected by that measure, and
  the count still moves by one or two pairs with rounding. Gate G21 checks the counts within a band.
- Price: about two thirds of the time of a scorecard of the cube (19 s of 27 s). A branch change that
  returns between two nodes is not seen.
- Rejected: following in steps fine enough to be exact. In 0.26 mm steps the cube's scorecard takes about
  three minutes.
- Rejected: a threshold on the change of the currents or of the ball's direction between nodes. The turn of
  the ball between two nodes on one branch reaches 6° at a spacing of 7 mm and grows with the spacing, so
  any threshold is a statement about the lattice.

### S6. The reserve on a map is reduced

The reserve is most of the cost of a hold solve. A map evaluates it only when asked, on 6 directions (the
axes) instead of 26. The scorecard in the UI asks for it at every second node along each axis (27 of 125);
a slice map asks for it only while the reserve is the quantity shown.

- Fewer directions never give a lower figure than more, so the scorecard's reserve is an upper bound on the
  26-direction figure of the hold panel. "Reserve short" on a scorecard is therefore reliable; "reserve met"
  is to be confirmed at the worst positions in the hold panel.
- Cost with these settings, the jump check of S5 included: 27 s for a scorecard of 125 nodes of the cube
  and 18 s for the eight corner coils, and 6 s to 9 s for a 9 × 9 slice map (about 4 s more with the
  reserve).

### S7. A map is one cancellable request

`POST /api/compute/hold-map` returns a binary frame whose header carries the scorecard. The route runs the
engine in a thread and stops it when the client closes the connection, so that an edit made while a
scorecard is running does not wait for the abandoned one.

- Not done: a job channel with progress (the gap listed since V0.1). A scorecard shows "Rescoring" and the
  figures of the layout before the edit until the new ones arrive.

### S8. The eight-coil reference layout is the bench coil on the workspace's diagonals

One coil beyond each corner of the workspace, axis toward the centre, as close as the keep-out allows; the
corner reaches into the bore. It is a placement of the same placeholder coil, chosen because it is the
symmetric eight-coil arrangement around a cube, not because it is good. T7 asks for six and eight coils to
be studied; this gives Stage 4 an eight-coil starting point and the UI a second layout to compare.

## Consequences

- **Stage 4 has its objective and its constraints.** `hold_map(...).scorecard().rank_key(prefer_coverage=True)`
  orders layouts; `keepout_clearance` and `winding_gap` say whether a candidate's windings are clear of the
  keep-out and of each other.
- **The objective is steep at the faces of the region.** A search on a coarse lattice can move the worst
  case between nodes instead of removing it. The lattice and the ball clearance are part of what a result
  means.
- **Cost bounds the search.** A node of a 5 × 5 × 5 scorecard of the cube takes about 0.22 s with the jump
  check and the reduced reserve, and about 0.06 s with neither. That sets how many layouts a search can
  score; the jump check does not enter the objective and can be left out of a search (`detect_jumps`).
- **The least-power hold is broken up.** At the spacing of a scorecard nearly half of the neighbouring
  positions of the cube have their least-power holds on different branches. A controller that moves the
  ball cannot follow the least-power hold from position to position; it needs a hold that is continuous
  over the region, at more power, or a commanded direction of the ball. The scorecard's power figures are
  for holding still at each position.
- **The hold limits are still view settings.** A scorecard is computed for the limits sent with the request;
  the scene document does not carry them.

## Not settled here

- **Whether worst-case power is the right single figure.** S4 records what it hides. A percentile, or the
  worst case over the positions held within the limit together with the coverage, are alternatives for
  Stage 4 to weigh.
- **The reserve as a constraint in the search.** T6 requires it at every position; S6 evaluates it on a
  subset and on 6 directions.
- **Access openings and an outer envelope** (T5 of ADR 0003), still not set.
