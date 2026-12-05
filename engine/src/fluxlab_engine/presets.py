"""Preset coil arrangements. All are ordinary scenes: every value is editable.
One preset also places a magnetic ball; the others leave the scene's target unset.

Coil dimensions and current are placeholders (about 100 mm OD, 3 A) pending
real hardware numbers; the workspace defaults to a 4 in (101.6 mm) cube.

Placement conventions:

- Pairs and the cube that face each other *across* the workspace sit just
  outside it: the near face of each winding is `gap` beyond the workspace
  face.
- Helmholtz and anti-Helmholtz pairs are defined by their spacing (centre
  distance = mean winding radius), so with the placeholder coils they sit
  inside the default workspace.
- The eight corner coils sit on the diagonals of the workspace, as close as
  the same `gap` to the workspace allows.
- Around a spherical workspace every preset stands where it would around the
  cube that bounds the sphere (ADR 0008): the same coils as for a box of
  that size. That is clear of the sphere's keep-out but not the closest the
  sphere allows, since the cube's corners are not there and the sphere
  bulges toward a bore that faces it. A layout search draws the coils in.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import numpy as np

from fluxlab_engine.analysis.region import winding_box_clearance, winding_gap
from fluxlab_engine.model.coil import DEFAULT_FILL_FACTOR, CircularCoil
from fluxlab_engine.model.pose import Pose
from fluxlab_engine.model.scene import Scene, Workspace
from fluxlab_engine.model.target import MagneticSphere


@dataclass(frozen=True)
class CoilTemplate:
    """Winding and drive shared by the coils of a preset (SI)."""

    inner_radius: float = 0.030
    outer_radius: float = 0.050
    length: float = 0.030
    turns: int = 200
    current: float = 3.0
    fill_factor: float = DEFAULT_FILL_FACTOR

    @property
    def mean_radius(self) -> float:
        return 0.5 * (self.inner_radius + self.outer_radius)

    def coil(self, name: str, position, axis, polarity: int = 1, enabled: bool = True) -> CircularCoil:
        return CircularCoil(name, Pose.from_axis(position, axis), self.inner_radius, self.outer_radius,
                            self.length, self.turns, self.current, polarity, enabled, self.fill_factor)


DEFAULT_TEMPLATE = CoilTemplate()
DEFAULT_GAP = 0.005

#: Six-coil drive modes. "gradient": every coil's field points toward the
#: centre (exact null there). "uniform_x/y/z": the coils on that axis aid each
#: other (field along +axis at the centre); the others are disabled.
DRIVE_MODES = ("gradient", "uniform_x", "uniform_y", "uniform_z")
DEFAULT_DRIVE_MODE = "gradient"

_UNIT = {"x": np.array([1.0, 0.0, 0.0]), "y": np.array([0.0, 1.0, 0.0]), "z": np.array([0.0, 0.0, 1.0])}
# cos(8 deg): how closely a coil axis must follow a world axis to count as "on" it.
_ALIGNED = 0.99


def apply_drive_mode(coils: Sequence[CircularCoil], mode: str, center=(0.0, 0.0, 0.0)) -> tuple[CircularCoil, ...]:
    """Set polarity and enabled on `coils` for a drive mode; geometry and command currents are untouched.

    The mode is applied from geometry alone, so it works on edited scenes:

    - "gradient": all coils enabled, polarity chosen so that polarity x axis
      points toward `center`. With equal same-sign command currents on a
      symmetric arrangement the field at the centre is exactly zero.
    - "uniform_x" / "uniform_y" / "uniform_z": coils whose axis lies along
      that world axis (within 8 degrees) are enabled with polarity chosen so
      that polarity x axis points along +axis; all other coils are disabled.

    Command currents are assumed to share a sign; a coil with a negative
    command current is reversed relative to the description above.
    """
    c = np.asarray(center, dtype=float).reshape(3)
    out = []
    if mode == "gradient":
        for coil in coils:
            to_center = c - coil.pose.position
            dist = np.linalg.norm(to_center)
            toward = float(np.dot(coil.axis, to_center))
            if dist == 0 or abs(toward) < 1e-9 * dist:
                raise ValueError(
                    f"{coil.name}: axis does not point toward or away from the centre; "
                    "gradient drive is undefined for this coil")
            out.append(coil.with_drive(polarity=1 if toward > 0 else -1, enabled=True))
        return tuple(out)
    if mode in ("uniform_x", "uniform_y", "uniform_z"):
        e = _UNIT[mode[-1]]
        along = [float(np.dot(coil.axis, e)) for coil in coils]
        if not any(abs(a) >= _ALIGNED for a in along):
            raise ValueError(f"no coil has its axis along {mode[-1].upper()}; {mode} drive is undefined")
        for coil, a in zip(coils, along, strict=True):
            if abs(a) >= _ALIGNED:
                out.append(coil.with_drive(polarity=1 if a > 0 else -1, enabled=True))
            else:
                out.append(coil.with_drive(enabled=False))
        return tuple(out)
    raise ValueError(f"unknown drive mode {mode!r}; expected one of {DRIVE_MODES}")


def _face_distance(workspace: Workspace, axis: int, template: CoilTemplate, gap: float) -> float:
    return float(workspace.size[axis]) / 2 + gap + template.length / 2


def single_coil(template: CoilTemplate = DEFAULT_TEMPLATE, workspace: Workspace | None = None) -> Scene:
    """One coil at the workspace centre, axis +Z."""
    ws = workspace or Workspace.cube()
    return Scene((template.coil("Coil 1", ws.center, (0, 0, 1)),), ws)


def opposing_pair(template: CoilTemplate = DEFAULT_TEMPLATE, workspace: Workspace | None = None,
                  gap: float = DEFAULT_GAP) -> Scene:
    """Two coaxial coils facing each other across the workspace along Z, axes
    toward the centre. Equal currents oppose: null at the centre, axial gradient."""
    ws = workspace or Workspace.cube()
    d = _face_distance(ws, 2, template, gap)
    c = ws.center
    return Scene((
        template.coil("Z+", c + [0, 0, d], (0, 0, -1)),
        template.coil("Z-", c - [0, 0, d], (0, 0, 1)),
    ), ws)


def _coaxial_pair_at_radius_spacing(template: CoilTemplate, ws: Workspace, lower_polarity: int) -> Scene:
    half = template.mean_radius / 2
    if template.length > 2 * half:
        raise ValueError("winding length exceeds the pair spacing (mean radius); the coils would overlap")
    c = ws.center
    return Scene((
        template.coil("Z+", c + [0, 0, half], (0, 0, 1)),
        template.coil("Z-", c - [0, 0, half], (0, 0, 1), polarity=lower_polarity),
    ), ws)


def helmholtz(template: CoilTemplate = DEFAULT_TEMPLATE, workspace: Workspace | None = None) -> Scene:
    """Coaxial pair on Z, centre spacing = mean winding radius, currents aiding.

    For filament loops this spacing cancels d²B/dz² at the centre. For a
    thick winding the cancellation is approximate.
    """
    return _coaxial_pair_at_radius_spacing(template, workspace or Workspace.cube(), 1)


def anti_helmholtz(template: CoilTemplate = DEFAULT_TEMPLATE, workspace: Workspace | None = None) -> Scene:
    """Helmholtz geometry with the lower coil's wiring reversed: null at the
    centre, dBz/dz > 0 there for a positive command current."""
    return _coaxial_pair_at_radius_spacing(template, workspace or Workspace.cube(), -1)


def six_coil_cube(template: CoilTemplate = DEFAULT_TEMPLATE, workspace: Workspace | None = None,
                  gap: float = DEFAULT_GAP, drive_mode: str = DEFAULT_DRIVE_MODE) -> Scene:
    """Six coils on the faces of the workspace, every axis toward the centre.

    Order: X+, X-, Y+, Y-, Z+, Z-.
    """
    ws = workspace or Workspace.cube()
    coils = []
    for k, label in enumerate("XYZ"):
        d = _face_distance(ws, k, template, gap)
        for sign, suffix in ((1, "+"), (-1, "-")):
            offset = np.zeros(3)
            offset[k] = sign * d
            coils.append(template.coil(f"{label}{suffix}", ws.center + offset, -offset))
    _check_cube_clearance(coils)
    return Scene(apply_drive_mode(coils, drive_mode, ws.center), ws)


def eight_coil_corners(template: CoilTemplate = DEFAULT_TEMPLATE, workspace: Workspace | None = None,
                       gap: float = DEFAULT_GAP) -> Scene:
    """Eight coils on the diagonals of the workspace, one beyond each corner,
    every axis toward the centre.

    Each coil is as close to the centre as it can be with its winding `gap`
    from the workspace: the corner of the workspace reaches into the bore.
    With the default gap the windings touch the default coil keep-out, as
    those of the six-coil cube do.

    Order: the four upper corners (+X+Y, -X+Y, -X-Y, +X-Y), then the four lower.
    """
    ws = workspace or Workspace.cube()
    if gap < 0:
        raise ValueError("gap must be >= 0")
    lower, upper = ws.lower - gap, ws.upper + gap
    half = 0.5 * (upper - lower)
    reach = float(np.linalg.norm(half))
    diagonal = half / reach

    def clearance(distance: float) -> float:
        return winding_box_clearance(template.coil("probe", ws.center + distance * diagonal, -diagonal), lower, upper)

    # Beyond the corner by half the winding's length the coil is clear of the
    # box; with its centre at the box's centre it is not. Between the two the
    # clearance grows with the distance.
    inside, outside = 0.0, reach + template.length / 2
    if clearance(outside) <= 0:
        raise ValueError("the coil does not clear the workspace on its diagonal; use a larger bore")
    for _ in range(60):
        middle = 0.5 * (inside + outside)
        if clearance(middle) > 0:
            outside = middle
        else:
            inside = middle
        if outside - inside < 1e-10:
            break
    distance = outside

    coils = []
    for sz, level in ((1, "Z+"), (-1, "Z-")):
        for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            offset = distance * diagonal * [sx, sy, sz]
            name = f"{'X+' if sx > 0 else 'X-'}{'Y+' if sy > 0 else 'Y-'}{level}"
            coil = template.coil(name, ws.center + offset, -offset)
            # Renormalising the quaternion of a tilted axis moves its last bit once. Take the
            # pose a saved scene gives back, so that the preset is equal to its own round trip.
            coils.append(replace(coil, pose=Pose.from_quat(coil.pose.position, coil.pose.quat_xyzw)))
    # By symmetry the closest pairs include the first coil: its neighbours along X, Y and Z.
    for other in (coils[1], coils[3], coils[4]):
        if not winding_gap(coils[0], other) > 0:
            raise ValueError(
                f"{coils[0].name} and {other.name} windings intersect; use smaller coils or a larger workspace")
    return Scene(tuple(coils), ws)


def coil_above_ball(template: CoilTemplate = DEFAULT_TEMPLATE, workspace: Workspace | None = None,
                    gap: float = DEFAULT_GAP) -> Scene:
    """One coil just above the workspace, axis down, and the default ball
    (12.7 mm N42, free to turn) at the workspace centre.

    The coil is the Z+ coil of the six-coil cube. The ball's moment follows
    the field, so the coil pulls it up whatever the sign of the current; the
    pull equals the weight at one current, the balance current.
    """
    ws = workspace or Workspace.cube()
    d = _face_distance(ws, 2, template, gap)
    return Scene((template.coil("Z+", ws.center + [0, 0, d], (0, 0, -1)),), ws,
                 MagneticSphere("Ball", ws.center))


def _check_cube_clearance(coils: Sequence[CircularCoil]) -> None:
    """Reject cube layouts whose windings intersect (coils on adjacent faces).

    Conservative: each winding is treated as a solid cylinder.
    """
    for i, a in enumerate(coils):
        for b in coils[i + 1:]:
            if abs(float(np.dot(a.axis, b.axis))) > 0.5:
                continue
            # Perpendicular coils overlap only if each one's near face lies
            # within the other's outer radius.
            rel = a.pose.position - b.pose.position
            near_face_b = abs(float(np.dot(rel, b.axis))) - b.length / 2
            near_face_a = abs(float(np.dot(rel, a.axis))) - a.length / 2
            if near_face_b < a.outer_radius and near_face_a < b.outer_radius:
                raise ValueError(
                    f"{a.name} and {b.name} windings intersect; increase the gap or use smaller coils")


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    description: str
    build: Callable[..., Scene]
    drive_modes: tuple[str, ...] = ()
    default_drive_mode: str | None = None


PRESETS: dict[str, Preset] = {p.id: p for p in (
    Preset("single", "Single coil", "One coil at the workspace centre, axis +Z.", single_coil),
    Preset("opposing-pair", "Opposing pair",
           "Two coaxial coils facing each other across the workspace, axes toward the centre. "
           "Equal currents oppose: field null at the centre.", opposing_pair),
    Preset("helmholtz", "Helmholtz pair",
           "Coaxial pair, centre spacing equal to the mean winding radius, currents aiding: "
           "near-uniform field around the centre.", helmholtz),
    Preset("anti-helmholtz", "Anti-Helmholtz pair",
           "Helmholtz geometry with one coil reversed: field null and near-uniform gradient at the centre.",
           anti_helmholtz),
    Preset("six-coil-cube", "Six-coil cube",
           "Six coils on the faces of the workspace, axes toward the centre. Drive mode selects a "
           "gradient field (null at the centre) or a uniform field along X, Y or Z.",
           six_coil_cube, DRIVE_MODES, DEFAULT_DRIVE_MODE),
    Preset("eight-coil-corners", "Eight coils on the corners",
           "Eight coils on the diagonals of the workspace, one beyond each corner, axes toward the centre, "
           "as close as the gap to the workspace allows.", eight_coil_corners),
    Preset("coil-above-ball", "Coil above a ball",
           "One coil above the workspace, axis down, and a 12.7 mm N42 ball at the centre. The coil carries "
           "the ball's weight at about 5.67 A; at the preset's 3 A the ball falls.", coil_above_ball),
)}


def build_preset(preset_id: str, *, drive_mode: str | None = None, **kwargs) -> Scene:
    """Build a preset scene by id. `drive_mode` applies only to presets that offer drive modes."""
    try:
        preset = PRESETS[preset_id]
    except KeyError:
        raise KeyError(f"unknown preset {preset_id!r}; expected one of {sorted(PRESETS)}") from None
    if drive_mode is not None:
        if drive_mode not in preset.drive_modes:
            raise ValueError(f"preset {preset_id!r} has no drive mode {drive_mode!r}")
        kwargs["drive_mode"] = drive_mode
    return preset.build(**kwargs)
