# SPDX-License-Identifier: Apache-2.0

"""Servo-saver shaft — combined re-export, kit assembly, and print-plate module.

Provides the three support-free FDM printable components of the 3-lobe
compliant servo saver (targeting Spektrum A370 ``SPMSA370`` / ``SG90`` 9g
micro-servos and INJORA ``INJS2065`` 7 kg / PRO 9 kg micro-servos with
generic ``1.0 x 10 x 8 mm`` or ``0.9 x 10 x 10 mm`` metric compression
springs), plus the unified first-class :class:`ServoSaverKit` assembly:

- :class:`ShaftCrown`: Couples onto the servo spline (``Z_world = 8.50 mm``
  at collar top on SG90/SPMSA370, ``Z_world = 6.90 mm`` nominal on INJS2065);
  drives the 3-lobe 36 deg rounded-apex V-cam.
- :class:`ShaftBody`: Driven by the 3-lobe cam (``Z_world = 10.30 mm`` at rest
  -> top ``Z_world = 20.90 mm`` on SG90; ``+2.00 mm`` on INJS2065); outputs a
  Lego Technic cross axle.
- :class:`SpringSeatWasher`: Nests on ``ShaftBody``'s 44 deg flare to present a
  dead-flat spring seat at ``Z_world = 14.40 mm`` (``16.40 mm`` on INJS2065;
  ``5.80 mm`` rest spring gap up to the mount ceiling; ``4.40 mm`` min
  compressed height at full ``1.40 mm`` cam lift).
- :class:`ServoSaverKit`: First-class ``PartProtocol`` + ``AssemblyProtocol`` +
  ``ManufacturingIntentProtocol`` composite combining the 2-piece mount
  (Base + Clamp), 3-piece servo saver, and optional reference servo, plus
  bed-ready :meth:`ServoSaverKit.to_print_assembly` /
  :meth:`ServoSaverKit.print_plate`.

Preview individual parts or the assembled saver via ``render_3d.py``::

    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.servos.shaft_with_saver.ServoSaverKit
    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.servos.shaft_with_saver
    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.servos.shaft_with_saver --explode Z=6
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Sequence
from dataclasses import replace
from typing import Literal

from vibe_cading.design.intent import (
    BodySelector,
    FeatureIntent,
    GeometryRef,
    LayerHeightRange,
    LoadCase,
    ManufacturingIntent,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    PostProcessingStep,
    Provenance,
    RegionRequirement,
    ReinforcedRegion,
    StructuralIntent,
    slugify_part_name,
)
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.lego_adapters.servos._intent_helpers import (
    FINE_LAYER_HEIGHT_RANGE,
    PETG_FINE_COOLING_NOTE,
    flip_x_180_translate_z_feature,
    petg_slicing_extension,
    petg_slicing_hints,
    servo_environment,
    servo_petg_material,
    servo_tolerance_contract,
    translate_feature,
)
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
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

__all__ = [
    "DEFAULT_WASHER_HEIGHTS",
    "INJS2065_CROWN_BASE_Z",
    "LOCKOUT_WASHER_HEIGHT",
    "SERVO_COLLAR_TOP_Z",
    "ServoSaverKit",
    "ShaftCrown",
    "ShaftBody",
    "SpringSeatWasher",
    "assemble",
    "build_print_plate",
]

_VALUE_DOC = {
    "ServoSaverKit.servo_profile": {
        "SG90": (
            "Generic 9g micro-servo press-fit spline paired with 2-piece "
            "ServoMountBase + ServoMountClamp (24.0 x 34.4 x 21.2 mm assembled, default)"
        ),
        "SPMSA370": (
            "Spektrum A370 9g metal-gear micro-servo press-fit spline paired "
            "with 2-piece ServoMountBase + ServoMountClamp (24.0 x 34.4 x 21.2 mm assembled)"
        ),
        "INJS2065": (
            "INJORA INJS2065 (7 kg & PRO 9 kg) 25T fluted spline + M3 flathead "
            "retention paired with 2-piece Injs2065ServoMountBase + "
            "Injs2065ServoMountClamp (24.0 x 35.0 x 23.2 mm assembled)"
        ),
    },
}

_API_RELATIONS = {
    "ServoSaverKit": {
        "assembly_members": [
            "ServoMountBase",
            "ServoMountClamp",
            "Injs2065ServoMountBase",
            "Injs2065ServoMountClamp",
            "ShaftCrown",
            "ShaftBody",
            "SpringSeatWasher",
        ],
        "related_classes": [
            "ServoMountAssembly",
            "Injs2065ServoMountAssembly",
            "Sg90Servo",
            "Injs2065Servo",
        ],
        "mating_plane": (
            "Upright .solid / .to_assembly(): Z=0 servo-tab seat plane, "
            "shaft axis at (0, -5.6), top LEGO face at Z=21.2 (SG90/SPMSA370) "
            "or Z=23.2 (INJS2065) with 5.80 mm nominal rest spring gap "
            "(SG90/SPMSA370 and INJS2065 mount pairs are mutually exclusive "
            "alternatives selected by servo_profile); "
            ".print_plate() / .to_print_assembly(): all bodies flat on Z=0 "
            "(Plate 1 mount 0.20 mm, Plate 2 saver 0.10 mm)"
        ),
    },
}

DEFAULT_WASHER_HEIGHTS: tuple[float, ...] = (1.4, 2.0, 2.6)
LOCKOUT_WASHER_HEIGHT: float = 7.1


# World Z of the SG90 / A370 servo collar top inside ServoMountBase:
# (Sg90Servo.BODY_HEIGHT + COLLAR_HEIGHT) - (TAB_Z_BOTTOM + TAB_THICKNESS)
# = (23.7 + 4.2) - (17.0 + 2.4) = 8.50 mm.
SERVO_COLLAR_TOP_Z: float = 8.5

# Nominal world Z of the ShaftCrown base inside Injs2065ServoMountBase:
# When retained with an M3 x 8 flathead screw, the crown's 45 deg internal cone
# (spline_socket_depth=3.20 mm) bottoms directly on the 25T steel spline tip
# strictly above both 7 kg (6.30 mm) and PRO (6.35 mm) upper cases (screwed-down
# base Z ≈ 6.85-6.99 mm on 7 kg, 6.60-6.74 mm on PRO). Nominal Z = 6.90 mm
# puts cam troughs at 6.90 + 5.40 = 12.30 mm (+2.00 mm over SG90's 10.30 mm),
# preserving the exact 5.80 mm nominal rest spring gap to Z = 22.20 mm.
INJS2065_CROWN_BASE_Z: float = 6.9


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
    ``ShaftCrown`` at ``Z = 0.0`` (or ``8.50 mm`` for SG90/SPMSA370, ``6.90 mm``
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
    glue-free mount (:class:`ServoMountBase` + :class:`ServoMountClamp` for
    ``SG90``/``SPMSA370`` or :class:`Injs2065ServoMountBase` +
    :class:`Injs2065ServoMountClamp` for ``INJS2065``).
    """
    prof = resolve_profile(profile)
    crown = ShaftCrown(servo_profile=servo_profile, profile=prof)
    body = ShaftBody(profile=prof)
    washer = SpringSeatWasher(profile=prof)

    lift_z = cam_v_lift_for_angle(deflection_deg, cam_lift=crown.cam_lift, lobes=crown.cam_lobes)
    is_injs2065 = servo_profile == "INJS2065"

    if include_mount or include_servo:
        if is_injs2065:
            from vibe_cading.lego_adapters.servos.injs2065.servo_mount import (
                Injs2065ServoMountBase,
                Injs2065ServoMountClamp,
            )
            from vibe_cading.rc.servo.injs2065 import Injs2065Servo

            cy = Injs2065ServoMountBase.SERVO_CENTER_Y
            z_base = INJS2065_CROWN_BASE_Z
        else:
            from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
                ServoMountBase,
                ServoMountClamp,
            )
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
            mount_base = Injs2065ServoMountBase(profile=prof)
            mount_clamp = Injs2065ServoMountClamp(
                outer_x=mount_base.outer_size / 2.0,
                arm_inner_x=mount_base.arm_inner_x,
                profile=prof,
                base_rear_y=mount_base.servo_center_y + mount_base.outer_size / 2.0,
            )
            pieces.append((mount_base.solid, "Injs2065ServoMountBase", "steelblue"))
            pieces.append((mount_clamp.solid, "Injs2065ServoMountClamp", "darkorange"))
        else:
            mount_base = ServoMountBase(profile=prof)
            mount_clamp = ServoMountClamp(
                outer_x=mount_base.outer_size / 2.0,
                arm_inner_x=mount_base.arm_inner_x,
                profile=prof,
            )
            pieces.append((mount_base.solid, "ServoMountBase", "steelblue"))
            pieces.append((mount_clamp.solid, "ServoMountClamp", "darkorange"))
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


def _validate_servo_profile(servo_profile: object) -> Literal["SG90", "SPMSA370", "INJS2065"]:
    if not isinstance(servo_profile, str) or servo_profile not in ShaftCrown.SERVO_PROFILES:
        raise ValueError(
            f"Unknown servo_profile {servo_profile!r}; expected one of "
            f"{sorted(ShaftCrown.SERVO_PROFILES)}"
        )
    return servo_profile  # type: ignore[return-value]


def _validate_washer_heights(
    washer_heights: Sequence[float] | float,
    *,
    require_non_empty: bool,
    min_cone_height: bool,
) -> tuple[float, ...]:
    if isinstance(washer_heights, bool):
        raise ValueError(
            f"washer_heights must be a sequence of positive floats, got {washer_heights!r}"
        )
    if isinstance(washer_heights, numbers.Real):
        raw_items: Sequence[object] = (washer_heights,)
    elif isinstance(washer_heights, (str, bytes, bytearray)):
        raise ValueError(
            f"washer_heights must be a sequence of positive floats, got {washer_heights!r}"
        )
    else:
        try:
            raw_items = tuple(washer_heights)  # type: ignore[arg-type]
        except TypeError as exc:
            raise ValueError(
                f"washer_heights must be a sequence of positive floats, got {washer_heights!r}"
            ) from exc

    heights_list: list[float] = []
    for raw_h in raw_items:
        if isinstance(raw_h, bool) or not isinstance(raw_h, numbers.Real):
            raise ValueError(
                f"washer_heights entries must be finite floats > 0, got {raw_h!r}"
            )
        h = float(raw_h)
        if not math.isfinite(h) or h <= 0.0:
            raise ValueError(f"washer_heights entries must be > 0, got {raw_h}")
        if min_cone_height and h <= SpringSeatWasher.CONE_HEIGHT:
            raise ValueError(
                f"washer_heights entry {h} must be > SpringSeatWasher.CONE_HEIGHT "
                f"({SpringSeatWasher.CONE_HEIGHT})"
            )
        heights_list.append(h)

    if require_non_empty and not heights_list:
        raise ValueError("washer_heights must be non-empty")
    return tuple(heights_list)


def _validate_lockout_height(
    lockout_height: object,
    *,
    include_lockout: bool,
    min_cone_height: bool,
) -> float:
    if not include_lockout:
        return (
            float(lockout_height)
            if (
                not isinstance(lockout_height, bool)
                and isinstance(lockout_height, numbers.Real)
                and math.isfinite(float(lockout_height))
            )
            else LOCKOUT_WASHER_HEIGHT
        )
    if (
        isinstance(lockout_height, bool)
        or not isinstance(lockout_height, numbers.Real)
        or not math.isfinite(float(lockout_height))
        or float(lockout_height) <= 0.0
    ):
        raise ValueError(f"lockout_height must be > 0, got {lockout_height!r}")
    lockout_f = float(lockout_height)
    if min_cone_height and lockout_f <= SpringSeatWasher.CONE_HEIGHT:
        raise ValueError(
            f"lockout_height ({lockout_f}) must be > SpringSeatWasher.CONE_HEIGHT "
            f"({SpringSeatWasher.CONE_HEIGHT})"
        )
    return lockout_f


def build_print_plate(
    servo_profile: str = "SG90",
    profile: ProfileSpec = None,
    *,
    washer_heights: Sequence[float] = DEFAULT_WASHER_HEIGHTS,
    include_lockout: bool = False,
    lockout_height: float = LOCKOUT_WASHER_HEIGHT,
    include_mount: bool = True,
    gap: float = 6.0,
) -> tuple[Assembly, ManufacturingIntent]:
    """Build a bed-ready servo-saver (+ optional mount) plate and composed ``ManufacturingIntent``.

    Arranges every component flat on ``Z = 0`` in its support-free print
    orientation with guaranteed zero XY overlap:

    * **Row 1 (Plate 1 — ``0.20 mm`` layers, when ``include_mount=True``):**
      ``Base.print_solid()`` and ``Clamp.solid`` (``ServoMountBase`` /
      ``ServoMountClamp`` for ``SG90`` / ``SPMSA370``;
      ``Injs2065ServoMountBase`` / ``Injs2065ServoMountClamp`` for
      ``INJS2065``).
    * **Row 2 (Plate 2 — ``0.10 mm`` layers, ``0.12 mm`` fallback):**
      ``ShaftCrown(servo_profile=...).solid``, ``ShaftBody.solid``, each
      ``SpringSeatWasher(height=h).solid`` for *washer_heights*, and an
      optional rigid lockout ``SpringSeatWasher(height=lockout_height).solid``
      when *include_lockout* is ``True``. Note: ``1.4 mm`` is the nominal
      full-travel washer (``4.40 mm`` compressed spring gap at ``1.40 mm`` lift
      for ``1.0 x 10 x 8 mm`` / ``0.9 x 10 x 10 mm`` springs with
      ``Ls <= 4.05 mm``); taller preload-tuning shims (``2.0 mm`` -> ``3.80 mm``
      gap, ``2.6 mm`` -> ``3.20 mm`` gap at full lift) increase break-away
      preload and reduce available cam travel unless paired with shorter
      solid-height springs.

    Composes the returned :class:`ManufacturingIntent` directly from each
    component's own ``manufacturing_intent()`` by translating every spatial
    selector (``BBoxSelector``, ``CylinderSelector``, ``PlaneFaceSelector``) by
    its body placement offset ``(dx, dy, dz)``, propagating modeled
    elephant-foot relief (``any(...)`` so slicers force compensation to ``0``
    and never double-erode chamfered bodies, with per-body detail recorded in
    ``x-plate-plan``), adding ``BodySelector`` :class:`ReinforcedRegion`
    entries (``min_wall_loops=4``, ``min_infill_pct=100.0``, ``solid=True``)
    for every fine-layer cam/washer body, and attaching an ``x-plate-plan``
    extension splitting Plate 1 (mount at ``0.20 mm``) and Plate 2 (saver at
    ``0.10 mm`` / ``0.12 mm`` fallback).
    """
    _validate_servo_profile(servo_profile)
    if (
        isinstance(gap, bool)
        or not isinstance(gap, numbers.Real)
        or not math.isfinite(float(gap))
        or float(gap) <= 0.0
    ):
        raise ValueError(f"gap must be finite and > 0, got {gap}")
    gap = float(gap)
    heights = _validate_washer_heights(
        washer_heights,
        require_non_empty=False,
        min_cone_height=False,
    )
    lockout_height = _validate_lockout_height(
        lockout_height,
        include_lockout=include_lockout,
        min_cone_height=False,
    )

    prof = resolve_profile(profile)
    is_injs2065 = servo_profile == "INJS2065"

    mount_entries: list[tuple[Solid, str, str, ManufacturingIntent]] = []
    if include_mount:
        if is_injs2065:
            from vibe_cading.lego_adapters.servos.injs2065.servo_mount import (
                Injs2065ServoMountBase,
                Injs2065ServoMountClamp,
            )

            base = Injs2065ServoMountBase(profile=prof)
            clamp = Injs2065ServoMountClamp(
                outer_x=base.outer_size / 2.0,
                arm_inner_x=base.arm_inner_x,
                profile=prof,
                base_rear_y=base.servo_center_y + base.outer_size / 2.0,
            )
            mount_entries = [
                (
                    base.print_solid(),
                    "Injs2065ServoMountBase",
                    "royalblue",
                    base.manufacturing_intent(print_oriented=True),
                ),
                (
                    clamp.solid,
                    "Injs2065ServoMountClamp",
                    "gold",
                    clamp.manufacturing_intent(),
                ),
            ]
        else:
            from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
                ServoMountBase,
                ServoMountClamp,
            )

            base = ServoMountBase(profile=prof)
            clamp = ServoMountClamp(
                outer_x=base.outer_size / 2.0,
                arm_inner_x=base.arm_inner_x,
                profile=prof,
            )
            mount_entries = [
                (
                    base.print_solid(),
                    "ServoMountBase",
                    "royalblue",
                    base.manufacturing_intent(print_oriented=True),
                ),
                (
                    clamp.solid,
                    "ServoMountClamp",
                    "gold",
                    clamp.manufacturing_intent(),
                ),
            ]

    crown = ShaftCrown(servo_profile=servo_profile, profile=prof)
    body = ShaftBody(profile=prof)
    fine_entries: list[tuple[Solid, str, str, ManufacturingIntent]] = [
        (crown.solid, "ShaftCrown", "gold", crown.manufacturing_intent()),
        (body.solid, "ShaftBody", "royalblue", body.manufacturing_intent()),
    ]
    for h in heights:
        washer = SpringSeatWasher(height=h, profile=prof)
        fine_entries.append(
            (
                washer.solid,
                f"SpringSeatWasher_{h:g}mm",
                "silver",
                washer.manufacturing_intent(),
            )
        )
    if include_lockout:
        lockout = SpringSeatWasher(height=lockout_height, profile=prof)
        fine_entries.append(
            (
                lockout.solid,
                f"SpringSeatWasher_lockout_{lockout_height:g}mm",
                "lightsteelblue",
                lockout.manufacturing_intent(),
            )
        )

    plate_slug = slugify_part_name(f"servo_saver_plate_{servo_profile}")
    asm = Assembly(name=plate_slug)
    composed_features: list[FeatureIntent] = []
    reinforced_regions: list[ReinforcedRegion] = []
    merged_loads: list[LoadCase] = []
    seen_load_labels: set[str] = set()
    mount_body_names: list[str] = []
    fine_body_names: list[str] = []
    elephant_foot_by_body: dict[str, bool] = {}
    seen_feat_ids: set[str] = set()

    def _place_row(
        entries: Sequence[tuple[Solid, str, str, ManufacturingIntent]],
        *,
        row_y: float,
        is_fine: bool,
    ) -> float:
        cursor_x = 0.0
        row_ymax = row_y
        for solid_in, raw_name, color, comp_intent in entries:
            bb = solid_in.bounding_box()
            offset = (cursor_x - bb.xmin, row_y - bb.ymin, -bb.zmin)
            placed = solid_in.translate(offset)
            asm.add(
                placed,
                name=raw_name,
                color=color,
                material_role="structural",
            )
            body_name = asm.parts[-1].name
            elephant_foot_by_body[body_name] = (
                comp_intent.tolerances.elephant_foot_relief_modeled
            )
            if is_fine:
                fine_body_names.append(body_name)
            else:
                mount_body_names.append(body_name)

            prefix = slugify_part_name(body_name)
            for feat in comp_intent.features:
                translated = translate_feature(feat, offset, id_prefix=prefix)
                fid = translated.id
                if fid in seen_feat_ids:
                    n = 2
                    while f"{fid}_{n}" in seen_feat_ids:
                        n += 1
                    fid = f"{fid}_{n}"
                    translated = replace(translated, id=fid)
                seen_feat_ids.add(fid)
                composed_features.append(translated)

            if comp_intent.structural is not None:
                for lc in comp_intent.structural.load_cases:
                    if lc.label not in seen_load_labels:
                        seen_load_labels.add(lc.label)
                        merged_loads.append(lc)

            if is_fine:
                reinforced_regions.append(
                    ReinforcedRegion(
                        label=f"{prefix}_solid_100pct",
                        selector=BodySelector(name=body_name),
                        strength="must",
                        requirement=RegionRequirement(
                            min_wall_loops=4,
                            min_infill_pct=100.0,
                            solid=True,
                        ),
                        reason=(
                            f"Print {body_name} 100% solid (>=4 walls, 100% infill) "
                            "at 0.10 mm layers for smooth cam/cone surfaces and full "
                            "torsional strength."
                        ),
                    )
                )

            placed_bb = placed.bounding_box()
            cursor_x = placed_bb.xmax + gap
            row_ymax = max(row_ymax, placed_bb.ymax)
        return row_ymax

    next_row_y = 0.0
    if mount_entries:
        row1_ymax = _place_row(mount_entries, row_y=0.0, is_fine=False)
        next_row_y = row1_ymax + gap
    _place_row(fine_entries, row_y=next_row_y, is_fine=True)

    plate_bb = asm.bounding_box()

    # If ANY body on the plate models bottom-edge elephant-foot relief
    # (ShaftCrown, ShaftBody, Clamp), force global slicer compensation to 0
    # to prevent double chamfer erosion, and expose per-body flags in x-plate-plan.
    any_elephant_foot_modeled = any(elephant_foot_by_body.values())

    plates_spec: list[dict[str, object]] = []
    if mount_body_names:
        plates_spec.append(
            {
                "plate": 1,
                "name": "servo_mount",
                "bodies": list(mount_body_names),
                "layer_height_mm": {
                    "min": 0.10,
                    "target": 0.20,
                    "max": 0.20,
                },
                "infill_pct": 30.0,
                "min_wall_loops": 4,
                "elephant_foot_relief_modeled": any(
                    elephant_foot_by_body[b] for b in mount_body_names
                ),
                "notes": (
                    "Print mount base (top LEGO face on Z=0) and clamp (flat on Z=0) "
                    "at 0.20 mm layers with inner_outer wall order and no supports."
                ),
            }
        )
    plates_spec.append(
        {
            "plate": 2 if mount_body_names else 1,
            "name": "servo_saver_fine",
            "bodies": list(fine_body_names),
            "layer_height_mm": {
                "min": 0.10,
                "target": 0.10,
                "max": 0.12,
                "fallback_mm": 0.12,
            },
            "infill_pct": 100.0,
            "min_wall_loops": 4,
            "elephant_foot_relief_modeled": any(
                elephant_foot_by_body[b] for b in fine_body_names
            ),
            "notes": (
                "Print ShaftCrown, ShaftBody, and SpringSeatWasher(s) 100% solid "
                "at 0.10 mm layers (use 0.12 mm fallback only if printer lacks a "
                "0.10 mm preset) for smooth 36 deg cam ramps and 44 deg mating cones. "
                "Washer 1.4 mm gives full 1.40 mm travel (4.40 mm compressed gap for "
                "Ls <= 4.05 mm springs); taller 2.0 / 2.6 mm shims increase preload "
                "with reduced travel unless paired with shorter solid-height springs."
            ),
        }
    )
    plate_plan: dict[str, object] = {
        "plates": plates_spec,
        "elephant_foot_relief_by_body": dict(elephant_foot_by_body),
        "single_plate_fallback": {
            "layer_height_mm": 0.10,
            "fallback_mm": 0.12,
            "reason": (
                "If slicing all bodies on one build plate without per-object "
                "layer heights, slice the full plate at 0.10 mm (0.12 mm fallback) "
                "rather than 0.20 mm so cam ramps and cones retain fine resolution."
            ),
        },
    }

    layer_range = (
        LayerHeightRange(min_mm=0.10, target_mm=0.10, max_mm=0.20)
        if mount_body_names
        else FINE_LAYER_HEIGHT_RANGE
    )
    intent = ManufacturingIntent(
        part=PartIdentity(
            name=plate_slug,
            title=f"Servo-Saver & Mount Print Plate ({servo_profile})",
            summary=(
                f"Bed-ready multi-body PETG print plate for {servo_profile} "
                f"({len(mount_body_names)} mount + {len(fine_body_names)} fine-layer "
                "servo-saver bodies, all flat on Z=0)."
            ),
            tags=(
                "servo",
                "servo-saver",
                "print-plate",
                slugify_part_name(servo_profile),
                "lego-technic",
            ),
            bodies=asm.to_body_specs(),
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=(plate_bb.xmin, plate_bb.ymin, plate_bb.zmin),
            bbox_max_mm=(plate_bb.xmax, plate_bb.ymax, plate_bb.zmax),
            body_count=len(asm.parts),
            source_format="3mf",
        ),
        tolerances=servo_tolerance_contract(
            prof,
            layer_height_mm=0.10,
            elephant_foot_relief_modeled=any_elephant_foot_modeled,
        ),
        environment=servo_environment(load_type="impact"),
        material=servo_petg_material(
            role_note="complete 3-lobe servo saver kit and 2-piece interlocking mount"
        ),
        orientation=OrientationIntent(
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
                        "All bodies are pre-oriented flat on Z=0 in their individual "
                        "support-free print orientations; do not auto-reorient."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="brim_outer",
        ),
        structural=StructuralIntent(
            safety_factor=2.5,
            min_wall_loops=4,
            min_top_bottom_thickness_mm=0.8,
            min_infill_pct=30.0 if mount_body_names else 100.0,
            preferred_infill_patterns=("gyroid", "concentric"),
            load_cases=tuple(merged_loads),
            reinforced_regions=tuple(reinforced_regions),
        ),
        features=tuple(composed_features),
        slicing_hints=petg_slicing_hints(
            layer_height_mm=layer_range,
            support_reason=(
                "100% support-free plate: every mount and saver body sits in its "
                "support-free print orientation on Z=0."
            ),
            cooling_note=PETG_FINE_COOLING_NOTE,
        ),
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn="vibe_cading.lego_adapters.servos.shaft_with_saver.build_print_plate",
        ),
        extensions=(
            petg_slicing_extension(cooling_note=PETG_FINE_COOLING_NOTE),
            ("x-plate-plan", plate_plan),
        ),
    )
    return asm, intent


def _strip_no_supports(feature: FeatureIntent) -> FeatureIntent:
    """Drop bed-orientation-specific ``no_supports`` constraints for upright assembly poses."""
    return replace(
        feature,
        constraints=tuple(c for c in feature.constraints if c.rule != "no_supports"),
    )


class ServoSaverKit:
    """Unified full servo-saver + 2-piece interlocking LEGO Technic mount kit.

    Combines the matched 2-piece support-free, glue-free mount (Base + Clamp)
    with the 3-piece 3-lobe compliant servo saver (:class:`ShaftCrown`,
    :class:`ShaftBody`, and :class:`SpringSeatWasher`) and an optional
    non-printed reference servo body (:class:`Sg90Servo` or
    :class:`Injs2065Servo`, marked ``material_role="hardware_clearance"``).

    Implements :class:`~vibe_cading.protocols.PartProtocol` (``.solid``),
    :class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()``,
    ``.assembly_pieces()``), and
    :class:`~vibe_cading.design.protocol.ManufacturingIntentProtocol`
    (``.manufacturing_intent()``), while exposing bed-ready print plate
    helpers :meth:`to_print_assembly` and :meth:`print_plate`.

    Coordinate system (upright assembled pose)
    ------------------------------------------
    * ``Z = 0``: servo mounting-tab seat plane (mount base bottom & clamp bottom).
    * Shaft axis: ``(0.0, -5.6)`` mm.
    * Top LEGO Technic face: ``Z = 21.2 mm`` (``SG90`` / ``SPMSA370``) or
      ``Z = 23.2 mm`` (``INJS2065``), preserving the ``5.80 mm`` nominal rest
      spring gap (``4.40 mm`` compressed at full ``1.40 mm`` cam lift).

    Parameters
    ----------
    servo_profile : Literal["SG90", "SPMSA370", "INJS2065"]
        Micro-servo spline & housing preset. Default ``"SG90"``.
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via
        :func:`~vibe_cading.print_settings.resolve_profile` and forwarded to
        every printed component. Defaults to ``None`` (active profile).
    deflection_deg : float
        Kinematic cam deflection angle in degrees for upright inspection
        (``ShaftBody`` rotates by *deflection_deg* and lifts with
        ``SpringSeatWasher`` along the 3-lobe cam ramp). Default ``0.0``.
    washer_heights : Sequence[float] | float
        Non-empty sequence of positive ``SpringSeatWasher`` heights (mm) (or a
        single positive float accepted as a 1-element tuple for CLI ``--params``)
        laid out on :meth:`print_plate` / :meth:`to_print_assembly`. The first
        entry (``washer_heights[0]``) seats on ``ShaftBody`` in the upright
        assembly and must fit the flare-to-ceiling clearance at
        *deflection_deg*. Note: ``1.4 mm`` preserves full ``1.40 mm`` cam
        travel (``4.40 mm`` compressed gap for ``Ls <= 4.05 mm`` springs);
        taller preload shims (``2.0`` / ``2.6 mm``) reduce available cam travel
        unless paired with shorter solid-height springs. Default
        :data:`DEFAULT_WASHER_HEIGHTS` ``(1.4, 2.0, 2.6)``.
    include_lockout : bool
        When ``True``, include a rigid springless lockout spacer of height
        *lockout_height* on :meth:`to_print_assembly` / :meth:`print_plate`.
        Default ``False``.
    lockout_height : float
        Axial height of the optional rigid lockout spacer (mm). Validated
        ``> SpringSeatWasher.CONE_HEIGHT`` when *include_lockout* is ``True``.
        Default :data:`LOCKOUT_WASHER_HEIGHT` (``7.1``).
    include_servo : bool
        When ``True``, append the non-printed reference servo solid
        (:class:`Sg90Servo` or :class:`Injs2065Servo`) with
        ``material_role="hardware_clearance"`` to :meth:`to_assembly` /
        :attr:`solid`. Default ``False``.
    """

    def __init__(
        self,
        servo_profile: Literal["SG90", "SPMSA370", "INJS2065"] = "SG90",
        profile: ProfileSpec = None,
        *,
        deflection_deg: float = 0.0,
        washer_heights: Sequence[float] = DEFAULT_WASHER_HEIGHTS,
        include_lockout: bool = False,
        lockout_height: float = LOCKOUT_WASHER_HEIGHT,
        include_servo: bool = False,
    ) -> None:
        validated_profile = _validate_servo_profile(servo_profile)
        if isinstance(deflection_deg, bool) or not isinstance(deflection_deg, numbers.Real):
            raise ValueError(f"deflection_deg must be a finite number, got {deflection_deg!r}")
        deflection_f = float(deflection_deg)
        if not math.isfinite(deflection_f):
            raise ValueError(f"deflection_deg must be finite, got {deflection_deg!r}")

        heights = _validate_washer_heights(
            washer_heights,
            require_non_empty=True,
            min_cone_height=True,
        )
        lockout_f = _validate_lockout_height(
            lockout_height,
            include_lockout=include_lockout,
            min_cone_height=True,
        )

        self.servo_profile: Literal["SG90", "SPMSA370", "INJS2065"] = validated_profile
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.deflection_deg: float = deflection_f
        self.washer_heights: tuple[float, ...] = heights
        self.include_lockout: bool = bool(include_lockout)
        self.lockout_height: float = lockout_f
        self.include_servo: bool = bool(include_servo)

        is_injs2065 = self.servo_profile == "INJS2065"
        if is_injs2065:
            from vibe_cading.lego_adapters.servos.injs2065.servo_mount import (
                Injs2065ServoMountBase,
                Injs2065ServoMountClamp,
            )

            self.base = Injs2065ServoMountBase(profile=self.profile)
            self.clamp = Injs2065ServoMountClamp(
                outer_x=self.base.outer_size / 2.0,
                arm_inner_x=self.base.arm_inner_x,
                profile=self.profile,
                base_rear_y=self.base.servo_center_y + self.base.outer_size / 2.0,
            )
            self._base_name: str = "Injs2065ServoMountBase"
            self._clamp_name: str = "Injs2065ServoMountClamp"
            self._z_base: float = INJS2065_CROWN_BASE_Z
        else:
            from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
                ServoMountBase,
                ServoMountClamp,
            )

            self.base = ServoMountBase(profile=self.profile)
            self.clamp = ServoMountClamp(
                outer_x=self.base.outer_size / 2.0,
                arm_inner_x=self.base.arm_inner_x,
                profile=self.profile,
            )
            self._base_name = "ServoMountBase"
            self._clamp_name = "ServoMountClamp"
            self._z_base = SERVO_COLLAR_TOP_Z

        self._cy: float = self.base.servo_center_y
        self.crown = ShaftCrown(servo_profile=self.servo_profile, profile=self.profile)
        self.body = ShaftBody(profile=self.profile)
        self.washer = SpringSeatWasher(
            height=self.washer_heights[0],
            profile=self.profile,
        )

        lift_z = cam_v_lift_for_angle(
            self.deflection_deg,
            cam_lift=self.crown.cam_lift,
            lobes=self.crown.cam_lobes,
        )
        self._z_body: float = self._z_base + self.crown.disc_height + lift_z
        washer_above_body = SpringSeatWasher.SEATED_Z_BOTTOM - (
            SERVO_COLLAR_TOP_Z + ShaftCrown.DISC_HEIGHT
        )
        self._z_washer_bot: float = self._z_body + washer_above_body
        max_rest_h = self.base.SPRING_CEILING_Z - (
            self._z_base + self.crown.disc_height + washer_above_body
        )
        max_seated_h = self.base.SPRING_CEILING_Z - self._z_washer_bot
        if self.washer_heights[0] > max_seated_h + 1e-6:
            raise ValueError(
                f"washer_heights[0] ({self.washer_heights[0]:g} mm) exceeds the "
                f"available flare-to-ceiling clearance ({max_seated_h:.2f} mm) "
                f"at deflection_deg={self.deflection_deg:g}"
            )
        if self.include_lockout and self.lockout_height > max_rest_h + 1e-6:
            raise ValueError(
                f"lockout_height ({self.lockout_height:g} mm) exceeds the rest "
                f"flare-to-ceiling clearance ({max_rest_h:.2f} mm)"
            )

        self._crown_placed: Solid = self.crown.assembled_solid().translate(
            (0.0, self._cy, self._z_base)
        )
        self._body_placed: Solid = (
            self.body.assembled_solid()
            .rotate("Z", self.deflection_deg)
            .translate((0.0, self._cy, self._z_body))
        )
        self._washer_placed: Solid = self.washer.assembled_solid().translate(
            (0.0, self._cy, self._z_washer_bot)
        )

        self.servo = None
        self._servo_name: str | None = None
        self._servo_placed: Solid | None = None
        if self.include_servo:
            if is_injs2065:
                from vibe_cading.rc.servo.injs2065 import Injs2065Servo

                servo_ref = Injs2065Servo()
                z_shift = -servo_ref.tab_top_z
                self.servo = servo_ref
                self._servo_name = "Injs2065Servo"
                self._servo_placed = servo_ref.solid.translate((0.0, self._cy, z_shift))
            else:
                from vibe_cading.rc.servo.sg90 import Sg90Servo

                servo_ref = Sg90Servo()
                z_shift = -(servo_ref.tab_z_bottom + servo_ref.tab_thickness)
                self.servo = servo_ref
                self._servo_name = "Sg90Servo"
                self._servo_placed = servo_ref.solid.translate((0.0, self._cy, z_shift))

        self._solid: Solid = self.to_assembly().solid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of the full upright kit.

        Explosion vectors follow the true physical bottom-insertion disassembly
        order (Base fixed at ``(0, 0, 0)``, Clamp sliding out ``+Y``, and
        SpringSeatWasher -> ShaftBody -> ShaftCrown -> Servo exiting downward
        along ``-Z`` clear of the closed top LEGO plate).
        """
        asm = Assembly(name="ServoSaverKit")
        asm.add(
            self.base.solid,
            name=self._base_name,
            color="steelblue",
            explosion_vector=(0.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.clamp.solid,
            name=self._clamp_name,
            color="darkorange",
            explosion_vector=(0.0, 1.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self._crown_placed,
            name="ShaftCrown",
            color="gold",
            explosion_vector=(0.0, 0.0, -2.0),
            material_role="structural",
        )
        asm.add(
            self._body_placed,
            name="ShaftBody",
            color="royalblue",
            explosion_vector=(0.0, 0.0, -1.5),
            material_role="structural",
        )
        asm.add(
            self._washer_placed,
            name="SpringSeatWasher",
            color="silver",
            explosion_vector=(0.0, 0.0, -1.0),
            material_role="structural",
        )
        if self._servo_placed is not None and self._servo_name is not None:
            asm.add(
                self._servo_placed,
                name=self._servo_name,
                color="dimgray",
                explosion_vector=(0.0, 0.0, -3.0),
                material_role="hardware_clearance",
            )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ``(solid, name, color)`` tuples for assembly preview and export."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Upright assembled multi-solid compound (5 printed bodies, +1 if ``include_servo=True``)."""
        return self._solid

    def to_print_assembly(self, gap: float = 6.0) -> Assembly:
        """Return the bed-ready zero-overlap :class:`Assembly` via :func:`build_print_plate`."""
        asm, _ = build_print_plate(
            servo_profile=self.servo_profile,
            profile=self.profile,
            washer_heights=self.washer_heights,
            include_lockout=self.include_lockout,
            lockout_height=self.lockout_height,
            include_mount=True,
            gap=gap,
        )
        return asm

    def print_plate(self, gap: float = 6.0) -> Solid:
        """Return a bed-ready compound :class:`Solid` with every kit part flat on ``Z = 0``."""
        return self.to_print_assembly(gap=gap).solid

    def manufacturing_intent(
        self,
        *,
        print_oriented: bool = False,
        plate_gap: float = 6.0,
    ) -> ManufacturingIntent:
        """Return validated ``ManufacturingIntent`` v1.0 for this servo-saver kit.

        Parameters
        ----------
        print_oriented : bool
            When ``False`` (default, matching :attr:`solid` /
            :meth:`to_assembly`), emits an upright reference intent with
            ``strength="avoid"``, ``allow_auto_reorient=True``,
            ``supports=None``, spatial selectors transformed into the upright
            assembled frame, and guidance pointing to :meth:`print_plate` /
            :func:`build_print_plate` and the Plate 1 (``0.20 mm``) / Plate 2
            (``0.10 mm``) split. When ``True``, delegates to
            :func:`build_print_plate` with spacing *plate_gap* and returns its
            composed bed-ready intent (preserving ``x-plate-plan``,
            ``BodySelector`` ``ReinforcedRegion``s, and
            ``allow_auto_reorient=False``).
        plate_gap : float
            XY body spacing in mm when *print_oriented* is ``True``. Default
            ``6.0``.
        """
        kit_fqn = "vibe_cading.lego_adapters.servos.shaft_with_saver.ServoSaverKit"
        if print_oriented:
            if (
                isinstance(plate_gap, bool)
                or not isinstance(plate_gap, numbers.Real)
                or not math.isfinite(float(plate_gap))
                or float(plate_gap) <= 0.0
            ):
                raise ValueError(f"plate_gap must be > 0, got {plate_gap}")
            _, plate_intent = build_print_plate(
                servo_profile=self.servo_profile,
                profile=self.profile,
                washer_heights=self.washer_heights,
                include_lockout=self.include_lockout,
                lockout_height=self.lockout_height,
                include_mount=True,
                gap=float(plate_gap),
            )
            return replace(
                plate_intent,
                provenance=replace(
                    plate_intent.provenance,
                    model_fqn=kit_fqn,
                ),
            )

        asm = self.to_assembly()
        kit_bb = asm.bounding_box()

        base_intent = self.base.manufacturing_intent(print_oriented=False)
        clamp_intent = self.clamp.manufacturing_intent()
        crown_intent = self.crown.manufacturing_intent()
        body_intent = self.body.manufacturing_intent()
        washer_intent = self.washer.manufacturing_intent()

        composed_features: list[FeatureIntent] = []
        seen_feat_ids: set[str] = set()

        def _append_features(
            feats: Sequence[FeatureIntent],
            *,
            body_name: str,
            offset: tuple[float, float, float],
            flip_z_shift: float | None = None,
        ) -> None:
            prefix = slugify_part_name(body_name)
            for feat in feats:
                transformed = (
                    flip_x_180_translate_z_feature(feat, flip_z_shift)
                    if flip_z_shift is not None
                    else feat
                )
                placed = _strip_no_supports(
                    translate_feature(transformed, offset, id_prefix=prefix)
                )
                fid = placed.id
                if fid in seen_feat_ids:
                    n = 2
                    while f"{fid}_{n}" in seen_feat_ids:
                        n += 1
                    fid = f"{fid}_{n}"
                    placed = replace(placed, id=fid)
                seen_feat_ids.add(fid)
                composed_features.append(placed)

        _append_features(
            base_intent.features,
            body_name=self._base_name,
            offset=(0.0, 0.0, 0.0),
        )
        _append_features(
            clamp_intent.features,
            body_name=self._clamp_name,
            offset=(0.0, 0.0, 0.0),
        )
        _append_features(
            crown_intent.features,
            body_name="ShaftCrown",
            offset=(0.0, self._cy, self._z_base),
        )
        _append_features(
            body_intent.features,
            body_name="ShaftBody",
            offset=(0.0, self._cy, self._z_body),
            flip_z_shift=self.body.total_height,
        )
        _append_features(
            washer_intent.features,
            body_name="SpringSeatWasher",
            offset=(0.0, self._cy, self._z_washer_bot),
            flip_z_shift=self.washer.height,
        )

        component_intents = (
            base_intent,
            clamp_intent,
            crown_intent,
            body_intent,
            washer_intent,
        )
        merged_loads: list[LoadCase] = []
        seen_load_labels: set[str] = set()
        for ci in component_intents:
            if ci.structural is not None:
                for lc in ci.structural.load_cases:
                    if lc.label not in seen_load_labels:
                        seen_load_labels.add(lc.label)
                        merged_loads.append(lc)

        reinforced_regions = tuple(
            ReinforcedRegion(
                label=f"{slugify_part_name(body_name)}_solid_100pct",
                selector=BodySelector(name=body_name),
                strength="must",
                requirement=RegionRequirement(
                    min_wall_loops=4,
                    min_infill_pct=100.0,
                    solid=True,
                ),
                reason=(
                    f"Print {body_name} 100% solid (>=4 walls, 100% infill) "
                    "at 0.10 mm layers (Plate 2) for smooth cam/cone surfaces "
                    "and full torsional strength."
                ),
            )
            for body_name in ("ShaftCrown", "ShaftBody", "SpringSeatWasher")
        )

        any_elephant_foot_modeled = any(
            ci.tolerances.elephant_foot_relief_modeled for ci in component_intents
        )

        servo_clause = (
            f"; exclude the non-printed '{self._servo_name}' hardware_clearance "
            "reference body before slicing"
            if self.include_servo and self._servo_name is not None
            else ""
        )
        cooling_note = (
            f"{PETG_FINE_COOLING_NOTE} Upright assembled reference pose: export "
            "print_plate() / to_print_assembly() or shaft_with_saver.build_print_plate() "
            "to split Plate 1 (mount Base inverted on top LEGO face + Clamp flat on "
            "Z=0 at 0.20 mm layers) and Plate 2 (ShaftCrown, ShaftBody inverted on "
            "axle face, and SpringSeatWasher flat seat on Z=0, 100% solid at 0.10 mm "
            f"layers / 0.12 mm fallback){servo_clause}."
        )
        orientation_reason = (
            "Assembled upright servo-saver kit reference pose cannot be printed "
            "support-free as a rigid unit (Base must flip 180 deg onto its flat top "
            "LEGO face, ShaftBody and SpringSeatWasher print inverted on Z=0, and "
            "fine cam parts require 0.10 mm layers"
            + (
                f", plus non-printed '{self._servo_name}' hardware_clearance body is included"
                if self.include_servo and self._servo_name is not None
                else ""
            )
            + "); export print_plate() / to_print_assembly() or "
            "shaft_with_saver.build_print_plate() for Plate 1 (0.20 mm mount) and "
            "Plate 2 (0.10 mm / 0.12 mm fallback 100% solid saver + washers)."
        )

        post_processing = (
            (
                PostProcessingStep(
                    kind="other",
                    description=(
                        f"Exclude the non-printed '{self._servo_name}' hardware_clearance "
                        "reference body when slicing, or export print_plate() / "
                        "to_print_assembly() / shaft_with_saver.build_print_plate()."
                    ),
                    selector=BodySelector(name=self._servo_name),
                ),
            )
            if self.include_servo and self._servo_name is not None
            else ()
        )

        kit_slug = slugify_part_name(f"servo_saver_kit_{self.servo_profile}")
        return ManufacturingIntent(
            part=PartIdentity(
                name=kit_slug,
                title=f"Servo-Saver & 2-Piece Mount Kit ({self.servo_profile})",
                summary=(
                    f"Complete upright {self.servo_profile} LEGO Technic servo-saver "
                    f"kit combining {self._base_name}, {self._clamp_name}, ShaftCrown, "
                    "ShaftBody, and SpringSeatWasher"
                    + (
                        f" with non-printed {self._servo_name} hardware_clearance reference."
                        if self.include_servo and self._servo_name is not None
                        else "."
                    )
                ),
                tags=(
                    "servo",
                    "servo-saver",
                    "servo-mount",
                    "assembly",
                    slugify_part_name(self.servo_profile),
                    "lego-technic",
                ),
                bodies=asm.to_body_specs(),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=(kit_bb.xmin, kit_bb.ymin, kit_bb.zmin),
                bbox_max_mm=(kit_bb.xmax, kit_bb.ymax, kit_bb.zmax),
                body_count=len(asm.parts),
            ),
            tolerances=servo_tolerance_contract(
                self.profile,
                layer_height_mm=0.10,
                elephant_foot_relief_modeled=any_elephant_foot_modeled,
            ),
            environment=servo_environment(load_type="impact"),
            material=servo_petg_material(
                role_note="complete 3-lobe servo saver kit and 2-piece interlocking mount"
            ),
            orientation=OrientationIntent(
                candidates=(
                    OrientationCandidate(
                        up_axis=(0.0, 0.0, 1.0),
                        strength="avoid",
                        reason=orientation_reason,
                        rule_ref="dfam-fdm:O1,O3",
                    ),
                ),
                allow_auto_reorient=True,
                adhesion_hint="brim_outer",
            ),
            structural=StructuralIntent(
                safety_factor=2.5,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=0.8,
                min_infill_pct=30.0,
                preferred_infill_patterns=("gyroid", "concentric"),
                load_cases=tuple(merged_loads),
                reinforced_regions=reinforced_regions,
            ),
            features=tuple(composed_features),
            slicing_hints=petg_slicing_hints(
                layer_height_mm=LayerHeightRange(
                    min_mm=0.10,
                    target_mm=0.10,
                    max_mm=0.20,
                ),
                support_reason=None,
                cooling_note=cooling_note,
                include_supports=False,
            ),
            post_processing=post_processing,
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn=kit_fqn,
            ),
            extensions=(petg_slicing_extension(cooling_note=cooling_note),),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready full servo-saver kit assembly demo."""
        kit = cls(**kwargs)
        return kit.assembly_pieces()
