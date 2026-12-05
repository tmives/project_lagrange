"""The two regions a workspace defines for holding a ball (ADR 0003, T5; ADR 0008).

- The ball-centre region: where the centre of the ball may be. The workspace
  drawn in by the ball's radius plus the workspace's ball clearance. Maps of
  the hold and the layout score sample it.
- The coil keep-out: the workspace grown by the workspace's keep-out margin.
  No part of a winding should be inside it.

Both have the shape of the workspace: axis-aligned boxes for a box, spheres
about the same centre for a sphere. Neither restricts what a scene may
contain: a winding inside the keep-out is reported, not rejected.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from fluxlab_engine.analysis.grids import Lattice, NodeGrid, SphereGrid
from fluxlab_engine.fields.biot_savart import winding_clearance
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.scene import Workspace
from fluxlab_engine.model.volume import Sphere, Volume

_AXES = {"x": 0, "y": 1, "z": 2}

#: Depth [m] inside the keep-out below which a winding counts as touching its surface, not as inside.
KEEPOUT_TOLERANCE = 1e-7

# Sampling of the winding surface for the clearance to a box: angles around
# the axis, positions along each generating segment, and the zoom steps that
# refine the best sample.
_ANGLES = 720
_ALONG = 33
_ZOOMS = 5
_ZOOM_SAMPLES = 17


def ball_centre_region(workspace: Workspace, ball_radius: float) -> Volume:
    """The volume the ball's centre may be in: a box in a box, a sphere in a sphere.

    Raises ValueError if the workspace is too small to leave any.
    """
    if not (np.isfinite(ball_radius) and ball_radius >= 0):
        raise ValueError("ball radius must be >= 0")
    margin = ball_radius + workspace.ball_clearance
    try:
        return workspace.volume.grown(-margin)
    except ValueError:
        what = "its diameter is" if isinstance(workspace.volume, Sphere) else "it is"
        where = "" if isinstance(workspace.volume, Sphere) else " on at least one axis"
        raise ValueError(
            f"the workspace leaves no room for the ball's centre: {what} smaller than the ball's diameter "
            f"plus twice the clearance ({2e3 * margin:.4g} mm){where}") from None


def keepout_region(workspace: Workspace) -> Volume:
    """The volume no winding should enter: the workspace grown by its keep-out margin."""
    return workspace.volume.grown(workspace.coil_keepout)


def region_grid(workspace: Workspace, ball_radius: float, counts) -> Lattice:
    """Node lattice over the whole ball-centre region, its surface included. `counts` is (n_x, n_y, n_z).

    In a box the nodes are evenly spaced from face to face (`NodeGrid`). In
    a sphere they are the nodes of that lattice drawn in onto the ball
    (`SphereGrid`): as many of them, with the same neighbours, the outer
    ones on the sphere.
    """
    region = ball_centre_region(workspace, ball_radius)
    n_x, n_y, n_z = (int(n) for n in counts)
    if isinstance(region, Sphere):
        # A region that is a single point has one node.
        return SphereGrid(region.center, region.radius, (n_x, n_y, n_z) if region.radius > 0 else (1, 1, 1))
    # A region with no extent on an axis has one node there.
    flat = region.upper <= region.lower
    return NodeGrid(region.lower, region.upper, (1 if flat[0] else n_x, 1 if flat[1] else n_y, 1 if flat[2] else n_z))


def region_slice(workspace: Workspace, ball_radius: float, normal: str, offset: float, counts) -> Lattice:
    """Node lattice over the cut of the ball-centre region by the plane
    `normal` = `offset` ("x", "y" or "z"; `offset` in world coordinates [m]).

    `counts` is the number of nodes along the two in-plane axes, in the
    order x, y, z with the normal left out. The cut of a box is a
    rectangle; the cut of a sphere is a disc, sampled like the sphere
    itself, its outer nodes on the circle. Raises ValueError if the plane
    does not cut the region.
    """
    if normal not in _AXES:
        raise ValueError(f"normal must be one of {sorted(_AXES)}")
    axis = _AXES[normal]
    region = ball_centre_region(workspace, ball_radius)
    lower, upper = region.lower, region.upper
    tolerance = 1e-9 * max(float(np.max(upper - lower)), 1e-6)
    if not (lower[axis] - tolerance <= offset <= upper[axis] + tolerance):
        raise ValueError(
            f"the plane {normal} = {1e3 * offset:.4g} mm does not cut the ball-centre region, which spans "
            f"{1e3 * lower[axis]:.4g} mm to {1e3 * upper[axis]:.4g} mm along {normal}")
    n_u, n_v = (int(n) for n in counts)
    offset = float(np.clip(offset, lower[axis], upper[axis]))
    full = [n_u, n_v]
    full.insert(axis, 1)
    if isinstance(region, Sphere):
        centre = region.center.copy()
        centre[axis] = offset
        radius = float(np.sqrt(max(region.radius**2 - (offset - region.center[axis]) ** 2, 0.0)))
        return SphereGrid(centre, radius, (full[0], full[1], full[2]) if radius > 0 else (1, 1, 1))
    lower, upper = lower.copy(), upper.copy()
    lower[axis] = upper[axis] = offset
    full = [1 if hi <= lo else n for lo, hi, n in zip(lower, upper, full, strict=True)]
    return NodeGrid(lower, upper, (full[0], full[1], full[2]))


def _box_distance(points: np.ndarray, lower: np.ndarray, upper: np.ndarray) -> np.ndarray:
    """Signed distance [m] from points (..., 3) to an axis-aligned box: negative inside."""
    q = np.abs(points - 0.5 * (lower + upper)) - 0.5 * (upper - lower)
    return np.linalg.norm(np.maximum(q, 0.0), axis=-1) + np.minimum(q.max(axis=-1), 0.0)


def solid_distance(local: np.ndarray, inner_radius: float, outer_radius: float, length: float) -> np.ndarray:
    """Signed distance [m] from points in a coil's frame (..., 3) to a winding of
    the given section: negative inside the copper, by the depth below its surface."""
    rho = np.hypot(local[..., 0], local[..., 1])
    radial = np.maximum(inner_radius - rho, rho - outer_radius)
    axial = np.abs(local[..., 2]) - length / 2
    outside = np.hypot(np.maximum(radial, 0.0), np.maximum(axial, 0.0))
    return np.where((radial < 0) & (axial < 0), np.maximum(radial, axial), outside)


def winding_box_clearance(coil: CircularCoil, lower, upper) -> float:
    """Distance [m] between a coil's winding and an axis-aligned box.

    Positive: the gap between them. Zero: they touch. Negative: part of the
    winding is inside the box, by that depth (how far the deepest point of
    the winding's surface is from the box's surface). The bore is not part
    of the winding: a box that passes through it without touching copper is
    clear.

    The winding's surface is made of line segments turned about the axis
    (the inner and outer cylinder, and the two end faces). The signed
    distance to the box is sampled on them and the best sample is refined, to
    a small fraction of a micrometre.
    """
    lower = np.asarray(lower, dtype=float).reshape(3)
    upper = np.asarray(upper, dtype=float).reshape(3)
    if np.any(upper <= lower):
        raise ValueError("box upper corner must exceed its lower corner on every axis")
    half = coil.length / 2
    # Each family: (rho, z) at the two ends of the generating segment.
    families = [((coil.inner_radius, -half), (coil.inner_radius, half)),
                ((coil.outer_radius, -half), (coil.outer_radius, half)),
                ((coil.inner_radius, -half), (coil.outer_radius, -half)),
                ((coil.inner_radius, half), (coil.outer_radius, half))]

    rotation = coil.pose.rotation.as_matrix()

    def surface(family, phi: np.ndarray, t: np.ndarray) -> np.ndarray:
        (rho0, z0), (rho1, z1) = family
        rho = rho0 + t * (rho1 - rho0)
        local = np.stack([rho * np.cos(phi), rho * np.sin(phi), z0 + t * (z1 - z0)], axis=-1)
        return _box_distance(local @ rotation.T + coil.pose.position, lower, upper)

    best = np.inf
    d_phi = 2 * np.pi / _ANGLES
    d_t = 1.0 / (_ALONG - 1)
    phi0 = np.arange(_ANGLES) * d_phi
    t0 = np.linspace(0.0, 1.0, _ALONG)
    for family in families:
        phi, t = np.meshgrid(phi0, t0, indexing="ij")
        values = surface(family, phi, t)
        i, j = np.unravel_index(int(np.argmin(values)), values.shape)
        centre_phi, centre_t, span_phi, span_t = float(phi0[i]), float(t0[j]), d_phi, d_t
        value = float(values[i, j])
        for _ in range(_ZOOMS):
            phis = centre_phi + np.linspace(-span_phi, span_phi, _ZOOM_SAMPLES)
            ts = np.clip(centre_t + np.linspace(-span_t, span_t, _ZOOM_SAMPLES), 0.0, 1.0)
            phi, t = np.meshgrid(phis, ts, indexing="ij")
            values = surface(family, phi, t)
            i, j = np.unravel_index(int(np.argmin(values)), values.shape)
            if float(values[i, j]) <= value:
                centre_phi, centre_t, value = float(phis[i]), float(ts[j]), float(values[i, j])
            span_phi *= 2.0 / (_ZOOM_SAMPLES - 1)
            span_t *= 2.0 / (_ZOOM_SAMPLES - 1)
        best = min(best, value)
    if best > 0 and not coil.is_filament:
        # A box that lies wholly inside the copper touches none of its surfaces.
        centre = 0.5 * (lower + upper)
        if float(winding_clearance(coil, centre)) == 0.0:
            return -best
    return float(best)


def winding_sphere_clearance(coil: CircularCoil, center, radius: float) -> float:
    """Distance [m] between a coil's winding and a sphere, with the signs of `winding_box_clearance`.

    Exact: the distance from the sphere's centre to the winding, less the
    radius. Negative by the depth of the winding's deepest point inside the
    sphere; with the centre itself in the copper, by the radius plus the
    centre's depth below the winding's surface.
    """
    if not (np.isfinite(radius) and radius >= 0):
        raise ValueError("sphere radius must be >= 0")
    local = coil.pose.to_local(np.asarray(center, dtype=float).reshape(1, 3))[0]
    return float(solid_distance(local, coil.inner_radius, coil.outer_radius, coil.length)) - float(radius)


def winding_clearance_to(coil: CircularCoil, volume: Volume) -> float:
    """Distance [m] between a coil's winding and a volume: positive is the
    gap between them, zero is touching, negative is the depth of the
    winding's deepest point inside the volume."""
    if isinstance(volume, Sphere):
        return winding_sphere_clearance(coil, volume.center, volume.radius)
    return winding_box_clearance(coil, volume.lower, volume.upper)


def keepout_clearance(coils: Sequence[CircularCoil], workspace: Workspace) -> np.ndarray:
    """Distance [m] from each coil's winding to the coil keep-out, one per coil
    (disabled coils included: their copper is there all the same). A value
    below -`KEEPOUT_TOLERANCE` means the winding is inside the keep-out; a
    winding that touches its surface, as the coils of the cube preset do
    around a box, is not."""
    keepout = keepout_region(workspace)
    return np.array([winding_clearance_to(coil, keepout) for coil in coils])


def winding_gap(a: CircularCoil, b: CircularCoil) -> float:
    """Least distance [m] between two windings; 0 if they intersect.

    The surface of each winding is sampled about every millimetre and the
    exact distance from each sample to the other winding is taken, so the
    result is at most about a millimetre too large, and windings that
    intersect by less than that can show a small positive gap.
    """
    def samples(coil: CircularCoil) -> np.ndarray:
        n_phi = max(int(np.ceil(2 * np.pi * coil.outer_radius / 1e-3)), 90)
        n_z = max(int(np.ceil(coil.length / 1e-3)), 1) + 1
        n_rho = max(int(np.ceil((coil.outer_radius - coil.inner_radius) / 1e-3)), 1) + 1
        phi = np.arange(n_phi) * (2 * np.pi / n_phi)
        z = np.linspace(-coil.length / 2, coil.length / 2, n_z)
        rho = np.linspace(coil.inner_radius, coil.outer_radius, n_rho)
        parts = []
        for radius in (coil.inner_radius, coil.outer_radius):
            angle, height = np.meshgrid(phi, z, indexing="ij")
            parts.append(np.stack([radius * np.cos(angle), radius * np.sin(angle), height], axis=-1).reshape(-1, 3))
        for height in (-coil.length / 2, coil.length / 2):
            angle, radius = np.meshgrid(phi, rho, indexing="ij")
            parts.append(np.stack([radius * np.cos(angle), radius * np.sin(angle),
                                   np.full_like(angle, height)], axis=-1).reshape(-1, 3))
        return coil.pose.to_world(np.concatenate(parts))

    return float(min(winding_clearance(b, samples(a)).min(), winding_clearance(a, samples(b)).min()))
