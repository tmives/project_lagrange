# ADR 0009: the Control view

Status: proposed with the implementation, 2026-12-04. The choices below were made while building the
Control view and are open to review; each says what it costs and what the alternative was.

## Context

Everything in the app so far is about making a design: placing coils, winding them, scoring the layout,
searching for a better one. The right-hand panels are the parameters of that work. What was missing is the
other reading of the same design: here it stands, built; the ball is put somewhere; what does each coil
carry, what does each driver have to give, and what does the supply see? In control terms the design is
the plant, and this is a view of the plant in operation.

The request: from a saved design, enter a Control mode. Both side panels stay. The right one shows, in
place of the usual parameters, the current, the voltage and the power of each coil and the total current
and power of the set, and these follow the ball as the user moves it. Field lines and force arrows are
those of that position.

Not in scope: a curated flow on top of the optimiser; closed-loop control of hardware; and a continuous
hold between the positions the ball is put at, in the sense that nothing here says how the ball gets from
one position to the next or what keeps it there (C-3).

The hold solve ([ADR 0003](0003-ball-hold-problem.md)) already answers "which currents hold the ball
here", and hold mode already writes them into the scene, from where every view is drawn. The heat model
([ADR 0006](0006-windings-and-heat.md)) already says how warm a winding gets. The Control view is those
two put together, made quick enough to follow a drag, and given a place of its own in the app.

Measured figures quoted here are from gate G30, from the tests, and from a script that plays the
client's request loops against `fluxlab serve` (C-6), on four cores. The model is in
[em-model.md](../em-model.md) §12.

## Decisions

### C-1. Control is a mode of the app, on the scene that is loaded

The toolbar has a switch, Design | Control. Control works on the scene as it is: a preset, an edited
scene, a design applied from a search, or a file that was opened. The scene tree, the view controls and
the 3D view stay; the right-hand panel is replaced by one panel (`PlantPanel`). The tools that change a
design leave the toolbar while the mode is on: drive mode, Score layout, Optimise, Winding spec. Presets,
Scene → Open and Save, the camera, the units and the assumptions stay.

- "From a saved design" is then two steps the app already had or now has: Scene → Open (which reads
  design files, C-8), and the switch. A design that was just found or edited can be operated without
  saving it first.
- A scene without a ball gets the default ball at the centre of the workspace, as hold mode does.
- Loading another scene while the mode is on stays in it, with the loaded scene as the design to operate,
  so that arrangements can be compared in operation the way Score layout compares them.
- Price: a second top-level state of the app. Each panel that edits the design had to be kept out of it,
  which is done in one place (`App` renders either the design's panels or the Control panel).
- Rejected: a panel beside the others. The request is that it takes their place, and the parameters of
  the design have no meaning while it is operated (C-2).
- Rejected: a separate page with its own state. The 3D view, the slice, the arrows and the field lines
  would have had to be built a second time, or the scene shared across pages.
- Rejected: only for design files. Nothing in the view needs what a design file has beyond a scene and
  its limits.

### C-2. The design is operated, not edited, and leaving gives it back

While the mode is on the coils cannot be added, removed, enabled, moved or rewound. What changes is the
ball's position, and with it the coil currents, which the hold writes into the scene so that the field,
the forces and the lines are those of the hold (C-9). Leaving puts the scene back as it was on entering:
the ball where the design had it (or no ball), the currents the design was saved with. The view settings
that entering switched on (C-9) go back with it.

- The scene stays the one source of truth for every view and every request
  ([architecture.md](../architecture.md)). The Control view does not keep a second scene to draw from; it
  keeps the entered scene aside (`ControlMode.design`) and restores it.
- A hold that lands after the mode was left is not written anywhere (`applyHold` asks `currentsSolved`).
- Hold mode, if it was on, is on again after leaving, on the design's own ball position.
- Price: a position found in Control is not carried back into the design. It can be read off the panel
  and entered. Coils cannot be switched off in Control to see what the others then have to carry.
- Rejected: leaving keeps the position and the currents, as leaving hold mode does. Hold mode is there
  for that. A mode that says "the design is not changed" and then changes its currents on the way out
  would be read as a bug by whoever saves the scene afterwards.

### C-3. The currents are the hold's, solved anew at each position

At each position the currents are those of the hold problem of ADR 0003: zero net force, the field floor
kept, within the current limit, at the least copper power found. One thing of a position is used for
the next: its currents are a point the search starts from, and they decide between holds of the same
power, such as the two mirror solutions of a ball that is free to turn (`near_scene_currents`). The
statuses are the hold's: where the limit is too low the currents it would
take are shown and flagged; where nothing balances the ball, or it would touch a winding, there are no
figures.

- So the view shows operating points. It does not show a motion: the ball is put somewhere, not moved
  there, and the figures are those of the ball at rest. The hold is a balance point and not a stable one
  (ADR 0003); what a controller adds to keep it, and what a move between two points costs, are not in the
  figures. Assumption P1 says so in the app.
- Because each position is a solve of its own, the ball can be put anywhere, not only on the lattice a
  scorecard was taken on. Nothing is interpolated between lattice positions, and nothing is claimed
  about the stretch between two positions the ball was put at.
- The least-power solution can change branch between neighbouring positions (ADR 0004, jumps). Then the
  currents jump in the panel as the ball crosses. That is what the hold problem says, and it is left
  visible. Along twelve steps of 1.35 mm from the centre of the six-coil cube the largest change of any
  current per step is 0.10 A (gate G30).
- Where several holds take the same power, the one closest to the currents of the position before is
  shown, so that the currents continue. On an axis of a symmetric layout such holds differ in the figures
  of this view: 5 mm under the centre of the eight-coil wound design, 16.918 A and 58.9 W coming from the
  centre, 17.633 A and 58.0 W solved from the currents the design is saved with, both 52.1 W at 20 °C
  ([em-model.md](../em-model.md) §12). The figures there depend on the way the ball came. P1 says so.
  Price: two users can read different totals at the same position. Not done: a second criterion among
  equal holds (the least peak current, or the least warm power), which would make the figures a function
  of the position alone, at the cost of currents that can jump where the criterion changes its mind
  (listed under "Not settled").
- Rejected: a controller model (a gain, a bandwidth, currents around the hold). It needs dynamics the
  engine does not have, and it is the next piece of work, not a detail of this one.

### C-4. The figures are steady and warm: I, U and P per coil, Σ|I| and ΣP for the set

Per coil: the command current with its sign, and the voltage across the winding and the power in it once
the winding has settled at the temperature that current gives it (ADR 0006 W-1). For the set: the sum of
the magnitudes of the currents, the sum of the powers, and beside the power its figure at 20 °C. Below
the table: the largest coil current against the limit, the largest coil voltage, the hottest coil
against the heat limit.

- Warm, because that is what a driver has to give for as long as the ball stays, and it is the power the
  watt budget of the guided design counts ([ADR 0007](0007-guided-design.md) V-2). Within the heat limit
  it is 2 to 18 % above the figure at 20 °C; at the centre of the six-coil cube 5.82 W against 5.56 W.
- The 20 °C total stays visible, because the hold panel, the maps and the scorecard show that figure, and
  two totals without a word of explanation would look like a disagreement.
- The total current adds magnitudes: the drivers are bipolar, and a channel takes its coil's current from
  the supply whichever way it flows. It is what linear drivers draw together and an upper bound for
  switching drivers, whose share is the coil's power over the supply voltage (P3).
- A coil above the power at which its heat can still leave has no steady temperature. Its voltage and
  power are shown as ∞, and so are the totals; the 20 °C figures stay finite.
- Price: the Control panel's power is a few percent above the hold panel's for the same position.
- Rejected: the signed sum of the currents. Opposite coils cancel in it and it is no quantity of the
  hardware.
- Rejected: the supply current of switching drivers. It needs a supply voltage and an efficiency, which a
  scene does not have; the winding spec has the first and can be read beside this view.
- Rejected: the voltage needed to change a current (inductance). The view has no rate of change to
  multiply it by (C-3); the winding spec gives the ampere-turn rate the supply allows.

### C-5. The load is computed by the engine and comes with the hold

`fluxlab_engine.analysis.load.drive_load` gives the load of a set of coils at given currents. The hold
endpoint calls it and returns, with each coil's current, its warm resistance, voltage and power, and the
three totals (`total_current_A`, `total_warm_power_W`, `max_warm_voltage_V`).

- One response, so the table is of one solve: the currents and what they draw cannot be of two
  positions, however quickly the ball moves.
- One implementation of the physics ([architecture.md](../architecture.md)): the client formats and adds
  nothing up. The system row of the table is the server's sum.
- Price: the hold response grew by three fields per coil and three totals, also for hold mode, which
  shows only some of them.
- Rejected: multiplying current and resistance in the client. The warm resistance needs the heat model,
  and it would be a second place that knows it.
- Rejected: a separate endpoint for the load. Two requests per position, and a table that mixes them
  while the ball moves.

### C-6. Requests follow the ball instead of waiting for it to stop

While a design is edited, a result is asked for once the inputs have been still for 80 ms, and a newer
edit aborts the request in flight. That is right for editing, and wrong for watching: during a drag
nothing would land. In Control the results that depend on the ball follow it (`state/requests.ts`):

- A request starts at once and is let finish. While it is in flight only the newest inputs wait, and
  they start when it lands. A result is at most one request behind the ball, and results arrive in order,
  whatever a request takes.
- The hold is solved without the force reserve. The reserve takes most of a solve (180 to 1250 ms with
  it, 20 to 120 ms without, on the scenes tried) and none of the currents: the hold without it is the
  hold with it, to 1e-12 A (gate G30). Stiffness and authority still come with it.
- The pictures that are quick (the slice, the arrows, the forces on the ball) take turns, one request
  between them at a time. The field lines, which take much longer, follow on their own.
- The probe, the copper figures of the coils and the axis profile are read only in panels of the design;
  they are not asked for while the mode is on.
- A request is let finish because its result is of the same scene with the ball a step behind. When
  another scene is loaded, what is in flight is of other coils and is dropped.

Measured against `fluxlab serve` on the eight-coil wound design, the ball moving 22 mm in 5 s, results
per second:

| | hold | slice, force arrows, ball | field lines |
|---|---|---|---|
| Hold alone | 28 | — | — |
| All five side by side | 2.3 to 2.7 | 10 to 45 | 0.2 |
| Quick pictures in turns, lines on their own (as built) | 11 | 18 | 0.5 |
| All pictures in one turn | 18 | 0.8 | 0.8 |

- Side by side the pictures take the server from the hold: the server computes in threads of one Python
  process, and a hold is many small steps. The currents are the figures the view is for, and the
  pictures are drawn from them, so the hold must not be the slowest.
- These are rates of the server under the client's schedule, played by a script. In a browser the
  drawing comes on top; that was not measured on a machine with a GPU.
- Price: the Control panel has no force reserve. The field lines trail the ball by one to two seconds
  while it moves, and catch up when it rests.
- Rejected: aborting requests in flight. The server does not stop computing an aborted request, so the
  work is paid for and the result thrown away.
- Rejected: one endpoint that returns the hold and all pictures. It would be as slow as the slowest of
  them, and it would tie the hold to how the 3D view happens to be set up.
- Rejected: a socket that streams holds. Requests that follow reach the rate of the solve itself; a
  socket would not make the solve quicker.

### C-7. The ball is dragged in the plane of the slice, and stays in its region

In Control the ball can be taken with the pointer in the 3D view. It moves in the plane through its
centre parallel to the slice plane, by as much as the pointer does; the camera is not orbited meanwhile.
Seen within about 15° of edge-on, where a small pointer movement would be a long way in that plane, it
moves in the plane facing the camera instead. Positions are set to 0.1 mm and kept inside the
ball-centre region, on the inside of its edge. The position can also be typed, or stepped along the
axes, as in hold mode (the same control, `BallMover`).

- The slice plane is the plane the user already chose to look at, and the force arrows are drawn on it:
  dragging in it needs no handle and no mode of its own. To move along the third axis, change the plane,
  or use the steps.
- Dragging stops at the region because beyond it the ball is in a wall of the workspace. A typed position
  is not clamped: the hold has statuses for what is outside, and they are worth seeing.
- Price: with the slice hidden the drag still follows its plane, which is then not visible. The hint in
  the corner of the view says that the ball can be dragged, not in which plane.
- Rejected: a three-axis handle on the ball. More to draw and to learn than one plane, and the ball
  already carries the force arrow and the direction it leaves the hold in.
- Rejected: always the plane facing the camera. The ball would leave the slice plane without that being
  seen, and the arrows on the slice would no longer be about where it is.

### C-8. A design file opens as its scene, with its limits

Scene → Open now reads the design files the winding spec writes (`fluxlab_design: 1`): the scene in it is
loaded, and the limits and the heat model the design was taken under become the app's. Until now such a
file could be saved but not opened.

- A design is held and judged under its own limits; operating it under the app's defaults would show
  other statuses than its scorecard.
- The scene is still checked by the server. The limits and the heat model are taken only if they are as
  the app writes them; otherwise the app keeps what it has.
- Price: the winding spec and the scorecard in the file are not read. Both can be had again from the
  scene (Winding spec, Score layout).
- A design file of a later format is refused with that reason, as a scene of a later schema is.

### C-9. Entering shows the field lines and the net force

Entering the mode switches on the field lines and the arrows, and sets the arrows to the net force on
the ball. The settings are the user's otherwise (where the arrows stand, how many, the seeding of the
lines), and can be changed in the left panel as before. Leaving puts back the three things entering
changed.

- The arrows are then the force on the ball if its centre were at each sample, with the currents that
  hold it where it is: zero at the ball, and pointing away from it along the directions in which the
  hold is unstable. The purple line through the ball is the direction it leaves fastest (ADR 0003).
- They are views of the scene and are redrawn because the scene's currents changed. No drawing code is
  specific to this mode.
- Price: a user who had them off for a reason gets them on at entering. One click each puts them off.

## Consequences

- The hold response has `warm_resistance_ohm`, `warm_voltage_V` and `warm_power_W` per coil and
  `total_current_A`, `total_warm_power_W` and `max_warm_voltage_V`. They are null where there is no
  solve, and where a coil has no steady temperature.
- `GET /api/model` has `control_statement` and `control_assumptions` (P1 to P3), shown in the
  assumptions dialog.
- The client has two ways of keeping a result up to date, and each result names which it uses
  (`useCompute`). Results read only by the design's panels are idle in Control.
- Gate G30 holds the load of a hold against hand calculations and the two properties following relies
  on: the hold without the reserve is the hold with it, and small steps of the ball give small steps of
  the currents on the path tried.
- Design files can be opened.

## Not settled here

- **A controller.** What it takes to keep the ball at a balance point that is not stable, and to move it
  between two: currents around the hold, the rate the supply allows, the delay that can be afforded. The
  view shows where the plant has to be operated; the controller is the next question.
- **Paths.** A recorded or drawn path of the ball with the figures along it, and their worst case.
- **The supply current of switching drivers**, once a supply voltage is part of a design rather than of
  the winding panel.
- **The force reserve at rest.** It could be asked for when the ball has not moved for a moment.
- **The slice following the ball.** The arrows are on the slice plane, which stays where it was set. A
  ball that is moved along the plane's normal, by a typed position or a step, is then off the plane the
  arrows are on.
- **Field lines at the rate of the other pictures.** A trace takes 0.3 s alone and more beside the hold.
- **Which hold, where several take the same power.** Continuity decides now (C-3). A criterion of the
  hardware, such as the least peak current or the least warm power, may be the better answer once a
  controller says which of them it would use.
- **Switching a coil off in operation**, to see what a failed channel costs.
- **Keeping an operating point**, as a named position with its figures, to compare or to export.
