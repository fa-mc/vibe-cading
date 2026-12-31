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
  up to :class:`ServoMountBase`'s ``Z = 20.20 mm`` pocket ceiling; ``4.40 mm``
  min compressed height at full ``1.40 mm`` cam lift).

Preview individual parts or the assembled saver via ``render_3d.py``::

    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.servos.shaft_with_saver
    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.servos.shaft_with_saver --explode Z=6
"""

from __future__ import annotations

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

# Nominal world Z of the ShaftCrown base inside Injs2065ServoMountBase:
# clears both INJS2065 7 kg (6.30 mm) & PRO (6.35 mm) upper cases and the
# 6.60 mm cavity roof -> cam troughs sit at nominal 6.70 + 5.60 = 12.30 mm
# (+2.00 mm above SG90's 10.30 mm, giving a nominal 5.80 mm rest spring gap
# to Z=22.20; pressing the crown flush onto the 6.30-6.35 mm case increases
# the rest gap by ~0.35-0.40 mm while keeping full spline engagement).
INJS2065_CROWN_BASE_Z: float = 6.7


def assemble(
    servo_profile: str = "SG90",
    profile: ProfileSpec = None,
    *,
    deflection_deg: float = 0.0,
    include_mount: bool = False,
    include_servo: bool = False,
) -> list[AssemblyPiece]:
    """Assemble the 3-piece servo saver in world coordinates (optionally inside mount + servo).

    At ``deflection_deg == 0.0``, the saver sits in its centered rest position:
    ``ShaftCrown`` at ``Z = 0.0`` (or ``8.50 mm`` for SG90/SPMSA370, ``6.70 mm``
    for ``INJS2065`` when *include_mount* / *include_servo* is True),
    ``ShaftBody`` seated on ``ShaftCrown``'s troughs at ``+crown.disc_height``,
    and ``SpringSeatWasher`` seated on ``ShaftBody``'s 44 deg flare (``+2.70 mm``
    above ``ShaftBody``'s cam tips -> flat spring seat at world ``14.40 mm``
    inside :class:`ServoMountBase` or ``16.40 mm`` inside
    :class:`Injs2065ServoMountBase`, preserving the exact ``5.80 mm`` rest
    spring gap).  When ``deflection_deg != 0.0``, ``ShaftBody`` rotates by
    *deflection_deg* and both ``ShaftBody`` and ``SpringSeatWasher`` lift
    axially by :func:`cam_v_lift_for_angle`.

    Pass ``include_mount=True`` to include the matched 2-piece support-free,
    glue-free mount (:class:`ServoMountBase` for SG90/SPMSA370 or
    :class:`Injs2065ServoMountBase` for ``INJS2065``).
    """
    crown = ShaftCrown(servo_profile=servo_profile, profile=profile)
    body = ShaftBody(profile=profile)
    washer = SpringSeatWasher(profile=profile)

    lift_z = cam_v_lift_for_angle(deflection_deg, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
    is_injs2065 = servo_profile == "INJS2065"

    if include_mount or include_servo:
        if is_injs2065:
            from vibe_cading.lego_adapters.servos.injs2065.servo_mount import (
                Injs2065ServoMountBase,
            )
            from vibe_cading.rc.servo.injs2065 import Injs2065Servo

            cy = Injs2065ServoMountBase.SERVO_CENTER_Y
            z_base = INJS2065_CROWN_BASE_Z
        else:
            from vibe_cading.lego_adapters.servos.sg90.servo_mount import ServoMountBase
            from vibe_cading.rc.servo.sg90 import Sg90Servo

            cy = ServoMountBase.SERVO_CENTER_Y
            z_base = SERVO_COLLAR_TOP_Z
    else:
        cy = 0.0
        z_base = 0.0

    z_body = z_base + crown.disc_height + lift_z
    # Washer bottom rim always sits +2.70 mm above ShaftBody cam tips
    # (13.00 - (8.50 + 1.80) = 2.70 mm on SG90 -> 15.00 mm world on INJS2065).
    washer_above_body = SpringSeatWasher.SEATED_Z_BOTTOM - (
        SERVO_COLLAR_TOP_Z + ShaftCrown.DISC_HEIGHT
    )
    z_washer_bot = z_body + washer_above_body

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
        if is_injs2065:
            mount = Injs2065ServoMountBase(profile=profile)
            pieces.append((mount.solid, "Injs2065ServoMountBase", "steelblue"))
        else:
            mount = ServoMountBase(profile=profile)
            pieces.append((mount.solid, "ServoMountBase", "steelblue"))
    if include_servo:
        if is_injs2065:
            servo_ref = Injs2065Servo()
            z_shift = -servo_ref.tab_top_z
            pieces.append((servo_ref.solid.translate((0.0, cy, z_shift)), "Injs2065Servo", "dimgray"))
        else:
            servo_ref = Sg90Servo()
            z_shift = -(servo_ref.tab_z_bottom + servo_ref.tab_thickness)
            pieces.append((servo_ref.solid.translate((0.0, cy, z_shift)), "Sg90Servo", "dimgray"))

    return pieces
