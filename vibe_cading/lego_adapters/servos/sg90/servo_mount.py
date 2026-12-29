# SPDX-License-Identifier: Apache-2.0

"""SG90 / Spektrum A370 LEGO Technic servo mounts (2-piece interlocking and 1-piece).

Provides both:

* **Upgraded 2-piece support-free, glue-free mount** (:class:`ServoMountBase`,
  :class:`ServoMountClamp`, :class:`ServoMountAssembly`): ``24 x 24 x 21.2 mm``
  base with full-height ``R = 4.0 mm`` vertical corners on all 4 sides and
  symmetric 45 deg horizontal Y-dovetail slots + tactile snap-detent recesses,
  mating with a flat-printing ``R = 9.5 mm`` curved-tail clamp arm featuring
  matching 45 deg rails, 45 deg lead-in chamfers, compliant snap-detent bumps,
  and a 45 deg countersunk rear servo-tab screw hole.
* **1-piece monolithic glue-free mount** (:class:`ServoMountOnePiece`): single
  ``24.0 x 34.4 x 21.2 mm`` shell bridging the upper LEGO block to the curved
  ``R = 9.5 mm`` rear tab block via a ruled ``<= 45 deg`` rear buttress.

Coordinate system (assembled upright frame)
-------------------------------------------
* Origin is centred in X, with the box centre Y aligned to the servo shaft
  (``Y = -5.6 mm`` is the shaft axis; the base outer box spans ``Y = -17.6`` to
  ``+6.4``, and the rear clamp/tail extends to ``Y = +16.8``).
* ``Z = 0`` is the servo mounting-tab underside plane; ``Z = 21.2`` is the flat
  top LEGO Technic face (4 corner pin holes at ``(±8, 2.4 / -13.6)`` + 4 axle
  holes at ``(±8, -5.6)`` and ``(0, 2.4 / -13.6)``, cutting ``Z = 13.2 -> 21.2``;
  2 side pin holes per X face at ``Y = 2.4, -13.6``, ``Z = 9.2``, 1 stud deep
  with outer counterbore only).
* Internal shaft pocket: ``R = 5.15 mm`` spring cavity up to ``Z = 20.2 mm``
  (1.00 mm = 5-layer ceiling), topped by an ``R = 3.75 mm`` shaft exit bore.
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.lego.constants import PIN_HOLE_DIAMETER, STUD_PITCH
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.lego.cutters.technic_pin_hole import (
    TECHNIC_PIN_CB_DIAMETER,
    TECHNIC_PIN_TEARDROP_CAP_OFFSET,
    TechnicPinHole,
)
from vibe_cading.lego_adapters.servos.shaft import Shaft
from vibe_cading.rc.servo.sg90 import Sg90Servo
from vibe_cading.lego_adapters._wall_helpers import orient_to_neg_x, orient_to_pos_x
from vibe_cading.mechanical.holes import CounterboreHole
from vibe_cading.print_settings import (
    FitGrade,
    ProfileSpec,
    ToleranceProfile,
    resolve_profile,
)
from vibe_cading.protocols import AssemblyPiece


# Zero-clearance profile used for the dimensioned countersunk screw holes in
# this case.  The geometry was reverse-engineered from a STEP reference with
# no manufacturing allowance baked into the constants (BOTTOM_SCREW_R = 0.80,
# BOTTOM_SCREW_CS_R = 1.43); using the part-default ``fdm_standard`` profile
# would silently inflate radii by ``free.radial`` (0.15 mm), which is large
# relative to a 0.8 mm bore.  Every grade is zeroed because downstream
# cutters read different grades depending on cut type.
_ZERO_TOL = ToleranceProfile(
    name="zero",
    process="other",
    free=FitGrade(radial=0.0, axial=0.0),
    slip=FitGrade(radial=0.0, axial=0.0),
    press=FitGrade(radial=0.0, axial=0.0),
)


def _build_countersunk_screw_cutter(
    bore_r: float,
    bore_depth: float,
    cs_r: float,
    cs_depth: float,
    center: tuple[float, float, float],
) -> Solid:
    """Build a +Z-oriented BLIND countersunk-screw cutter at *center*.

    Adapter that produces the same geometry the legacy
    ``cq_utils.countersunk_hole`` returned: the wide end of the cone sits at
    Z = center.z and the bore extends *exactly* *bore_depth* mm in the +Z
    direction (no overshoot past the blind end).  Internally delegates to
    ``CounterboreHole(head_type='cone')`` to keep a single source of truth
    for screw-hole geometry.

    Why the explicit bounding box?
    ------------------------------
    ``CounterboreHole.to_cutter()`` deliberately extends both the entrance
    AND the bottom face by a large ``overcut`` so the cutter cleanly pierces
    a part whose far face matches the bore depth.  For a BLIND hole inside
    a part thicker than the bore, the bottom overcut would remove extra
    material past the intended floor.  We clip the cutter to a tight Z box
    [center.z - 0.01, center.z + bore_depth] to preserve the legacy blind
    semantics exactly.
    """
    bd = require_build123d("ServoMountBase")
    # Derive head_angle so cone_h == cs_depth (matches legacy footprint).
    desired_angle = 2.0 * math.degrees(math.atan((cs_r - bore_r) / cs_depth))
    raw_cutter = CounterboreHole(
        shaft_diameter=bore_r * 2.0,
        shaft_depth=bore_depth,   # full hole depth — cone overlaps top region
        head_diameter=cs_r * 2.0,
        head_depth=cs_depth,
        head_type="cone",
        head_angle=desired_angle,
        profile=_ZERO_TOL,
    ).to_cutter()
    # CounterboreHole.to_cutter() is anchored at Z = 0 extending −Z; mirror so
    # it extends +Z, then translate to the call-site origin.
    cutter = Solid.from_native(
        bd.mirror(bd.Solid(raw_cutter.to_ocp()), about=bd.Plane.XY)
    ).translate(center)

    # Clip to preserve BLIND semantics: entrance gets a small overcut (0.01 mm
    # above Z = center.z) for clean entry, blind floor sits exactly at
    # Z = center.z + bore_depth.
    cx, cy, cz = center
    box_side = max(cs_r, bore_r) * 4.0
    z_lo = cz - 0.01
    z_hi = cz + bore_depth
    bound = rounded_box_b123d(
        box_side, box_side, z_hi - z_lo, 0.0, center=(cx, cy, z_lo)
    )
    return cutter.intersect(bound)


# ── Shared 45-degree frustum helper (detent bump / recess) ───────────────────


def _frustum_x_b123d(
    bd,
    x_back: float,
    x_base: float,
    x_tip: float,
    y_min: float,
    y_max: float,
    z_min: float,
    z_max: float,
) -> Solid:
    """Build an X-extruded 45 deg chamfered frustum pad for snap-detent features.

    Every sloped side face is an exact 45 deg plane relative to ``+X`` (so the
    ``±Y`` ramps are purely vertical and the ``±Z`` ramps sit at exact 45 deg
    in both upright and 180 deg inverted print orientations — zero overhangs > 45 deg).

    Parameters
    ----------
    x_back : float
        Back anchor plane embedded inside the host body (or void for cutters)
        to prevent coincident-face boolean artifacts.
    x_base : float
        Wall plane where the 45 deg ramps start.
    x_tip : float
        Plateau plane (``depth = abs(x_tip - x_base)``).
    y_min, y_max, z_min, z_max : float
        Footprint bounds on ``x_base``; the plateau at ``x_tip`` shrinks inward
        by ``depth`` on all 4 edges.
    """
    depth = abs(x_tip - x_base)
    if depth <= 0.0:
        raise ValueError(f"frustum depth must be > 0, got {depth}")
    if (y_max - y_min) <= 2.0 * depth or (z_max - z_min) <= 2.0 * depth:
        raise ValueError(
            f"frustum footprint Y=[{y_min}, {y_max}], Z=[{z_min}, {z_max}] "
            f"too small for 45 deg depth={depth}"
        )

    def _rect_face(x: float, y0: float, y1: float, z0: float, z1: float):
        pts = [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)]
        return bd.Face(bd.Wire.make_polygon(pts, close=True))

    f_back = _rect_face(x_back, y_min, y_max, z_min, z_max)
    f_base = _rect_face(x_base, y_min, y_max, z_min, z_max)
    f_tip = _rect_face(x_tip, y_min + depth, y_max - depth, z_min + depth, z_max - depth)
    return Solid.from_native(bd.loft([f_back, f_base, f_tip], ruled=True))


# ── Shared FDM side-wall TechnicPinHole cutter with corner-fillet relief ─────


def _build_side_pin_cutter(
    profile: ToleranceProfile,
    *,
    cap_offset: float = TECHNIC_PIN_TEARDROP_CAP_OFFSET,
    mouth_chamfer: float = 0.20,
) -> Solid:
    """Build a +Z-oriented side-wall TechnicPinHole cutter with truncated teardrop
    (apex along local ``+Y``) and an optional 1-layer 45 deg roof mouth chamfer.

    When mounted on a ``24 mm`` housing with ``R = 4.0 mm`` outer vertical corner
    fillets starting at the side-hole Y centres (``Y = +2.4 / -13.6``), the corner
    fillet curves inward by ``0.150 mm`` across the outer counterbore flat cap
    (``|u_cap| = 1.084 mm``). Adding a ``0.20 mm x 45 deg`` roof mouth chamfer at
    ``Z_local in [0.0, 0.20]`` (``|X| = 11.80 -> 12.00``; sized for standard
    ``corner_r <= 4.0 mm``) starts the horizontal flat-cap bridge strictly
    inboard of the ``R = 4.0 mm`` corner arc so every bridge strand terminates on
    supported straight edges (C2 pass, zero C1 overhangs).
    """
    cutter = TechnicPinHole.standard(
        depth=STUD_PITCH,
        profile=profile,
        counterbore_ends="entry",
        teardrop="truncated",
        teardrop_cap_offset=cap_offset,
    ).to_cutter()
    if mouth_chamfer > 0.0:
        bd = require_build123d("_build_side_pin_cutter")
        r_cb = TECHNIC_PIN_CB_DIAMETER / 2.0
        y_cap = r_cb + cap_offset
        u_cap = r_cb * (math.sqrt(2.0) - 1.0) - cap_offset
        # Extend past Z_local = 0 into waste air and slightly below y_cap into
        # counterbore air (strictly inside the 45 deg flanks) for clean booleans.
        ext = 0.20
        air = 0.05
        wedge_pts = [
            (-u_cap, y_cap - air, mouth_chamfer),
            (-u_cap, y_cap, mouth_chamfer),
            (-u_cap, y_cap + mouth_chamfer + ext, -ext),
            (-u_cap, y_cap - air, -ext),
        ]
        mouth_wedge = Solid.from_native(
            bd.extrude(
                bd.Face(bd.Wire.make_polygon(wedge_pts, close=True)),
                amount=2.0 * u_cap,
                dir=(1.0, 0.0, 0.0),
            )
        )
        cutter = cutter.union(mouth_wedge)
    return cutter


_API_RELATIONS = {
    "ServoMountBase": {
        "related_classes": ["ServoMountOnePiece", "Sg90Servo"],
        "mating_plane": (
            "Upright .solid: Z=0 mount bottom (servo-tab top seat), Z=21.2 top LEGO face, "
            "shaft axis at (0, -5.6), 45-deg Y-dovetail slots at Y in [1.3, 6.4]; "
            ".print_solid() flips top face onto Z=0"
        ),
    },
    "ServoMountClamp": {
        "related_classes": ["Sg90Servo"],
        "mating_plane": (
            "Z=0 bottom face (print bed & servo-tab top seat), CLAMP_HEIGHT=6.0; "
            "45-deg horizontal dovetail rails slide -Y into ServoMountBase "
            "(Y in [1.5, 6.4], Z in [0, 4.6])"
        ),
    },
    "ServoMountAssembly": {
        "related_classes": ["ServoMountOnePiece", "Sg90Servo"],
        "mating_plane": (
            "Upright frame: Z=0 mount bottom (servo-tab top seat), Z=21.2 top LEGO face, "
            "shaft axis at (0, -5.6); Clamp slides -Y along 45-deg horizontal "
            "dovetails (Z in [0, 4.6])"
        ),
    },
    "ServoMountOnePiece": {
        "related_classes": ["ServoMountAssembly", "ServoMountBase", "Sg90Servo"],
        "mating_plane": (
            "Print .solid: top LEGO face on Z_print=0 (height 21.2); "
            ".assembled_solid(): Z=0 mount bottom (servo-tab top seat), Z=21.2 top LEGO face, "
            "shaft axis at (0, -5.6)"
        ),
    },
}


class ServoMountBase:
    """Parametric support-free, glue-free SG90 / A370 LEGO Technic servo mount base.

    Designed to accept an SG90 / Spektrum A370 micro-servo body and interlock
    mechanically (glue-free) with :class:`ServoMountClamp` via symmetric 45 deg
    horizontal Y-dovetail slots with tactile snap-detent recesses on both rear
    pillars. All four vertical outer corners carry full-height ``R = corner_r``
    (``4.0 mm``) fillets from ``Z = 0`` to ``Z = 21.2 mm``, eliminating the
    legacy ``Z = 6.0`` cantilevered corner steps when printed upside-down.

    Orientation
    -----------
    * ``.solid`` returns the **assembled upright orientation** (``Z = 0`` servo
      tab underside, ``Z = 21.2`` flat top LEGO Technic face, shaft axis at
      ``Y = -5.6``) for backward compatibility with
      :func:`~vibe_cading.lego_adapters.servos.shaft_with_saver.assemble` and
      :class:`ServoMountAssembly`.
    * :meth:`print_solid` returns the **bed-ready upside-down print orientation**
      (rotated 180 deg around X and shifted to ``Z_print in [0.0, total_height]``)
      with the flat top LEGO Technic face resting on ``Z_print = 0.0`` and both
      45 deg dovetail slots + detent recesses printing 100% support-free with
      zero C3 wall/pin/floor violations in the slot region.

    FDM printability & documented accepted deviations
    -------------------------------------------------
    * **Top 4 corner pin holes (zero OH5 overhangs):** retain BOTH ``1.0 mm``
      counterbores (``counterbore_ends="both"``) so a 1-stud LEGO Technic pin's
      split retention barb clicks into the blind-end counterbore (``Z_asm = 13.2..14.2``,
      ``Z_print = 7.0..8.0``), while applying ``counterbore_chamfer="far"`` on the
      bed-opening top face (``Z_print = 1.0..1.65 mm``) to eliminate all 4 OH5
      annular ceilings (``0`` C2 failures).
    * **Horizontal 4 side-wall pin holes (zero OH3 overhangs):** cut with
      ``counterbore_ends="entry", teardrop="truncated"`` (``cap_offset = 0.20 mm``)
      oriented with the flat roof pointing ``+Z_print`` (``-Z_asm``), plus a local
      ``0.20 mm x 45 deg`` roof mouth chamfer at ``|X| = 11.80 -> 12.00`` clearing
      the ``R = 4.0 mm`` outer corner arc (``0.000 mm^2`` C1 non-bridge overhangs,
      ``0`` C2 failures).
    * **C3 (side-pin counterbore grazing):** the side-wall ``Ø 6.2 mm`` pin
      counterbores (and their ``0.20 mm`` roof mouth-chamfer edges) at
      ``Y = -13.6`` and ``Y = +2.4`` graze all four ``R = 4.0 mm`` outer
      vertical corner fillets near ``(±11.0..11.85, -16.2 / +5.0)`` (pre-existing
      LEGO corner-arc grazing zone, matching :class:`ServoMountOnePiece`'s front
      grazing).

    Parameters
    ----------
    outer_size : float
        Square outer footprint (mm). Default 24.0.
    total_height : float
        Full height from open bottom to top face (mm). Default 21.2.
    corner_r : float
        Full-height outer vertical corner fillet radius on all 4 corners (mm).
        Default 4.0.
    cavity_depth : float
        Depth of the open-bottom servo cavity (Z = 0 -> shelf). Default 4.5.
    cavity_half_x : float
        Half-width of the servo cavity in X (mm). Default 6.5.
    cavity_front_y : float
        Inner front (-Y) wall of the cavity (mm). Default -11.9.
    cavity_back_y : float
        Inner back (+Y) wall of the cavity (mm). Default 5.8.
    cavity_corner_r : float
        Fillet radius on inner cavity vertical corners (mm). Default 0.9.
    servo_center_y : float
        Y position of the servo shaft axis (mm). Default -5.6.
    collar_r : float
        Main collar clearance radius (mm). Default 6.5.
    gear_boss_r : float
        Secondary gear-boss clearance radius (mm). Default 2.7.
    gear_boss_y_offset : float
        Secondary gear-boss Y offset from shaft axis (mm). Default 5.7.
    pin_hole_r : float
        Nominal radius of side-wall LEGO pin bores (mm). Default PIN_HOLE_DIAMETER/2.
    pin_hole_ys : tuple[float, ...]
        Y centres of the side-wall LEGO pin holes (mm). Default (2.4, -13.6).
    pin_hole_z : float
        Z height of side-wall LEGO pin hole centres (mm). Default 9.2.
    pin_recess_depth : float
        Depth of the outer counterbore recess (mm). Default 1.0.
    shaft_hole_r : float
        Nominal shaft opening radius (mm). Default 4.8.
    top_plate_z : float
        Z where the 8 mm top LEGO Technic plate begins (mm). Default 13.2.
    arm_inner_x : float
        Inner X boundary of the rear clamp side-arms (mm). Default 6.8.
    top_pin_positions : tuple[tuple[float, float], ...]
        (x, y) centres of the four Technic pin holes on the top face.
        Default ((8.0, 2.4), (-8.0, 2.4), (8.0, -13.6), (-8.0, -13.6)).
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via
        :func:`~vibe_cading.print_settings.resolve_profile` and forwarded to
        all LEGO Technic pin/axle cutters and horizontal dovetail slot
        clearances (``slip.radial`` and ``slip.axial``). Defaults to ``None``
        (active profile).
    """

    # ── Default dimensions (reverse-engineered from STEP) ───────────────────
    OUTER_SIZE: float = 24.0
    TOTAL_HEIGHT: float = 21.2
    CORNER_R: float = 4.0

    CAVITY_DEPTH: float = 4.5
    CAVITY_HALF_X: float = 6.5
    CAVITY_FRONT_Y: float = -11.9
    CAVITY_BACK_Y: float = 5.8
    CAVITY_CORNER_R: float = 0.9

    SERVO_CENTER_Y: float = -5.6

    PIN_HOLE_R: float = PIN_HOLE_DIAMETER / 2   # 2.4 mm
    PIN_HOLE_YS: tuple = (2.4, -13.6)     # 8 mm pitch
    PIN_HOLE_Z: float = 9.2
    PIN_RECESS_DEPTH: float = 1.0
    SIDE_PIN_TEARDROP_CAP_OFFSET: float = TECHNIC_PIN_TEARDROP_CAP_OFFSET
    SIDE_PIN_MOUTH_CHAMFER: float = 0.20  # 1-layer 45 deg roof relief clearing R=4.0 corner arc

    SHAFT_HOLE_R: float = 4.8
    # Internal servo-saver spring pocket & top shaft exit bore (snapped to 0.20 mm grid)
    SPRING_CEILING_Z: float = 20.2  # 1.00 mm (5-layer) ceiling below TOTAL_HEIGHT=21.2
    SHAFT_EXIT_R: float = 3.75      # Ø 7.50 mm clears R=3.60 ShaftBody barrel (+0.15 mm)
    # Clearances for single precision cuts
    COLLAR_R: float = 6.5           # main collar clearance
    GEAR_BOSS_R: float = 2.7        # secondary boss clearance
    GEAR_BOSS_Y_OFFSET: float = 5.7 # offset of secondary boss from shaft

    # Horizontal 45 deg Y-dovetail interlock & tactile snap-detent constants
    # (shared source of truth with ServoMountClamp).
    DOVETAIL_X_IN: float = 7.9        # nominal rail inner X (leaves >= 0.95 mm inner wall to X=6.8)
    DOVETAIL_X_NECK: float = 9.3      # nominal rail outer X at neck (1.40 mm neck width)
    DOVETAIL_X_WIDE: float = 10.5     # nominal rail outer X at Z >= 2.0 (wall >= 1.35 mm at Y<=2.4, >= 0.92 mm at Y=4.2)
    DOVETAIL_NECK_LAND_Z: float = 0.8 # 4 x 0.20 mm layers vertical neck (avoids 45 deg razor lip on Z=0)
    DOVETAIL_BEVEL_Z: float = 1.2     # Z=0.8 -> 2.0 (10.5 - 9.3 = 1.2 mm -> exact 45 deg self-supporting bevel)
    DOVETAIL_RAIL_HEIGHT: float = 4.6 # nominal rail Z height (leaves solid roof below Z=6.1 side CB)
    DOVETAIL_SLOT_Y_END: float = 1.3  # blind forward stop (3.88 mm radial wall to collar, +0.4 mm behind Y=+0.9)
    DOVETAIL_RAIL_Y_END: float = 1.5  # rail front tip (0.20 mm axial clearance to blind slot end)
    DOVETAIL_LIP_Y_END: float = 4.2   # trims Base outer slot lip cleanly before R=4.0 corner thins (< 0.90 mm)
    DETENT_RECESS_Y_MIN: float = 1.7
    DETENT_RECESS_Y_MAX: float = 2.8
    DETENT_RECESS_Z_MIN: float = 2.0
    DETENT_RECESS_Z_MAX: float = 4.4
    DETENT_RECESS_DEPTH: float = 0.30

    # Bottom screw hole (visible from open cavity bottom)
    BOTTOM_SCREW_Y: float = -14.3  # Y centre of the countersunk screw hole
    BOTTOM_SCREW_R: float = 0.80    # bore radius
    BOTTOM_SCREW_CS_R: float = 1.43 # countersink entry radius at Z = 0
    BOTTOM_SCREW_CS_DEPTH: float = 0.50  # countersink depth
    BOTTOM_SCREW_DEPTH: float = 9.0  # total bore depth

    TOP_PLATE_Z: float = 13.2   # Z=32 in STEP (32 − 18.8)
    ARM_INNER_X: float = 6.8    # Inner X boundary of the clamp side-arms

    # Four Technic pin holes at LEGO-pitch positions
    TOP_PIN_POSITIONS: tuple = (
        ( 8.0,   2.4),
        (-8.0,   2.4),
        ( 8.0, -13.6),
        (-8.0, -13.6),
    )

    def __init__(
        self,
        outer_size: float = OUTER_SIZE,
        total_height: float = TOTAL_HEIGHT,
        corner_r: float = CORNER_R,
        cavity_depth: float = CAVITY_DEPTH,
        cavity_half_x: float = CAVITY_HALF_X,
        cavity_front_y: float = CAVITY_FRONT_Y,
        cavity_back_y: float = CAVITY_BACK_Y,
        cavity_corner_r: float = CAVITY_CORNER_R,
        servo_center_y: float = SERVO_CENTER_Y,
        collar_r: float = COLLAR_R,
        gear_boss_r: float = GEAR_BOSS_R,
        gear_boss_y_offset: float = GEAR_BOSS_Y_OFFSET,
        pin_hole_r: float = PIN_HOLE_R,
        pin_hole_ys: tuple = PIN_HOLE_YS,
        pin_hole_z: float = PIN_HOLE_Z,
        pin_recess_depth: float = PIN_RECESS_DEPTH,
        shaft_hole_r: float = SHAFT_HOLE_R,
        top_plate_z: float = TOP_PLATE_Z,
        arm_inner_x: float = ARM_INNER_X,
        top_pin_positions: tuple = TOP_PIN_POSITIONS,
        profile: ProfileSpec = None,
    ):
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.outer_size = outer_size
        self.total_height = total_height
        self.corner_r = corner_r
        self.cavity_depth = cavity_depth
        self.cavity_half_x = cavity_half_x
        self.cavity_front_y = cavity_front_y
        self.cavity_back_y = cavity_back_y
        self.cavity_corner_r = cavity_corner_r
        self.servo_center_y = servo_center_y
        self.collar_r = collar_r
        self.gear_boss_r = gear_boss_r
        self.gear_boss_y_offset = gear_boss_y_offset
        self.pin_hole_r = pin_hole_r
        self.pin_hole_ys = pin_hole_ys
        self.pin_hole_z = pin_hole_z
        self.pin_recess_depth = pin_recess_depth
        self.shaft_hole_r = shaft_hole_r
        self.top_plate_z = top_plate_z
        self.arm_inner_x = arm_inner_x
        self.top_pin_positions = top_pin_positions

        if self.outer_size <= 0.0:
            raise ValueError(f"outer_size must be > 0, got {self.outer_size}")
        if self.corner_r < 0.0 or 2.0 * self.corner_r >= self.outer_size:
            raise ValueError(
                f"corner_r ({self.corner_r}) must lie in [0, outer_size/2)"
            )
        if self.total_height <= self.SPRING_CEILING_Z:
            raise ValueError(
                f"total_height ({self.total_height}) must be > SPRING_CEILING_Z ({self.SPRING_CEILING_Z})"
            )
        if not (0.0 < self.top_plate_z < self.total_height):
            raise ValueError(
                f"top_plate_z ({self.top_plate_z}) must lie in (0, total_height={self.total_height})"
            )
        clr_xy = self.profile.slip.radial
        if self.DOVETAIL_X_IN - clr_xy <= self.arm_inner_x:
            raise ValueError(
                f"dovetail inner wall ({self.DOVETAIL_X_IN - clr_xy:.2f}) must exceed "
                f"arm_inner_x ({self.arm_inner_x})"
            )
        if self.DOVETAIL_X_WIDE + clr_xy + self.DETENT_RECESS_DEPTH >= self._half:
            raise ValueError(
                f"outer_size ({self.outer_size}) too small for dovetail + detent recess "
                f"(reaches X={self.DOVETAIL_X_WIDE + clr_xy + self.DETENT_RECESS_DEPTH:.2f} >= {self._half:.2f})"
            )
        rear_y = self.servo_center_y + self._half
        if not (self.DOVETAIL_SLOT_Y_END < self.DOVETAIL_LIP_Y_END < rear_y):
            raise ValueError(
                f"rear_y ({rear_y:.2f}) must exceed DOVETAIL_LIP_Y_END ({self.DOVETAIL_LIP_Y_END})"
            )
        mouth_chamfer = self.SIDE_PIN_MOUTH_CHAMFER if self.corner_r > 0.0 else 0.0
        side_cb_bottom_z = (
            self.pin_hole_z
            - (TECHNIC_PIN_CB_DIAMETER / 2.0 + self.SIDE_PIN_TEARDROP_CAP_OFFSET + mouth_chamfer)
        )
        if self.dovetail_slot_top_z >= side_cb_bottom_z:
            raise ValueError(
                f"dovetail_slot_top_z ({self.dovetail_slot_top_z:.2f}) collides with "
                f"side pin counterbore bottom Z ({side_cb_bottom_z:.2f})"
            )

        self._solid: Solid = self._build()

    # ── helpers ─────────────────────────────────────────────────────────────

    @property
    def _half(self) -> float:
        return self.outer_size / 2.0   # 12.0

    @property
    def dovetail_slot_top_z(self) -> float:
        """Top Z of the horizontal dovetail slot in assembled coordinates.

        Applies ``profile.slip.axial`` above ``DOVETAIL_RAIL_HEIGHT`` (4.6 mm)
        and snaps upward to the 0.20 mm FDM layer grid for FDM profiles
        (4.80 mm under ``fdm_standard``, 5.00 mm under ``petg``).
        """
        raw = self.DOVETAIL_RAIL_HEIGHT + self.profile.slip.axial
        if self.profile.process == "fdm":
            return round(math.ceil(raw / 0.2 - 1e-9) * 0.2, 4)
        return round(raw, 4)

    # ── build pipeline ───────────────────────────────────────────────────────

    def _build(self) -> Solid:
        part = self._outer_shell()
        part = self._cut_shaft_hole(part)
        part = self._cut_servo_cavity(part)
        part = self._cut_pin_holes(part)
        part = self._cut_bottom_screw(part)
        part = self._cut_top_holes(part)
        part = self._cut_clamp_lock(part)

        assert part.solid_count == 1, "Expected single solid, got multiple pieces"
        return part

    # ── 1. Outer shell ───────────────────────────────────────────────────────

    def _outer_shell(self) -> Solid:
        """Full-height 24 x 24 mm shell with R = corner_r fillets on all 4 vertical corners."""
        return rounded_box_b123d(
            self.outer_size,
            self.outer_size,
            self.total_height,
            self.corner_r,
            center=(0.0, self.servo_center_y, 0.0),
        )

    # ── 2. Open-bottom servo cavity ──────────────────────────────────────────

    def _cut_servo_cavity(self, part: Solid) -> Solid:
        """Use the SG90 reference model to precisely cut the main cavity.

        This inherently cuts the correct footprint, offset, and collar/gear boss voids.
        """
        servo_ref = Sg90Servo()

        # The servo's tabs rest flush against Z=0 of this mount.
        # So we align servo's Z=0 to mount's Z: -(tabZ + tabThickness)
        z_shift = -(servo_ref.tab_z_bottom + servo_ref.tab_thickness)

        # Default ``Sg90Servo`` is constructed with ``cutter_clearance=0.2``
        # (the historical default); the new ``to_cutter(profile=None)``
        # signature reads that clearance off ``self.cutter_clearance``.
        servo_cutter = servo_ref.to_cutter().translate((0.0, self.servo_center_y, z_shift))
        return part.cut(servo_cutter)

    # ── 3. LEGO-style pin holes through X side walls ─────────────────────────

    def _cut_pin_holes(self, part: Solid) -> Solid:
        """Cut two FDM-printable truncated-teardrop Technic pin holes per X side (1 stud deep, outer CB only)."""
        h = self._half   # 12.0
        hz = self.pin_hole_z

        # Outer counterbore only ("entry") prevents scarring the inner servo collar cavity.
        # Truncated teardrop (+Y apex) + 0.20 mm corner-fillet mouth chamfer eliminate OH3/C2.
        mouth_chamfer = self.SIDE_PIN_MOUTH_CHAMFER if self.corner_r > 0.0 else 0.0
        cutter = _build_side_pin_cutter(
            self.profile,
            cap_offset=self.SIDE_PIN_TEARDROP_CAP_OFFSET,
            mouth_chamfer=mouth_chamfer,
        )
        # Rotate local +Y (teardrop apex) before orient_to_*_x so the flat roof points
        # along -Z_asm (+Z_print, UP during upside-down printing).
        cutter_neg = cutter.rotate("Z", -90.0)
        cutter_pos = cutter.rotate("Z", 90.0)

        for y in self.pin_hole_ys:
            part = part.cut(orient_to_neg_x(cutter_neg, -h, y, hz))
            part = part.cut(orient_to_pos_x(cutter_pos, h, y, hz))
        return part

    # ── 4. Shaft bore + boss clearance ───────────────────────────────────────

    def _cut_shaft_hole(self, part: Solid) -> Solid:
        """Cut clearance void for the servo saver spring + shaft."""
        bd = require_build123d("ServoMountBase")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        cy = self.servo_center_y

        # Spring pocket: OD 10.0 mm spring / R = 4.95 mm cam & washer with clearance.
        # Shaft.OUTER_R = 5.00 mm -> spring_r = 5.15 mm (0.20 mm radial clearance to cam/washer).
        spring_r = Shaft.OUTER_R + 0.15

        # Start inside the servo cavity (Z = 8.0) up to the 20.20 mm ceiling
        # (1.00 mm = 5 layers below TOTAL_HEIGHT = 21.20 mm).
        spring_clearance = Solid.from_native(
            bd.Pos(0.0, cy, 8.0)
            * bd.Cylinder(radius=spring_r, height=self.SPRING_CEILING_Z - 8.0, align=align_min)
        )
        part = part.cut(spring_clearance)

        # Ceiling clearance bore for the R = 3.60 mm ShaftBody barrel to exit cleanly
        # through the top plate (Z = 20.1 to Z = 21.3; R = 3.75 mm leaves 1.70-1.80 mm
        # wall to the four surrounding top Technic axle holes).
        ceiling_clearance = Solid.from_native(
            bd.Pos(0.0, cy, self.SPRING_CEILING_Z - 0.1)
            * bd.Cylinder(
                radius=self.SHAFT_EXIT_R,
                height=(self.total_height + 0.1) - (self.SPRING_CEILING_Z - 0.1),
                align=align_min,
            )
        )
        return part.cut(ceiling_clearance)

    # ── 5. Bottom screw hole ─────────────────────────────────────────────────

    def _cut_bottom_screw(self, part: Solid) -> Solid:
        """Countersunk Ø 1.6 mm screw hole in the solid bottom face (≈ 46° head)."""
        cutter = _build_countersunk_screw_cutter(
            bore_r=self.BOTTOM_SCREW_R,
            bore_depth=self.BOTTOM_SCREW_DEPTH,
            cs_r=self.BOTTOM_SCREW_CS_R,
            cs_depth=self.BOTTOM_SCREW_CS_DEPTH,
            center=(0.0, self.BOTTOM_SCREW_Y, 0.0),
        )
        return part.cut(cutter)

    # ── 6. Cut top plate Technic holes ───────────────────────────────────────

    def _cut_top_holes(self, part: Solid) -> Solid:
        """4 pin holes at LEGO-grid corners + 4 axle holes at mid-edges, top face."""
        bd = require_build123d("ServoMountBase")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        z0 = self.top_plate_z
        depth = self.total_height - z0

        # Overcut past Z = total_height (waste air) to eliminate coincident top-face artifacts.
        # Keep BOTH counterbores intact (blind-end Z_asm=13.2..14.2 locks a 1-stud LEGO pin barb
        # with an upward-facing 90 deg shoulder in print orientation) and 45 deg chamfer ONLY the
        # bed-opening ("far") counterbore to eliminate all 4 OH5 annular ceilings.
        axle_cutter = TechnicAxleHole(depth=depth + 1.0, profile=self.profile).to_cutter()
        base_pin = TechnicPinHole.standard(
            depth=depth,
            profile=self.profile,
            counterbore_ends="both",
            counterbore_chamfer="far",
        ).to_cutter()
        top_cb_overcut = Solid.from_native(
            bd.Pos(0.0, 0.0, depth)
            * bd.Cylinder(
                radius=TECHNIC_PIN_CB_DIAMETER / 2.0,
                height=2.0,
                align=align_min,
            )
        )
        pin_cutter = base_pin.union(top_cb_overcut)

        cy = self.servo_center_y
        axle_positions = (
            (0.0, cy + STUD_PITCH),
            (0.0, cy - STUD_PITCH),
            (-STUD_PITCH, cy),
            (STUD_PITCH, cy),
        )

        for x, y in self.top_pin_positions:
            part = part.cut(pin_cutter.translate((x, y, z0)))
        for x, y in axle_positions:
            part = part.cut(axle_cutter.translate((x, y, z0)))
        return part

    # ── 7. 45 deg horizontal Y-dovetail slots + tactile snap-detent recesses ─

    def _cut_clamp_lock(self, part: Solid) -> Solid:
        """Cut symmetric 45 deg horizontal Y-dovetail slots and snap-detent recesses.

        Slots run horizontally along +Y from the blind stop at ``Y = 1.3 mm``
        to the clean outer lip termination at ``Y = 4.2 mm`` (where the outer
        wall behind ``R = 4.0 mm`` remains ``>= 0.92 mm`` in PETG / ``>= 1.02 mm``
        in FDM — eliminating any rear-corner knife-edge sliver). Behind
        ``Y = 4.2 mm`` in the slot Z band ``[0, dovetail_slot_top_z]``, the outer
        corner is relieved flush to ``X_in`` so only the inner pillar wall runs
        back to ``Y = 6.4 mm``. When printed upside-down (:meth:`print_solid`),
        the ``Z_asm = 0.8 -> 2.0 mm`` flare (above the 4-layer ``0.80 mm``
        vertical neck land) becomes an exact 45 deg self-supporting overhang,
        ``Z_asm = dovetail_slot_top_z`` becomes an upward-facing floor (zero
        bridge required), and the 45 deg pyramidal detent recess has zero faces
        exceeding 45 deg.
        """
        bd = require_build123d("ServoMountBase")
        clr_xy = self.profile.slip.radial
        x_in = self.DOVETAIL_X_IN - clr_xy
        x_neck = self.DOVETAIL_X_NECK + clr_xy
        x_wide = self.DOVETAIL_X_WIDE + clr_xy
        z_land = self.DOVETAIL_NECK_LAND_Z
        z_bevel_top = z_land + self.DOVETAIL_BEVEL_Z
        z_top = self.dovetail_slot_top_z
        y_start = self.DOVETAIL_SLOT_Y_END
        y_lip_end = self.DOVETAIL_LIP_Y_END
        # Extend well past rear (+Y) outer wall into waste air for clean boolean exit.
        rear_y = self.servo_center_y + self._half
        slot_len_y = (rear_y - y_start) + 2.0
        bottom_overcut = 0.5  # waste air below Z = 0.0

        # Explicit 3D polygon on Y = y_start extruded in +Y (immune to Plane.XZ -Y normal).
        slot_pts = [
            (x_in, y_start, -bottom_overcut),
            (x_neck, y_start, -bottom_overcut),
            (x_neck, y_start, z_land),
            (x_wide, y_start, z_bevel_top),
            (x_wide, y_start, z_top),
            (x_in, y_start, z_top),
        ]
        slot_right = Solid.from_native(
            bd.extrude(
                bd.Face(bd.Wire.make_polygon(slot_pts, close=True)),
                amount=slot_len_y,
                dir=(0.0, 1.0, 0.0),
            )
        )

        # Tactile snap-detent recess on outer vertical slot wall (45 deg frustum).
        # Overcut 0.30 mm inboard into slot void to avoid coincident-face boolean seams.
        detent_right = _frustum_x_b123d(
            bd,
            x_back=x_wide - 0.30,
            x_base=x_wide,
            x_tip=x_wide + self.DETENT_RECESS_DEPTH,
            y_min=self.DETENT_RECESS_Y_MIN,
            y_max=self.DETENT_RECESS_Y_MAX,
            z_min=self.DETENT_RECESS_Z_MIN,
            z_max=self.DETENT_RECESS_Z_MAX,
        )

        # Trim the outer corner lip cleanly at Y = DOVETAIL_LIP_Y_END (4.2 mm) in the
        # slot Z band [0, z_top] so the wall never feathers to zero against the R=4.0 arc.
        lip_trim_right = Solid.from_native(
            bd.Pos(x_in, y_lip_end, -bottom_overcut)
            * bd.Box(
                (self._half + 2.0) - x_in,
                (rear_y + 2.0) - y_lip_end,
                z_top + bottom_overcut,
                align=(bd.Align.MIN, bd.Align.MIN, bd.Align.MIN),
            )
        )

        cutter_right = slot_right.union(detent_right).union(lip_trim_right)
        cutter_left = Solid.from_native(
            bd.mirror(bd.Solid(cutter_right.to_ocp()), about=bd.Plane.YZ)
        )

        part = part.cut(cutter_right)
        part = part.cut(cutter_left)
        return part

    @property
    def solid(self) -> Solid:
        """Assembled upright solid (``Z = 0`` tab underside, ``Z = 21.2`` top LEGO face)."""
        return self._solid

    def print_solid(self) -> Solid:
        """Bed-ready upside-down print solid (flat top LEGO face on ``Z = 0``)."""
        return self._solid.rotate("X", 180.0).translate((0.0, 0.0, self.total_height))

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a default ServoMountBase + matched ServoMountClamp."""
        base = cls(**kwargs)
        clamp = ServoMountClamp(
            outer_x=base.outer_size / 2,
            arm_inner_x=base.arm_inner_x,
            profile=base.profile,
        )
        return [
            (base.solid,  "ServoMountBase",  "royalblue"),
            (clamp.solid, "ServoMountClamp", "gold"),
        ]


class ServoMountClamp:
    """Support-free, glue-free locking clamp arm for :class:`ServoMountBase`.

    This U-shaped rear clamp slides horizontally along ``-Y`` into
    :class:`ServoMountBase`'s symmetric 45 deg dovetail slots, locks axially
    against vertical spring thrust (``±Z``) without glue, clicks into place via
    dual compliant tactile snap-detent bumps, wraps concentrically around
    :class:`ServoMountBase`'s ``R = 4.0 mm`` rounded rear corners without thin
    feathered tips, and captures the rear SG90 / A370 servo mounting tab via a
    45 deg countersunk screw bore at ``(0.0, 13.5, 0.0)`` inside a broad
    ``R = 9.5 mm`` curved rear tail.

    Print orientation
    -----------------
    ``.solid`` sits flat on its bottom face (``Z = 0.0``) ready for support-free
    FDM printing (``0.000 mm^2`` non-bridge overhangs in C1, zero C2 ceilings,
    passing C3 wall thickness, zero C3b small holes, and zero C5 islands).

    Parameters
    ----------
    outer_x : float
        Outer half-width of the clamp in X (mm). Default 12.0.
    arm_inner_x : float
        Inner half-width clearing the protruding SG90/A370 servo body (mm).
        Default 6.8.
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via
        :func:`~vibe_cading.print_settings.resolve_profile` for the concentric
        rear-corner wrap clearance ``gap = profile.slip.radial``. Defaults to
        ``None`` (active profile).
    rear_corner_r : float
        Curved rear tail corner radius at ``Y = +16.8 mm`` (mm). Default 9.5
        (matching :attr:`ServoMountOnePiece.REAR_CORNER_R`).
    """

    REAR_CORNER_R: float = 9.5
    REAR_Y_MAX: float = 16.8
    CLAMP_HEIGHT: float = 6.0
    INNER_CUTOUT_Y: float = 11.1
    BASE_REAR_Y: float = ServoMountBase.SERVO_CENTER_Y + ServoMountBase.OUTER_SIZE / 2.0  # 6.4
    BASE_CORNER_R: float = ServoMountBase.CORNER_R  # 4.0
    # Trims the concentric corner wrap back so the outer wing shoulder stays sturdy
    # (>= 1.50 mm wide, zero feather edge, zero unprintable crevice to the rail).
    FRONT_SHOULDER_Y: float = 5.75

    # Horizontal 45 deg dovetail rail & tactile snap-detent bump constants
    DOVETAIL_TIP_CHAMFER: float = 0.4
    DOVETAIL_B1_CHAMFER: float = 0.20  # 1-layer 45 deg bed-edge elephant's-foot relief on rail neck
    DETENT_BUMP_Y_MIN: float = 1.9
    DETENT_BUMP_Y_MAX: float = 2.6
    DETENT_BUMP_Z_MIN: float = 2.2
    DETENT_BUMP_Z_MAX: float = 4.2
    DETENT_BUMP_DEPTH: float = 0.20

    # Rear servo-tab countersunk screw hole at Z = 0.0 (exact 45 deg, 3 x 0.20 mm layers)
    REAR_SCREW_Y: float = 13.5
    REAR_SCREW_R: float = 0.80
    REAR_SCREW_CS_R: float = 1.40
    REAR_SCREW_CS_DEPTH: float = 0.60

    def __init__(
        self,
        outer_x: float = 12.0,
        arm_inner_x: float = 6.8,
        profile: ProfileSpec = None,
        rear_corner_r: float = REAR_CORNER_R,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.outer_x = outer_x
        self.arm_inner_x = arm_inner_x
        self.rear_corner_r = rear_corner_r
        self.hole_x = (self.outer_x + self.arm_inner_x) / 2.0

        if self.outer_x <= self.arm_inner_x:
            raise ValueError(
                f"outer_x ({self.outer_x}) must be > arm_inner_x ({self.arm_inner_x})"
            )
        if self.arm_inner_x >= ServoMountBase.DOVETAIL_X_IN:
            raise ValueError(
                f"arm_inner_x ({self.arm_inner_x}) must be < DOVETAIL_X_IN ({ServoMountBase.DOVETAIL_X_IN})"
            )
        min_outer_x = ServoMountBase.DOVETAIL_X_WIDE + self.DETENT_BUMP_DEPTH
        if self.outer_x <= min_outer_x:
            raise ValueError(
                f"outer_x ({self.outer_x}) must be > dovetail + detent outer X ({min_outer_x:.2f})"
            )
        if self.rear_corner_r < 0.0 or self.rear_corner_r >= self.outer_x:
            raise ValueError(
                f"rear_corner_r ({self.rear_corner_r}) must lie in [0, outer_x={self.outer_x})"
            )

        self._solid: Solid = self._build()

    def _build_u_body(self, bd) -> Solid:
        """Build the 6.0 mm tall U-body with concentric front corner wrap and curved rear tail."""
        gap = self.profile.slip.radial
        w_out = self.outer_x
        w_in = self.arm_inner_x
        y_base = self.BASE_REAR_Y + gap
        y_max = self.REAR_Y_MAX
        y_inner = self.INNER_CUTOUT_Y
        rear_r = self.rear_corner_r

        # Concentric wrap around ServoMountBase's R = 4.0 rear corner at (cx_wrap, cy_wrap).
        corner_r = min(self.BASE_CORNER_R, max(0.0, w_out - w_in - 0.5))
        cx_wrap = w_out - corner_r
        cy_wrap = self.BASE_REAR_Y - corner_r
        r_wrap = corner_r + gap

        # Keep front shoulder Y at or behind where the wrap arc clears DOVETAIL_X_WIDE so
        # no unprintable micro-crevice forms between the rail and the outer corner wing.
        dx_rail = ServoMountBase.DOVETAIL_X_WIDE - cx_wrap
        if 0.0 < dx_rail < r_wrap:
            y_at_rail = cy_wrap + math.sqrt(r_wrap * r_wrap - dx_rail * dx_rail)
        else:
            y_at_rail = self.FRONT_SHOULDER_Y
        y_shoulder = max(self.FRONT_SHOULDER_Y, y_at_rail)
        if y_shoulder >= y_base - 0.05:
            y_shoulder = y_base
            x_shoulder = cx_wrap
            has_wrap_arc = False
        else:
            dy_sh = y_shoulder - cy_wrap
            dx_sh = math.sqrt(max(0.0, r_wrap * r_wrap - dy_sh * dy_sh))
            x_shoulder = cx_wrap + dx_sh
            has_wrap_arc = dx_sh > 1e-4

        if y_max - rear_r <= y_shoulder + 0.05:
            raise ValueError(
                f"rear_corner_r ({rear_r}) is too large for rear_y_max ({y_max}) "
                f"and front shoulder Y ({y_shoulder:.2f})"
            )

        c45 = math.cos(math.pi / 4.0)
        edges = []

        def _line(p0: tuple[float, float], p1: tuple[float, float]) -> None:
            if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 1e-6:
                edges.append(bd.Edge.make_line((p0[0], p0[1], 0.0), (p1[0], p1[1], 0.0)))

        def _arc(
            p0: tuple[float, float],
            pm: tuple[float, float],
            p1: tuple[float, float],
        ) -> None:
            edges.append(
                bd.Edge.make_three_point_arc(
                    (p0[0], p0[1], 0.0),
                    (pm[0], pm[1], 0.0),
                    (p1[0], p1[1], 0.0),
                )
            )

        # Trace closed CCW perimeter starting from (-w_in, y_inner).
        _line((-w_in, y_inner), (w_in, y_inner))
        _line((w_in, y_inner), (w_in, y_base))
        _line((w_in, y_base), (cx_wrap, y_base))
        if has_wrap_arc:
            theta_sh = math.atan2(y_shoulder - cy_wrap, x_shoulder - cx_wrap)
            theta_mid = 0.5 * (math.pi / 2.0 + theta_sh)
            mid_pos = (
                cx_wrap + r_wrap * math.cos(theta_mid),
                cy_wrap + r_wrap * math.sin(theta_mid),
            )
            _arc((cx_wrap, y_base), mid_pos, (x_shoulder, y_shoulder))
        _line((x_shoulder, y_shoulder), (w_out, y_shoulder))

        if rear_r > 0.0:
            _line((w_out, y_shoulder), (w_out, y_max - rear_r))
            _arc(
                (w_out, y_max - rear_r),
                (w_out - rear_r + rear_r * c45, y_max - rear_r + rear_r * c45),
                (w_out - rear_r, y_max),
            )
            _line((w_out - rear_r, y_max), (-w_out + rear_r, y_max))
            _arc(
                (-w_out + rear_r, y_max),
                (-w_out + rear_r - rear_r * c45, y_max - rear_r + rear_r * c45),
                (-w_out, y_max - rear_r),
            )
            _line((-w_out, y_max - rear_r), (-w_out, y_shoulder))
        else:
            _line((w_out, y_shoulder), (w_out, y_max))
            _line((w_out, y_max), (-w_out, y_max))
            _line((-w_out, y_max), (-w_out, y_shoulder))

        _line((-w_out, y_shoulder), (-x_shoulder, y_shoulder))
        if has_wrap_arc:
            mid_neg = (-mid_pos[0], mid_pos[1])
            _arc((-x_shoulder, y_shoulder), mid_neg, (-cx_wrap, y_base))
        _line((-cx_wrap, y_base), (-w_in, y_base))
        _line((-w_in, y_base), (-w_in, y_inner))

        face = bd.Face(bd.Wire(edges))
        return Solid.from_native(bd.extrude(face, amount=self.CLAMP_HEIGHT, dir=(0.0, 0.0, 1.0)))

    def _build_dovetail_rail_right(self, bd) -> Solid:
        """Build the +X 45 deg horizontal dovetail rail with tip lead-in, B1 relief & detent bump."""
        x_in = ServoMountBase.DOVETAIL_X_IN
        x_neck = ServoMountBase.DOVETAIL_X_NECK
        x_wide = ServoMountBase.DOVETAIL_X_WIDE
        z_land = ServoMountBase.DOVETAIL_NECK_LAND_Z
        z_bevel_top = z_land + ServoMountBase.DOVETAIL_BEVEL_Z
        z_rail = ServoMountBase.DOVETAIL_RAIL_HEIGHT
        y_tip = ServoMountBase.DOVETAIL_RAIL_Y_END
        c = self.DOVETAIL_TIP_CHAMFER
        b1 = self.DOVETAIL_B1_CHAMFER
        y_ch = y_tip + c
        # Anchor well inside the solid U-body side arm for a seamless boolean union.
        y_anchor = 8.0

        # 3-section ruled loft: shrunk tip -> full cross-section -> U-body anchor.
        # Includes a 0.20 mm x 45 deg B1 elephant's-foot chamfer on both bottom neck
        # edges (Z = 0.0 -> 0.20), a vertical neck up to Z = 0.80, and an exact 45 deg
        # flare from Z = 0.80 -> 2.00; every tip face sits <= 45 deg (bevel tip 35.3 deg).
        tip_pts = [
            (x_in + c + b1, y_tip, 0.0),
            (x_neck - c - b1, y_tip, 0.0),
            (x_neck - c, y_tip, b1),
            (x_neck - c, y_tip, z_land),
            (x_wide - c, y_tip, z_bevel_top),
            (x_wide - c, y_tip, z_rail - c),
            (x_in + c, y_tip, z_rail - c),
            (x_in + c, y_tip, b1),
        ]
        full_ch_pts = [
            (x_in + b1, y_ch, 0.0),
            (x_neck - b1, y_ch, 0.0),
            (x_neck, y_ch, b1),
            (x_neck, y_ch, z_land),
            (x_wide, y_ch, z_bevel_top),
            (x_wide, y_ch, z_rail),
            (x_in, y_ch, z_rail),
            (x_in, y_ch, b1),
        ]
        full_anchor_pts = [
            (x_in + b1, y_anchor, 0.0),
            (x_neck - b1, y_anchor, 0.0),
            (x_neck, y_anchor, b1),
            (x_neck, y_anchor, z_land),
            (x_wide, y_anchor, z_bevel_top),
            (x_wide, y_anchor, z_rail),
            (x_in, y_anchor, z_rail),
            (x_in, y_anchor, b1),
        ]
        f_tip = bd.Face(bd.Wire.make_polygon(tip_pts, close=True))
        f_ch = bd.Face(bd.Wire.make_polygon(full_ch_pts, close=True))
        f_anchor = bd.Face(bd.Wire.make_polygon(full_anchor_pts, close=True))
        rail = Solid.from_native(bd.loft([f_tip, f_ch, f_anchor], ruled=True))

        # Compliant tactile snap-detent bump (45 deg frustum, embedded 0.20 mm inside rail).
        detent = _frustum_x_b123d(
            bd,
            x_back=x_wide - 0.20,
            x_base=x_wide,
            x_tip=x_wide + self.DETENT_BUMP_DEPTH,
            y_min=self.DETENT_BUMP_Y_MIN,
            y_max=self.DETENT_BUMP_Y_MAX,
            z_min=self.DETENT_BUMP_Z_MIN,
            z_max=self.DETENT_BUMP_Z_MAX,
        )
        return rail.union(detent)

    def _build_side_cheek_right(self, bd) -> Solid:
        """Build the +X lower outer cheek (Z = 0 -> DOVETAIL_RAIL_HEIGHT) closing the side-wall gap.

        ``ServoMountBase`` relieves its outer slot lip behind ``Y = DOVETAIL_LIP_Y_END``
        (``4.20 mm``) below ``dovetail_slot_top_z``, whereas the full-height
        ``6.0 mm`` clamp U-body starts at ``Y = FRONT_SHOULDER_Y`` (``5.75 mm``)
        to clear Base's upper ``R = 4.0 mm`` corner. This ``4.60 mm`` tall cheek
        bridges ``Y = DOVETAIL_LIP_Y_END + slip.radial`` back into the U-body's
        straight outer wall (tucking cleanly under Base's upper corner roof with
        zero interference along the slide path) and eliminates the exposed
        ``~1.55 mm`` side-wall notch without changing ``ServoMountBase``.
        """
        gap = self.profile.slip.radial
        # Anchor inboard inside the dovetail rail neck so the rail's inner X=7.90
        # face and 0.20 mm B1 bed chamfer remain continuous and undisturbed.
        x_in = ServoMountBase.DOVETAIL_X_IN + self.DOVETAIL_B1_CHAMFER
        x_out = self.outer_x
        y_front = ServoMountBase.DOVETAIL_LIP_Y_END + gap
        # Keep the rear anchor on the U-body's straight outer wall (never past
        # where the rear_corner_r tail arc begins at REAR_Y_MAX - rear_corner_r).
        y_back = min(self.REAR_Y_MAX - self.rear_corner_r, self.BASE_REAR_Y + 0.5)
        z_height = ServoMountBase.DOVETAIL_RAIL_HEIGHT

        # 45 deg vertical bevel at the front-outer corner blends flush with Base's
        # R = 4.0 rear corner arc at Y = DOVETAIL_LIP_Y_END (X = 11.57 mm).
        corner_r = min(self.BASE_CORNER_R, max(0.0, x_out - self.arm_inner_x - 0.5))
        dy_lip = ServoMountBase.DOVETAIL_LIP_Y_END - (self.BASE_REAR_Y - corner_r)
        if corner_r > 0.0 and 0.0 < dy_lip < corner_r:
            x_base_at_lip = (x_out - corner_r) + math.sqrt(
                corner_r * corner_r - dy_lip * dy_lip
            )
            ch_front = max(
                0.0,
                min(x_out - x_base_at_lip, x_out - x_in - 0.5, y_back - y_front - 0.5),
            )
        else:
            ch_front = 0.0

        pts = [(x_in, y_front, 0.0)]
        if ch_front > 1e-4:
            pts.append((x_out - ch_front, y_front, 0.0))
            pts.append((x_out, y_front + ch_front, 0.0))
        else:
            pts.append((x_out, y_front, 0.0))
        pts.extend([(x_out, y_back, 0.0), (x_in, y_back, 0.0)])

        face = bd.Face(bd.Wire.make_polygon(pts, close=True))
        return Solid.from_native(
            bd.extrude(face, amount=z_height, dir=(0.0, 0.0, 1.0))
        )

    def _build(self) -> Solid:
        bd = require_build123d("ServoMountClamp")
        clamp = self._build_u_body(bd)

        rail_right = self._build_dovetail_rail_right(bd)
        cheek_right = self._build_side_cheek_right(bd)
        side_right = rail_right.union(cheek_right)
        side_left = Solid.from_native(
            bd.mirror(bd.Solid(side_right.to_ocp()), about=bd.Plane.YZ)
        )
        clamp = clamp.union(side_right)
        clamp = clamp.union(side_left)

        # 45 deg countersunk rear servo-tab screw hole at (0.0, 13.5, 0.0).
        # Overcut 0.10 mm past CLAMP_HEIGHT into waste air so the through-bore exits cleanly.
        tab_cutter = _build_countersunk_screw_cutter(
            bore_r=self.REAR_SCREW_R,
            bore_depth=self.CLAMP_HEIGHT + 0.1,
            cs_r=self.REAR_SCREW_CS_R,
            cs_depth=self.REAR_SCREW_CS_DEPTH,
            center=(0.0, self.REAR_SCREW_Y, 0.0),
        )
        clamp = clamp.cut(tab_cutter)

        assert clamp.solid_count == 1, "Expected single solid, got multiple pieces"
        return clamp

    @property
    def solid(self) -> Solid:
        """Print-ready & assembled clamp solid (bottom face flat on ``Z = 0.0``)."""
        return self._solid


class ServoMountAssembly:
    """Assembled 2-piece support-free, glue-free SG90 / A370 servo mount.

    Composes :class:`ServoMountBase` and :class:`ServoMountClamp` under a
    shared manufacturing tolerance profile. ``.solid`` exposes the seated
    2-solid assembled compound in upright coordinates (for compatibility with
    visualization and topology checks), while :meth:`print_plate` arranges both
    parts flat on ``Z = 0.0`` in their respective support-free print
    orientations spaced cleanly along ``+Y`` with zero overlap.

    Parameters
    ----------
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via
        :func:`~vibe_cading.print_settings.resolve_profile` and forwarded to
        both :class:`ServoMountBase` and :class:`ServoMountClamp`. Defaults to
        ``None`` (active profile).
    """

    def __init__(self, profile: ProfileSpec = None) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.base = ServoMountBase(profile=self.profile)
        self.clamp = ServoMountClamp(
            outer_x=self.base.outer_size / 2,
            arm_inner_x=self.base.arm_inner_x,
            profile=self.profile,
        )
        self._solid: Solid = self.to_assembly().solid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of upright Base and seated Clamp."""
        asm = Assembly(name="ServoMountAssembly")
        asm.add(
            self.base.solid,
            name="ServoMountBase",
            color="royalblue",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.clamp.solid,
            name="ServoMountClamp",
            color="gold",
            explosion_vector=(0.0, 1.0, 0.0),
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ``(solid, name, color)`` tuples for assembly preview and export."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Assembled 2-solid compound (upright base + seated clamp)."""
        return self._solid

    def print_plate(self, gap: float = 6.0) -> Solid:
        """Return a bed-ready 2-solid compound with both parts flat on ``Z = 0.0``.

        Places :meth:`ServoMountBase.print_solid` (top LEGO face on bed) and
        :attr:`ServoMountClamp.solid` (bottom face on bed) spaced cleanly along
        ``+Y`` by *gap* mm with zero overlap.
        """
        if gap <= 0.0:
            raise ValueError(f"gap must be > 0, got {gap}")
        base_print = self.base.print_solid()
        clamp_print = self.clamp.solid
        bb_base = base_print.bounding_box()
        bb_clamp = clamp_print.bounding_box()
        dy = (bb_base.ymax + gap) - bb_clamp.ymin
        return Solid.compound((base_print, clamp_print.translate((0.0, dy, 0.0))))


class ServoMountOnePiece:
    """One-piece, glue-free SG90 / Spektrum A370 LEGO Technic servo mount.

    Combines :class:`ServoMountBase` and :class:`ServoMountClamp` into a single
    monolithic ``24.0 x 34.4 x 21.2 mm`` shell whose upper ``24.0 x 24.0 mm``
    LEGO block has all 4 vertical corners rounded (``R = 4.0 mm``, concentric
    with all 4 top corner Technic pin holes) and transitions via a ruled
    ``<= 45 deg`` self-supporting rear buttress from ``(Y = +6.4, Z = 17.4)``
    down to the curved ``R = 9.5 mm`` rear tab block at ``(Y = +16.8, Z = 6.0)``.
    Eliminates dovetail joints, glue, and the cantilevered ``Z = 6.0`` rear
    corner step of the legacy 2-piece mount.

    Print orientation (``.solid``) & DfAM notes
    -------------------------------------------
    Flipped 180 deg around X and shifted to ``Z_print in [0.0, total_height]``:
    the flat top LEGO Technic face (``Z_asm = 21.2``) sits on the build plate
    (``Z_print = 0.0``), the open servo cavity and both countersunk tab screw
    holes open UP (``Z_print = 21.2``), and the ruled ``<= 45 deg`` rear
    buttress rises upward and outward into the curved rear tail with **zero**
    C1 non-bridge overhangs (``0.000 mm^2``), **zero** C2 ceiling failures, and
    **zero** floating islands (C5):

    * **Top 4 corner pin holes (zero OH5 overhangs):** retain BOTH ``1.0 mm``
      counterbores (``counterbore_ends="both"``) so a 1-stud LEGO Technic pin's
      split retention barb clicks into the blind-end counterbore (``Z_asm = 13.2..14.2``,
      ``Z_print = 7.0..8.0``), while applying ``counterbore_chamfer="far"`` on the
      bed-opening top face (``Z_print = 1.0..1.65 mm``) to eliminate all 4 OH5
      annular ceilings.
    * **Horizontal 4 side-wall pin holes (zero OH3 overhangs):** cut with
      ``counterbore_ends="entry", teardrop="truncated"`` (``cap_offset = 0.20 mm``)
      oriented with the flat roof pointing ``+Z_print`` (``-Z_asm``), plus a local
      ``0.20 mm x 45 deg`` roof mouth chamfer at ``|X| = 11.80 -> 12.00`` clearing
      the ``R = 4.0 mm`` front outer corner arc.
    * **Documented accepted deviation — C3 (front-corner counterbore grazing):**
      the front side pin-hole ``Ø 6.2 mm`` counterbore at ``Y = -13.6`` grazes
      the ``R = 4.0 mm`` outer front corner fillet near ``(±11.0, -16.2)``
      (identical to :class:`ServoMountBase`).

    Assembled orientation (``.assembled_solid()``)
    ----------------------------------------------
    Matches :class:`ServoMountBase` exactly:

    * Shaft axis at ``(X = 0.0, Y = -5.6)``
    * ``Z = 0.0`` is the servo mounting-tab underside plane
    * ``Z = 21.2`` is the flat top LEGO Technic face
    * Outer footprint ``X in [-12.0, +12.0]``, ``Y in [-17.6, +16.8]``
      (``24.0 x 34.4 mm``, ``R = 4.0 mm`` front & upper-rear corners,
      ``R = 9.5 mm`` curved rear tail on the ``6.0 mm`` tab block)

    Parameters
    ----------
    outer_size : float
        Outer X width and base square Y span around the shaft (mm). Default 24.0.
    rear_y_max : float
        Outer rear (+Y) face of the monolithic rear tab block in assembled
        coordinates (mm). Default 16.8 (total Y length 34.4 mm).
    total_height : float
        Full height from servo tab underside (``Z = 0``) to flat top LEGO face
        (mm). Default 21.2.
    corner_r : float
        Vertical outer corner fillet radius on the front corners and the upper
        ``24.0 x 24.0 mm`` LEGO block (mm). Default 4.0.
    rear_block_height : float
        Solid Z thickness of the rear servo-tab mounting block at ``rear_y_max``
        (mm). Default 6.0.
    servo_center_y : float
        Y position of the servo shaft axis in assembled coordinates (mm).
        Default -5.6.
    pin_hole_ys : tuple[float, ...]
        Y centres of the side-wall LEGO Technic pin holes (mm).
        Default (2.4, -13.6).
    pin_hole_z : float
        Z height of side-wall LEGO Technic pin hole centres in assembled
        coordinates (mm). Default 9.2.
    top_plate_z : float
        Assembled Z where the 8 mm top LEGO Technic plate begins (mm).
        Default 13.2.
    top_pin_positions : tuple[tuple[float, float], ...]
        ``(x, y)`` centres of the four top-face LEGO Technic pin holes (mm).
        Default ``((8.0, 2.4), (-8.0, 2.4), (8.0, -13.6), (-8.0, -13.6))``.
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via
        :func:`~vibe_cading.print_settings.resolve_profile` and forwarded to
        all LEGO Technic pin and axle hole cutters. Defaults to ``None``
        (active profile).
    rear_corner_r : float | None
        Corner radius on the extended rear tab block at ``rear_y_max`` (mm).
        Defaults to ``None``, which resolves to
        ``max(corner_r, min(REAR_CORNER_R, outer_size / 2 - 0.5))`` when
        ``corner_r > 0`` (``9.5 mm`` at default size) and ``0.0`` when
        ``corner_r == 0``. Must satisfy ``corner_r <= rear_corner_r < outer_size / 2``.
    """

    OUTER_SIZE: float = ServoMountBase.OUTER_SIZE           # 24.0 mm
    REAR_Y_MAX: float = 16.8                                # matches ServoMountClamp +Y face
    TOTAL_HEIGHT: float = ServoMountBase.TOTAL_HEIGHT       # 21.2 mm
    CORNER_R: float = ServoMountBase.CORNER_R               # 4.0 mm (front + upper rear corners)
    REAR_CORNER_R: float = 9.5                              # curved rear tail arch (zero side-CB grazing)
    BUTTRESS_EXTRA_Z: float = 1.0                           # keeps curved-tail corner loft <= 45 deg
    REAR_BLOCK_HEIGHT: float = 6.0                          # matches ServoMountClamp thickness
    SERVO_CENTER_Y: float = ServoMountBase.SERVO_CENTER_Y   # -5.6 mm

    PIN_HOLE_YS: tuple[float, ...] = ServoMountBase.PIN_HOLE_YS  # (2.4, -13.6)
    PIN_HOLE_Z: float = ServoMountBase.PIN_HOLE_Z                # 9.2 mm
    SIDE_PIN_TEARDROP_CAP_OFFSET: float = ServoMountBase.SIDE_PIN_TEARDROP_CAP_OFFSET
    SIDE_PIN_MOUTH_CHAMFER: float = ServoMountBase.SIDE_PIN_MOUTH_CHAMFER

    # Internal servo-saver spring pocket & top shaft exit bore (identical to ServoMountBase)
    SPRING_CEILING_Z: float = ServoMountBase.SPRING_CEILING_Z    # 20.2 mm (1.00 mm = 5-layer roof)
    SHAFT_EXIT_R: float = ServoMountBase.SHAFT_EXIT_R            # 3.75 mm (clears R=3.60 ShaftBody)

    # Front & rear servo tab countersunk screw holes at Z = 0.0
    BOTTOM_SCREW_Y: float = ServoMountBase.BOTTOM_SCREW_Y             # -14.3 mm
    BOTTOM_SCREW_R: float = ServoMountBase.BOTTOM_SCREW_R             # 0.80 mm
    BOTTOM_SCREW_CS_R: float = ServoMountBase.BOTTOM_SCREW_CS_R       # 1.43 mm
    BOTTOM_SCREW_CS_DEPTH: float = ServoMountBase.BOTTOM_SCREW_CS_DEPTH  # 0.50 mm
    BOTTOM_SCREW_DEPTH: float = ServoMountBase.BOTTOM_SCREW_DEPTH     # 9.0 mm
    REAR_SCREW_Y: float = 13.5                                        # 19.1 - 5.6 (matches ServoMountClamp)
    REAR_SCREW_DEPTH: float = 6.0                                     # matches ServoMountClamp

    TOP_PLATE_Z: float = ServoMountBase.TOP_PLATE_Z                   # 13.2 mm
    TOP_PIN_POSITIONS: tuple[tuple[float, float], ...] = ServoMountBase.TOP_PIN_POSITIONS
    TOP_AXLE_POSITIONS: tuple[tuple[float, float], ...] = (
        (0.0, 2.4),
        (0.0, -13.6),
        (-8.0, -5.6),
        (8.0, -5.6),
    )

    def __init__(
        self,
        outer_size: float = OUTER_SIZE,
        rear_y_max: float = REAR_Y_MAX,
        total_height: float = TOTAL_HEIGHT,
        corner_r: float = CORNER_R,
        rear_block_height: float = REAR_BLOCK_HEIGHT,
        servo_center_y: float = SERVO_CENTER_Y,
        pin_hole_ys: tuple[float, ...] = PIN_HOLE_YS,
        pin_hole_z: float = PIN_HOLE_Z,
        top_plate_z: float = TOP_PLATE_Z,
        top_pin_positions: tuple[tuple[float, float], ...] = TOP_PIN_POSITIONS,
        profile: ProfileSpec = None,
        rear_corner_r: float | None = None,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.outer_size = outer_size
        self.rear_y_max = rear_y_max
        self.total_height = total_height
        self.corner_r = corner_r
        if rear_corner_r is None:
            self.rear_corner_r = (
                max(self.corner_r, min(self.REAR_CORNER_R, self.outer_size / 2.0 - 0.5))
                if self.corner_r > 0.0
                else 0.0
            )
        else:
            self.rear_corner_r = rear_corner_r
        self.rear_block_height = rear_block_height
        self.servo_center_y = servo_center_y
        self.pin_hole_ys = pin_hole_ys
        self.pin_hole_z = pin_hole_z
        self.top_plate_z = top_plate_z
        self.top_pin_positions = top_pin_positions

        if self.outer_size <= 0.0:
            raise ValueError(f"outer_size must be > 0, got {self.outer_size}")
        if self.total_height <= self.SPRING_CEILING_Z:
            raise ValueError(
                f"total_height ({self.total_height}) must be > SPRING_CEILING_Z ({self.SPRING_CEILING_Z})"
            )
        if not (0.0 < self.top_plate_z < self.total_height):
            raise ValueError(
                f"top_plate_z ({self.top_plate_z}) must lie in (0, total_height={self.total_height})"
            )
        if self.rear_y_max <= self.base_rear_y:
            raise ValueError(
                f"rear_y_max ({self.rear_y_max}) must be > base_rear_y ({self.base_rear_y})"
            )
        if self.rear_block_height <= 0.0:
            raise ValueError(
                f"rear_block_height must be > 0, got {self.rear_block_height}"
            )
        if self.buttress_top_z > self.total_height + 1e-6:
            raise ValueError(
                f"buttress top Z ({self.buttress_top_z}) exceeds total_height ({self.total_height})"
            )
        if self.corner_r < 0.0 or 2.0 * self.corner_r >= min(self.outer_size, self.outer_length_y):
            raise ValueError(
                f"corner_r ({self.corner_r}) must lie in [0, min(width, length)/2)"
            )
        if self.rear_corner_r < 0.0 or 2.0 * self.rear_corner_r >= self.outer_size:
            raise ValueError(
                f"rear_corner_r ({self.rear_corner_r}) must lie in [0, outer_size/2)"
            )
        if (self.corner_r == 0.0) != (self.rear_corner_r == 0.0):
            raise ValueError(
                "corner_r and rear_corner_r must both be > 0 or both be 0 for uniform loft topology"
            )
        if self.rear_corner_r < self.corner_r:
            raise ValueError(
                f"rear_corner_r ({self.rear_corner_r}) must be >= corner_r ({self.corner_r}) "
                "to keep the ruled rear buttress overhang <= 45 deg"
            )
        if self.front_screw_y - self.BOTTOM_SCREW_CS_R <= self.front_y_min:
            raise ValueError(
                f"front screw countersink (y={self.front_screw_y}, cs_r={self.BOTTOM_SCREW_CS_R}) "
                f"breaks through front_y_min ({self.front_y_min})"
            )
        if self.rear_screw_y + self.BOTTOM_SCREW_CS_R >= self.rear_y_max:
            raise ValueError(
                f"rear screw countersink (y={self.rear_screw_y}, cs_r={self.BOTTOM_SCREW_CS_R}) "
                f"breaks through rear_y_max ({self.rear_y_max})"
            )
        slope_ratio = (self.buttress_top_z - self.rear_block_height) / (
            self.rear_y_max - self.base_rear_y
        )
        rear_slope_z_at_bore = self.buttress_top_z - slope_ratio * (
            (self.rear_screw_y + self.BOTTOM_SCREW_R) - self.base_rear_y
        )
        if rear_slope_z_at_bore <= self.REAR_SCREW_DEPTH:
            raise ValueError(
                f"rear screw bore depth ({self.REAR_SCREW_DEPTH}) breaks through rear "
                f"buttress slope (Z={rear_slope_z_at_bore:.2f} at rear bore edge)"
            )

        self._assembled_solid: Solid = self._build_assembled()
        self._solid: Solid = self._to_print_orientation(self._assembled_solid)

    # ── derived datums ───────────────────────────────────────────────────────

    @property
    def _half(self) -> float:
        return self.outer_size / 2.0  # 12.0

    @property
    def front_y_min(self) -> float:
        """Front (-Y) outer boundary in assembled coordinates (-17.6 mm)."""
        return self.servo_center_y - self._half

    @property
    def base_rear_y(self) -> float:
        """Rear (+Y) face of the upper vertical LEGO block (+6.4 mm)."""
        return self.servo_center_y + self._half

    @property
    def outer_length_y(self) -> float:
        """Full monolithic Y span from front face to rear tab block (34.4 mm)."""
        return self.rear_y_max - self.front_y_min

    @property
    def shell_center_y(self) -> float:
        """Y centre of the monolithic outer shell (-0.4 mm)."""
        return 0.5 * (self.front_y_min + self.rear_y_max)

    @property
    def buttress_top_z(self) -> float:
        """Assembled Z where the ruled rear buttress meets ``base_rear_y`` (17.4 mm default)."""
        extra = self.BUTTRESS_EXTRA_Z if self.rear_corner_r > self.corner_r else 0.0
        return self.rear_block_height + (self.rear_y_max - self.base_rear_y) + extra

    @property
    def front_screw_y(self) -> float:
        """Assembled Y of the front servo-tab screw hole, tracking ``servo_center_y`` (-14.3 mm)."""
        return self.servo_center_y + (self.BOTTOM_SCREW_Y - self.SERVO_CENTER_Y)

    @property
    def rear_screw_y(self) -> float:
        """Assembled Y of the rear servo-tab screw hole, tracking ``servo_center_y`` (+13.5 mm)."""
        return self.servo_center_y + (self.REAR_SCREW_Y - self.SERVO_CENTER_Y)

    @property
    def top_axle_positions(self) -> tuple[tuple[float, float], ...]:
        """Top-face LEGO Technic axle hole centres around ``(0, servo_center_y)``."""
        cy = self.servo_center_y
        return (
            (0.0, cy + STUD_PITCH),
            (0.0, cy - STUD_PITCH),
            (-STUD_PITCH, cy),
            (STUD_PITCH, cy),
        )

    # ── build pipeline ───────────────────────────────────────────────────────

    def _build_assembled(self) -> Solid:
        part = self._outer_shell()
        part = self._cut_shaft_hole(part)
        part = self._cut_servo_cavity(part)
        part = self._cut_pin_holes(part)
        part = self._cut_bottom_screws(part)
        part = self._cut_top_holes(part)

        assert part.solid_count == 1, f"Expected single solid, got {part.solid_count}"
        return part

    def _to_print_orientation(self, assembled: Solid) -> Solid:
        """Flip 180 deg around X and seat the flat top LEGO face on ``Z = 0``."""
        return assembled.rotate("X", 180.0).translate((0.0, 0.0, self.total_height))

    @staticmethod
    def _rounded_rect_face(
        bd,
        width_x: float,
        y_min: float,
        y_max: float,
        front_r: float,
        rear_r: float,
        z: float,
    ):
        """Return an XY rounded-rectangle face on ``Z = z`` with consistent 8-edge wire topology.

        Supports distinct front (``y_min``) and rear (``y_max``) corner radii so the
        ruled buttress loft smoothly morphs from the curved ``R = 9.5 mm`` rear tail
        at ``Z = rear_block_height`` into the ``R = 4.0 mm`` upper LEGO block corners.
        """
        if front_r == 0.0 and rear_r == 0.0:
            y_mid = 0.5 * (y_min + y_max)
            return bd.Plane.XY.offset(z) * bd.Pos(0.0, y_mid) * bd.Rectangle(width_x, y_max - y_min)

        hw = width_x / 2.0
        rf = front_r
        rr = rear_r
        c45 = math.cos(math.pi / 4.0)
        pts = [
            (-hw + rf, y_min),
            (hw - rf, y_min),
            (hw, y_min + rf),
            (hw, y_max - rr),
            (hw - rr, y_max),
            (-hw + rr, y_max),
            (-hw, y_max - rr),
            (-hw, y_min + rf),
        ]
        edges = [
            bd.Edge.make_line((pts[0][0], pts[0][1], z), (pts[1][0], pts[1][1], z)),
            bd.Edge.make_three_point_arc(
                (pts[1][0], pts[1][1], z),
                (hw - rf + rf * c45, y_min + rf - rf * c45, z),
                (pts[2][0], pts[2][1], z),
            ),
            bd.Edge.make_line((pts[2][0], pts[2][1], z), (pts[3][0], pts[3][1], z)),
            bd.Edge.make_three_point_arc(
                (pts[3][0], pts[3][1], z),
                (hw - rr + rr * c45, y_max - rr + rr * c45, z),
                (pts[4][0], pts[4][1], z),
            ),
            bd.Edge.make_line((pts[4][0], pts[4][1], z), (pts[5][0], pts[5][1], z)),
            bd.Edge.make_three_point_arc(
                (pts[5][0], pts[5][1], z),
                (-hw + rr - rr * c45, y_max - rr + rr * c45, z),
                (pts[6][0], pts[6][1], z),
            ),
            bd.Edge.make_line((pts[6][0], pts[6][1], z), (pts[7][0], pts[7][1], z)),
            bd.Edge.make_three_point_arc(
                (pts[7][0], pts[7][1], z),
                (-hw + rf - rf * c45, y_min + rf - rf * c45, z),
                (pts[0][0], pts[0][1], z),
            ),
        ]
        return bd.Face(bd.Wire(edges))

    def _outer_shell(self) -> Solid:
        """Monolithic outer shell with all 4 top corners rounded (``R = corner_r``),
        a curved rear tail (``R = rear_corner_r``) on the ``6.0 mm`` tab block, and
        a ruled ``<= 45 deg`` lofted buttress between ``Z = rear_block_height`` and
        ``Z = buttress_top_z`` (zero overhangs, zero cantilevers, zero supports).
        """
        bd = require_build123d("ServoMountOnePiece")
        sections = [
            self._rounded_rect_face(
                bd,
                self.outer_size,
                self.front_y_min,
                self.rear_y_max,
                self.corner_r,
                self.rear_corner_r,
                0.0,
            ),
            self._rounded_rect_face(
                bd,
                self.outer_size,
                self.front_y_min,
                self.rear_y_max,
                self.corner_r,
                self.rear_corner_r,
                self.rear_block_height,
            ),
            self._rounded_rect_face(
                bd,
                self.outer_size,
                self.front_y_min,
                self.base_rear_y,
                self.corner_r,
                self.corner_r,
                self.buttress_top_z,
            ),
        ]
        if self.total_height > self.buttress_top_z + 1e-6:
            sections.append(
                self._rounded_rect_face(
                    bd,
                    self.outer_size,
                    self.front_y_min,
                    self.base_rear_y,
                    self.corner_r,
                    self.corner_r,
                    self.total_height,
                )
            )
        return Solid.from_native(bd.loft(sections, ruled=True))

    def _cut_shaft_hole(self, part: Solid) -> Solid:
        """Cut clearance void for the servo saver spring pocket and top shaft exit bore."""
        bd = require_build123d("ServoMountOnePiece")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        cy = self.servo_center_y

        spring_r = Shaft.OUTER_R + 0.15  # 5.15 mm
        spring_clearance = Solid.from_native(
            bd.Pos(0.0, cy, 8.0)
            * bd.Cylinder(radius=spring_r, height=self.SPRING_CEILING_Z - 8.0, align=align_min)
        )
        part = part.cut(spring_clearance)

        ceiling_clearance = Solid.from_native(
            bd.Pos(0.0, cy, self.SPRING_CEILING_Z - 0.1)
            * bd.Cylinder(
                radius=self.SHAFT_EXIT_R,
                height=(self.total_height + 0.1) - (self.SPRING_CEILING_Z - 0.1),
                align=align_min,
            )
        )
        return part.cut(ceiling_clearance)

    def _cut_servo_cavity(self, part: Solid) -> Solid:
        """Cut the SG90 / A370 servo body, collar, gear boss, and shaft stub pocket."""
        servo_ref = Sg90Servo()
        z_shift = -(servo_ref.tab_z_bottom + servo_ref.tab_thickness)
        servo_cutter = servo_ref.to_cutter().translate((0.0, self.servo_center_y, z_shift))
        return part.cut(servo_cutter)

    def _cut_pin_holes(self, part: Solid) -> Solid:
        """Cut two FDM-printable truncated-teardrop Technic pin holes per X side (1 stud deep, outer CB only)."""
        h = self._half
        hz = self.pin_hole_z
        # Outer counterbore only ("entry") prevents scarring the inner servo collar cavity.
        # Truncated teardrop (+Y apex) + 0.20 mm corner-fillet mouth chamfer eliminate OH3/C2.
        mouth_chamfer = self.SIDE_PIN_MOUTH_CHAMFER if self.corner_r > 0.0 else 0.0
        cutter = _build_side_pin_cutter(
            self.profile,
            cap_offset=self.SIDE_PIN_TEARDROP_CAP_OFFSET,
            mouth_chamfer=mouth_chamfer,
        )
        # Rotate local +Y (teardrop apex) before orient_to_*_x so the flat roof points
        # along -Z_asm (+Z_print, UP during upside-down printing).
        cutter_neg = cutter.rotate("Z", -90.0)
        cutter_pos = cutter.rotate("Z", 90.0)

        for y in self.pin_hole_ys:
            part = part.cut(orient_to_neg_x(cutter_neg, -h, y, hz))
            part = part.cut(orient_to_pos_x(cutter_pos, h, y, hz))
        return part

    def _cut_bottom_screws(self, part: Solid) -> Solid:
        """Cut both front (-14.3) and rear (+13.5) countersunk servo-tab screw holes at Z = 0."""
        front_cutter = _build_countersunk_screw_cutter(
            bore_r=self.BOTTOM_SCREW_R,
            bore_depth=self.BOTTOM_SCREW_DEPTH,
            cs_r=self.BOTTOM_SCREW_CS_R,
            cs_depth=self.BOTTOM_SCREW_CS_DEPTH,
            center=(0.0, self.front_screw_y, 0.0),
        )
        rear_cutter = _build_countersunk_screw_cutter(
            bore_r=self.BOTTOM_SCREW_R,
            bore_depth=self.REAR_SCREW_DEPTH,
            cs_r=self.BOTTOM_SCREW_CS_R,
            cs_depth=self.BOTTOM_SCREW_CS_DEPTH,
            center=(0.0, self.rear_screw_y, 0.0),
        )
        part = part.cut(front_cutter)
        return part.cut(rear_cutter)

    def _cut_top_holes(self, part: Solid) -> Solid:
        """Cut 4 corner Technic pin holes + 4 mid-edge Technic axle holes on the top face."""
        bd = require_build123d("ServoMountOnePiece")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        z0 = self.top_plate_z
        depth = self.total_height - z0

        # Overcut past Z = total_height (waste air) to eliminate coincident top-face artifacts.
        # Keep BOTH counterbores intact (blind-end Z_asm=13.2..14.2 locks a 1-stud LEGO pin barb
        # with an upward-facing 90 deg shoulder in print orientation) and 45 deg chamfer ONLY the
        # bed-opening ("far") counterbore to eliminate all 4 OH5 annular ceilings.
        axle_cutter = TechnicAxleHole(depth=depth + 1.0, profile=self.profile).to_cutter()
        base_pin = TechnicPinHole.standard(
            depth=depth,
            profile=self.profile,
            counterbore_ends="both",
            counterbore_chamfer="far",
        ).to_cutter()
        top_cb_overcut = Solid.from_native(
            bd.Pos(0.0, 0.0, depth)
            * bd.Cylinder(
                radius=TECHNIC_PIN_CB_DIAMETER / 2.0,
                height=2.0,
                align=align_min,
            )
        )
        pin_cutter = base_pin.union(top_cb_overcut)

        for x, y in self.top_pin_positions:
            part = part.cut(pin_cutter.translate((x, y, z0)))
        for x, y in self.top_axle_positions:
            part = part.cut(axle_cutter.translate((x, y, z0)))
        return part

    # ── public API ───────────────────────────────────────────────────────────

    @property
    def solid(self) -> Solid:
        """Print-ready solid (flat top LEGO face on bed ``Z = 0``, servo cavity UP)."""
        return self._solid

    def assembled_solid(self) -> Solid:
        """Upright assembled solid (``Z = 0`` tab underside, ``Z = 21.2`` top LEGO face)."""
        return self._assembled_solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show ServoMountOnePiece in print-ready orientation (flat top face on bed)."""
        mount = cls(**kwargs)
        return [(mount.solid, "ServoMountOnePiece", "steelblue")]


