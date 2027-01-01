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
  Alternating per-knuckle tangent ``<= 45°`` corbel brackets blend smoothly off
  the cylindrical hinge barrel into each half's rear wall strictly within its
  own knuckle X-band so every knuckle prints support-free at
  ``open_angle = 180.0`` while keeping the closed outer barrel sleek and round.
  * At ``open_angle = 0.0`` (closed clamshell), the Lid sits directly above the
    Base with ``Z ∈ [base_height, base_height + lid_height]`` and zero
    Base/Lid intersection.
  * At ``open_angle = 180.0`` (print-flat), the Lid rotates ``180°`` around the
    hinge axis so its outer top face lands exactly on ``Z = 0`` (coplanar with
    the Base bottom).
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.design.intent import (
    BBoxSelector,
    BodySelector,
    BodySpec,
    CylinderSelector,
    FeatureConstraint,
    FeatureIntent,
    GeometryRef,
    LayerHeightRange,
    LoadCase,
    ManufacturingIntent,
    MaterialRecommendation,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    Provenance,
    RegionRequirement,
    ReinforcedRegion,
    ServiceEnvironment,
    StructuralIntent,
)
from vibe_cading.mechanical._intent_helpers import (
    bbox_tuple,
    fdm_slicing_hints,
    functional_material_intent,
    r6,
    rotate_point_about_x,
    rotate_vec_about_x,
    tolerance_contract_from_profile,
)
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
# Tangent corbel minimum dz/du slope (1.02 -> 44.4° from vertical, strictly
# < 45° C1 overhang limit) and structural neck/wall-attachment floors.
_CORBEL_MIN_SLOPE: float = 1.02
_CORBEL_MIN_ARM_THICKNESS: float = 3.0
_CORBEL_MIN_WALL_ATTACH: float = 3.0

# Symmetric dual-arm XY-plane snap latch defaults (centered barb via CantileverSnapFit).
# 1.10 mm root -> 0.95 mm tip (> 2e = 0.90 mm) keeps cyclic PLA strain < 0.75%
# (SF >= 2.0) and light one-thumb opening force (~13 N) on default boxes.
_SNAP_SPRING_ROOT_THICKNESS: float = 1.10
_SNAP_SPRING_TIP_THICKNESS: float = 0.95  # > 2e (= 0.90 mm) tapered tip for low strain
_SNAP_HOOK_DEPTH: float = 0.90
_SNAP_INSERTION_ANGLE: float = 35.0
_SNAP_RETENTION_ANGLE: float = 45.0
_SNAP_ANCHOR_WIDTH: float = 2.0
_SNAP_TONGUE_WIDTH: float = 5.4
_SNAP_THUMB_TAB_WIDTH: float = 12.0
_SNAP_THUMB_TAB_LAND_HEIGHT: float = 1.5
_SNAP_THUMB_TAB_LIP_OVERHANG: float = 1.6  # proud of clasp bar for positive thumb lift
_SNAP_TONGUE_THICKNESS: float = 2.4
_SNAP_CATCH_LIP_HEIGHT: float = 2.0
_SNAP_SPRING_TIP_HEIGHT: float = 5.0
_SNAP_MIN_ARM_LENGTH: float = 11.5
_SNAP_TARGET_CLASP_WIDTH: float = 35.2  # balanced proportion with SF >= 2.0 PLA strain
_SNAP_MAX_CLASP_WIDTH: float = 44.0  # widens adaptively only for high-deflection tall-lid arcs
_SNAP_TARGET_INBOARD_STRAIN: float = 0.0110
_SNAP_TARGET_LEFF_STRAIN: float = 0.0072
# Compact single-arm fallback constants (preserves full main-branch miniature size range).
_SNAP_SINGLE_SPRING_THICKNESS: float = 1.35  # 3e continuous XY perimeters
_SNAP_SINGLE_ANCHOR_WIDTH: float = 4.0
_SNAP_SINGLE_TONGUE_WIDTH: float = 6.0
_SNAP_SINGLE_TIP_END_MARGIN: float = 0.5
_SNAP_SINGLE_MIN_SPRING_LENGTH: float = 20.0
_SNAP_SINGLE_MAX_SPRING_LENGTH: float = 26.0
_SNAP_SINGLE_TIP_HEIGHT: float = 10.0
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
            "Centered symmetric dual-arm XY-plane compliant clasp on Base engaging a "
            "centered CantileverSnapFit barb & thumb tab on Lid (default)"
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


def _tapered_cantilever_strain_coeff(t_tip: float, t_root: float) -> float:
    """Exact Euler-Bernoulli peak-strain coefficient ``C`` in
    ``eps_max = C * t_root * y / L^2`` for a cantilever with linear thickness
    taper ``t(u) = t_tip + (t_root - t_tip) * (u / L)``.
    """
    r = t_tip / t_root
    if abs(r - 1.0) < 1e-6:
        return 1.5
    a = 1.0 - r
    val_1 = 2.0 * r - 0.5 * r * r
    val_r = math.log(r) + 1.5
    integral = (val_1 - val_r) / (a ** 3)
    xi_peak = min(1.0, r / a) if a > 0.0 else 1.0
    peak_factor = xi_peak / ((r + a * xi_peak) ** 2)
    return peak_factor / (2.0 * integral)


class HingedStorageBox:
    """Parametric print-in-place hinged storage box with dividers and latch.

    Composes :class:`~vibe_cading.mechanical.hinge.PrintInPlaceHinge` on the
    rear wall (fusing Leaf A seamlessly into ``Base`` and Leaf B seamlessly into
    ``Lid`` via sleek alternating per-knuckle tangent ``<= 45°`` corbels) and
    either a centered, symmetric dual-arm XY-plane compliant clasp engaging a
    centered :class:`~vibe_cading.mechanical.joints.snap_fit.CantileverSnapFit`
    barb & thumb tab (``latch_type="snap"``) or matching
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
        closed clamshell; ``180.0`` lays the Lid flat with its outer face
        coplanar with the Base bottom at ``Z = 0`` for support-free
        print-in-place printing. Default ``0.0``.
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
        # band flush with its tangent corbel bracket.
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
        snap_clasp_mode: Literal["symmetric", "single", "none"] = "none"
        snap_clearance = 0.0
        snap_clasp_width = 0.0
        snap_split_gap = 0.0
        snap_spring_root_t = _SNAP_SPRING_ROOT_THICKNESS
        snap_spring_len = 0.0
        snap_effective_arm = 0.0
        snap_inboard_arm = 0.0
        snap_peak_deflection = 0.0
        snap_strain = 0.0
        snap_inboard_strain = 0.0
        snap_tongue_w = _SNAP_TONGUE_WIDTH
        snap_tongue_len = 0.0
        snap_h_ins = 0.0
        snap_back_gap = 0.0
        mag_depth = 0.0
        mag_pocket_r = 0.0
        mag_boss_r = 0.0
        mag_xs: tuple[float, ...] = ()

        if latch_type == "snap":
            snap_clearance = max(0.05, prof.free.radial)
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

            # Ensure positive radial barb engagement remains >= 0.50 * hook_depth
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

            # Prefer the centered X=0 symmetric dual-arm tapered clasp whenever
            # flat_x_span allows safe PLA strain (<= 1.0% L_eff, <= 1.45% inboard);
            # fall back to the compact single-arm XY leaf spring on miniature boxes
            # so every box accepted previously continues to build cleanly.
            cand_split_gap = max(0.8, 3.2 * snap_clearance)
            x_split = 0.5 * cand_split_gap
            x_lip_outer = 0.5 * _SNAP_TONGUE_WIDTH
            x_load = 0.5 * (x_split + x_lip_outer)
            cand_root_t = _SNAP_SPRING_ROOT_THICKNESS
            coeff = _tapered_cantilever_strain_coeff(
                _SNAP_SPRING_TIP_THICKNESS, cand_root_t
            )
            req_in = math.sqrt(
                coeff
                * cand_root_t
                * snap_peak_deflection
                / _SNAP_TARGET_INBOARD_STRAIN
            )
            req_eff = math.sqrt(
                coeff
                * cand_root_t
                * snap_peak_deflection
                / _SNAP_TARGET_LEFF_STRAIN
            )
            req_x_root = max(x_lip_outer + req_in, x_load + req_eff)
            req_total_x = 2.0 * (_SNAP_ANCHOR_WIDTH + req_x_root)
            target_total_x = max(_SNAP_TARGET_CLASP_WIDTH, req_total_x)
            cand_w = min(_SNAP_MAX_CLASP_WIDTH, flat_x_span - 1.2, target_total_x)
            x_root = 0.5 * cand_w - _SNAP_ANCHOR_WIDTH
            arm_len = x_root - x_split
            eff_arm = x_root - x_load
            in_arm = x_root - x_lip_outer
            if arm_len >= _SNAP_MIN_ARM_LENGTH and in_arm > 0.0:
                cand_eff_strain = (
                    coeff * cand_root_t * snap_peak_deflection / (eff_arm * eff_arm)
                )
                cand_in_strain = (
                    coeff * cand_root_t * snap_peak_deflection / (in_arm * in_arm)
                )
                if (
                    cand_eff_strain <= _SNAP_MAX_LEFF_STRAIN
                    and cand_in_strain <= _SNAP_MAX_INBOARD_STRAIN
                ):
                    snap_clasp_mode = "symmetric"
                    snap_clasp_width = cand_w
                    snap_split_gap = cand_split_gap
                    snap_spring_root_t = cand_root_t
                    snap_spring_len = arm_len
                    snap_effective_arm = eff_arm
                    snap_inboard_arm = in_arm
                    snap_strain = cand_eff_strain
                    snap_inboard_strain = cand_in_strain
                    snap_tongue_w = _SNAP_TONGUE_WIDTH

            if snap_clasp_mode == "none":
                single_len = min(
                    _SNAP_SINGLE_MAX_SPRING_LENGTH,
                    max(_SNAP_SINGLE_MIN_SPRING_LENGTH, flat_x_span * 0.40),
                )
                single_total_x = _SNAP_SINGLE_ANCHOR_WIDTH + single_len
                if single_total_x + 2.0 > flat_x_span:
                    raise ValueError(
                        f"length={length_f:.2f} mm leaves flat front span "
                        f"{flat_x_span:.2f} mm (need >= {single_total_x + 2.0:.2f} mm "
                        "for low-strain XY snap clasp)"
                    )
                tip_offset = 0.5 * _SNAP_SINGLE_TONGUE_WIDTH + _SNAP_SINGLE_TIP_END_MARGIN
                eff_arm = single_len - tip_offset
                in_arm = eff_arm - 0.5 * _SNAP_SINGLE_TONGUE_WIDTH
                eff_strain = (
                    1.5
                    * _SNAP_SINGLE_SPRING_THICKNESS
                    * snap_peak_deflection
                    / (eff_arm * eff_arm)
                )
                in_strain = (
                    1.5
                    * _SNAP_SINGLE_SPRING_THICKNESS
                    * snap_peak_deflection
                    / (in_arm * in_arm)
                )
                if (
                    eff_strain > _SNAP_MAX_LEFF_STRAIN
                    or in_strain > _SNAP_MAX_INBOARD_STRAIN
                ):
                    raise ValueError(
                        f"latch_type='snap' circular-arc deflection "
                        f"({snap_peak_deflection:.2f} mm) exceeds safe PLA strain "
                        f"(L_eff strain={eff_strain * 100:.2f}%, inboard="
                        f"{in_strain * 100:.2f}%); use latch_type='magnet', "
                        "increase length, or reduce lid_height - base_height"
                    )
                snap_clasp_mode = "single"
                snap_clasp_width = single_total_x
                snap_split_gap = 0.0
                snap_spring_root_t = _SNAP_SINGLE_SPRING_THICKNESS
                snap_spring_len = single_len
                snap_effective_arm = eff_arm
                snap_inboard_arm = in_arm
                snap_strain = eff_strain
                snap_inboard_strain = in_strain
                snap_tongue_w = _SNAP_SINGLE_TONGUE_WIDTH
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

        self.snap_clasp_mode: Literal["symmetric", "single", "none"] = snap_clasp_mode
        self.snap_clasp_width: float = snap_clasp_width
        self.snap_split_gap: float = snap_split_gap
        self.snap_spring_root_thickness: float = snap_spring_root_t
        self.snap_spring_length: float = snap_spring_len
        self.snap_effective_arm: float = snap_effective_arm
        self.snap_inboard_arm: float = snap_inboard_arm
        self.snap_peak_deflection: float = snap_peak_deflection
        self.snap_spring_strain: float = snap_strain
        self.snap_inboard_strain: float = snap_inboard_strain
        self.snap_tongue_width: float = snap_tongue_w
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

    def _build_knuckle_corbels(
        self,
        knuckle_ranges: list[tuple[float, float, int]],
        *,
        is_base: bool,
    ) -> Solid:
        """Build sleek tangent ``<= 45°`` per-knuckle corbel brackets in closed frame.

        Each corbel stays strictly inside its own knuckle's X-band (preserving
        full ``face_gap`` separation from opposite knuckles) and meets the lower
        rear arc of the cylindrical knuckle tangentially (strictly inside the
        outer barrel radius ``R_k``, never projecting flat ears behind the hinge
        or above the Lid top face).

        Geometry is solved in the unified print-flat ``(u, z_p)`` frame where
        ``u = y - y_pivot`` increases toward the host rear wall (``u = d``) and
        ``z_p = 0`` is the print bed at ``open_angle = 180.0``.  The tangent
        slope ``s = |dz_p / du| >= 1.02`` (``<= 44.4°`` overhang) guarantees:
          1. 100% support-free printing of the knuckle barrel and hinge leaf stub
             at ``open_angle = 180.0`` (zero ``> 45°`` overhangs).
          2. Solid wall attachment ``>= 3.0 mm`` (or clean bed contact tucked
             strictly inside ``u > 0`` on very short/asymmetric shells).
          3. Zero collision with the opposite half across ``0°..180°`` rotation.
        """
        bd = require_build123d("HingedStorageBox")
        from vibe_cading.geometry import Solid

        r_k = self.knuckle_diameter / 2.0
        d = self.y_rear - self.y_pivot
        d_clear = d - self.hinge_wall_gap
        d_embed = d + self.wall_thickness * 0.55
        z_p_axis = self.z_pivot
        h_wall = self.base_rim_z if is_base else self.lid_height
        z_wall_top = (
            z_p_axis
            if h_wall >= z_p_axis + 0.4
            else max(1.0, h_wall - 0.4)
        )
        max_wall_bot = max(0.0, z_wall_top - _CORBEL_MIN_WALL_ATTACH)
        max_u_at_top = d_clear - _CORBEL_MIN_ARM_THICKNESS

        def _slope_ok(s: float) -> bool:
            hyp = math.hypot(1.0, s)
            z_d = z_p_axis - r_k * hyp - s * d
            if z_d > max_wall_bot + 1e-9:
                return False
            if z_wall_top < z_p_axis - 1e-6:
                u_at_top = (z_p_axis - r_k * hyp - z_wall_top) / s
                if u_at_top > max_u_at_top + 1e-9:
                    return False
            return True

        slope = _CORBEL_MIN_SLOPE
        if not _slope_ok(slope):
            lo, hi = _CORBEL_MIN_SLOPE, 25.0
            while not _slope_ok(hi):
                hi *= 2.0
            for _ in range(52):
                mid = 0.5 * (lo + hi)
                if _slope_ok(mid):
                    hi = mid
                else:
                    lo = mid
            slope = hi

        hyp = math.hypot(1.0, slope)
        u_tan = -r_k * slope / hyp
        z_tan = z_p_axis - r_k / hyp
        z_at_wall = z_p_axis - r_k * hyp - slope * d

        # Build CCW polygon in print-flat (u, z_p) coordinates.
        uz_pts: list[tuple[float, float]] = [(u_tan, z_tan)]
        if z_at_wall >= 0.0:
            uz_pts.append((d, z_at_wall))
            uz_pts.append((d_embed, z_at_wall))
        else:
            u_bed = (z_p_axis - r_k * hyp) / slope
            uz_pts.append((u_bed, 0.0))
            uz_pts.append((d_embed, 0.0))

        if z_wall_top >= z_p_axis - 1e-6:
            uz_pts.append((d_embed, z_p_axis))
            uz_pts.append((u_tan, z_p_axis))
        else:
            uz_pts.append((d_embed, z_wall_top))
            uz_pts.append((d_clear, z_wall_top))
            uz_pts.append((d_clear, z_p_axis))
            uz_pts.append((u_tan, z_p_axis))

        if is_base:
            yz_pts = [(self.y_pivot + u, z_p) for u, z_p in uz_pts]
        else:
            # Map print-flat (u, z_p) to closed Lid frame (reversing order for CCW).
            yz_pts = [
                (self.y_pivot + u, self.total_closed_height - z_p)
                for u, z_p in reversed(uz_pts)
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
            corbel = Solid.from_native(bp)
            combined = corbel if combined is None else combined.union(corbel)

        assert combined is not None
        return combined

    def _build_snap_features(self) -> tuple[Solid, Solid]:
        """Return ``(base_clasp_add, lid_hook_add)`` in closed frame.

        When ``self.snap_clasp_mode == "symmetric"`` (all standard & compact
        boxes ``length >= ~40 mm``), builds a strictly ``X = 0`` symmetric
        dual-arm XY-plane tapered cantilever clasp engaging a centered
        :class:`CantileverSnapFit` barb and projecting rounded thumb-lift tab
        on Lid (``+1.6 mm`` proud of the clasp bar for positive thumb catch,
        printing upward-facing at ``open_angle = 180.0`` with zero overhang).
        On miniature boxes where opposing cantilevers cannot meet the strict
        PLA strain ceiling, falls back to a compact single-arm XY leaf spring
        with the same projecting Lid thumb-lift tab.
        """
        bd = require_build123d("HingedStorageBox")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.joints.snap_fit import CantileverSnapFit

        c = self.snap_clearance
        slope_45 = _CORBEL_MIN_SLOPE
        y_wall_embed = self.y_front - self.wall_thickness * 0.55
        y_tongue_in = self.y_front + self.snap_back_gap
        y_tongue_out = y_tongue_in + _SNAP_TONGUE_THICKNESS
        y_barb_tip = y_tongue_out + _SNAP_HOOK_DEPTH
        y_lip_in = y_tongue_out + c

        if self.snap_clasp_mode == "symmetric":
            x_outer = 0.5 * self.snap_clasp_width
            x_root = x_outer - _SNAP_ANCHOR_WIDTH
            x_split = 0.5 * self.snap_split_gap
            x_lip_outer = 0.5 * self.snap_tongue_width
            root_t = self.snap_spring_root_thickness

            y_bar_inner_tip = y_barb_tip + c
            y_bar_outer = y_bar_inner_tip + _SNAP_SPRING_TIP_THICKNESS
            y_bar_inner_root = y_bar_outer - root_t

            # 1. Base symmetric dual-arm XY-plane spring frame (exact X mirror).
            slot_y = y_bar_inner_root - self.y_front
            r_root = min(1.4, 0.40 * slot_y)
            r_outer = min(1.2, 0.45 * _SNAP_ANCHOR_WIDTH)

            def _make_half_arm(sign: float) -> Solid:
                pts_xy = [
                    (sign * x_root, y_wall_embed),
                    (sign * x_outer, y_wall_embed),
                    (sign * x_outer, y_bar_outer),
                    (sign * x_split, y_bar_outer),
                    (sign * x_split, y_bar_inner_tip),
                    (sign * x_lip_outer, y_bar_inner_tip),
                    (sign * x_root, y_bar_inner_root),
                ]
                if sign < 0.0:
                    pts_xy = list(reversed(pts_xy))
                with bd.BuildSketch(bd.Plane.XY) as sk:
                    bd.Polygon(*pts_xy, align=None)
                    root_v = [
                        v
                        for v in sk.vertices()
                        if abs(v.X - sign * x_root) < 1e-4
                        and abs(v.Y - y_bar_inner_root) < 1e-4
                    ]
                    if root_v and r_root >= 0.4:
                        bd.fillet(root_v, radius=r_root)
                    outer_v = [
                        v
                        for v in sk.vertices()
                        if abs(v.X - sign * x_outer) < 1e-4
                        and abs(v.Y - y_bar_outer) < 1e-4
                    ]
                    if outer_v and r_outer >= 0.4:
                        bd.fillet(outer_v, radius=r_outer)
                with bd.BuildPart() as bp:
                    bd.extrude(sk.sketch, amount=self.base_rim_z)
                return Solid.from_native(bp)

            base_spring = _make_half_arm(1.0).union(_make_half_arm(-1.0))

            # Trim flexing arm undersides into a symmetric 44.4° arch centered
            # at X=0, and chamfer tall anchor pillars back into the front wall.
            z_tip_bot = self.base_rim_z - _SNAP_SPRING_TIP_HEIGHT
            z_at_root = z_tip_bot - slope_45 * (x_root - x_split)
            if z_tip_bot > 0.4:
                if z_at_root >= 0.0:
                    arch_pts = [
                        (-x_root, -1.0),
                        (x_root, -1.0),
                        (x_root, z_at_root),
                        (x_split, z_tip_bot),
                        (-x_split, z_tip_bot),
                        (-x_root, z_at_root),
                    ]
                else:
                    x_bed = x_split + z_tip_bot / slope_45
                    arch_pts = [
                        (-x_bed, -1.0),
                        (x_bed, -1.0),
                        (x_bed, 0.0),
                        (x_split, z_tip_bot),
                        (-x_split, z_tip_bot),
                        (-x_bed, 0.0),
                    ]
                y_trim_in = max(self.y_front + 0.1, y_bar_inner_root - r_root - 0.5)
                with bd.BuildPart() as bp_arch:
                    with bd.BuildSketch(bd.Plane.XZ.offset(-y_trim_in)):
                        bd.Polygon(*arch_pts, align=None)
                    bd.extrude(amount=-(y_bar_outer + 1.0 - y_trim_in))
                base_spring = base_spring.cut(Solid.from_native(bp_arch))

            if z_at_root > 0.4:
                protrusion = y_bar_outer - self.y_front
                z_pillar_wall = z_at_root - slope_45 * protrusion
                if z_pillar_wall >= 0.0:
                    pillar_cut_yz = [
                        (self.y_front, -1.0),
                        (y_bar_outer + 1.0, -1.0),
                        (y_bar_outer + 1.0, z_at_root),
                        (y_bar_outer, z_at_root),
                        (self.y_front, z_pillar_wall),
                    ]
                else:
                    y_pillar_bed = y_bar_outer - z_at_root / slope_45
                    pillar_cut_yz = [
                        (y_pillar_bed, -1.0),
                        (y_bar_outer + 1.0, -1.0),
                        (y_bar_outer + 1.0, z_at_root),
                        (y_bar_outer, z_at_root),
                        (y_pillar_bed, 0.0),
                    ]
                for x_lo_cut, cut_w in (
                    (x_root, _SNAP_ANCHOR_WIDTH + 1.0),
                    (-x_outer - 1.0, _SNAP_ANCHOR_WIDTH + 1.0),
                ):
                    with bd.BuildPart() as bp_pcut:
                        with bd.BuildSketch(bd.Plane.YZ.offset(x_lo_cut)):
                            bd.Polygon(*pillar_cut_yz, align=None)
                        bd.extrude(amount=cut_w)
                    base_spring = base_spring.cut(Solid.from_native(bp_pcut))

            # 2. Symmetric pair of 44.4°-beveled top catch lips flanking the center split.
            z_lip_shelf = self.base_rim_z - _SNAP_CATCH_LIP_HEIGHT
            z_lip_ramp_bot = z_lip_shelf - slope_45 * (y_bar_inner_tip - y_lip_in)
            lip_yz = [
                (y_bar_inner_tip, z_lip_ramp_bot),
                (y_bar_outer, z_lip_ramp_bot),
                (y_bar_outer, self.base_rim_z),
                (y_lip_in, self.base_rim_z),
                (y_lip_in, z_lip_shelf),
            ]
            lip_w = x_lip_outer - x_split
            base_clasp_add = base_spring
            for x_lip_lo in (-x_lip_outer, x_split):
                with bd.BuildPart() as bp_lip:
                    with bd.BuildSketch(bd.Plane.YZ.offset(x_lip_lo)):
                        bd.Polygon(*lip_yz, align=None)
                    bd.extrude(amount=lip_w)
                base_clasp_add = base_clasp_add.union(Solid.from_native(bp_lip))

            x_catch_center = 0.0
            tab_half_w = 0.5 * min(_SNAP_THUMB_TAB_WIDTH, self.snap_clasp_width - 4.0)
        else:
            # Compact single-arm XY leaf spring fallback for miniature boxes.
            spring_len = self.snap_spring_length
            anchor_w = _SNAP_SINGLE_ANCHOR_WIDTH
            total_x = anchor_w + spring_len
            x_left = -0.5 * total_x
            x_anchor_end = x_left + anchor_w
            x_right = 0.5 * total_x
            y_bar_inner = y_barb_tip + c
            y_bar_outer = y_bar_inner + _SNAP_SINGLE_SPRING_THICKNESS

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
                    if abs(v.X - x_anchor_end) < 1e-4
                    and abs(v.Y - y_bar_inner) < 1e-4
                ]
                if root_verts and r_root >= 0.4:
                    bd.fillet(root_verts, radius=r_root)
            with bd.BuildPart() as bp_spring:
                bd.extrude(sk_spring.sketch, amount=self.base_rim_z)
            base_spring = Solid.from_native(bp_spring)

            z_tip_bot = self.base_rim_z - _SNAP_SINGLE_TIP_HEIGHT
            if z_tip_bot > 0.4:
                z_at_anchor = z_tip_bot - slope_45 * spring_len
                if z_at_anchor >= 0.0:
                    trim_pts = [
                        (x_anchor_end, -1.0),
                        (x_right + 1.0, -1.0),
                        (x_right + 1.0, z_tip_bot),
                        (x_right, z_tip_bot),
                        (x_anchor_end, z_at_anchor),
                    ]
                else:
                    x_bed_start = x_right - z_tip_bot / slope_45
                    trim_pts = [
                        (x_bed_start, -1.0),
                        (x_right + 1.0, -1.0),
                        (x_right + 1.0, z_tip_bot),
                        (x_right, z_tip_bot),
                        (x_bed_start, 0.0),
                    ]
                y_trim_in = max(self.y_front + 0.1, y_bar_inner - r_root - 0.5)
                with bd.BuildPart() as bp_trim:
                    with bd.BuildSketch(bd.Plane.XZ.offset(-y_trim_in)):
                        bd.Polygon(*trim_pts, align=None)
                    bd.extrude(amount=-(y_bar_outer + 1.0 - y_trim_in))
                base_spring = base_spring.cut(Solid.from_native(bp_trim))

            x_catch_center = (
                x_right - 0.5 * self.snap_tongue_width - _SNAP_SINGLE_TIP_END_MARGIN
            )
            x_lip_lo = x_catch_center - 0.5 * self.snap_tongue_width - 0.5
            x_lip_hi = x_right
            z_lip_shelf = self.base_rim_z - _SNAP_CATCH_LIP_HEIGHT
            z_lip_ramp_bot = z_lip_shelf - slope_45 * (y_bar_inner - y_lip_in)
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

            flat_half = 0.5 * (self.length - 2.0 * self.corner_radius)
            max_tab_half = max(
                0.5 * self.snap_tongue_width,
                min(flat_half - 0.5 - abs(x_catch_center), 4.5),
            )
            tab_half_w = max_tab_half

        # 3. Lid latch tongue composed from CantileverSnapFit (barb facing +Y)
        #    and capped by a projecting, rounded ergonomic thumb-lift tab.
        snap = CantileverSnapFit(
            length=self.snap_tongue_length,
            width=self.snap_tongue_width,
            thickness=_SNAP_TONGUE_THICKNESS,
            hook_depth=_SNAP_HOOK_DEPTH,
            insertion_angle=_SNAP_INSERTION_ANGLE,
            retention_angle=_SNAP_RETENTION_ANGLE,
            clearance=c,
        )
        # Embed strictly inside the thumb tab's vertical land above lid_rim_z.
        male_overlap = min(
            _SNAP_THUMB_TAB_LAND_HEIGHT + self.parting_gap - 0.25,
            self.lid_height - 0.5,
        )
        male_barb = (
            snap.male(overlap=max(1.2, male_overlap))
            .rotate("X", 180.0)
            .rotate("Z", 90.0)
            .translate((x_catch_center, y_tongue_in, self.base_rim_z))
        )

        # Lid thumb-lift tab projects +1.6 mm past Base's outer clasp bar
        # (y_bar_outer) so a thumb catches positively under its horizontal
        # underside at z=lid_rim_z (which faces straight UP at open_angle=180°,
        # zero overhang), and blends at 44.4° into Lid's front wall below top.
        y_tab_outer = y_bar_outer + _SNAP_THUMB_TAB_LIP_OVERHANG
        tab_prot = y_tab_outer - self.y_front
        z_land_top = min(
            self.total_closed_height,
            self.lid_rim_z + _SNAP_THUMB_TAB_LAND_HEIGHT,
        )
        z_bevel_top = z_land_top + slope_45 * tab_prot
        if z_bevel_top <= self.total_closed_height:
            tab_yz = [
                (y_wall_embed, self.lid_rim_z),
                (y_tab_outer, self.lid_rim_z),
                (y_tab_outer, z_land_top),
                (self.y_front, z_bevel_top),
                (y_wall_embed, z_bevel_top),
            ]
            tab_z_hi = z_bevel_top
        else:
            y_bed_top = y_tab_outer - (self.total_closed_height - z_land_top) / slope_45
            tab_yz = [
                (y_wall_embed, self.lid_rim_z),
                (y_tab_outer, self.lid_rim_z),
                (y_tab_outer, z_land_top),
                (y_bed_top, self.total_closed_height),
                (y_wall_embed, self.total_closed_height),
            ]
            tab_z_hi = self.total_closed_height

        with bd.BuildPart() as bp_tab_profile:
            with bd.BuildSketch(bd.Plane.YZ.offset(x_catch_center - tab_half_w)):
                bd.Polygon(*tab_yz, align=None)
            bd.extrude(amount=2.0 * tab_half_w)

        # Intersect with a vertical XY rounded-corner prism so the outer vertical
        # edges of the thumb tab are smoothly rounded while keeping the 44.4°
        # upper slope normal unchanged everywhere (zero overhangs).
        r_tab_outer = min(1.2, 0.40 * tab_prot, 0.25 * tab_half_w)
        with bd.BuildSketch(bd.Plane.XY.offset(self.lid_rim_z - 0.5)) as sk_tab_xy:
            bd.Polygon(
                (x_catch_center - tab_half_w, y_wall_embed - 0.5),
                (x_catch_center + tab_half_w, y_wall_embed - 0.5),
                (x_catch_center + tab_half_w, y_tab_outer),
                (x_catch_center - tab_half_w, y_tab_outer),
                align=None,
            )
            tab_outer_vs = [
                v for v in sk_tab_xy.vertices() if abs(v.Y - y_tab_outer) < 1e-4
            ]
            if tab_outer_vs and r_tab_outer >= 0.4:
                bd.fillet(tab_outer_vs, radius=r_tab_outer)
        with bd.BuildPart() as bp_tab_xy:
            bd.extrude(sk_tab_xy.sketch, amount=(tab_z_hi - self.lid_rim_z) + 1.0)

        lid_tab = Solid.from_native(bp_tab_profile).intersect(Solid.from_native(bp_tab_xy))
        lid_hook_add = lid_tab.union(male_barb)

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

        base_corbels = self._build_knuckle_corbels(
            hinge._get_knuckle_ranges(0), is_base=True
        )
        lid_corbels = self._build_knuckle_corbels(
            hinge._get_knuckle_ranges(1), is_base=False
        )
        base = base.union(base_corbels).union(leaf_a)
        lid_closed = lid_closed.union(lid_corbels).union(leaf_b_closed)

        # Re-cut PrintInPlaceHinge female conical sockets after unioning Lid's
        # odd corbels so the corbels never refill the upper socket cavities.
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

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this hinged box assembly."""
        prof = self.tolerance
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)
        is_print_flat = abs(self.open_angle - 180.0) <= 1e-3

        bodies = (
            BodySpec(id="base", name="Base", role="structural"),
            BodySpec(id="lid", name="Lid", role="structural"),
        )

        if is_print_flat:
            orientation = OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        bed_face=PlaneFaceSelector(
                            point_mm=(0.0, 0.0, 0.0),
                            normal=(0.0, 0.0, -1.0),
                            tolerance_mm=0.1,
                        ),
                        strength="must",
                        reason=(
                            "Print-in-place flat pose (open_angle=180 deg): Base bottom "
                            "and Lid outer top lie coplanar on Z=0 with support-free "
                            "<=44.4 deg tangent hinge corbels and XY-plane snap clasp."
                        ),
                        rule_ref="dfam-fdm:O1,F2,S2",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="skirt",
            )
        else:
            orientation = OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        strength="avoid",
                        reason=(
                            f"Assembled preview pose (open_angle={self.open_angle:g} deg) "
                            "cannot print support-free as exported; export with "
                            "open_angle=180.0 so Base and Lid lie coplanar on Z=0 for "
                            "support-free print-in-place FDM printing."
                        ),
                        rule_ref="dfam-fdm:O1,F2",
                    ),
                ),
                allow_auto_reorient=True,
                adhesion_hint="skirt",
            )

        r_k = self.knuckle_diameter / 2.0
        features: list[FeatureIntent] = [
            FeatureIntent(
                id="pip_hinge_knuckles",
                label="Print-in-place conical rear hinge knuckles",
                kind="print_in_place_gap",
                fit_grade="free",
                selector=CylinderSelector(
                    origin_mm=(
                        r6(-0.5 * self.hinge_width),
                        r6(self.y_pivot),
                        r6(self.z_pivot),
                    ),
                    axis=(1.0, 0.0, 0.0),
                    radius_mm=r6(r_k),
                    length_mm=r6(self.hinge_width),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Print-in-place conical hinge clearances must stay completely free of supports.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seam blobs inside conical hinge gaps fuse adjacent Base and Lid knuckles.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Preserves profile.free.radial knuckle clearances for crisp break-free hinging.",
                    ),
                    FeatureConstraint(
                        rule="fine_layers",
                        value=0.16,
                        strength="prefer",
                        reason="Finer layers produce smoother 45-degree conical print-in-place hinge pins.",
                    ),
                ),
            ),
        ]

        load_cases: list[LoadCase] = [
            LoadCase(
                label="rear_pip_hinge_pivot",
                kind="shear",
                axis=(0.0, 1.0, 0.0),
                duty="cyclic",
                reason="Alternating conical print-in-place hinge knuckles carry repeated lid cycling.",
                rule_ref="structural-integrity:ST1",
            ),
        ]
        reinforced: list[ReinforcedRegion] = [
            ReinforcedRegion(
                label="base_shell_and_hinge",
                selector=BodySelector("Base"),
                requirement=RegionRequirement(min_wall_loops=3),
                reason="Continuous perimeter walls strengthen Base hinge corbels and latch anchor.",
                strength="prefer",
            ),
            ReinforcedRegion(
                label="lid_shell_and_hinge",
                selector=BodySelector("Lid"),
                requirement=RegionRequirement(min_wall_loops=3),
                reason="Continuous perimeter walls strengthen Lid hinge corbels and front latch.",
                strength="prefer",
            ),
        ]

        if self.latch_type == "snap":
            load_cases.append(
                LoadCase(
                    label="front_snap_clasp_flex",
                    kind="snap_flex",
                    axis=(1.0, 0.0, 0.0),
                    duty="cyclic",
                    reason=(
                        "XY-plane tapered cantilever clasp arms run longitudinally along X "
                        "(deflecting in +Y during snap closure/release; sized within "
                        "<=1.0% cyclic PLA strain with continuous XY fibers)."
                    ),
                    rule_ref="structural-integrity:ST3",
                )
            )
            y_bar_outer = (
                self.y_front
                + self.snap_back_gap
                + _SNAP_TONGUE_THICKNESS
                + _SNAP_HOOK_DEPTH
                + self.snap_clearance
                + (
                    _SNAP_SPRING_TIP_THICKNESS
                    if self.snap_clasp_mode == "symmetric"
                    else _SNAP_SINGLE_SPRING_THICKNESS
                )
            )
            tip_h = (
                _SNAP_SPRING_TIP_HEIGHT
                if self.snap_clasp_mode == "symmetric"
                else _SNAP_SINGLE_TIP_HEIGHT
            )
            z_clasp_lo = max(0.0, self.base_rim_z - tip_h)
            half_cw = 0.5 * self.snap_clasp_width
            features.append(
                FeatureIntent(
                    id="front_snap_clasp",
                    label="Front XY-plane compliant snap clasp",
                    kind="snap_fit",
                    fit_grade="free",
                    selector=BBoxSelector(
                        min_mm=(r6(-half_cw), r6(self.y_front), r6(z_clasp_lo)),
                        max_mm=(r6(half_cw), r6(y_bar_outer), r6(self.base_rim_z)),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="44.4-degree arched clasp underside and thumb tab print support-free.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="must",
                            reason="Avoid Z-seam stress risers on the flexing XY cantilever arms.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="must",
                            reason="Controls 0.95-1.10 mm cantilever spring stiffness and snap retention force.",
                        ),
                    ),
                )
            )
        else:
            load_cases.append(
                LoadCase(
                    label="front_magnet_closure",
                    kind="tension",
                    axis=(0.0, 0.0, 1.0),
                    duty="cyclic",
                    reason=(
                        "Opposing front 6x2 mm disc magnets pull along Z during lid opening "
                        "(accepted structural-integrity:ST12 low-load Z-axis tension; ~2-4 N "
                        "magnetic pull is well below FDM Z-layer bond strength when printed "
                        "flat at open_angle=180 deg)."
                    ),
                    rule_ref="structural-integrity:ST1,ST12",
                )
            )
            y_mag = self.y_front + self.magnet_pocket_radius
            mag_r = self.magnet_pocket_radius
            mag_d = self.magnet_pocket_depth
            for idx, mx in enumerate(self.magnet_xs, start=1):
                features.append(
                    FeatureIntent(
                        id=f"base_magnet_pocket_{idx}",
                        label=f"Base front 6x2 mm magnet pocket #{idx}",
                        kind="mating_bore",
                        fit_grade="slip",
                        selector=CylinderSelector(
                            origin_mm=(
                                r6(mx),
                                r6(y_mag),
                                r6(self.base_rim_z - mag_d),
                            ),
                            axis=(0.0, 0.0, 1.0),
                            radius_mm=r6(mag_r),
                            length_mm=r6(mag_d),
                        ),
                        constraints=(
                            FeatureConstraint(
                                rule="no_supports",
                                strength="must",
                                reason="Upward-opening Base magnet pocket prints support-free.",
                            ),
                            FeatureConstraint(
                                rule="precise_wall",
                                strength="must",
                                reason="Preserves slip-fit clearance for 6x2 mm disc magnet.",
                            ),
                            FeatureConstraint(
                                rule="no_seam",
                                strength="prefer",
                                reason="Avoid Z-seam burrs inside magnet pocket bore.",
                            ),
                        ),
                    )
                )
                # Transform closed Lid magnet pocket into current open_angle pose.
                lid_orig = rotate_point_about_x(
                    (mx, y_mag, self.lid_rim_z),
                    (self.y_pivot, self.z_pivot),
                    self.open_angle,
                )
                lid_axis = rotate_vec_about_x((0.0, 0.0, 1.0), self.open_angle)
                if abs(lid_axis[0]) < 1e-9 and abs(lid_axis[1]) < 1e-9 and lid_axis[2] < 0.0:
                    lid_orig = (lid_orig[0], lid_orig[1], r6(lid_orig[2] - mag_d))
                    lid_axis = (0.0, 0.0, 1.0)
                lid_mag_constraints = [
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Preserves slip-fit clearance for 6x2 mm disc magnet.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="prefer",
                        reason="Avoid Z-seam burrs inside magnet pocket bore.",
                    ),
                ]
                if is_print_flat:
                    lid_mag_constraints.insert(
                        0,
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Lid magnet pocket opens upward at open_angle=180.0 and prints support-free.",
                        ),
                    )
                features.append(
                    FeatureIntent(
                        id=f"lid_magnet_pocket_{idx}",
                        label=f"Lid front 6x2 mm magnet pocket #{idx}",
                        kind="mating_bore",
                        fit_grade="slip",
                        selector=CylinderSelector(
                            origin_mm=lid_orig,
                            axis=lid_axis,
                            radius_mm=r6(mag_r),
                            length_mm=r6(mag_d),
                        ),
                        constraints=tuple(lid_mag_constraints),
                    )
                )

        return ManufacturingIntent(
            part=PartIdentity(
                name="hinged_storage_box",
                title=f"Hinged Storage Box ({self.latch_type} latch, {self.length:g}x{self.width:g} mm)",
                summary=(
                    f"Two-body print-in-place hinged storage box ({self.length:g} x "
                    f"{self.width:g} mm) with {self.latch_type} latch at "
                    f"open_angle={self.open_angle:g} deg."
                ),
                tags=(
                    "storage-box",
                    "print-in-place",
                    "hinge",
                    f"latch-{self.latch_type}",
                ),
                bodies=bodies,
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=bb_min,
                bbox_max_mm=bb_max,
                body_count=2,
            ),
            tolerances=tolerance_contract_from_profile(
                prof,
                layer_height_mm=0.20,
                elephant_foot_relief_modeled=False,
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=25.0,
                service_temp_peak_c=35.0,
                load_type="cyclic",
                uv_outdoor=False,
                moisture_exposure="indoor_dry",
                chemical_exposure=("none",),
                flex_required=(self.latch_type == "snap"),
            ),
            material=functional_material_intent(
                recommended=(
                    MaterialRecommendation(
                        family="PETG",
                        strength="prefer",
                        reason="High cyclic toughness for repeated snap-clasp flexing and durable hinge knuckles.",
                        rule_ref="material-selection:MAT3",
                    ),
                    MaterialRecommendation(
                        family="PLA+",
                        strength="prefer",
                        reason="Crisp print-in-place hinge clearance and stiff dividers (snap clasp sized for SF >= 2.0 in PLA).",
                        rule_ref="material-selection:MAT3",
                    ),
                    MaterialRecommendation(
                        family="PLA",
                        strength="prefer",
                        reason="Sharp print-in-place hinge separation for indoor organizers.",
                        rule_ref="material-selection:MAT3",
                    ),
                ),
                drying_recommended=True,
            ),
            orientation=orientation,
            structural=StructuralIntent(
                safety_factor=2.0,
                min_wall_thickness_mm=1.35,
                min_wall_loops=3,
                min_top_bottom_thickness_mm=1.0,
                min_infill_pct=20.0,
                preferred_infill_patterns=("gyroid", "grid"),
                load_cases=tuple(load_cases),
                reinforced_regions=tuple(reinforced),
            ),
            features=tuple(features),
            slicing_hints=fdm_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.12, target_mm=0.20, max_mm=0.20),
                support_reason=(
                    "100% support-free print-in-place flat on Z=0 at open_angle=180.0 "
                    "with <=44.4 deg tangent hinge corbels; never generate supports in hinge gaps."
                    if is_print_flat
                    else None
                ),
                include_supports=is_print_flat,
                seam_policy="aligned",
                scarf_seam="forbid",
                wall_order="inner_outer",
                avoid_crossing_walls=True,
                cooling_note=(
                    None
                    if is_print_flat
                    else (
                        "Export with open_angle=180.0 so Base and Lid lie coplanar on Z=0 "
                        "for 100% support-free print-in-place printing; never generate "
                        "supports inside PIP hinge gaps."
                    )
                ),
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.enclosures.hinged_storage_box.HingedStorageBox",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready slightly open hinged storage box demo."""
        params = {"open_angle": 35.0}
        params.update(kwargs)
        box = cls(**params)
        return box.assembly_pieces()
