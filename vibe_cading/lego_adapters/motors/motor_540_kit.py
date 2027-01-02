# SPDX-License-Identifier: Apache-2.0

"""Unified 540/550 Control+ XL LEGO motor mount kit, assembly & print-plate builder.

Provides the first-class :class:`Motor540MountKit` composite
(:class:`~vibe_cading.protocols.PartProtocol` +
:class:`~vibe_cading.protocols.AssemblyProtocol` +
:class:`~vibe_cading.design.protocol.ManufacturingIntentProtocol`), plus
module-level :func:`assemble` and :func:`build_print_plate` mirroring
:mod:`vibe_cading.lego_adapters.servos.shaft_with_saver`:

* :class:`Motor540RearPlate`: Strict ``3×5`` Layer 2 rear plate (``Z = 0..8 mm``).
* :class:`Motor540FrontNose`: Strict ``3×3`` Layer 1 front nose (``Z = 8..16 mm``,
  integral press-fit pins ``Z = 3..8 mm``).
* :class:`Motor540HexCoupler`: Captive ``6.0 mm`` AF hex output shaft
  (``Z = 3.85..23.9 mm``, ``0.25 mm`` integral ``Ø7.4 mm`` gear thrust shoulder
  at ``Z = 16.25 mm``) with flush radial ``M3×2.5`` grub screw and ``M3`` end tap.
* :class:`Motor540AxleCoupler`: Captive female LEGO cross-axle socket coupler
  (``Z = 3.85..23.9 mm``) with flush radial ``M3×2.5`` grub screw.
* :class:`Mod1HexGear`: Slip-fit Module 1.0 spur gears (``12T`` & ``16T`` defaults,
  seated at ``Z = 16.25..23.65 mm``).

Preview the full kit or assembled drivetrain via ``render_3d.py``::

    python3 vibe_cading/tools/render_3d.py vibe_cading.lego_adapters.motors.motor_540_kit.Motor540MountKit
    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.motors.motor_540_kit
    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.lego_adapters.motors.motor_540_kit --explode Z=8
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
    Provenance,
    RegionRequirement,
    ReinforcedRegion,
    StructuralIntent,
    slugify_part_name,
)
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.lego_adapters.motors._constants import (
    COUPLER_FRONT_PROTRUSION,
    COUPLER_GRUB_SCREW_SIZE,
    COUPLER_HUB_Z0,
    DEFAULT_GEAR_TEETH,
    GEAR_AXIAL_STANDOFF,
    GEAR_FACE_WIDTH,
    HEX_END_SCREW_SIZE,
    HEX_END_TAP_DEPTH,
    HEX_SHAFT_AF,
    LAYER_THICK,
    MIN_GEAR_ROOT_WALL,
)
from vibe_cading.lego_adapters.motors._intent_helpers import (
    DRIVETRAIN_LAYER_HEIGHT_RANGE,
    HOUSING_LAYER_HEIGHT_RANGE,
    PETG_DRIVETRAIN_COOLING_NOTE,
    PETG_HOUSING_COOLING_NOTE,
    motor_environment,
    motor_petg_material,
    motor_petg_slicing_extension,
    motor_slicing_hints,
    motor_tolerance_contract,
    strip_no_supports,
    translate_feature,
)
from vibe_cading.lego_adapters.motors.mod1_hex_gear import Mod1HexGear
from vibe_cading.lego_adapters.motors.motor_540_couplers import (
    Motor540AxleCoupler,
    Motor540HexCoupler,
)
from vibe_cading.lego_adapters.motors.motor_540_mount import (
    Motor540FrontNose,
    Motor540MountAssembly,
    Motor540RearPlate,
)
from vibe_cading.print_settings import (
    ProfileSpec,
    ToleranceProfile,
    resolve_profile,
)
from vibe_cading.protocols import AssemblyPiece

__all__ = [
    "DEFAULT_GEAR_TEETH",
    "Mod1HexGear",
    "Motor540AxleCoupler",
    "Motor540FrontNose",
    "Motor540HexCoupler",
    "Motor540MountAssembly",
    "Motor540MountKit",
    "Motor540RearPlate",
    "assemble",
    "build_print_plate",
]

_VALID_COUPLER_TYPES: tuple[str, str] = ("hex6", "female_axle")

_VALUE_DOC = {
    "Motor540MountKit.coupler_type": {
        "hex6": (
            "Captive 6.0 mm AF hex output shaft (Motor540HexCoupler) paired with "
            "slip-fit Mod 1 hex spur gear(s) (default)"
        ),
        "female_axle": (
            "Captive female LEGO Technic cross-axle socket coupler "
            "(Motor540AxleCoupler, 7.0 mm socket depth)"
        ),
    },
}

_API_RELATIONS = {
    "Motor540MountKit": {
        "assembly_members": [
            "Motor540RearPlate",
            "Motor540FrontNose",
            "Motor540HexCoupler",
            "Motor540AxleCoupler",
            "Mod1HexGear",
        ],
        "related_classes": ["Motor540MountAssembly"],
        "mating_plane": (
            "Upright .solid / .to_assembly(): Z=0 540/550 motor faceplate seat, "
            "Z=8.0 Layer 2/1 seam, Z=16.0 Control+ XL front face, coupler hub at "
            "Z=3.85, Mod1HexGear seated at Z=16.25 (hex6 and female_axle couplers "
            "are mutually exclusive in the upright assembly); .print_plate() / "
            ".to_print_assembly(): all bodies flat on Z=0 with FrontNose inverted"
        ),
    },
}


def _validate_coupler_type(
    coupler_type: object,
) -> Literal["hex6", "female_axle"]:
    if not isinstance(coupler_type, str) or coupler_type not in _VALID_COUPLER_TYPES:
        raise ValueError(
            f"Unknown coupler_type {coupler_type!r}; expected one of "
            f"{list(_VALID_COUPLER_TYPES)}"
        )
    return coupler_type  # type: ignore[return-value]


def _validate_gear_teeth(gear_teeth: Sequence[int] | int) -> tuple[int, ...]:
    if isinstance(gear_teeth, bool):
        raise ValueError(
            f"gear_teeth must be a sequence of integers >= 6, got {gear_teeth!r}"
        )
    if isinstance(gear_teeth, int):
        raw_items: Sequence[object] = (gear_teeth,)
    elif isinstance(gear_teeth, (str, bytes, bytearray)):
        raise ValueError(
            f"gear_teeth must be a sequence of integers >= 6, got {gear_teeth!r}"
        )
    else:
        try:
            raw_items = tuple(gear_teeth)  # type: ignore[arg-type]
        except TypeError as exc:
            raise ValueError(
                f"gear_teeth must be a sequence of integers >= 6, got {gear_teeth!r}"
            ) from exc

    teeth_list: list[int] = []
    for raw_t in raw_items:
        if isinstance(raw_t, bool) or not isinstance(raw_t, int) or raw_t < 6:
            raise ValueError(
                f"gear_teeth entries must be integers >= 6, got {raw_t!r}"
            )
        teeth_list.append(int(raw_t))
    return tuple(teeth_list)


def _validate_positive_float(value: object, *, name: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, numbers.Real)
        or not math.isfinite(float(value))
        or float(value) <= 0.0
    ):
        raise ValueError(f"{name} must be finite and > 0, got {value!r}")
    return float(value)


def assemble(
    coupler_type: Literal["hex6", "female_axle"] = "hex6",
    profile: ProfileSpec = None,
    *,
    gear_teeth: int | None = 12,
    include_housing: bool = True,
) -> list[AssemblyPiece]:
    """Assemble the 540/550 motor mount + drivetrain in world coordinates.

    At default ``coupler_type="hex6"``, places :class:`Motor540RearPlate`
    (``Z = 0..8 mm``), :class:`Motor540FrontNose` (``Z = 3..16 mm``),
    :class:`Motor540HexCoupler` (``Z = 3.85..23.9 mm``), and the seated
    :class:`Mod1HexGear` (``Z = 16.25..23.65 mm`` when *gear_teeth* is not
    ``None``). Pass ``coupler_type="female_axle"`` to assemble with
    :class:`Motor540AxleCoupler` instead.
    """
    validated_type = _validate_coupler_type(coupler_type)
    prof = resolve_profile(profile)

    pieces: list[AssemblyPiece] = []
    if include_housing:
        rear = Motor540RearPlate(profile=prof)
        nose = Motor540FrontNose(profile=prof)
        pieces.append((rear.solid, "Motor540RearPlate", "lightgrey"))
        pieces.append((nose.solid, "Motor540FrontNose", "steelblue"))

    if validated_type == "hex6":
        coupler = Motor540HexCoupler(profile=prof)
        pieces.append(
            (coupler.solid.translate((0.0, 0.0, COUPLER_HUB_Z0)), "Motor540HexCoupler", "orangered")
        )
        if gear_teeth is not None:
            gear = Mod1HexGear(teeth=gear_teeth, profile=prof)
            pieces.append(
                (
                    gear.solid.translate((0.0, 0.0, 2.0 * LAYER_THICK + GEAR_AXIAL_STANDOFF)),
                    f"Mod1HexGear_{gear.teeth}T",
                    "goldenrod",
                )
            )
    else:
        coupler = Motor540AxleCoupler(profile=prof)
        pieces.append(
            (coupler.solid.translate((0.0, 0.0, COUPLER_HUB_Z0)), "Motor540AxleCoupler", "crimson")
        )

    return pieces


def build_print_plate(
    profile: ProfileSpec = None,
    *,
    include_housing: bool = True,
    include_female_coupler: bool = True,
    include_hex_coupler: bool = True,
    gear_teeth: Sequence[int] | int = DEFAULT_GEAR_TEETH,
    hex_af: float = HEX_SHAFT_AF,
    front_protrusion: float = COUPLER_FRONT_PROTRUSION,
    gear_face_width: float = GEAR_FACE_WIDTH,
    gear_profile_shift: float = 0.0,
    grub_screw: str | None = COUPLER_GRUB_SCREW_SIZE,
    end_retainer_screw: str | None = HEX_END_SCREW_SIZE,
    end_tap_depth: float = HEX_END_TAP_DEPTH,
    gap: float = 6.0,
) -> tuple[Assembly, ManufacturingIntent]:
    """Build a bed-ready 540/550 motor mount + drivetrain plate and composed ``ManufacturingIntent``.

    Arranges every requested part flat on ``Z = 0`` in its support-free print
    orientation with guaranteed zero XY overlap:

    * **Row 1 (Housing — ``min_wall_loops=4``, ``min_infill_pct=25.0``):**
      :class:`Motor540RearPlate` (flat on ``Z = 0``) and
      :class:`Motor540FrontNose` (``print_solid()``, flipped upside-down onto
      its flat Control+ XL front face with press-fit pins pointing ``+Z``).
    * **Row 2 (Drivetrain — ``min_wall_loops=6``, ``min_infill_pct=100.0``,
      ``solid=True`` via ``BodySelector`` :class:`ReinforcedRegion`s):**
      optional :class:`Motor540AxleCoupler`, optional :class:`Motor540HexCoupler`,
      and each :class:`Mod1HexGear` for *gear_teeth* (default ``(12, 16)``).

    Composes the returned :class:`ManufacturingIntent` directly from every
    component's ``manufacturing_intent()`` by translating all spatial selectors
    by each body's placement offset ``(dx, dy, dz)``, propagating modeled
    elephant-foot relief conservatively (with per-body flags in
    ``x-plate-plan``), enforcing ``supports.policy="none"``,
    ``allow_auto_reorient=False``, ``wall_order="inner_outer"``, and
    ``scarf_seam="forbid"``.
    """
    gap_f = _validate_positive_float(gap, name="gap")
    teeth_tuple = _validate_gear_teeth(gear_teeth)
    prof = resolve_profile(profile)

    housing_entries: list[tuple[Solid, str, str, ManufacturingIntent]] = []
    if include_housing:
        rear = Motor540RearPlate(profile=prof)
        nose = Motor540FrontNose(profile=prof)
        housing_entries = [
            (
                rear.solid,
                "Motor540RearPlate",
                "lightgrey",
                rear.manufacturing_intent(),
            ),
            (
                nose.print_solid(),
                "Motor540FrontNose",
                "steelblue",
                nose.manufacturing_intent(print_oriented=True),
            ),
        ]

    drivetrain_entries: list[tuple[Solid, str, str, ManufacturingIntent]] = []
    if include_female_coupler:
        axle_coupler = Motor540AxleCoupler(
            profile=prof,
            front_protrusion=front_protrusion,
            grub_screw=grub_screw,
        )
        drivetrain_entries.append(
            (
                axle_coupler.solid,
                "Motor540AxleCoupler",
                "crimson",
                axle_coupler.manufacturing_intent(),
            )
        )
    if include_hex_coupler:
        hex_coupler = Motor540HexCoupler(
            profile=prof,
            hex_af=hex_af,
            front_protrusion=front_protrusion,
            grub_screw=grub_screw,
            end_retainer_screw=end_retainer_screw,
            end_tap_depth=end_tap_depth,
        )
        if teeth_tuple and gear_face_width > hex_coupler.exposed_hex_length + 1e-6:
            raise ValueError(
                f"gear_face_width ({gear_face_width} mm) exceeds exposed "
                f"hex shaft length ({hex_coupler.exposed_hex_length:.2f} mm) "
                "above the Ø7.4 mm thrust shoulder"
            )
        drivetrain_entries.append(
            (
                hex_coupler.solid,
                "Motor540HexCoupler",
                "orangered",
                hex_coupler.manufacturing_intent(),
            )
        )
    gear_palette = ("goldenrod", "darkorange", "peru", "chocolate")
    for idx, t in enumerate(teeth_tuple):
        gear = Mod1HexGear(
            teeth=t,
            profile=prof,
            face_width=gear_face_width,
            hex_af=hex_af,
            profile_shift=gear_profile_shift,
        )
        color = gear_palette[idx % len(gear_palette)]
        drivetrain_entries.append(
            (
                gear.solid,
                f"Mod1HexGear_{t}T",
                color,
                gear.manufacturing_intent(),
            )
        )

    if not housing_entries and not drivetrain_entries:
        raise ValueError(
            "build_print_plate requires at least one housing, coupler, or gear component"
        )

    asm = Assembly(name="motor_540_mount_kit_plate")
    composed_features: list[FeatureIntent] = []
    reinforced_regions: list[ReinforcedRegion] = []
    merged_loads: list[LoadCase] = []
    seen_load_labels: set[str] = set()
    housing_body_names: list[str] = []
    drivetrain_body_names: list[str] = []
    elephant_foot_by_body: dict[str, bool] = {}
    seen_feat_ids: set[str] = set()

    def _place_row(
        entries: Sequence[tuple[Solid, str, str, ManufacturingIntent]],
        *,
        row_y: float,
        is_drivetrain: bool,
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
            if is_drivetrain:
                drivetrain_body_names.append(body_name)
            else:
                housing_body_names.append(body_name)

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

            if is_drivetrain:
                reinforced_regions.append(
                    ReinforcedRegion(
                        label=f"{prefix}_solid_100pct",
                        selector=BodySelector(name=body_name),
                        strength="must",
                        requirement=RegionRequirement(
                            min_wall_loops=6,
                            min_infill_pct=100.0,
                            solid=True,
                        ),
                        reason=(
                            f"Print {body_name} 100% solid (>=6 concentric wall loops, "
                            "100% infill) for 540/550 motor torsion, gear tooth root "
                            "strength, and radial M3 grub-screw clamping."
                        ),
                    )
                )

            placed_bb = placed.bounding_box()
            cursor_x = placed_bb.xmax + gap_f
            row_ymax = max(row_ymax, placed_bb.ymax)
        return row_ymax

    next_row_y = 0.0
    if housing_entries:
        row1_ymax = _place_row(housing_entries, row_y=0.0, is_drivetrain=False)
        next_row_y = row1_ymax + gap_f
    if drivetrain_entries:
        _place_row(drivetrain_entries, row_y=next_row_y, is_drivetrain=True)

    plate_bb = asm.bounding_box()
    any_elephant_foot_modeled = any(elephant_foot_by_body.values())
    drivetrain_only = not housing_body_names

    plates_spec: list[dict[str, object]] = []
    if housing_body_names:
        plates_spec.append(
            {
                "plate": 1,
                "name": "motor_540_housing",
                "bodies": list(housing_body_names),
                "layer_height_mm": {"min": 0.16, "target": 0.20, "max": 0.20},
                "infill_pct": 25.0,
                "min_wall_loops": 4,
                "elephant_foot_relief_modeled": any(
                    elephant_foot_by_body[b] for b in housing_body_names
                ),
                "notes": (
                    "RearPlate flat on Z=0 and FrontNose inverted onto front "
                    "Control+ XL face (Z=0, pins pointing +Z); 4 walls / 25% gyroid."
                ),
            }
        )
    if drivetrain_body_names:
        plates_spec.append(
            {
                "plate": 2 if housing_body_names else 1,
                "name": "motor_540_drivetrain",
                "bodies": list(drivetrain_body_names),
                "layer_height_mm": {"min": 0.12, "target": 0.20, "max": 0.20},
                "infill_pct": 100.0,
                "min_wall_loops": 6,
                "elephant_foot_relief_modeled": any(
                    elephant_foot_by_body[b] for b in drivetrain_body_names
                ),
                "notes": (
                    "Print all couplers and Mod 1 hex gears 100% solid with >=6 "
                    "concentric wall loops and ~8-10 s minimum layer time."
                ),
            }
        )
    plate_plan: dict[str, object] = {
        "plates": plates_spec,
        "elephant_foot_relief_by_body": dict(elephant_foot_by_body),
    }

    cooling_note = (
        PETG_DRIVETRAIN_COOLING_NOTE
        if drivetrain_only
        else (
            f"{PETG_HOUSING_COOLING_NOTE} Use per-object reinforced settings "
            "(>=6 concentric wall loops, 100% solid, ~8-10 s min layer time) on "
            "all coupler and Mod 1 gear bodies."
        )
    )
    layer_range = (
        DRIVETRAIN_LAYER_HEIGHT_RANGE
        if drivetrain_body_names
        else HOUSING_LAYER_HEIGHT_RANGE
    )
    intent = ManufacturingIntent(
        part=PartIdentity(
            name="motor_540_mount_kit_plate",
            title="540/550 Motor Control+ XL LEGO Mount, Couplers & Mod 1 Gears Print Plate",
            summary=(
                f"Bed-ready multi-body PETG print plate ({len(housing_body_names)} housing "
                f"+ {len(drivetrain_body_names)} solid drivetrain bodies, all flat on Z=0)."
            ),
            tags=(
                "lego-technic",
                "540-motor",
                "550-motor",
                "control-plus-xl",
                "print-plate",
            ),
            bodies=asm.to_body_specs(),
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=(plate_bb.xmin, plate_bb.ymin, plate_bb.zmin),
            bbox_max_mm=(plate_bb.xmax, plate_bb.ymax, plate_bb.zmax),
            body_count=len(asm.parts),
            source_format="3mf",
        ),
        tolerances=motor_tolerance_contract(
            prof,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=any_elephant_foot_modeled,
        ),
        environment=motor_environment(load_type="cyclic"),
        material=motor_petg_material(
            role_note="540/550 motor Control+ XL mount, shaft couplers, and Mod 1 hex gears"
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
                        "All bodies are pre-oriented flat on Z=0 in their support-free "
                        "print orientations (FrontNose inverted with pins UP); do not auto-reorient."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="brim_outer" if drivetrain_body_names else "skirt",
        ),
        structural=StructuralIntent(
            safety_factor=2.0,
            min_wall_loops=6 if drivetrain_only else 4,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=100.0 if drivetrain_only else 25.0,
            preferred_infill_patterns=(
                ("concentric", "gyroid") if drivetrain_only else ("gyroid", "cubic")
            ),
            load_cases=tuple(merged_loads),
            reinforced_regions=tuple(reinforced_regions),
        ),
        features=tuple(composed_features),
        slicing_hints=motor_slicing_hints(
            layer_height_mm=layer_range,
            support_reason=(
                "100% support-free plate: every housing, coupler, and Mod 1 gear "
                "body sits in its support-free print orientation on Z=0."
            ),
            cooling_note=cooling_note,
            include_supports=True,
        ),
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn="vibe_cading.lego_adapters.motors.motor_540_kit.build_print_plate",
        ),
        extensions=(
            motor_petg_slicing_extension(cooling_note=cooling_note),
            ("x-plate-plan", plate_plan),
        ),
    )
    return asm, intent


class Motor540MountKit:
    """Unified 540/550 Control+ XL LEGO Technic motor mount, couplers & Mod 1 gear kit.

    Combines the strict 2-piece Control+ XL housing
    (:class:`Motor540RearPlate` + :class:`Motor540FrontNose`) with either the
    ``6.0 mm`` hex drivetrain (:class:`Motor540HexCoupler` +
    :class:`Mod1HexGear` pinions) or the female cross-axle coupler
    (:class:`Motor540AxleCoupler`).

    Implements :class:`~vibe_cading.protocols.PartProtocol` (``.solid``),
    :class:`~vibe_cading.protocols.AssemblyProtocol` (``.to_assembly()``,
    ``.assembly_pieces()``), and
    :class:`~vibe_cading.design.protocol.ManufacturingIntentProtocol`
    (``.manufacturing_intent()``), while exposing bed-ready print plate
    helpers :meth:`to_print_assembly` and :meth:`print_plate`.

    Coordinate system (upright assembled pose)
    ------------------------------------------
    * ``Z = 0.0``: 540/550 motor faceplate seat plane.
    * ``Z = 0.0..8.0``: :class:`Motor540RearPlate` (3×5 studs).
    * ``Z = 3.0..16.0``: :class:`Motor540FrontNose` (3×3 studs, pins ``3..8``).
    * ``Z = 3.85..23.9``: active coupler (:class:`Motor540HexCoupler` or
      :class:`Motor540AxleCoupler`).
    * ``Z = 16.25..23.65``: seated :class:`Mod1HexGear` (first entry of
      ``gear_teeth`` when ``coupler_type="hex6"``).

    Parameters
    ----------
    coupler_type : Literal["hex6", "female_axle"]
        Drivetrain coupler mounted in the upright assembly. Default ``"hex6"``.
    profile : ProfileSpec
        Manufacturing tolerance profile resolved via :func:`resolve_profile`
        and forwarded to every component.
    gear_teeth : Sequence[int] | int
        Mod 1 hex gear tooth count(s) included on :meth:`print_plate` /
        :meth:`to_print_assembly` (default ``(12, 16)``). When
        ``coupler_type="hex6"`` and non-empty, ``gear_teeth[0]`` seats on the
        hex shaft in the upright assembly.
    hex_af : float
        Hexagonal shaft across-flats dimension (mm). Default ``6.0``.
    front_protrusion : float
        Coupler protrusion above Layer 1 (mm). Default ``7.9``.
    gear_face_width : float
        Axial face width of each Mod 1 hex gear (mm). Default ``7.4``.
    gear_profile_shift : float
        ISO 21771 profile shift coefficient ``x`` forwarded to
        :class:`Mod1HexGear`. Default ``0.0``.
    grub_screw : str | None
        Radial grub screw metric size onto the D-flat (default ``"M3"``).
    end_retainer_screw : str | None
        Blind axial retainer screw metric size in the hex tip (default ``"M3"``).
    end_tap_depth : float
        Blind end-retainer tap depth in the hex tip (mm). Default ``4.4``.
    include_female_coupler_on_plate : bool
        When ``True`` (default), include :class:`Motor540AxleCoupler` alongside
        :class:`Motor540HexCoupler` and gears on :meth:`to_print_assembly` /
        :meth:`print_plate` for a complete 6-part print kit.
    """

    def __init__(
        self,
        coupler_type: Literal["hex6", "female_axle"] = "hex6",
        profile: ProfileSpec = None,
        *,
        gear_teeth: Sequence[int] | int = DEFAULT_GEAR_TEETH,
        hex_af: float = HEX_SHAFT_AF,
        front_protrusion: float = COUPLER_FRONT_PROTRUSION,
        gear_face_width: float = GEAR_FACE_WIDTH,
        gear_profile_shift: float = 0.0,
        grub_screw: str | None = COUPLER_GRUB_SCREW_SIZE,
        end_retainer_screw: str | None = HEX_END_SCREW_SIZE,
        end_tap_depth: float = HEX_END_TAP_DEPTH,
        include_female_coupler_on_plate: bool = True,
    ) -> None:
        self.coupler_type: Literal["hex6", "female_axle"] = _validate_coupler_type(
            coupler_type
        )
        self.profile: ToleranceProfile = resolve_profile(profile)
        self.gear_teeth: tuple[int, ...] = _validate_gear_teeth(gear_teeth)
        self.hex_af: float = _validate_positive_float(hex_af, name="hex_af")
        self.front_protrusion: float = _validate_positive_float(
            front_protrusion, name="front_protrusion"
        )
        self.gear_face_width: float = _validate_positive_float(
            gear_face_width, name="gear_face_width"
        )
        if isinstance(gear_profile_shift, bool) or not isinstance(gear_profile_shift, numbers.Real) or not math.isfinite(float(gear_profile_shift)):
            raise ValueError(f"gear_profile_shift must be finite, got {gear_profile_shift!r}")
        self.gear_profile_shift: float = float(gear_profile_shift)
        self.grub_screw: str | None = grub_screw
        self.end_retainer_screw: str | None = end_retainer_screw
        self.end_tap_depth: float = _validate_positive_float(
            end_tap_depth, name="end_tap_depth"
        )
        self.include_female_coupler_on_plate: bool = bool(include_female_coupler_on_plate)

        self.rear_plate = Motor540RearPlate(profile=self.profile)
        self.front_nose = Motor540FrontNose(profile=self.profile)

        self.hex_coupler: Motor540HexCoupler | None = None
        self.axle_coupler: Motor540AxleCoupler | None = None
        self.seated_gear: Mod1HexGear | None = None

        if self.coupler_type == "hex6":
            self.hex_coupler = Motor540HexCoupler(
                profile=self.profile,
                hex_af=self.hex_af,
                front_protrusion=self.front_protrusion,
                grub_screw=self.grub_screw,
                end_retainer_screw=self.end_retainer_screw,
                end_tap_depth=self.end_tap_depth,
            )
            self._coupler_name: str = "Motor540HexCoupler"
            self._coupler_color: str = "orangered"
            self._coupler_placed: Solid = self.hex_coupler.solid.translate(
                (0.0, 0.0, COUPLER_HUB_Z0)
            )
            if self.gear_teeth:
                if self.gear_face_width > self.hex_coupler.exposed_hex_length + 1e-6:
                    raise ValueError(
                        f"gear_face_width ({self.gear_face_width} mm) exceeds exposed "
                        f"hex shaft length ({self.hex_coupler.exposed_hex_length:.2f} mm) "
                        "above the Ø7.4 mm thrust shoulder"
                    )
                # Eagerly validate every requested gear tooth count so bad entries fail at __init__.
                bore_r = (self.hex_af + 2.0 * self.profile.slip.radial) / math.sqrt(3.0)
                for t in self.gear_teeth:
                    root_r = (t / 2.0) - 1.25 + self.gear_profile_shift
                    if root_r - bore_r < MIN_GEAR_ROOT_WALL:
                        raise ValueError(
                            f"{t}T Mod 1 gear root_r={root_r:.2f} mm leaves "
                            f"{root_r - bore_r:.2f} mm < {MIN_GEAR_ROOT_WALL:.2f} mm "
                            f"radial wall around {self.hex_af:g} mm hex bore"
                        )
                self.seated_gear = Mod1HexGear(
                    teeth=self.gear_teeth[0],
                    profile=self.profile,
                    face_width=self.gear_face_width,
                    hex_af=self.hex_af,
                    profile_shift=self.gear_profile_shift,
                )
        else:
            self.axle_coupler = Motor540AxleCoupler(
                profile=self.profile,
                front_protrusion=self.front_protrusion,
                grub_screw=self.grub_screw,
            )
            self._coupler_name = "Motor540AxleCoupler"
            self._coupler_color = "crimson"
            self._coupler_placed = self.axle_coupler.solid.translate(
                (0.0, 0.0, COUPLER_HUB_Z0)
            )

        self._gear_z0: float = 2.0 * LAYER_THICK + GEAR_AXIAL_STANDOFF
        self._gear_placed: Solid | None = (
            self.seated_gear.solid.translate((0.0, 0.0, self._gear_z0))
            if self.seated_gear is not None
            else None
        )
        self._solid: Solid = self.to_assembly().solid

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of the upright kit.

        Explosion vectors follow the true physical front-to-back disassembly
        order (RearPlate anchored at ``(0, 0, 0)``, Coupler at ``+0.8 Z``,
        FrontNose sliding cleanly off over the shaft at ``+1.8 Z``, and
        Mod1HexGear sliding off the hex tip first at ``+2.8 Z``).
        """
        asm = Assembly(name="Motor540MountKit")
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
            explosion_vector=(0.0, 0.0, 1.8),
            material_role="structural",
        )
        asm.add(
            self._coupler_placed,
            name=self._coupler_name,
            color=self._coupler_color,
            explosion_vector=(0.0, 0.0, 0.8),
            material_role="structural",
        )
        if self.seated_gear is not None and self._gear_placed is not None:
            asm.add(
                self._gear_placed,
                name=f"Mod1HexGear_{self.seated_gear.teeth}T",
                color="goldenrod",
                explosion_vector=(0.0, 0.0, 2.8),
                material_role="structural",
            )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ``(solid, name, color)`` tuples for assembly preview and export."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Upright assembled multi-solid compound."""
        return self._solid

    def to_print_assembly(self, gap: float = 6.0) -> Assembly:
        """Return the bed-ready zero-overlap :class:`Assembly` via :func:`build_print_plate`."""
        include_female = (
            self.include_female_coupler_on_plate or self.coupler_type == "female_axle"
        )
        include_hex = self.coupler_type == "hex6"
        plate_teeth = self.gear_teeth if include_hex else ()
        asm, _ = build_print_plate(
            profile=self.profile,
            include_housing=True,
            include_female_coupler=include_female,
            include_hex_coupler=include_hex,
            gear_teeth=plate_teeth,
            hex_af=self.hex_af,
            front_protrusion=self.front_protrusion,
            gear_face_width=self.gear_face_width,
            gear_profile_shift=self.gear_profile_shift,
            grub_screw=self.grub_screw,
            end_retainer_screw=self.end_retainer_screw,
            end_tap_depth=self.end_tap_depth,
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
        """Return validated ``ManufacturingIntent`` v1.0 for this 540/550 motor kit.

        Parameters
        ----------
        print_oriented : bool
            When ``False`` (default, matching :attr:`solid` /
            :meth:`to_assembly`), emits an upright reference intent with
            ``strength="avoid"``, ``allow_auto_reorient=True``,
            ``supports=None``, spatial selectors transformed into the upright
            assembled frame, ``BodySelector`` 100%-solid ``ReinforcedRegion``s
            on drivetrain bodies, and guidance pointing to :meth:`print_plate`
            / :func:`build_print_plate`. When ``True``, delegates to
            :func:`build_print_plate` with spacing *plate_gap* and returns its
            composed bed-ready intent (``supports.policy="none"``,
            ``allow_auto_reorient=False``, ``x-plate-plan``).
        plate_gap : float
            XY body spacing in mm when *print_oriented* is ``True``.
            Default ``6.0``.
        """
        kit_fqn = "vibe_cading.lego_adapters.motors.motor_540_kit.Motor540MountKit"
        if print_oriented:
            gap_f = _validate_positive_float(plate_gap, name="plate_gap")
            include_female = (
                self.include_female_coupler_on_plate or self.coupler_type == "female_axle"
            )
            include_hex = self.coupler_type == "hex6"
            plate_teeth = self.gear_teeth if include_hex else ()
            _, plate_intent = build_print_plate(
                profile=self.profile,
                include_housing=True,
                include_female_coupler=include_female,
                include_hex_coupler=include_hex,
                gear_teeth=plate_teeth,
                hex_af=self.hex_af,
                front_protrusion=self.front_protrusion,
                gear_face_width=self.gear_face_width,
                gear_profile_shift=self.gear_profile_shift,
                grub_screw=self.grub_screw,
                end_retainer_screw=self.end_retainer_screw,
                end_tap_depth=self.end_tap_depth,
                gap=gap_f,
            )
            return replace(
                plate_intent,
                provenance=replace(plate_intent.provenance, model_fqn=kit_fqn),
            )

        asm = self.to_assembly()
        kit_bb = asm.bounding_box()

        rear_intent = self.rear_plate.manufacturing_intent()
        nose_intent = self.front_nose.manufacturing_intent(print_oriented=False)
        active_coupler = (
            self.hex_coupler if self.coupler_type == "hex6" else self.axle_coupler
        )
        assert active_coupler is not None
        coupler_intent = active_coupler.manufacturing_intent()
        gear_intent = (
            self.seated_gear.manufacturing_intent()
            if self.seated_gear is not None
            else None
        )

        composed_features: list[FeatureIntent] = []
        seen_feat_ids: set[str] = set()

        def _append_features(
            feats: Sequence[FeatureIntent],
            *,
            body_name: str,
            offset: tuple[float, float, float],
        ) -> None:
            prefix = slugify_part_name(body_name)
            for feat in feats:
                placed = strip_no_supports(
                    translate_feature(feat, offset, id_prefix=prefix)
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
            rear_intent.features,
            body_name="Motor540RearPlate",
            offset=(0.0, 0.0, 0.0),
        )
        _append_features(
            nose_intent.features,
            body_name="Motor540FrontNose",
            offset=(0.0, 0.0, 0.0),
        )
        _append_features(
            coupler_intent.features,
            body_name=self._coupler_name,
            offset=(0.0, 0.0, COUPLER_HUB_Z0),
        )
        drivetrain_body_names: list[str] = [self._coupler_name]
        if self.seated_gear is not None and gear_intent is not None:
            gear_body_name = f"Mod1HexGear_{self.seated_gear.teeth}T"
            _append_features(
                gear_intent.features,
                body_name=gear_body_name,
                offset=(0.0, 0.0, self._gear_z0),
            )
            drivetrain_body_names.append(gear_body_name)

        component_intents: list[ManufacturingIntent] = [
            rear_intent,
            nose_intent,
            coupler_intent,
        ]
        if gear_intent is not None:
            component_intents.append(gear_intent)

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
                label=f"{slugify_part_name(bname)}_solid_100pct",
                selector=BodySelector(name=bname),
                strength="must",
                requirement=RegionRequirement(
                    min_wall_loops=6,
                    min_infill_pct=100.0,
                    solid=True,
                ),
                reason=(
                    f"Print {bname} 100% solid (>=6 concentric wall loops, 100% infill) "
                    "for 540/550 motor torsion, tooth root strength, and radial grub clamp."
                ),
            )
            for bname in drivetrain_body_names
        )

        any_elephant_foot_modeled = any(
            ci.tolerances.elephant_foot_relief_modeled for ci in component_intents
        )
        cooling_note = (
            f"{PETG_HOUSING_COOLING_NOTE} Upright assembled reference pose: export "
            "print_plate() / to_print_assembly() or motor_540_kit.build_print_plate() "
            "so FrontNose flips upside-down onto Z=0 and drivetrain parts print 100% "
            "solid (>=6 concentric wall loops, ~8-10 s min layer time)."
        )
        orientation_reason = (
            "Assembled upright 540/550 motor kit reference pose cannot be printed "
            "support-free as a rigid unit (FrontNose pins point downward into "
            "RearPlate and the coupler floats inside the cavity); export print_plate() "
            "/ to_print_assembly() or motor_540_kit.build_print_plate() for a bed-ready "
            "Z=0 layout."
        )
        kit_slug = slugify_part_name(f"motor_540_mount_kit_{self.coupler_type}")
        return ManufacturingIntent(
            part=PartIdentity(
                name=kit_slug,
                title=f"540/550 Motor Control+ XL LEGO Mount Kit ({self.coupler_type})",
                summary=(
                    f"Complete upright 540/550 Control+ XL motor mount kit combining "
                    f"Motor540RearPlate, Motor540FrontNose, and {self._coupler_name}"
                    + (
                        f" + Mod1HexGear_{self.seated_gear.teeth}T."
                        if self.seated_gear is not None
                        else "."
                    )
                ),
                tags=(
                    "lego-technic",
                    "540-motor",
                    "550-motor",
                    "control-plus-xl",
                    "assembly",
                    slugify_part_name(self.coupler_type),
                ),
                bodies=asm.to_body_specs(),
            ),
            geometry_ref=GeometryRef(
                bbox_min_mm=(kit_bb.xmin, kit_bb.ymin, kit_bb.zmin),
                bbox_max_mm=(kit_bb.xmax, kit_bb.ymax, kit_bb.zmax),
                body_count=len(asm.parts),
            ),
            tolerances=motor_tolerance_contract(
                self.profile,
                layer_height_mm=0.20,
                elephant_foot_relief_modeled=any_elephant_foot_modeled,
            ),
            environment=motor_environment(load_type="cyclic"),
            material=motor_petg_material(
                role_note="540/550 motor Control+ XL mount, couplers, and Mod 1 hex gears"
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
                adhesion_hint="skirt",
            ),
            structural=StructuralIntent(
                safety_factor=2.0,
                min_wall_loops=4,
                min_top_bottom_thickness_mm=1.0,
                min_infill_pct=25.0,
                preferred_infill_patterns=("gyroid", "cubic"),
                load_cases=tuple(merged_loads),
                reinforced_regions=reinforced_regions,
            ),
            features=tuple(composed_features),
            slicing_hints=motor_slicing_hints(
                layer_height_mm=LayerHeightRange(min_mm=0.12, target_mm=0.20, max_mm=0.20),
                support_reason=None,
                cooling_note=cooling_note,
                include_supports=False,
            ),
            provenance=Provenance(
                generator="vibe-cading",
                model_fqn=kit_fqn,
            ),
            extensions=(motor_petg_slicing_extension(cooling_note=cooling_note),),
        )

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Return a viewer-ready full 540/550 motor mount kit assembly demo."""
        return cls(**kwargs).assembly_pieces()
