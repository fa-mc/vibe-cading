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
  and its mating rim at ``Z = base_height - gap_z``.
* **Rear wall (hinge side)** is at ``Y = -width / 2``; **front wall (latch
  side)** is at ``Y = +width / 2``.
* **Hinge pivot axis** runs parallel to ``X`` through
  ``(0, y_pivot, z_pivot)`` where ``z_pivot = (base_height + lid_height) / 2``.
  Alternating per-knuckle bed-contacting pedestals support every knuckle down
  to ``Z = 0`` in the print-flat state (``open_angle = 180.0``) without
  floating cantilevers and fold cleanly into the rear envelope when closed.
  * At ``open_angle = 0.0`` (closed clamshell), the Lid sits directly above the
    Base with ``Z ∈ [base_height, base_height + lid_height]`` and zero
    Base/Lid intersection.
  * At ``open_angle = 180.0`` (print-flat), the Lid rotates ``180°`` around the
    hinge axis so its outer top face and odd hinge pedestals land exactly on
    ``Z = 0`` (coplanar with the Base bottom and even hinge pedestals).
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

# Hinge sizing defaults (z_pivot >= 7.0 mm always, so 8.0 mm knuckle always fits).
_KNUCKLE_DIA: float = 8.0
_HINGE_LEAF_THICKNESS: float = 3.0
_MIN_HINGE_WIDTH: float = 20.0
# Pedestal reaches 0.72 * R_k past pivot (> sin(45 deg) = 0.7071) so 100% of
# each knuckle's > 45 deg lower cylindrical overhang is supported down to Z=0.
_PEDESTAL_PAST_PIVOT_RATIO: float = 0.72

# XY-plane leaf-spring snap latch defaults (hook barb via CantileverSnapFit).
_SNAP_SPRING_THICKNESS: float = 1.35  # 3e continuous XY perimeters
_SNAP_HOOK_DEPTH: float = 0.90
_SNAP_INSERTION_ANGLE: float = 35.0
_SNAP_RETENTION_ANGLE: float = 45.0
_SNAP_ANCHOR_WIDTH: float = 4.0
_SNAP_TONGUE_WIDTH: float = 6.0
_SNAP_TONGUE_THICKNESS: float = 2.4
_SNAP_TIP_END_MARGIN: float = 0.5
_SNAP_CATCH_LIP_HEIGHT: float = 2.0
_SNAP_SPRING_TIP_HEIGHT: float = 10.0  # caps spring beam height near free tip
_SNAP_MIN_SPRING_LENGTH: float = 20.0  # L_eff >= 16.5 mm -> eps <= 0.67% (SF >= 2.2 PLA)
_SNAP_MAX_SPRING_LENGTH: float = 26.0
# Maximum opening-arc tangent tilt from vertical so the 45° snap barb retains
# cleanly without slipping out (base >> lid) or over-deflecting (lid >> base).
_SNAP_MAX_ARC_TILT_DEG: float = 16.0
# Safe PLA bending-strain ceilings using exact circular-arc peak deflection.
_SNAP_MAX_LEFF_STRAIN: float = 0.010
_SNAP_MAX_INBOARD_STRAIN: float = 0.0145

# Magnet latch defaults (composed via DiscMagnet.d6x2).
_MAGNET_DIAMETER: float = 6.0
_MAGNET_THICKNESS: float = 2.0
_MAGNET_BOSS_WALL: float = 1.8
_MAGNET_BOSS_FLOOR: float = 2.0

_VALUE_DOC = {
    "HingedStorageBox.latch_type": {
        "snap": (
            "XY-plane bed-supported leaf-spring clasp on Base engaging a "
            "CantileverSnapFit barb on Lid (default)"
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
    ``Lid`` via alternating per-knuckle bed-contacting pedestals) and either an
    XY-plane compliant leaf-spring clasp engaging
    :class:`~vibe_cading.mechanical.joints.snap_fit.CantileverSnapFit`
    (``latch_type="snap"``) or matching
    :class:`~vibe_cading.mechanical.magnets.DiscMagnet` pockets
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
        ``dividers_x + 1`` equal-width compartments (``>= 0``; default ``1``).
    dividers_y:
        Number of internal Base divider walls splitting ``Y`` into
        ``dividers_y + 1`` equal-depth compartments (``>= 0``; default ``0``).
    latch_type:
        Front closure mechanism: ``"snap"`` (XY-plane leaf-spring clasp) or
        ``"magnet"`` (matching 6×2 mm disc magnet pockets). Default ``"snap"``.
    open_angle:
        Lid opening angle in degrees within ``[0.0, 180.0]``: ``0.0`` is the
        closed clamshell; ``180.0`` lays the Lid flat with its outer face and
        hinge pedestals coplanar with the Base bottom at ``Z = 0`` for
        support-free print-in-place printing. Default ``0.0``.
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

        min_base_h = 8.0
        min_lid_h = 6.0
        if base_h_f < min_base_h:
            raise ValueError(
                f"base_height must be >= {min_base_h:.1f} mm (got {base_h_f:.2f})"
            )
        if lid_h_f < min_lid_h:
            raise ValueError(
                f"lid_height must be >= {min_lid_h:.1f} mm (got {lid_h_f:.2f})"
            )

        # Validate equal-compartment divider fit inside the Base cavity.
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
        knuckle_dia = _KNUCKLE_DIA
        hinge_leaf_t = _HINGE_LEAF_THICKNESS

        face_gap = prof.free.radial
        r_slot = knuckle_dia / 2.0 + 2.0 * face_gap
        # Exact r_slot leaf length lets PrintInPlaceHinge's clearance cutouts
        # remove all opposite-band plate strips while keeping each knuckle's own
        # band flush with its bed-contacting pedestal.
        hinge_leaf_len = r_slot
        hinge_wall_gap = max(0.6, 3.0 * face_gap)
        y_rear = -width_f / 2.0
        y_front = width_f / 2.0
        y_pivot = y_rear - (hinge_leaf_len + hinge_wall_gap)

        base_rim_z = base_h_f - gap_z
        lid_rim_z = base_h_f
        total_closed_h = base_h_f + lid_h_f
        divider_top_z = max(floor_t + 1.0, base_rim_z - _DIVIDER_RIM_SETBACK)

        # Snap-latch vs magnet-latch derived parameters (only read prof.slip when magnet).
        snap_clearance = 0.0
        snap_spring_len = 0.0
        snap_effective_arm = 0.0
        snap_peak_deflection = 0.0
        snap_strain = 0.0
        snap_tongue_len = 0.0
        snap_h_ins = 0.0
        snap_back_gap = 0.0
        mag_depth = 0.0
        mag_pocket_r = 0.0
        mag_boss_r = 0.0
        mag_xs: tuple[float, ...] = ()

        if latch_type == "snap":
            snap_clearance = max(0.05, prof.free.radial)
            snap_spring_len = min(
                _SNAP_MAX_SPRING_LENGTH,
                max(_SNAP_MIN_SPRING_LENGTH, flat_x_span * 0.40),
            )
            snap_total_x = _SNAP_ANCHOR_WIDTH + snap_spring_len
            if snap_total_x + 2.0 > flat_x_span:
                raise ValueError(
                    f"length={length_f:.2f} mm leaves flat front span {flat_x_span:.2f} mm "
                    f"(need >= {snap_total_x + 2.0:.2f} mm for low-strain XY snap clasp)"
                )
            snap_h_ins = _SNAP_HOOK_DEPTH / math.tan(math.radians(_SNAP_INSERTION_ANGLE))
            snap_tongue_len = _SNAP_CATCH_LIP_HEIGHT + _SNAP_HOOK_DEPTH + 2.0 * snap_clearance
            min_snap_rim = snap_tongue_len + snap_h_ins + 1.2
            if base_rim_z < min_snap_rim:
                raise ValueError(
                    f"base_height={base_h_f:.2f} mm is too short for the front snap clasp "
                    f"(need >= {min_snap_rim + gap_z:.2f} mm)"
                )

            # Validate opening-arc tangent tilt at the front clasp relative to
            # the 45° snap barb (prevents retention loss when base >> lid and
            # spring over-deflection when lid >> base).
            r_front = y_front - y_pivot
            arc_tilt_rad = abs(math.atan2(0.5 * (base_h_f - lid_h_f), r_front))
            max_tilt_rad = math.radians(_SNAP_MAX_ARC_TILT_DEG)
            if arc_tilt_rad > max_tilt_rad:
                max_diff = 2.0 * r_front * math.tan(max_tilt_rad)
                raise ValueError(
                    f"latch_type='snap' requires |base_height - lid_height| <= "
                    f"{max_diff:.1f} mm for width={width_f:.1f} mm so the hinge "
                    f"opening arc stays within ±{_SNAP_MAX_ARC_TILT_DEG:.0f}° "
                    f"(got {abs(base_h_f - lid_h_f):.1f} mm, tilt="
                    f"{math.degrees(arc_tilt_rad):.1f}°); use latch_type='magnet' "
                    "or increase width / balance heights"
                )

            # Exact circular-arc clearance angle for the tongue tip to clear base_rim_z,
            # guaranteeing zero rigid front-wall binding across all valid geometries.
            z_tip = base_rim_z - snap_tongue_len - snap_h_ins
            dz_tip = z_tip - z_pivot
            dz_rim = base_rim_z - z_pivot
            r_tip = math.hypot(r_front, dz_tip)
            ratio = max(-1.0, min(1.0, dz_rim / r_tip))
            theta_clear = max(
                0.0,
                math.asin(ratio) - math.atan2(dz_tip, r_front),
            ) + math.radians(1.5)
            # Exact inward-sweep clearance: (r_front + gap)*cos(theta) - dz_rim*sin(theta) > r_front.
            cos_th = max(0.2, math.cos(theta_clear))
            inward_sweep = (
                r_front * (1.0 - cos_th) + max(0.0, dz_rim) * math.sin(theta_clear)
            ) / cos_th
            snap_back_gap = max(snap_clearance + 0.4, inward_sweep + 0.45)

            # Closed-form circular-arc peak spring deflection & retention check
            # for the barb tip rising from z_barb to base_rim_z.
            y_barb_rel = r_front + snap_back_gap + _SNAP_TONGUE_THICKNESS + _SNAP_HOOK_DEPTH
            z_barb_rel = (base_rim_z - snap_tongue_len) - z_pivot
            r_barb = math.hypot(y_barb_rel, z_barb_rel)
            if z_barb_rel <= 0.0 <= dz_rim:
                y_max_arc = r_barb
            elif dz_rim < 0.0:
                y_max_arc = math.sqrt(max(0.0, r_barb * r_barb - dz_rim * dz_rim))
            else:
                y_max_arc = y_barb_rel
            snap_peak_deflection = _SNAP_HOOK_DEPTH + max(0.0, y_max_arc - y_barb_rel)

            # True cantilever load-application arm from anchor end to tongue center.
            tip_offset = 0.5 * _SNAP_TONGUE_WIDTH + _SNAP_TIP_END_MARGIN
            snap_effective_arm = snap_spring_len - tip_offset
            snap_inboard_arm = snap_effective_arm - 0.5 * _SNAP_TONGUE_WIDTH
            snap_strain = (
                1.5
                * _SNAP_SPRING_THICKNESS
                * snap_peak_deflection
                / (snap_effective_arm * snap_effective_arm)
            )
            snap_inboard_strain = (
                1.5
                * _SNAP_SPRING_THICKNESS
                * snap_peak_deflection
                / (snap_inboard_arm * snap_inboard_arm)
            )
            if (
                snap_strain > _SNAP_MAX_LEFF_STRAIN
                or snap_inboard_strain > _SNAP_MAX_INBOARD_STRAIN
            ):
                raise ValueError(
                    f"latch_type='snap' circular-arc deflection "
                    f"({snap_peak_deflection:.2f} mm) exceeds safe PLA strain "
                    f"(L_eff strain={snap_strain * 100:.2f}%, inboard="
                    f"{snap_inboard_strain * 100:.2f}%); use latch_type='magnet', "
                    "increase length, or reduce lid_height - base_height"
                )

            # Ensure positive radial barb engagement remains >= 0.5 * hook_depth
            # when the barb tip reaches Base's catch lip shelf (base_height >> lid_height).
            z_shelf_rel = (base_rim_z - _SNAP_CATCH_LIP_HEIGHT) - z_pivot
            y_at_shelf = math.sqrt(max(0.0, r_barb * r_barb - z_shelf_rel * z_shelf_rel))
            eff_engagement = y_at_shelf - (y_barb_rel - _SNAP_HOOK_DEPTH + snap_clearance)
            if eff_engagement < 0.50 * _SNAP_HOOK_DEPTH:
                raise ValueError(
                    f"latch_type='snap' inward opening arc reduces radial barb "
                    f"engagement to {eff_engagement:.2f} mm (< {0.50 * _SNAP_HOOK_DEPTH:.2f} mm); "
                    "use latch_type='magnet' or reduce base_height - lid_height"
                )
        else:
            mag_depth = _MAGNET_THICKNESS + prof.slip.axial
            mag_pocket_r = _MAGNET_DIAMETER / 2.0 + prof.slip.radial
            mag_boss_r = mag_pocket_r + _MAGNET_BOSS_WALL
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
                mag_xs = (-x_mag, x_mag)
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
        # Snapshot resolved profile so precomputed layout and lazy geometry stay locked.
        self._profile: ToleranceProfile = prof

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
        self.compartment_x: float = comp_x
        self.compartment_y: float = comp_y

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

        self.snap_spring_length: float = snap_spring_len
        self.snap_effective_arm: float = snap_effective_arm
        self.snap_peak_deflection: float = snap_peak_deflection
        self.snap_spring_strain: float = snap_strain
        self.snap_tongue_width: float = _SNAP_TONGUE_WIDTH
        self.snap_tongue_length: float = snap_tongue_len
        self.snap_back_gap: float = snap_back_gap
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
        """Resolved :class:`ToleranceProfile` snapshot for this box instance."""
        return self._profile

    def _build_knuckle_pedestals(
        self,
        knuckle_ranges: list[tuple[float, float, int]],
        *,
        is_base: bool,
    ) -> Solid:
        """Build alternating per-knuckle bed-contacting pedestals in closed frame.

        Each pedestal stays strictly inside its own knuckle's X-band (preserving
        full ``face_gap`` separation from opposite knuckles) and extends continuously
        to the print bed (``Z = 0`` for Base; ``Z = total_closed_height`` in closed
        frame for Lid, which rotates onto ``Z = 0`` at ``open_angle = 180.0``).
        """
        bd = require_build123d("HingedStorageBox")
        from vibe_cading.geometry import Solid

        r_k = self.knuckle_diameter / 2.0
        y_ped_outer = self.y_pivot - r_k * _PEDESTAL_PAST_PIVOT_RATIO
        y_wall_clear = self.y_rear - self.hinge_wall_gap
        y_wall_embed = self.y_rear + self.wall_thickness * 0.55

        if is_base:
            z_step = min(self.z_pivot, self.base_rim_z - 0.4)
            if z_step >= self.z_pivot - 1e-6:
                yz_pts = [
                    (y_ped_outer, 0.0),
                    (y_wall_embed, 0.0),
                    (y_wall_embed, self.z_pivot),
                    (y_ped_outer, self.z_pivot),
                ]
            else:
                yz_pts = [
                    (y_ped_outer, 0.0),
                    (y_wall_embed, 0.0),
                    (y_wall_embed, z_step),
                    (y_wall_clear, z_step),
                    (y_wall_clear, self.z_pivot),
                    (y_ped_outer, self.z_pivot),
                ]
        else:
            z_step = max(self.z_pivot, self.lid_rim_z + 0.4)
            if z_step <= self.z_pivot + 1e-6:
                yz_pts = [
                    (y_ped_outer, self.z_pivot),
                    (y_wall_embed, self.z_pivot),
                    (y_wall_embed, self.total_closed_height),
                    (y_ped_outer, self.total_closed_height),
                ]
            else:
                yz_pts = [
                    (y_ped_outer, self.z_pivot),
                    (y_wall_clear, self.z_pivot),
                    (y_wall_clear, z_step),
                    (y_wall_embed, z_step),
                    (y_wall_embed, self.total_closed_height),
                    (y_ped_outer, self.total_closed_height),
                ]

        combined: Solid | None = None
        for y_min, y_max, _idx in knuckle_ranges:
            # PrintInPlaceHinge is rotated +90 deg around Z: hinge +Y -> box -X.
            x_lo = -y_max
            x_hi = -y_min
            kw = x_hi - x_lo
            with bd.BuildPart() as bp:
                with bd.BuildSketch(bd.Plane.YZ.offset(x_lo)):
                    bd.Polygon(*yz_pts, align=None)
                bd.extrude(amount=kw)
            ped = Solid.from_native(bp)
            combined = ped if combined is None else combined.union(ped)

        assert combined is not None
        return combined

    def _build_snap_features(self) -> tuple[Solid, Solid]:
        """Return ``(base_clasp_add, lid_hook_add)`` in closed frame.

        Base carries a bed-contacting anchor pillar and an XY-plane compliant
        leaf spring (45°-beveled underside bounding tip beam height so actuation
        force stays light and independent of tall ``base_height``, XY root
        fillet, and 45°-beveled top catch lip).  Lid carries a downward-pointing
        latch tongue composed from :class:`CantileverSnapFit` with root stress
        relief and outward ``+Y`` barb engaging Base's catch lip cleanly.
        """
        bd = require_build123d("HingedStorageBox")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.joints.snap_fit import CantileverSnapFit

        c = self.snap_clearance
        spring_len = self.snap_spring_length
        anchor_w = _SNAP_ANCHOR_WIDTH
        total_x = anchor_w + spring_len
        x_left = -0.5 * total_x
        x_anchor_end = x_left + anchor_w
        x_right = 0.5 * total_x

        y_wall_embed = self.y_front - self.wall_thickness * 0.55
        y_tongue_in = self.y_front + self.snap_back_gap
        y_tongue_out = y_tongue_in + _SNAP_TONGUE_THICKNESS
        y_barb_tip = y_tongue_out + _SNAP_HOOK_DEPTH
        y_bar_inner = y_barb_tip + c
        y_bar_outer = y_bar_inner + _SNAP_SPRING_THICKNESS
        y_lip_in = y_tongue_out + c

        # 1. Base XY-plane anchor + flexing beam (full Z), then trim the beam's
        #    underside along an exact 45° line from the free tip to cap beam
        #    height (keeping actuation force bounded and zero >45° overhang).
        slot_y = y_bar_inner - self.y_front
        r_root = min(1.4, 0.45 * slot_y)
        with bd.BuildSketch(bd.Plane.XY) as sk_spring:
            bd.Polygon(
                (x_left, y_wall_embed),
                (x_anchor_end, y_wall_embed),
                (x_anchor_end, y_bar_inner),
                (x_right, y_bar_inner),
                (x_right, y_bar_outer),
                (x_left, y_bar_outer),
                align=None,
            )
            root_verts = [
                v
                for v in sk_spring.vertices()
                if abs(v.X - x_anchor_end) < 1e-4 and abs(v.Y - y_bar_inner) < 1e-4
            ]
            if root_verts and r_root >= 0.4:
                bd.fillet(root_verts, radius=r_root)
        with bd.BuildPart() as bp_spring:
            bd.extrude(sk_spring.sketch, amount=self.base_rim_z)
        base_spring = Solid.from_native(bp_spring)

        z_tip_bot = self.base_rim_z - _SNAP_SPRING_TIP_HEIGHT
        if z_tip_bot > 0.4:
            # Plane.XZ has local X = +X, local Y = +Z, normal = -Y.
            # Cut below the 45° slope rising from anchor/bed up to (x_right, z_tip_bot).
            z_at_anchor = z_tip_bot - spring_len
            if z_at_anchor >= 0.0:
                trim_pts = [
                    (x_anchor_end, -1.0),
                    (x_right + 1.0, -1.0),
                    (x_right + 1.0, z_tip_bot),
                    (x_right, z_tip_bot),
                    (x_anchor_end, z_at_anchor),
                ]
            else:
                x_bed_start = x_right - z_tip_bot
                trim_pts = [
                    (x_bed_start, -1.0),
                    (x_right + 1.0, -1.0),
                    (x_right + 1.0, z_tip_bot),
                    (x_right, z_tip_bot),
                    (x_bed_start, 0.0),
                ]
            # Start cleanly past the full XY root fillet (y_bar_inner - r_root)
            # while staying strictly outboard of Base's front wall so no thin
            # vertical fillet fin remains on tall bases.
            y_trim_in = max(self.y_front + 0.1, y_bar_inner - r_root - 0.5)
            with bd.BuildPart() as bp_trim:
                with bd.BuildSketch(bd.Plane.XZ.offset(-y_trim_in)):
                    bd.Polygon(*trim_pts, align=None)
                bd.extrude(amount=-(y_bar_outer + 1.0 - y_trim_in))
            base_spring = base_spring.cut(Solid.from_native(bp_trim))

        # 2. Base 45°-beveled top catch lip at the free tip of the leaf spring.
        x_catch_center = x_right - 0.5 * self.snap_tongue_width - _SNAP_TIP_END_MARGIN
        x_lip_lo = x_catch_center - 0.5 * self.snap_tongue_width - 0.5
        x_lip_hi = x_right
        z_lip_shelf = self.base_rim_z - _SNAP_CATCH_LIP_HEIGHT
        z_lip_ramp_bot = z_lip_shelf - (y_bar_inner - y_lip_in)

        lip_yz = [
            (y_bar_inner, z_lip_ramp_bot),
            (y_bar_outer, z_lip_ramp_bot),
            (y_bar_outer, self.base_rim_z),
            (y_lip_in, self.base_rim_z),
            (y_lip_in, z_lip_shelf),
        ]
        with bd.BuildPart() as bp_lip:
            with bd.BuildSketch(bd.Plane.YZ.offset(x_lip_lo)):
                bd.Polygon(*lip_yz, align=None)
            bd.extrude(amount=x_lip_hi - x_lip_lo)
        base_clasp_add = base_spring.union(Solid.from_native(bp_lip))

        # 3. Lid latch tongue composed from CantileverSnapFit (barb facing +Y).
        snap = CantileverSnapFit(
            length=self.snap_tongue_length,
            width=self.snap_tongue_width,
            thickness=_SNAP_TONGUE_THICKNESS,
            hook_depth=_SNAP_HOOK_DEPTH,
            insertion_angle=_SNAP_INSERTION_ANGLE,
            retention_angle=_SNAP_RETENTION_ANGLE,
            clearance=c,
        )
        # Rotate CantileverSnapFit so +Z_snap -> -Z_box (down from Lid),
        # +X_snap -> +Y_box (barb outward into Base's spring recess), +Y_snap -> +X_box.
        lid_root_lo = self.lid_rim_z + 0.2
        male_overlap = (self.total_closed_height - self.base_rim_z) - 0.5
        male_barb = (
            snap.male(overlap=max(1.5, male_overlap))
            .rotate("X", 180.0)
            .rotate("Z", 90.0)
            .translate((x_catch_center, y_tongue_in, self.base_rim_z))
        )

        # Bed-contacting Lid front mounting rib with a 45° root transition flare
        # into the tongue above lid_rim_z (self-supporting at open_angle=180°).
        chamf = min(1.0, 0.5 * self.snap_back_gap)
        rib_yz = [
            (y_wall_embed, lid_root_lo + chamf),
            (self.y_front, lid_root_lo + chamf),
            (y_tongue_in, lid_root_lo),
            (y_tongue_out, lid_root_lo),
            (y_tongue_out, self.total_closed_height),
            (y_wall_embed, self.total_closed_height),
        ]
        with bd.BuildPart() as bp_lid_rib:
            with bd.BuildSketch(bd.Plane.YZ.offset(x_catch_center - 0.5 * self.snap_tongue_width)):
                bd.Polygon(*rib_yz, align=None)
            bd.extrude(amount=self.snap_tongue_width)
        lid_hook_add = Solid.from_native(bp_lid_rib).union(male_barb)

        return base_clasp_add, lid_hook_add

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
        y_mag = self.y_front + self.magnet_pocket_radius
        y_boss_outer = y_mag + boss_r
        y_wall_embed = self.y_front - self.wall_thickness * 0.55
        protrusion = y_boss_outer - self.y_front

        boss_h = mag_depth + _MAGNET_BOSS_FLOOR
        z_base_boss_lo = max(0.0, self.base_rim_z - boss_h)
        z_lid_boss_hi = min(self.total_closed_height, self.lid_rim_z + boss_h)

        def _make_beveled_boss(
            z_rim: float,
            z_flat: float,
            z_bed_limit: float,
            *,
            below: bool,
        ) -> Solid:
            """Full-width exact-45° beveled front rim magnet boss."""
            headroom = (z_flat - z_bed_limit) if below else (z_bed_limit - z_flat)
            if headroom <= 1e-6:
                pts = [
                    (y_wall_embed, z_bed_limit),
                    (y_boss_outer, z_bed_limit),
                    (y_boss_outer, z_rim),
                    (y_wall_embed, z_rim),
                ]
            elif headroom >= protrusion:
                z_tip = (z_flat - protrusion) if below else (z_flat + protrusion)
                pts = [
                    (y_wall_embed, z_tip),
                    (self.y_front, z_tip),
                    (y_boss_outer, z_flat),
                    (y_boss_outer, z_rim),
                    (y_wall_embed, z_rim),
                ]
            else:
                y_bed_start = y_boss_outer - headroom
                pts = [
                    (y_wall_embed, z_bed_limit),
                    (y_bed_start, z_bed_limit),
                    (y_boss_outer, z_flat),
                    (y_boss_outer, z_rim),
                    (y_wall_embed, z_rim),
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
            self.base_rim_z, z_base_boss_lo, 0.0, below=True
        )
        single_lid_lug = _make_beveled_boss(
            self.lid_rim_z, z_lid_boss_hi, self.total_closed_height, below=False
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

        # 2. Equal-compartment internal Base dividers terminating below rim.
        div_h = self.divider_top_z - (floor_t - 0.5)
        if self.dividers_x > 0:
            for idx in range(1, self.dividers_x + 1):
                dx = (
                    -inner_l / 2.0
                    + idx * self.compartment_x
                    + (idx - 0.5) * self.divider_thickness
                )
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
            for idx in range(1, self.dividers_y + 1):
                dy = (
                    -inner_w / 2.0
                    + idx * self.compartment_y
                    + (idx - 0.5) * self.divider_thickness
                )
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

        base_pedestals = self._build_knuckle_pedestals(
            hinge._get_knuckle_ranges(0), is_base=True
        )
        lid_pedestals = self._build_knuckle_pedestals(
            hinge._get_knuckle_ranges(1), is_base=False
        )
        base = base.union(base_pedestals).union(leaf_a)
        lid_closed = lid_closed.union(lid_pedestals).union(leaf_b_closed)

        # Re-cut PrintInPlaceHinge female conical sockets after unioning Lid's
        # odd pedestals so the pedestals never refill the upper socket cavities.
        for left_idx, right_idx, y_gap in hinge._gaps_list:
            if left_idx % 2 == 0:
                soc = (
                    hinge._build_socket(y_gap, 1)
                    .rotate("Y", 180.0)
                    .rotate("Z", 90.0)
                    .translate(pivot_pos)
                )
                lid_closed = lid_closed.cut(soc)
            elif right_idx % 2 == 0:
                soc = (
                    hinge._build_socket(y_gap, -1)
                    .rotate("Y", 180.0)
                    .rotate("Z", 90.0)
                    .translate(pivot_pos)
                )
                lid_closed = lid_closed.cut(soc)

        # 5. Front latch (XY leaf-spring snap clasp or matching disc-magnet bosses).
        if self.latch_type == "snap":
            base_clasp, lid_hook = self._build_snap_features()
            base = base.union(base_clasp)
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
