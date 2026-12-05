# ADR 0008: a spherical workspace

Status: proposed with the implementation, 2026-12-04. The choices below were made while building the
spherical workspace and are open to review; each says what it costs and what the alternative was.

## Context

Until now the workspace was a box aligned with the axes, 4 inches a side by default, and everything that
asks "where may the ball be" took its answer from that box: the ball-centre region, the coil keep-out, the
lattices of the hold maps and the scorecard, the rules of placement of the layout search, the guided
design, and the outlines in the 3D view.

The question now asked is to hold the ball anywhere within a sphere: a centre and a radius. A sphere inside
a box has 52 % of the box's volume, and what it leaves out are the corners, which are the positions a
layout holds worst ([em-model.md](../em-model.md) §8: the six-coil cube's worst node is on an edge of the
region, next to two windings). A design made for the box pays for corners that a spherical experiment
never visits. So the sphere has to be a workspace in its own right, not a box with a note.

What stays: the default is the 4-inch box, and nothing about a box changes. Not in scope: holding between
the positions sampled ([ADR 0007](0007-guided-design.md), not settled there), and simplified flows built
on top.

Measured figures quoted here are from gate G29, from the tests, and from the study scripts with
`--workspace sphere`, on four cores. The model is in [em-model.md](../em-model.md) §8, §9 and §11.

## Decisions

### S-1. The workspace has a shape, and its two regions take it

A workspace is a volume, a box or a sphere, with the margins it already had: the grid spacing, the ball
clearance and the coil keep-out (`Workspace.volume`, `fluxlab_engine.model.volume`). The ball-centre
region is the volume shrunk by the ball's radius plus the clearance, and the keep-out is the volume grown
by its margin. For a sphere both are spheres about the same centre: radius less 9.35 mm, and radius plus
5 mm, with the default ball and margins.

- Everything downstream asks the volume (`distance`, `grown`, `reach`, the box around it) and not the
  workspace's corners, so that there is one place where a shape is known. `Workspace.lower`, `upper`,
  `center` and `size` remain and are those of the box around the volume: the default views, the dimensioned
  grid and the traced region of field lines use them and need no shape.
- Price: `Workspace(lower, upper, …)` became `Workspace(volume, …)`, with `Workspace.box`, `Workspace.cube`
  and `Workspace.sphere` to build one. Code that built a workspace by position had to change; nothing
  outside this repository does.
- Rejected: a sphere as a flag on the box ("use the inscribed sphere"). It cannot say a centre or a radius
  of its own, and every consumer would still have to ask the flag.
- Rejected: a general solid (ellipsoid, cylinder, mesh). Nothing asks for one, and the lattice of S-2 and
  the exact clearance of S-4 are specific to a ball.

### S-2. A sphere is sampled by a box lattice drawn in onto the ball

The nodes of a spherical region are those of a box lattice of n_x × n_y × n_z nodes on the cube
[−1, 1]³, each moved along the map

    q ↦ s · t / ‖t‖,   s = max |q_i|,   t_i = tan(π/4 · q_i / s)

and scaled by the radius (`cube_to_ball`, `SphereGrid`). The surface of each cube about the centre goes onto
a sphere, by the equiangular map used for cubed-sphere grids, so:

- the outer nodes of the lattice, 6n² − 12n + 8 of n³, lie on the surface of the region, where the hold is
  hardest (M1): 98 of 125 for 5 × 5 × 5, the same share as in a box;
- with equal counts the nodes in between lie on evenly spaced shells, and the centre is a node for odd
  counts;
- neighbours along the axes through the centre are one step apart, and elsewhere between 0.56 and 1.26
  steps;
- the lattice has every symmetry of the cube, so the symmetries of the layout search map it onto itself
  exactly as they do a box lattice (a third of a turn does not, in either);
- the node count is the count asked for, whatever the radius. The limits of the API (33 nodes per axis,
  1100 nodes per map) and the lattice sizes of the UI stand as they are, and a scorecard of a sphere and
  one of a box cost the same.

The index topology is that of the box lattice: arrays keep the shape (n_z, n_y, n_x), the reserve is
evaluated at every second node by index, jumps are looked for between neighbours by index, and a map is
solved outward from the middle by index. None of that code knows the shape. A cut of a spherical region by
a plane normal to an axis is a disc, sampled by the same map in two dimensions; the cut through the centre
is the middle layer of the volume lattice.

- Price: the nodes are not evenly spaced, so `spacing_m` of a map holds only on the axes through the
  centre, and a jump is looked for across steps of different lengths. The median of a scorecard is over
  nodes, which are spread nearly, not exactly, evenly over the volume.
- Price: figures of a spherical region and of a box are over different positions. Only the centre and the
  nodes on the axes through it are shared. Layouts are compared within one workspace (M2).
- Price: a cut that is not through the centre is its own disc lattice, not a layer of the volume lattice,
  so a slice map there shows other positions than the scorecard sampled.
- Rejected: the box lattice of the cube around the sphere with the nodes outside left out. About half the
  nodes asked for would be solved (52 % in the limit), the number depends on how the radius falls against
  the spacing, no node lies on the surface, and the arrays become ragged or masked, which the scorecard,
  the jumps and every client would then have to handle.
- Rejected: shells of points spread by a spiral (Fibonacci). Evenly spread, but with no neighbours by
  index: no jumps, no continuation from a neighbour, no slice as an image, no symmetry that maps the
  lattice onto itself.
- Rejected: the radial map q ↦ q · ‖q‖∞ / ‖q‖₂. It puts the nodes on the same shells, crowded toward
  the diagonals: the spacing on the outer shell varies by a factor of 2 where the equiangular map has 1.4.

### S-3. Scores and designs sample the sphere, with nothing else changed

The hold map, the scorecard, the layout search and the guided design take their lattice from
`region_grid` and `region_slice`, which return the lattice of the workspace's shape. The quick bound, the
ranking, the tiers, the winding rule and the check on a finer lattice are untouched: they work on a list of
positions.

- A layout with a symmetry is solved on one position of each set of images, as for a box (S-2).
- Gate G29 holds this in place: no node outside the region and the outer ones on its surface; a map on a
  sphere equal to the single solve at each node; the nodes shared with the box lattice holding the same;
  the scorecards of the two reference layouts.
- Price: none in runtime. In meaning, the price of S-2: a design for a sphere is known to hold at the
  nodes of two bent lattices, and nothing is known between them (V7 of ADR 0007).

### S-4. The keep-out of a sphere is exact, and the layout search stands coils against it

The distance from a winding to a keep-out sphere is the distance from the sphere's centre to the winding,
which has a closed form for a hollow cylinder, less the radius (`winding_sphere_clearance`). It is used
for the regions report, for the scorecard's `inside_keepout`, and for placing coils in the search, where a
coil sits on its ray as close to the centre as its standoff allows: the bisection of ADR 0005 runs on this
distance instead of the sampled distance to a box.

- The search's obstacles are the keep-out volume, then the opening passages (`_Obstacle`). The variables of
  a layout, their ranges and the symmetries are unchanged, so a search or a guided design for a sphere is
  the same request with another scene.
- An access opening is still a square passage along an axis from a "face". On a sphere it starts where its
  four corners meet the workspace, at √(R² − w²/2) from the centre along the axis for a passage of side w,
  so that the passage is closed off by the workspace as it is on a box.
- A coil facing the centre of a sphere comes nearest to it with the rim of its bore, not with its face: a
  coil with no standoff touches the keep-out sphere there, and the sphere bulges into the bore. Coils can
  therefore stand closer to the centre of a sphere than to that of the box around it.
- Price: two measures of clearance, a closed form for spheres and the sampled one for boxes. Both are
  checked against a dense sample of the winding's surface (G29, `test_region.py`).

### S-5. Presets stand around the cube that bounds the sphere

The six-coil cube, the eight corner coils and the Helmholtz presets place their coils around a spherical
workspace exactly where they would stand around the box of the same size.

- A preset is a named, known arrangement: the six-coil cube is the same coils in the same places whatever
  the workspace's shape, so the two shapes can be compared on the same hardware. Its windings are clear of
  the keep-out sphere by 7.55 mm, and those of the corner coils by 25.4 mm.
- Price: a preset is not the closest arrangement for a sphere. The Properties panel says so, and a layout
  search or a guided design draws the coils in.
- Rejected: presets that stand at the keep-out sphere. "Six-coil cube" would then name two different
  layouts, and the comparison below would compare coils in different places.

### S-6. On the wire the shape is named, and a document without one is a box

`workspace` is one of

    {"shape": "box", "bounds_m": [[x, y, z], [x, y, z]], …}
    {"shape": "sphere", "center_m": [x, y, z], "radius_m": r, …}

with the grid spacing and the two margins in both. The regions of `POST /api/workspace/regions` and
`region_m` of a hold map are named the same way: `{"shape": "box", "lower_m", "upper_m"}` or
`{"shape": "sphere", "center_m", "radius_m"}`. A scene document without `shape` is read as a box, so every
scene saved so far opens as it was, and the scene schema stays at version 1. The server writes `shape`
always; the examples in `examples/` were rewritten with it.

- A tagged union gives each shape its own fields and its own validation, and the generated TypeScript
  types narrow on `shape`.
- Price: a client of the regions endpoint or of the hold-map header that read `lower_m` and `upper_m`
  without looking must now look at `shape`. The only client is the web app.
- Price: a FluxLab from before this change rejects a scene that names a shape, box or sphere, with a
  schema error on `workspace.shape` rather than with "saved by a newer version". Raising the schema
  version would give the better message, at the cost of a migration for a field with an obvious default.
  This is the choice most open to review.
- Rejected: optional `center_m` and `radius_m` beside `bounds_m` on one object. Every combination that
  makes no sense would be a rule to write and to explain.

### S-7. In the app: a shape control, outlines, and maps drawn from their nodes

- **Shape.** The workspace panel has Box and Sphere. Switching keeps what it can: a box becomes the largest
  sphere inside it, a sphere becomes the cube around it, so the default box goes to the 101.6 mm sphere
  and back unchanged. The margins are kept. A sphere is edited by its centre and radius.
- **Outlines.** A sphere is drawn as its three great circles in the coordinate planes and its rim as the
  camera sees it (the circle where lines of sight touch it, which follows the camera). The ball-centre
  region and the keep-out are drawn dashed with the horizontal circle and the rim only, so that three
  spheres about one centre stay apart.
- **Maps.** A slice map is drawn as one four-sided cell per node, built from the nodes' positions, not as
  an image on a rectangle. In a box that is the picture it was; in a sphere the cells bend to fill the
  disc and end on a circle half a ring of nodes outside the region.
- **Arrows and field lines.** These show the field, not the hold, and their lattices are the server's box
  lattices. Placed "in the workspace", arrows are computed on the cube around a sphere and the samples
  outside the sphere are not drawn, with the length scale taken over those that are; the legend says how
  many were left out. Field lines start from the points of that lattice that are inside the sphere.
- **Guided design and layout search** read the workspace from the scene as before; the panel names what is
  designed for ("sphere ⌀ 101.6 mm").

- Price: about half the arrow samples of a sphere are computed and not drawn. An arrow lattice is tens of
  milliseconds.
- Price: the hold map is no longer a textured rectangle; it is a mesh with four corners per node. At the
  largest slice (33 × 33) that is 4356 vertices.
- Rejected: a bent arrow lattice from the server. Arrows on a regular lattice read as a field; the bent
  one would suggest structure that is the lattice's.

## Results

Default ball free to turn, bench coils, 5 A, 0.5 mT, 5 × 5 × 5 positions, reserve on 6 directions at every
second node: the same coils, in the same places, scored on the 101.6 mm sphere and on the box around it.

| | Six-coil cube | | Eight coils on the corners | |
|---|---|---|---|---|
| | sphere | box | sphere | box |
| Held within 5 A | 120 of 125 | 108 of 125 | 100 of 125 | 100 of 125 |
| Worst-case power [W] | 48.9 | 127.8 | 75.3 | 84.6 |
| Median power [W] | 9.29 | 10.18 | 37.6 | 33.8 |
| Worst peak current [A] | 7.59 | 11.43 | 5.34 | 5.98 |
| Worst force reserve [× weight] | 0.70 | 0.70 | 0.39 | 0.02 |
| Jump pairs, about | 100 of 300 | 136 of 300 | 98 of 300 | 86 of 300 |

- The cube's worst case in the sphere is 38 % of its worst case in the box: the box's worst nodes are on
  its lower edges next to two windings, and the sphere has no edges. It still does not hold everywhere at
  5 A: four positions on the lower half of the surface need 7.6 A, and one on the vertical axis 5.1 A.
- On a finer lattice the two shapes move further apart. On 7 × 7 × 7 positions the cube holds 327 of 343
  in the sphere at a worst case of 54.7 W, and 295 of 343 in the box at 296 W.
- The corner coils gain less. Their hard positions are not in the corners, which they face: in the sphere
  the 25 positions not held need 5.1 to 5.3 A, and the worst-case power is on the vertical axis, inside
  the region.
- On worst-case power the corner coils rank ahead of the cube in the box and behind it in the sphere. The
  shape of the workspace decides between the two reference layouts.

The guided design on the same sphere and on the box (the box rows are those of
[ADR 0007](0007-guided-design.md)): six coils, reserve 0.5 × weight, budget 100 W, current and voltage
free, searched on 7 × 7 × 7 positions and checked on 9 × 9 × 9, seed 0. `size` keeps the six-coil cube in
its places and finds one size for all coils; `joint` also places the coils.

| Workspace, mode, effort | Tried | Time | First design | Winding | Copper | Worst-case power, warm | Drivers, continuous / peak | Held, 7³ | Held, 9³ |
|---|---|---|---|---|---|---|---|---|---|
| Sphere, `joint`, quick | 6127 | 522 s | `all` | 703 cm³ | 3.45 kg | 42.9 W | 1.65 / 2.47 A, 12.0 V | 343 of 343 | 729 of 729 |
| Box, `joint`, quick | 5100 | 478 s | `check_short` | 1731 cm³ | 9.29 kg | 54.4 W | 3.74 / 5.61 A, 10.2 V | 343 of 343 | 713 of 729 |
| Sphere, `size`, quick | 621 | 74 s | `not_covered` | 3558 cm³ | 19.1 kg | 34.1 W | 3.02 / 4.53 A, 12.0 V | 339 of 343 | 729 of 729 |
| Sphere, `size`, standard | 772 | 68 s | `not_covered` | 3433 cm³ | 18.4 kg | 36.1 W | 3.13 / 4.69 A, 12.0 V | 339 of 343 | 729 of 729 |
| Box, `size`, quick | 524 | 90 s | `not_covered` | 2515 cm³ | 13.5 kg | 69.4 W | 2.69 / 4.04 A, 12.0 V | 339 of 343 | 725 of 729 |

- With the coils placed by the search, the design for the sphere meets everything on both lattices with
  41 % of the winding of the box's design, which holds 713 of 729 on the finer lattice. Its coils are of
  one size (bore 84.1 mm, outer diameter 106.8 mm, length 34.4 mm, 413 turns), and five of the six are
  within about 1 mm of the keep-out sphere (S-4): one above the centre, and four around it, 22.6 mm above
  the centre and with axes that pass 31.6 mm from it. The sixth is below, 19 mm clear. The scene as it is
  wound, 905 cm³, does not hold everywhere within 5 A. The job also returns a design of three sizes with
  the cube's places kept (1008 cm³, `all`) and a smaller one of one size that holds 725 of 729 on the
  check (665 cm³, `check_short`).
- With the six-coil cube kept on its axes and as clear of the keep-out sphere as the preset stands,
  7.55 mm (S-5), the search finds no single size that holds every position of the 7 × 7 × 7 lattice: the
  four not held are on the lower half of the surface, at (±27.1, ±27.1, −15.7) mm, and the design returned
  needs 1.007 times its continuous current there. It is the design that misses by least, not the
  smallest: among designs that do not hold everywhere the miss is ranked before the volume (ADR 0007,
  V-11), so its 3558 cm³ and the box's 2515 cm³, which misses by 4 %, are not a comparison of sizes.
- One size on the preset's axes is the weak case, not the axes: the design of three sizes in the first
  row's job stands on them and meets everything with 1008 cm³. Placing the coils brings that to 703 cm³.
  For a sphere, `joint` or `size_each` is the mode to use, rather than `size` on a preset.
- These are single runs with one seed. Times are with other work on the machine.

## Consequences

- `Workspace` holds a volume. `keepout_box` is `keepout_region`; `ball_centre_region` returns a volume;
  maps carry a `Lattice`, which is a `NodeGrid` or a `SphereGrid`.
- The regions endpoint and the hold-map header name the shape of their regions.
- Assumption M2 says that both regions have the workspace's shape and how a sphere is sampled; L4 says
  where an opening of a sphere starts. They are shown in the app's assumptions dialog.
- Gate G29 holds the sphere's lattice, its maps, its scorecards and its rules of placement.

## Not settled here

- **Holding between the positions**, as in ADR 0007. A sphere changes which positions are sampled, not
  that they are samples.
- **Presets for a sphere.** A six-coil arrangement that stands at the keep-out sphere, as a preset of its
  own with its own name, if the comparison on the same hardware (S-5) stops being the more useful one.
- **The schema version** (S-6).
- **Openings shaped for a sphere.** A passage is still square and along an axis.
- **Other shapes.** A cylinder is the next one a build might ask for; the volume, a lattice that fills it
  and a clearance to it are what it would need.
- **Arrows and field lines on a sphere's own lattice**, if the clipped box lattice turns out too coarse
  near the surface.
