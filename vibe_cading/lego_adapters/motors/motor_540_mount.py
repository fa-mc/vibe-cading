# SPDX-License-Identifier: Apache-2.0

"""Two-piece strict Control+ XL LEGO Technic housing for 540/550 RC motors.

Provides :class:`Motor540RearPlate`, :class:`Motor540FrontNose`, and
:class:`Motor540MountAssembly` staying strictly inside the authentic LEGO
Control+ XL ``3×5`` (Layer 2) + ``3×3`` (Layer 1) stud envelopes with zero
external screw ears:

Coordinate system (assembled upright frame)
-------------------------------------------
* ``Z = 0.0``: 540/550 motor faceplate seat plane (rear face of
  :class:`Motor540RearPlate`).
* ``Z = 0.0..8.0`` (Layer 2): :class:`Motor540RearPlate` — strict ``3×5``
  studs (``39.8 × 23.8 × 8.0 mm``), 6 horizontal side ``TechnicPinHole``s,
  ``Ø13.0 × 3.7 mm`` crown pilot + 45 deg transition + ``Ø14.0 mm`` coupler
  cavity, ``2× M3`` 90 deg flat-head countersunk screw holes on ``25.0 mm``
  PCD (``±8.839, ±8.839``) recessed ``0.70 mm`` below ``Z = 8.0`` for ISO 10642
  ``M3 × 10`` flat heads, and ``2×`` straight drop-in press-fit pin sockets at
  ``(-8.0, +8.0)`` and ``(+8.0, -8.0)``.
* ``Z = 8.0..16.0`` (Layer 1): :class:`Motor540FrontNose` — strict ``3×3``
  studs (``23.8 × 23.8 × 8.0 mm``), 4 front Control+ XL pin holes
  (``counterbore_chamfer="far"`` for support-free upside-down printing),
  4 side pin holes, ``Ø8.8 mm`` center coupler bore (clears both the flush
  radial M3×2.5 grub screw and the 6.0 mm hex output shaft during straight
  drop-in), and ``2×`` integral ``Ø4.80 × 5.0 mm`` press-fit alignment pins
  extending from ``Z = 8.0`` down to ``Z = 3.0``.
"""

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.design.intent import ManufacturingIntent
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.lego.constants import STUD_PITCH
from vibe_cading.lego.cutters.technic_pin_hole import (
    TECHNIC_PIN_CB_DIAMETER,
    TechnicPinHole,
)
from vibe_cading.lego_adapters._wall_helpers import orient_to_neg_x, orient_to_pos_x
from vibe_cading.lego_adapters.motors._constants import (
    FRONT_CB_DEPTH,
    FRONT_CB_DIA,
    HOUSING_BED_CHAMFER,
    JOIN_PIN_CHAMFER,
    JOIN_PIN_DIA,
    JOIN_PIN_LEN,
    JOIN_PIN_ROOT_FLARE,
    JOIN_PIN_XY,
    JOIN_SOCKET_CHAMFER,
    JOIN_SOCKET_DEPTH,
    L1_BORE_DIA,
    L1_SIZE,
    L2_CAVITY_DIA,
    L2_HEIGHT,
    L2_WIDTH,
    LAYER_THICK,
    MOTOR_BOSS_DEPTH,
    MOTOR_BOSS_DIA,
    MOTOR_SCREW_HEAD_DIA,
    MOTOR_SCREW_PCD,
    MOTOR_SCREW_RECESS,
    OUTER_CORNER_RADIUS,
    SIDE_PIN_DEPTH,
)
from vibe_cading.lego_adapters.motors._intent_helpers import (
    build_front_nose_intent,
    build_mount_assembly_intent,
    build_rear_plate_intent,
)
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.print_settings import (
    ProfileSpec,
    ToleranceProfile,
    resolve_profile,
)
from vibe_cading.protocols import AssemblyPiece

_API_RELATIONS = {
    "Motor540RearPlate": {
        "related_classes": [
            "Motor540FrontNose",
            "Motor540MountAssembly",
            "Motor540AxleCoupler",
            "Motor540HexCoupler",
            "Motor540MountKit",
        ],
        "mating_plane": (
            "Z=0 motor faceplate seat (print bed) with Ø13.0x3.7 mm crown pilot "
            "and 2x M3 90-deg flathead screws on 25.0 mm PCD; Z=8.0 Layer 1 seam "
            "with 2x Ø4.8+2*press.radial x 5.3 mm pin sockets at (-8,+8)/(+8,-8)"
        ),
    },
    "Motor540FrontNose": {
        "related_classes": [
            "Motor540RearPlate",
            "Motor540MountAssembly",
            "Motor540AxleCoupler",
            "Motor540HexCoupler",
            "Motor540MountKit",
        ],
        "mating_plane": (
            "Upright .solid: Z=8.0 Layer 2 seam (pins Z=3.0..8.0 at (-8,+8)/(+8,-8)), "
            "Z=16.0 front Control+ XL face with Ø8.8 mm coupler bore; "
            ".print_solid() flips Z=16.0 onto Z=0 with alignment pins pointing +Z"
        ),
    },
    "Motor540MountAssembly": {
        "assembly_members": ["Motor540RearPlate", "Motor540FrontNose"],
        "related_classes": [
            "Motor540MountKit",
            "Motor540AxleCoupler",
            "Motor540HexCoupler",
        ],
        "mating_plane": (
            "Upright frame: Z=0 540/550 motor faceplate seat, Z=8.0 RearPlate/FrontNose "
            "seam, Z=16.0 front Control+ XL face; FrontNose drops straight along -Z "
            "onto dual press-fit alignment pins"
        ),
    },
}


def _require_finite_float(value: object, *, name: str) -> float:
    """Validate that *value* is a finite non-bool real number and return ``float``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return float(value)


def _side_pin_cutter(prof: ToleranceProfile, depth: float) -> Solid:
    """Build a standard round horizontal TechnicPinHole cutter (both counterbores)."""
    return TechnicPinHole(
        depth=depth,
        fit="slip",
        profile=prof,
        counterbore_ends="both",
    ).to_cutter(profile=prof)


class Motor540RearPlate:
    """Piece A (Layer 2, ``Z = 0..8.0 mm``): strict ``3×5`` 540/550 motor rear plate.

    Bolts directly to a standard 540/550 brushed RC motor faceplate using two
    ISO 10642 ``M3 × 10`` flat-head countersunk screws on a ``25.0 mm`` PCD
    (45 deg diagonal ``(±8.839, ±8.839)``), centers on the ``Ø13.0 × 3.7 mm``
    motor crown, clears the captive ``Ø13.0 mm`` coupler hub inside a
    ``Ø14.0 mm`` cavity, provides 6 full-depth horizontal side Technic pin
    holes (3 per short side), and receives :class:`Motor540FrontNose`'s dual
    straight drop-in press-fit alignment pins at ``(-8.0, +8.0)`` and
    ``(+8.0, -8.0)``.

    Print orientation
    -----------------
    ``.solid`` sits flat on its motor-mating face (``Z = 0.0``) ready for
    support-free FDM printing (0.4 mm B1 bed chamfer, 45 deg crown-to-cavity
    step, upward-opening 90 deg M3 countersinks and press-fit sockets).

    Documented accepted DfAM deviations
    -----------------------------------
    * **OH3 horizontal circular pin holes:** all 6 side Technic pin holes stay
      standard round (no teardrop) for authentic LEGO engagement.
    * **Strict 3-stud M3 countersink top scallop & side-CB membrane:** because
      the 25.0 mm motor PCD places M3 screw centers 3.06 mm from the strict
      ``Y = ±11.90 mm`` 3-stud outer wall, the ``Ø6.40 mm`` (``R = 3.20 mm``)
      flat-head mouth breaks out by 0.14 mm over the top 0.70 mm recess and
      leaves a thin ``0.18–0.23 mm`` membrane to the neighboring inner side-pin
      counterbore near ``(±11.95, ±8.84, 7.0–7.2)`` while preserving
      ``>= 1.26 mm`` solid wall around the shank below.

    Parameters
    ----------
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via :func:`resolve_profile`.
    motor_boss_dia : float
        Nominal 540/550 motor centering crown OD (mm). Default ``13.0``.
    motor_boss_depth : float
        Motor centering crown pilot depth (mm). Default ``3.7``.
    motor_screw_pcd : float
        Bolt circle diameter for the 2× M3 flat-head mounting screws (mm).
        Default ``25.0``.
    cavity_dia : float
        Internal coupler rear-hub spin cavity diameter (mm). Default ``14.0``.
    join_pin_dia : float
        Nominal diameter of mating alignment pins (mm); socket ID is
        ``join_pin_dia + 2 * profile.press.radial``. Default ``4.8``.
    join_socket_depth : float
        Blind press-fit alignment pin socket depth from ``Z = 8.0`` (mm).
        Default ``5.3``.
    bed_chamfer : float
        45 deg B1 elephant's-foot chamfer on the ``Z = 0`` outer perimeter (mm).
        Default ``0.4``.
    """

    LAYER_THICK: float = LAYER_THICK
    WIDTH: float = L2_WIDTH
    HEIGHT: float = L2_HEIGHT
    CORNER_R: float = OUTER_CORNER_RADIUS
    MOTOR_BOSS_DIA: float = MOTOR_BOSS_DIA
    MOTOR_BOSS_DEPTH: float = MOTOR_BOSS_DEPTH
    MOTOR_SCREW_PCD: float = MOTOR_SCREW_PCD
    MOTOR_SCREW_HEAD_DIA: float = MOTOR_SCREW_HEAD_DIA
    MOTOR_SCREW_RECESS: float = MOTOR_SCREW_RECESS
    CAVITY_DIA: float = L2_CAVITY_DIA
    SIDE_PIN_DEPTH: float = SIDE_PIN_DEPTH
    SIDE_PIN_YS: tuple[float, ...] = (-STUD_PITCH, 0.0, STUD_PITCH)
    JOIN_PIN_XY: float = JOIN_PIN_XY
    JOIN_PIN_DIA: float = JOIN_PIN_DIA
    JOIN_SOCKET_DEPTH: float = JOIN_SOCKET_DEPTH
    JOIN_SOCKET_CHAMFER: float = JOIN_SOCKET_CHAMFER
    BED_CHAMFER: float = HOUSING_BED_CHAMFER

    def __init__(
        self,
        profile: ProfileSpec = None,
        *,
        motor_boss_dia: float = MOTOR_BOSS_DIA,
        motor_boss_depth: float = MOTOR_BOSS_DEPTH,
        motor_screw_pcd: float = MOTOR_SCREW_PCD,
        cavity_dia: float = CAVITY_DIA,
        join_pin_dia: float = JOIN_PIN_DIA,
        join_socket_depth: float = JOIN_SOCKET_DEPTH,
        bed_chamfer: float = BED_CHAMFER,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.motor_boss_dia = _require_finite_float(motor_boss_dia, name="motor_boss_dia")
        self.motor_boss_depth = _require_finite_float(motor_boss_depth, name="motor_boss_depth")
        self.motor_screw_pcd = _require_finite_float(motor_screw_pcd, name="motor_screw_pcd")
        self.cavity_dia = _require_finite_float(cavity_dia, name="cavity_dia")
        self.join_pin_dia = _require_finite_float(join_pin_dia, name="join_pin_dia")
        self.join_socket_depth = _require_finite_float(join_socket_depth, name="join_socket_depth")
        self.bed_chamfer = _require_finite_float(bed_chamfer, name="bed_chamfer")

        if self.motor_boss_dia <= 0.0:
            raise ValueError(f"motor_boss_dia must be > 0, got {self.motor_boss_dia}")
        if self.motor_boss_depth <= 0.0 or self.motor_boss_depth >= self.LAYER_THICK - 1.0:
            raise ValueError(
                f"motor_boss_depth ({self.motor_boss_depth}) must lie in (0, {self.LAYER_THICK - 1.0})"
            )
        if self.cavity_dia < self.motor_boss_dia:
            raise ValueError(
                f"cavity_dia ({self.cavity_dia}) must be >= motor_boss_dia ({self.motor_boss_dia})"
            )
        boss_r = self.motor_boss_dia / 2.0 + self.profile.slip.radial
        cav_r = self.cavity_dia / 2.0
        if boss_r > cav_r + 1e-6:
            raise ValueError(
                f"profile-cleared boss radius ({boss_r:.3f}) exceeds cavity radius ({cav_r:.3f})"
            )
        step_h = max(0.0, cav_r - boss_r)
        if self.motor_boss_depth + step_h >= self.LAYER_THICK - 0.5:
            raise ValueError(
                f"crown pilot + 45-deg step ({self.motor_boss_depth + step_h:.2f} mm) "
                f"leaves < 0.5 mm cavity depth below LAYER_THICK ({self.LAYER_THICK})"
            )
        hd_r = self.MOTOR_SCREW_HEAD_DIA / 2.0
        if (self.motor_screw_pcd / 2.0) - hd_r - cav_r < 0.8:
            raise ValueError(
                f"motor_screw_pcd ({self.motor_screw_pcd} mm) leaves < 0.8 mm wall "
                f"between M3 countersink (R={hd_r:.2f}) and Ø{self.cavity_dia} mm cavity"
            )
        if self.join_pin_dia <= 0.0:
            raise ValueError(f"join_pin_dia must be > 0, got {self.join_pin_dia}")
        if not (1.0 <= self.join_socket_depth <= self.LAYER_THICK - 1.0):
            raise ValueError(
                f"join_socket_depth ({self.join_socket_depth}) must lie in [1.0, {self.LAYER_THICK - 1.0}]"
            )
        if self.bed_chamfer < 0.0 or self.bed_chamfer >= 1.5:
            raise ValueError(f"bed_chamfer ({self.bed_chamfer}) must lie in [0, 1.5)")

        sh_r = float(METRIC_SIZES["M3"]["clearance"]) / 2.0 + self.profile.free.radial
        hd_r = self.MOTOR_SCREW_HEAD_DIA / 2.0
        if sh_r >= hd_r:
            raise ValueError(
                f"M3 clearance shank radius ({sh_r:.3f}) must be < countersink head radius ({hd_r:.3f})"
            )
        if self.LAYER_THICK - self.MOTOR_SCREW_RECESS - (hd_r - sh_r) <= 0.5:
            raise ValueError("M3 countersink leaves insufficient shank depth in rear plate")

        diag = (self.motor_screw_pcd / 2.0) / math.sqrt(2.0)
        if diag + sh_r > min(self.WIDTH, self.HEIGHT) / 2.0 - 0.8:
            raise ValueError(
                f"motor_screw_pcd ({self.motor_screw_pcd} mm) places M3 shank too close to "
                f"the strict {self.WIDTH}x{self.HEIGHT} mm plate boundary"
            )
        sock_r = self.join_pin_dia / 2.0 + self.profile.press.radial
        if self.JOIN_PIN_XY + sock_r > self.HEIGHT / 2.0 - 0.8:
            raise ValueError(
                f"join_pin_dia ({self.join_pin_dia} mm) breaches the plate outer edge "
                f"(socket reaches Y={self.JOIN_PIN_XY + sock_r:.2f} mm)"
            )
        if math.hypot(self.JOIN_PIN_XY, self.JOIN_PIN_XY) - sock_r - cav_r < 0.8:
            raise ValueError(
                f"join_pin_dia ({self.join_pin_dia} mm) leaves < 0.8 mm wall to "
                f"Ø{self.cavity_dia} mm center cavity"
            )

        self._solid: Solid = self._build()

    @property
    def boss_pilot_radius(self) -> float:
        """Profile-cleared motor centering crown pilot radius (mm)."""
        return self.motor_boss_dia / 2.0 + self.profile.slip.radial

    @property
    def socket_radius(self) -> float:
        """Profile-cleared press-fit alignment socket radius (mm)."""
        return self.join_pin_dia / 2.0 + self.profile.press.radial

    @property
    def motor_screw_xy(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """XY centers of the two 45-deg diagonal M3 flat-head mounting screws (mm)."""
        diag = (self.motor_screw_pcd / 2.0) / math.sqrt(2.0)
        return ((diag, diag), (-diag, -diag))

    @property
    def join_socket_xy(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """XY centers of the two press-fit alignment pin sockets (mm)."""
        return ((-self.JOIN_PIN_XY, self.JOIN_PIN_XY), (self.JOIN_PIN_XY, -self.JOIN_PIN_XY))

    def _build(self) -> Solid:
        bd = require_build123d("Motor540RearPlate")
        prof = self.profile

        # 1. Strict 3x5 base block (39.8 x 23.8 x 8.0 mm)
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY):
                bd.RectangleRounded(self.WIDTH, self.HEIGHT, self.CORNER_R)
            bd.extrude(amount=self.LAYER_THICK)
            if self.bed_chamfer > 0.0:
                bd.chamfer(
                    bp.edges().filter_by_position(bd.Axis.Z, -1e-4, 1e-4),
                    length=self.bed_chamfer,
                )
        plate = Solid.from_native(bp.part)

        # 2. Center motor boss pilot (Z=0..3.7) + 45-deg step + Ø14.0 coupler cavity
        boss_r = self.boss_pilot_radius
        cav_r = self.cavity_dia / 2.0
        step_h = max(0.0, cav_r - boss_r)

        with bd.BuildPart() as center_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(-0.05)):
                bd.Circle(boss_r)
            bd.extrude(amount=self.motor_boss_depth + 0.1)

            if step_h > 0.01:
                with bd.Locations((0.0, 0.0, self.motor_boss_depth)):
                    bd.Cone(
                        bottom_radius=boss_r,
                        top_radius=cav_r,
                        height=step_h,
                        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                    )

            with bd.BuildSketch(bd.Plane.XY.offset(self.motor_boss_depth + step_h - 0.05)):
                bd.Circle(cav_r)
            bd.extrude(amount=self.LAYER_THICK - (self.motor_boss_depth + step_h) + 0.15)
        plate = plate.cut(Solid.from_native(center_bp.part))

        # 3. 6 horizontal side Technic pin holes (3 per short side at Y = -8, 0, +8; Z = 4.0)
        pin_cutter = _side_pin_cutter(prof, self.SIDE_PIN_DEPTH)
        half_w = self.WIDTH / 2.0
        for py in self.SIDE_PIN_YS:
            plate = plate.cut(orient_to_pos_x(pin_cutter, half_w, py, self.LAYER_THICK / 2.0))
            plate = plate.cut(orient_to_neg_x(pin_cutter, -half_w, py, self.LAYER_THICK / 2.0))

        # 4. 2x M3 flat-head countersunk (90 deg) motor screws on 45-deg diagonal
        m3 = METRIC_SIZES["M3"]
        sh_r = float(m3["clearance"]) / 2.0 + prof.free.radial
        hd_r = self.MOTOR_SCREW_HEAD_DIA / 2.0
        cs_h = hd_r - sh_r
        z_recess = self.MOTOR_SCREW_RECESS
        z_cs_bot = self.LAYER_THICK - z_recess - cs_h

        with bd.BuildPart() as cs_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(-0.05)):
                bd.Circle(sh_r)
            bd.extrude(amount=z_cs_bot + 0.1)
            with bd.Locations((0.0, 0.0, z_cs_bot)):
                bd.Cone(
                    bottom_radius=sh_r,
                    top_radius=hd_r,
                    height=cs_h,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
            with bd.BuildSketch(bd.Plane.XY.offset(self.LAYER_THICK - z_recess - 0.02)):
                bd.Circle(hd_r)
            bd.extrude(amount=z_recess + 0.12)
        cs_cutter = Solid.from_native(cs_bp.part)

        for sx, sy in self.motor_screw_xy:
            plate = plate.cut(cs_cutter.translate((sx, sy, 0.0)))

        # 5. 2x Press-fit drop-in pin sockets at (-8.0, +8.0) and (+8.0, -8.0)
        sock_r = self.socket_radius
        z_sock_bot = self.LAYER_THICK - self.join_socket_depth
        ch = self.JOIN_SOCKET_CHAMFER

        with bd.BuildPart() as sock_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(z_sock_bot)):
                bd.Circle(sock_r)
            bd.extrude(amount=self.join_socket_depth + 0.1)
            # 45-deg entry chamfer extended +0.05 mm past Z = 8.0 to avoid top-edge slivers.
            with bd.Locations((0.0, 0.0, self.LAYER_THICK - ch)):
                bd.Cone(
                    bottom_radius=sock_r,
                    top_radius=sock_r + ch + 0.05,
                    height=ch + 0.05,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
        sock_cutter = Solid.from_native(sock_bp.part)

        for px, py in self.join_socket_xy:
            plate = plate.cut(sock_cutter.translate((px, py, 0.0)))

        assert plate.solid_count == 1, f"Motor540RearPlate expected 1 solid, got {plate.solid_count}"
        return plate

    @property
    def solid(self) -> Solid:
        """Assembled & print-ready rear plate solid (``Z = 0..8.0 mm``)."""
        return self._solid

    def manufacturing_intent(self) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this rear plate."""
        bb = self._solid.bounding_box()
        return build_rear_plate_intent(
            profile=self.profile,
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
            layer_thick=self.LAYER_THICK,
            l2_width=self.WIDTH,
            l2_height=self.HEIGHT,
            boss_r=self.boss_pilot_radius,
            boss_depth=self.motor_boss_depth,
            screw_xy=self.motor_screw_xy,
            screw_head_r=self.MOTOR_SCREW_HEAD_DIA / 2.0,
            socket_xy=self.join_socket_xy,
            socket_r=self.socket_radius,
            socket_depth=self.join_socket_depth,
            socket_chamfer=self.JOIN_SOCKET_CHAMFER,
            side_pin_ys=self.SIDE_PIN_YS,
            side_pin_depth=self.SIDE_PIN_DEPTH,
            side_pin_cb_r=TECHNIC_PIN_CB_DIAMETER / 2.0,
            bed_chamfer=self.bed_chamfer,
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a default Motor540RearPlate mated with Motor540FrontNose."""
        rear = cls(**kwargs)
        nose = Motor540FrontNose(
            profile=rear.profile,
            join_pin_dia=rear.join_pin_dia,
        )
        return [
            (rear.solid, "Motor540RearPlate", "lightgrey"),
            (nose.solid, "Motor540FrontNose", "steelblue"),
        ]


class Motor540FrontNose:
    """Piece B (Layer 1, ``Z_asm = 8.0..16.0 mm``): strict ``3×3`` Control+ XL front nose.

    Drops straight along ``-Z`` onto :class:`Motor540RearPlate` via two integral
    ``Ø4.80 × 5.0 mm`` press-fit alignment pins at ``(-8.0, +8.0)`` and
    ``(+8.0, -8.0)`` (``Z_asm = 3.0..8.0``) with 0.5 mm tip lead-in chamfers
    and 0.35 mm root reinforcement flares. Features all 4 front Control+ XL
    pin holes (``counterbore_chamfer="far"`` for support-free upside-down
    printing; use the 10 side pin holes when running front :class:`Mod1HexGear`
    pinions whose OD spans the front pin circle), 4 horizontal side pin holes,
    and an ``Ø8.8 mm`` center bore that slides cleanly over the 6.0 mm hex
    shaft (``Ø6.93 mm`` across corners) AFTER tightening the flush radial
    ``M3 × 2.5 mm`` grub screw.

    Orientation
    -----------
    * ``.solid`` returns the **assembled upright orientation**
      (``Z_asm = 3.0..16.0 mm``, alignment pins pointing ``-Z``).
    * :meth:`print_solid` returns the **bed-ready upside-down print orientation**
      (rotated 180 deg around X and shifted ``+16.0 mm`` so the flat front face
      sits on ``Z_print = 0.0`` and the alignment pins point ``+Z`` to
      ``Z_print = 13.0 mm``).

    Documented accepted DfAM deviations
    -----------------------------------
    * **OH3 horizontal circular pin holes:** the 4 side Technic pin holes stay
      standard round (no teardrop) for authentic LEGO engagement.
    * **C3 3×3 corner fillet grazing & bore-to-CB wall:** the ``Ø6.2 mm``
      side-pin counterbores at ``Y = ±8.0`` graze the ``R = 1.5 mm`` vertical
      outer corners of the strict ``23.8 × 23.8 mm`` block, and the ``Ø8.8 mm``
      center coupler bore leaves a ``0.60 mm`` annular wall to each front
      ``Ø6.0 mm`` pin counterbore (at ``X/Y = ±4.40..5.00 mm``, same strict
      3×3-stud LEGO envelope trade-off as
      :class:`~vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountBase`).

    Parameters
    ----------
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via :func:`resolve_profile`.
    bore_dia : float
        Center coupler clearance bore diameter (mm). Default ``8.8``.
    join_pin_dia : float
        Integral press-fit alignment pin OD (mm). Default ``4.8``.
    join_pin_len : float
        Alignment pin engagement length below ``Z = 8.0`` (mm). Default ``5.0``.
    bed_chamfer : float
        45 deg B1 elephant's-foot chamfer on the front face (``Z_asm = 16.0`` /
        ``Z_print = 0.0``) (mm). Default ``0.4``.
    """

    LAYER_THICK: float = LAYER_THICK
    SIZE: float = L1_SIZE
    CORNER_R: float = OUTER_CORNER_RADIUS
    BORE_DIA: float = L1_BORE_DIA
    FRONT_CB_DIA: float = FRONT_CB_DIA
    FRONT_CB_DEPTH: float = FRONT_CB_DEPTH
    FRONT_PIN_POSITIONS: tuple[tuple[float, float], ...] = (
        (STUD_PITCH, 0.0),
        (-STUD_PITCH, 0.0),
        (0.0, STUD_PITCH),
        (0.0, -STUD_PITCH),
    )
    SIDE_PIN_DEPTH: float = SIDE_PIN_DEPTH
    SIDE_PIN_YS: tuple[float, ...] = (-STUD_PITCH, STUD_PITCH)
    JOIN_PIN_XY: float = JOIN_PIN_XY
    JOIN_PIN_DIA: float = JOIN_PIN_DIA
    JOIN_PIN_LEN: float = JOIN_PIN_LEN
    JOIN_PIN_CHAMFER: float = JOIN_PIN_CHAMFER
    JOIN_PIN_ROOT_FLARE: float = JOIN_PIN_ROOT_FLARE
    BED_CHAMFER: float = HOUSING_BED_CHAMFER

    def __init__(
        self,
        profile: ProfileSpec = None,
        *,
        bore_dia: float = BORE_DIA,
        join_pin_dia: float = JOIN_PIN_DIA,
        join_pin_len: float = JOIN_PIN_LEN,
        bed_chamfer: float = BED_CHAMFER,
    ) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.bore_dia = _require_finite_float(bore_dia, name="bore_dia")
        self.join_pin_dia = _require_finite_float(join_pin_dia, name="join_pin_dia")
        self.join_pin_len = _require_finite_float(join_pin_len, name="join_pin_len")
        self.bed_chamfer = _require_finite_float(bed_chamfer, name="bed_chamfer")

        if self.bore_dia <= 0.0 or self.bore_dia >= 2.0 * STUD_PITCH - self.FRONT_CB_DIA - 0.8:
            raise ValueError(
                f"bore_dia ({self.bore_dia}) must lie in (0, {2.0 * STUD_PITCH - self.FRONT_CB_DIA - 0.8:.2f})"
            )
        if self.join_pin_dia <= 2.0 * self.JOIN_PIN_CHAMFER + 0.5:
            raise ValueError(
                f"join_pin_dia ({self.join_pin_dia}) too small for tip chamfer ({self.JOIN_PIN_CHAMFER})"
            )
        if self.JOIN_PIN_XY + self.join_pin_dia / 2.0 + self.JOIN_PIN_ROOT_FLARE > self.SIZE / 2.0 - 0.5:
            raise ValueError(
                f"join_pin_dia ({self.join_pin_dia}) breaches the {self.SIZE}x{self.SIZE} mm nose boundary"
            )
        if self.join_pin_len <= self.JOIN_PIN_CHAMFER + self.JOIN_PIN_ROOT_FLARE + 0.5:
            raise ValueError(
                f"join_pin_len ({self.join_pin_len}) too short for chamfer + root flare"
            )
        if self.join_pin_len >= self.LAYER_THICK:
            raise ValueError(
                f"join_pin_len ({self.join_pin_len}) must be < LAYER_THICK ({self.LAYER_THICK})"
            )
        if self.bed_chamfer < 0.0 or self.bed_chamfer >= 1.5:
            raise ValueError(f"bed_chamfer ({self.bed_chamfer}) must lie in [0, 1.5)")

        self._solid: Solid = self._build()

    @property
    def join_pin_xy(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """XY centers of the two integral alignment pins (mm)."""
        return ((-self.JOIN_PIN_XY, self.JOIN_PIN_XY), (self.JOIN_PIN_XY, -self.JOIN_PIN_XY))

    def _build(self) -> Solid:
        bd = require_build123d("Motor540FrontNose")
        prof = self.profile

        # 1. Strict 3x3 nose block (23.8 x 23.8 x 8.0 mm at asm Z = 8.0..16.0)
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XY.offset(self.LAYER_THICK)):
                bd.RectangleRounded(self.SIZE, self.SIZE, self.CORNER_R)
            bd.extrude(amount=self.LAYER_THICK)
            if self.bed_chamfer > 0.0:
                bd.chamfer(
                    bp.edges().filter_by_position(
                        bd.Axis.Z,
                        2.0 * self.LAYER_THICK - 1e-4,
                        2.0 * self.LAYER_THICK + 1e-4,
                    ),
                    length=self.bed_chamfer,
                )
        nose = Solid.from_native(bp.part)

        # 2. 2x Integral Ø4.8 x 5.0 mm press-fit alignment pins at (-8, +8) and (+8, -8)
        pin_r = self.join_pin_dia / 2.0
        ch = self.JOIN_PIN_CHAMFER
        flare = self.JOIN_PIN_ROOT_FLARE
        z_pin_tip = self.LAYER_THICK - self.join_pin_len

        with bd.BuildPart() as pin_bp:
            # 45-deg tip lead-in cone
            with bd.Locations((0.0, 0.0, z_pin_tip)):
                bd.Cone(
                    bottom_radius=pin_r - ch,
                    top_radius=pin_r,
                    height=ch,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
            # Main cylindrical pin barrel (overlapping 0.5 mm into Layer 1)
            with bd.BuildSketch(bd.Plane.XY.offset(z_pin_tip + ch - 0.02)):
                bd.Circle(pin_r)
            bd.extrude(amount=(self.join_pin_len - ch) + 0.52)
            # 0.35 mm x 45-deg root reinforcement flare (fits inside 0.4 mm socket chamfer)
            with bd.Locations((0.0, 0.0, self.LAYER_THICK - flare)):
                bd.Cone(
                    bottom_radius=pin_r,
                    top_radius=pin_r + flare,
                    height=flare,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
        pin_solid = Solid.from_native(pin_bp.part)

        for px, py in self.join_pin_xy:
            nose = nose.union(pin_solid.translate((px, py, 0.0)))

        # 3. Center coupler clearance bore (Ø8.8 mm through Layer 1, asm Z = 8.0..16.0)
        with bd.BuildPart() as bore_bp:
            with bd.BuildSketch(bd.Plane.XY.offset(self.LAYER_THICK - 0.05)):
                bd.Circle(self.bore_dia / 2.0)
            bd.extrude(amount=self.LAYER_THICK + 0.1)
        nose = nose.cut(Solid.from_native(bore_bp.part))

        # 4. 4x Front Control+ XL Technic pin holes at (±8, 0), (0, ±8)
        #    Prints upside-down (asm Z=16 on print bed), so counterbore_chamfer="far"
        #    places the 45-deg relief on the bed-opening face for zero OH5 ceilings.
        front_pin = (
            TechnicPinHole(
                depth=self.LAYER_THICK,
                fit="slip",
                profile=prof,
                counterbore_ends="both",
                counterbore_diameter=self.FRONT_CB_DIA,
                counterbore_depth=self.FRONT_CB_DEPTH,
                counterbore_chamfer="far",
            )
            .to_cutter(profile=prof)
            .translate((0.0, 0.0, self.LAYER_THICK))
        )
        for px, py in self.FRONT_PIN_POSITIONS:
            nose = nose.cut(front_pin.translate((px, py, 0.0)))

        # 5. 4x Side Technic pin holes on left/right of 3x3 nose (X = ±11.9, Y = ±8.0, Z = 12.0)
        side_cutter = _side_pin_cutter(prof, self.SIDE_PIN_DEPTH)
        half_l1 = self.SIZE / 2.0
        for py in self.SIDE_PIN_YS:
            nose = nose.cut(orient_to_pos_x(side_cutter, half_l1, py, 1.5 * self.LAYER_THICK))
            nose = nose.cut(orient_to_neg_x(side_cutter, -half_l1, py, 1.5 * self.LAYER_THICK))

        assert nose.solid_count == 1, f"Motor540FrontNose expected 1 solid, got {nose.solid_count}"
        return nose

    @property
    def solid(self) -> Solid:
        """Assembled upright front nose solid (body ``Z = 8..16``, pins ``Z = 3..8``)."""
        return self._solid

    def print_solid(self) -> Solid:
        """Bed-ready upside-down print solid (front face on ``Z = 0``, pins pointing ``+Z``)."""
        return self._solid.rotate("X", 180.0).translate((0.0, 0.0, 2.0 * self.LAYER_THICK))

    def manufacturing_intent(
        self,
        *,
        print_oriented: bool = False,
    ) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this front nose.

        Parameters
        ----------
        print_oriented : bool
            When ``False`` (default, matching :attr:`solid`), selector
            coordinates lie in the upright assembly frame and
            ``OrientationCandidate(up_axis=(0, 0, -1))`` instructs slicers to
            flip the flat front Control+ XL face onto the bed. When ``True``
            (matching :meth:`print_solid`), selector coordinates lie in the
            bed-ready frame with ``up_axis=(0, 0, 1)`` and
            ``allow_auto_reorient=False``.
        """
        target = self.print_solid() if print_oriented else self._solid
        bb = target.bounding_box()
        return build_front_nose_intent(
            profile=self.profile,
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
            layer_thick=self.LAYER_THICK,
            l1_size=self.SIZE,
            bore_r=self.bore_dia / 2.0,
            front_pin_xy=self.FRONT_PIN_POSITIONS,
            front_cb_r=self.FRONT_CB_DIA / 2.0,
            side_pin_ys=self.SIDE_PIN_YS,
            side_pin_depth=self.SIDE_PIN_DEPTH,
            side_pin_cb_r=TECHNIC_PIN_CB_DIAMETER / 2.0,
            join_pin_xy=self.join_pin_xy,
            join_pin_outer_r=self.join_pin_dia / 2.0 + self.JOIN_PIN_ROOT_FLARE,
            join_pin_len=self.join_pin_len,
            bed_chamfer=self.bed_chamfer,
            print_oriented=print_oriented,
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show Motor540FrontNose mated with Motor540RearPlate."""
        nose = cls(**kwargs)
        rear = Motor540RearPlate(
            profile=nose.profile,
            join_pin_dia=nose.join_pin_dia,
        )
        return [
            (rear.solid, "Motor540RearPlate", "lightgrey"),
            (nose.solid, "Motor540FrontNose", "steelblue"),
        ]


class Motor540MountAssembly:
    """Assembled 2-piece strict Control+ XL 540/550 motor housing (RearPlate + FrontNose).

    Composes :class:`Motor540RearPlate` and :class:`Motor540FrontNose` under a
    shared manufacturing tolerance profile. Mirrors
    :class:`~vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountAssembly`:
    ``.solid`` and :meth:`to_assembly` expose the seated 2-piece upright
    housing, while :meth:`to_print_assembly` and :meth:`print_plate` arrange
    both pieces flat on ``Z = 0`` (FrontNose flipped upside-down) with zero
    XY overlap.

    Parameters
    ----------
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via :func:`resolve_profile`.
    """

    def __init__(self, profile: ProfileSpec = None) -> None:
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.rear_plate = Motor540RearPlate(profile=self.profile)
        self.front_nose = Motor540FrontNose(profile=self.profile)
        self._solid: Solid = self.to_assembly().solid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of upright RearPlate and seated FrontNose."""
        asm = Assembly(name="Motor540MountAssembly")
        asm.add(
            self.rear_plate.solid,
            name="Motor540RearPlate",
            color="lightgrey",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.front_nose.solid,
            name="Motor540FrontNose",
            color="steelblue",
            explosion_vector=(0.0, 0.0, 1.0),
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ``(solid, name, color)`` tuples for assembly preview and export."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Assembled 2-solid compound (RearPlate + seated FrontNose)."""
        return self._solid

    def _print_layout(self, gap: float) -> tuple[Solid, Solid, tuple[float, float, float]]:
        if isinstance(gap, bool) or not math.isfinite(float(gap)) or float(gap) <= 0.0:
            raise ValueError(f"gap must be finite and > 0, got {gap!r}")
        gap_f = float(gap)
        rear_s = self.rear_plate.solid
        nose_s = self.front_nose.print_solid()
        bb_r = rear_s.bounding_box()
        bb_n = nose_s.bounding_box()
        offset = ((bb_r.xmax + gap_f) - bb_n.xmin, bb_r.ymin - bb_n.ymin, -bb_n.zmin)
        return rear_s, nose_s.translate(offset), offset

    def to_print_assembly(self, gap: float = 6.0) -> Assembly:
        """Return a bed-ready zero-overlap :class:`Assembly` with both pieces flat on ``Z = 0``."""
        rear_s, nose_placed, _ = self._print_layout(gap)
        asm = Assembly(name="motor_540_mount_plate")
        asm.add(rear_s, name="Motor540RearPlate", color="lightgrey", material_role="structural")
        asm.add(nose_placed, name="Motor540FrontNose", color="steelblue", material_role="structural")
        return asm

    def print_plate(self, gap: float = 6.0) -> Solid:
        """Return a bed-ready 2-solid compound with both housing pieces flat on ``Z = 0``."""
        return self.to_print_assembly(gap=gap).solid

    def manufacturing_intent(
        self,
        *,
        print_oriented: bool = False,
        plate_gap: float = 6.0,
    ) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 composing RearPlate and FrontNose."""
        if print_oriented:
            asm = self.to_print_assembly(gap=plate_gap)
            _, _, nose_offset = self._print_layout(plate_gap)
            bb = asm.bounding_box()
            bodies = asm.to_body_specs()
        else:
            asm = self.to_assembly()
            nose_offset = (0.0, 0.0, 0.0)
            bb = asm.bounding_box()
            bodies = asm.to_body_specs()

        return build_mount_assembly_intent(
            profile=self.profile,
            bodies=bodies,
            bbox_mm=((bb.xmin, bb.ymin, bb.zmin), (bb.xmax, bb.ymax, bb.zmax)),
            rear_intent=self.rear_plate.manufacturing_intent(),
            nose_intent=self.front_nose.manufacturing_intent(print_oriented=print_oriented),
            nose_offset=nose_offset,
            print_oriented=print_oriented,
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show the assembled 2-piece Control+ XL 540/550 motor housing."""
        return cls(**kwargs).assembly_pieces()
