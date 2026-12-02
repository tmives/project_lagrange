# ADR 0002: field lines

Status: proposed with the implementation, 2026-12-01. The choices below were made while building field lines
and are open to review; each says what it costs and what the alternative was.

## Context

V0.1 needed field lines in the 3D view, with seeding and colour by |B|, inside a 1 s budget. A prototype
that traced on the engine's quadrature took about 5 s for 48 lines around the six-coil cube. The quadrature
is built for accuracy at many points per call; a tracer asks for a few points per call, thousands of times.

Measured times and errors quoted here are from the [validation report](../validation/report.md), which
`engine/scripts/validation_report.py` regenerates.

## Decisions

### L1. Lines are traced on a table of the field, not on the quadrature

A circular coil's field is axisymmetric: per ampere-turn it is two functions of (ρ, z) in the coil's frame.
The engine samples them once per winding *shape* with the quadrature and interpolates with a cubic spline
(`fluxlab_engine.fields.tabulated`). The table does not depend on pose, turns or current, so the six
identical coils of the cube share one table, and moving a coil or changing a current computes no field.

- Cost: about 0.3 s to build a table for a new winding shape, then 30–120 ms per request for 48 lines. The
  six-coil cube takes about 0.5 s cold and 0.12 s afterwards, against the prototype's 5 s.
- Price: the table is an approximation. Its target is 1e-3 relative to the quadrature, ten times looser
  than the 1e-4 target of every other view. Measured on seven shapes: between 7e-5 and 9e-4 depending on
  the sample. The margin to the target is small for thick windings such as the bench coil.
- Rejected: a compiled kernel (a new build dependency, and still per-point work that the table avoids), and
  a 3D grid of the whole scene (large, and invalidated by every coil move).

**Consequence to be aware of.** `B_mag_T` on a field line is a table value. It colours the line and nothing
else; the legend says "Traced on a field table good to 0.1 %. Probe for values." Probes, slices and arrows
never use the table. Re-evaluating the line vertices with the quadrature would restore 1e-4 on the colours
at roughly 0.2 s more per request; I judged the colour of a line not worth that.

### L2. Where the table is not trusted, the line is drawn in the flag colour

B has a kink at the winding surface, which a smooth spline cannot follow. Table values closer to the copper
than four cells (more for windings too thin for the grid) are flagged, in addition to everything the
quadrature flags. Gate G11 checks that the table's flag is a superset of the quadrature's, so a field line
never claims more than a slice does at the same point.

### L3. Lines stop at copper

The model has a turn-averaged field inside a winding and no validated value, so a line is clipped at the
winding surface and its end is reported as "on a winding: not followed into copper". A start point inside a
winding gives no line and is counted in the legend. Only contributing coils (enabled, and chosen under
"Field of") block lines, as for the slice mask (ADR 0001).

The alternative, following the averaged field through the copper, would draw closed loops through the
windings that look more complete but show values the rest of the app refuses to show.

### L4. Fourth-order Runge–Kutta with the step set by how much the line turns

The step is an arc length chosen so that the line turns about 3° per step, bounded between 1/4000 and 1/40
of the traced cube's side, and never more than half the distance to the nearest winding. The steps are the
vertices that get drawn, so one rule gives both the accuracy and a curve that is equally smooth everywhere.
All lines advance together, so each field evaluation serves every line still running.

Measured against the same lines traced with every limit ten times finer: median 0.01–0.14 mm, in cubes
160–380 mm across. An embedded error estimate (RK45) was not needed at this accuracy and would have made the
vertex spacing uneven.

Two kinds of line are not reproducible to that level, and the report lists them:

- A line that passes a winding corner within a few hundredths of a millimetre ends on the winding or misses
  it depending on the step. In the gradient cube 6 of 48 default lines do this; they then differ by
  millimetres. These stretches are inside the flagged band and drawn in the flag colour.
- A line that winds around the scene many times accumulates error (1.6 mm over 0.9 m in the gradient cube).

### L5. A line is closed when its two ends meet within 1/100 of the cube side

In three dimensions a field line need not close, and a numerical one never closes exactly. Lines are traced
both ways from the start point and end as a loop when the two ends pass within 1/100 of the cube side of
each other, heading towards each other. The tolerance is absolute, not tied to the step, so the result
does not change with the step size. A loop is drawn closed; the legend counts loops.

Lines that neither close nor leave are cut off after twice the cube side in each direction and counted as
"cut off after … mm". The gradient cube has such lines: off the symmetry planes its field lines spiral.
That is physics, not a tracer failure, and the legend says so in neutral words.

### L6. A line ends at a field null

Where B vanishes the direction is undefined. The tracer ends a line when |B| falls to rounding level or
when the direction reverses within the smallest step, which it cannot tell from a null. Lattice start
points on the symmetry axes of the gradient cube produce many such lines ("ends at a field null"), which is
the correct picture of a null.

### L7. Three ways to choose start points; the default follows the coils

| Start from | Start points | Good for |
|---|---|---|
| Coil bores (default, 48 lines) | A sunflower spiral on the bore mid-plane of each contributing coil, equal area per point, none on the axis | The flux each coil links, for any arrangement |
| Slice plane | The cell centres of an n × n grid on the current slice | Lines in a symmetry plane, read against the heatmap |
| Workspace | The cell centres of an n × n × n lattice in the workspace | The field in the region of interest |

The API also accepts explicit points, which the UI does not use yet.

**Line density does not encode field strength.** The textbook convention (lines closer together where the
field is stronger) holds only for start points chosen in proportion to flux, and no simple rule achieves
that in 3D for several coils. The UI states this next to the control and puts strength in the colour.

### L8. Colour shares the heatmap's scale while the heatmap is shown

One colour then means one field strength everywhere in the picture, and one colour bar serves both. Without
the slice the lines use the range of their own vertices and show their own colour bar.

Side effect: a line lying exactly in the slice plane has the colour of the heatmap behind it and is carried
by its dark halo alone. "Plain" colouring (near white) reads better in that case; it is one click away and
not the default because the task asked for colour by |B|.

### L9. Traced region

Lines are followed inside the cube that the fitted slice spans (1.5 × the scene's half-size around the
workspace centre), so lines and heatmap end at the same edge. Lines that leave it are cut at the face.

### L10. Tables are built with room to spare and kept in their own cache

A table reaches four times as far as the request needs, so moving coils or loading a larger preset seldom
rebuilds it; the graded grid makes that almost free (the build time is the same within noise). Tables live
in a second cache (`FLUXLAB_TABLE_CACHE_MB`, default 64 MB; a table is 2–5 MB), separate from the basis
cache because the two hold different things with different lifetimes.

## Consequences

- `POST /api/compute/fieldlines` returns polylines in a binary frame, with why each line ended and what
  became of each start point. `uint32` joins the frame's dtypes.
- Field lines add one more accuracy statement to the app (1e-3 for the table). It is shown in the legend
  and in the Assumptions dialog, and never applies to a number the user reads as a field value.
- Gate numbering: G9 (FEM cross-check) and G10 (measurement) were already reserved, so the table's gate is
  G11.

## Not done

- No arrowheads sized or spaced by field strength; arrowheads only show direction.
- No picking of a line to read values along it.
- No server-side cancellation: a superseded request is aborted by the client but runs to completion on the
  server (as for slices).
- Start points on an arbitrary plane wait for the arbitrary-plane slice UI; the API already accepts them.
