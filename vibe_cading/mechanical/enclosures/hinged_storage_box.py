# SPDX-License-Identifier: Apache-2.0

"""Parametric print-in-place hinged storage box with dividers and latch options.

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and exposes both :class:`~vibe_cading.protocols.PartProtocol` (``.solid``) and
:class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()``,
``.assembly_pieces()``) returning named colored pieces ``"Base"`` and ``"Lid"``.

Coordinate system
-----------------
* **Base** is centered in XY (``X ∈ [-length / 2, +length / 2]``,
  ``Y ∈ [-width / 2, +width / 2]``) with its flat print-bed bottom on ``Z = 0``
  and its mating rim at ``Z = base_height - gap_z / 2``.
* **Rear wall (hinge side)** is at ``Y = -width / 2``; **front wall (latch
  side)** is at ``Y = +width / 2``.
* **Hinge pivot axis** runs parallel to ``X`` through
  ``(0, y_pivot, z_pivot)`` where ``z_pivot = (base_height + lid_height) / 2``.
  * At ``open_angle = 0.0`` (closed clamshell), the Lid sits directly above the
    Base with ``Z ∈ [base_height + gap_z / 2, base_height + lid_height]`` and
    zero Base/Lid intersection.
  * At ``open_angle = 180.0`` (print-flat), the Lid rotates ``180°`` around the
    hinge axis so its outer top face lands exactly on ``Z = 0`` (coplanar with
    the Base's flat print-bed bottom) for print-in-place printing.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Assembly, Solid
    from vibe_cading.protocols import AssemblyPiece

_VALID_LATCH_TYPES: tuple[str, ...] = ("snap", "magnet")

# Structural wall / floor / divider defaults (multiples of 0.45 mm / 0.20 mm).
_WALL_THICKNESS: float = 2.4
_FLOOR_THICKNESS: float = 2.0
_DIVIDER_THICKNESS: float = 1.6
_DIVIDER_RIM_SETBACK: float = 1.0
_MIN_COMPARTMENT_SPAN: float = 4.0

# Hinge sizing defaults.
_DEFAULT_KNUCKLE_DIA: float = 8.0
_MIN_KNUCKLE_DIA: float = 5.0
_HINGE_STRAP_THICKNESS: float = 2.6
_MIN_HINGE_WIDTH: float = 20.0

# Snap latch defaults (composed via CantileverSnapFit).
_SNAP_BEAM_THICKNESS: float = 1.6
_SNAP_HOOK_DEPTH: float = 1.2
_SNAP_INSERTION_ANGLE: float = 35.0
_SNAP_RETENTION_ANGLE: float = 45.0
_SNAP_BOSS_SIDE_WALL: float = 2.4
_SNAP_BOSS_BACK_MARGIN: float = 1.2

# Magnet latch defaults (composed via DiscMagnet.d6x2).
_MAGNET_DIAMETER: float = 6.0
_MAGNET_THICKNESS: float = 2.0
_MAGNET_BOSS_WALL: float = 1.8
_MAGNET_BOSS_FLOOR: float = 2.0

_VALUE_DOC = {
    "HingedStorageBox.latch_type": {
        "snap": (
            "Integral cantilever snap-fit clasp on the front wall composed "
            "from CantileverSnapFit (default)"
        ),
        "magnet": (
            "Matching front rim bosses with DiscMagnet.d6x2() pockets "
            "on Base and Lid"
        ),
    },
}

_API_RELATIONS = {
    "HingedStorageBox": {
        "assembly_members": [],
        "related_classes": [
            "vibe_cading.mechanical.hinge.PrintInPlaceHinge",
            "vibe_cading.mechanical.joints.snap_fit.CantileverSnapFit",
            "vibe_cading.mechanical.magnets.DiscMagnet",
        ],
        "mating_plane": (
            "Base bottom on Z=0 centered in XY; Base/Lid parting plane at "
            "Z=base_height; rear hinge axis parallel to X at "
            "Z=(base_height+lid_height)/2 (open_angle=180 lays Lid coplanar on Z=0)"
        ),
    },
}


def _require_finite_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number (got {value!r})")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite (got {value!r})")
    return fval


def _require_nonneg_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be an integer >= 0 (got {value!r})")
    return value


class HingedStorageBox:
    """Parametric print-in-place hinged storage box with dividers and latch.

    Composes :class:`~vibe_cading.mechanical.hinge.PrintInPlaceHinge` on the
    rear wall (fusing Leaf A seamlessly into ``Base`` and Leaf B seamlessly into
    ``Lid``) and either :class:`~vibe_cading.mechanical.joints.snap_fit.CantileverSnapFit`
    (``latch_type="snap"``) or :class:`~vibe_cading.mechanical.magnets.DiscMagnet`
    (``latch_type="magnet"``) on the front wall.

    Parameters
    ----------
    length:
        Outer box length along the hinge axis (``X``) in mm (default ``100.0``).
    width:
        Outer box depth perpendicular to the hinge axis (``Y``) in mm
        (default ``70.0``).
    base_height:
        Height of the lower Base compartment in mm (default ``25.0``).
    lid_height:
        Height of the upper Lid shell in mm (default ``15.0``).
    dividers_x:
        Number of internal Base divider walls splitting ``X`` into
        ``dividers_x + 1`` compartments (``>= 0``; default ``1``).
    dividers_y:
        Number of internal Base divider walls splitting ``Y`` into
        ``dividers_y + 1`` compartments (``>= 0``; default ``0``).
    latch_type:
        Front closure mechanism: ``"snap"`` (cantilever snap clasp) or
        ``"magnet"`` (matching 6×2 mm disc magnet pockets). Default ``"snap"``.
    open_angle:
        Lid opening angle in degrees within ``[0.0, 180.0]``: ``0.0`` is the
        closed clamshell; ``180.0`` lays the Lid flat with its outer face
        coplanar with the Base bottom at ``Z = 0`` for print-in-place printing.
        Default ``0.0``.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None`` resolves
        via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        length: float = 100.0,
        width: float = 70.0,
        base_height: float = 25.0,
        lid_height: float = 15.0,
        dividers_x: int = 1,
        dividers_y: int = 0,
        latch_type: Literal["snap", "magnet"] = "snap",
        open_angle: float = 0.0,
        profile: ProfileSpec = None,
    ) -> None:
        length_f = _require_finite_float("length", length)
        width_f = _require_finite_float("width", width)
        base_h_f = _require_finite_float("base_height", base_height)
        lid_h_f = _require_finite_float("lid_height", lid_height)
        div_x = _require_nonneg_int("dividers_x", dividers_x)
        div_y = _require_nonneg_int("dividers_y", dividers_y)
        angle_f = _require_finite_float("open_angle", open_angle)

        if length_f <= 0.0 or width_f <= 0.0 or base_h_f <= 0.0 or lid_h_f <= 0.0:
            raise ValueError(
                "length, width, base_height, and lid_height must all be > 0 "
                f"(got {length_f}, {width_f}, {base_h_f}, {lid_h_f})"
            )
        if latch_type not in _VALID_LATCH_TYPES:
            raise ValueError(
                f"latch_type must be one of {_VALID_LATCH_TYPES} "
                f"(got {latch_type!r})"
            )
        if not (0.0 <= angle_f <= 180.0):
            raise ValueError(
                f"open_angle must be within [0.0, 180.0] degrees (got {angle_f})"
            )

        prof = resolve_profile(profile)
        wall_t = _WALL_THICKNESS
        floor_t = _FLOOR_THICKNESS
        divider_t = _DIVIDER_THICKNESS
        # Parting clearance between Base and Lid rims at open_angle=0.0.
        gap_z = max(0.10, prof.free.axial)

        # Validate shell & interior cavity bounds.
        inner_length = length_f - 2.0 * wall_t
        inner_width = width_f - 2.0 * wall_t
        if inner_length < 16.0:
            raise ValueError(
                f"length={length_f:.2f} mm is too small for wall thickness "
                f"{wall_t:.1f} mm (need length >= {16.0 + 2.0 * wall_t:.1f} mm)"
            )
        if inner_width < 16.0:
            raise ValueError(
                f"width={width_f:.2f} mm is too small for wall thickness "
                f"{wall_t:.1f} mm (need width >= {16.0 + 2.0 * wall_t:.1f} mm)"
            )

        min_base_h = 10.0 if latch_type == "snap" else 8.0
        min_lid_h = 6.0
        if base_h_f < min_base_h:
            raise ValueError(
                f"base_height must be >= {min_base_h:.1f} mm for "
                f"latch_type={latch_type!r} (got {base_h_f:.2f})"
            )
        if lid_h_f < min_lid_h:
            raise ValueError(
                f"lid_height must be >= {min_lid_h:.1f} mm (got {lid_h_f:.2f})"
            )

        # Validate divider fit inside the Base cavity.
        comp_x = (inner_length - div_x * divider_t) / (div_x + 1)
        if comp_x < _MIN_COMPARTMENT_SPAN:
            raise ValueError(
                f"dividers_x={div_x} leaves compartment X span {comp_x:.2f} mm "
                f"< {_MIN_COMPARTMENT_SPAN:.1f} mm inside inner_length={inner_length:.2f} mm"
            )
        comp_y = (inner_width - div_y * divider_t) / (div_y + 1)
        if comp_y < _MIN_COMPARTMENT_SPAN:
            raise ValueError(
                f"dividers_y={div_y} leaves compartment Y span {comp_y:.2f} mm "
                f"< {_MIN_COMPARTMENT_SPAN:.1f} mm inside inner_width={inner_width:.2f} mm"
            )

        # Corner radius and rear hinge sizing.
        corner_r = min(4.0, 0.12 * width_f, 0.12 * length_f)
        flat_x_span = length_f - 2.0 * corner_r
        hinge_width = min(length_f * 0.65, flat_x_span - 4.0)
        if hinge_width < _MIN_HINGE_WIDTH:
            raise ValueError(
                f"length={length_f:.2f} mm leaves hinge width {hinge_width:.2f} mm "
                f"< {_MIN_HINGE_WIDTH:.1f} mm; increase length"
            )
        knuckle_count = 5 if hinge_width >= 45.0 else 3

        z_pivot = 0.5 * (base_h_f + lid_h_f)
        knuckle_dia = min(_DEFAULT_KNUCKLE_DIA, max(_MIN_KNUCKLE_DIA, z_pivot * 1.2))
        if z_pivot < knuckle_dia / 2.0:
            raise ValueError(
                f"(base_height + lid_height)/2 = {z_pivot:.2f} mm is smaller "
                f"than hinge knuckle radius {knuckle_dia / 2.0:.2f} mm"
            )
        hinge_leaf_t = min(3.0, knuckle_dia * 0.375)

        face_gap = prof.free.radial
        r_slot = knuckle_dia / 2.0 + 2.0 * face_gap
        hinge_leaf_len = r_slot + _HINGE_STRAP_THICKNESS
        hinge_wall_gap = max(0.6, 3.0 * face_gap)
        y_rear = -width_f / 2.0
        y_front = width_f / 2.0
        y_pivot = y_rear - (hinge_leaf_len + hinge_wall_gap)

        base_rim_z = base_h_f - gap_z
        lid_rim_z = base_h_f
        total_closed_h = base_h_f + lid_h_f
        divider_top_z = max(floor_t + 1.0, base_rim_z - _DIVIDER_RIM_SETBACK)

        # Snap-fit sizing (used when latch_type == "snap").
        snap_clearance = max(0.05, prof.free.radial)
        snap_width = min(16.0, max(8.0, flat_x_span * 0.25))
        snap_h_ins = _SNAP_HOOK_DEPTH / math.tan(math.radians(_SNAP_INSERTION_ANGLE))
        snap_length = min(
            11.0,
            max(4.5, base_rim_z - snap_h_ins - 2.0 * snap_clearance - 3.5),
        )
        if latch_type == "snap":
            if snap_width + 2.0 * _SNAP_BOSS_SIDE_WALL > flat_x_span:
                raise ValueError(
                    f"length={length_f:.2f} mm is too narrow for the front snap clasp"
                )
            if base_rim_z - (snap_length + snap_h_ins + 2.0 * snap_clearance + 1.5) < 0.0:
                raise ValueError(
                    f"base_height={base_h_f:.2f} mm is too short for the snap clasp"
                )

        # Magnet latch sizing (used when latch_type == "magnet").
        mag_depth = _MAGNET_THICKNESS + prof.slip.axial
        mag_pocket_r = _MAGNET_DIAMETER / 2.0 + prof.slip.radial
        mag_boss_r = mag_pocket_r + _MAGNET_BOSS_WALL
        if latch_type == "magnet":
            if base_rim_z < mag_depth + _MAGNET_BOSS_FLOOR:
                raise ValueError(
                    f"base_height={base_h_f:.2f} mm is too short for a "
                    f"6x2 mm magnet pocket (need >= {mag_depth + _MAGNET_BOSS_FLOOR + gap_z:.2f} mm)"
                )
            if (total_closed_h - lid_rim_z) < mag_depth + _MAGNET_BOSS_FLOOR:
                raise ValueError(
                    f"lid_height={lid_h_f:.2f} mm is too short for a "
                    f"6x2 mm magnet pocket (need >= {mag_depth + _MAGNET_BOSS_FLOOR:.2f} mm)"
                )
            if flat_x_span < 2.0 * mag_boss_r + 2.0:
                raise ValueError(
                    f"length={length_f:.2f} mm is too narrow for front magnet bosses"
                )

        if length_f >= 60.0 and flat_x_span >= 4.0 * mag_boss_r + 12.0:
            x_mag = min(length_f * 0.28, flat_x_span / 2.0 - mag_boss_r - 2.0)
            mag_xs: tuple[float, ...] = (-x_mag, x_mag)
        else:
            mag_xs = (0.0,)

        self.length: float = length_f
        self.width: float = width_f
        self.base_height: float = base_h_f
        self.lid_height: float = lid_h_f
        self.dividers_x: int = div_x
        self.dividers_y: int = div_y
        self.latch_type: Literal["snap", "magnet"] = latch_type
        self.open_angle: float = angle_f
        self._profile: ProfileSpec = profile

        # Derived pure-math attributes.
        self.wall_thickness: float = wall_t
        self.floor_thickness: float = floor_t
        self.divider_thickness: float = divider_t
        self.corner_radius: float = corner_r
        self.parting_gap: float = gap_z
        self.base_rim_z: float = base_rim_z
        self.lid_rim_z: float = lid_rim_z
        self.total_closed_height: float = total_closed_h
        self.divider_top_z: float = divider_top_z

        self.hinge_width: float = hinge_width
        self.knuckle_diameter: float = knuckle_dia
        self.knuckle_count: int = knuckle_count
        self.hinge_leaf_thickness: float = hinge_leaf_t
        self.hinge_leaf_length: float = hinge_leaf_len
        self.hinge_r_slot: float = r_slot
        self.hinge_wall_gap: float = hinge_wall_gap
        self.y_rear: float = y_rear
        self.y_front: float = y_front
        self.y_pivot: float = y_pivot
        self.z_pivot: float = z_pivot

        self.snap_width: float = snap_width
        self.snap_length: float = snap_length
        self.snap_clearance: float = snap_clearance
        self.snap_insertion_height: float = snap_h_ins
        self.magnet_xs: tuple[float, ...] = mag_xs
        self.magnet_pocket_depth: float = mag_depth
        self.magnet_pocket_radius: float = mag_pocket_r
        self.magnet_boss_radius: float = mag_boss_r

        self._base_solid: Solid | None = None
        self._lid_solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` for this box instance."""
        return resolve_profile(self._profile)

    def _build_hinge_bridge(
        self,
        *,
        z_leaf_lo: float,
        z_leaf_hi: float,
        z_wall_lo: float,
        z_wall_hi: float,
        z_min_bound: float,
        z_max_bound: float,
        ramp_up: bool,
    ) -> Solid:
        """Build the hinge-leaf-to-rear-wall strap and 45° support ramp.

        Constructed in the closed box frame (``Y_p < Y_rear``).  Whenever the
        hinge leaf band ``[z_leaf_lo, z_leaf_hi]`` is vertically offset from the
        target wall join band ``[z_wall_lo, z_wall_hi]``, a vertical web of
        thickness ``_HINGE_STRAP_THICKNESS`` runs cleanly inside
        ``Y ∈ [y_pivot + r_slot, y_pivot + leaf_len]`` (clearing the opposite
        half's wall by ``hinge_wall_gap``) before bridging into the target wall.
        """
        bd = require_build123d("HingedStorageBox")
        from vibe_cading.geometry import Solid

        y_in = self.y_pivot + self.hinge_r_slot
        y_strap_outer = self.y_pivot + self.hinge_leaf_length
        y_wall_embed = self.y_rear + self.wall_thickness * 0.55

        # Vertical connecting web (needed when leaf band and wall band differ).
        z_vert_lo = min(z_leaf_lo, z_wall_lo)
        z_vert_hi = max(z_leaf_hi, z_wall_hi)

        # Build the vertical strap and horizontal bridge (+ 45° ramp) via union.
        # Plane.YZ has local X = +Y, local Y = +Z, normal = +X.
        parts: list[Solid] = []

        # 1. Vertical strap along Y ∈ [y_in, y_strap_outer] spanning [z_vert_lo, z_vert_hi].
        with bd.BuildPart() as bp_vert:
            with bd.BuildSketch(bd.Plane.YZ):
                with bd.Locations(((y_in + y_strap_outer) / 2.0, (z_vert_lo + z_vert_hi) / 2.0)):
                    bd.Rectangle(y_strap_outer - y_in, z_vert_hi - z_vert_lo)
            bd.extrude(amount=self.hinge_width / 2.0, both=True)
        parts.append(Solid.from_native(bp_vert))

        # 2. Horizontal bridge into the wall with full-span 45° print-side ramp.
        full_span = y_wall_embed - y_in
        if ramp_up:
            z_ramp_tip = max(z_min_bound, z_wall_lo - full_span)
            b_pts = [
                (y_in, z_wall_lo),
                (y_wall_embed, z_ramp_tip),
                (y_wall_embed, z_wall_hi),
                (y_in, z_wall_hi),
            ]
        else:
            z_ramp_tip = min(z_max_bound, z_wall_hi + full_span)
            b_pts = [
                (y_in, z_wall_lo),
                (y_wall_embed, z_wall_lo),
                (y_wall_embed, z_ramp_tip),
                (y_in, z_wall_hi),
            ]

        with bd.BuildPart() as bp_bridge:
            with bd.BuildSketch(bd.Plane.YZ):
                bd.Polygon(*b_pts, align=None)
            bd.extrude(amount=self.hinge_width / 2.0, both=True)
        parts.append(Solid.from_native(bp_bridge))

        out = parts[0].union(parts[1])
        return out

    def _build_snap_features(self) -> tuple[Solid, Solid, Solid]:
        """Return ``(base_boss_add, base_pocket_cut, lid_hook_add)`` in closed frame."""
        bd = require_build123d("HingedStorageBox")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.joints.snap_fit import CantileverSnapFit

        prof = self.tolerance
        c = self.snap_clearance
        snap = CantileverSnapFit(
            length=self.snap_length,
            width=self.snap_width,
            thickness=_SNAP_BEAM_THICKNESS,
            hook_depth=_SNAP_HOOK_DEPTH,
            insertion_angle=_SNAP_INSERTION_ANGLE,
            retention_angle=_SNAP_RETENTION_ANGLE,
            clearance=c,
        )

        boss_protrusion = (
            _SNAP_BEAM_THICKNESS + _SNAP_HOOK_DEPTH + c + _SNAP_BOSS_BACK_MARGIN
        )
        y_tab_outer = self.y_front + boss_protrusion
        boss_w = self.snap_width + 2.0 * _SNAP_BOSS_SIDE_WALL
        boss_h = self.snap_length + self.snap_insertion_height + 2.0 * c + 2.2
        z_boss_lo = max(0.0, self.base_rim_z - boss_h)
        # 45° self-supporting underside ramp below the Base front clasp boss.
        z_boss_ramp_bot = max(0.0, z_boss_lo - boss_protrusion)
        y_wall_embed = self.y_front - self.wall_thickness * 0.55

        # Base front clasp boss (trapezoid in YZ plane extruded along X).
        base_boss_pts = [
            (y_wall_embed, z_boss_ramp_bot),
            (self.y_front, z_boss_ramp_bot),
            (y_tab_outer, z_boss_lo),
            (y_tab_outer, self.base_rim_z),
            (y_wall_embed, self.base_rim_z),
        ]
        with bd.BuildPart() as bp_base_boss:
            with bd.BuildSketch(bd.Plane.YZ):
                bd.Polygon(*base_boss_pts, align=None)
            bd.extrude(amount=boss_w / 2.0, both=True)
        base_boss_add = Solid.from_native(bp_base_boss)

        # Orient CantileverSnapFit so +Z_snap -> -Z_box (down from lid),
        # +X_snap -> -Y_box (hook barb points inward into Base's front boss).
        def _orient_snap(s: Solid) -> Solid:
            return s.rotate("X", 180.0).rotate("Z", -90.0)

        base_pocket_cut = _orient_snap(snap.to_cutter(profile=prof)).translate(
            (0.0, y_tab_outer, self.base_rim_z)
        )

        # Lid cantilever hook: shift down by 2*c relative to the cutter so the
        # barb ledge seats with clearance c inside the catch recess (0.000 mm^3
        # seated interference at open_angle=0.0, positive retention along opening arc).
        lid_attach_h = min(4.0, max(2.2, (self.total_closed_height - self.lid_rim_z) * 0.45))
        lid_root_lo = self.lid_rim_z + 0.2
        lid_root_hi = min(self.total_closed_height, lid_root_lo + lid_attach_h)
        male_overlap = (lid_root_hi - (self.base_rim_z - 2.0 * c)) - 0.2
        male_hook = _orient_snap(snap.male(overlap=male_overlap)).translate(
            (0.0, y_tab_outer, self.base_rim_z - 2.0 * c)
        )

        # Lid front clasp root block bridging Lid front wall to the hook root,
        # with a 45° ramp on the top side (which becomes the underside in open_angle=180°).
        z_lid_ramp_top = min(self.total_closed_height, lid_root_hi + boss_protrusion)
        lid_root_pts = [
            (y_wall_embed, lid_root_lo),
            (y_tab_outer, lid_root_lo),
            (y_tab_outer, lid_root_hi),
            (self.y_front, z_lid_ramp_top),
            (y_wall_embed, z_lid_ramp_top),
        ]
        with bd.BuildPart() as bp_lid_root:
            with bd.BuildSketch(bd.Plane.YZ):
                bd.Polygon(*lid_root_pts, align=None)
            bd.extrude(amount=self.snap_width / 2.0, both=True)
        lid_hook_add = Solid.from_native(bp_lid_root).union(male_hook)

        return base_boss_add, base_pocket_cut, lid_hook_add

    def _build_magnet_features(self) -> tuple[Solid, Solid, Solid, Solid]:
        """Return ``(base_boss_add, base_cut, lid_boss_add, lid_cut)`` in closed frame."""
        bd = require_build123d("HingedStorageBox")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.magnets import DiscMagnet

        prof = self.tolerance
        mag = DiscMagnet.d6x2()
        mag_cutter = mag.to_cutter(profile=prof)
        mag_depth = self.magnet_pocket_depth
        boss_r = self.magnet_boss_radius
        # Magnet center sits one pocket radius past y_front so the pocket never
        # encroaches on the interior wall thickness.
        y_mag = self.y_front + self.magnet_pocket_radius
        y_boss_outer = y_mag + boss_r
        y_wall_embed = self.y_front - self.wall_thickness * 0.55
        protrusion = y_boss_outer - self.y_front

        boss_h = mag_depth + _MAGNET_BOSS_FLOOR
        z_base_boss_lo = max(0.0, self.base_rim_z - boss_h)
        z_base_ramp_lo = max(0.0, z_base_boss_lo - protrusion)

        z_lid_boss_hi = min(self.total_closed_height, self.lid_rim_z + boss_h)
        z_lid_ramp_hi = min(self.total_closed_height, z_lid_boss_hi + protrusion)

        def _make_beveled_boss(
            z_rim: float,
            z_flat: float,
            z_ramp_tip: float,
            *,
            below: bool,
        ) -> Solid:
            """Full-width 45°-beveled front rim magnet boss (zero overhanging ears)."""
            if below:
                pts = [
                    (y_wall_embed, z_ramp_tip),
                    (self.y_front, z_ramp_tip),
                    (y_boss_outer, z_flat),
                    (y_boss_outer, z_rim),
                    (y_wall_embed, z_rim),
                ]
            else:
                pts = [
                    (y_wall_embed, z_rim),
                    (y_boss_outer, z_rim),
                    (y_boss_outer, z_flat),
                    (self.y_front, z_ramp_tip),
                    (y_wall_embed, z_ramp_tip),
                ]
            with bd.BuildPart() as bp:
                with bd.BuildSketch(bd.Plane.YZ):
                    bd.Polygon(*pts, align=None)
                bd.extrude(amount=boss_r, both=True)
            return Solid.from_native(bp)

        base_add: Solid | None = None
        base_cut: Solid | None = None
        lid_add: Solid | None = None
        lid_cut: Solid | None = None

        single_base_lug = _make_beveled_boss(
            self.base_rim_z, z_base_boss_lo, z_base_ramp_lo, below=True
        )
        single_lid_lug = _make_beveled_boss(
            self.lid_rim_z, z_lid_boss_hi, z_lid_ramp_hi, below=False
        )

        # Outward entry-face overcut (+0.2 mm into open parting gap) prevents
        # zero-thickness OCCT wafers while preserving exact terminal pocket depth.
        single_base_cut = mag_cutter.translate((0.0, y_mag, self.base_rim_z - mag_depth)).union(
            mag_cutter.translate((0.0, y_mag, self.base_rim_z - mag_depth + 0.2))
        )
        single_lid_cut = mag_cutter.translate((0.0, y_mag, self.lid_rim_z)).union(
            mag_cutter.translate((0.0, y_mag, self.lid_rim_z - 0.2))
        )

        for mx in self.magnet_xs:
            b_lug = single_base_lug.translate((mx, 0.0, 0.0))
            b_cut = single_base_cut.translate((mx, 0.0, 0.0))
            l_lug = single_lid_lug.translate((mx, 0.0, 0.0))
            l_cut = single_lid_cut.translate((mx, 0.0, 0.0))

            base_add = b_lug if base_add is None else base_add.union(b_lug)
            base_cut = b_cut if base_cut is None else base_cut.union(b_cut)
            lid_add = l_lug if lid_add is None else lid_add.union(l_lug)
            lid_cut = l_cut if lid_cut is None else lid_cut.union(l_cut)

        assert base_add is not None and base_cut is not None
        assert lid_add is not None and lid_cut is not None
        return base_add, base_cut, lid_add, lid_cut

    def _build_halves(self) -> tuple[Solid, Solid]:
        """Build monolithic ``(Base, Lid)`` solids at ``self.open_angle``."""
        bd = require_build123d("HingedStorageBox")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.hinge import PrintInPlaceHinge

        prof = self.tolerance
        wall_t = self.wall_thickness
        floor_t = self.floor_thickness
        inner_l = self.length - 2.0 * wall_t
        inner_w = self.width - 2.0 * wall_t
        inner_r = max(0.8, self.corner_radius - wall_t)

        # 1. Base outer shell & interior cavity.
        base_outer = rounded_box_b123d(
            self.length, self.width, self.base_rim_z, self.corner_radius, (0.0, 0.0, 0.0)
        )
        base_cavity = rounded_box_b123d(
            inner_l,
            inner_w,
            self.base_rim_z - floor_t + 1.0,
            inner_r,
            (0.0, 0.0, floor_t),
        )
        base = base_outer.cut(base_cavity)

        # 2. Internal Base dividers (terminating cleanly below mating rim).
        div_h = self.divider_top_z - (floor_t - 0.5)
        if self.dividers_x > 0:
            step_x = inner_l / (self.dividers_x + 1)
            for idx in range(1, self.dividers_x + 1):
                dx = -inner_l / 2.0 + idx * step_x
                div = Solid.from_native(
                    bd.Pos(dx, 0.0, floor_t - 0.5)
                    * bd.Box(
                        self.divider_thickness,
                        inner_w + 1.0,
                        div_h,
                        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                    )
                )
                base = base.union(div)

        if self.dividers_y > 0:
            step_y = inner_w / (self.dividers_y + 1)
            for idx in range(1, self.dividers_y + 1):
                dy = -inner_w / 2.0 + idx * step_y
                div = Solid.from_native(
                    bd.Pos(0.0, dy, floor_t - 0.5)
                    * bd.Box(
                        inner_l + 1.0,
                        self.divider_thickness,
                        div_h,
                        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                    )
                )
                base = base.union(div)

        # 3. Lid outer shell & interior cavity (built in closed frame open_angle=0).
        lid_shell_h = self.total_closed_height - self.lid_rim_z
        lid_outer = rounded_box_b123d(
            self.length,
            self.width,
            lid_shell_h,
            self.corner_radius,
            (0.0, 0.0, self.lid_rim_z),
        )
        lid_cav_h = lid_shell_h - floor_t
        if lid_cav_h > 0.2:
            lid_cavity = rounded_box_b123d(
                inner_l,
                inner_w,
                lid_cav_h + 1.0,
                inner_r,
                (0.0, 0.0, self.lid_rim_z - 1.0),
            )
            lid_closed = lid_outer.cut(lid_cavity)
        else:
            lid_closed = lid_outer

        # 4. Rear PrintInPlaceHinge: build folded 180 deg (closed frame) and map
        #    hinge +X -> box +Y (toward Base/Lid rear walls), hinge +Y -> box -X
        #    (hinge axis along X, symmetric about X=0), hinge +Z -> box +Z.
        hinge = PrintInPlaceHinge(
            width=self.hinge_width,
            leaf_a_length=self.hinge_leaf_length,
            leaf_b_length=self.hinge_leaf_length,
            thickness=self.hinge_leaf_thickness,
            knuckle_diameter=self.knuckle_diameter,
            knuckle_count=self.knuckle_count,
            angle=180.0,
            screw_holes=False,
            profile=prof,
        )
        pivot_pos = (0.0, self.y_pivot, self.z_pivot)
        leaf_a = hinge.leaf_a.rotate("Z", 90.0).translate(pivot_pos)
        leaf_b_closed = hinge.leaf_b.rotate("Z", 90.0).translate(pivot_pos)

        r_k = self.knuckle_diameter / 2.0
        t_leaf = self.hinge_leaf_thickness
        # Leaf A occupies Z ∈ [z_pivot - r_k, z_pivot - r_k + t_leaf].
        base_leaf_lo = self.z_pivot - r_k
        base_leaf_hi = base_leaf_lo + t_leaf
        base_wall_hi = min(base_leaf_hi, self.base_rim_z - 0.4)
        base_wall_lo = max(0.0, min(base_leaf_lo, base_wall_hi - t_leaf))
        base_bridge = self._build_hinge_bridge(
            z_leaf_lo=base_leaf_lo,
            z_leaf_hi=base_leaf_hi,
            z_wall_lo=base_wall_lo,
            z_wall_hi=base_wall_hi,
            z_min_bound=0.0,
            z_max_bound=self.base_rim_z,
            ramp_up=True,
        )
        base = base.union(base_bridge).union(leaf_a)

        # Leaf B (at open_angle=0) occupies Z ∈ [z_pivot + r_k - t_leaf, z_pivot + r_k].
        lid_leaf_hi = self.z_pivot + r_k
        lid_leaf_lo = lid_leaf_hi - t_leaf
        lid_wall_lo = max(lid_leaf_lo, self.lid_rim_z + 0.4)
        lid_wall_hi = min(
            self.total_closed_height,
            max(lid_leaf_hi, lid_wall_lo + t_leaf),
        )
        lid_bridge = self._build_hinge_bridge(
            z_leaf_lo=lid_leaf_lo,
            z_leaf_hi=lid_leaf_hi,
            z_wall_lo=lid_wall_lo,
            z_wall_hi=lid_wall_hi,
            z_min_bound=self.lid_rim_z,
            z_max_bound=self.total_closed_height,
            ramp_up=False,
        )
        lid_closed = lid_closed.union(lid_bridge).union(leaf_b_closed)

        # 5. Front latch (snap clasp or matching disc-magnet bosses).
        if self.latch_type == "snap":
            base_boss, base_pocket, lid_hook = self._build_snap_features()
            base = base.union(base_boss).cut(base_pocket)
            lid_closed = lid_closed.union(lid_hook)
        else:
            base_add, base_cut, lid_add, lid_cut = self._build_magnet_features()
            base = base.union(base_add).cut(base_cut)
            lid_closed = lid_closed.union(lid_add).cut(lid_cut)

        # 6. Pivot Lid around the hinge axis by +open_angle (right-hand about +X
        #    swings Lid backward toward -Y and lays its outer top on Z = 0 at 180 deg).
        if self.open_angle != 0.0:
            lid = lid_closed.rotate("X", self.open_angle, origin=pivot_pos)
        else:
            lid = lid_closed

        assert base.solid_count == 1, (
            f"HingedStorageBox Base expected 1 solid, got {base.solid_count}"
        )
        assert lid.solid_count == 1, (
            f"HingedStorageBox Lid expected 1 solid, got {lid.solid_count}"
        )
        return base, lid

    def _ensure_built(self) -> None:
        if self._base_solid is None or self._lid_solid is None:
            self._base_solid, self._lid_solid = self._build_halves()

    @property
    def base_solid(self) -> Solid:
        """Monolithic Base solid (``solid_count == 1``)."""
        self._ensure_built()
        assert self._base_solid is not None
        return self._base_solid

    @property
    def lid_solid(self) -> Solid:
        """Monolithic Lid solid positioned at ``open_angle`` (``solid_count == 1``)."""
        self._ensure_built()
        assert self._lid_solid is not None
        return self._lid_solid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of ``Base`` and ``Lid``."""
        from vibe_cading.geometry import Assembly

        lid_explode = (
            (0.0, 0.0, 1.0) if self.open_angle <= 90.0 else (0.0, -1.0, 0.0)
        )
        asm = Assembly(name="HingedStorageBox")
        asm.add(
            self.base_solid,
            name="Base",
            color="steelblue",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.lid_solid,
            name="Lid",
            color="lightsteelblue",
            explosion_vector=lid_explode,
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ordered ``(solid, name, color)`` tuples for ``Base`` and ``Lid``."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Multi-body compound combining ``Base`` and ``Lid`` without fusing them."""
        return self.to_assembly().solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready slightly open hinged storage box demo."""
        params = {"open_angle": 35.0}
        params.update(kwargs)
        box = cls(**params)
        return box.assembly_pieces()
