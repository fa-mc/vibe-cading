# SPDX-License-Identifier: Apache-2.0

"""Servo-saver shaft — combined re-export and assembly module.

Provides the three support-free FDM printable components of the 3-lobe
compliant servo saver (targeting Spektrum A370 ``SPMSA370`` / ``SG90`` 9g
micro-servos and generic ``1.0 x 10 x 8 mm`` or ``0.9 x 10 x 10 mm`` metric
compression springs):

- :class:`ShaftCrown`: Press-fits onto the servo spline (``Z_world = 8.50 mm``
  at collar top); drives the 3-lobe 36 deg rounded-apex V-cam.
- :class:`ShaftBody`: Driven by the 3-lobe cam (``Z_world = 10.30 mm`` at rest
  -> top ``Z_world = 20.90 mm``); outputs a Lego Technic cross axle.
- :class:`SpringSeatWasher`: Nests on ``ShaftBody``'s 44 deg flare to present a
  dead-flat spring seat at ``Z_world = 14.40 mm`` (``5.80 mm`` rest spring gap
  up to :class:`ServoMountBase` / :class:`ServoMountOnePiece`'s ``Z = 20.20 mm``
  pocket ceiling; ``4.40 mm`` min compressed height at full ``1.40 mm`` cam lift).

Preview individual parts or the assembled saver via ``render_3d.py``::

    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.servos.shaft_with_saver
    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.servos.shaft_with_saver --explode Z=6
"""

from __future__ import annotations

from typing import Literal

from vibe_cading.lego_adapters.servos.cam_utils import (  # noqa: F401
    CAM_APEX_FLAT_DEG,
    CAM_BLEND_DEG,
    CAM_LIFT,
    CAM_LOBES,
    CAM_R_INNER,
    CAM_R_OUTER,
    CAM_RAMP_HALF_ANGLE_DEG,
    CAM_STEPS,
    SPRING_FREE_HEIGHT,
    SPRING_GAP,
    SPRING_ID,
    SPRING_OD,
    SPRING_PRELOAD,
    cam_v_lift_for_angle,
)
from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody  # noqa: F401
from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown  # noqa: F401
from vibe_cading.lego_adapters.servos.spring_seat_washer import SpringSeatWasher  # noqa: F401
from vibe_cading.print_settings import ProfileSpec
from vibe_cading.protocols import AssemblyPiece

__all__ = ["ShaftCrown", "ShaftBody", "SpringSeatWasher", "assemble"]


# World Z of the SG90 / A370 servo collar top inside ServoMountBase:
# (Sg90Servo.BODY_HEIGHT + COLLAR_HEIGHT) - (TAB_Z_BOTTOM + TAB_THICKNESS)
# = (23.7 + 4.2) - (17.0 + 2.4) = 8.50 mm.
SERVO_COLLAR_TOP_Z: float = 8.5


def assemble(
    servo_profile: str = "SG90",
    profile: ProfileSpec = None,
    *,
    deflection_deg: float = 0.0,
    include_mount: bool = False,
    mount_style: Literal["base", "one_piece"] = "base",
    include_servo: bool = False,
) -> list[AssemblyPiece]:
    """Assemble the 3-piece servo saver in world coordinates (optionally inside mount + servo).

    At ``deflection_deg == 0.0``, the saver sits in its centered rest position:
    ``ShaftCrown`` at ``Z = 0.0`` (or ``8.50 mm`` when *include_mount* / *include_servo*
    is True), ``ShaftBody`` seated on ``ShaftCrown``'s troughs at ``+1.80 mm``,
    and ``SpringSeatWasher`` seated on ``ShaftBody``'s 44 deg flare (spring seat
    at ``+5.90 mm`` above crown base, i.e. world ``14.40 mm`` inside mount).
    When ``deflection_deg != 0.0``, ``ShaftBody`` rotates by *deflection_deg*
    and both ``ShaftBody`` and ``SpringSeatWasher`` lift axially by
    :func:`cam_v_lift_for_angle`.

    Pass ``include_mount=True`` with ``mount_style="base"`` (default, 2-piece
    support-free, glue-free :class:`ServoMountBase`) or
    ``mount_style="one_piece"`` (monolithic glue-free
    :class:`ServoMountOnePiece` with 45 deg rear buttress).
    """
    if mount_style not in ("base", "one_piece"):
        raise ValueError(
            f"mount_style must be 'base' or 'one_piece', got {mount_style!r}"
        )

    crown = ShaftCrown(servo_profile=servo_profile, profile=profile)
    body = ShaftBody(profile=profile)
    washer = SpringSeatWasher(profile=profile)

    lift_z = cam_v_lift_for_angle(deflection_deg, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)

    if include_mount or include_servo:
        from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
            ServoMountBase,
            ServoMountOnePiece,
        )
        from vibe_cading.rc.servo.sg90 import Sg90Servo

        cy = ServoMountBase.SERVO_CENTER_Y
        z_base = SERVO_COLLAR_TOP_Z
    else:
        cy = 0.0
        z_base = 0.0

    z_body = z_base + crown.disc_height + lift_z
    z_washer_bot = z_base + (SpringSeatWasher.SEATED_Z_BOTTOM - SERVO_COLLAR_TOP_Z) + lift_z

    pieces: list[AssemblyPiece] = [
        (crown.assembled_solid().translate((0.0, cy, z_base)), "ShaftCrown", "gold"),
        (
            body.assembled_solid().rotate("Z", deflection_deg).translate((0.0, cy, z_body)),
            "ShaftBody",
            "royalblue",
        ),
        (
            washer.assembled_solid().translate((0.0, cy, z_washer_bot)),
            "SpringSeatWasher",
            "silver",
        ),
    ]

    if include_mount:
        if mount_style == "one_piece":
            mount_1p = ServoMountOnePiece(profile=profile)
            pieces.append((mount_1p.assembled_solid(), "ServoMountOnePiece", "steelblue"))
        else:
            mount = ServoMountBase(profile=profile)
            pieces.append((mount.solid, "ServoMountBase", "steelblue"))
    if include_servo:
        servo_ref = Sg90Servo()
        z_shift = -(servo_ref.tab_z_bottom + servo_ref.tab_thickness)
        pieces.append((servo_ref.solid.translate((0.0, cy, z_shift)), "Sg90Servo", "dimgray"))

    return pieces
