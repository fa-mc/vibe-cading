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

from collections.abc import Sequence
from dataclasses import replace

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
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece

__all__ = [
    "DEFAULT_WASHER_HEIGHTS",
    "LOCKOUT_WASHER_HEIGHT",
    "ShaftCrown",
    "ShaftBody",
    "SpringSeatWasher",
    "assemble",
    "build_print_plate",
]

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
    if servo_profile not in ShaftCrown.SERVO_PROFILES:
        raise ValueError(
            f"Unknown servo_profile {servo_profile!r}; expected one of "
            f"{sorted(ShaftCrown.SERVO_PROFILES)}"
        )
    if gap <= 0.0:
        raise ValueError(f"gap must be > 0, got {gap}")
    heights = tuple(float(h) for h in washer_heights)
    for h in heights:
        if h <= 0.0:
            raise ValueError(f"washer_heights entries must be > 0, got {h}")
    if include_lockout and lockout_height <= 0.0:
        raise ValueError(f"lockout_height must be > 0, got {lockout_height}")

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
