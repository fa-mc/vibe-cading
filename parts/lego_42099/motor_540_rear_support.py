# SPDX-License-Identifier: Apache-2.0

"""Parametric 540/550 RC motor rear support bracket for LEGO Technic 42099.

Architecture & Datums
---------------------
- **Installed Local Coordinate Frame (``.solid``):** Z-up mm, anchored at the
  motor shaft centerline ``(0, 0, 0)`` in the ``Y = 0.0`` midplane of the main
  1-stud bracket (42099 chassis world pose: ``X = +4.26, Y = -97.31, Z = +44.0``).
  The motor shaft axis runs along ``Y`` (``+Y`` into the open rear 5-stud
  chassis bay, ``-Y`` toward the front motor mount).
- **Main 7-Stud Bracket (``Y ∈ [-3.9, +3.9]``, ``7.8 mm`` = ``BEAM_THICKNESS``):**
  - Width: ``X ∈ [-27.9, +27.9]`` (``7 * STUD_PITCH - BLOCK_PLAY = 55.8 mm``),
    leaving ``0.1 mm`` per side to ``p0280`` (``X <= -28.0``) and ``p0311``
    (``X >= +28.0``).
  - Saddle height: ``Z ∈ [-20.0, +12.0]`` (sits flush on ``p0262`` floor frame
    at ``Z = -20.0``; top flush with ``p0280/p0311`` at ``Z = +12.0``).
  - Outer drop-legs: ``|X| ∈ [20.1, 27.9]`` (``7.8 mm`` wide each, clearing
    ``p0262`` outer walls at ``|X| = 20.0`` by ``0.1 mm``), extending down to
    ``Z = -28.0``, strictly ``Y ∈ [-3.9, +3.9]``.
- **True Top-Entry U-Cradle:** 180 deg semicircular bottom arc (``Z <= 0``)
  with radius ``motor_diameter / 2 + profile.free.radial`` (``R = 18.15 mm``,
  ``Ø36.30 mm`` under ``bambu_p1s__petg``) plus straight vertical tangent walls
  at ``|X| = R_bore`` from ``Z = 0`` up to ``Z = +12.0``, allowing straight
  top-drop or axial-slide motor placement into the bracket without removing
  the side frames ``p0280/p0311``.
- **Flared ``+Y`` Inner Bay & Captive Zip-Tie Retention:** stays strictly inside
  ``|X| <= 19.6 mm`` (clearing ``p0273/p0305`` at ``|X| = 20.0 mm`` even with a
  ``1.2–1.3 mm`` zip tie hugging the motor sides), ``Z >= -20.0 mm``, and
  ``Y <= +11.9 mm``.
  - ``Y ∈ [+3.9, +8.1]`` (``zip_tie_width = 4.2 mm``): zip-tie groove band
    behind all 6 pin hole counterbores (``Y <= +3.1``). Symmetric lower-bay
    inner cradle wedges and captive outer corner posts form ``2.26 mm``-wide
    captive diagonal anchor tunnels near ``(±15.7, -15.7)`` plus a
    ``4.2 × 2.0 mm`` 6-o'clock under-pass (``Z ∈ [-20.0, -18.0]``) so a single
    ``3.6 mm`` zip tie loops over the motor top, hugs the sides inside
    ``|X| <= 19.6 mm``, threads through both captive tunnels and under the
    motor, and cinches it firmly down against jump/impact lift.
  - ``Y ∈ [+8.1, +10.9]``: self-supporting 45 deg rear retention lip (45 deg
    side/bottom ramps + 45 deg gable tunnel roofs + ``0.80 mm`` 4-layer solid
    rim; total axial length ``14.8 mm``, ``1.0 mm`` inside ``Y = +11.9 mm``).
- **6 LEGO Technic Pin Holes (all in ``Y = 0.0`` midplane):**
  1. ``side_left_top``: nominal ``(-28.0, 0.0, +8.0)``, blind ``7.9 mm`` from
     ``X = -27.9`` to ``X = -20.0`` (``counterbore_ends="entry"``).
  2. ``side_right_top``: nominal ``(+28.0, 0.0, +8.0)``, blind ``7.9 mm`` from
     ``X = +27.9`` to ``X = +20.0`` (``counterbore_ends="entry"``).
  3. ``side_left_bottom``: nominal ``(-28.0, 0.0, -24.0)``, through ``7.8 mm``
     drop-leg (``counterbore_ends="both"``).
  4. ``side_right_bottom``: nominal ``(+28.0, 0.0, -24.0)``, through ``7.8 mm``
     drop-leg (``counterbore_ends="both"``).
  5. ``floor_left``: ``(-16.0, 0.0, -20.0)``, blind ``floor_pin_depth``
     (default ``4.5 mm``, ``counterbore_ends="entry"`` for LEGO ``32002`` 3/4
     pins; pass ``0.0`` to omit both floor holes).
  6. ``floor_right``: ``(+16.0, 0.0, -20.0)``, blind ``floor_pin_depth``.
- **Print Orientation (``.print_solid()``):** rotated ``+90 deg`` around ``X``
  and shifted ``+3.9 mm`` in ``Z`` (``(x, y, z) -> (x, -z, y + 3.9)``) so the
  flat ``Y = -3.9`` face sits on ``Z_print = 0.0`` with a ``0.4 mm`` 45 deg B1
  elephant's-foot chamfer and ``+Y`` builds upward along ``+Z_print``. The
  primary downward/lateral U-cradle, wing, and drop-leg loads run in continuous
  XY filament loops, while the flared ``+Y`` lower-corner zip-tie anchor wedges
  cantilever along ``+Z_print`` and carry zip-tie uplift via interlayer
  Z-bending at ``Z_print = 7.8`` (braced into a closed portal frame at
  ``Y ∈ [+9.23, +10.9]`` by the 45 deg gable roof tying each wedge to its outer
  corner post), printing 100% support-free.

Primary-Source & Envelope Provenance
------------------------------------
- **LEGO Technic grid & pin interface:** ``STUD_PITCH = 8.0 mm``,
  ``BEAM_THICKNESS = 7.8 mm``, ``BLOCK_PLAY = 0.2 mm``,
  ``PIN_HOLE_DIAMETER = 4.8 mm``, and ``Ø6.2 × 1.0 mm`` pin counterbores come
  from :mod:`vibe_cading.lego.constants` and :class:`TechnicPinHole` (Cailliau
  / LEGO Technic nominal standard).
- **540/550 motor can OD:** ``MOTOR_540_DIAMETER = 36.0 mm`` is the
  user-specified nominal 540/550 RC motor can envelope (bare Mabuchi RS-540
  cans measure ~35.8 mm and flux-ring / aftermarket 540/550 cans ~36.0 mm;
  the ``free``-fit cradle bore ``Ø36.30–36.40 mm`` clears both cleanly).
- **42099 chassis keep-out envelope (external reference, not in-repo):** the
  neighboring chassis planes (``p0280`` ``X <= -28.0``, ``p0311`` ``X >= +28.0``,
  ``p0262`` ``|X| <= 20.0, Z <= -20.0``, ``p0274/p0308`` ``Y <= -4.39``,
  ``p0273/p0305`` ``Y >= +4.41, |X| >= 20.0``, bay rear limit ``Y <= +11.9``)
  and world pose ``(+4.26, -97.31, +44.0)`` come from the user-supplied 42099
  design specification derived from an external 42099 reference CAD assembly
  not checked into this repository. Because no 42099 STEP model lives in-repo,
  the unit test keep-out boxes verify conformance to this declared envelope
  contract; physical test-fit against the actual 42099 chassis is still
  required before final installation.

Documented Accepted DfAM / Structural Deviations
------------------------------------------------
- **OH3 horizontal circular Technic pin holes (C1):** all 6 (or 4) LEGO Technic
  pin holes lie in the ``Y = 0.0`` (``Z_print = 3.9 mm``) midplane and remain
  authentic round bores (no teardrop) for full 360 deg LEGO pin engagement.
- **Standard LEGO ``7.8 mm`` beam counterbore rims & B1 chamfer (C3 / SC4):**
  standard ``Ø6.2 mm`` Technic pin counterbores in a ``7.8 mm`` beam leave an
  ``0.80 mm`` solid rim on the rear ``Y = +3.9`` face (``(7.8 - 6.2) / 2``).
  On the front ``Y = -3.9`` bed face, the ``0.40 mm`` 45 deg B1 elephant's-foot
  chamfer reduces the rim to a ``0.40 mm`` flat land (``0.52 mm`` minimum C3
  floor thickness at ``Z_print = 0.80``; reverts to ``0.80 mm`` when
  ``bed_chamfer=0.0``). Additionally, the ``R = 0.6 mm`` exterior corner
  fillets graze the outermost ``0.12 mm`` rim of the ``Ø6.2 mm`` side-pin
  counterbores (``0.65–0.67 mm`` C3 wall minimum), and ``SC4`` flags both the
  ``Ø36.3 mm`` motor cradle bore and standard ``7.8 mm`` LEGO counterbores
  under its generic fastener ``1.5 * D`` edge-distance rule. The isolated
  flared ``+Y`` bay (``Z_print ∈ [7.8, 14.8]``) passes C1–C5 with zero
  violations.
- **Cantilevered zip-tie anchor wedges & ``r = 0`` groove roots (ST1 / ST2 /
  ST12 / SC2):** the two lower-corner anchor wedges protrude along ``+Z_print``
  from ``Z_print = 7.8`` (``Y = +3.9``), so a zip tie with leg tension ``T``
  turning 90 deg from vertical to horizontal at ``Y_mid = +6.0`` (moment arm
  ``L = 2.1 mm``) exerts a radial resultant ``R = sqrt(2) * T`` directed inward
  along 45 deg (aligned with the wedge's weak principal axis ``Z_min``),
  putting bending tension across print layers (``sigma_z``) while carrying
  total vertical uplift ``F = 2 * T = sqrt(2) * R``. Keeping ``r = 0`` at the
  ``Z_print = 7.8`` groove root is accepted because an ``r/t >= 0.25`` root
  fillet (``>= 0.75 mm``) would narrow the ``4.2 mm`` channel below ``3.6 mm``
  and bind standard ``3.6 mm`` zip ties (the internal ``Z_print = 13.13`` 45 deg
  tunnel gable apex is likewise unfilleted). Empirically measured via B-Rep
  cross-section at ``Z_print = 7.84``, each standalone inner wedge has area
  ``34.2–34.7 mm²`` and governing weak-axis principal modulus
  ``Z_min = 13.97 mm³`` (``petg``) / ``14.41 mm³`` (``fdm_standard``,
  ``bambu_p1s__petg``). Conservatively treating each wedge as an unbraced
  cantilever (ignoring additional portal-frame bracing from the fused rear-lip
  roof tying each wedge to its outer corner post at ``Y ∈ [+9.23, +10.9]``)
  with generic FDM ``sigma_z = 15 MPa``, ``SF = 3.0``, and notch factor
  ``K_t = 2.5``:
  - allowable radial resultant ``R_allow = 13.3 N`` (``petg``) / ``13.7 N``
    (``bambu_p1s__petg``),
  - allowable zip-tie leg tension (preload + dynamic) ``T_allow = R_allow / sqrt(2)``
    = ``9.4 N`` (``petg``) / ``9.7 N`` (``bambu_p1s__petg``) (``23.5–24.3 N``
    at ``SF = 3.0`` before ``K_t``; ``~71–73 N`` nominal at ``sigma_z = 15 MPa``),
  - allowable total vertical uplift ``F_allow = 2 * T_allow`` = ``18.8 N``
    (``petg``) / ``19.4 N`` (``bambu_p1s__petg``) (``~21 G`` on the ``~0.9 N``
    rear-bracket share of a ``170 g`` 540 motor; ``47.0–48.5 N`` total at
    ``SF = 3.0`` before ``K_t``).
  Because hand-cranking a zip tie with pliers can exceed the standalone
  notched ``~9.4 N`` tension floor, ``post_processing`` explicitly limits
  installation preload to finger-snug (``<= 5 N``, no pliers), preserving
  ``>= 4.4 N`` per leg (``>= 8.8 N`` total dynamic uplift reserve, ``~10 G`` on
  the ``0.9 N`` rear-bracket share) even under the unbraced standalone notched
  model.
- **Drop-leg inner step (``(±20.1, -20.0)``, SC2) & open-slit ``SC1``:** the
  step stays crisp square to preserve ``0.1 mm`` clearance to the ``p0262``
  floor frame at ``|X| <= 20.0, Z <= -20.0`` without thinning the adjacent
  ``0.90 mm`` side-pin / ``1.00 mm`` floor-pin counterbore rims. With standard
  2L Technic pins (``16 mm``, spanning ``|X| = 20.0..36.0``), each drop-leg is
  loaded in **single shear** at the ``p0280/p0311`` seam (``|X| = 28.0``; an
  optional 3L pin ``6558`` can pass through the ``counterbore_ends="both"``
  drop-leg hole into ``p0262`` if a mating hole exists at ``Z = -24.0``). At a
  ``4.0 mm`` moment arm (``Z = -24.0`` to ``-20.0``), the ``7.8 × 7.8 mm``
  drop-leg (``S = 79.1 mm³``) runs continuous XY filament loops
  (``sigma_xy = 45 MPa``), giving ``~119 N`` allowable lateral load per leg
  even at ``SF = 3.0`` and ``K_t = 2.5`` (well above a LEGO 2L ABS pin's
  shear/retention limit). ``SC1`` along ``X`` also reports open-slit U-cradle
  sections and zero-ligament tangents at the circular pin-bore walls.
"""

from __future__ import annotations

import hashlib
import math
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import (
    BBoxSelector,
    CylinderSelector,
    DesignAssumptions,
    FeatureConstraint,
    FeatureIntent,
    GeometryRef,
    LayerHeightRange,
    LoadCase,
    ManufacturingIntent,
    MaterialExclusion,
    MaterialIntent,
    MaterialRecommendation,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    PostProcessingStep,
    PrinterGates,
    Provenance,
    Selector,
    ServiceEnvironment,
    SlicingHints,
    StructuralIntent,
    SupportHint,
    ToleranceContract,
    WholePartSelector,
    synthesize_intent,
)
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import (
    BEAM_THICKNESS,
    BLOCK_PLAY,
    PIN_HOLE_DIAMETER,
    STUD_PITCH,
)
from vibe_cading.lego.cutters.technic_pin_hole import (
    TECHNIC_PIN_CB_DIAMETER,
    TechnicPinHole,
)
from vibe_cading.print_settings import (
    ProfileSpec,
    ToleranceProfile,
    resolve_profile,
)
from vibe_cading.protocols import AssemblyPiece

# Nominal 540/550 brushed RC motor can outer diameter (mm; industry standard 36.0 mm)
MOTOR_540_DIAMETER: float = 36.0
MOTOR_540_LENGTH: float = 53.0

# Canonical LEGO Technic 42099 envelope constants (mm, installed local frame)
BRACKET_WIDTH: float = 7.0 * STUD_PITCH - BLOCK_PLAY           # 55.8 mm (X in [-27.9, +27.9])
HALF_WIDTH: float = BRACKET_WIDTH / 2.0                        # 27.9 mm
MAIN_THICKNESS: float = BEAM_THICKNESS                         # 7.8 mm (Y in [-3.9, +3.9])
HALF_THICKNESS: float = MAIN_THICKNESS / 2.0                   # 3.9 mm
SADDLE_TOP_Z: float = 1.5 * STUD_PITCH                         # +12.0 mm (flush w/ p0280/p0311)
SADDLE_FLOOR_Z: float = -2.5 * STUD_PITCH                      # -20.0 mm (flush on p0262 floor)
DROP_LEG_BOTTOM_Z: float = -3.5 * STUD_PITCH                   # -28.0 mm (4 mm below -24 pin)
DROP_LEG_INNER_X: float = 2.5 * STUD_PITCH + BLOCK_PLAY / 2.0  # 20.1 mm (clears p0262 at ±20.0)
BAY_HALF_WIDTH: float = 19.6                                   # Strict |X| <= 19.6 in +Y bay
BAY_MAX_Y: float = 1.5 * STUD_PITCH - BLOCK_PLAY / 2.0         # +11.9 mm (+Y open bay limit)

# Pin-hole grid positions in Y = 0.0 midplane (mm)
SIDE_TOP_PIN_Z: float = STUD_PITCH                             # +8.0 mm
SIDE_BOTTOM_PIN_Z: float = -3.0 * STUD_PITCH                   # -24.0 mm
SIDE_TOP_PIN_STOP_X: float = 2.5 * STUD_PITCH                  # 20.0 mm (8.0 mm from ±28.0 grid)
SIDE_TOP_PIN_DEPTH: float = HALF_WIDTH - SIDE_TOP_PIN_STOP_X   # 7.9 mm from ±27.9 face
FLOOR_PIN_X: float = 2.0 * STUD_PITCH                          # ±16.0 mm
DEFAULT_FLOOR_PIN_DEPTH: float = 4.5                           # LEGO 32002 3/4 pin (4 mm end)

# Flared +Y bay & zip-tie retention geometry defaults (mm)
DEFAULT_ZIP_TIE_WIDTH: float = 4.2                             # Fits 3.6 mm zip tie (Y = +3.9..+8.1)
DEFAULT_ZIP_TIE_DEPTH: float = 2.0                             # Fits 1.2-1.3 mm thick zip tie
DEFAULT_BED_CHAMFER: float = 0.4                               # 45-deg B1 relief on Y = -3.9
_FLARE_TOP_Z: float = -9.0                                     # Upper horn cutoff of +Y bay
_FLARE_INNER_X: float = 8.5                                    # Inner 6-o'clock under-pass cutoff
_OUTER_POST_DIAG_C: float = 33.0                               # |X| - Z = 33.0 (post inner 45-deg face)
_TUNNEL_MIN_CLEAR: float = 2.26                                # Diagonal captive tunnel width (mm)
_LIP_RIM_THICK: float = 0.80                                   # 4-layer solid rear lip rim (C3-clean)
_OUTER_CORNER_R: float = 0.6                                   # Outer XZ corner fillet (clears CB rims)
_MOUTH_LEAD_R: float = 0.8                                     # Top-entry U-cradle mouth lead-in fillet
_WASTE_OVERCUT: float = 1.0                                    # Cutter overcut strictly into open air
_UNION_OVERLAP: float = 0.5                                    # Positive overlap into main bracket
_VALID_PIN_FITS: tuple[str, ...] = ("free", "slip", "press")

_MIN_FLOOR_WALL: float = 1.50                                  # Min 6-o'clock solid floor wall (mm)
_MIN_SIDE_PIN_WALL: float = 1.50                               # Min side_top blind-end to bore wall (mm)
_MIN_FLOOR_PIN_WALL: float = 1.80                              # Min floor_pin blind-end to bore wall (mm)
_MIN_WEDGE_WALL: float = 1.35                                  # Min flared lower-cradle wedge wall (mm)

_PETG_COOLING_NOTE: str = (
    "Dry PETG filament; use inner_outer wall order with precise_wall enabled and "
    "forbid scarf seams (dfam-fdm:SI1,SI2) for crisp LEGO Technic pin holes and "
    "captive zip-tie tunnels; keep overhang fan moderate (~65%)."
)


def _r6(value: float) -> float:
    """Round coordinate to 1e-6 mm while eliminating negative zero."""
    val = round(float(value), 6)
    return 0.0 if val == 0.0 else val


def _require_finite_float(value: object, *, name: str) -> float:
    """Validate that *value* is a finite non-bool real number and return ``float``."""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
    ):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return float(value)


def _installed_to_print_point(
    pt: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Map installed ``(x, y, z)`` -> print ``(x, -z, y + HALF_THICKNESS)``."""
    x, y, z = pt
    return (_r6(x), _r6(-z), _r6(y + HALF_THICKNESS))


def _installed_to_print_vec(
    vec: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Map installed direction vector ``(vx, vy, vz)`` -> print ``(vx, -vz, vy)``."""
    vx, vy, vz = vec
    return (_r6(vx), _r6(-vz), _r6(vy))


def _installed_to_print_selector(selector: Selector) -> Selector:
    """Transform a spatial selector from installed frame to ``.print_solid()`` frame."""
    if isinstance(selector, (WholePartSelector,)):
        return selector
    if isinstance(selector, BBoxSelector):
        x0, y0, z0 = selector.min_mm
        x1, y1, z1 = selector.max_mm
        return BBoxSelector(
            min_mm=(_r6(x0), _r6(-z1), _r6(y0 + HALF_THICKNESS)),
            max_mm=(_r6(x1), _r6(-z0), _r6(y1 + HALF_THICKNESS)),
        )
    if isinstance(selector, CylinderSelector):
        return CylinderSelector(
            origin_mm=_installed_to_print_point(selector.origin_mm),
            axis=_installed_to_print_vec(selector.axis),
            radius_mm=selector.radius_mm,
            length_mm=selector.length_mm,
            margin_mm=selector.margin_mm,
        )
    if isinstance(selector, PlaneFaceSelector):
        return PlaneFaceSelector(
            point_mm=_installed_to_print_point(selector.point_mm),
            normal=_installed_to_print_vec(selector.normal),
            tolerance_mm=selector.tolerance_mm,
        )
    raise TypeError(f"Unsupported selector type: {type(selector).__name__}")


class Motor540RearSupport:
    """Rear 540/550 RC motor top-entry U-cradle support for LEGO Technic 42099.

    Mounts into the 7-stud chassis bay between ``p0280`` (``X <= -28.0``),
    ``p0311`` (``X >= +28.0``), ``p0262`` (``Z <= -20.0, |X| <= 20.0``),
    ``p0274/p0308`` (``Y <= -4.39``), and ``p0273/p0305``
    (``Y >= +4.41, |X| >= 20.0``), with a flared ``+Y`` inner bay
    (``|X| <= 19.6 mm``) housing captive lower-corner zip-tie tunnels, a
    6-o'clock under-pass, and a self-supporting 45 deg rear retention lip.

    Orientation
    -----------
    - ``.solid`` is in the **installed 42099 local frame** (origin on the motor
      shaft centerline at ``Y = 0.0`` midplane, motor axis along ``Y``, Z-up).
    - :meth:`print_solid` rotates the bracket ``+90 deg`` around ``X`` and
      shifts ``+3.9 mm`` in ``Z`` so the flat ``Y = -3.9`` front face rests on
      ``Z_print = 0.0`` and ``+Y`` builds upward along ``+Z_print``.

    Parameters
    ----------
    motor_diameter : float
        Nominal outer diameter of the cylindrical 540/550 motor can (mm).
        Default ``36.0``.
    floor_pin_depth : float
        Blind depth of the two bottom LEGO Technic pin holes at ``(±16, 0, -20)``
        for LEGO ``32002`` 3/4 pins (mm). Pass ``0.0`` to omit both floor holes.
        Default ``4.5``.
    zip_tie_width : float
        Axial width along ``+Y`` of the recessed zip-tie channel band behind
        ``Y = +3.9`` (mm). Default ``4.2`` (fits standard ``3.6 mm`` zip ties).
    zip_tie_depth : float
        Radial/vertical depth of the side and 6-o'clock zip-tie channel inside
        the ``|X| <= 19.6, Z >= -20.0`` bay (mm). Default ``2.0`` (input bounds
        ``[1.2, 3.0] mm``; at the default ``36.0 mm`` motor diameter, values
        above ``~2.4 mm`` are rejected by the ``>= 1.35 mm`` minimum wedge-wall
        guard).
    bed_chamfer : float
        45 deg B1 elephant's-foot chamfer applied to the flat ``Y = -3.9``
        bed-contact edges (mm). Default ``0.4``.
    pin_fit : str
        Tolerance fit grade forwarded to :class:`TechnicPinHole`
        (``"free"``, ``"slip"``, or ``"press"``). Default ``"slip"``.
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via :func:`resolve_profile`.
    """

    def __init__(
        self,
        motor_diameter: float = MOTOR_540_DIAMETER,
        floor_pin_depth: float = DEFAULT_FLOOR_PIN_DEPTH,
        zip_tie_width: float = DEFAULT_ZIP_TIE_WIDTH,
        zip_tie_depth: float = DEFAULT_ZIP_TIE_DEPTH,
        bed_chamfer: float = DEFAULT_BED_CHAMFER,
        pin_fit: str = "slip",
        profile: ProfileSpec = None,
    ) -> None:
        self.motor_diameter = _require_finite_float(motor_diameter, name="motor_diameter")
        self.floor_pin_depth = _require_finite_float(floor_pin_depth, name="floor_pin_depth")
        self.zip_tie_width = _require_finite_float(zip_tie_width, name="zip_tie_width")
        self.zip_tie_depth = _require_finite_float(zip_tie_depth, name="zip_tie_depth")
        self.bed_chamfer = _require_finite_float(bed_chamfer, name="bed_chamfer")
        if pin_fit not in _VALID_PIN_FITS:
            raise ValueError(
                f"pin_fit must be one of {_VALID_PIN_FITS}, got {pin_fit!r}"
            )
        self.pin_fit: str = pin_fit
        self.profile: ToleranceProfile = resolve_profile(profile)

        if self.motor_diameter <= 20.0 or self.motor_diameter >= 38.0:
            raise ValueError(
                f"motor_diameter must lie in (20.0, 38.0) mm, got {self.motor_diameter}"
            )
        if self.zip_tie_width < 2.0:
            raise ValueError(
                f"zip_tie_width must be >= 2.0 mm, got {self.zip_tie_width}"
            )
        if self.zip_tie_depth < 1.2 or self.zip_tie_depth > 3.0:
            raise ValueError(
                f"zip_tie_depth must lie in [1.2, 3.0] mm, got {self.zip_tie_depth}"
            )
        if self.bed_chamfer < 0.0 or self.bed_chamfer > 0.6:
            raise ValueError(
                f"bed_chamfer must lie in [0.0, 0.6] mm to stay clear of pin "
                f"counterbores and preserve Layer-1 floor width (got {self.bed_chamfer})"
            )

        # Profile-derived U-cradle bore radius (free fit on 540/550 motor can)
        self.bore_radius: float = self.motor_diameter / 2.0 + self.profile.free.radial
        self.bore_diameter: float = 2.0 * self.bore_radius

        # Verify critical main-bracket walls under active profile
        self.floor_wall_thickness: float = abs(SADDLE_FLOOR_Z) - self.bore_radius
        if self.floor_wall_thickness < _MIN_FLOOR_WALL - 1e-9:
            raise ValueError(
                f"6-o'clock saddle floor wall ({self.floor_wall_thickness:.2f} mm) is "
                f"below {_MIN_FLOOR_WALL:.2f} mm under profile {self.profile.name!r}; "
                f"reduce motor_diameter."
            )
        if self.floor_wall_thickness - 2.0 * self.bed_chamfer < 0.90 - 1e-9:
            raise ValueError(
                f"bed_chamfer ({self.bed_chamfer:.2f} mm) narrows Layer-1 6-o'clock "
                f"floor to {self.floor_wall_thickness - 2.0 * self.bed_chamfer:.2f} mm "
                f"(< 0.90 mm); reduce bed_chamfer."
            )

        self.side_top_wall_thickness: float = SIDE_TOP_PIN_STOP_X - self.bore_radius
        if self.side_top_wall_thickness < _MIN_SIDE_PIN_WALL - 1e-9:
            raise ValueError(
                f"side_*_top blind-hole wall ({self.side_top_wall_thickness:.2f} mm) "
                f"is below {_MIN_SIDE_PIN_WALL:.2f} mm under profile {self.profile.name!r}."
            )

        # Validate blind floor pin depth (0.0 disables floor holes cleanly)
        pin_grade = getattr(self.profile, self.pin_fit)
        self._pin_bore_radius: float = PIN_HOLE_DIAMETER / 2.0 + pin_grade.radial
        if self.floor_pin_depth < 0.0:
            raise ValueError(
                f"floor_pin_depth must be 0.0 or >= 1.5 mm, got {self.floor_pin_depth}"
            )
        if self.floor_pin_depth > 0.0:
            if self.floor_pin_depth < 1.5:
                raise ValueError(
                    f"floor_pin_depth must be 0.0 (disabled) or >= 1.5 mm to fit the "
                    f"1.0 mm LEGO counterbore (got {self.floor_pin_depth})"
                )
            inner_x = FLOOR_PIN_X - self._pin_bore_radius
            top_z = SADDLE_FLOOR_Z + self.floor_pin_depth
            self.floor_pin_wall_thickness: float | None = (
                math.hypot(inner_x, top_z) - self.bore_radius
            )
            if self.floor_pin_wall_thickness < _MIN_FLOOR_PIN_WALL - 1e-9:
                raise ValueError(
                    f"floor_pin_depth ({self.floor_pin_depth:.2f} mm) leaves only "
                    f"{self.floor_pin_wall_thickness:.2f} mm wall to motor bore "
                    f"(need >= {_MIN_FLOOR_PIN_WALL:.2f} mm under {self.profile.name!r})."
                )
        else:
            self.floor_pin_wall_thickness = None

        # Derive flared +Y bay & zip-tie retention axial stations (mm)
        self.y_groove_start: float = HALF_THICKNESS                              # +3.9
        self.y_groove_end: float = round(HALF_THICKNESS + self.zip_tie_width, 6)  # +8.1
        self.y_lip_ramp_end: float = round(self.y_groove_end + self.zip_tie_depth, 6)  # +10.1
        self.y_bay_end: float = round(self.y_lip_ramp_end + _LIP_RIM_THICK, 6)   # +10.9
        self.total_axial_length: float = round(self.y_bay_end + HALF_THICKNESS, 6)  # 14.8

        if self.y_bay_end > BAY_MAX_Y + 1e-9:
            raise ValueError(
                f"Flared +Y bay extends to Y={self.y_bay_end:.2f} mm, exceeding the "
                f"42099 bay limit Y <= {BAY_MAX_Y:.2f} mm; reduce zip_tie_width or zip_tie_depth."
            )

        # Derive lower-corner channel & captive tunnel cross-section bounds (mm)
        self._x_channel_in: float = round(BAY_HALF_WIDTH - self.zip_tie_depth, 6)      # 17.6
        self._z_channel_top: float = round(SADDLE_FLOOR_Z + self.zip_tie_depth, 6)     # -18.0
        self._tunnel_clear: float = max(_TUNNEL_MIN_CLEAR, self.zip_tie_depth + 0.25)  # 2.26
        self._post_diag_c: float = _OUTER_POST_DIAG_C                                   # 33.0
        self._wedge_diag_c: float = round(
            self._post_diag_c - math.sqrt(2.0) * self._tunnel_clear, 6
        )  # ~29.804
        self._z_post_top: float = round(self._x_channel_in - self._post_diag_c, 6)     # -15.4
        self._x_post_left: float = round(self._post_diag_c + self._z_channel_top, 6)   # +15.0

        # Verify flared lower-cradle wedge walls stay structurally thick across profiles
        x_bore_at_top = (
            math.sqrt(max(0.0, self.bore_radius**2 - _FLARE_TOP_Z**2))
            if self.bore_radius > abs(_FLARE_TOP_Z)
            else 0.0
        )
        z_bore_at_in = (
            math.sqrt(max(0.0, self.bore_radius**2 - _FLARE_INNER_X**2))
            if self.bore_radius > _FLARE_INNER_X
            else 0.0
        )
        top_horn_wall = self._x_channel_in - x_bore_at_top
        bot_horn_wall = abs(self._z_channel_top) - z_bore_at_in
        diag_wall = self._wedge_diag_c / math.sqrt(2.0) - self.bore_radius
        self.min_wedge_wall_thickness: float = min(top_horn_wall, bot_horn_wall, diag_wall)
        if self.min_wedge_wall_thickness < _MIN_WEDGE_WALL - 1e-9:
            raise ValueError(
                f"Flared +Y cradle wedge wall ({self.min_wedge_wall_thickness:.2f} mm) "
                f"is below {_MIN_WEDGE_WALL:.2f} mm under profile {self.profile.name!r}."
            )
        post_diag_thick = (
            (BAY_HALF_WIDTH + abs(SADDLE_FLOOR_Z) - self._post_diag_c) / math.sqrt(2.0)
        )
        if (
            self._z_post_top <= SADDLE_FLOOR_Z + 1.5
            or self._x_post_left >= BAY_HALF_WIDTH - 1.5
            or post_diag_thick < 2.0
        ):
            raise ValueError("Captive outer corner post geometry collapsed under current zip_tie_depth")

        self._solid: Solid = self._build()

    def _build_outer_solid(self, bd: Any) -> Solid:
        """Build the monolithic positive outer body (main 7-stud bracket + flared ``+Y`` bay)
        with the single seamless top-entry U-cradle bore and ``Y = -3.9`` B1 bed chamfer.

        Cutting the U-cradle bore ONCE across the unioned main + flared outer
        body avoids coincident cylindrical faces at the ``Y = +3.9`` junction.
        """
        hw = HALF_WIDTH
        dx_in = DROP_LEG_INNER_X
        z_top = SADDLE_TOP_Z
        z_flr = SADDLE_FLOOR_Z
        z_bot = DROP_LEG_BOTTOM_Z
        r_b = self.bore_radius

        # 1. Main 7-stud outer silhouette + drop-legs in XZ (Y ∈ [-3.9, +3.9])
        outer_pts = [
            (-hw, z_top),
            (-hw, z_bot),
            (-dx_in, z_bot),
            (-dx_in, z_flr),
            (dx_in, z_flr),
            (dx_in, z_bot),
            (hw, z_bot),
            (hw, z_top),
        ]
        outer_face = bd.Face(
            bd.Wire.make_polygon([(x, 0.0, z) for x, z in outer_pts], close=True)
        )
        # Round only the 6 exterior corners (leaving inner drop-leg step (±20.1, -20.0)
        # crisp square so p0262 at |X| <= 20.0, Z <= -20.0 has exact 0.1 mm clearance).
        ext_corner_targets = {
            (-hw, z_top),
            (hw, z_top),
            (-hw, z_bot),
            (hw, z_bot),
            (-dx_in, z_bot),
            (dx_in, z_bot),
        }
        ext_verts = [
            v
            for v in outer_face.vertices()
            if any(
                abs(v.X - tx) < 1e-3 and abs(v.Z - tz) < 1e-3
                for tx, tz in ext_corner_targets
            )
        ]
        if ext_verts:
            outer_face = bd.fillet(ext_verts, radius=_OUTER_CORNER_R)

        main_outer = Solid.from_native(
            bd.extrude(
                outer_face.moved(bd.Location((0.0, -HALF_THICKNESS, 0.0))),
                dir=(0.0, 1.0, 0.0),
                amount=MAIN_THICKNESS,
            )
        )

        # 2. Flared +Y lower bay positive blocks (Y ∈ [3.4, y_bay_end], |X| ∈ [8.5, 19.6],
        #    Z ∈ [-20.0, -9.0]), overlapping 0.5 mm into the solid main block before bore cut.
        y0 = self.y_groove_start - _UNION_OVERLAP
        y_len = self.y_bay_end - y0
        body = main_outer
        for sign in (-1.0, 1.0):
            x_a = sign * _FLARE_INNER_X
            x_b = sign * BAY_HALF_WIDTH
            x_lo, x_hi = min(x_a, x_b), max(x_a, x_b)
            block_pts = [
                (x_lo, 0.0, z_flr),
                (x_hi, 0.0, z_flr),
                (x_hi, 0.0, _FLARE_TOP_Z),
                (x_lo, 0.0, _FLARE_TOP_Z),
            ]
            face = bd.Face(bd.Wire.make_polygon(block_pts, close=True))
            corner_verts = [
                v
                for v in face.vertices()
                if abs(v.X - sign * BAY_HALF_WIDTH) < 1e-3
                and (abs(v.Z - z_flr) < 1e-3 or abs(v.Z - _FLARE_TOP_Z) < 1e-3)
            ]
            if corner_verts:
                face = bd.fillet(corner_verts, radius=_OUTER_CORNER_R)
            block = Solid.from_native(
                bd.extrude(
                    face.moved(bd.Location((0.0, y0, 0.0))),
                    dir=(0.0, 1.0, 0.0),
                    amount=y_len,
                )
            )
            body = body.union(block)

        # 3. Single continuous top-entry U-cradle bore cut across full axial length
        #    (180-deg bottom semicircle + straight vertical tangent walls + 0.8 mm top
        #    mouth lead-in radius at Z = +12.0).
        z_cut_hi = z_top + 4.0
        r_m = _MOUTH_LEAD_R
        # Build the U-slot cutter in XZ including concave-to-cutter (convex-on-part)
        # top lead-in arcs from (±r_b, z_top - r_m) to (±(r_b + r_m), z_top).
        with bd.BuildSketch(bd.Plane.XZ) as u_sk:
            with bd.BuildLine():
                bd.Line((-(r_b + r_m), z_cut_hi), (-(r_b + r_m), z_top))
                bd.ThreePointArc(
                    (-(r_b + r_m), z_top),
                    (
                        -(r_b + r_m * (1.0 - math.sqrt(0.5))),
                        z_top - r_m * (1.0 - math.sqrt(0.5)),
                    ),
                    (-r_b, z_top - r_m),
                )
                bd.Line((-r_b, z_top - r_m), (-r_b, 0.0))
                bd.ThreePointArc((-r_b, 0.0), (0.0, -r_b), (r_b, 0.0))
                bd.Line((r_b, 0.0), (r_b, z_top - r_m))
                bd.ThreePointArc(
                    (r_b, z_top - r_m),
                    (
                        r_b + r_m * (1.0 - math.sqrt(0.5)),
                        z_top - r_m * (1.0 - math.sqrt(0.5)),
                    ),
                    (r_b + r_m, z_top),
                )
                bd.Line((r_b + r_m, z_top), (r_b + r_m, z_cut_hi))
                bd.Line((r_b + r_m, z_cut_hi), (-(r_b + r_m), z_cut_hi))
            bd.make_face()
        u_face = u_sk.sketch.face()
        u_cutter = Solid.from_native(
            bd.extrude(
                u_face.moved(bd.Location((0.0, -HALF_THICKNESS - _WASTE_OVERCUT, 0.0))),
                dir=(0.0, 1.0, 0.0),
                amount=self.total_axial_length + 2.0 * _WASTE_OVERCUT,
            )
        )
        body = body.cut(u_cutter)

        # 4. Apply 45-deg B1 elephant's-foot chamfer to ALL edges on the flat Y = -3.9
        #    bed face BEFORE cutting pin holes (keeps pin counterbores at Y >= -3.1 clean).
        if self.bed_chamfer > 0.0:
            body_bd = bd.Solid(body.to_ocp())
            bed_edges = [
                e
                for e in body_bd.edges()
                if abs(e.bounding_box().min.Y + HALF_THICKNESS) < 1e-3
                and abs(e.bounding_box().max.Y + HALF_THICKNESS) < 1e-3
            ]
            assert bed_edges, "Expected bed-contact edges at Y = -HALF_THICKNESS"
            body = Solid.from_native(body_bd.chamfer(self.bed_chamfer, None, bed_edges))

        return body

    def _cut_zip_tie_channels(self, bd: Any, body: Solid) -> Solid:
        """Cut the zip-tie groove band, captive diagonal tunnels, and 45-deg rear lip ramps."""
        # Every downward-facing ceiling in print orientation (+Y = +Z_print) slopes
        # at exact 45.0 deg (zero flat overhangs, zero bridges).
        y_gs = self.y_groove_start
        y_ge = self.y_groove_end
        x_in = self._x_channel_in
        z_top_ch = self._z_channel_top
        z_post = self._z_post_top
        x_post = self._x_post_left
        ov = _WASTE_OVERCUT

        for sign in (-1.0, 1.0):
            # (a) Side zip-tie slot + 45-deg rear lip ramp (Z ∈ [z_post, _FLARE_TOP_Z + ov])
            x_out_ext = BAY_HALF_WIDTH + ov
            dy_side = x_out_ext - x_in  # exact 45-deg ramp continuing past BAY_HALF_WIDTH
            side_xy = [
                (sign * x_in, y_gs, 0.0),
                (sign * x_out_ext, y_gs, 0.0),
                (sign * x_out_ext, y_ge + dy_side, 0.0),
                (sign * x_in, y_ge, 0.0),
            ]
            side_face = bd.Face(bd.Wire.make_polygon(side_xy, close=True))
            side_cutter = Solid.from_native(
                bd.extrude(
                    side_face.moved(bd.Location((0.0, 0.0, z_post))),
                    dir=(0.0, 0.0, 1.0),
                    amount=(_FLARE_TOP_Z + ov) - z_post,
                )
            )
            body = body.cut(side_cutter)

            # (b) Bottom 6-o'clock under-pass + 45-deg rear lip ramp (|X| ∈ [_FLARE_INNER_X - ov, x_post])
            z_bot_ext = SADDLE_FLOOR_Z - ov
            dy_bot = z_top_ch - z_bot_ext  # exact 45-deg ramp continuing below SADDLE_FLOOR_Z
            bot_yz = [
                (0.0, y_gs, z_top_ch),
                (0.0, y_gs, z_bot_ext),
                (0.0, y_ge + dy_bot, z_bot_ext),
                (0.0, y_ge, z_top_ch),
            ]
            bot_face = bd.Face(bd.Wire.make_polygon(bot_yz, close=True))
            x_span_lo = min(sign * (_FLARE_INNER_X - ov), sign * x_post)
            x_span_hi = max(sign * (_FLARE_INNER_X - ov), sign * x_post)
            bot_cutter = Solid.from_native(
                bd.extrude(
                    bot_face.moved(bd.Location((x_span_lo, 0.0, 0.0))),
                    dir=(1.0, 0.0, 0.0),
                    amount=x_span_hi - x_span_lo,
                )
            )
            body = body.cut(bot_cutter)

            # (c) Captive diagonal tunnel + symmetric 45-deg gable roof (no flat bridge ceiling!)
            #     Channel perpendicular axis u = (sign * X - Z) / sqrt(2) ∈ [u_in, u_out].
            #     Extruded along diagonal tangent v = (sign * X + Z) / sqrt(2) so it merges
            #     cleanly into side slot (a) and bottom slot (b) without touching the outer post.
            u_in = self._wedge_diag_c / math.sqrt(2.0)
            u_out = self._post_diag_c / math.sqrt(2.0)
            u_mid = 0.5 * (u_in + u_out)
            gable_h = 0.5 * (u_out - u_in)  # exact 45-deg gable slopes meeting at u_mid

            s2 = math.sqrt(2.0)
            v_start = -8.0
            v_len = 16.0

            def _uv_to_xyz(u_val: float, y_val: float, v_val: float) -> tuple[float, float, float]:
                return (
                    sign * (u_val + v_val) / s2,
                    y_val,
                    (v_val - u_val) / s2,
                )

            tunnel_pts = [
                _uv_to_xyz(u_in, y_gs, v_start),
                _uv_to_xyz(u_out, y_gs, v_start),
                _uv_to_xyz(u_out, y_ge, v_start),
                _uv_to_xyz(u_mid, y_ge + gable_h, v_start),
                _uv_to_xyz(u_in, y_ge, v_start),
            ]
            tunnel_face = bd.Face(bd.Wire.make_polygon(tunnel_pts, close=True))
            tunnel_cutter = Solid.from_native(
                bd.extrude(
                    tunnel_face,
                    dir=(sign / s2, 0.0, 1.0 / s2),
                    amount=v_len,
                )
            )
            body = body.cut(tunnel_cutter)

        return body

    def _cut_technic_pin_holes(self, body: Solid) -> Solid:
        """Cut all 6 (or 4 when ``floor_pin_depth == 0``) Technic pin holes in ``Y = 0``."""
        prof = self.profile

        # 1 & 2. Upper blind side pin holes: entry flush at X = ±27.9 inward to |X| = 20.0.
        top_side_cutter = TechnicPinHole.standard(
            depth=SIDE_TOP_PIN_DEPTH,
            fit=self.pin_fit,
            profile=prof,
            counterbore_ends="entry",
        ).to_cutter()
        # +Z -> +X via rotate("Y", +90); +Z -> -X via rotate("Y", -90).
        body = body.cut(
            top_side_cutter.rotate("Y", 90.0).translate((-HALF_WIDTH, 0.0, SIDE_TOP_PIN_Z))
        )
        body = body.cut(
            top_side_cutter.rotate("Y", -90.0).translate((HALF_WIDTH, 0.0, SIDE_TOP_PIN_Z))
        )

        # 3 & 4. Lower drop-leg through pin holes: X ∈ [±20.1, ±27.9] (7.8 mm, both CBs).
        #        Matches LegoTechnicBeam's symmetric +2*_ENTRY_OVERCUT pattern so neither
        #        X = ±27.9 nor X = ±20.1 forms a coincident-face wafer.
        ov = TechnicPinHole._ENTRY_OVERCUT
        bot_side_cutter = TechnicPinHole.standard(
            depth=MAIN_THICKNESS + 2.0 * ov,
            fit=self.pin_fit,
            profile=prof,
            counterbore_ends="both",
        ).to_cutter()
        body = body.cut(
            bot_side_cutter.rotate("Y", 90.0).translate(
                (-(HALF_WIDTH + ov), 0.0, SIDE_BOTTOM_PIN_Z)
            )
        )
        body = body.cut(
            bot_side_cutter.rotate("Y", -90.0).translate(
                (HALF_WIDTH + ov, 0.0, SIDE_BOTTOM_PIN_Z)
            )
        )

        # 5 & 6. Optional blind floor pin holes at (±16.0, 0.0, -20.0) pointing +Z.
        if self.floor_pin_depth > 0.0:
            floor_cutter = TechnicPinHole.standard(
                depth=self.floor_pin_depth,
                fit=self.pin_fit,
                profile=prof,
                counterbore_ends="entry",
            ).to_cutter()
            for sign in (-1.0, 1.0):
                body = body.cut(
                    floor_cutter.translate((sign * FLOOR_PIN_X, 0.0, SADDLE_FLOOR_Z))
                )

        return body

    def _build(self) -> Solid:
        bd = require_build123d("Motor540RearSupport")
        body = self._build_outer_solid(bd)
        body = self._cut_zip_tie_channels(bd, body)
        body = self._cut_technic_pin_holes(body)

        assert body.solid_count == 1, (
            f"Motor540RearSupport expected single monolithic solid, got {body.solid_count}"
        )
        return body

    @property
    def solid(self) -> Solid:
        """Finished bracket solid in the installed 42099 local frame (Z-up, motor along Y)."""
        return self._solid

    def print_solid(self) -> Solid:
        """Bed-ready print solid (flat ``Y = -3.9`` face on ``Z_print = 0.0``, ``+Y -> +Z_print``)."""
        return self._solid.rotate("X", 90.0).translate((0.0, 0.0, HALF_THICKNESS))

    def manufacturing_intent(
        self,
        *,
        print_oriented: bool = False,
    ) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for slicer-ready export.

        Parameters
        ----------
        print_oriented : bool
            When ``False`` (default, matching :attr:`solid`), coordinates lie in
            the installed 42099 local frame and ``OrientationCandidate`` directs
            slicers to place the flat ``Y = -3.9`` face on the build plate with
            ``+Y`` pointing up. When ``True`` (matching :meth:`print_solid`),
            coordinates lie in the bed-ready print frame with
            ``up_axis=(0, 0, 1)`` and ``allow_auto_reorient=False``.
        """
        target = self.print_solid() if print_oriented else self._solid
        bb = target.bounding_box()
        cb_r = TECHNIC_PIN_CB_DIAMETER / 2.0

        installed_features: list[FeatureIntent] = [
            FeatureIntent(
                id="motor_u_cradle_bore",
                label="Top-entry 540/550 motor U-cradle bore",
                kind="mating_bore",
                fit_grade="free",
                selector=CylinderSelector(
                    origin_mm=(0.0, _r6(-HALF_THICKNESS), 0.0),
                    axis=(0.0, 1.0, 0.0),
                    radius_mm=_r6(self.bore_radius),
                    length_mm=_r6(self.total_axial_length),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason=(
                            "U-cradle axis aligns with +Z_print when flat on Y=-3.9; "
                            "continuous XY loops wrap the full 180-deg cradle support-free."
                        ),
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Maintains free-fit drop-in clearance for Ø36.0 mm 540/550 motor can.",
                    ),
                ),
            ),
        ]

        pin_specs: list[tuple[str, str, tuple[float, float, float], tuple[float, float, float], float]] = [
            (
                "side_left_top",
                "Upper-left blind LEGO Technic pin hole (p0280)",
                (-HALF_WIDTH, 0.0, SIDE_TOP_PIN_Z),
                (1.0, 0.0, 0.0),
                SIDE_TOP_PIN_DEPTH,
            ),
            (
                "side_right_top",
                "Upper-right blind LEGO Technic pin hole (p0311)",
                (HALF_WIDTH, 0.0, SIDE_TOP_PIN_Z),
                (-1.0, 0.0, 0.0),
                SIDE_TOP_PIN_DEPTH,
            ),
            (
                "side_left_bottom",
                "Lower-left drop-leg through LEGO Technic pin hole (p0280)",
                (-HALF_WIDTH, 0.0, SIDE_BOTTOM_PIN_Z),
                (1.0, 0.0, 0.0),
                MAIN_THICKNESS,
            ),
            (
                "side_right_bottom",
                "Lower-right drop-leg through LEGO Technic pin hole (p0311)",
                (HALF_WIDTH, 0.0, SIDE_BOTTOM_PIN_Z),
                (-1.0, 0.0, 0.0),
                MAIN_THICKNESS,
            ),
        ]
        if self.floor_pin_depth > 0.0:
            pin_specs.extend(
                [
                    (
                        "floor_left",
                        "Bottom-left blind LEGO 32002 3/4 pin hole (p0262)",
                        (-FLOOR_PIN_X, 0.0, SADDLE_FLOOR_Z),
                        (0.0, 0.0, 1.0),
                        self.floor_pin_depth,
                    ),
                    (
                        "floor_right",
                        "Bottom-right blind LEGO 32002 3/4 pin hole (p0262)",
                        (FLOOR_PIN_X, 0.0, SADDLE_FLOOR_Z),
                        (0.0, 0.0, 1.0),
                        self.floor_pin_depth,
                    ),
                ]
            )

        for pid, plabel, porig, paxis, plen in pin_specs:
            installed_features.append(
                FeatureIntent(
                    id=f"pin_{pid}",
                    label=plabel,
                    kind="mating_bore",
                    fit_grade=self.pin_fit,  # type: ignore[arg-type]
                    selector=CylinderSelector(
                        origin_mm=(_r6(porig[0]), _r6(porig[1]), _r6(porig[2])),
                        axis=paxis,
                        radius_mm=_r6(cb_r),
                        length_mm=_r6(plen),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason=(
                                "Standard Ø4.8 mm horizontal LEGO Technic pin holes print "
                                "cleanly without supports under inner_outer wall order."
                            ),
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Preserves crisp LEGO Technic pin counterbore seating.",
                        ),
                    ),
                )
            )

        for side_name, sign in (("left", -1.0), ("right", 1.0)):
            x_a = sign * _FLARE_INNER_X
            x_b = sign * BAY_HALF_WIDTH
            installed_features.append(
                FeatureIntent(
                    id=f"zip_tie_channel_{side_name}",
                    label=f"Captive lower-corner zip-tie tunnel & 45-deg rear lip ({side_name})",
                    kind="mating_slot",
                    fit_grade="nominal",
                    selector=BBoxSelector(
                        min_mm=(_r6(min(x_a, x_b)), _r6(self.y_groove_start), _r6(SADDLE_FLOOR_Z)),
                        max_mm=(_r6(max(x_a, x_b)), _r6(self.y_bay_end), _r6(_FLARE_TOP_Z)),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason=(
                                "45-deg self-supporting rear lip ramps and 45-deg gable "
                                "tunnel roofs print 100% support-free; internal supports "
                                "would block the captive zip-tie channel."
                            ),
                        ),
                    ),
                )
            )

        if print_oriented:
            features = tuple(
                replace(feat, selector=_installed_to_print_selector(feat.selector))
                for feat in installed_features
            )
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
                            "Already bed-oriented flat on the Y=-3.9 front face (Z=0): "
                            "continuous XY loops wrap the entire U-cradle, wings, and "
                            "drop-legs while the +Y flared zip-tie tunnels and 45-deg "
                            "rear lip build upward 100% support-free."
                        ),
                        rule_ref="dfam-fdm:O1",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="none",
            )
            impact_axis = _installed_to_print_vec((0.0, 0.0, -1.0))
            clamp_axis = _installed_to_print_vec((0.0, 0.0, 1.0))
        else:
            features = tuple(installed_features)
            orientation = OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 1.0, 0.0),
                        bed_face=PlaneFaceSelector(
                            point_mm=(0.0, _r6(-HALF_THICKNESS), 0.0),
                            normal=(0.0, -1.0, 0.0),
                            tolerance_mm=0.1,
                        ),
                        strength="must",
                        reason=(
                            "Lay flat on the Y=-3.9 front face (+Y up) so continuous XY "
                            "filament loops carry jump/impact cradle loads and the +Y "
                            "zip-tie tunnels and 45-deg rear lip print 100% support-free."
                        ),
                        rule_ref="dfam-fdm:O1",
                    ),
                ),
                allow_auto_reorient=False,
                adhesion_hint="none",
            )
            impact_axis = (0.0, 0.0, -1.0)
            clamp_axis = (0.0, 0.0, 1.0)

        floor_step = (
            "first seat the bracket onto p0262 along Z using 2x LEGO 32002 3/4 pins "
            "(short 4 mm end into the bracket floor holes, long 8 mm end into p0262), "
            if self.floor_pin_depth > 0.0
            else "first position the bracket onto p0262, "
        )

        return ManufacturingIntent(
            part=PartIdentity(
                name="motor_540_rear_support",
                title="LEGO 42099 540/550 Motor Rear U-Cradle Support",
                summary=(
                    "7-stud LEGO Technic 42099 rear support bracket for Ø36.0 mm "
                    "540/550 brushed RC motors with top-entry U-cradle, 6 chassis "
                    "pin holes, and a flared +Y inner bay (|X|<=19.6 mm) carrying "
                    "captive zip-tie anchor tunnels and a 45-deg rear retention lip."
                ),
                tags=(
                    "lego-technic",
                    "lego-42099",
                    "540-motor",
                    "550-motor",
                    "motor-support",
                    "zip-tie",
                ),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=(_r6(bb.xmin), _r6(bb.ymin), _r6(bb.zmin)),
                bbox_max_mm=(_r6(bb.xmax), _r6(bb.ymax), _r6(bb.zmax)),
                body_count=1,
            ),
            tolerances=ToleranceContract.from_profile(
                self.profile,
                baked_in=True,
                applied=True,
                design_assumptions=DesignAssumptions(
                    nozzle_mm=0.40,
                    line_width_mm=0.45,
                    layer_height_mm=0.20,
                    max_overhang_deg=45.0,
                    max_bridge_mm=10.0,
                ),
                xy_compensation_policy="preserve_zero",
                elephant_foot_relief_modeled=(self.bed_chamfer > 0.0),
            ),
            environment=ServiceEnvironment(
                service_temp_continuous_c=55.0,
                service_temp_peak_c=75.0,
                load_type="impact",
                uv_outdoor=False,
                moisture_exposure="indoor_dry",
                chemical_exposure=("none",),
                flex_required=False,
            ),
            material=MaterialIntent(
                recommended=(
                    MaterialRecommendation(
                        family="PETG",
                        strength="prefer",
                        reason=(
                            "PETG absorbs RC off-road jump/impact loads without brittle "
                            "fracture and holds crisp LEGO Technic pin fits for typical "
                            "runs where the rear motor can stays <= 55 C (below PETG's "
                            "60-68 C HDT at 1.8 MPa); switch to ASA for hot 60-75 C peak runs."
                        ),
                        rule_ref="material-selection:MAT1,MAT3",
                    ),
                    MaterialRecommendation(
                        family="ASA",
                        strength="prefer",
                        reason=(
                            "Required higher-HDT enclosed-printer alternative when "
                            "sustained or peak rear motor can temperatures reach 60-75 C."
                        ),
                        rule_ref="material-selection:MAT1",
                    ),
                ),
                excluded=(
                    MaterialExclusion(
                        family="PLA",
                        strength="avoid",
                        reason=(
                            "PLA softens against warm 540/550 motor cans (55-75 C), "
                            "creeps under zip-tie retention tension, and cracks under "
                            "RC off-road jump impacts."
                        ),
                        rule_ref="material-selection:MAT1,MAT2,MAT3",
                    ),
                ),
                printer_gates=PrinterGates(
                    nozzle_hardness="brass",
                    enclosure_required=False,
                    ventilation_required=False,
                    drying_recommended=True,
                ),
            ),
            orientation=orientation,
            structural=StructuralIntent(
                safety_factor=3.0,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=1.0,
                min_infill_pct=30.0,
                preferred_infill_patterns=("gyroid",),
                load_cases=(
                    LoadCase(
                        label="rc_jump_impact_cradle_load",
                        kind="bending",
                        axis=impact_axis,
                        duty="impact",
                        reason=(
                            "Downward RC jump/landing impact from the 540/550 motor can "
                            "is carried in-plane through continuous XY U-cradle, wing, "
                            "and drop-leg perimeters into p0262, p0280, and p0311."
                        ),
                        rule_ref="structural-integrity:ST1,ST6",
                    ),
                    LoadCase(
                        label="zip_tie_retention_uplift",
                        kind="clamp_preload",
                        axis=clamp_axis,
                        duty="impact",
                        reason=(
                            "Upward motor rebound during RC jumps is reacted by the "
                            "3.6 mm zip tie looping through the captive lower-corner "
                            "anchor tunnels and 6-o'clock under-pass. At each 90-deg "
                            "corner wrap, tie tension T applies a sqrt(2)*T radial "
                            "resultant putting interlayer Z-bending at Z_print=7.8 "
                            "(standalone notched weak-axis floor >= 9.4 N tie tension / "
                            ">= 18.8 N total uplift at sigma_z=15 MPa, SF=3.0, K_t=2.5; "
                            "cinch finger-snug <= 5 N to keep >= 4.4 N/leg dynamic reserve, "
                            "further braced by the rear-lip portal tie)."
                        ),
                        rule_ref="structural-integrity:ST1,ST2,ST12",
                    ),
                ),
            ),
            features=features,
            slicing_hints=SlicingHints(
                max_nozzle_mm=0.40,
                layer_height_mm=LayerHeightRange(
                    min_mm=0.16, target_mm=0.20, max_mm=0.20
                ),
                supports=SupportHint(
                    policy="none",
                    type="auto",
                    interface_material=None,
                    reason=(
                        "100% support-free flat on Y=-3.9: 45-deg rear retention lip "
                        "ramps and 45-deg gable tunnel roofs need zero supports "
                        "(horizontal LEGO Technic pin holes print cleanly under "
                        "inner_outer wall order)."
                    ),
                ),
                seam_policy="aligned",
                scarf_seam="forbid",
                wall_generator="arachne",
                wall_order="inner_outer",
                avoid_crossing_walls=True,
                cooling_note=_PETG_COOLING_NOTE,
            ),
            post_processing=(
                PostProcessingStep(
                    kind="other",
                    description=(
                        f"Install into the 42099 chassis bay before closing the side frames: "
                        f"{floor_step}"
                        "insert 4x 2L Technic pins (or optional 3L pins in the lower drop-leg "
                        "through-holes if p0262 has matching holes) into the bracket side faces, "
                        "then assemble p0280 and p0311 onto the side pins (collared 2L pins "
                        "cannot be pushed through pre-assembled side frames). Pre-thread one "
                        "3.6 mm zip tie through both captive lower-corner tunnels and across "
                        "the 6-o'clock under-pass before installing the motor, then drop the "
                        "540/550 motor into the open-top U-cradle and cinch finger-snug "
                        "(<= 5 N tie preload; do not over-tighten with pliers, leaving "
                        "dynamic jump-load reserve) with the locking head on top of the motor."
                    ),
                    selector=WholePartSelector(),
                ),
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn="parts.lego_42099.motor_540_rear_support.Motor540RearSupport",
            ),
            extensions=(
                (
                    "x-petg-slicing",
                    {
                        "scarf_seam": "forbid",
                        "wall_generator": "arachne",
                        "wall_order": "inner_outer",
                        "avoid_crossing_walls": True,
                        "overhang_fan_pct": 65,
                        "cooling_note": _PETG_COOLING_NOTE,
                    },
                ),
            ),
        )

    def export_print_3mf(
        self,
        path: str | Path,
        *,
        embed_step: bool = True,
        tolerance: float = 0.03,
    ) -> Path:
        """Export bed-ready :meth:`print_solid` to ``.3mf`` with embedded ``ManufacturingIntent``.

        Synthesizes full v1.0 intent (``print_oriented=True``) via
        :func:`synthesize_intent` and optionally bundles ``Metadata/source.step``
        with matching ``source_sha256``.
        """
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        p_solid = self.print_solid()
        bb = p_solid.bounding_box()
        declared = self.manufacturing_intent(print_oriented=True)
        intent = synthesize_intent(
            declared=declared,
            part_name="motor_540_rear_support",
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
            body_count=p_solid.solid_count,
            source_format="3mf",
            profile_name=self.profile.name,
            profile_process=self.profile.process,
            profile_applied=True,
            profile_grades=self.profile,
            model_fqn="parts.lego_42099.motor_540_rear_support.Motor540RearSupport",
        )
        source_step_bytes: bytes | None = None
        if embed_step:
            step_intent = intent
            if step_intent.geometry_ref is not None and step_intent.geometry_ref.source_sha256 is not None:
                step_intent = replace(
                    step_intent,
                    geometry_ref=replace(step_intent.geometry_ref, source_sha256=None),
                )
            with tempfile.TemporaryDirectory() as tmp_dir:
                step_path = Path(tmp_dir) / "source.step"
                p_solid.export_step(step_path, intent=step_intent)
                source_step_bytes = step_path.read_bytes()
            if intent.geometry_ref is not None:
                intent = replace(
                    intent,
                    geometry_ref=replace(
                        intent.geometry_ref,
                        source_sha256=hashlib.sha256(source_step_bytes).hexdigest(),
                    ),
                )
        return p_solid.export_3mf(
            out_path,
            tolerance=tolerance,
            name="motor_540_rear_support",
            intent=intent,
            embed_step=embed_step,
            source_step_bytes=source_step_bytes,
        )

    @classmethod
    def demo(cls, **kwargs: Any) -> list[AssemblyPiece]:
        """Return installed bracket alongside a reference Ø36.0 mm 540 motor can."""
        bd = require_build123d("Motor540RearSupport.demo")
        bracket = cls(**kwargs)
        motor_can = Solid.from_native(
            bd.Pos(0.0, -35.0, 0.0)
            * bd.Rot(-90.0, 0.0, 0.0)
            * bd.Cylinder(
                radius=bracket.motor_diameter / 2.0,
                height=MOTOR_540_LENGTH,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
        )
        return [
            (bracket.solid, "Motor540RearSupport", "darkorange"),
            (motor_can, "540 Motor Can (ref)", "silver"),
        ]
