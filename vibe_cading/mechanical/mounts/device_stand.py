# SPDX-License-Identifier: Apache-2.0

"""Parametric ergonomic desk stand for phones and tablets (monolithic or print-in-place foldable).

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and exposes both :class:`~vibe_cading.protocols.PartProtocol` (``.solid``) and
:class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()``,
``.assembly_pieces()``).

Coordinate system
-----------------
* Symmetric about ``X = 0``, spanning ``X ∈ [-stand_width / 2, +stand_width / 2]``.
* **Front (device screen / cradle side)** faces ``+Y``; **rear** faces ``-Y``.
* **Flat desk footprint** sits cleanly on ``Z = 0`` in the deployed pose.
* **Monolithic mode (``foldable=False``):** sleek open-triangle A-frame desk
  stand (``solid_count == 1``, single assembly piece ``"DeviceStand"``) with an
  elevated ergonomic cradle pocket (``device_thickness_mm + 2 * profile.free.radial``),
  rounded retaining front lip, tip-resistant rear base, and optional centered
  bottom charging-cable pass-through slot leading cleanly into a 44°-arched
  under-base rear cable tunnel (support-free upright on ``Z = 0`` with zero
  overhangs across all ``tilt_angle_deg ∈ [40°, 80°]``).
* **Foldable mode (``foldable=True``):** 2-piece print-in-place hinged easel
  (``"Front Frame"`` + ``"Rear Kickstand"``, each ``solid_count == 1``)
  composing :class:`~vibe_cading.mechanical.hinge.PrintInPlaceHinge`
  (``screw_holes=False``) along the top crest flanked by symmetric upward-facing
  rotary mechanical tilt-stop ledges engaging at ``tilt_angle_deg`` (with
  ``~0.6°`` nominal CAD seating clearance so deployed overlap is strictly
  ``< 1e-4 mm³``). The hinge pivot and compact top yoke are recessed behind
  Front Frame's phone-contact plane so portrait smartphones and tablets of any
  height clear the deployed kickstand cleanly with zero interference.
  * ``.solid`` / ``.to_assembly()`` returns the **deployed** standing pose on
    ``Z = 0`` at ``tilt_angle_deg`` with ``< 1e-4 mm³`` inter-piece overlap.
  * ``.folded_assembly()`` / ``.folded_solid()`` returns the **flat/folded
    print-in-place** pose with both pieces lying coplanar on ``Z = 0`` ready
    for FDM printing (inheriting only ``PrintInPlaceHinge``'s own cylindrical
    knuckle / 45° cone undersides, with zero planar overhangs or ceilings).
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from vibe_cading._b123d_utils import require_build123d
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

_MIN_TILT_DEG: float = 40.0
_MAX_TILT_DEG: float = 80.0
_MIN_DEVICE_THICKNESS: float = 4.0
_MAX_DEVICE_THICKNESS: float = 35.0
_MIN_STAND_WIDTH: float = 40.0
_MAX_STAND_WIDTH: float = 300.0

# Structural & ergonomic sizing constants (mm).
_BASE_THICKNESS: float = 5.0
_BACKREST_THICKNESS: float = 6.0
_REAR_STRUT_THICKNESS: float = 5.5
_FRONT_LIP_THICKNESS: float = 4.4
_FRONT_LIP_HEIGHT: float = 9.0
_CRADLE_ELEVATION_Z: float = 26.0
# Self-supporting slope cap (dz/dy >= 1.04 -> overhang <= 43.9° < 45° C1).
_MAX_OVERHANG_SLOPE: float = 1.04

# Foldable print-in-place hinge & frame constants (mm).
_FOLD_KNUCKLE_DIA: float = 7.0
_FOLD_HINGE_THICKNESS: float = 3.5
_FOLD_YOKE_DEPTH: float = 4.0
_FOLD_KICK_THICKNESS: float = 5.0
_FOLD_MIN_HINGE_WIDTH: float = 20.0
_FOLD_STOP_BAND_WIDTH: float = 5.0
# Tight per-face seating clearance on the deployed rotary tilt-stop faces so
# deployed CAD overlap is strictly < 1e-4 mm³ while limiting angular play to ~0.6°.
# In the flat print pose the two stop faces are separated by fold_open_angle_deg
# (> 40° / > 2.5 mm), well above print-in-place fusion thresholds.
_FOLD_STOP_FACE_CLEARANCE: float = 0.02
_FOLD_LIP_SLOPE: float = 1.04  # 43.9° self-supporting lip in flat print pose
_FOLD_LIP_HEIGHT: float = 7.6
_FOLD_FRAME_LENGTH: float = 104.0
_FOLD_CRADLE_U: float = 24.0

_API_RELATIONS = {
    "DeviceStand": {
        "assembly_members": [],
        "related_classes": [
            "vibe_cading.mechanical.hinge.PrintInPlaceHinge",
            "vibe_cading.mechanical.mounts.mounting_bracket.MountingBracket",
        ],
        "mating_plane": (
            "Symmetric about X=0, device screen faces +Y at tilt_angle_deg from "
            "horizontal, flat desk footprint on Z=0; foldable=True exposes "
            "folded_assembly() lying coplanar on Z=0 for print-in-place FDM"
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


class DeviceStand:
    """Parametric ergonomic desk stand for phones and tablets.

    Supports both a monolithic A-frame desk stand (``foldable=False``) and a
    2-piece print-in-place hinged easel (``foldable=True``) composing
    :class:`~vibe_cading.mechanical.hinge.PrintInPlaceHinge`.

    Parameters
    ----------
    tilt_angle_deg:
        Viewing tilt angle of the backrest from horizontal in degrees within
        ``[40.0, 80.0]`` (default ``65.0``).
    device_thickness_mm:
        Nominal device + case thickness in mm within ``[4.0, 35.0]`` (default
        ``12.0``). The cradle pocket automatically adds ``2 * profile.free.radial``
        clearance so cased phones and tablets slide in smoothly.
    stand_width:
        Overall stand width along ``X`` in mm within ``[40.0, 300.0]``
        (default ``75.0``).
    cable_slot:
        When ``True``, cuts a centered bottom charging-cable pass-through slot
        in the cradle ledge and a matching rear/under-base cable routing channel
        so USB-C / Lightning plugs enter straight without sharp bends. Default
        ``True``.
    foldable:
        When ``False`` (default), builds a single monolithic ergonomic stand
        (``solid_count == 1``). When ``True``, builds a 2-piece print-in-place
        hinged stand (``"Front Frame"`` + ``"Rear Kickstand"``) with a
        mechanical tilt-stop ledge engaging at ``tilt_angle_deg``.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None`` resolves
        via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        tilt_angle_deg: float = 65.0,
        device_thickness_mm: float = 12.0,
        stand_width: float = 75.0,
        cable_slot: bool = True,
        foldable: bool = False,
        profile: ProfileSpec = None,
    ) -> None:
        tilt_f = _require_finite_float("tilt_angle_deg", tilt_angle_deg)
        dev_t_f = _require_finite_float("device_thickness_mm", device_thickness_mm)
        width_f = _require_finite_float("stand_width", stand_width)

        if not (_MIN_TILT_DEG <= tilt_f <= _MAX_TILT_DEG):
            raise ValueError(
                f"tilt_angle_deg must be within [{_MIN_TILT_DEG}, {_MAX_TILT_DEG}] "
                f"(got {tilt_f})"
            )
        if not (_MIN_DEVICE_THICKNESS <= dev_t_f <= _MAX_DEVICE_THICKNESS):
            raise ValueError(
                f"device_thickness_mm must be within "
                f"[{_MIN_DEVICE_THICKNESS}, {_MAX_DEVICE_THICKNESS}] (got {dev_t_f})"
            )
        if not (_MIN_STAND_WIDTH <= width_f <= _MAX_STAND_WIDTH):
            raise ValueError(
                f"stand_width must be within [{_MIN_STAND_WIDTH}, {_MAX_STAND_WIDTH}] "
                f"(got {width_f})"
            )
        if not isinstance(cable_slot, bool):
            raise ValueError(f"cable_slot must be a bool (got {cable_slot!r})")
        if not isinstance(foldable, bool):
            raise ValueError(f"foldable must be a bool (got {foldable!r})")

        prof = resolve_profile(profile)
        clr = max(0.0, float(prof.free.radial))
        cradle_depth = dev_t_f + 2.0 * clr

        cable_slot_w = min(20.0, max(12.0, round(width_f * 0.24)))

        theta_rad = math.radians(tilt_f)
        sin_t = math.sin(theta_rad)
        cos_t = math.cos(theta_rad)
        backrest_len = min(130.0, max(82.0, 68.0 + 0.30 * width_f))

        # Foldable easel derived dimensions (validated up front, kernel-free).
        fold_side_gap = max(0.6, 3.0 * clr)
        fold_kick_leg_w = min(12.0, max(7.5, width_f * 0.14))
        fold_front_w = width_f - 2.0 * fold_kick_leg_w - 2.0 * fold_side_gap
        fold_stop_w = min(_FOLD_STOP_BAND_WIDTH, max(3.5, fold_front_w * 0.10))
        fold_hinge_w = fold_front_w - 2.0 * fold_stop_w - 2.0 * max(0.2, clr)

        if foldable:
            if fold_hinge_w < _FOLD_MIN_HINGE_WIDTH - 1e-9:
                raise ValueError(
                    f"stand_width={width_f:.2f} mm leaves hinge width "
                    f"{fold_hinge_w:.2f} mm < {_FOLD_MIN_HINGE_WIDTH:.1f} mm for "
                    "foldable=True; increase stand_width"
                )
            if cable_slot and (fold_front_w - cable_slot_w) < 12.0:
                cable_slot_w = max(10.0, fold_front_w - 14.0)
            fold_knuckle_count = 5 if fold_hinge_w >= 34.0 else 3
        else:
            if cable_slot and (width_f - cable_slot_w) < 16.0:
                cable_slot_w = max(10.0, width_f - 16.0)
            fold_knuckle_count = 0

        # Foldable A-frame opening angle β_open between Front Frame and Rear Kickstand:
        # widens at low viewing tilts (up to 72° at 40° tilt -> rear leg 68° from
        # horizontal) so even tall portrait tablets stay stable inside the wheelbase.
        fold_open_deg = min(72.0, max(42.0, 120.0 - tilt_f))
        fold_open_rad = math.radians(fold_open_deg)

        fold_r_k = _FOLD_KNUCKLE_DIA / 2.0
        fold_r_slot = fold_r_k + 2.0 * max(0.05, clr)
        # Compact Rear Kickstand top yoke height stays strictly <= _FOLD_HINGE_THICKNESS
        # (<= fold_r_k) so its highest swung corner stays behind Front Frame's phone plane.
        fold_yoke_top_y = -(fold_r_slot + _FOLD_YOKE_DEPTH)
        # Exact maximum Z_flat reached by the Rear Kickstand yoke when rotated by
        # -fold_open_deg around (0, 0, fold_r_k):
        #   Z_new = fold_r_k - y_top * sin(beta) + (z_top - fold_r_k) * cos(beta)
        # With z_top = _FOLD_HINGE_THICKNESS == fold_r_k, the cos term is 0.
        fold_yoke_max_z = fold_r_k + abs(fold_yoke_top_y) * math.sin(fold_open_rad)
        # Size Front Frame's phone-contact plane >= 0.8 mm proud of the deployed yoke
        # (snapped to 0.2 mm FDM layers) so portrait phones & tablets of any height
        # sit flush on the backrest with zero kickstand interference.
        fold_front_t = max(8.4, math.ceil((fold_yoke_max_z + 0.8) / 0.2) * 0.2)

        fold_u_pivot = _FOLD_FRAME_LENGTH
        fold_pivot_z_above_foot = fold_u_pivot * sin_t + fold_r_k * cos_t
        cos_tb = math.cos(theta_rad + fold_open_rad)
        sin_tb = math.sin(theta_rad + fold_open_rad)
        z_foot_edge = _FOLD_KICK_THICKNESS if cos_tb < 0.0 else 0.0
        fold_kick_len = (
            fold_pivot_z_above_foot + (z_foot_edge - fold_r_k) * cos_tb
        ) / sin_tb

        # Monolithic A-frame exact footprint coordinates (shared with _build_monolithic).
        mono_cradle_z = _CRADLE_ELEVATION_Z
        uy, uz = -cos_t, sin_t
        wy, wz = sin_t, cos_t
        lip_tilt = math.radians(max(tilt_f, 46.5))
        lip_uy = -math.cos(lip_tilt)
        lip_wy = math.sin(lip_tilt)
        seat_front_y = cradle_depth * wy
        lip_out_bot_y = seat_front_y + _FRONT_LIP_THICKNESS * lip_wy
        lip_out_top_y = seat_front_y + _FRONT_LIP_HEIGHT * lip_uy + _FRONT_LIP_THICKNESS * lip_wy
        mono_y_front_foot = max(lip_out_bot_y, lip_out_top_y) + 1.5

        top_front_y = backrest_len * uy
        top_back_y = top_front_y - _BACKREST_THICKNESS * wy
        top_back_z = mono_cradle_z + backrest_len * uz - _BACKREST_THICKNESS * wz
        if (90.0 - tilt_f) > 43.5:
            strut_top_y, strut_top_z = top_back_y, top_back_z
        else:
            u_attach = min(backrest_len * 0.65, max(48.0, backrest_len * 0.60))
            strut_top_y = u_attach * uy - _BACKREST_THICKNESS * wy
            strut_top_z = mono_cradle_z + u_attach * uz - _BACKREST_THICKNESS * wz
        y_rear_min_slope = strut_top_y - strut_top_z / _MAX_OVERHANG_SLOPE
        y_rear_target = min(min(-44.0, top_front_y - 16.0), strut_top_y - 18.0)
        mono_y_rear_foot = min(-38.0, max(y_rear_min_slope, y_rear_target))

        self.tilt_angle_deg: float = tilt_f
        self.device_thickness_mm: float = dev_t_f
        self.stand_width: float = width_f
        self.cable_slot: bool = cable_slot
        self.foldable: bool = foldable
        # Snapshot resolved profile so derived parameters and lazy geometry stay locked.
        self._profile: ToleranceProfile = prof

        # Derived kernel-free attributes for inspection & tests.
        self.cradle_clearance: float = 2.0 * clr
        self.cradle_depth_mm: float = cradle_depth
        self.cable_slot_width: float = cable_slot_w if cable_slot else 0.0
        self.backrest_length: float = backrest_len
        self.cradle_elevation_z: float = mono_cradle_z

        self.mono_y_front_foot: float = mono_y_front_foot
        self.mono_y_rear_foot: float = mono_y_rear_foot

        self.fold_open_angle_deg: float = fold_open_deg
        self.fold_front_width: float = fold_front_w
        self.fold_front_thickness: float = fold_front_t
        self.fold_kick_leg_width: float = fold_kick_leg_w
        self.fold_side_gap: float = fold_side_gap
        self.fold_hinge_width: float = fold_hinge_w
        self.fold_stop_band_width: float = fold_stop_w
        self.fold_knuckle_count: int = fold_knuckle_count
        self.fold_frame_length: float = fold_u_pivot
        self.fold_y_cradle_seat: float = fold_u_pivot - _FOLD_CRADLE_U
        self.fold_kickstand_length: float = fold_kick_len
        self.fold_yoke_top_y: float = fold_yoke_top_y
        self.fold_yoke_deployed_max_z_flat: float = fold_yoke_max_z

        self._mono_solid: Solid | None = None
        self._fold_flat_pieces: tuple[Solid, Solid] | None = None
        self._fold_deployed_pieces: tuple[Solid, Solid] | None = None
        self._fold_deployed_z_shift: float = 0.0

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` snapshot for this stand instance."""
        return self._profile

    # ------------------------------------------------------------------
    # Monolithic mode (foldable=False)
    # ------------------------------------------------------------------

    def _build_monolithic(self) -> Solid:
        """Build the monolithic support-free ergonomic A-frame desk stand."""
        bd = require_build123d("DeviceStand")
        from vibe_cading.geometry import Solid

        theta = math.radians(self.tilt_angle_deg)
        sin_t = math.sin(theta)
        cos_t = math.cos(theta)

        uy, uz = -cos_t, sin_t
        wy, wz = sin_t, cos_t

        t_back = _BACKREST_THICKNESS
        t_base = _BASE_THICKNESS
        t_strut = _REAR_STRUT_THICKNESS
        t_lip = _FRONT_LIP_THICKNESS
        h_lip = _FRONT_LIP_HEIGHT
        d_cradle = self.cradle_depth_mm
        L_back = self.backrest_length
        z_cradle = self.cradle_elevation_z

        p_seat_back = (0.0, z_cradle)
        p_seat_front = (d_cradle * wy, z_cradle + d_cradle * wz)
        lip_tilt = math.radians(max(self.tilt_angle_deg, 46.5))
        lip_uy, lip_uz = -math.cos(lip_tilt), math.sin(lip_tilt)
        lip_wy, lip_wz = math.sin(lip_tilt), math.cos(lip_tilt)
        p_lip_in_top = (p_seat_front[0] + h_lip * lip_uy, p_seat_front[1] + h_lip * lip_uz)
        p_lip_out_top = (p_lip_in_top[0] + t_lip * lip_wy, p_lip_in_top[1] + t_lip * lip_wz)
        p_lip_out_bot = (p_seat_front[0] + t_lip * lip_wy, p_seat_front[1] + t_lip * lip_wz)

        y_front_foot = self.mono_y_front_foot
        y_rear_foot = self.mono_y_rear_foot
        p_front_foot = (y_front_foot, 0.0)
        p_front_knee = (p_lip_out_bot[0], max(t_base + 4.0, p_lip_out_bot[1] - 4.0))

        p_top_front = (L_back * uy, z_cradle + L_back * uz)
        p_top_back = (p_top_front[0] - t_back * wy, p_top_front[1] - t_back * wz)

        rear_overhang_deg = 90.0 - self.tilt_angle_deg
        if rear_overhang_deg > 43.5:
            u_strut_attach = L_back
            p_strut_top_out = p_top_back
        else:
            u_strut_attach = min(L_back * 0.65, max(48.0, L_back * 0.60))
            p_strut_top_out = (
                u_strut_attach * uy - t_back * wy,
                z_cradle + u_strut_attach * uz - t_back * wz,
            )

        p_rear_foot = (y_rear_foot, 0.0)
        p_rear_heel = (y_rear_foot, t_base)

        outer_pts = [
            p_rear_foot,
            p_front_foot,
            p_front_knee,
            p_lip_out_bot,
            p_lip_out_top,
            p_lip_in_top,
            p_seat_front,
            p_seat_back,
            p_top_front,
            p_top_back,
        ]
        if u_strut_attach < L_back - 1e-6:
            outer_pts.append(p_strut_top_out)
        outer_pts.append(p_rear_heel)

        with bd.BuildSketch(bd.Plane.YZ) as sk_outer:
            bd.Polygon(*outer_pts, align=None)
            round_targets = [
                (p_lip_out_top, 1.6),
                (p_lip_in_top, 1.4),
                (p_top_front, 2.2),
                (p_seat_front, 1.2),
                (p_seat_back, 1.6),
            ]
            if rear_overhang_deg <= 43.5:
                round_targets.append((p_top_back, 2.2))
            for (ty, tz), rad in round_targets:
                verts = [
                    v
                    for v in sk_outer.vertices()
                    if math.hypot(v.X - ty, v.Y - tz) < 0.05
                ]
                if verts:
                    bd.fillet(verts, radius=rad)

        with bd.BuildPart() as bp_body:
            bd.extrude(sk_outer.sketch, amount=self.stand_width / 2.0, both=True)
            r_vert = min(4.5, 0.08 * self.stand_width)
            if r_vert >= 1.5:
                half_w = self.stand_width / 2.0
                v_edges = [
                    e
                    for e in bp_body.part.edges()
                    if abs(e.bounding_box().min.X - e.bounding_box().max.X) < 1e-4
                    and abs(abs(e.bounding_box().min.X) - half_w) < 1e-4
                    and abs(e.bounding_box().min.Y - e.bounding_box().max.Y) < 1e-4
                    and (e.bounding_box().max.Z - e.bounding_box().min.Z) >= t_base - 0.5
                    and (
                        abs(e.bounding_box().min.Y - y_rear_foot) < 0.2
                        or abs(e.bounding_box().min.Y - y_front_foot) < 0.2
                    )
                ]
                if v_edges:
                    bd.fillet(v_edges, radius=r_vert)
        body = Solid.from_native(bp_body)

        # Carve an open, self-supporting A-frame side cutout under the backrest and
        # behind the front pedestal (all upper edges <= 43.9° from vertical).
        dy_s = p_strut_top_out[0] - p_rear_heel[0]
        dz_s = p_strut_top_out[1] - p_rear_heel[1]
        len_s = math.hypot(dy_s, dz_s)
        ny_in, nz_in = dz_s / len_s, -dy_s / len_s
        c_strut = (p_rear_heel[0] + t_strut * ny_in) * ny_in + (
            p_rear_heel[1] + t_strut * nz_in
        ) * nz_in

        tri_front_tilt = math.radians(max(self.tilt_angle_deg, 46.5))
        f_uy, f_uz = -math.cos(tri_front_tilt), math.sin(tri_front_tilt)
        p_back_in_y = p_seat_back[0] - (t_back + 0.5) * wy
        p_back_in_z = p_seat_back[1] - (t_back + 0.5) * wz
        nf_y, nf_z = -f_uz, f_uy
        c_from_seat = p_back_in_y * nf_y + p_back_in_z * nf_z
        p_cap_z = p_strut_top_out[1] - (t_back + 4.0)
        p_cap_y = (c_strut - p_cap_z * nz_in) / ny_in
        c_from_cap = p_cap_y * nf_y + p_cap_z * nf_z
        c_front_slant = max(c_from_seat, c_from_cap)

        det_a = ny_in * nf_z - nz_in * nf_y
        if abs(det_a) > 1e-6:
            y_apex = (c_strut * nf_z - nz_in * c_front_slant) / det_a
            z_apex = (ny_in * c_front_slant - c_strut * nf_y) / det_a
        else:
            y_apex, z_apex = 0.0, 0.0

        z_tri_bot = t_base
        y_tri_rear = (c_strut - z_tri_bot * nz_in) / ny_in
        y_tri_front = min(p_back_in_y, y_front_foot - 14.0)
        z_front_knee = (
            (c_front_slant - y_tri_front * nf_y) / nf_z
            if abs(nf_z) > 1e-6
            else z_tri_bot
        )

        if (
            (y_tri_front - y_tri_rear) > 12.0
            and z_apex > z_tri_bot + 12.0
            and z_apex < p_strut_top_out[1] - 4.0
        ):
            if z_front_knee > z_tri_bot + 5.0 and y_tri_front > y_apex + 1.0:
                tri_pts = [
                    (y_tri_rear, z_tri_bot),
                    (y_tri_front, z_tri_bot),
                    (y_tri_front, z_front_knee),
                    (y_apex, z_apex),
                ]
                fillet_indices = (0, 1)
            else:
                y_f_bot = (
                    (c_front_slant - z_tri_bot * nf_z) / nf_y
                    if abs(nf_y) > 1e-6
                    else y_tri_front
                )
                tri_pts = [
                    (y_tri_rear, z_tri_bot),
                    (min(y_tri_front, y_f_bot), z_tri_bot),
                    (y_apex, z_apex),
                ]
                fillet_indices = (0, 1)

            if (tri_pts[1][0] - tri_pts[0][0]) > 10.0:
                n_tri = len(tri_pts)
                with bd.BuildSketch(bd.Plane.YZ) as sk_tri:
                    bd.Polygon(*tri_pts, align=None)
                    for idx in fillet_indices:
                        ty, tz = tri_pts[idx]
                        p_prev = tri_pts[(idx - 1) % n_tri]
                        p_next = tri_pts[(idx + 1) % n_tri]
                        e_prev = math.hypot(ty - p_prev[0], tz - p_prev[1])
                        e_next = math.hypot(p_next[0] - ty, p_next[1] - tz)
                        rad = min(
                            3.0,
                            0.25 * (z_apex - z_tri_bot),
                            0.35 * min(e_prev, e_next),
                        )
                        if rad >= 0.5:
                            verts = [
                                v
                                for v in sk_tri.vertices()
                                if math.hypot(v.X - ty, v.Y - tz) < 0.05
                            ]
                            if verts:
                                bd.fillet(verts, radius=rad)
                with bd.BuildPart() as bp_tri:
                    bd.extrude(sk_tri.sketch, amount=self.stand_width / 2.0 + 2.0, both=True)
                body = body.cut(Solid.from_native(bp_tri))

        # Round the two upper outer corners of the backrest above the rear strut.
        r_top_corner = min(10.0, 0.16 * self.stand_width, 0.25 * (L_back - u_strut_attach))
        if r_top_corner >= 3.0:
            trim_h = r_top_corner + 4.0
            trim_w = self.stand_width + 4.0
            with bd.BuildSketch(bd.Plane.XY) as sk_keep:
                bd.Rectangle(self.stand_width, trim_h, align=(bd.Align.CENTER, bd.Align.MIN))
                top_verts = [
                    v for v in sk_keep.vertices() if abs(v.Y - trim_h) < 1e-4
                ]
                if top_verts:
                    bd.fillet(top_verts, radius=r_top_corner)
            with bd.BuildSketch(bd.Plane.XY) as sk_box:
                bd.Rectangle(trim_w, trim_h + 2.0, align=(bd.Align.CENTER, bd.Align.MIN))
            with bd.BuildPart() as bp_trim:
                bd.extrude(sk_box.sketch, amount=t_back + 8.0, both=True)
            with bd.BuildPart() as bp_keep:
                bd.extrude(sk_keep.sketch, amount=t_back + 10.0, both=True)
            corner_cutter = Solid.from_native(bp_trim).cut(Solid.from_native(bp_keep))
            u_start = L_back - trim_h
            corner_cutter = corner_cutter.rotate("X", 180.0 - self.tilt_angle_deg).translate(
                (0.0, u_start * uy, z_cradle + u_start * uz)
            )
            body = body.cut(corner_cutter)

        # Cut centered charging-cable pass-through slot & 44°-arched rear tunnel.
        if self.cable_slot:
            w_slot = self.cable_slot_width
            hw = w_slot / 2.0
            y_slot_front = y_front_foot + 4.0
            z_slot_top = max(p_lip_out_top[1], p_lip_in_top[1]) + 4.0
            # Run the rear edge of the front cable slot along the backrest front
            # surface line (w = 0 from p_seat_back upward along (uy, uz)) so shallow
            # tilts + thin devices never leave an uncut sliver of the front lip.
            s_top = max(
                (z_slot_top - z_cradle) / max(uz, 0.1) + 4.0,
                h_lip + 14.0,
            )
            p_slot_back_top = (s_top * uy, z_cradle + s_top * uz)
            y_slot_bot_back = p_seat_back[0]
            slot_yz_pts = [
                (y_slot_bot_back, -1.0),
                (y_slot_front, -1.0),
                (y_slot_front, p_slot_back_top[1]),
                p_slot_back_top,
                p_seat_back,
            ]
            with bd.BuildPart() as bp_fslot:
                with bd.BuildSketch(bd.Plane.YZ):
                    bd.Polygon(*slot_yz_pts, align=None)
                bd.extrude(amount=hw, both=True)
            body = body.cut(Solid.from_native(bp_fslot))

            z_side = 8.0
            z_arch_apex = z_side + _MAX_OVERHANG_SLOPE * hw
            if z_arch_apex > z_cradle - 3.0:
                z_side = max(4.0, (z_cradle - 3.0) - _MAX_OVERHANG_SLOPE * hw)
                z_arch_apex = z_side + _MAX_OVERHANG_SLOPE * hw

            arch_pts = [
                (-hw, -1.0),
                (hw, -1.0),
                (hw, z_side),
                (0.0, z_arch_apex),
                (-hw, z_side),
            ]
            y_tun_lo = y_rear_foot - 2.0
            y_tun_hi = y_slot_bot_back + 2.0
            with bd.BuildPart() as bp_tun:
                with bd.BuildSketch(bd.Plane.XZ.offset(-y_tun_hi)):
                    bd.Polygon(*arch_pts, align=None)
                bd.extrude(amount=y_tun_hi - y_tun_lo)
            body = body.cut(Solid.from_native(bp_tun))

        assert body.solid_count == 1, (
            f"DeviceStand(foldable=False) expected 1 solid, got {body.solid_count}"
        )
        return body

    # ------------------------------------------------------------------
    # Foldable mode (foldable=True) — Print-in-Place Hinged Easel
    # ------------------------------------------------------------------

    def _build_foldable_flat_pieces(self) -> tuple[Solid, Solid]:
        """Build ``(front_frame_flat, rear_kickstand_flat)`` in the flat print frame.

        Flat print-in-place coordinate frame:
        * Both pieces sit coplanar on the print bed ``Z = 0``.
        * ``+Y`` runs downward toward the bottom cradle/feet; ``-Y`` runs upward
          toward the top hinge crest.
        * Hinge pivot axis runs along ``X`` through ``(0, 0, R_k)`` where
          ``R_k = _FOLD_KNUCKLE_DIA / 2``.
        * ``PrintInPlaceHinge`` is rotated ``+90°`` around Z so Leaf A extends
          along ``+Y`` (Front Frame) and Leaf B extends along ``-Y`` (Rear
          Kickstand top yoke).
        * Front Frame's phone-contact plane sits at ``Z = fold_front_thickness``
          (strictly proud of the Rear Kickstand yoke throughout the entire
          opening arc) so portrait phones and tablets of any height rest flush
          against the backrest without hitting the deployed kickstand.
        """
        if self._fold_flat_pieces is not None:
            return self._fold_flat_pieces

        bd = require_build123d("DeviceStand")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.hinge import PrintInPlaceHinge

        prof = self.tolerance
        clr = max(0.05, float(prof.free.radial))
        r_k = _FOLD_KNUCKLE_DIA / 2.0
        t_hinge = _FOLD_HINGE_THICKNESS
        t_front = self.fold_front_thickness
        t_kick = _FOLD_KICK_THICKNESS
        r_slot = r_k + 2.0 * clr

        w_front = self.fold_front_width
        w_kick_leg = self.fold_kick_leg_width
        w_hinge = self.fold_hinge_width
        half_w = self.stand_width / 2.0
        half_front = w_front / 2.0
        half_hinge = w_hinge / 2.0

        L_front = self.fold_frame_length
        L_kick = self.fold_kickstand_length
        beta_rad = math.radians(self.fold_open_angle_deg)
        half_beta = 0.5 * beta_rad

        # 1. Compose PrintInPlaceHinge (screw_holes=False) along X through (0, 0, r_k).
        leaf_len = r_slot + 2.0
        hinge = PrintInPlaceHinge(
            width=w_hinge,
            leaf_a_length=leaf_len,
            leaf_b_length=leaf_len,
            thickness=t_hinge,
            knuckle_diameter=_FOLD_KNUCKLE_DIA,
            knuckle_count=self.fold_knuckle_count,
            angle=0.0,
            screw_holes=False,
            profile=prof,
        )
        leaf_a = hinge.leaf_a.rotate("Z", 90.0).translate((0.0, 0.0, r_k))
        leaf_b = hinge.leaf_b.rotate("Z", 90.0).translate((0.0, 0.0, r_k))

        # 2. Build Front Frame body (+Y from r_slot down to L_front, Z in [0, t_front]).
        align_y_min = (bd.Align.CENTER, bd.Align.MIN, bd.Align.MIN)
        front_plate = Solid.from_native(
            bd.Pos(0.0, r_slot, 0.0)
            * bd.Box(w_front, L_front - r_slot, t_front, align=align_y_min)
        )
        front_frame = front_plate.union(leaf_a)

        # Build the elevated device cradle ledge + 44° self-supporting retaining lip.
        y_cradle_seat = L_front - _FOLD_CRADLE_U
        t_cradle_floor = 5.0
        d_cradle = self.cradle_depth_mm
        h_lip = _FOLD_LIP_HEIGHT
        lip_dz = h_lip * _FOLD_LIP_SLOPE

        z_embed = t_front - 2.0
        z_seat_top = t_front + d_cradle
        cradle_pts = [
            (y_cradle_seat, z_embed),
            (y_cradle_seat + t_cradle_floor, z_embed),
            (y_cradle_seat + t_cradle_floor, z_seat_top),
            (y_cradle_seat + t_cradle_floor - h_lip, z_seat_top + lip_dz),
            (y_cradle_seat - h_lip, z_seat_top + lip_dz),
            (y_cradle_seat, z_seat_top),
        ]
        with bd.BuildSketch(bd.Plane.YZ) as sk_cradle:
            bd.Polygon(*cradle_pts, align=None)
            for (ty, tz) in (
                (y_cradle_seat + t_cradle_floor - h_lip, z_seat_top + lip_dz),
                (y_cradle_seat - h_lip, z_seat_top + lip_dz),
            ):
                verts = [
                    v
                    for v in sk_cradle.vertices()
                    if math.hypot(v.X - ty, v.Y - tz) < 0.05
                ]
                if verts:
                    bd.fillet(verts, radius=1.2)
        with bd.BuildPart() as bp_cradle:
            bd.extrude(sk_cradle.sketch, amount=half_front, both=True)
        front_frame = front_frame.union(Solid.from_native(bp_cradle))

        # At steep viewing angles (>= 50°), extend Front Frame's bottom feet along
        # the exact deployed desk-contact plane (slope 90° - tilt <= 40° in flat print
        # pose, strictly support-free) so thick devices up to 35 mm stay statically
        # balanced well inside the real Z = 0 floor contact line.
        y_foot_max = L_front
        if self.tilt_angle_deg >= 50.0:
            toe_factor = min(1.0, (self.tilt_angle_deg - 50.0) / 15.0)
            z_toe = min(z_seat_top, t_front + toe_factor * 0.65 * d_cradle)
            if z_toe > t_front + 0.5:
                theta_rad = math.radians(self.tilt_angle_deg)
                y_toe_tip = L_front + z_toe / math.tan(theta_rad)
                y_toe_top = y_cradle_seat + t_cradle_floor
                toe_pts = [
                    (y_toe_top, 0.0),
                    (L_front, 0.0),
                    (y_toe_tip, z_toe),
                    (y_toe_top, z_toe),
                ]
                with bd.BuildPart() as bp_toe:
                    with bd.BuildSketch(bd.Plane.YZ):
                        bd.Polygon(*toe_pts, align=None)
                    bd.extrude(amount=half_front, both=True)
                front_frame = front_frame.union(Solid.from_native(bp_toe))
                y_foot_max = y_toe_tip

        # Cut centered cable_slot through the cradle ledge, retaining lip, and lower
        # foot of Front Frame while keeping the backrest plate solid above y_cradle_seat.
        if self.cable_slot:
            w_slot = self.cable_slot_width
            lower_slot = Solid.from_native(
                bd.Pos(0.0, y_cradle_seat, -1.0)
                * bd.Box(
                    w_slot,
                    (y_foot_max + 2.0) - y_cradle_seat,
                    z_seat_top + lip_dz + 4.0,
                    align=align_y_min,
                )
            )
            upper_lip_slot = Solid.from_native(
                bd.Pos(0.0, y_cradle_seat - h_lip - 2.0, t_front + 0.5)
                * bd.Box(
                    w_slot,
                    (y_cradle_seat + 2.0) - (y_cradle_seat - h_lip - 2.0),
                    z_seat_top + lip_dz + 4.0 - t_front,
                    align=align_y_min,
                )
            )
            front_frame = front_frame.cut(lower_slot).cut(upper_lip_slot)

        # 3. Build Rear Kickstand: compact top yoke (Z in [0, t_hinge], Y in
        #    [fold_yoke_top_y, -r_slot]) fused to Leaf B and two taller outer legs
        #    (Z in [0, t_kick], Y in [0, L_kick]) that swing strictly downward
        #    away from the phone contact plane.
        y_yoke_top = self.fold_yoke_top_y
        y_yoke_inner = -r_slot
        x_in_leg = half_w - w_kick_leg
        r_yoke_outer = min(3.5, 0.35 * w_kick_leg)
        r_foot_corner = min(2.0, 0.22 * w_kick_leg)

        # Full U-profile extruded to t_hinge (= r_k = 3.5 mm), guaranteeing the top
        # yoke stays strictly <= fold_yoke_deployed_max_z_flat < t_front when deployed.
        u_pts = [
            (-half_w, y_yoke_top),
            (half_w, y_yoke_top),
            (half_w, L_kick),
            (x_in_leg, L_kick),
            (x_in_leg, y_yoke_inner),
            (-x_in_leg, y_yoke_inner),
            (-x_in_leg, L_kick),
            (-half_w, L_kick),
        ]
        with bd.BuildSketch(bd.Plane.XY) as sk_kick:
            bd.Polygon(*u_pts, align=None)
            for (tx, ty), rad in (
                ((-half_w, y_yoke_top), r_yoke_outer),
                ((half_w, y_yoke_top), r_yoke_outer),
                ((-half_w, L_kick), r_foot_corner),
                ((half_w, L_kick), r_foot_corner),
            ):
                verts = [
                    v
                    for v in sk_kick.vertices()
                    if math.hypot(v.X - tx, v.Y - ty) < 0.05
                ]
                if verts and rad >= 0.8:
                    bd.fillet(verts, radius=rad)
        with bd.BuildPart() as bp_kick_u:
            bd.extrude(sk_kick.sketch, amount=t_hinge)
        rear_kickstand = Solid.from_native(bp_kick_u).union(leaf_b)

        # Reinforce the two outer kickstand legs (strictly Y >= 0, which always
        # swings downward away from the phone) up to t_kick for lateral stiffness.
        if t_kick > t_hinge + 1e-4:
            leg_pts = [
                (x_in_leg, 0.0),
                (half_w, 0.0),
                (half_w, L_kick),
                (x_in_leg, L_kick),
            ]
            with bd.BuildSketch(bd.Plane.XY) as sk_leg:
                bd.Polygon(*leg_pts, align=None)
                verts = [
                    v
                    for v in sk_leg.vertices()
                    if math.hypot(v.X - half_w, v.Y - L_kick) < 0.05
                ]
                if verts and r_foot_corner >= 0.8:
                    bd.fillet(verts, radius=r_foot_corner)
            with bd.BuildPart() as bp_leg:
                bd.extrude(sk_leg.sketch, amount=t_kick)
            right_cap = Solid.from_native(bp_leg)
            left_cap = right_cap.mirror("YZ")
            rear_kickstand = rear_kickstand.union(right_cap).union(left_cap)

        # 4. Build symmetric upward-facing rotary mechanical tilt-stop ledges in
        #    the two stop bands flanking the hinge barrel: |X| in [half_hinge + clr, half_front].
        #    Front Frame's stop face lies on ray alpha_f = 90° - beta_open / 2 and
        #    Rear Kickstand's stop heel lies on ray alpha_k = 90° + beta_open / 2
        #    around pivot (0, r_k), both strictly within r <= r_k (= 3.5 mm) so the
        #    stop heels also stay strictly behind Front Frame's phone contact plane.
        x_stop_lo = half_hinge + max(0.25, clr)
        x_stop_hi = half_front
        stop_band_w = x_stop_hi - x_stop_lo
        if stop_band_w > 1.0:
            x_stop_mid = 0.5 * (x_stop_lo + x_stop_hi)
            r_stop_outer = r_k  # Z_max = 2 * r_k = 7.0 < t_front at every angle
            r_hub_clear = 1.2
            off = _FOLD_STOP_FACE_CLEARANCE

            # Front Frame stop lug (+Y side, embedded into Front Frame at Y = r_slot + 2.0).
            # Rear Kickstand never crosses ray alpha_f for opening angles in [0, beta_open],
            # and its lower yoke remains strictly in Y < 0 throughout the swing.
            a_f = math.pi / 2.0 - half_beta
            cos_af, sin_af = math.cos(a_f), math.sin(a_f)
            fy0 = r_hub_clear * cos_af + off * sin_af
            fz0 = r_k + r_hub_clear * sin_af - off * cos_af
            fy1 = r_stop_outer * cos_af + off * sin_af
            fz1 = r_k + r_stop_outer * sin_af - off * cos_af

            front_stop_pts = [
                (r_slot + 2.0, 0.0),
                (r_slot + 2.0, min(t_front, fz1 + 0.4)),
                (fy1, fz1),
                (fy0, fz0),
                (max(0.4, fy0), 0.0),
            ]
            with bd.BuildPart() as bp_fstop:
                with bd.BuildSketch(bd.Plane.YZ):
                    bd.Polygon(*front_stop_pts, align=None)
                bd.extrude(amount=stop_band_w / 2.0, both=True)
            fstop_one = Solid.from_native(bp_fstop)
            front_frame = (
                front_frame
                .union(fstop_one.translate((x_stop_mid, 0.0, 0.0)))
                .union(fstop_one.translate((-x_stop_mid, 0.0, 0.0)))
            )

            # Rear Kickstand stop heel (-Y side, embedded into the yoke at Y = -r_slot - 2.0).
            a_k = math.pi / 2.0 + half_beta
            cos_ak, sin_ak = math.cos(a_k), math.sin(a_k)
            ky0 = r_hub_clear * cos_ak - off * sin_ak
            kz0 = r_k + r_hub_clear * sin_ak + off * cos_ak
            ky1 = r_stop_outer * cos_ak - off * sin_ak
            kz1 = r_k + r_stop_outer * sin_ak + off * cos_ak

            kick_stop_pts = [
                (-(r_slot + 2.0), 0.0),
                (min(-0.4, ky0), 0.0),
                (ky0, kz0),
                (ky1, kz1),
                (-(r_slot + 2.0), t_hinge),
            ]
            with bd.BuildPart() as bp_kstop:
                with bd.BuildSketch(bd.Plane.YZ):
                    bd.Polygon(*kick_stop_pts, align=None)
                bd.extrude(amount=stop_band_w / 2.0, both=True)
            kstop_one = Solid.from_native(bp_kstop)
            rear_kickstand = (
                rear_kickstand
                .union(kstop_one.translate((x_stop_mid, 0.0, 0.0)))
                .union(kstop_one.translate((-x_stop_mid, 0.0, 0.0)))
            )

        assert front_frame.solid_count == 1, (
            f"DeviceStand Front Frame expected 1 solid, got {front_frame.solid_count}"
        )
        assert rear_kickstand.solid_count == 1, (
            f"DeviceStand Rear Kickstand expected 1 solid, got {rear_kickstand.solid_count}"
        )
        self._fold_flat_pieces = (front_frame, rear_kickstand)
        return self._fold_flat_pieces

    def _pose_foldable_with_shift(
        self, *, open_angle_deg: float, upright: bool
    ) -> tuple[Solid, Solid, float]:
        """Pose the two foldable pieces and return ``(front, kick, z_shift)``."""
        front_flat, kick_flat = self._build_foldable_flat_pieces()
        r_k = _FOLD_KNUCKLE_DIA / 2.0

        front = front_flat
        kick = kick_flat
        if abs(open_angle_deg) > 1e-9:
            kick = kick.rotate("X", -open_angle_deg, origin=(0.0, 0.0, r_k))

        z_shift = 0.0
        if upright:
            front = front.rotate("X", -self.tilt_angle_deg)
            kick = kick.rotate("X", -self.tilt_angle_deg)
            zmin = min(front.bounding_box().zmin, kick.bounding_box().zmin)
            if abs(zmin) > 1e-9:
                z_shift = -zmin
                front = front.translate((0.0, 0.0, z_shift))
                kick = kick.translate((0.0, 0.0, z_shift))

        return front, kick, z_shift

    def _pose_foldable(
        self, *, open_angle_deg: float, upright: bool
    ) -> tuple[Solid, Solid]:
        """Pose the two foldable pieces at ``open_angle_deg`` (deployed or flat)."""
        front, kick, _z_shift = self._pose_foldable_with_shift(
            open_angle_deg=open_angle_deg,
            upright=upright,
        )
        return front, kick

    def _get_foldable_deployed(self) -> tuple[Solid, Solid]:
        if self._fold_deployed_pieces is None:
            front, kick, z_shift = self._pose_foldable_with_shift(
                open_angle_deg=self.fold_open_angle_deg,
                upright=True,
            )
            self._fold_deployed_z_shift = z_shift
            self._fold_deployed_pieces = (front, kick)
        return self._fold_deployed_pieces

    def folded_assembly(self) -> Assembly:
        """Return the print-in-place flat/folded :class:`Assembly` lying coplanar on ``Z = 0``.

        When ``foldable=False``, returns the monolithic stand assembly unchanged.
        When ``foldable=True``, returns ``"Front Frame"`` and ``"Rear Kickstand"``
        lying flat on ``Z = 0`` at ``0°`` opening angle ready for FDM printing
        (with ``< 1e-4 mm³`` inter-piece overlap).
        """
        from vibe_cading.geometry import Assembly

        if not self.foldable:
            return self.to_assembly()

        front_flat, kick_flat = self._build_foldable_flat_pieces()
        asm = Assembly(name="DeviceStand_Folded")
        asm.add(
            front_flat,
            name="Front Frame",
            color="steelblue",
            explosion_vector=(0.0, 1.0, 0.0),
            material_role="structural",
        )
        asm.add(
            kick_flat,
            name="Rear Kickstand",
            color="lightsteelblue",
            explosion_vector=(0.0, -1.0, 0.0),
            material_role="structural",
        )
        return asm

    def folded_solid(self) -> Solid:
        """Return the flat/folded compound :class:`Solid` lying coplanar on ``Z = 0``."""
        return self.folded_assembly().solid

    # ------------------------------------------------------------------
    # Public PartProtocol & AssemblyProtocol interface
    # ------------------------------------------------------------------

    @property
    def front_frame_solid(self) -> Solid:
        """Front Frame solid (deployed pose when ``foldable=True``, else monolithic stand)."""
        if not self.foldable:
            return self.solid
        return self._get_foldable_deployed()[0]

    @property
    def rear_kickstand_solid(self) -> Solid | None:
        """Rear Kickstand solid in deployed pose when ``foldable=True``, else ``None``."""
        if not self.foldable:
            return None
        return self._get_foldable_deployed()[1]

    def to_assembly(self) -> Assembly:
        """Return the backend-neutral :class:`Assembly` for this desk stand."""
        from vibe_cading.geometry import Assembly

        asm = Assembly(name="DeviceStand")
        if not self.foldable:
            if self._mono_solid is None:
                self._mono_solid = self._build_monolithic()
            asm.add(
                self._mono_solid,
                name="DeviceStand",
                color="steelblue",
                explosion_vector=(0.0, 0.0, 0.0),
                material_role="structural",
            )
            return asm

        front, kick = self._get_foldable_deployed()
        asm.add(
            front,
            name="Front Frame",
            color="steelblue",
            explosion_vector=(0.0, 1.0, 0.0),
            material_role="structural",
        )
        asm.add(
            kick,
            name="Rear Kickstand",
            color="lightsteelblue",
            explosion_vector=(0.0, -1.0, 0.0),
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ordered ``(solid, name, color)`` tuples for all pieces."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Return the stand geometry (single solid if ``foldable=False``, 2-body compound if ``True``)."""
        if not self.foldable:
            if self._mono_solid is None:
                self._mono_solid = self._build_monolithic()
            return self._mono_solid
        return self.to_assembly().solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this desk stand."""
        prof = self.tolerance
        bb = self.solid.bounding_box()
        bb_min, bb_max = bbox_tuple(bb)
        theta = math.radians(self.tilt_angle_deg)
        sin_t = math.sin(theta)
        cos_t = math.cos(theta)

        features: list[FeatureIntent] = []
        backrest_angle_from_z = 90.0 - self.tilt_angle_deg
        if self.foldable:
            backrest_reason = (
                "Phone/tablet weight bends the Front Frame backrest along its "
                "longitudinal fiber axis (0, -cos(tilt), sin(tilt)); printing "
                "flat in folded_assembly() aligns these fibers strictly in XY (alpha=90 deg)."
            )
            backrest_rule = "structural-integrity:ST1"
        elif backrest_angle_from_z < 45.0:
            backrest_reason = (
                "Phone/tablet weight bends the tilted backrest along its longitudinal "
                f"fiber axis (0, -cos(tilt), sin(tilt)), angled {backrest_angle_from_z:g} deg "
                "from +Z (accepted structural-integrity:ST12 trade-off for support-free "
                "upright printing of lightweight desk devices, reinforced by the rear A-frame strut)."
            )
            backrest_rule = "structural-integrity:ST1,ST12"
        else:
            backrest_reason = (
                "Phone/tablet weight bends the tilted backrest along its longitudinal "
                f"fiber axis (0, -cos(tilt), sin(tilt)), angled {backrest_angle_from_z:g} deg "
                "from +Z (>=45 deg SC5 threshold)."
            )
            backrest_rule = "structural-integrity:ST1"

        load_cases: list[LoadCase] = [
            LoadCase(
                label="device_backrest_bending",
                kind="bending",
                axis=(0.0, r6(-cos_t), r6(sin_t)),
                duty="static",
                reason=backrest_reason,
                rule_ref=backrest_rule,
            ),
        ]
        reinforced: list[ReinforcedRegion] = []

        if not self.foldable:
            bodies = (
                BodySpec(id="device_stand", name="DeviceStand", role="structural"),
            )
            orientation = OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        bed_face=PlaneFaceSelector(
                            point_mm=(
                                0.0,
                                r6(0.5 * (self.mono_y_rear_foot + self.mono_y_front_foot)),
                                0.0,
                            ),
                            normal=(0.0, 0.0, -1.0),
                            tolerance_mm=0.1,
                        ),
                        strength="must",
                        reason=(
                            "Monolithic A-frame desk stand prints upright on its flat Z=0 "
                            "desk footprint with 0.0 mm^2 overhangs across 40-80 deg tilts "
                            "and a self-supporting 44-deg arched cable tunnel."
                        ),
                        rule_ref="dfam-fdm:O1",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="skirt",
            )
            features.append(
                FeatureIntent(
                    id="device_cradle_plane",
                    label="Tilted device backrest and cradle plane",
                    kind="mating_plane",
                    fit_grade="free",
                    selector=PlaneFaceSelector(
                        point_mm=(0.0, 0.0, r6(self.cradle_elevation_z)),
                        normal=(0.0, r6(sin_t), r6(cos_t)),
                        tolerance_mm=0.25,
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Tilted backrest and 46.5+ deg front retaining lip print support-free.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="prefer",
                            reason="Keep Z-seams off the visible device-contact cradle face.",
                        ),
                    ),
                )
            )
            if self.cable_slot:
                hw = 0.5 * self.cable_slot_width
                y_lo = max(bb.ymin, self.mono_y_rear_foot)
                y_hi = min(bb.ymax, self.mono_y_front_foot)
                features.append(
                    FeatureIntent(
                        id="charging_cable_slot",
                        label="Bottom charging-cable pass-through slot & rear arched tunnel",
                        kind="fluid_or_air_channel",
                        fit_grade="free",
                        selector=BBoxSelector(
                            min_mm=(r6(-hw), r6(y_lo), 0.0),
                            max_mm=(r6(hw), r6(y_hi), r6(min(bb.zmax, self.cradle_elevation_z))),
                        ),
                        constraints=(
                            FeatureConstraint(
                                rule="no_supports",
                                strength="must",
                                reason="44-degree arched under-base cable tunnel prints 100% support-free.",
                            ),
                        ),
                    )
                )
            support_reason = (
                "Monolithic A-frame desk stand prints upright on Z=0 with 0.0 mm^2 "
                "overhangs (<=43.9 deg A-frame cutout and arched cable tunnel)."
            )
        else:
            bodies = (
                BodySpec(id="front_frame", name="Front Frame", role="structural"),
                BodySpec(id="rear_kickstand", name="Rear Kickstand", role="structural"),
            )
            load_cases.append(
                LoadCase(
                    label="easel_hinge_tilt_stop",
                    kind="compression",
                    axis=(0.0, 0.0, 1.0),
                    duty="cyclic",
                    reason=(
                        "Top print-in-place hinge and flanking rotary tilt-stop ledges carry "
                        "deployed easel compression and repeated folding cycles."
                    ),
                    rule_ref="structural-integrity:ST1",
                )
            )
            reinforced.extend(
                [
                    ReinforcedRegion(
                        label="front_frame_structure",
                        selector=BodySelector("Front Frame"),
                        requirement=RegionRequirement(min_wall_loops=4),
                        reason="Strengthens Front Frame cradle lip and print-in-place hinge knuckles.",
                        strength="prefer",
                    ),
                    ReinforcedRegion(
                        label="rear_kickstand_structure",
                        selector=BodySelector("Rear Kickstand"),
                        requirement=RegionRequirement(min_wall_loops=4),
                        reason="Strengthens Rear Kickstand yoke, legs, and rotary tilt-stop heels.",
                        strength="prefer",
                    ),
                ]
            )
            orientation = OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        strength="avoid",
                        reason=(
                            "Deployed standing preview pose is not print-flat and cannot "
                            "print support-free as exported; export folded_assembly() / "
                            "folded_solid() so Front Frame and Rear Kickstand lie coplanar "
                            "on Z=0 for support-free print-in-place printing."
                        ),
                        rule_ref="dfam-fdm:O1,F2",
                    ),
                ),
                allow_auto_reorient=True,
                adhesion_hint="skirt",
            )

            # Exact deployed hinge pivot & backrest plane via recorded z_shift.
            self._get_foldable_deployed()
            r_k = _FOLD_KNUCKLE_DIA / 2.0
            z_shift = self._fold_deployed_z_shift
            piv_rot = rotate_point_about_x((0.0, 0.0, r_k), (0.0, 0.0), -self.tilt_angle_deg)
            y_piv = piv_rot[1]
            z_piv = r6(piv_rot[2] + z_shift)

            cradle_pt_rot = rotate_point_about_x(
                (0.0, 0.5 * self.fold_y_cradle_seat, self.fold_front_thickness),
                (0.0, 0.0),
                -self.tilt_angle_deg,
            )
            cradle_n = rotate_vec_about_x((0.0, 0.0, 1.0), -self.tilt_angle_deg)

            features.append(
                FeatureIntent(
                    id="device_cradle_plane",
                    label="Front Frame tilted device backrest and cradle plane",
                    kind="mating_plane",
                    fit_grade="free",
                    selector=PlaneFaceSelector(
                        point_mm=(0.0, cradle_pt_rot[1], r6(cradle_pt_rot[2] + z_shift)),
                        normal=cradle_n,
                        tolerance_mm=0.25,
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_seam",
                            strength="prefer",
                            reason="Keep Z-seams off the visible device-contact backrest surface.",
                        ),
                    ),
                )
            )
            features.append(
                FeatureIntent(
                    id="easel_pip_hinge",
                    label="Top print-in-place easel hinge knuckles",
                    kind="print_in_place_gap",
                    fit_grade="free",
                    selector=CylinderSelector(
                        origin_mm=(r6(-0.5 * self.fold_hinge_width), y_piv, z_piv),
                        axis=(1.0, 0.0, 0.0),
                        radius_mm=r6(r_k),
                        length_mm=r6(self.fold_hinge_width),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Print-in-place hinge clearances must stay completely free of slicer supports.",
                        ),
                        FeatureConstraint(
                            rule="no_seam",
                            strength="must",
                            reason="Z-seams inside conical PIP hinge gaps fuse Front Frame and Rear Kickstand.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="must",
                            reason="Preserves profile.free.radial hinge clearance for smooth break-free folding.",
                        ),
                    ),
                )
            )
            if self.cable_slot:
                hw = 0.5 * self.cable_slot_width
                front_bb = self.front_frame_solid.bounding_box()
                slot_corners = [
                    rotate_point_about_x((0.0, y_c, z_c), (0.0, 0.0), -self.tilt_angle_deg)
                    for y_c in (self.fold_y_cradle_seat, self.fold_frame_length)
                    for z_c in (0.0, self.fold_front_thickness)
                ]
                ys = [pt[1] for pt in slot_corners]
                zs = [pt[2] + z_shift for pt in slot_corners]
                features.append(
                    FeatureIntent(
                        id="charging_cable_slot",
                        label="Centered Front Frame charging-cable pass-through slot",
                        kind="fluid_or_air_channel",
                        fit_grade="free",
                        selector=BBoxSelector(
                            min_mm=(
                                r6(-hw),
                                r6(max(front_bb.ymin, min(ys))),
                                r6(max(front_bb.zmin, min(zs))),
                            ),
                            max_mm=(
                                r6(hw),
                                r6(min(front_bb.ymax, max(ys))),
                                r6(min(front_bb.zmax, max(zs))),
                            ),
                        ),
                        constraints=(
                            FeatureConstraint(
                                rule="precise_wall",
                                strength="prefer",
                                reason="Preserves charging-cable pass-through slot width through the cradle lip.",
                            ),
                        ),
                    )
                )
            support_reason = None

        return ManufacturingIntent(
            part=PartIdentity(
                name="device_stand_foldable" if self.foldable else "device_stand",
                title=(
                    f"{'Foldable ' if self.foldable else ''}Device Stand "
                    f"({self.tilt_angle_deg:g} deg, {self.stand_width:g} mm)"
                ),
                summary=(
                    f"{'Two-piece print-in-place foldable' if self.foldable else 'Monolithic'} "
                    f"ergonomic phone/tablet desk stand (tilt={self.tilt_angle_deg:g} deg, "
                    f"device_thickness={self.device_thickness_mm:g} mm)."
                ),
                tags=(
                    "device-stand",
                    "desk-stand",
                    "foldable" if self.foldable else "monolithic",
                ),
                bodies=bodies,
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=bb_min,
                bbox_max_mm=bb_max,
                body_count=len(bodies),
            ),
            tolerances=tolerance_contract_from_profile(
                prof,
                layer_height_mm=0.20,
                elephant_foot_relief_modeled=False,
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=25.0,
                service_temp_peak_c=35.0,
                load_type="cyclic" if self.foldable else "static",
                uv_outdoor=False,
                moisture_exposure="indoor_dry",
                chemical_exposure=("none",),
                flex_required=False,
            ),
            material=functional_material_intent(
                recommended=(
                    MaterialRecommendation(
                        family="PLA+",
                        strength="prefer",
                        reason="Rigid desk stand with crisp cosmetic faces and clean print-in-place hinge clearances.",
                        rule_ref="material-selection:MAT3",
                    ),
                    MaterialRecommendation(
                        family="PETG",
                        strength="prefer",
                        reason="Tougher impact and hinge durability for travel foldable stands.",
                        rule_ref="material-selection:MAT3",
                    ),
                    MaterialRecommendation(
                        family="PLA",
                        strength="prefer",
                        reason="Clean surface finish for indoor desktop stands.",
                        rule_ref="material-selection:MAT3",
                    ),
                ),
                drying_recommended=False,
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
                layer_height_mm=LayerHeightRange(min_mm=0.12, target_mm=0.20, max_mm=0.24),
                support_reason=support_reason,
                include_supports=(not self.foldable),
                seam_policy="rear",
                scarf_seam="forbid",
                wall_order="inner_outer",
                avoid_crossing_walls=True if self.foldable else None,
                cooling_note=(
                    (
                        "Export folded_assembly() / folded_solid() so Front Frame and Rear "
                        "Kickstand lie coplanar on Z=0 for 100% support-free print-in-place "
                        "printing; never place supports inside the top PIP hinge gaps."
                    )
                    if self.foldable
                    else None
                ),
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="vibe_cading.mechanical.mounts.device_stand.DeviceStand",
            ),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show monolithic (left) and foldable deployed (right) device stands."""
        if kwargs:
            return cls(**kwargs).assembly_pieces()
        mono = cls(foldable=False)
        fold = cls(foldable=True)
        offset = mono.stand_width * 0.72
        pieces: list[AssemblyPiece] = [
            (mono.solid.translate((-offset, 0.0, 0.0)), "Monolithic DeviceStand", "steelblue"),
        ]
        for s, name, color in fold.assembly_pieces():
            pieces.append((s.translate((offset, 0.0, 0.0)), f"Foldable {name}", color))
        return pieces


__all__ = ["DeviceStand"]
