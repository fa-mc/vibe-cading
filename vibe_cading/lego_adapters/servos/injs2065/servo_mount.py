# SPDX-License-Identifier: Apache-2.0

"""INJORA INJS2065 (7 kg & PRO) LEGO Technic 2-piece interlocking servo mount.

Provides a **2-piece support-free, glue-free mount**
(:class:`Injs2065ServoMountBase`, :class:`Injs2065ServoMountClamp`,
:class:`Injs2065ServoMountAssembly`) sized for the INJORA INJS2065 7 kg and
INJS2065 PRO 9 kg micro-servos (``23.0 × 13.0 mm`` body, ``6.30–6.35 mm``
upper case above mounting-tab top, ``27.0 mm`` M2 mounting pitch, ``25T``
``Ø 5.9 mm`` output spline).

Coordinate system (assembled upright frame)
-------------------------------------------
* Origin is centred in X, with the box centre Y aligned to the servo shaft
  (``Y = -5.6 mm`` is the shaft axis; the base outer box spans ``24 × 24 mm``,
  ``X in [-12.0, +12.0]``, ``Y in [-17.6, +6.4]``, and the rear clamp/tail
  extends to ``Y = +17.4``).
* ``Z = 0`` is the servo mounting-tab top seat plane; ``Z = 23.2`` is the flat
  top LEGO Technic face (+2.0 mm taller than the SG90 mount, preserving the
  exact 12.0 mm = 1.5-stud side-to-top LEGO grid).
* **12 LEGO Technic holes total** (identical 8 mm stud grid to SG90):
  - 4 top corner pin holes at ``(±8.0, 2.4 / -13.6)`` cutting ``Z = 15.2 -> 23.2``
    (``counterbore_ends="both"``, ``counterbore_chamfer="far"`` -> zero OH5 ceilings).
  - 4 top mid-edge axle holes at ``(0.0, 2.4 / -13.6)`` and ``(±8.0, -5.6)``
    cutting ``Z = 15.2 -> 23.2``.
  - 4 horizontal side pin holes (2 per ±X wall) at ``Y = 2.4, -13.6``,
    ``Z = 11.2`` (1 stud deep, ``counterbore_ends="entry"``).
* Open-bottom servo cavity: ``X in [-6.85, +6.85]`` (13.7 mm width),
  ``Y_front = -11.65 mm`` (clearing -11.40 mm front face by +0.25 mm),
  height ``6.60 mm`` (clearing both 7 kg 6.30 mm and PRO 6.35 mm upper cases),
  stepping cleanly into the circular ``R = 5.15 mm`` spring pocket up to
  ``Z = 22.2 mm`` (1.00 mm = 5-layer ceiling, ``R = 3.75 mm`` shaft exit bore).
* Profile-compensated M2 self-tapping pilot bores (``ClearanceHole`` on
  nominal ``Ø 1.60 mm`` M2 tap + ``profile.free.radial``, giving ``Ø 1.90 mm``
  in ``fdm_standard`` / ``bambu_p1s__petg`` and ``Ø 2.00 mm`` in ``petg``),
  shifted ``0.20 mm`` outward along the servo's open-ended U-slots
  (``27.4 mm`` pitch) to preserve ``>= 0.95 mm`` cavity walls across all FDM
  profiles: front blind bore at ``(0.0, -13.6, Z = 0 -> 9.0)`` in Base, rear
  through-bore at ``(0.0, +13.8, Z = 0 -> 6.6)`` in Clamp.
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.design.intent import ManufacturingIntent
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.lego.constants import AXLE_HOLE_TIP_TO_TIP, STUD_PITCH
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.lego.cutters.technic_pin_hole import (
    TECHNIC_PIN_CB_DIAMETER,
    TechnicPinHole,
)
from vibe_cading.lego_adapters._wall_helpers import orient_to_neg_x, orient_to_pos_x
from vibe_cading.lego_adapters.servos._intent_helpers import (
    build_mount_assembly_intent,
    build_mount_base_intent,
    build_mount_clamp_intent,
)
from vibe_cading.lego_adapters.servos.cam_utils import SPRING_OD
from vibe_cading.mechanical.holes import ClearanceHole
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.print_settings import (
    ProfileSpec,
    ToleranceProfile,
    resolve_profile,
)
from vibe_cading.protocols import AssemblyPiece
from vibe_cading.rc.servo.injs2065 import Injs2065Servo


def _build_m2_tap_cutter(
    bore_diameter: float,
    bore_depth: float,
    center: tuple[float, float, float],
    *,
    profile: ToleranceProfile,
    blind: bool = False,
) -> Solid:
    """Build a +Z-oriented profile-compensated M2 tap bore cutter at *center*.

    Delegates radial tolerance sizing to :class:`ClearanceHole` (adding
    ``profile.free.radial`` to *bore_diameter* / 2). When *blind* is ``True``,
    clips the through-hole cutter cleanly to ``[center.z - 0.1, center.z + bore_depth]``
    so the blind floor sits at exact *bore_depth* without piercing upper features.
    """
    cx, cy, cz = center
    cutter = ClearanceHole(
        diameter=bore_diameter,
        depth=bore_depth,
        profile=profile,
    ).to_cutter().translate((cx, cy, cz + bore_depth))
    if not blind:
        return cutter

    box_side = (bore_diameter + 2.0 * max(0.0, profile.free.radial)) * 4.0
    z_lo = cz - 0.1
    z_hi = cz + bore_depth
    bound = rounded_box_b123d(
        box_side,
        box_side,
        z_hi - z_lo,
        0.0,
        center=(cx, cy, z_lo),
    )
    return cutter.intersect(bound)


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

    Every sloped face sits at exact 45 deg relative to ``+X``, so the ``±Z``
    ramps are self-supporting in both upright and 180 deg inverted print frames.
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
    f_tip = _rect_face(
        x_tip, y_min + depth, y_max - depth, z_min + depth, z_max - depth
    )
    return Solid.from_native(bd.loft([f_back, f_base, f_tip], ruled=True))


_API_RELATIONS = {
    "Injs2065ServoMountBase": {
        "related_classes": [
            "Injs2065Servo",
            "ShaftCrown",
            "ShaftBody",
            "SpringSeatWasher",
        ],
        "mating_plane": (
            "Upright .solid: Z=0 mount bottom (INJS2065 tab top seat), Z=23.2 top "
            "LEGO face, shaft axis at (0, -5.6), 45-deg Y-dovetail slots at "
            "Y in [1.3, 6.4]; .print_solid() flips top face onto Z=0"
        ),
    },
    "Injs2065ServoMountClamp": {
        "related_classes": ["Injs2065Servo"],
        "mating_plane": (
            "Z=0 bottom face (print bed & INJS2065 tab top seat), CLAMP_HEIGHT=6.6; "
            "45-deg horizontal dovetail rails slide -Y into Injs2065ServoMountBase "
            "(Y in [1.5, 6.4], Z in [0, 5.8])"
        ),
    },
    "Injs2065ServoMountAssembly": {
        "related_classes": ["Injs2065Servo"],
        "mating_plane": (
            "Upright frame: Z=0 mount bottom (INJS2065 tab top seat), Z=23.2 top "
            "LEGO face, shaft axis at (0, -5.6); Clamp slides -Y along 45-deg "
            "horizontal dovetails (Z in [0, 5.8])"
        ),
    },
}


class Injs2065ServoMountBase:
    """Parametric support-free, glue-free INJORA INJS2065 LEGO Technic servo mount base.

    Accepts both the standard INJORA INJS2065 7 kg and INJS2065 PRO 9 kg
    micro-servos and interlocks mechanically (glue-free) with
    :class:`Injs2065ServoMountClamp` via symmetric 45 deg horizontal Y-dovetail
    slots with tactile snap-detent recesses on both rear pillars.  All four
    upper vertical outer corners carry ``R = corner_r`` (``4.0 mm``) fillets;
    below ``Z = 8.40 mm``, the two rear corners transition via a revolved
    ``<= 43.5 deg`` cone into a straight ``6.60 mm`` lower rear skirt
    (``X = ±12.0`` continuously to ``Y = +6.40 mm``), mating flush with
    :class:`Injs2065ServoMountClamp` with zero side-wall gap.

    Orientation
    -----------
    * ``.solid`` returns the **assembled upright orientation** (``Z = 0`` servo
      mounting-tab top seat, ``Z = 23.2`` flat top LEGO Technic face, shaft
      axis at ``Y = -5.6``).
    * :meth:`print_solid` returns the **bed-ready upside-down print orientation**
      (rotated 180 deg around X and shifted to ``Z_print in [0.0, total_height]``)
      with the flat top LEGO Technic face resting on ``Z_print = 0.0``.

    FDM printability & documented accepted deviations
    -------------------------------------------------
    * **Top 4 corner pin holes (zero OH5 overhangs):** retain BOTH ``1.0 mm``
      counterbores (``counterbore_ends="both"``) with ``counterbore_chamfer="far"``
      on the bed-opening face (``0`` C2 failures).
    * **Horizontal 4 side-wall pin holes (accepted OH3 circular bores):** plain
      round :class:`TechnicPinHole` (``counterbore_ends="entry"``) for authentic
      LEGO Technic engagement.
    * **C3 (accepted LEGO-grid deviations):** (1) the side-wall ``Ø 6.2 mm``
      pin counterbores at ``Y = -13.6 / +2.4`` graze the ``R = 4.0 mm`` outer
      corner fillets, and (2) inside the top LEGO plate (``Z = 15.2..22.2``),
      the ``R = 5.15 mm`` spring pocket leaves a thin ``0.40 mm`` (``fdm_standard``)
      / ``0.30 mm`` (``petg``) tangential web to the tips of the 4 surrounding
      top LEGO cross-axle holes (inherited from the 24 mm 3×3-stud LEGO grid,
      identical to :class:`~vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountBase`).
      Zero C3 violations exist in the dovetail slot or front M2 screw regions.

    Parameters
    ----------
    outer_size : float
        Square outer footprint (mm). Default 24.0.
    total_height : float
        Full height from tab-seat bottom to top LEGO face (mm). Default 23.2.
    corner_r : float
        Outer vertical corner fillet radius on the front corners (full height)
        and upper rear corners (``Z >= 8.40 mm``) (mm). Default 4.0.
    cavity_depth : float
        Nominal open-bottom servo cavity height above Z = 0 (mm). Default 6.6.
    cavity_half_x : float
        Half-width of the servo cavity in X (mm). Default 6.85 (13.70 mm width).
    cavity_front_y : float | None
        Inner front (-Y) wall of the cavity in world Y (mm). Defaults to
        ``servo_center_y - 6.05`` (``-11.65 mm`` at default ``servo_center_y``).
    servo_center_y : float
        Y position of the servo shaft axis (mm). Default -5.6.
    pin_hole_ys : tuple[float, ...]
        Y centres of the side-wall LEGO pin holes (mm). Default ``(2.4, -13.6)``.
    pin_hole_z : float
        Z height of side-wall LEGO pin hole centres (mm). Default 11.2
        (exact ``23.2 - 11.2 = 12.0 mm`` = 1.5-stud LEGO grid).
    top_plate_z : float
        Z where the 8 mm top LEGO Technic plate begins (mm). Default 15.2.
    arm_inner_x : float
        Inner X boundary of the rear clamp side-arms (mm). Default 6.85.
    top_pin_positions : tuple[tuple[float, float], ...]
        ``(x, y)`` centres of the four Technic pin holes on the top face.
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via
        :func:`~vibe_cading.print_settings.resolve_profile` and forwarded to
        all LEGO Technic pin/axle cutters and horizontal dovetail slot
        clearances (``slip.radial`` and ``slip.axial``).
    """

    OUTER_SIZE: float = 24.0
    TOTAL_HEIGHT: float = 23.2
    CORNER_R: float = 4.0

    CAVITY_DEPTH: float = 6.6
    CAVITY_HALF_X: float = 6.85
    CAVITY_FRONT_Y: float = -11.65

    SERVO_CENTER_Y: float = -5.6

    PIN_HOLE_YS: tuple = (2.4, -13.6)             # 8 mm stud pitch
    PIN_HOLE_Z: float = 11.2                      # 23.2 - 11.2 = 12.0 mm (1.5-stud grid)

    # Internal servo-saver spring pocket & top shaft exit bore (exact +2.0 mm over SG90)
    SPRING_CEILING_Z: float = 22.2                # 1.00 mm (5-layer) ceiling below 23.2
    SHAFT_EXIT_R: float = 3.75                    # clears R = 3.60 ShaftBody barrel (+0.15 mm)

    # Horizontal 45 deg Y-dovetail interlock & tactile snap-detent constants
    # (shifted +0.15 mm outboard vs SG90 to clear the 13.70 mm INJS2065 cavity
    # while keeping >= 1.05 mm inner wall and >= 0.95 mm outer wall behind detent
    # across both fdm_standard and petg).
    DOVETAIL_X_IN: float = 8.05
    DOVETAIL_X_NECK: float = 9.45                 # 1.40 mm vertical neck width
    DOVETAIL_X_WIDE: float = 10.65                # 1.20 mm flare -> exact 45 deg over 1.20 mm Z
    DOVETAIL_NECK_LAND_Z: float = 0.8             # 4 x 0.20 mm layers
    DOVETAIL_BEVEL_Z: float = 1.2                 # Z = 0.8 -> 2.0 (exact 45 deg)
    DOVETAIL_RAIL_HEIGHT: float = 5.8             # leaves >= 1.90 mm roof below side pin CB (Z=8.10)
    DOVETAIL_SLOT_Y_END: float = 1.3              # blind forward stop
    DOVETAIL_RAIL_Y_END: float = 1.5              # 0.20 mm axial clearance to blind slot stop

    # Straight lower rear skirt shrouding the 6.35 mm INJS2065 upper case and
    # transitioning via a <= 43.5 deg revolved cone (Z = 8.40 -> 6.60) into
    # the upper R = 4.0 mm rear corners.
    REAR_SKIRT_HEIGHT: float = 6.6
    REAR_CORNER_BEVEL_HEIGHT: float = 1.8

    DETENT_RECESS_Y_MIN: float = 1.7
    DETENT_RECESS_Y_MAX: float = 2.8
    DETENT_RECESS_Z_MIN: float = 2.2
    DETENT_RECESS_Z_MAX: float = 5.2
    DETENT_RECESS_DEPTH: float = 0.25             # >= 0.95 mm outer wall in PETG

    # Front M2 self-tapping pilot bore shifted 0.20 mm outward into the open-ended
    # front U-slot (27.4 mm pitch with Clamp rear M2 at Y=+13.8) so profile-scaled
    # ClearanceHole(M2 tap) keeps >= 0.95 mm cavity wall across fdm_standard & petg.
    BOTTOM_SCREW_Y: float = -13.6
    BOTTOM_SCREW_R: float = float(METRIC_SIZES["M2"]["tap"]) / 2.0  # 0.80 mm nominal M2 tap (+ free.radial)
    BOTTOM_SCREW_ENTRY_CHAMFER: float = 0.0       # top of print_solid() -> zero bed squish
    BOTTOM_SCREW_DEPTH: float = 9.0               # 6.20 mm solid below front top axle hole (Z=15.2)

    TOP_PLATE_Z: float = 15.2                     # 8.0 mm top LEGO Technic plate (Z=15.2..23.2)
    ARM_INNER_X: float = 6.85                     # flush with cavity half-width

    TOP_PIN_POSITIONS: tuple = (
        (8.0, 2.4),
        (-8.0, 2.4),
        (8.0, -13.6),
        (-8.0, -13.6),
    )

    def __init__(
        self,
        outer_size: float = OUTER_SIZE,
        total_height: float = TOTAL_HEIGHT,
        corner_r: float = CORNER_R,
        cavity_depth: float = CAVITY_DEPTH,
        cavity_half_x: float = CAVITY_HALF_X,
        cavity_front_y: float | None = None,
        servo_center_y: float = SERVO_CENTER_Y,
        pin_hole_ys: tuple = PIN_HOLE_YS,
        pin_hole_z: float = PIN_HOLE_Z,
        top_plate_z: float = TOP_PLATE_Z,
        arm_inner_x: float = ARM_INNER_X,
        top_pin_positions: tuple = TOP_PIN_POSITIONS,
        profile: ProfileSpec = None,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.outer_size = outer_size
        self.total_height = total_height
        self.corner_r = corner_r
        self.cavity_depth = cavity_depth
        self.cavity_half_x = cavity_half_x
        self.servo_center_y = servo_center_y
        self.cavity_front_y = (
            self.servo_center_y + (self.CAVITY_FRONT_Y - self.SERVO_CENTER_Y)
            if cavity_front_y is None
            else cavity_front_y
        )
        self.pin_hole_ys = pin_hole_ys
        self.pin_hole_z = pin_hole_z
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
        if self.cavity_depth <= 0.0 or self.cavity_depth >= self.SPRING_CEILING_Z:
            raise ValueError(
                f"cavity_depth ({self.cavity_depth}) must lie in (0, SPRING_CEILING_Z={self.SPRING_CEILING_Z})"
            )
        clr_xy = self.profile.slip.radial
        if self.DOVETAIL_X_IN - clr_xy <= max(self.arm_inner_x, self.cavity_half_x):
            raise ValueError(
                f"dovetail inner wall ({self.DOVETAIL_X_IN - clr_xy:.2f}) must exceed "
                f"max(arm_inner_x={self.arm_inner_x}, cavity_half_x={self.cavity_half_x})"
            )
        if self.DOVETAIL_X_WIDE + clr_xy + self.DETENT_RECESS_DEPTH >= self._half:
            raise ValueError(
                f"outer_size ({self.outer_size}) too small for dovetail + detent recess "
                f"(reaches X={self.DOVETAIL_X_WIDE + clr_xy + self.DETENT_RECESS_DEPTH:.2f} >= {self._half:.2f})"
            )
        rear_y = self.servo_center_y + self._half
        if rear_y <= self.DETENT_RECESS_Y_MAX + 0.5:
            raise ValueError(
                f"rear_y ({rear_y:.2f}) must exceed DETENT_RECESS_Y_MAX + 0.5 "
                f"({self.DETENT_RECESS_Y_MAX + 0.5:.2f})"
            )
        side_cb_bottom_z = self.pin_hole_z - TECHNIC_PIN_CB_DIAMETER / 2.0
        if self.dovetail_slot_top_z >= side_cb_bottom_z:
            raise ValueError(
                f"dovetail_slot_top_z ({self.dovetail_slot_top_z:.2f}) collides with "
                f"side pin counterbore bottom Z ({side_cb_bottom_z:.2f})"
            )

        self._solid: Solid = self._build()

    # ── helpers ──────────────────────────────────────────────────────────────

    @property
    def _half(self) -> float:
        return self.outer_size / 2.0  # 12.0

    @property
    def dovetail_slot_top_z(self) -> float:
        """Top Z of the horizontal dovetail slot in assembled coordinates.

        Applies ``profile.slip.axial`` above ``DOVETAIL_RAIL_HEIGHT`` (5.8 mm)
        and snaps upward to the 0.20 mm FDM layer grid for FDM profiles
        (6.00 mm under ``fdm_standard``, 6.20 mm under ``petg``).
        """
        raw = self.DOVETAIL_RAIL_HEIGHT + self.profile.slip.axial
        if self.profile.process == "fdm":
            return round(math.ceil(raw / 0.2 - 1e-9) * 0.2, 4)
        return round(raw, 4)

    @property
    def bottom_screw_r(self) -> float:
        """Profile-compensated front M2 blind tap bore radius (mm)."""
        return self.BOTTOM_SCREW_R + self.profile.free.radial

    # ── build pipeline ───────────────────────────────────────────────────────

    def _build(self) -> Solid:
        part = self._outer_shell()
        part = self._cut_shaft_hole(part)
        part = self._cut_servo_cavity(part)
        part = self._cut_pin_holes(part)
        part = self._cut_bottom_screw(part)
        part = self._cut_top_holes(part)
        part = self._cut_clamp_lock(part)

        assert part.solid_count == 1, f"Expected single solid, got {part.solid_count}"
        return part

    # ── 1. Outer shell ───────────────────────────────────────────────────────

    def _outer_shell(self) -> Solid:
        """24 x 24 mm shell with R = corner_r vertical corners and <= 43.5 deg lower rear skirt."""
        shell = rounded_box_b123d(
            self.outer_size,
            self.outer_size,
            self.total_height,
            self.corner_r,
            center=(0.0, self.servo_center_y, 0.0),
        )
        if self.corner_r <= 0.0:
            return shell

        bd = require_build123d("Injs2065ServoMountBase")
        rear_y = self.servo_center_y + self._half
        cx = self._half - self.corner_r
        cy = rear_y - self.corner_r
        z_skirt = min(self.REAR_SKIRT_HEIGHT, self.total_height)
        r_bot = self.corner_r * math.sqrt(2.0) + 0.05
        bevel_h = max(
            self.REAR_CORNER_BEVEL_HEIGHT,
            round(math.ceil((r_bot - self.corner_r) / 0.2) * 0.2, 4),
        )
        z_top = min(z_skirt + bevel_h, self.total_height)

        pts = [
            (0.0, 0.0),
            (r_bot, 0.0),
            (r_bot, z_skirt),
            (self.corner_r, z_top),
            (0.0, z_top),
        ]
        wire = bd.Wire.make_polygon([(r, 0.0, z) for r, z in pts], close=True)
        cone_right = Solid.from_native(
            bd.revolve(bd.Face(wire), axis=bd.Axis.Z)
        ).translate((cx, cy, 0.0))
        clip_right = Solid.from_native(
            bd.Pos(cx - 0.5, cy - 0.5, 0.0)
            * bd.Box(
                self.corner_r + 0.5,
                self.corner_r + 0.5,
                z_top,
                align=(bd.Align.MIN, bd.Align.MIN, bd.Align.MIN),
            )
        )
        skirt_right = cone_right.intersect(clip_right)
        skirt_left = Solid.from_native(
            bd.mirror(bd.Solid(skirt_right.to_ocp()), about=bd.Plane.YZ)
        )
        return shell.union(skirt_right).union(skirt_left)

    # ── 2. Open-bottom servo cavity ──────────────────────────────────────────

    def _cut_servo_cavity(self, part: Solid) -> Solid:
        """Cut open-bottom cavity for INJORA INJS2065 7 kg & PRO upper body."""
        servo_ref = Injs2065Servo()
        z_shift = -servo_ref.tab_top_z  # -19.50 mm: tab top rests flush at Z = 0.0
        # Default constructor dimensions align directly with Injs2065Servo.to_cutter();
        # if caller customized cavity_depth / cavity_half_x / cavity_front_y relative
        # to servo_center_y, honor those exact bounds via a matching open-bottom pocket.
        expected_front_y = self.servo_center_y + (
            self.CAVITY_FRONT_Y - self.SERVO_CENTER_Y
        )
        default_matches = (
            abs(self.cavity_depth - self.CAVITY_DEPTH) < 1e-9
            and abs(self.cavity_half_x - self.CAVITY_HALF_X) < 1e-9
            and abs(self.cavity_front_y - expected_front_y) < 1e-9
        )
        if default_matches:
            servo_cutter = servo_ref.to_cutter().translate(
                (0.0, self.servo_center_y, z_shift)
            )
            return part.cut(servo_cutter)

        rear_y_overcut = (self.servo_center_y + self._half) + 2.0
        z_min = -20.0
        cav_y_len = rear_y_overcut - self.cavity_front_y
        cav_y_mid = 0.5 * (self.cavity_front_y + rear_y_overcut)
        cavity = rounded_box_b123d(
            2.0 * self.cavity_half_x,
            cav_y_len,
            self.cavity_depth - z_min,
            0.30,
            center=(0.0, cav_y_mid, z_min),
        )
        return part.cut(cavity)

    # ── 3. LEGO-style pin holes through X side walls ─────────────────────────

    def _cut_pin_holes(self, part: Solid) -> Solid:
        """Cut two plain round Technic pin holes per X side (1 stud deep, outer CB only)."""
        h = self._half
        hz = self.pin_hole_z
        cutter = TechnicPinHole.standard(
            depth=STUD_PITCH,
            profile=self.profile,
            counterbore_ends="entry",
        ).to_cutter()

        for y in self.pin_hole_ys:
            part = part.cut(orient_to_neg_x(cutter, -h, y, hz))
            part = part.cut(orient_to_pos_x(cutter, h, y, hz))
        return part

    # ── 4. Shaft pocket & top exit bore ──────────────────────────────────────

    def _cut_shaft_hole(self, part: Solid) -> Solid:
        """Cut R = 5.15 mm servo-saver spring pocket (to Z = 22.2) & R = 3.75 mm exit."""
        bd = require_build123d("Injs2065ServoMountBase")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        cy = self.servo_center_y
        spring_r = SPRING_OD / 2.0 + 0.15  # 5.15 mm

        # Overlap 0.6 mm down into the 6.60 mm servo cavity for a clean boolean step.
        z_start = max(0.0, self.cavity_depth - 0.6)
        spring_clearance = Solid.from_native(
            bd.Pos(0.0, cy, z_start)
            * bd.Cylinder(
                radius=spring_r,
                height=self.SPRING_CEILING_Z - z_start,
                align=align_min,
            )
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

    # ── 5. Front M2 blind pilot bore ─────────────────────────────────────────

    def _cut_bottom_screw(self, part: Solid) -> Solid:
        """Blind profile-compensated M2 tap bore at (0.0, -13.6, Z = 0 -> 9.0)."""
        cutter = _build_m2_tap_cutter(
            bore_diameter=2.0 * self.BOTTOM_SCREW_R,
            bore_depth=self.BOTTOM_SCREW_DEPTH,
            center=(0.0, self.BOTTOM_SCREW_Y, 0.0),
            profile=self.profile,
            blind=True,
        )
        return part.cut(cutter)

    # ── 6. Top plate Technic holes ───────────────────────────────────────────

    def _cut_top_holes(self, part: Solid) -> Solid:
        """4 pin holes at LEGO-grid corners + 4 axle holes at mid-edges, top face."""
        bd = require_build123d("Injs2065ServoMountBase")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        z0 = self.top_plate_z
        depth = self.total_height - z0

        axle_cutter = TechnicAxleHole(
            depth=depth + 1.0, profile=self.profile
        ).to_cutter()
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
        """Cut symmetric 45 deg horizontal Y-dovetail slots and snap-detent recesses."""
        bd = require_build123d("Injs2065ServoMountBase")
        clr_xy = self.profile.slip.radial
        x_in = self.DOVETAIL_X_IN - clr_xy
        x_neck = self.DOVETAIL_X_NECK + clr_xy
        x_wide = self.DOVETAIL_X_WIDE + clr_xy
        z_land = self.DOVETAIL_NECK_LAND_Z
        z_bevel_top = z_land + self.DOVETAIL_BEVEL_Z
        z_top = self.dovetail_slot_top_z
        y_start = self.DOVETAIL_SLOT_Y_END
        rear_y = self.servo_center_y + self._half
        slot_len_y = (rear_y - y_start) + 2.0
        bottom_overcut = 0.5  # waste air below Z = 0.0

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

        cutter_right = slot_right.union(detent_right)
        cutter_left = Solid.from_native(
            bd.mirror(bd.Solid(cutter_right.to_ocp()), about=bd.Plane.YZ)
        )
        part = part.cut(cutter_right)
        part = part.cut(cutter_left)
        return part

    @property
    def solid(self) -> Solid:
        """Assembled upright solid (``Z = 0`` tab seat, ``Z = 23.2`` top LEGO face)."""
        return self._solid

    def print_solid(self) -> Solid:
        """Bed-ready upside-down print solid (flat top LEGO face on ``Z = 0``)."""
        return self._solid.rotate("X", 180.0).translate((0.0, 0.0, self.total_height))

    def manufacturing_intent(
        self, *, print_oriented: bool = False
    ) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this INJS2065 mount base.

        Parameters
        ----------
        print_oriented : bool
            When ``False`` (default, matching :attr:`solid`), selector
            coordinates lie in the assembled upright frame and
            ``OrientationCandidate(up_axis=(0, 0, -1))`` instructs slicers to
            flip the flat top LEGO Technic face onto the build plate. When
            ``True`` (matching :meth:`print_solid`), selector coordinates lie
            in the bed-ready upside-down frame with ``up_axis=(0, 0, 1)`` and
            ``allow_auto_reorient=False``.
        """
        target_solid = self.print_solid() if print_oriented else self._solid
        bb = target_solid.bounding_box()
        return build_mount_base_intent(
            part_name="injs2065_servo_mount_base",
            title="INJORA INJS2065 LEGO Technic Servo Mount Base",
            summary=(
                "24 x 24 x 23.2 mm 2-piece support-free, glue-free INJORA INJS2065 "
                "(7 kg & PRO) LEGO Technic servo mount base with 45 deg horizontal Y-dovetails."
            ),
            tags=(
                "servo",
                "servo-mount",
                "injs2065",
                "injora",
                "lego-technic",
            ),
            model_fqn=(
                "vibe_cading.lego_adapters.servos.injs2065.servo_mount."
                "Injs2065ServoMountBase"
            ),
            profile=self.profile,
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
            total_height=self.total_height,
            outer_size=self.outer_size,
            servo_center_y=self.servo_center_y,
            spring_ceiling_z=self.SPRING_CEILING_Z,
            shaft_exit_r=self.SHAFT_EXIT_R,
            top_plate_z=self.top_plate_z,
            top_pin_positions=self.top_pin_positions,
            axle_tip_r=AXLE_HOLE_TIP_TO_TIP / 2.0,
            pin_cb_r=TECHNIC_PIN_CB_DIAMETER / 2.0,
            stud_pitch=STUD_PITCH,
            pin_hole_ys=self.pin_hole_ys,
            pin_hole_z=self.pin_hole_z,
            dovetail_x_in=self.DOVETAIL_X_IN,
            dovetail_x_wide=self.DOVETAIL_X_WIDE,
            detent_recess_depth=self.DETENT_RECESS_DEPTH,
            dovetail_slot_y_end=self.DOVETAIL_SLOT_Y_END,
            dovetail_slot_top_z=self.dovetail_slot_top_z,
            bottom_screw_y=self.BOTTOM_SCREW_Y,
            bottom_screw_outer_r=self.bottom_screw_r + self.BOTTOM_SCREW_ENTRY_CHAMFER,
            bottom_screw_depth=self.BOTTOM_SCREW_DEPTH,
            bottom_screw_fit_grade="free",
            print_oriented=print_oriented,
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a default Injs2065ServoMountBase + matched Injs2065ServoMountClamp."""
        base = cls(**kwargs)
        clamp = Injs2065ServoMountClamp(
            outer_x=base.outer_size / 2.0,
            arm_inner_x=base.arm_inner_x,
            profile=base.profile,
            base_rear_y=base.servo_center_y + base.outer_size / 2.0,
        )
        return [
            (base.solid, "Injs2065ServoMountBase", "royalblue"),
            (clamp.solid, "Injs2065ServoMountClamp", "gold"),
        ]


class Injs2065ServoMountClamp:
    """Support-free, glue-free locking clamp arm for :class:`Injs2065ServoMountBase`.

    Slides horizontally along ``-Y`` into :class:`Injs2065ServoMountBase`'s
    symmetric 45 deg dovetail slots, locks axially against vertical spring
    thrust (``±Z``) without glue, clicks into place via dual compliant tactile
    snap-detent bumps, mates flush across a flat front face at
    ``Y = 6.40 + slip.radial`` against Base's straight ``6.6 mm`` lower rear
    skirt, and captures the rear INJS2065 mounting tab via a profile-compensated
    M2 self-tapping through-bore at ``(0.0, +13.8, Z = 0 -> 6.6)`` inside a
    broad ``R = 9.5 mm`` curved rear tail (enclosing both 7 kg and PRO rear tab
    corners with ``>= 1.25 mm`` margin).

    Print orientation
    -----------------
    ``.solid`` sits flat on its bottom face (``Z = 0.0``) ready for 100%
    support-free FDM printing (``0.000 mm^2`` non-bridge overhangs in C1, zero
    C2 ceilings, passing standard & fine C3 wall thickness, zero C3b small
    holes, strict 0.20 mm grid C4 pass, and zero C5 islands).

    Parameters
    ----------
    outer_x : float
        Outer half-width of the clamp in X (mm). Default 12.0.
    arm_inner_x : float
        Inner half-width clearing the protruding INJS2065 servo body (mm).
        Default 6.85 (13.70 mm width).
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via
        :func:`~vibe_cading.print_settings.resolve_profile` for the flat front
        mating face clearance ``gap = profile.slip.radial`` at
        ``Y = BASE_REAR_Y + gap``.
    rear_corner_r : float
        Curved rear tail corner radius at ``Y = +17.4 mm`` (mm). Default 9.5.
    base_rear_y : float
        Rear (+Y) skirt face of the mating :class:`Injs2065ServoMountBase`
        (mm). Default ``BASE_REAR_Y`` (6.4).
    """

    REAR_CORNER_R: float = 9.5
    REAR_Y_MAX: float = 17.4
    CLAMP_HEIGHT: float = Injs2065ServoMountBase.REAR_SKIRT_HEIGHT  # 6.6
    # Clears INJS2065 rear face (Y = +11.60 mm) by +0.20 mm (matching SG90's
    # rear cutout clearance) while preserving a full >= 1.00 mm C3 wall to
    # the profile-compensated M2 pilot bore at Y = +13.80 mm.
    INNER_CUTOUT_Y: float = 11.8
    BASE_REAR_Y: float = (
        Injs2065ServoMountBase.SERVO_CENTER_Y + Injs2065ServoMountBase.OUTER_SIZE / 2.0
    )  # 6.4

    # Horizontal 45 deg dovetail rail & tactile snap-detent bump constants
    DOVETAIL_TIP_CHAMFER: float = 0.4
    DOVETAIL_B1_CHAMFER: float = 0.20  # 1-layer 45 deg bed-edge elephant's-foot relief
    DETENT_BUMP_Y_MIN: float = 1.9
    DETENT_BUMP_Y_MAX: float = 2.6
    DETENT_BUMP_Z_MIN: float = 2.4
    DETENT_BUMP_Z_MAX: float = 5.0
    DETENT_BUMP_DEPTH: float = 0.20

    # Rear M2 self-tapping screw through-bore shifted +0.20 mm outward into the
    # open-ended rear U-slot (27.4 mm pitch from Base front M2 at Y=-13.6).
    REAR_SCREW_Y: float = 13.8
    REAR_SCREW_R: float = float(METRIC_SIZES["M2"]["tap"]) / 2.0  # 0.80 mm nominal M2 tap (+ free.radial)
    REAR_SCREW_ENTRY_CHAMFER: float = 0.0  # preserves >= 1.00 mm C3 wall to INNER_CUTOUT_Y = 11.8

    def __init__(
        self,
        outer_x: float = 12.0,
        arm_inner_x: float = Injs2065ServoMountBase.ARM_INNER_X,
        profile: ProfileSpec = None,
        rear_corner_r: float = REAR_CORNER_R,
        base_rear_y: float = BASE_REAR_Y,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.outer_x = outer_x
        self.arm_inner_x = arm_inner_x
        self.rear_corner_r = rear_corner_r
        self.base_rear_y = base_rear_y

        if self.outer_x <= self.arm_inner_x:
            raise ValueError(
                f"outer_x ({self.outer_x}) must be > arm_inner_x ({self.arm_inner_x})"
            )
        if self.arm_inner_x >= Injs2065ServoMountBase.DOVETAIL_X_IN:
            raise ValueError(
                f"arm_inner_x ({self.arm_inner_x}) must be < DOVETAIL_X_IN "
                f"({Injs2065ServoMountBase.DOVETAIL_X_IN})"
            )
        min_outer_x = Injs2065ServoMountBase.DOVETAIL_X_WIDE + self.DETENT_BUMP_DEPTH
        if self.outer_x <= min_outer_x:
            raise ValueError(
                f"outer_x ({self.outer_x}) must be > dovetail + detent outer X ({min_outer_x:.2f})"
            )
        if self.rear_corner_r < 0.0 or self.rear_corner_r >= self.outer_x:
            raise ValueError(
                f"rear_corner_r ({self.rear_corner_r}) must lie in [0, outer_x={self.outer_x})"
            )
        min_rear_y = Injs2065ServoMountBase.DETENT_RECESS_Y_MAX + 0.5
        if self.base_rear_y <= min_rear_y:
            raise ValueError(
                f"base_rear_y ({self.base_rear_y:.2f}) must exceed {min_rear_y:.2f}"
            )
        if self.base_rear_y + self.profile.slip.radial >= self.INNER_CUTOUT_Y - 0.5:
            raise ValueError(
                f"base_rear_y ({self.base_rear_y:.2f}) leaves insufficient side-arm "
                f"length before INNER_CUTOUT_Y ({self.INNER_CUTOUT_Y:.2f})"
            )

        self._solid: Solid = self._build()

    def _build_u_body(self, bd) -> Solid:
        """Build the 6.6 mm tall U-body with a flat front mating face at ``base_rear_y + gap``."""
        gap = self.profile.slip.radial
        w_out = self.outer_x
        w_in = self.arm_inner_x
        y_base = self.base_rear_y + gap
        y_max = self.REAR_Y_MAX
        y_inner = self.INNER_CUTOUT_Y
        rear_r = self.rear_corner_r

        if y_max - rear_r <= y_base + 0.05:
            raise ValueError(
                f"rear_corner_r ({rear_r}) is too large for rear_y_max ({y_max}) "
                f"and front mating face Y ({y_base:.2f})"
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

        _line((-w_in, y_inner), (w_in, y_inner))
        _line((w_in, y_inner), (w_in, y_base))
        _line((w_in, y_base), (w_out, y_base))

        if rear_r > 0.0:
            _line((w_out, y_base), (w_out, y_max - rear_r))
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
            _line((-w_out, y_max - rear_r), (-w_out, y_base))
        else:
            _line((w_out, y_base), (w_out, y_max))
            _line((w_out, y_max), (-w_out, y_max))
            _line((-w_out, y_max), (-w_out, y_base))

        _line((-w_out, y_base), (-w_in, y_base))
        _line((-w_in, y_base), (-w_in, y_inner))

        face = bd.Face(bd.Wire(edges))
        return Solid.from_native(
            bd.extrude(face, amount=self.CLAMP_HEIGHT, dir=(0.0, 0.0, 1.0))
        )

    def _build_dovetail_rail_right(self, bd) -> Solid:
        """Build the +X 45 deg horizontal dovetail rail with tip lead-in, B1 relief & detent bump."""
        x_in = Injs2065ServoMountBase.DOVETAIL_X_IN
        x_neck = Injs2065ServoMountBase.DOVETAIL_X_NECK
        x_wide = Injs2065ServoMountBase.DOVETAIL_X_WIDE
        z_land = Injs2065ServoMountBase.DOVETAIL_NECK_LAND_Z
        z_bevel_top = z_land + Injs2065ServoMountBase.DOVETAIL_BEVEL_Z
        z_rail = Injs2065ServoMountBase.DOVETAIL_RAIL_HEIGHT
        y_tip = Injs2065ServoMountBase.DOVETAIL_RAIL_Y_END
        c = self.DOVETAIL_TIP_CHAMFER
        b1 = self.DOVETAIL_B1_CHAMFER
        y_ch = y_tip + c
        # Anchor well inside the solid U-body side arm regardless of base_rear_y.
        y_anchor = min(
            self.INNER_CUTOUT_Y,
            max(y_ch + 1.0, self.base_rear_y + self.profile.slip.radial + 1.5),
        )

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

    def _build(self) -> Solid:
        bd = require_build123d("Injs2065ServoMountClamp")
        clamp = self._build_u_body(bd)

        rail_right = self._build_dovetail_rail_right(bd)
        rail_left = Solid.from_native(
            bd.mirror(bd.Solid(rail_right.to_ocp()), about=bd.Plane.YZ)
        )
        clamp = clamp.union(rail_right)
        clamp = clamp.union(rail_left)

        # Through-bore for profile-compensated M2 self-tapping rear mounting screw at (0.0, +13.8).
        tab_cutter = _build_m2_tap_cutter(
            bore_diameter=2.0 * self.REAR_SCREW_R,
            bore_depth=self.CLAMP_HEIGHT,
            center=(0.0, self.REAR_SCREW_Y, 0.0),
            profile=self.profile,
            blind=False,
        )
        clamp = clamp.cut(tab_cutter)

        assert clamp.solid_count == 1, f"Expected single solid, got {clamp.solid_count}"
        return clamp

    @property
    def rear_screw_r(self) -> float:
        """Profile-compensated rear M2 through tap bore radius (mm)."""
        return self.REAR_SCREW_R + self.profile.free.radial

    @property
    def solid(self) -> Solid:
        """Print-ready & assembled clamp solid (bottom face flat on ``Z = 0.0``)."""
        return self._solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this INJS2065 mount clamp."""
        bb = self._solid.bounding_box()
        return build_mount_clamp_intent(
            part_name="injs2065_servo_mount_clamp",
            title="INJORA INJS2065 LEGO Technic Servo Mount Clamp",
            summary=(
                "Support-free, glue-free locking dovetail clamp arm for "
                "Injs2065ServoMountBase; prints flat on Z=0."
            ),
            tags=(
                "servo",
                "servo-mount",
                "clamp",
                "injs2065",
                "injora",
                "lego-technic",
            ),
            model_fqn=(
                "vibe_cading.lego_adapters.servos.injs2065.servo_mount."
                "Injs2065ServoMountClamp"
            ),
            profile=self.profile,
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
            clamp_height=self.CLAMP_HEIGHT,
            dovetail_x_in=Injs2065ServoMountBase.DOVETAIL_X_IN,
            dovetail_x_wide=Injs2065ServoMountBase.DOVETAIL_X_WIDE,
            detent_bump_depth=self.DETENT_BUMP_DEPTH,
            dovetail_rail_y_end=Injs2065ServoMountBase.DOVETAIL_RAIL_Y_END,
            front_mating_y=self.base_rear_y + self.profile.slip.radial,
            dovetail_rail_height=Injs2065ServoMountBase.DOVETAIL_RAIL_HEIGHT,
            dovetail_b1_chamfer=self.DOVETAIL_B1_CHAMFER,
            rear_screw_y=self.REAR_SCREW_Y,
            rear_screw_outer_r=self.rear_screw_r + self.REAR_SCREW_ENTRY_CHAMFER,
            rear_screw_fit_grade="free",
        )


class Injs2065ServoMountAssembly:
    """Assembled 2-piece support-free, glue-free INJORA INJS2065 servo mount.

    Composes :class:`Injs2065ServoMountBase` and
    :class:`Injs2065ServoMountClamp` under a shared manufacturing tolerance
    profile.  ``.solid`` exposes the seated 2-solid assembled compound in
    upright coordinates, while :meth:`print_plate` arranges both parts flat on
    ``Z = 0.0`` in their respective support-free print orientations spaced
    cleanly along ``+Y`` with zero overlap.

    Parameters
    ----------
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via
        :func:`~vibe_cading.print_settings.resolve_profile` and forwarded to
        both :class:`Injs2065ServoMountBase` and
        :class:`Injs2065ServoMountClamp`.
    """

    def __init__(self, profile: ProfileSpec = None) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.base = Injs2065ServoMountBase(profile=self.profile)
        self.clamp = Injs2065ServoMountClamp(
            outer_x=self.base.outer_size / 2.0,
            arm_inner_x=self.base.arm_inner_x,
            profile=self.profile,
            base_rear_y=self.base.servo_center_y + self.base.outer_size / 2.0,
        )
        self._solid: Solid = self.to_assembly().solid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of upright Base and seated Clamp."""
        asm = Assembly(name="Injs2065ServoMountAssembly")
        asm.add(
            self.base.solid,
            name="Injs2065ServoMountBase",
            color="royalblue",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.clamp.solid,
            name="Injs2065ServoMountClamp",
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
        """Return a bed-ready 2-solid compound with both parts flat on ``Z = 0.0``."""
        if gap <= 0.0:
            raise ValueError(f"gap must be > 0, got {gap}")
        base_print = self.base.print_solid()
        clamp_print = self.clamp.solid
        bb_base = base_print.bounding_box()
        bb_clamp = clamp_print.bounding_box()
        dy = (bb_base.ymax + gap) - bb_clamp.ymin
        return Solid.compound((base_print, clamp_print.translate((0.0, dy, 0.0))))

    def manufacturing_intent(
        self, *, print_oriented: bool = False, plate_gap: float = 6.0
    ) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 composing Base and Clamp.

        When *print_oriented* is ``False`` (default), selectors match the
        upright assembled :attr:`solid` / :meth:`to_assembly` coordinates.
        When *print_oriented* is ``True``, selectors match
        :meth:`print_plate` with spacing *plate_gap*.
        """
        if print_oriented:
            if plate_gap <= 0.0:
                raise ValueError(f"plate_gap must be > 0, got {plate_gap}")
            base_print = self.base.print_solid()
            clamp_print = self.clamp.solid
            bb_base = base_print.bounding_box()
            bb_clamp = clamp_print.bounding_box()
            dy = (bb_base.ymax + plate_gap) - bb_clamp.ymin
            bbox_mm = (
                (
                    min(bb_base.xmin, bb_clamp.xmin),
                    min(bb_base.ymin, bb_clamp.ymin + dy),
                    min(bb_base.zmin, bb_clamp.zmin),
                ),
                (
                    max(bb_base.xmax, bb_clamp.xmax),
                    max(bb_base.ymax, bb_clamp.ymax + dy),
                    max(bb_base.zmax, bb_clamp.zmax),
                ),
            )
            clamp_offset = (0.0, dy, 0.0)
        else:
            bb = self._solid.bounding_box()
            bbox_mm = ((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax))
            clamp_offset = (0.0, 0.0, 0.0)

        return build_mount_assembly_intent(
            part_name="injs2065_servo_mount_assembly",
            title="INJORA INJS2065 LEGO Technic 2-Piece Servo Mount Assembly",
            summary=(
                "2-piece support-free, glue-free INJORA INJS2065 (7 kg & PRO) LEGO "
                "Technic servo mount combining Injs2065ServoMountBase and "
                "Injs2065ServoMountClamp."
            ),
            tags=(
                "servo",
                "servo-mount",
                "assembly",
                "injs2065",
                "injora",
                "lego-technic",
            ),
            model_fqn=(
                "vibe_cading.lego_adapters.servos.injs2065.servo_mount."
                "Injs2065ServoMountAssembly"
            ),
            profile=self.profile,
            bodies=self.to_assembly().to_body_specs(),
            bbox_mm=bbox_mm,
            base_intent=self.base.manufacturing_intent(print_oriented=print_oriented),
            clamp_intent=self.clamp.manufacturing_intent(),
            clamp_offset=clamp_offset,
            print_oriented=print_oriented,
        )
