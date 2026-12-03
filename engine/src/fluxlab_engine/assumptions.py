"""Model assumptions behind every field value, every force on a target,
every hold solve and every map or score of the hold (see docs/em-model.md).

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
               "A worse position between nodes. The hold changes fastest near the faces of the region; a finer "
               "lattice shows whether a figure has settled."),
    Assumption("M2", "The ball-centre region is the workspace shrunk by the ball's radius plus a clearance "
                     "(3 mm unless set); the coil keep-out is the workspace grown by a margin (5 mm unless set). "
                     "Both are boxes aligned with the axes.",
               "A workspace of another shape. A winding inside the keep-out is reported, not prevented."),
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
                     "opening (a square passage from the middle of a face outward, which a coil may surround), "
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
