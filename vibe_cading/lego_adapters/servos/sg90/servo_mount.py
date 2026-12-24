# SPDX-License-Identifier: Apache-2.0

"""
SG90 servo case / housing – "loose fit" variant.

Reverse-engineered from ``servo+box_loose+fit.stp`` (CATIA V5, 2024-01-31).

The case is a 24 × 24 mm outer-shell box that wraps around an SG90 micro-servo
and presents LEGO-Technic-compatible mounting clusters on the top face.

Coordinate system
-----------------
* Origin is centred in X, with the box centre Y aligned to the servo shaft
  (Y = −5.6 mm is the shaft axis; the outer box spans Y = −17.6 to +6.4).
* Z = 0 is the bottom opening of the case.  The STEP file has its Z origin at
  18.8 mm above this; all dimensions here are expressed relative to Z = 0.

Geometry summary (all dimensions in mm)
----------------------------------------
Outer box
    24 × 24 mm in XY, vertical corner fillet R = 4 mm.
    Total height Z = 0 to Z = 21.2.

Servo cavity (open bottom and far +Y face)
    Inner pocket from Z = 0 up to the shelf at Z = 5.7.
    Width  X: ±6.9 mm  → 13.8 mm inside
    Front wall at Y = −10.8 mm; back is open (breaks through the outer +Y wall).

Side-wall LEGO pin holes (3 per side, 8 mm pitch)
    Each hole is a round bore Ø 4.8 mm through a 1 mm deep × 5.05 mm tall
    rectangular recess cut into the outer X wall.
    The recess is 1 mm deep; the round bore continues 3 mm further (total 4 mm).
    Hole centres at Y = 2.4, −5.6, −13.6;  Z = 9.2 (mid-wall height).

Side-face M2 mounting screws (2 per side, X direction)
    Ø 3 mm bores at (X = ±9.5,  Y = −4.338 and −6.862),  Z = 6.7–11.7 mm.

Top plate with servo shaft opening
    8 mm solid plate (Z = 13.2 to 21.2) with a central stepped shaft clearance hole
    (R = 3.75 mm exit bore through the 1.00 mm ceiling Z = 20.2-21.2, opening to
    the R = 5.15 mm spring pocket below Z = 20.2).

Top Face LEGO holes (Technic pin and axle grid)
    The top face (Z = 21.2) is perfectly flat, allowing the piece to be 3D printed
    UPSIDE-DOWN (face down on the bed) completely without supports. The cavity
    forms stable bridging layers naturally.
    It contains 4 standard Technic pin holes at the corner positions:
        (±8, 2.4)  and  (±8, −13.6)
    and 4 Technic axle holes around the shaft perimeter:
        (±8, −5.6)  and  (0, 2.4) and (0, −13.6)
    These holes cut downwards from Z = 21.2 down to Z = 13.2.
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import PIN_HOLE_DIAMETER, STUD_PITCH
from vibe_cading.lego.cutters.technic_axle_hole import TechnicAxleHole
from vibe_cading.lego.cutters.technic_pin_hole import (
    TECHNIC_PIN_CB_DEPTH,
    TECHNIC_PIN_CB_DIAMETER,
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


class ServoMountBase:
    """Parametric SG90 servo housing – Full mount main body.

    Designed to accept an SG90 micro-servo body and attaches to a Clamp piece
    to hold both tabs. The top face carries four 2 × 2 snap-post clusters.

    Parameters
    ----------
    outer_size : float
        Square outer footprint (mm). Default 24.0.
    total_height : float
        Full height from open bottom to top face (mm). Default 21.2.
    corner_r : float
        Outer vertical corner fillet radius (mm). Default 4.0.
    cavity_depth : float
        Depth of the open-bottom servo cavity  (Z = 0 → shelf). Default 5.7.
    cavity_half_x : float
        Half-width of the servo cavity in X (mm). Default 6.9.
    cavity_front_y : float
        Inner front (−Y) wall of the cavity (mm). Default −10.8.
    cavity_back_y : float
        Inner back (+Y) wall of the cavity (mm). Default 5.8.
    cavity_corner_r : float
        Fillet radius on inner cavity vertical corners (mm). Default 0.9.
    servo_center_y : float
        Y position of the servo shaft axis (mm). Default −5.6.
    pin_hole_r : float
        Radius of the side-wall LEGO pin bores (mm). Default PIN_HOLE_DIAMETER/2.
    pin_hole_ys : tuple[float, ...]
        Y centres of the three side holes (mm). Default (2.4, −5.6, −13.6).
    pin_hole_z : float
        Z height of side hole centres (mm). Default 9.2.
    pin_recess_depth : float
        Depth of the outer flanged recess (mm). Default 1.0.
    shaft_hole_r : float
        Radius of the top-face servo shaft opening (mm). Default 4.8.
    top_plate_z : float
        Z where the top plate / snap posts begin (mm). Default 13.2.
    top_pin_positions : tuple[tuple[float, float], ...]
        (x, y) centres of the four Technic pin holes on the top face. Default (±8, 2.4 / −13.6).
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

    SHAFT_HOLE_R: float = 4.8
    # Internal servo-saver spring pocket & top shaft exit bore (snapped to 0.20 mm grid)
    SPRING_CEILING_Z: float = 20.2  # 1.00 mm (5-layer) ceiling below TOTAL_HEIGHT=21.2
    SHAFT_EXIT_R: float = 3.75      # Ø 7.50 mm clears R=3.60 ShaftBody barrel (+0.15 mm)
    # Clearances for single precision cuts
    COLLAR_R: float = 6.5           # main collar clearance
    GEAR_BOSS_R: float = 2.7        # secondary boss clearance
    GEAR_BOSS_Y_OFFSET: float = 5.7 # offset of secondary boss from shaft

    # Dovetail constants
    DOVETAIL_NECK_HW: float = 1.0
    DOVETAIL_TAIL_HW: float = 1.4

    # Bottom screw hole (visible from open cavity bottom)
    BOTTOM_SCREW_Y: float = -14.3  # Y centre of the countersunk screw hole
    BOTTOM_SCREW_R: float = 0.80    # bore radius
    BOTTOM_SCREW_CS_R: float = 1.43 # countersink entry radius at Z = 0
    BOTTOM_SCREW_CS_DEPTH: float = 0.50  # countersink depth
    BOTTOM_SCREW_DEPTH: float = 9.0  # total bore depth

    TOP_PLATE_Z: float = 13.2   # Z=32 in STEP (32 − 18.8)
    ARM_INNER_X: float = 6.8    # Inner X boundary of the clamp side-arms and wedge lock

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
    ):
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

        if self.total_height <= self.SPRING_CEILING_Z:
            raise ValueError(
                f"total_height ({self.total_height}) must be > SPRING_CEILING_Z ({self.SPRING_CEILING_Z})"
            )

        self._solid: Solid = self._build()

    # ── helpers ─────────────────────────────────────────────────────────────

    @property
    def _half(self) -> float:
        return self.outer_size / 2   # 12.0

    # ── build pipeline ───────────────────────────────────────────────────────

    def _build(self) -> Solid:
        part = self._outer_shell()
        part = self._cut_shaft_hole(part)
        part = self._cut_servo_cavity(part)
        part = self._cut_pin_holes(part)
        part = self._cut_bottom_screw(part)
        part = self._cut_top_holes(part)
        part = self._cut_clamp_lock(part)
        part = self._cut_back_corners(part)

        assert part.solid_count == 1, "Expected single solid, got multiple pieces"
        return part

    # ── 1. Outer shell ───────────────────────────────────────────────────────

    def _outer_shell(self) -> Solid:
        """Box: 24 × 24 mm, closed top. Front (-Y) corners have R=4 mm, back (+Y) are flat."""
        bd = require_build123d("ServoMountBase")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        # By leaving the back (+Y) corners sharp/flat, the clamp's sharp step perfectly aligns.
        box = bd.Box(self.outer_size, self.outer_size, self.total_height, align=align_min)

        # Only fillet the two front corners (y < 0 in local rect coordinates)
        front_edges = [e for e in box.edges().filter_by(bd.Axis.Z) if e.center().Y < 0]
        box = box.fillet(self.corner_r, front_edges)
        return Solid.from_native(box).translate((0.0, self.servo_center_y, 0.0))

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

    # ── 3. LEGO-style pin and axle holes through X side walls ───────────────

    def _cut_pin_holes(self, part: Solid) -> Solid:
        """Three standard Technic pin holes per X side, each 1 stud deep."""
        bd = require_build123d("ServoMountBase")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)

        h = self._half   # 12.0
        hz = self.pin_hole_z

        # We build a custom cutter with an outside counterbore but NO inside counterbore.
        # The standard TechnicPinHole has counterbores on both ends, which would pierce
        # and scar the inner servo cavity walls because it intersects the collar space.
        # Profile-awareness inherited from TechnicPinHole.__init__ default fit="slip".
        base_bore = TechnicPinHole(depth=STUD_PITCH, counterbore_depth=0.0).solid
        cb_bottom = Solid.from_native(
            bd.Cylinder(
                radius=TECHNIC_PIN_CB_DIAMETER / 2.0,
                height=TECHNIC_PIN_CB_DEPTH,
                align=align_min,
            )
        )
        cutter = base_bore.union(cb_bottom)

        for y in self.pin_hole_ys:
            part = part.cut(orient_to_neg_x(cutter, -h, y, hz))
            part = part.cut(orient_to_pos_x(cutter, h, y, hz))
        return part

    # ── 4. Shaft bore + boss clearance ───────────────────────────────────────────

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

    # ── 5b. Bottom screw hole ─────────────────────────────────────────────────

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

        # We need an infinite cut to ensure cutters cleanly pierce Z=21.2 without coincident face artifacts
        axle_cutter = TechnicAxleHole(depth=depth + 1.0).solid

        base_pin = TechnicPinHole.standard(depth=depth).solid
        top_cb_overcut = Solid.from_native(
            bd.Pos(0.0, 0.0, depth)
            * bd.Cylinder(
                radius=TECHNIC_PIN_CB_DIAMETER / 2.0,
                height=2.0,
                align=align_min,
            )
        )
        pin_cutter = base_pin.union(top_cb_overcut)

        axle_positions = [
            (0.0, 2.4), (0.0, -13.6),
            (-8.0, -5.6), (8.0, -5.6),
        ]

        for x, y in self.top_pin_positions:
            part = part.cut(pin_cutter.translate((x, y, z0)))
        for x, y in axle_positions:
            part = part.cut(axle_cutter.translate((x, y, z0)))
        return part

    # ── 7. Holes for the Clamp ───────────────────────────────────────────────

    def _cut_clamp_lock(self, part: Solid) -> Solid:
        """Cut a vertical dovetail socket for the clamp to slide into from the top.
        This provides a secure lateral interlock without Y-axis bridging overhead.
        Designed to be secured permanently with super glue.
        """
        center_x = (self.arm_inner_x + self._half) / 2.0

        from vibe_cading.mechanical.joints import DovetailJoint

        joint = DovetailJoint(
            neck_width=self.DOVETAIL_NECK_HW * 2.0,
            tail_width=self.DOVETAIL_TAIL_HW * 2.0,
            depth=2.0,
            length=3.7,
            clearance=0.05,
        )

        # DovetailJoint bakes a 1 mm entry overlap into ``to_cutter`` — the
        # host body's external face sits well past this, so volume parity holds.
        socket_cutter = joint.to_cutter()

        # Extrude vertically just enough to house the half-height (3.0mm) clamp pin (plus 0.2mm Z clearance)
        # This leaves the upper half of the base's locking face intact.
        socket_right = socket_cutter.rotate("Z", 180.0).translate((center_x, 6.4, -0.5))
        socket_left = socket_cutter.rotate("Z", 180.0).translate((-center_x, 6.4, -0.5))

        # Cut on both arms
        part = part.cut(socket_right)
        part = part.cut(socket_left)
        return part

    # ── 8. Round back corners below clamp arm ────────────────────────────────

    def _cut_back_corners(self, part: Solid) -> Solid:
        """Round the back (+Y) corners of the main body ONLY above the clamp arm (Z >= 6.0).
        This removes the sharp vertical edges perfectly flush with the 6mm thick arm.
        """
        bd = require_build123d("ServoMountBase")
        r = self.corner_r
        cx = self._half - r
        cy = (self.servo_center_y + self._half) - r

        # Start at Z=6.0 (where the clamp arm ends) and cut upwards to the top face
        # We add 1.0 mm to the cut height to ensure an infinite cutter overcut past Z=21.2
        z_start = 6.0
        cut_h = (self.total_height - z_start) + 1.0

        # Build a negative fillet cutter tool using exact centers
        tool = Solid.from_native(
            bd.Pos(cx, cy, z_start)
            * bd.Box(
                r + 1.0,
                r + 1.0,
                cut_h,
                align=(bd.Align.MIN, bd.Align.MIN, bd.Align.MIN),
            )
        )
        cyl = Solid.from_native(
            bd.Pos(cx, cy, z_start)
            * bd.Cylinder(
                radius=r,
                height=cut_h,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
        )

        # Determine the shape of the corner to remove, positioned at the correct Z
        corner_tool = tool.cut(cyl)
        corner_tool_left = Solid.from_native(
            bd.mirror(bd.Solid(corner_tool.to_ocp()), about=bd.Plane.YZ)
        )

        # Cut right corner and mirror to the left
        part = part.cut(corner_tool)
        part = part.cut(corner_tool_left)
        return part



    @property
    def solid(self) -> Solid:
        return self._solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a default ServoMountBase + matched ServoMountClamp."""
        base = cls()
        clamp = ServoMountClamp(
            outer_x=base.outer_size / 2,
            arm_inner_x=base.arm_inner_x,
        )
        return [
            (base.solid,  "ServoMountBase",  "royalblue"),
            (clamp.solid, "ServoMountClamp", "gold"),
        ]


class ServoMountClamp:
    """Clamp arm for the full servo mount.

    This U-shaped bridge attaches to the cut step-notches of `ServoMountBase` (at Y=4.4),
    extends around the servo body, and provides a mounting pad for the second
    servo tab (located at Y=13.5 in Assembly coordinates) with a firm 6mm thick
    screwing block to resist spring-induced tilting.

    It is designed to be printed flat on its bottom face (Z=0).
    """

    def __init__(self, outer_x: float = 12.0, arm_inner_x: float = 6.8):
        self.outer_x = outer_x
        self.arm_inner_x = arm_inner_x
        self.neck_hw = ServoMountBase.DOVETAIL_NECK_HW
        self.tail_hw = ServoMountBase.DOVETAIL_TAIL_HW
        # Center the screw holes in the main clamp arm thickness
        self.hole_x = (self.outer_x + self.arm_inner_x) / 2.0
        self._solid: Solid = self._build()

    def _build(self) -> Solid:
        bd = require_build123d("ServoMountClamp")
        # Base dimensions (in assembly coordinates):
        # We start the clamp deep inside the base's locking steps.
        # Apply a 0.05 mm Y-axis clearance gap for the primary planar mating face
        gap = 0.05

        w_out = self.outer_x
        w_in = self.arm_inner_x

        clamp_y_start = 6.4 + gap

        pts = [
            (-w_in, clamp_y_start),
            (-w_out, clamp_y_start),
            (-w_out, 16.8),
            (w_out, 16.8),
            (w_out, clamp_y_start),
            (w_in, clamp_y_start),
            (w_in, 11.1),
            (-w_in, 11.1),
        ]
        clamp_profile = bd.extrude(
            bd.Face(bd.Wire(bd.Polyline(pts, close=True))),
            amount=6.0,
            dir=(0, 0, 1),
        )

        # Round the two outer back corners (near Y=16.8) to match the main base
        back_edges = [
            e for e in clamp_profile.edges().filter_by(bd.Axis.Z) if e.center().Y > 16.0
        ]
        clamp = Solid.from_native(clamp_profile.fillet(4.0, back_edges))

        # Add the vertical dovetail pins
        from vibe_cading.mechanical.joints import DovetailJoint

        center_x = self.hole_x
        pin_y_start = clamp_y_start
        pin_y_end = 4.4

        joint = DovetailJoint(
            neck_width=self.neck_hw * 2.0,
            tail_width=self.tail_hw * 2.0,
            depth=(pin_y_start - pin_y_end),
            length=3.0,
            clearance=0.0,
        )

        pin_tool = joint.male(overlap=1.0)

        pin_right = pin_tool.rotate("Z", 180.0).translate((center_x, pin_y_start, 0.0))
        pin_left = pin_tool.rotate("Z", 180.0).translate((-center_x, pin_y_start, 0.0))

        clamp = clamp.union(pin_right)
        clamp = clamp.union(pin_left)

        # (Horizontal mounting screws removed in favor of glue + vertical dovetail)

        # Add the vertical screw hole for the servo tab.
        # The tab hole is at Y=13.5 (19.1 in servo coords - 5.6).
        # We need a countersunk hole matching the base: bore R=0.8
        tab_cutter = _build_countersunk_screw_cutter(
            bore_r=0.8,
            bore_depth=6.0,
            cs_r=1.43,
            cs_depth=0.5,
            center=(0.0, 13.5, 0.0),
        )
        clamp = clamp.cut(tab_cutter)

        assert clamp.solid_count == 1, "Expected single solid, got multiple pieces"
        return clamp

    @property
    def solid(self) -> Solid:
        return self._solid


class ServoMountAssembly:
    """Pre-arranged print plate / assembly containing both base and clamp.

    Since the clamp and base are designed to sit flush on Z=0 and are spaced
    along the Y axis, they can be exported as a single compound STEP file
    for easy importing into slicers.
    """
    def __init__(self):
        self.base = ServoMountBase()
        self.clamp = ServoMountClamp(
            outer_x=self.base.outer_size / 2,
            arm_inner_x=self.base.arm_inner_x
        )
        self._solid: Solid = Solid.compound((self.base.solid, self.clamp.solid))

    @property
    def solid(self) -> Solid:
        return self._solid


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
    buttress rises upward and outward into the curved rear tail with zero
    non-cylinder C1 overhangs, zero cantilevered C2 ceilings, and zero floating
    islands (C5).

    Documented accepted DfAM deviations (inherited verbatim from standard LEGO
    Technic hole geometry on :class:`ServoMountBase` so pins seat flush without
    post-print drilling, printable on FDM without slicer supports):

    * **OH5 (bed-opening pin counterbores):** the 4 top corner
      :class:`TechnicPinHole` counterbores (``Ø 6.2 mm``, ``1.0 mm`` deep) open
      toward the build plate, leaving a ``~0.55-0.65 mm`` annular collar seat at
      ``Z_print = 1.0 mm`` (reported as 4 ``interior_free_edge`` ceilings in C2).
    * **OH3 (horizontal side pin bores):** the 4 side-wall
      :class:`TechnicPinHole` bores (``Z_asm = 9.2 mm``) stay circular rather
      than teardrop to preserve standard LEGO pin engagement (reported as curved
      ``CYLINDER`` tops in C1).
    * **C3 (front-corner counterbore grazing):** the front side pin-hole
      ``Ø 6.2 mm`` counterbore at ``Y = -13.6`` grazes the ``R = 4.0 mm`` outer
      front corner fillet near ``(±11.0, -16.2)`` (identical to
      :class:`ServoMountBase`).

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
        """Cut two profile-resolved Technic pin holes per X side (1 stud deep, outer CB only)."""
        h = self._half
        hz = self.pin_hole_z
        # Outer counterbore only ("entry") prevents scarring the inner servo collar cavity.
        cutter = TechnicPinHole.standard(
            depth=STUD_PITCH,
            profile=self.profile,
            counterbore_ends="entry",
        ).to_cutter()

        for y in self.pin_hole_ys:
            part = part.cut(orient_to_neg_x(cutter, -h, y, hz))
            part = part.cut(orient_to_pos_x(cutter, h, y, hz))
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
        axle_cutter = TechnicAxleHole(depth=depth + 1.0, profile=self.profile).to_cutter()
        base_pin = TechnicPinHole.standard(depth=depth, profile=self.profile).to_cutter()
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


