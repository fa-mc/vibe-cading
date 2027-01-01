# SPDX-License-Identifier: Apache-2.0

"""Parametric rigid and flexible shaft coupler with captive-nut set-screw clamping.

Authors geometry lazily via native ``build123d`` (zero ``cadquery`` dependency)
and exposes the backend-neutral :class:`~vibe_cading.geometry.Solid` interface
satisfying :class:`~vibe_cading.protocols.PartProtocol`.

Coordinate system
-----------------
* ``(0, 0, 0)``: bottom center of the coupler body sitting flat on the print
  bed ``Z = 0``; shaft axis runs along ``+Z`` spanning ``Z ∈ [0, length]``.
* **Lower hub (Shaft A):** spans ``Z ∈ [0, length / 2]`` with bore ``bore_a_mm``
  (shape ``bore_a_shape``), an axial drop-in M3 captive hex-nut trap opening
  from ``Z = 0`` (with a short ``~2.6 mm`` bridged roof), and a radial M3
  clearance hole entering from ``+Y`` straight to the bore.
* **Upper hub (Shaft B):** spans ``Z ∈ [length / 2, length]`` with bore
  ``bore_b_mm`` (shape ``bore_b_shape``), an axial drop-in M3 captive hex-nut
  trap opening from ``Z = length``, and a radial M3 clearance hole entering
  from ``+Y`` straight to the bore.
* **D-shaft & Hex bore alignment:** ``"d_shaft"`` and ``"hex"`` bores orient a
  flat face perpendicular to ``+Y`` so the radial M3 set screw bears squarely
  against a shaft flat rather than a corner.
* **Stepped-bore support-free transition:** whenever ``bore_a`` has a wider
  radial extent than ``bore_b``'s minimum inscribed radius, an internal 45°
  conical transition eliminates downward-facing ``OH5`` annular ceilings.
* **Flexible midsection (``flexible=True``):** carves a 44°-beveled flat-sided
  square relief waist between the two clamping hubs, cuts two 90°-alternating
  transverse bridge-slit flexure slots across a matching square central
  diaphragm aperture (``<= 9.6 mm`` straight-chord ``OH4`` bridges with zero
  ``OH5`` interior-free-edge failures, leaving paired beam struts along ``±X``
  and ``±Y`` with ``~7.9×`` local cross-section bending compliance ratio
  ``I_rigid / I_flex_min`` and ``> 3×`` full-coupler end-to-end compliance),
  and lofts a 44° pyramidal frustum above Tier 2 smoothly into ``bore_b``.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid
    from vibe_cading.protocols import AssemblyPiece

_VALID_BORE_SHAPES: tuple[str, ...] = ("round", "d_shaft", "hex")

# Standard ISO 4032 M3 hex nut nominal dimensions (matching MetricHexNut.DIMENSIONS["M3"]).
_M3_NUT_WAF: float = 5.5
_M3_NUT_THICKNESS: float = 2.4
_M3_CLEARANCE_DIA: float = float(METRIC_SIZES["M3"]["clearance"])

# Structural / DfAM floors (mm).
_MIN_BORE_WALL_360: float = 2.0
# Load-bearing outer wall behind the captive M3 nut (at the sharp hex corners).
_MIN_NUT_OUTER_WALL: float = 1.5
# Unloaded inner retaining web between bore and captive M3 nut (preferred >= 1.5 mm
# whenever radial space permits; 0.95 mm hard floor keeps default 8 mm bore inside
# 20 mm OD valid across all 8 shipped profiles including tpu_95a while > 2e / SC1 0.9 mm).
_MIN_NUT_INNER_WALL: float = 0.95
_PREF_NUT_INNER_WALL: float = 1.50
# Minimum axial distance from end face to M3 clearance-hole edge.
_MIN_END_TO_SCREW_EDGE: float = 1.85
# Minimum solid axial wall between features (nut pockets, flexure slots).
_MIN_AXIAL_LIGAMENT: float = 1.50
# Flexure waist & bridge-slit constants (mm).
_FLEX_SLOT_HEIGHT: float = 1.20  # 6 x 0.20 mm FDM layers
_FLEX_DIAPHRAGM_MIN: float = 1.60
_FLEX_UPPER_LAND_MIN: float = 1.40
_FLEX_LOWER_BEVEL_H: float = 1.00  # upward-facing 0° overhang inward bevel
_FLEX_UPPER_BEVEL_SLOPE: float = 1.04  # 43.9° < 45° C1 outward bevel
_FLEX_MIN_STRUT_WIDTH: float = 2.00
_FLEX_MAX_FLAT_BRIDGE: float = 9.60  # strictly <= 10.0 mm OH4 bridge limit
_FLEX_PYR_NECK_H: float = 0.20  # 1 FDM layer vertical neck above Tier 2 bridge
# Standard robotics / NEMA stepper D-shaft flat depth (0.5 mm on >= 5 mm shafts,
# proportional 0.20 * r on sub-5 mm shafts so 3..10+ mm commercial D-shafts fit).
_D_SHAFT_MAX_FLAT_DEPTH: float = 0.50
_D_SHAFT_SMALL_FLAT_FRAC: float = 0.20

_VALUE_DOC = {
    "ShaftCoupler.bore_a_shape": {
        "round": "Circular lower shaft bore with profile.slip.radial clearance",
        "d_shaft": (
            "D-profile lower shaft bore with flat perpendicular to +Y facing the "
            "radial M3 set screw (default)"
        ),
        "hex": (
            "Regular hexagonal lower shaft bore sized by across-flats with a flat "
            "perpendicular to +Y facing the radial M3 set screw"
        ),
    },
    "ShaftCoupler.bore_b_shape": {
        "round": "Circular upper shaft bore with profile.slip.radial clearance (default)",
        "d_shaft": (
            "D-profile upper shaft bore with flat perpendicular to +Y facing the "
            "radial M3 set screw"
        ),
        "hex": (
            "Regular hexagonal upper shaft bore sized by across-flats with a flat "
            "perpendicular to +Y facing the radial M3 set screw"
        ),
    },
}

_API_RELATIONS = {
    "ShaftCoupler": {
        "related_classes": [
            "vibe_cading.mechanical.gears.bore.DBore",
            "vibe_cading.mechanical.gears.bore.HexBore",
            "vibe_cading.mechanical.gears.bore.RoundBore",
            "vibe_cading.mechanical.holes.CaptiveNutPocket",
            "vibe_cading.mechanical.holes.ClearanceHole",
        ],
        "mating_plane": (
            "Shaft axis along +Z through (0, 0, 0); flat print-bed bottom at Z=0; "
            "bore_a spans Z in [0, length/2], bore_b spans Z in [length/2, length]; "
            "radial M3 set-screw axes enter from +Y toward -Y"
        ),
    },
}


def _require_positive_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a positive number (got {value!r})")
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 (got {value!r})")
    return fval


def _d_shaft_nominal_flat_offset(nominal_mm: float) -> float:
    """Return nominal center-to-flat offset for a commercial D-shaft of ``nominal_mm``."""
    r_nom = nominal_mm / 2.0
    flat_depth = min(_D_SHAFT_MAX_FLAT_DEPTH, _D_SHAFT_SMALL_FLAT_FRAC * r_nom)
    return r_nom - flat_depth


def _bore_radii(
    nominal_mm: float, shape: str, clr: float
) -> tuple[float, float, float]:
    """Return ``(r_max, r_min, r_plus_y)`` for a shaft bore with slip clearance.

    * ``r_max``: maximum distance from the Z axis to any point on the bore.
    * ``r_min``: minimum inscribed radius (used for 45° step-transition checks).
    * ``r_plus_y``: maximum Y coordinate of the bore cross-section (facing the
      ``+Y`` captive M3 nut pocket).
    """
    r_nom = nominal_mm / 2.0
    if shape == "round":
        r = r_nom + clr
        return r, r, r
    if shape == "d_shaft":
        r = r_nom + clr
        flat_y = _d_shaft_nominal_flat_offset(nominal_mm) + clr
        return r, flat_y, flat_y
    # hex (rotated so two flats lie perpendicular to ±Y)
    r_in = r_nom + clr
    r_circ = (nominal_mm + 2.0 * clr) / math.sqrt(3.0)
    return r_circ, r_in, r_in


def _solve_nut_radial_placement(
    *,
    label: str,
    r_out: float,
    r_bore_max: float,
    r_bore_plus_y: float,
    r_nut_in: float,
    nut_t: float,
) -> tuple[float, float, float, float]:
    """Validate wall thickness and place one radial M3 captive-nut pocket.

    Returns ``(y_nut_in, y_nut_out, inner_wall, outer_corner_wall)``.
    Guarantees the load-bearing outer wall behind the nut corners stays
    ``>= _MIN_NUT_OUTER_WALL`` (1.5 mm) and the inner retaining wall stays
    ``>= _MIN_NUT_INNER_WALL`` (preferring ``>= _PREF_NUT_INNER_WALL`` = 1.5 mm
    whenever radial room permits).
    """
    wall_360 = r_out - r_bore_max
    if wall_360 < _MIN_BORE_WALL_360 - 1e-9:
        raise ValueError(
            f"{label}: outer_diameter={2.0 * r_out:.2f} mm leaves only "
            f"{wall_360:.2f} mm radial wall around bore (need >= "
            f"{_MIN_BORE_WALL_360:.1f} mm); increase outer_diameter or reduce bore"
        )

    r_outer_limit = r_out - _MIN_NUT_OUTER_WALL
    if r_outer_limit <= r_nut_in + 1e-6:
        raise ValueError(
            f"{label}: outer_diameter={2.0 * r_out:.2f} mm is too small to enclose "
            f"an M3 captive nut pocket with >= {_MIN_NUT_OUTER_WALL:.1f} mm outer wall"
        )
    y_out_max = math.sqrt(r_outer_limit * r_outer_limit - r_nut_in * r_nut_in)
    y_in_max = y_out_max - nut_t
    max_inner_wall = y_in_max - r_bore_plus_y

    if max_inner_wall < _MIN_NUT_INNER_WALL - 1e-9:
        raise ValueError(
            f"{label}: insufficient radial hub wall between bore "
            f"(+Y={r_bore_plus_y:.2f} mm) and outer_diameter={2.0 * r_out:.2f} mm "
            f"for an M3 captive nut pocket (thickness={nut_t:.2f} mm, "
            f"outer wall >= {_MIN_NUT_OUTER_WALL:.1f} mm leaves only "
            f"{max_inner_wall:.2f} mm inner wall, need >= {_MIN_NUT_INNER_WALL:.2f} mm)"
        )

    y_in_pref = r_bore_plus_y + _PREF_NUT_INNER_WALL
    if y_in_pref <= y_in_max:
        lo, hi = y_in_pref, y_in_max
        for _ in range(48):
            mid = 0.5 * (lo + hi)
            w_in = mid - r_bore_plus_y
            w_out = r_out - math.hypot(r_nut_in, mid + nut_t)
            if w_in < w_out:
                lo = mid
            else:
                hi = mid
        y_nut_in = 0.5 * (lo + hi)
    else:
        y_nut_in = y_in_max

    y_nut_out = y_nut_in + nut_t
    inner_wall = y_nut_in - r_bore_plus_y
    outer_corner_wall = r_out - math.hypot(r_nut_in, y_nut_out)
    return y_nut_in, y_nut_out, inner_wall, outer_corner_wall


class ShaftCoupler:
    """Parametric rigid or flexible shaft coupler with M3 captive-nut clamping.

    Connects two coaxial shafts (lower ``bore_a_mm`` and upper ``bore_b_mm``)
    with independently selectable ``"round"``, ``"d_shaft"``, or ``"hex"`` bore
    profiles sized via :func:`~vibe_cading.print_settings.resolve_profile`.
    Both clamping hubs compose :class:`~vibe_cading.mechanical.holes.CaptiveNutPocket`
    and :class:`~vibe_cading.mechanical.holes.ClearanceHole` for durable M3
    set-screw retention in 3D-printed parts.

    Parameters
    ----------
    bore_a_mm:
        Lower shaft bore nominal diameter (or hex across-flats) in mm,
        spanning ``Z ∈ [0, length / 2]`` (default ``5.0``).
    bore_b_mm:
        Upper shaft bore nominal diameter (or hex across-flats) in mm,
        spanning ``Z ∈ [length / 2, length]`` (default ``8.0``).
    bore_a_shape:
        Lower bore cross-section: ``"round"``, ``"d_shaft"``, or ``"hex"``
        (default ``"d_shaft"``).
    bore_b_shape:
        Upper bore cross-section: ``"round"``, ``"d_shaft"``, or ``"hex"``
        (default ``"round"``).
    outer_diameter:
        Coupler body outer diameter in mm (default ``20.0``).
    length:
        Total axial length along ``+Z`` in mm (default ``28.0``).
    flexible:
        When ``True``, carves a 44°-beveled square relief waist and two
        90°-alternating transverse bridge-slit flexure slots between the two
        clamping hubs for genuine angular and axial shaft-misalignment
        compliance without overhangs or fragile helical sweeps. Default
        ``False``.
    profile:
        Tolerance profile (``ToleranceProfile | str | None``). ``None`` resolves
        via :func:`~vibe_cading.print_settings.resolve_profile`.
    """

    def __init__(
        self,
        bore_a_mm: float = 5.0,
        bore_b_mm: float = 8.0,
        bore_a_shape: Literal["round", "d_shaft", "hex"] = "d_shaft",
        bore_b_shape: Literal["round", "d_shaft", "hex"] = "round",
        outer_diameter: float = 20.0,
        length: float = 28.0,
        flexible: bool = False,
        profile: ProfileSpec = None,
    ) -> None:
        bore_a_f = _require_positive_float("bore_a_mm", bore_a_mm)
        bore_b_f = _require_positive_float("bore_b_mm", bore_b_mm)
        od_f = _require_positive_float("outer_diameter", outer_diameter)
        len_f = _require_positive_float("length", length)

        if bore_a_shape not in _VALID_BORE_SHAPES:
            raise ValueError(
                f"bore_a_shape must be one of {_VALID_BORE_SHAPES} "
                f"(got {bore_a_shape!r})"
            )
        if bore_b_shape not in _VALID_BORE_SHAPES:
            raise ValueError(
                f"bore_b_shape must be one of {_VALID_BORE_SHAPES} "
                f"(got {bore_b_shape!r})"
            )
        if not isinstance(flexible, bool):
            raise ValueError(f"flexible must be a bool (got {flexible!r})")

        prof = resolve_profile(profile)
        bore_clr = max(0.0, float(prof.slip.radial))
        r_out = od_f / 2.0

        r_a_max, r_a_min, r_a_y = _bore_radii(bore_a_f, bore_a_shape, bore_clr)
        r_b_max, r_b_min, r_b_y = _bore_radii(bore_b_f, bore_b_shape, bore_clr)

        # M3 captive nut pocket & radial clearance hole dimensions from profile.
        r_nut_in = _M3_NUT_WAF / 2.0 + float(prof.free.radial)
        r_nut_c = r_nut_in / math.cos(math.radians(30.0))
        nut_t = _M3_NUT_THICKNESS + max(0.0, float(prof.free.axial))
        r_m3_hole = _M3_CLEARANCE_DIA / 2.0 + float(prof.free.radial)

        y_nut_a_in, y_nut_a_out, wall_a_in, wall_a_out = _solve_nut_radial_placement(
            label="ShaftCoupler(hub_a)",
            r_out=r_out,
            r_bore_max=r_a_max,
            r_bore_plus_y=r_a_y,
            r_nut_in=r_nut_in,
            nut_t=nut_t,
        )
        y_nut_b_in, y_nut_b_out, wall_b_in, wall_b_out = _solve_nut_radial_placement(
            label="ShaftCoupler(hub_b)",
            r_out=r_out,
            r_bore_max=r_b_max,
            r_bore_plus_y=r_b_y,
            r_nut_in=r_nut_in,
            nut_t=nut_t,
        )

        # Axial hub & screw placement.
        z_mid = len_f / 2.0
        min_end_to_screw = r_m3_hole + _MIN_END_TO_SCREW_EDGE
        same_bore = (
            bore_a_shape == bore_b_shape
            and math.isclose(bore_a_f, bore_b_f, abs_tol=1e-9)
        )
        # Account for 64-gon inscribed radius of RoundBore/DBore so polygonal
        # phase mismatch never leaves microscopic C2 horizontal slivers at step_z.
        r_b_inscribed = r_b_min * math.cos(math.pi / 64.0)
        if not same_bore and r_a_max > r_b_inscribed - 0.01:
            cone_r_bot = r_a_max + 0.05
            cone_r_top = max(0.2, r_b_inscribed - 0.02)
            transition_height = max(0.0, (cone_r_bot - cone_r_top) * 1.02)
        else:
            cone_r_bot = 0.0
            cone_r_top = 0.0
            transition_height = 0.0

        if flexible:
            # Square flat-sided relief waist strictly inscribed inside OD
            # (half_w <= r_out * 0.72) and wide enough to leave >= _FLEX_MIN_STRUT_WIDTH
            # struts outside the central transverse slot.
            max_bore_r = max(r_a_max, r_b_max)
            # Slot half-width encloses both bores so the diaphragm carries a clean
            # square central aperture (zero OH5 interior_free_edge on bridge roofs).
            # Prefer <= 4.80 mm (<= 9.60 mm flat OH4 bridge) whenever bores fit; use
            # 44° corbel shoulders on larger bores.
            if max_bore_r + 0.05 <= _FLEX_MAX_FLAT_BRIDGE / 2.0:
                slot_w_half = min(
                    _FLEX_MAX_FLAT_BRIDGE / 2.0,
                    max(max_bore_r + 0.25, min(4.50, 0.45 * r_out)),
                )
                slot_w_half = max(slot_w_half, max_bore_r + 0.05)
            else:
                slot_w_half = max_bore_r + 0.20
            slot_use_gable = (2.0 * slot_w_half) > _FLEX_MAX_FLAT_BRIDGE + 1e-6
            half_w_min = slot_w_half + _FLEX_MIN_STRUT_WIDTH
            half_w_max = r_out * 0.72
            if half_w_min > half_w_max + 1e-6:
                raise ValueError(
                    f"outer_diameter={od_f:.2f} mm is too small for flexible=True "
                    f"with bore radius {max_bore_r:.2f} mm (need waist half-width >= "
                    f"{half_w_min:.2f} mm <= {half_w_max:.2f} mm); increase outer_diameter"
                )
            waist_half_w = min(half_w_max, max(half_w_min, 0.68 * r_out))
            waist_depth = r_out - waist_half_w
            upper_bevel_h = waist_depth * _FLEX_UPPER_BEVEL_SLOPE
            slot_extra_h = (
                (slot_w_half - _FLEX_MAX_FLAT_BRIDGE / 2.0) * _FLEX_UPPER_BEVEL_SLOPE
                if slot_use_gable
                else 0.0
            )
            slot_h = _FLEX_SLOT_HEIGHT + slot_extra_h

            # 44° 4-sided pyramidal frustum transitioning from the internal square
            # [-slot_w_half, +slot_w_half]^2 above Tier 2 smoothly into bore_b.
            pyr_top_half = max(0.4, r_b_min / math.sqrt(2.0) - 0.05)
            pyr_h = max(0.0, (slot_w_half - pyr_top_half) * _FLEX_UPPER_BEVEL_SLOPE)

            min_waist_flat_h = (
                0.20 + slot_h + _FLEX_DIAPHRAGM_MIN + slot_h + _FLEX_UPPER_LAND_MIN
            )
            min_flex_zone = (
                2.0 * _MIN_AXIAL_LIGAMENT
                + _FLEX_LOWER_BEVEL_H
                + min_waist_flat_h
                + upper_bevel_h
            )
            min_len_flex = 2.0 * (min_end_to_screw + r_nut_c) + min_flex_zone
            if len_f < min_len_flex - 1e-9:
                raise ValueError(
                    f"length={len_f:.2f} mm is too short for flexible=True with "
                    f"dual M3 captive-nut hubs, 44° relief waist, and 2-tier flexure "
                    f"slots (need length >= {min_len_flex:.2f} mm)"
                )

            extra_len = len_f - min_len_flex
            # Split extra length cleanly between hub margins and diaphragm/slot spacing.
            z_screw_a = min(
                min_end_to_screw + 0.18 * extra_len,
                max(min_end_to_screw, len_f * 0.16),
            )
            z_screw_b = len_f - z_screw_a
            z_nut_a_top = z_screw_a + r_nut_c
            z_nut_b_bot = z_screw_b - r_nut_c

            flex_z_lo = z_nut_a_top + _MIN_AXIAL_LIGAMENT
            flex_z_hi = z_nut_b_bot - _MIN_AXIAL_LIGAMENT
            z_flat_lo = flex_z_lo + _FLEX_LOWER_BEVEL_H
            z_flat_hi = flex_z_hi - upper_bevel_h
            flat_span = z_flat_hi - z_flat_lo

            # Place Tier 1 & Tier 2 inside [z_flat_lo, z_flat_hi] with generous
            # diaphragm and upper land before the 44° outward bevel begins.
            avail_extra = flat_span - (
                0.20 + 2.0 * slot_h + _FLEX_DIAPHRAGM_MIN + _FLEX_UPPER_LAND_MIN
            )
            tier_gap = _FLEX_DIAPHRAGM_MIN + 0.45 * max(0.0, avail_extra)
            z_tier1_bot = z_flat_lo + 0.20 + 0.25 * max(0.0, avail_extra)
            z_tier2_bot = z_tier1_bot + slot_h + tier_gap
            z_pyr_bot = z_tier2_bot + slot_h + _FLEX_PYR_NECK_H
            z_pyr_top = z_pyr_bot + pyr_h
            if z_pyr_top > z_nut_b_bot - 0.4:
                raise ValueError(
                    f"bore transition above Tier 2 (Z_top={z_pyr_top:.2f} mm) "
                    f"encroaches on Hub B's captive nut pocket (Z={z_nut_b_bot:.2f} mm); "
                    f"increase length"
                )

            # Analytical Euler-Bernoulli bending compliance ratio (I_rigid / I_flex_min)
            # comparing the slotted waist strut section against the rigid circular hub.
            i_rigid = 0.25 * math.pi * (r_out ** 4 - max_bore_r ** 4)
            strut_t = waist_half_w - slot_w_half
            x_c = 0.5 * (slot_w_half + waist_half_w)
            i_slot_x = 2.0 * (strut_t * ((2.0 * waist_half_w) ** 3) / 12.0)
            i_slot_y = 2.0 * (
                (2.0 * waist_half_w) * (strut_t ** 3) / 12.0
                + (2.0 * waist_half_w) * strut_t * (x_c ** 2)
            )
            i_flex_min = min(i_slot_x, i_slot_y)
            compliance_ratio = i_rigid / max(i_flex_min, 1e-6)
        else:
            min_len_rigid = 2.0 * (min_end_to_screw + r_nut_c) + _MIN_AXIAL_LIGAMENT
            if len_f < min_len_rigid - 1e-9:
                raise ValueError(
                    f"length={len_f:.2f} mm is too short for dual M3 captive-nut "
                    f"clamping hubs (need length >= {min_len_rigid:.2f} mm)"
                )
            z_screw_a = max(
                min_end_to_screw,
                min(len_f * 0.25, z_mid - r_nut_c - 0.5 * _MIN_AXIAL_LIGAMENT),
            )
            z_screw_b = len_f - z_screw_a
            flex_z_lo = 0.0
            flex_z_hi = 0.0
            z_flat_lo = 0.0
            z_flat_hi = 0.0
            z_tier1_bot = 0.0
            z_tier2_bot = 0.0
            z_pyr_bot = 0.0
            z_pyr_top = 0.0
            pyr_top_half = 0.0
            slot_h = 0.0
            tier_gap = 0.0
            slot_w_half = 0.0
            slot_use_gable = False
            waist_half_w = r_out
            waist_depth = 0.0
            compliance_ratio = 1.0

        # Rigid stepped-bore 45° internal cone starts at z_mid (flexible couplers
        # transition seamlessly via the 44° pyramidal frustum above Tier 2).
        bore_step_z = z_mid
        if not flexible and transition_height > 1e-6:
            if (bore_step_z + transition_height) > (z_screw_b - r_m3_hole - 0.4):
                raise ValueError(
                    f"bore_a_mm={bore_a_f:.2f} -> bore_b_mm={bore_b_f:.2f} requires a "
                    f"{transition_height:.2f} mm internal 45° transition cone that encroaches "
                    f"on Hub B's set screw (Z={z_screw_b:.2f} mm); increase length"
                )
            z_nut_b_bot_rigid = z_screw_b - r_nut_c
            r_cone_at_nut_b = max(
                r_b_min,
                r_a_max - max(0.0, z_nut_b_bot_rigid - bore_step_z),
            )
            nut_b_cone_web = y_nut_b_in - r_cone_at_nut_b
            if nut_b_cone_web < _MIN_NUT_INNER_WALL - 1e-9:
                raise ValueError(
                    f"bore_a_mm={bore_a_f:.2f} -> bore_b_mm={bore_b_f:.2f} internal 45° "
                    f"transition cone leaves only {nut_b_cone_web:.2f} mm radial web to "
                    f"Hub B's captive nut pocket at Z={z_nut_b_bot_rigid:.2f} mm "
                    f"(need >= {_MIN_NUT_INNER_WALL:.2f} mm); increase length"
                )

        min_end_wall = min(wall_a_out, wall_b_out, r_out - r_a_max, r_out - r_b_max)
        end_chamfer = min(0.4, round(max(0.2, 0.25 * min_end_wall) / 0.2) * 0.2)

        self.bore_a_mm: float = bore_a_f
        self.bore_b_mm: float = bore_b_f
        self.bore_a_shape: Literal["round", "d_shaft", "hex"] = bore_a_shape
        self.bore_b_shape: Literal["round", "d_shaft", "hex"] = bore_b_shape
        self.outer_diameter: float = od_f
        self.length: float = len_f
        self.flexible: bool = flexible
        # Snapshot resolved profile so derived parameters and lazy geometry stay locked.
        self._profile: ToleranceProfile = prof

        # Derived kernel-free attributes for inspection and verification.
        self.bore_clearance: float = bore_clr
        self.outer_radius: float = r_out
        self.z_mid: float = z_mid
        self.bore_step_z: float = bore_step_z
        self.z_screw_a: float = z_screw_a
        self.z_screw_b: float = z_screw_b
        self.nut_pocket_thickness: float = nut_t
        self.nut_pocket_inscribed_radius: float = r_nut_in
        self.nut_pocket_circum_radius: float = r_nut_c
        self.y_nut_a_in: float = y_nut_a_in
        self.y_nut_a_out: float = y_nut_a_out
        self.y_nut_b_in: float = y_nut_b_in
        self.y_nut_b_out: float = y_nut_b_out
        self.nut_wall_a_inner: float = wall_a_in
        self.nut_wall_a_outer: float = wall_a_out
        self.nut_wall_b_inner: float = wall_b_in
        self.nut_wall_b_outer: float = wall_b_out
        self.m3_hole_radius: float = r_m3_hole
        self.transition_height: float = transition_height
        self.end_chamfer: float = end_chamfer

        self.flex_z_lo: float = flex_z_lo
        self.flex_z_hi: float = flex_z_hi
        self.flex_flat_z_lo: float = z_flat_lo
        self.flex_flat_z_hi: float = z_flat_hi
        self.flex_tier1_z_bot: float = z_tier1_bot
        self.flex_tier2_z_bot: float = z_tier2_bot
        self.flex_slot_height: float = slot_h
        self.flex_tier_gap: float = tier_gap
        self.flex_window_half_width: float = slot_w_half
        self.waist_half_width: float = waist_half_w
        self.waist_depth: float = waist_depth
        self.flex_compliance_ratio: float = compliance_ratio

        self._flex_pyr_z_bot: float = z_pyr_bot
        self._flex_pyr_z_top: float = z_pyr_top
        self._flex_pyr_top_half: float = pyr_top_half
        self._slot_use_gable: bool = slot_use_gable
        self._r_a_max: float = r_a_max
        self._r_b_min: float = r_b_min
        self._cone_r_bot: float = cone_r_bot
        self._cone_r_top: float = cone_r_top
        self._solid: Solid | None = None

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`ToleranceProfile` snapshot for this coupler instance."""
        return self._profile

    @property
    def solid(self) -> Solid:
        """Lazy-built cached backend-neutral :class:`Solid` (``solid_count == 1``)."""
        if self._solid is None:
            self._solid = self._build()
        return self._solid

    def _make_bore_cutter(
        self,
        nominal_mm: float,
        shape: str,
        z_lo: float,
        z_hi: float,
    ) -> Solid:
        """Build one axial shaft-bore cutter spanning ``[z_lo, z_hi]`` using ``Bore``."""
        from vibe_cading.mechanical.gears.base import Gear
        from vibe_cading.mechanical.gears.bore import Bore, DBore, HexBore, RoundBore

        clr = self.bore_clearance
        spec: Bore
        if shape == "round":
            spec = RoundBore(diameter=nominal_mm + 2.0 * clr)
        elif shape == "d_shaft":
            flat_y = _d_shaft_nominal_flat_offset(nominal_mm) + clr
            spec = DBore(diameter=nominal_mm + 2.0 * clr, flat_offset=flat_y)
        else:
            spec = HexBore(across_flats=nominal_mm + 2.0 * clr)

        height = z_hi - z_lo
        cutter = Gear.bore_cutter(spec, face_width=height, overcut=0.0)
        if shape == "hex":
            # HexBore places flats on ±X; rotate 30° so a flat faces +Y toward the set screw.
            cutter = cutter.rotate("Z", 30.0)
        if abs(z_lo) > 1e-9:
            cutter = cutter.translate((0.0, 0.0, z_lo))
        return cutter

    def _build_body_blank(self) -> Solid:
        """Build the outer revolved coupler blank with chamfered top and bottom rims."""
        bd = require_build123d("ShaftCoupler")
        from vibe_cading.geometry import Solid

        r = self.outer_radius
        c = self.end_chamfer
        L = self.length

        pts: list[tuple[float, float]] = [
            (0.0, 0.0),
            (r - c, 0.0),
            (r, c),
            (r, L - c),
            (r - c, L),
            (0.0, L),
        ]
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts, align=None)
            bd.revolve(axis=bd.Axis.Z, revolution_arc=360.0)

        return Solid.from_native(bp)

    def _build_square_waist_cutter(self) -> Solid:
        """Build 4 planar 44°-beveled side cutters forming the flat-sided square relief waist.

        Each side removes material outside ``±waist_half_width`` across
        ``Z ∈ [flex_z_lo, flex_z_hi]`` with an upward-facing lower bevel
        (``0°`` overhang), flat vertical sides (enabling straight-chord ``OH4``
        bridge slots), and a 43.9° planar upper flare back to ``outer_radius``.
        """
        bd = require_build123d("ShaftCoupler")
        from vibe_cading.geometry import Solid

        r_out = self.outer_radius
        hw = self.waist_half_width
        over = 2.0
        span = 2.0 * (r_out + over)

        # Plane.XZ has local X = +X, local Y = +Z, normal = -Y.
        # One +X side cutter removes X in [hw, r_out + over] with lower bevel
        # flex_z_lo -> flex_flat_z_lo and 43.9° upper bevel flex_flat_z_hi -> flex_z_hi.
        z0 = self.flex_z_lo
        z1 = self.flex_flat_z_lo
        z2 = self.flex_flat_z_hi
        z3 = self.flex_z_hi
        # Extend the 43.9° upper slope outward cleanly past r_out to avoid chordal slivers.
        z3_ext = z3 + over * _FLEX_UPPER_BEVEL_SLOPE
        z0_ext = z0 - over * (_FLEX_LOWER_BEVEL_H / max(self.waist_depth, 1e-6))

        pts = [
            (r_out + over, z0_ext),
            (r_out, z0),
            (hw, z1),
            (hw, z2),
            (r_out, z3),
            (r_out + over, z3_ext),
        ]
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts, align=None)
            bd.extrude(amount=span / 2.0, both=True)
        side = Solid.from_native(bp)

        return (
            side
            .union(side.rotate("Z", 90.0))
            .union(side.rotate("Z", 180.0))
            .union(side.rotate("Z", 270.0))
        )

    def _build_nut_trap_cutter(
        self,
        *,
        z_screw: float,
        y_nut_in: float,
        open_to_top: bool,
    ) -> Solid:
        """Build one axial-entry M3 captive-nut pocket cutter on ``+Y``.

        Composes :class:`~vibe_cading.mechanical.holes.CaptiveNutPocket` rotated
        so its axis lies along ``+Y`` and its opposing hex flats lie vertically
        at ``X = ±nut_pocket_inscribed_radius`` (anti-rotation).
        """
        bd = require_build123d("ShaftCoupler")
        from vibe_cading.geometry import Solid
        from vibe_cading.mechanical.holes import CaptiveNutPocket

        prof = self.tolerance
        r_in = self.nut_pocket_inscribed_radius
        r_c = self.nut_pocket_circum_radius
        nut_t = self.nut_pocket_thickness
        slot_w = 2.0 * r_in

        hex_pocket = (
            CaptiveNutPocket(
                width_across_flats=_M3_NUT_WAF,
                thickness=nut_t,
                profile=prof,
            )
            .to_cutter(profile=prof)
            .rotate("Z", 90.0)
            .rotate("X", 90.0)
            .translate((0.0, y_nut_in, z_screw))
        )

        align_min = (bd.Align.CENTER, bd.Align.MIN, bd.Align.MIN)
        overcut = 1.0
        if open_to_top:
            z_lo = z_screw
            z_hi = self.length + overcut
        else:
            # Flat bridged ceiling at z_screw + r_c eliminates the 60° upper hex
            # overhang while keeping the vertical anti-rotation flats intact.
            z_lo = -overcut
            z_hi = z_screw + r_c

        channel = Solid.from_native(
            bd.Pos(0.0, y_nut_in, z_lo)
            * bd.Box(slot_w, nut_t, z_hi - z_lo, align=align_min)
        )
        return hex_pocket.union(channel)

    def _build_radial_screw_cutter(self, z_screw: float) -> Solid:
        """Build one radial M3 set-screw clearance cutter entering from ``+Y``.

        Uses :class:`~vibe_cading.mechanical.holes.ClearanceHole` bounded on
        the non-waste side at ``Y = 0`` (strictly inside the shaft bore void so
        it never breaks into the opposite ``-Y`` wall) and overcut by ``+1.0 mm``
        past the ``+Y`` outer surface.
        """
        from vibe_cading.mechanical.holes import ClearanceHole

        prof = self.tolerance
        hole = ClearanceHole(
            diameter=_M3_CLEARANCE_DIA,
            depth=self.outer_radius + 1.0,
            profile=prof,
        )
        return hole.solid.rotate("X", 90.0).translate((0.0, 0.0, z_screw))

    def _build_flex_slot_cutter(
        self,
        *,
        z_bot: float,
        along_x: bool,
    ) -> Solid:
        """Build one transverse flexure bridge-slit cutter through the square waist.

        ``along_x=False`` cuts through ``±Y`` (leaving paired bending struts at ``±X``);
        ``along_x=True`` cuts through ``±X`` (leaving paired bending struts at ``±Y``).
        """
        bd = require_build123d("ShaftCoupler")
        from vibe_cading.geometry import Solid

        wh = self.flex_window_half_width
        span = 2.0 * (self.outer_radius + 2.0)

        if self._slot_use_gable:
            # Large bores where 2*wh > 9.6 mm: cap flat span at 9.6 mm with 44° shoulders.
            half_flat = _FLEX_MAX_FLAT_BRIDGE / 2.0
            z_sh = z_bot + _FLEX_SLOT_HEIGHT
            z_top = z_bot + self.flex_slot_height
            pts = [
                (-wh, z_bot),
                (wh, z_bot),
                (wh, z_sh),
                (half_flat, z_top),
                (-half_flat, z_top),
                (-wh, z_sh),
            ]
        else:
            z_top = z_bot + self.flex_slot_height
            pts = [
                (-wh, z_bot),
                (wh, z_bot),
                (wh, z_top),
                (-wh, z_top),
            ]

        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts, align=None)
            bd.extrude(amount=span / 2.0, both=True)

        cutter = Solid.from_native(bp)
        if along_x:
            cutter = cutter.rotate("Z", 90.0)
        return cutter

    def _build_flex_bore_core_cutter(self) -> Solid:
        """Build the central square diaphragm void + 44° pyramidal transition into ``bore_b``.

        Eliminates ``OH5`` / ``interior_free_edge`` bridge failures above the
        transverse flexure slots by keeping the diaphragm aperture strictly square
        (matching the slot width so both bridge ceilings are pure straight-strand
        rectangles) and lofting smoothly at 43.9° into ``bore_b`` above Tier 2.
        """
        bd = require_build123d("ShaftCoupler")
        from vibe_cading.geometry import Solid

        wh = self.flex_window_half_width
        z_bot = self.flex_tier1_z_bot
        z_neck = self._flex_pyr_z_bot
        z_top = self._flex_pyr_z_top
        top_h = self._flex_pyr_top_half

        align_z_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        sq_core = Solid.from_native(
            bd.Pos(0.0, 0.0, z_bot)
            * bd.Box(2.0 * wh, 2.0 * wh, z_neck - z_bot, align=align_z_min)
        )
        if z_top > z_neck + 1e-6:
            with bd.BuildPart() as bp_pyr:
                with bd.BuildSketch(bd.Plane.XY.offset(z_neck)):
                    bd.Rectangle(2.0 * wh, 2.0 * wh)
                with bd.BuildSketch(bd.Plane.XY.offset(z_top)):
                    bd.Rectangle(2.0 * top_h, 2.0 * top_h)
                bd.loft(ruled=True)
            sq_core = sq_core.union(Solid.from_native(bp_pyr))
        return sq_core

    def _build(self) -> Solid:
        """Build the monolithic shaft coupler natively in ``build123d``."""
        bd = require_build123d("ShaftCoupler")
        from vibe_cading.geometry import Solid

        body = self._build_body_blank()
        overcut = 1.0

        # Carve the 44°-beveled square relief waist before cutting bores & flexure slots.
        if self.flexible:
            body = body.cut(self._build_square_waist_cutter())

        # Cut shaft bores (avoiding coincident faces at internal steps).
        if self.flexible:
            # Lower bore_a enters the square diaphragm void cleanly from below;
            # upper bore_b intersects the 44° pyramidal frustum smoothly above Tier 2.
            bore_a = self._make_bore_cutter(
                self.bore_a_mm,
                self.bore_a_shape,
                -overcut,
                self.flex_tier1_z_bot + 0.5,
            )
            bore_b = self._make_bore_cutter(
                self.bore_b_mm,
                self.bore_b_shape,
                self._flex_pyr_z_bot,
                self.length + overcut,
            )
            flex_core = self._build_flex_bore_core_cutter()
            body = body.cut(bore_a).cut(flex_core).cut(bore_b)
        elif (
            self.bore_a_shape == self.bore_b_shape
            and math.isclose(self.bore_a_mm, self.bore_b_mm, abs_tol=1e-9)
        ):
            bore_all = self._make_bore_cutter(
                self.bore_a_mm, self.bore_a_shape, -overcut, self.length + overcut
            )
            body = body.cut(bore_all)
        else:
            step_z = self.bore_step_z
            if self.transition_height <= 1e-6:
                # Bore B encloses Bore A: extend Bore A into B's void for clean booleans.
                bore_a = self._make_bore_cutter(
                    self.bore_a_mm, self.bore_a_shape, -overcut, step_z + 0.5
                )
                bore_b = self._make_bore_cutter(
                    self.bore_b_mm, self.bore_b_shape, step_z, self.length + overcut
                )
                body = body.cut(bore_a).cut(bore_b)
            else:
                # Bore A is not strictly enclosed inside Bore B's 64-gon inscribed
                # circle: add an internal ~44.4° cone above step_z so zero OH5
                # horizontal ceiling slivers form.
                bore_a = self._make_bore_cutter(
                    self.bore_a_mm, self.bore_a_shape, -overcut, step_z
                )
                bore_b = self._make_bore_cutter(
                    self.bore_b_mm, self.bore_b_shape, step_z - 0.5, self.length + overcut
                )
                align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
                cone_over = 0.05
                cone = Solid.from_native(
                    bd.Pos(0.0, 0.0, step_z - cone_over)
                    * bd.Cone(
                        bottom_radius=self._cone_r_bot,
                        top_radius=self._cone_r_top,
                        height=self.transition_height + cone_over,
                        align=align_min,
                    )
                )
                body = body.cut(bore_a).cut(bore_b).cut(cone)

        # Cut captive M3 hex-nut traps & radial M3 set-screw clearance holes on both hubs.
        nut_a = self._build_nut_trap_cutter(
            z_screw=self.z_screw_a, y_nut_in=self.y_nut_a_in, open_to_top=False
        )
        nut_b = self._build_nut_trap_cutter(
            z_screw=self.z_screw_b, y_nut_in=self.y_nut_b_in, open_to_top=True
        )
        screw_a = self._build_radial_screw_cutter(self.z_screw_a)
        screw_b = self._build_radial_screw_cutter(self.z_screw_b)
        body = body.cut(nut_a).cut(nut_b).cut(screw_a).cut(screw_b)

        # Cut 90°-alternating straight-bridge transverse flexure slots through the waist.
        if self.flexible:
            slot_1 = self._build_flex_slot_cutter(
                z_bot=self.flex_tier1_z_bot, along_x=False
            )
            slot_2 = self._build_flex_slot_cutter(
                z_bot=self.flex_tier2_z_bot, along_x=True
            )
            body = body.cut(slot_1).cut(slot_2)

        assert body.solid_count == 1, (
            f"ShaftCoupler expected 1 solid, got {body.solid_count}"
        )
        return body

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show rigid (left) and flexible (right) shaft couplers side-by-side."""
        if kwargs:
            coupler = cls(**kwargs)
            return [(coupler.solid, "ShaftCoupler", "steelblue")]
        rigid = cls(flexible=False)
        flex = cls(flexible=True)
        offset = rigid.outer_diameter * 0.85
        return [
            (rigid.solid.translate((-offset, 0.0, 0.0)), "Rigid ShaftCoupler", "steelblue"),
            (flex.solid.translate((offset, 0.0, 0.0)), "Flexible ShaftCoupler", "coral"),
        ]


__all__ = ["ShaftCoupler"]
