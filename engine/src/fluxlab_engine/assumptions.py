"""Model assumptions behind every field value, every force on a target,
every hold solve, every map or score of the hold and every figure of a
design in operation (see docs/em-model.md).

Kept as data so that any presentation layer can show them beside results
without restating physics of its own.
"""

from __future__ import annotations

from dataclasses import dataclass

from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION


@dataclass(frozen=True)
class Assumption:
    id: str
    statement: str
    breaks_when: str


ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("A1", "Magnetostatics: steady (DC) currents; B from the Biot–Savart law.",
               "AC drive or fast transients (eddy currents, inductive delays)."),
    Assumption("A2", "Vacuum permeability everywhere: air-core coils, non-magnetic formers and mounts.",
               "Iron cores, steel fixtures or soft-magnetic objects nearby."),
    Assumption("A3", "Currents are prescribed (ideal current source), so the field is linear in each "
                     "coil's current and superposition is exact.",
               "Not for statics; voltage-driven dynamics are outside V0.1."),
    Assumption("A4", "No background field: only the configured coils contribute.",
               "Coil fields comparable to Earth's field (about 25–65 µT)."),
    Assumption("A5", "Circular coils with a rectangular winding cross-section carrying uniform current "
                     "density. Discrete turns, helical pitch and lead wires are neglected.",
               "Non-circular coils; points within a wire diameter or two of the winding."),
)

#: What is assumed, on top of A1-A5, when a force or torque on a magnetic
#: sphere is shown.
TARGET_ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("F1", "The target is a uniformly magnetised sphere. In the field of sources outside it, it feels "
                     "exactly the force and torque of a point dipole m at its centre: F = ∇(m·B) with m held "
                     "fixed, torque = m × B.",
               "Magnets of another shape; a sphere that would touch a winding (no value is given there)."),
    Assumption("F2", "The moment has a fixed magnitude, Br·V/μ0 or the measured value entered. The coil fields "
                     "(millitesla) do not change it.",
               "Fields approaching the magnet's coercivity (about 1 T); a hot magnet. Real balls differ by a "
               "few percent in Br."),
    Assumption("F3", "A sphere that is free to turn has its moment along B at its centre, where a free magnet "
                     "settles. How it turns there is not modelled.",
               "At a field null, where it has no preferred direction (no force is given). Where the coil field "
               "at the ball is weak enough for Earth's field to steer it (below about 0.5 mT)."),
    Assumption("F4", "The only other force is the weight, in uniform gravity of 9.80665 m/s² along −Z.",
               "Contact, friction and air drag; a device that is not level."),
    Assumption("F5", "The sphere does not disturb the coil currents (A3) and nothing else magnetic is near it (A2).",
               "Steel within about 10 cm of the ball adds a force that the vacuum model does not see."),
)

#: What is assumed, on top of A1-A5 and F1-F5, when a hold solve is shown.
HOLD_ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("H1", "Each winding is one conductor of copper filling a share of its cross-section (the fill "
                     "factor, 0.6 unless set), at 20 °C: resistivity 1.7241e-8 Ω·m. Resistance, power and current "
                     "density follow from the section, the turn count and the fill factor.",
               "A warm coil: copper gains about 0.39 % resistance per kelvin, so power at a given current is "
               "higher; the temperature shown beside a power accounts for it (W1). Leads and connections add "
               "resistance. A filament or a single layer has no section and no copper figures."),
    Assumption("H2", "The hold currents are the least total copper power found that balance the ball with the "
                     "field floor and the current limit met. For a ball that is free to turn the problem has "
                     "several local solutions; the search is deterministic and reports the best it finds.",
               "A better solution on a branch the search did not reach. Limits other than the current limit: "
               "supply voltage and heating are reported, not enforced. A hold is within the heat limit by "
               "construction only in coils wound for it (W3)."),
    Assumption("H3", "A commanded direction means B at the ball lies along it, where a ball that is free to turn "
                     "then rests. Nothing holds the ball's direction otherwise.",
               "A ball restrained mechanically, which is not modelled."),
    Assumption("H4", "Stiffness, unstable direction and time constant are for steady currents and a ball that "
                     "stays aligned with the field as it moves. The time constant is that of the ball's mass "
                     "on the most negative stiffness, with no damping.",
               "Feedback control, which is what makes a hold stable; a ball slower to turn than to move."),
    Assumption("H5", "The force reserve is evaluated on a fixed set of 26 directions (axes, edge and corner "
                     "diagonals). For a ball that is free to turn it counts force made by tilting the field "
                     "and is the best found, a lower bound.",
               "Directions between the sampled ones can have somewhat less. Reaching the reserve takes the "
               "time the ball needs to turn; the direct authority is what is there before it has."),
)

#: What is assumed, on top of the above, when a map of the hold or a layout's
#: scorecard is shown.
MAP_ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("M1", "A map is the hold solve at the nodes of a lattice of ball-centre positions, and a scorecard "
                     "is the worst and the median over those nodes. Nothing is interpolated between them.",
               "A worse position between nodes. The hold changes fastest near the boundary of the region; a "
               "finer lattice shows whether a figure has settled."),
    Assumption("M2", "The ball-centre region is the workspace shrunk by the ball's radius plus a clearance "
                     "(3 mm unless set); the coil keep-out is the workspace grown by a margin (5 mm unless set). "
                     "Both have the workspace's shape: boxes aligned with the axes, or spheres about its centre. "
                     "In a sphere the nodes are those of a box lattice drawn in onto the ball, the outer ones on "
                     "its surface, so they are not evenly spaced: between about half and 1.3 times the spacing "
                     "along the axes.",
               "A workspace of another shape. A winding inside the keep-out is reported, not prevented. A "
               "figure from a spherical region and one from a box are over different positions; compare "
               "layouts within one workspace."),
    Assumption("M3", "A position where the ball balances only above the current limit counts as not held. Its "
                     "power is the least found with the limit ignored and its peak current the least found that "
                     "balances, so that a layout which misses the limit can still be ranked.",
               "Reading the worst-case power of a flagged layout as achievable: it is not, at that limit."),
    Assumption("M4", "A jump is flagged between two neighbouring nodes when the hold of neither is carried to "
                     "the other, in four steps that can each be retraced, onto a hold as good as the best found "
                     "there. Only a ball that is free to turn has more than one branch.",
               "A branch that ends and another that begins within one step are taken for one, so the flags "
               "are a lower bound: on the 5 x 5 x 5 lattice of the six-coil cube 136 of the 152 jumps found in "
               "0.26 mm steps. A branch change and its return between two nodes is not seen. For a few pairs "
               "the outcome depends on rounding."),
    Assumption("M5", "On a map the force reserve is evaluated on 6 directions (the axes) unless more are asked "
                     "for, and a scorecard may evaluate it on a subset of its nodes. Fewer directions never "
                     "give a lower figure than more.",
               "The least reserve of a layout is somewhat lower than the scorecard's: check the worst positions "
               "in the hold panel, which uses 26 directions."),
)

#: Relative accuracy target for values that are neither masked nor flagged.
#: It applies to B and to the gradient of B.
ACCURACY_TARGET = 1e-4

#: Relative accuracy target of the tabulated field that field lines are traced
#: on (`fields.tabulated`), where it is not flagged. Looser than
#: `ACCURACY_TARGET`: it positions a drawn line and colours it, and is never
#: the source of a probe, slice or arrow value.
FIELD_LINE_ACCURACY_TARGET = 1e-3

RESULT_STATEMENT = (
    "A displayed value is the magnetostatic field of the configured coils, modelled as uniform current "
    "density over their rectangular winding sections, in vacuum, with no background field, evaluated to "
    "better than 1e-4 relative accuracy except where flagged close to the copper. Points inside a winding "
    "have no value."
)


FORCE_STATEMENT = (
    "A displayed force is the magnetic force of the configured coils on the ball, modelled as a point dipole "
    "at its centre, and the net force adds the ball's weight. The gradient of the field meets the same 1e-4 "
    "target as the field, except where flagged close to the copper; no force is given where the ball would "
    "touch a winding. Zero net force is a balance point, not a stable hold: with steady currents the ball "
    "moves away from it in at least one direction (Earnshaw's theorem)."
)


HOLD_STATEMENT = (
    "A hold result is the set of steady coil currents that balances the ball at its position: zero net force, "
    "the field at the ball at or above the floor, every current within the limit, and the least copper power "
    "found among such currents. Where the currents exceed the limit or no balance exists, that is stated "
    "instead. A hold is a balance point, not a stable one: the unstable direction and the time constant say "
    "how fast the ball leaves it without feedback."
)


#: What is assumed, on top of the above, when a search for coil layouts is run.
SEARCH_ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("L1", "A search finds good layouts, not the best one. It tries layouts at random from several "
                     "starts (differential evolution), refines the best that differ from each other, and stops "
                     "after the effort it was given.",
               "Reading a result as a proof that nothing better exists. Another seed, more effort or another "
               "start can find a better layout; a search that starts from a layout returns nothing worse than it."),
    Assumption("L2", "While it runs, a search ranks layouts by a bound on the hold that is quick to compute. A "
                     "position the bound counts as held is held, at no more than the power it gives. The layouts "
                     "a search returns are scored with the hold map itself, as a scene's layout score is.",
               "The bound misses holds at the current limit, so the best-so-far figures shown during a search "
               "can be worse than the final ones, and the search may pass over a layout that holds."),
    Assumption("L3", "A layout is judged at the nodes of the search's lattice (5 x 5 x 5 unless set), and a "
                     "search arranges the coils so that those nodes are cheap to hold.",
               "Positions between the nodes, which a searched layout serves worse than its scorecard says, "
               "more so than a layout placed by hand. Every result is checked on a finer lattice; read both."),
    Assumption("L4", "The rules of placement are: no winding inside the coil keep-out, none in an access "
                     "opening (a square passage from the middle of a face outward, which a coil may surround; on a "
                     "sphere, from where the passage's corners meet it), "
                     "and a least gap between windings. Every layout tried keeps the first two by the way it is "
                     "built; the gap is measured to about 0.1 mm while searching.",
               "Anything else a build needs: supports, leads, an outer envelope, a way to reach between coils."),
    Assumption("L5", "Unless the winding shape is searched too (W4), the windings are given: identical copies "
                     "of one, or those of the scene's coils. With a symmetry, the coils are placed as its images "
                     "of each other, and a coil's axis leans at most a set angle (60 degrees unless set) from the "
                     "direction to the workspace centre. The force reserve is asked for on 6 directions at every "
                     "second node.",
               "A better layout without the symmetry or with other windings: refine a result with the symmetry "
               "off, and search the winding shape with the layout."),
)

#: What is assumed when a coil temperature, a winding spec or a search over winding shapes is shown.
WINDING_ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("W1", "A coil's temperature is the steady one at which its copper power leaves through its outer "
                     "surface (outer cylinder, bore and both end faces) to still air: power = h x surface x rise, "
                     "with h = 12 W/(m² K) and air at 25 °C unless set, the winding at one temperature, and the "
                     "copper's resistance rising 0.393 % per kelvin. The heat limit is a rise of 40 K unless set.",
               "The film coefficient is an estimate, not a measurement, and is the least certain number here: "
               "a coil on a closed former or beside warm neighbours loses less, one on a metal mount or in "
               "moving air more. The middle of a thick winding is warmer than its surface. Measure a wound "
               "coil and enter what it gives."),
    Assumption("W2", "The temperature is for a current held without end. A coil takes several minutes to warm "
                     "(its copper stores about 385 J per kilogram and kelvin), so a current above the "
                     "continuous one for a few seconds, as the force reserve asks for, warms it little.",
               "A reserve held for minutes; a duty cycle that keeps the mean power above the continuous one. "
               "Neither is modelled: no temperature against time is computed."),
    Assumption("W3", "A coil is wound for the driver: with the most turns of one wire gauge (AWG 10 to 40, bare "
                     "diameter 0.127 mm x 92^((36 - AWG)/39)) that fit its section at no more than the largest "
                     "fill factor and keep it within the heat limit at the continuous current. Every coil is "
                     "wound for the same current, so one current limit in amperes serves all of them, and a "
                     "hold within it can be kept up without end.",
               "The fill factor counts copper only: insulation, layer-to-layer packing and the former take the "
               "rest, and 0.6 needs a neat winding. Layer and turn counts are estimates from the fill. Half "
               "gauges and metric wire are not in the table."),
    Assumption("W4", "A search over winding shapes varies the inner radius, the radial build and the length "
                     "of the section within the ranges given, together with the places of the coils, and winds "
                     "every candidate by W3. The ampere-turns a coil may carry therefore follow from its shape.",
               "A shape at the edge of its range means the range decides, not the physics. Copper mass, the "
               "size of the whole device and cost are not weighed; read them in the winding spec."),
    Assumption("W5", "The inductance is that of the section carrying uniform current in air, alone. The rate of "
                     "change of the ampere-turns is what the supply voltage leaves after the resistive voltage "
                     "of the warm coil at the peak current, divided by the inductance per turn.",
               "Mutual inductance between the coils, eddy currents in a metal former or mount, and the "
               "driver's own limits on voltage and switching. A suggested supply is the smallest of 12, 24, "
               "36 and 48 V with twice the largest resistive voltage; it is a starting point."),
)

#: What is assumed, on top of the search's and the windings' assumptions, when a guided design is run.
GUIDED_ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("V1", "A guided design looks for the least winding volume of all coils together (the section of "
                     "each winding turned about its axis) among the designs that hold the ball at every node "
                     "of the lattice, with the force reserve, within the limits below. Volume stands for size, "
                     "copper and cost: at a given fill factor the copper mass follows it.",
               "Formers, mounts, leads and the room between the coils are not volume. The least volume lies "
               "on a limit by its nature: a design returned has no margin on the limit that decided it, so "
               "ask for the margin you want (a lower budget, a larger reserve) rather than adding it after."),
    Assumption("V2", "The watt budget bounds the power of the hold at its worst node: the copper power of all "
                     "coils, each at the steady temperature it reaches there (so above the 20 °C figure of the "
                     "scorecard by up to the heat model's factor). It is what a supply must deliver without end.",
               "The force reserve is taken for seconds and is not counted, nor are the losses of the drivers "
               "and the supply. A hold between the nodes can take more."),
    Assumption("V3", "Heat is always a limit: every coil of every candidate is wound so that the continuous "
                     "current of the drivers is its heat limit (W3), so no hold can overheat a coil. A current "
                     "limit is the most a driver channel gives; holds are kept within that limit over the "
                     "peak ratio (1.5 unless set) and the rest is for the force reserve. A voltage limit is the "
                     "steady voltage across a coil at its heat limit carrying the largest current.",
               "The voltage to change a current quickly comes on top of the steady one and is not in the "
               "limit: the winding spec gives the rate a supply reaches (W5). All coils share one driver "
               "current, so a small coil beside a large one is not driven to its own best."),
    Assumption("V4", "Left open, the current is not a variable of the search: the field, the copper power and "
                     "the volume of a winding depend on its ampere-turns and its section, and the turn count "
                     "only trades current for voltage. A design is wound so that its most loaded coil takes "
                     "the voltage limit (12 V if that is open too) at the largest current, and reports the "
                     "current and the voltage it needs.",
               "With a wire table the trade is in steps of a gauge, so a design wound for another current "
               "differs by a few percent. Wire thinner than AWG 40 or thicker than AWG 10 is not offered."),
    Assumption("V5", "A layout that is kept is kept as lines: each coil stays on the line from the workspace "
                     "centre through its own centre, with its axis and its standoff from the coil keep-out, "
                     "and moves along that line as its size changes. Coils that the layout's own symmetry "
                     "maps onto each other get one size; \"a size per coil\" is a size per such set, and "
                     "every coil its own where the layout has no symmetry.",
               "A scene whose coils were placed for other reasons than standoff (around a fixture, say): a "
               "resized coil may then stand where it cannot. The least gap between windings is kept; "
               "nothing else of the build is known."),
    Assumption("V6", "The designs returned are scored by the hold map, like a scene, and ranked on that: first "
                     "on what they meet (everything; all but the reserve somewhere; all but the budget; not "
                     "every node of the finer lattice of the check; not every node of their own), then on "
                     "volume. The reserve of the hold map is a lower bound found by a local search.",
               "Close to its limits a design can come out short of the reserve at a node where the reserve "
               "is in fact there; the search's own bound, which builds the currents, found it. Such a design "
               "is listed as short of the reserve, after those the map confirms."),
    Assumption("V7", "The designs are searched on a lattice of ball positions and, unless the check is turned "
                     "off, scored again on a finer one. The least volume is found by shrinking the coils until "
                     "the positions sampled are only just held, so a position between them that is harder to "
                     "hold is then not held. Searched on 5 x 5 x 5 positions, the smallest designs found for "
                     "the six- and eight-coil presets held 86 to 94 % of 7 x 7 x 7 positions, with whole "
                     "bands of heights between the sampled ones not held. The default is therefore 7 x 7 x 7 "
                     "with a check on 9 x 9 x 9, and a design that holds on its own lattice and not on the "
                     "finer one is ranked after every design that holds everywhere on its own.",
               "A design that passes the check holds at the positions of the two lattices; nothing is known "
               "of a feature narrower than the spacing of the finer one. With the check turned off, or on "
               "a coarse lattice, \"meets everything\" says nothing of the positions in between."),
)

#: What is assumed, on top of those of the hold and the windings, when a design is operated in the Control view.
CONTROL_ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("P1", "The currents shown for a ball position are those of the hold there: the least copper power "
                     "found that balances the ball within the limits (H2), solved anew at every position. Of "
                     "holds that take the same power, the one closest to the currents of the position before "
                     "is shown. The ball is placed, not moved: there is no path, no speed and no controller.",
               "Moving the ball takes force on top of the balance, out of the reserve. From one position to "
               "the next the best hold can change solution branch, and the currents then jump where a "
               "controller would stay on one branch; the maps of the hold flag such places (M4). Where "
               "several holds take the same power at 20 °C, as on an axis of a symmetric layout, they differ "
               "in the figures shown, which then depend on where the ball came from. A hold is a balance "
               "point, not a stable one (H4)."),
    Assumption("P2", "Voltage and power are steady figures: each winding at the temperature it settles at if the "
                     "hold is kept up (W1), with voltage = current x resistance and power = current² x "
                     "resistance of the warm copper. The figures at 20 °C are given beside them.",
               "A winding takes minutes to settle (W2): after a move it is between the temperatures of the "
               "two holds, and so are its voltage and power. Changing a current takes voltage for the "
               "inductance on top (W5). A coil above the power its surface can lose has no steady figures."),
    Assumption("P3", "The total current is the sum of the magnitudes of the coil currents and the total power "
                     "the sum of the copper powers: what ideal bipolar drivers pass on from the supply, with "
                     "nothing lost in the drivers, the leads or the supply.",
               "Switching drivers draw less current from the supply than their coils carry (the coil's power "
               "over the supply voltage) and lose a few percent of their own; leads and connections add "
               "resistance (H1). Size a supply with margin on both figures."),
)

CONTROL_STATEMENT = (
    "The Control view shows a design in operation: for the ball where it is, the steady current, voltage and "
    "power of every coil in the hold there, and the total current and power of the set, each winding at the "
    "temperature it settles at. The design is not changed, and nothing is said of how the ball gets from one "
    "position to another or of what keeps it there."
)


GUIDED_STATEMENT = (
    "A guided design returns coils wound for the drivers, ordered first by what they meet (the ball held at every "
    "node with the force reserve, within the watt budget and the driver limits, and at every node of the finer "
    "lattice of the check), then by winding volume, each with "
    "the scorecard its scene gets, the power in the warm copper and the current and voltage it asks of a driver "
    "channel. It does not change the scene until a design is applied, and it does not show that no smaller "
    "design exists."
)


MAP_STATEMENT = (
    "A map shows the hold solve at each node of a lattice of ball-centre positions, each with the limits of the "
    "hold panel; a scorecard gives the worst and the median over the nodes of the ball-centre region. A position "
    "that balances only above the current limit is not held; it enters the power with the least power found "
    "ignoring the limit and the peak current with the least peak found. Positions between nodes are not checked."
)


SEARCH_STATEMENT = (
    "A layout search returns layouts that keep the rules of placement, ordered first by what they meet (the ball "
    "held at every node within the limits, and with the force reserve), then by worst-case power, each with the "
    "scorecard its scene gets. It does not show that no better layout exists, and its figures are for the "
    "lattice it searched on: the check on the finer lattice says how much they depend on it."
)


WINDING_STATEMENT = (
    "A winding spec is what the copper and heat models give for the coils as drawn: turns and wire, resistance, "
    "mass, inductance, the current each coil carries without end at the heat limit, and what the drivers must "
    "supply. The heat model is an estimate with one coefficient that has not been measured; a coil should be "
    "wound and its temperature rise checked before a full set is built."
)


def reduced_accuracy_fraction() -> float:
    """Clearance, as a fraction of a winding dimension, below which the default
    quadrature cap binds and values are flagged (about 0.054)."""
    return DEFAULT_DISCRETIZATION.capped_fraction
