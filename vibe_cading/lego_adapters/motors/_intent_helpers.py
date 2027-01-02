# SPDX-License-Identifier: Apache-2.0

"""Shared ManufacturingIntent v1.0 helpers for 540/550 LEGO motor adapters.

Pure stdlib + ``vibe_cading.design.intent`` + ``vibe_cading.print_settings``
+ ``vibe_cading.lego_adapters.motors._constants`` (strictly zero ``OCP``,
``build123d``, ``cadquery``, ``trimesh``, ``manifold3d``, or
``vibe_cading.geometry`` imports) so backend isolation and lightweight
metadata tooling stay clean.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any, Literal

from vibe_cading.design.intent import (
    BBoxSelector,
    BodySelector,
    BodySpec,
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
    PrinterGates,
    Provenance,
    Selector,
    ServiceEnvironment,
    SlicingHints,
    StructuralIntent,
    SupportHint,
    ToleranceContract,
    WholePartSelector,
)
from vibe_cading.print_settings import ToleranceProfile

BBox3D = tuple[tuple[float, float, float], tuple[float, float, float]]

HOUSING_LAYER_HEIGHT_RANGE: LayerHeightRange = LayerHeightRange(
    min_mm=0.16,
    target_mm=0.20,
    max_mm=0.20,
)
DRIVETRAIN_LAYER_HEIGHT_RANGE: LayerHeightRange = LayerHeightRange(
    min_mm=0.12,
    target_mm=0.20,
    max_mm=0.20,
)

PETG_HOUSING_COOLING_NOTE: str = (
    "Dry PETG filament; keep inner_outer wall order with precise_wall enabled "
    "and forbid scarf seams (dfam-fdm:SI1,SI2) for LEGO Technic pin holes and "
    "press-fit alignment pins; keep overhang fan moderate (~65%)."
)
PETG_DRIVETRAIN_COOLING_NOTE: str = (
    "Dry PETG filament; print 100% solid with >=6 concentric wall loops and "
    "~8-10 s minimum layer time on small upper coupler/gear layers; use "
    "inner_outer wall order and forbid scarf seams (dfam-fdm:SI1,SI2) on "
    "small cylindrical/hex shafts and Mod 1 gear teeth. Calibrate press.radial "
    "or print a quick M3 self-tapping pilot test coupon before final assembly (dfam-fdm:H3)."
)


def _r6(value: float) -> float:
    """Round coordinate to 1e-6 mm (1 nm) while eliminating negative zero."""
    val = round(float(value), 6)
    return 0.0 if val == 0.0 else val


# ---------------------------------------------------------------------------
# Shared PETG/ASA environment, material, tolerance & slicing-hint builders
# ---------------------------------------------------------------------------


def motor_environment(
    *,
    load_type: Literal["static", "cyclic", "impact", "sustained_clamp"] = "cyclic",
) -> ServiceEnvironment:
    """Return the 540/550 brushed RC motor service environment."""
    return ServiceEnvironment(
        service_temp_continuous_c=55.0,
        service_temp_peak_c=75.0,
        load_type=load_type,
        uv_outdoor=False,
        moisture_exposure="indoor_dry",
        chemical_exposure=("none",),
        flex_required=False,
    )


def motor_petg_material(*, role_note: str) -> MaterialIntent:
    """Return PETG-first material intent for 540/550 motor mount & drivetrain parts."""
    return MaterialIntent(
        recommended=(
            MaterialRecommendation(
                family="PETG",
                strength="prefer",
                reason=(
                    "PETG tolerates 540/550 brushed motor warmth, delivers high "
                    f"layer toughness, and holds snug press-fit pins ({role_note})."
                ),
                rule_ref="material-selection:MAT1,MAT3",
            ),
            MaterialRecommendation(
                family="ASA",
                strength="prefer",
                reason=(
                    "Higher-HDT enclosed-printer alternative when sustained "
                    "motor faceplate temperatures exceed 65 C."
                ),
                rule_ref="material-selection:MAT1",
            ),
        ),
        excluded=(
            MaterialExclusion(
                family="PLA",
                strength="avoid",
                reason=(
                    "PLA softens near warm 540/550 motor cans (55-75 C) and "
                    "creeps under M3 mounting screw and radial grub-screw clamp loads."
                ),
                rule_ref="material-selection:MAT1,MAT2",
            ),
        ),
        printer_gates=PrinterGates(
            nozzle_hardness="brass",
            enclosure_required=False,
            ventilation_required=False,
            drying_recommended=True,
        ),
    )


def motor_tolerance_contract(
    profile: ToleranceProfile,
    *,
    layer_height_mm: float = 0.20,
    elephant_foot_relief_modeled: bool,
) -> ToleranceContract:
    """Build a baked-in ``ToleranceContract`` from the resolved profile."""
    return ToleranceContract.from_profile(
        profile,
        baked_in=True,
        applied=True,
        design_assumptions=DesignAssumptions(
            nozzle_mm=0.40,
            line_width_mm=0.45,
            layer_height_mm=layer_height_mm,
            max_overhang_deg=45.0,
            max_bridge_mm=10.0,
        ),
        xy_compensation_policy="preserve_zero",
        elephant_foot_relief_modeled=elephant_foot_relief_modeled,
    )


def motor_slicing_hints(
    *,
    layer_height_mm: LayerHeightRange,
    support_reason: str | None,
    cooling_note: str,
    seam_policy: Literal[
        "aligned", "rear", "nearest", "random", "avoid_mating_surfaces"
    ] = "aligned",
    include_supports: bool = True,
) -> SlicingHints:
    """Build validated FDM/PETG ``SlicingHints`` per ``dfam-fdm`` SI1 & SI2."""
    supports = (
        SupportHint(
            policy="none",
            type="auto",
            interface_material=None,
            reason=support_reason or "",
        )
        if include_supports
        else None
    )
    return SlicingHints(
        max_nozzle_mm=0.40,
        layer_height_mm=layer_height_mm,
        supports=supports,
        seam_policy=seam_policy,
        scarf_seam="forbid",
        wall_generator="arachne",
        wall_order="inner_outer",
        avoid_crossing_walls=True,
        cooling_note=cooling_note,
    )


def motor_petg_slicing_extension(
    *,
    cooling_note: str,
    extra: Mapping[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Build the ``x-petg-slicing`` extension pair."""
    payload: dict[str, Any] = {
        "scarf_seam": "forbid",
        "wall_generator": "arachne",
        "wall_order": "inner_outer",
        "avoid_crossing_walls": True,
        "overhang_fan_pct": 65,
        "cooling_note": cooling_note,
    }
    if extra:
        payload.update(extra)
    return ("x-petg-slicing", payload)


# ---------------------------------------------------------------------------
# Spatial selector & feature rigid-transform helpers
# ---------------------------------------------------------------------------


def translate_selector(
    selector: Selector,
    offset: tuple[float, float, float],
) -> Selector:
    """Translate *selector* by ``(dx, dy, dz)`` in ``cad_z_up_mm`` coordinates."""
    dx, dy, dz = offset
    if isinstance(selector, (WholePartSelector, BodySelector)):
        return selector
    if isinstance(selector, BBoxSelector):
        x0, y0, z0 = selector.min_mm
        x1, y1, z1 = selector.max_mm
        return BBoxSelector(
            min_mm=(_r6(x0 + dx), _r6(y0 + dy), _r6(z0 + dz)),
            max_mm=(_r6(x1 + dx), _r6(y1 + dy), _r6(z1 + dz)),
        )
    if isinstance(selector, CylinderSelector):
        ox, oy, oz = selector.origin_mm
        return CylinderSelector(
            origin_mm=(_r6(ox + dx), _r6(oy + dy), _r6(oz + dz)),
            axis=selector.axis,
            radius_mm=selector.radius_mm,
            length_mm=selector.length_mm,
            margin_mm=selector.margin_mm,
        )
    if isinstance(selector, PlaneFaceSelector):
        px, py, pz = selector.point_mm
        return PlaneFaceSelector(
            point_mm=(_r6(px + dx), _r6(py + dy), _r6(pz + dz)),
            normal=selector.normal,
            tolerance_mm=selector.tolerance_mm,
        )
    raise TypeError(f"Unsupported selector type: {type(selector).__name__}")


def flip_x_180_translate_z_selector(
    selector: Selector,
    z_shift: float,
) -> Selector:
    """Transform *selector* by ``rotate('X', 180).translate((0, 0, z_shift))``.

    Matches ``(x, y, z) -> (x, -y, z_shift - z)`` used by
    ``Motor540FrontNose.print_solid()``. Vertical ``-Z`` cylinders after the
    flip are canonicalized to start at their lower Z end with axis ``(0, 0, 1)``.
    """
    if isinstance(selector, (WholePartSelector, BodySelector)):
        return selector
    if isinstance(selector, BBoxSelector):
        x0, y0, z0 = selector.min_mm
        x1, y1, z1 = selector.max_mm
        return BBoxSelector(
            min_mm=(_r6(x0), _r6(-y1), _r6(z_shift - z1)),
            max_mm=(_r6(x1), _r6(-y0), _r6(z_shift - z0)),
        )
    if isinstance(selector, CylinderSelector):
        ox, oy, oz = selector.origin_mm
        ax, ay, az = selector.axis
        new_ox = _r6(ox)
        new_oy = _r6(-oy)
        new_oz = _r6(z_shift - oz)
        new_ax = _r6(ax)
        new_ay = _r6(-ay)
        new_az = _r6(-az)
        if abs(new_ax) < 1e-9 and abs(new_ay) < 1e-9 and new_az < 0.0:
            new_oz = _r6(new_oz - selector.length_mm)
            new_az = _r6(-new_az)
        return CylinderSelector(
            origin_mm=(new_ox, new_oy, new_oz),
            axis=(new_ax, new_ay, new_az),
            radius_mm=selector.radius_mm,
            length_mm=selector.length_mm,
            margin_mm=selector.margin_mm,
        )
    if isinstance(selector, PlaneFaceSelector):
        px, py, pz = selector.point_mm
        nx, ny, nz = selector.normal
        return PlaneFaceSelector(
            point_mm=(_r6(px), _r6(-py), _r6(z_shift - pz)),
            normal=(_r6(nx), _r6(-ny), _r6(-nz)),
            tolerance_mm=selector.tolerance_mm,
        )
    raise TypeError(f"Unsupported selector type: {type(selector).__name__}")


def translate_feature(
    feature: FeatureIntent,
    offset: tuple[float, float, float],
    *,
    id_prefix: str = "",
) -> FeatureIntent:
    """Return a copy of *feature* with translated selector and optional ID prefix."""
    new_id = f"{id_prefix}_{feature.id}" if id_prefix else feature.id
    return replace(
        feature,
        id=new_id,
        selector=translate_selector(feature.selector, offset),
    )


def flip_x_180_translate_z_feature(
    feature: FeatureIntent,
    z_shift: float,
) -> FeatureIntent:
    """Return a copy of *feature* transformed by 180 deg X-flip + Z-shift."""
    return replace(
        feature,
        selector=flip_x_180_translate_z_selector(feature.selector, z_shift),
    )


def strip_no_supports(feature: FeatureIntent) -> FeatureIntent:
    """Drop bed-orientation-specific ``no_supports`` constraints for upright assembly poses."""
    return replace(
        feature,
        constraints=tuple(c for c in feature.constraints if c.rule != "no_supports"),
    )


def selector_bbox_mm(selector: Selector) -> BBox3D | None:
    """Compute the axis-aligned bounding box of a ``BBoxSelector`` or ``CylinderSelector``."""
    if isinstance(selector, BBoxSelector):
        return (selector.min_mm, selector.max_mm)
    if isinstance(selector, CylinderSelector):
        ox, oy, oz = selector.origin_mm
        ax, ay, az = selector.axis
        norm = math.sqrt(ax * ax + ay * ay + az * az)
        ux, uy, uz = ax / norm, ay / norm, az / norm
        length = selector.length_mm
        r = selector.radius_mm
        p1x, p1y, p1z = ox + length * ux, oy + length * uy, oz + length * uz
        rx = r * math.sqrt(max(0.0, 1.0 - ux * ux))
        ry = r * math.sqrt(max(0.0, 1.0 - uy * uy))
        rz = r * math.sqrt(max(0.0, 1.0 - uz * uz))
        return (
            (_r6(min(ox, p1x) - rx), _r6(min(oy, p1y) - ry), _r6(min(oz, p1z) - rz)),
            (_r6(max(ox, p1x) + rx), _r6(max(oy, p1y) + ry), _r6(max(oz, p1z) + rz)),
        )
    return None


# ---------------------------------------------------------------------------
# Component ManufacturingIntent builders
# ---------------------------------------------------------------------------


def build_rear_plate_intent(
    *,
    profile: ToleranceProfile,
    bbox_mm: BBox3D,
    layer_thick: float,
    l2_width: float,
    l2_height: float,
    boss_r: float,
    boss_depth: float,
    screw_xy: Sequence[tuple[float, float]],
    screw_head_r: float,
    socket_xy: Sequence[tuple[float, float]],
    socket_r: float,
    socket_depth: float,
    socket_chamfer: float,
    side_pin_ys: Sequence[float],
    side_pin_depth: float,
    side_pin_cb_r: float,
    bed_chamfer: float,
) -> ManufacturingIntent:
    """Build ``ManufacturingIntent`` v1.0 for :class:`Motor540RearPlate`."""
    half_w = l2_width / 2.0
    half_h = l2_height / 2.0
    features: list[FeatureIntent] = [
        FeatureIntent(
            id="motor_crown_pilot",
            label="540/550 motor centering crown pilot bore",
            kind="mating_bore",
            fit_grade="slip",
            selector=CylinderSelector(
                origin_mm=(0.0, 0.0, 0.0),
                axis=(0.0, 0.0, 1.0),
                radius_mm=_r6(boss_r),
                length_mm=_r6(boss_depth),
            ),
            constraints=(
                FeatureConstraint(
                    rule="no_supports",
                    strength="must",
                    reason="Crown pilot opens directly onto Z=0 bed and steps up at 45 deg into the Ø14 cavity.",
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="must",
                    reason="Concentric registration of the 540/550 motor crown keeps the output shaft centered.",
                ),
            ),
        ),
    ]

    for idx, (sx, sy) in enumerate(screw_xy, start=1):
        # Clip countersink bounding box cleanly to the strict 3-stud Y envelope.
        features.append(
            FeatureIntent(
                id=f"motor_m3_countersink_{idx}",
                label=f"M3 90-deg flat-head motor mounting hole #{idx}",
                kind="screw_hole",
                fit_grade="free",
                selector=BBoxSelector(
                    min_mm=(
                        _r6(max(-half_w, sx - screw_head_r)),
                        _r6(max(-half_h, sy - screw_head_r)),
                        0.0,
                    ),
                    max_mm=(
                        _r6(min(half_w, sx + screw_head_r)),
                        _r6(min(half_h, sy + screw_head_r)),
                        _r6(layer_thick),
                    ),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="90-deg (45-deg half-angle) countersink opens upward on Z=8.0 with zero supports.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="prefer",
                        reason="Keeps ISO 10642 M3 flat-head screws recessed cleanly below the Layer 1 seam.",
                    ),
                ),
            )
        )

    sock_z0 = layer_thick - socket_depth
    sock_outer_r = socket_r + socket_chamfer
    for idx, (px, py) in enumerate(socket_xy, start=1):
        features.append(
            FeatureIntent(
                id=f"join_pin_socket_{idx}",
                label=f"Straight drop-in press-fit alignment pin socket #{idx}",
                kind="mating_bore",
                fit_grade="press",
                selector=CylinderSelector(
                    origin_mm=(_r6(px), _r6(py), _r6(sock_z0)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=_r6(sock_outer_r),
                    length_mm=_r6(socket_depth),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Blind press-fit alignment sockets open upward on Z=8.0.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Calibrated press.radial socket bore locks Layer 1 against motor reaction torque.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seams inside press-fit sockets skew alignment and prevent full seating.",
                    ),
                ),
            )
        )

    for y_idx, py in enumerate(side_pin_ys, start=1):
        for side_label, orig_x, axis_x in (
            ("neg_x", -half_w, 1.0),
            ("pos_x", half_w, -1.0),
        ):
            features.append(
                FeatureIntent(
                    id=f"side_technic_pin_{side_label}_{y_idx}",
                    label=f"Horizontal side LEGO Technic pin hole ({side_label} #{y_idx})",
                    kind="mating_bore",
                    fit_grade="slip",
                    selector=CylinderSelector(
                        origin_mm=(_r6(orig_x), _r6(py), _r6(layer_thick / 2.0)),
                        axis=(axis_x, 0.0, 0.0),
                        radius_mm=_r6(side_pin_cb_r),
                        length_mm=_r6(side_pin_depth),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Standard Ø4.8 mm horizontal LEGO pin holes print cleanly under inner_outer wall order.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Preserves crisp LEGO Technic pin retention counterbores.",
                        ),
                    ),
                )
            )

    return ManufacturingIntent(
        part=PartIdentity(
            name="motor_540_rear_plate",
            title="540/550 Motor Mount — Rear Plate (Layer 2, 3x5)",
            summary=(
                "Strict 3x5-stud Control+ XL rear motor mount plate with 6 side "
                "Technic pin holes, Ø13.0 mm motor crown pilot, 2x M3 90-deg "
                "flat-head countersinks on 25 mm PCD, and 2x press-fit pin sockets."
            ),
            tags=("lego-technic", "540-motor", "550-motor", "control-plus-xl", "motor-mount"),
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=1,
        ),
        tolerances=motor_tolerance_contract(
            profile,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=(bed_chamfer > 0.0),
        ),
        environment=motor_environment(load_type="cyclic"),
        material=motor_petg_material(
            role_note="rear motor faceplate adapter and press-fit pin sockets"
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
                        "Motor-mating face flat on Z=0 prints the 45-deg crown step, "
                        "90-deg M3 countersinks, and upward-opening press-fit pin "
                        "sockets 100% support-free."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="skirt",
        ),
        structural=StructuralIntent(
            safety_factor=2.0,
            min_wall_loops=4,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=25.0,
            preferred_infill_patterns=("gyroid", "cubic"),
            load_cases=(
                LoadCase(
                    label="motor_mount_reaction_torque",
                    kind="torsion",
                    axis=(0.0, 0.0, 1.0),
                    duty="cyclic",
                    reason=(
                        "Carries 540/550 motor reaction torque from the 2x M3 "
                        "mounting screws into the 6 side Technic pins and press-fit sockets."
                    ),
                    rule_ref="structural-integrity:ST1",
                ),
                LoadCase(
                    label="motor_screw_clamp_preload",
                    kind="clamp_preload",
                    axis=(0.0, 0.0, 1.0),
                    duty="sustained_clamp",
                    reason="2x M3x10 flat-head screws clamp the rear plate tightly to the motor faceplate.",
                    rule_ref="structural-integrity:ST1",
                ),
            ),
        ),
        features=tuple(features),
        slicing_hints=motor_slicing_hints(
            layer_height_mm=HOUSING_LAYER_HEIGHT_RANGE,
            support_reason=(
                "Support-free flat on Z=0: 45-deg crown transition, 90-deg M3 "
                "countersinks, and upward-opening press-fit sockets (horizontal "
                "round Technic side pin holes print cleanly under inner_outer wall order)."
            ),
            cooling_note=PETG_HOUSING_COOLING_NOTE,
        ),
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn="vibe_cading.lego_adapters.motors.motor_540_mount.Motor540RearPlate",
        ),
        extensions=(motor_petg_slicing_extension(cooling_note=PETG_HOUSING_COOLING_NOTE),),
    )


def build_front_nose_intent(
    *,
    profile: ToleranceProfile,
    bbox_mm: BBox3D,
    layer_thick: float,
    l1_size: float,
    bore_r: float,
    front_pin_xy: Sequence[tuple[float, float]],
    front_cb_r: float,
    side_pin_ys: Sequence[float],
    side_pin_depth: float,
    side_pin_cb_r: float,
    join_pin_xy: Sequence[tuple[float, float]],
    join_pin_outer_r: float,
    join_pin_len: float,
    bed_chamfer: float,
    print_oriented: bool = False,
) -> ManufacturingIntent:
    """Build ``ManufacturingIntent`` v1.0 for :class:`Motor540FrontNose`."""
    z_top = 2.0 * layer_thick
    half_l1 = l1_size / 2.0

    upright_features: list[FeatureIntent] = [
        FeatureIntent(
            id="center_coupler_bore",
            label="Center Ø8.8 mm coupler clearance bore",
            kind="mating_bore",
            fit_grade="free",
            selector=CylinderSelector(
                origin_mm=(0.0, 0.0, _r6(layer_thick)),
                axis=(0.0, 0.0, 1.0),
                radius_mm=_r6(bore_r),
                length_mm=_r6(layer_thick),
            ),
            constraints=(
                FeatureConstraint(
                    rule="no_supports",
                    strength="must",
                    reason="Vertical through-bore clears rotating coupler neck and 6 mm hex shaft without supports.",
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="prefer",
                    reason="Maintains radial running clearance around the Ø7.4 mm neck and Ø6.93 mm hex corners.",
                ),
            ),
        ),
    ]

    for idx, (px, py) in enumerate(front_pin_xy, start=1):
        upright_features.append(
            FeatureIntent(
                id=f"front_technic_pin_{idx}",
                label=f"Front Control+ XL LEGO Technic pin hole #{idx}",
                kind="mating_bore",
                fit_grade="slip",
                selector=CylinderSelector(
                    origin_mm=(_r6(px), _r6(py), _r6(layer_thick)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=_r6(front_cb_r),
                    length_mm=_r6(layer_thick),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="45-deg counterbore_chamfer='far' eliminates OH5 ceilings when printed front-face down.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Preserves authentic Control+ XL 4-pin front face registration.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="prefer",
                        reason="Avoid Z-seam ridges inside the front Technic pin bores.",
                    ),
                ),
            )
        )

    for y_idx, py in enumerate(side_pin_ys, start=1):
        for side_label, orig_x, axis_x in (
            ("neg_x", -half_l1, 1.0),
            ("pos_x", half_l1, -1.0),
        ):
            upright_features.append(
                FeatureIntent(
                    id=f"side_technic_pin_{side_label}_{y_idx}",
                    label=f"Horizontal side LEGO Technic pin hole ({side_label} #{y_idx})",
                    kind="mating_bore",
                    fit_grade="slip",
                    selector=CylinderSelector(
                        origin_mm=(_r6(orig_x), _r6(py), _r6(1.5 * layer_thick)),
                        axis=(axis_x, 0.0, 0.0),
                        radius_mm=_r6(side_pin_cb_r),
                        length_mm=_r6(side_pin_depth),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Standard Ø4.8 mm horizontal LEGO pin holes print cleanly under inner_outer wall order.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Preserves crisp LEGO Technic side pin counterbores.",
                        ),
                    ),
                )
            )

    z_pin_tip = layer_thick - join_pin_len
    for idx, (px, py) in enumerate(join_pin_xy, start=1):
        upright_features.append(
            FeatureIntent(
                id=f"join_alignment_pin_{idx}",
                label=f"Integral Ø4.8 mm press-fit alignment pin #{idx}",
                kind="mating_shaft",
                fit_grade="press",
                selector=CylinderSelector(
                    origin_mm=(_r6(px), _r6(py), _r6(z_pin_tip)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=_r6(join_pin_outer_r),
                    length_mm=_r6(join_pin_len),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Pins point +Z when flipped onto front face (Z_print=0) with 45-deg root flare and tip chamfer.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Pin OD controls press-fit retention and anti-rotation shear transfer into RearPlate.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seams on alignment pins bind inside the press-fit sockets.",
                    ),
                ),
            )
        )

    upright_bed_face = PlaneFaceSelector(
        point_mm=(0.0, 0.0, _r6(z_top)),
        normal=(0.0, 0.0, 1.0),
        tolerance_mm=0.1,
    )

    if print_oriented:
        features = tuple(
            flip_x_180_translate_z_feature(feat, z_top) for feat in upright_features
        )
        bed_face = flip_x_180_translate_z_selector(upright_bed_face, z_top)
        orientation = OrientationIntent(
            candidates=(
                OrientationCandidate(
                    up_axis=(0.0, 0.0, 1.0),
                    bed_face=bed_face,
                    strength="must",
                    reason=(
                        "Already flipped upside-down onto the flat front Control+ XL "
                        "face (Z=0): press-fit alignment pins point +Z and 45-deg "
                        "counterbore_chamfer='far' prints 100% support-free."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="skirt",
        )
        load_z_axis = (0.0, 0.0, -1.0)
    else:
        features = tuple(upright_features)
        orientation = OrientationIntent(
            candidates=(
                OrientationCandidate(
                    up_axis=(0.0, 0.0, -1.0),
                    bed_face=upright_bed_face,
                    strength="must",
                    reason=(
                        "Flip 180 deg onto the flat front Control+ XL face (Z=16.0) "
                        "so integral press-fit alignment pins point +Z and front "
                        "counterbore chamfers print 100% support-free."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=True,
            adhesion_hint="skirt",
        )
        load_z_axis = (0.0, 0.0, 1.0)

    return ManufacturingIntent(
        part=PartIdentity(
            name="motor_540_front_nose",
            title="540/550 Motor Mount — Front Nose (Layer 1, 3x3)",
            summary=(
                "Strict 3x3-stud Control+ XL front nose with 4 front + 4 side "
                "Technic pin holes, Ø8.8 mm coupler bore, and 2x integral "
                "Ø4.8 x 5.0 mm straight press-fit alignment pins."
            ),
            tags=("lego-technic", "540-motor", "550-motor", "control-plus-xl", "motor-mount"),
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=1,
        ),
        tolerances=motor_tolerance_contract(
            profile,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=(bed_chamfer > 0.0),
        ),
        environment=motor_environment(load_type="cyclic"),
        material=motor_petg_material(
            role_note="front Control+ XL 3x3 nose with integral press-fit alignment pins"
        ),
        orientation=orientation,
        structural=StructuralIntent(
            safety_factor=2.0,
            min_wall_loops=4,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=25.0,
            preferred_infill_patterns=("gyroid", "cubic"),
            load_cases=(
                LoadCase(
                    label="alignment_pin_torsion_shear",
                    kind="torsion",
                    axis=load_z_axis,
                    duty="cyclic",
                    reason=(
                        "Integral Ø4.8 mm alignment pins react motor torque between "
                        "the 3x3 front nose and 3x5 rear plate."
                    ),
                    rule_ref="structural-integrity:ST1",
                ),
            ),
        ),
        features=features,
        slicing_hints=motor_slicing_hints(
            layer_height_mm=HOUSING_LAYER_HEIGHT_RANGE,
            support_reason=(
                "Support-free when printed front-face down (Z_print=0): integral "
                "alignment pins point +Z and front Technic pin holes use 45-deg "
                "counterbore_chamfer='far' (horizontal side holes print cleanly "
                "under inner_outer wall order)."
            ),
            cooling_note=PETG_HOUSING_COOLING_NOTE,
        ),
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn="vibe_cading.lego_adapters.motors.motor_540_mount.Motor540FrontNose",
        ),
        extensions=(motor_petg_slicing_extension(cooling_note=PETG_HOUSING_COOLING_NOTE),),
    )


def build_mount_assembly_intent(
    *,
    profile: ToleranceProfile,
    bodies: tuple[BodySpec, ...],
    bbox_mm: BBox3D,
    rear_intent: ManufacturingIntent,
    nose_intent: ManufacturingIntent,
    nose_offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    print_oriented: bool = False,
) -> ManufacturingIntent:
    """Compose RearPlate + FrontNose intents for :class:`Motor540MountAssembly`."""
    rear_feats = tuple(
        translate_feature(feat, (0.0, 0.0, 0.0), id_prefix="rear_plate")
        for feat in rear_intent.features
    )
    nose_feats_raw = (
        translate_feature(feat, nose_offset, id_prefix="front_nose")
        for feat in nose_intent.features
    )
    nose_feats = (
        tuple(nose_feats_raw)
        if print_oriented
        else tuple(strip_no_supports(feat) for feat in nose_feats_raw)
    )

    seen_labels: set[str] = set()
    merged_loads: list[LoadCase] = []
    for ci in (rear_intent, nose_intent):
        if ci.structural is not None:
            for lc in ci.structural.load_cases:
                if lc.label not in seen_labels:
                    seen_labels.add(lc.label)
                    merged_loads.append(lc)

    elephant_foot_modeled = (
        rear_intent.tolerances.elephant_foot_relief_modeled
        or nose_intent.tolerances.elephant_foot_relief_modeled
    )

    if print_oriented:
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
                        "Bed-ready housing plate: RearPlate flat on Z=0 and "
                        "FrontNose flipped upside-down onto its front face (Z=0) "
                        "with press-fit alignment pins pointing +Z."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="skirt",
        )
        slicing_hints = motor_slicing_hints(
            layer_height_mm=HOUSING_LAYER_HEIGHT_RANGE,
            support_reason=(
                "100% support-free plate: RearPlate flat on Z=0 and FrontNose "
                "inverted onto front Control+ XL face (Z=0)."
            ),
            cooling_note=PETG_HOUSING_COOLING_NOTE,
            include_supports=True,
        )
    else:
        orientation = OrientationIntent(
            candidates=(
                OrientationCandidate(
                    up_axis=(0.0, 0.0, 1.0),
                    strength="avoid",
                    reason=(
                        "Assembled upright 2-piece motor mount reference pose cannot "
                        "be printed support-free as a rigid unit (FrontNose pins "
                        "point downward into RearPlate sockets); export print_plate() "
                        "or to_print_assembly() so FrontNose flips onto Z=0."
                    ),
                    rule_ref="dfam-fdm:O1,O3",
                ),
            ),
            allow_auto_reorient=True,
            adhesion_hint="skirt",
        )
        slicing_hints = motor_slicing_hints(
            layer_height_mm=HOUSING_LAYER_HEIGHT_RANGE,
            support_reason=None,
            cooling_note=(
                f"{PETG_HOUSING_COOLING_NOTE} Split RearPlate (Z=0) and "
                "FrontNose (flip 180 deg onto front face Z=0) via print_plate() "
                "before slicing."
            ),
            include_supports=False,
        )

    return ManufacturingIntent(
        part=PartIdentity(
            name="motor_540_mount_assembly",
            title="540/550 Motor Control+ XL 2-Piece LEGO Mount Assembly",
            summary=(
                "2-piece strict 3x5 + 3x3 Control+ XL housing for 540/550 RC "
                "motors combining Motor540RearPlate and Motor540FrontNose."
            ),
            tags=("lego-technic", "540-motor", "550-motor", "control-plus-xl", "assembly"),
            bodies=bodies,
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=max(1, len(bodies)),
        ),
        tolerances=motor_tolerance_contract(
            profile,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=elephant_foot_modeled,
        ),
        environment=motor_environment(load_type="cyclic"),
        material=motor_petg_material(
            role_note="2-piece strict Control+ XL 540/550 motor housing"
        ),
        orientation=orientation,
        structural=StructuralIntent(
            safety_factor=2.0,
            min_wall_loops=4,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=25.0,
            preferred_infill_patterns=("gyroid", "cubic"),
            load_cases=tuple(merged_loads),
        ),
        features=rear_feats + nose_feats,
        slicing_hints=slicing_hints,
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn="vibe_cading.lego_adapters.motors.motor_540_mount.Motor540MountAssembly",
        ),
        extensions=(motor_petg_slicing_extension(cooling_note=PETG_HOUSING_COOLING_NOTE),),
    )


def build_coupler_intent(
    *,
    part_name: str,
    title: str,
    summary: str,
    model_fqn: str,
    profile: ToleranceProfile,
    bbox_mm: BBox3D,
    shaft_bore_r: float,
    shaft_bore_top: float,
    grub_screw: str | None,
    grub_r: float | None,
    grub_z_local: float,
    neck_outer_r: float,
    extra_features: Sequence[FeatureIntent],
    bed_chamfer: float,
) -> ManufacturingIntent:
    """Build ``ManufacturingIntent`` v1.0 for a captive 540/550 D-shaft coupler."""
    features: list[FeatureIntent] = [
        FeatureIntent(
            id="stepped_d_shaft_bore",
            label="Stepped round -> 43-deg beveled D-cut 3.175 mm motor shaft bore",
            kind="mating_bore",
            fit_grade="free",
            selector=CylinderSelector(
                origin_mm=(0.0, 0.0, 0.0),
                axis=(0.0, 0.0, 1.0),
                radius_mm=_r6(shaft_bore_r),
                length_mm=_r6(shaft_bore_top),
            ),
            constraints=(
                FeatureConstraint(
                    rule="no_supports",
                    strength="must",
                    reason="Upright stepped D-shaft bore transitions via a 43-deg bevel and needs zero supports.",
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="must",
                    reason="Free-fit radial clearance lets the coupler slide onto the steel 3.175 mm shaft without splitting.",
                ),
                FeatureConstraint(
                    rule="no_seam",
                    strength="must",
                    reason="Z-seams inside the small Ø3.5 mm D-bore bind on the motor shaft.",
                ),
            ),
        ),
    ]

    if grub_screw is not None and grub_r is not None:
        features.append(
            FeatureIntent(
                id="radial_grub_screw_tap",
                label=f"Radial {grub_screw} self-tapping grub screw bore onto D-flat",
                kind="screw_hole",
                fit_grade="press",
                selector=CylinderSelector(
                    origin_mm=(0.0, 0.0, _r6(grub_z_local)),
                    axis=(1.0, 0.0, 0.0),
                    radius_mm=_r6(grub_r),
                    length_mm=_r6(neck_outer_r),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Small horizontal M3 tap hole prints cleanly without supports.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Controls self-tapping M3x2.5 grub screw thread bite against the D-flat.",
                    ),
                ),
            )
        )

    features.extend(extra_features)

    load_cases: list[LoadCase] = [
        LoadCase(
            label="motor_shaft_torsion",
            kind="torsion",
            axis=(0.0, 0.0, 1.0),
            duty="cyclic",
            reason="Transfers 540/550 motor shaft torque from the D-flat into the LEGO drivetrain.",
            rule_ref="structural-integrity:ST1",
        ),
    ]
    if grub_screw is not None:
        load_cases.append(
            LoadCase(
                label="grub_screw_hoop_clamp",
                kind="clamp_preload",
                axis=(1.0, 0.0, 0.0),
                duty="sustained_clamp",
                reason=f"Radial {grub_screw} grub screw clamps onto the motor shaft D-flat.",
                rule_ref="structural-integrity:ST1",
            )
        )

    return ManufacturingIntent(
        part=PartIdentity(
            name=part_name,
            title=title,
            summary=summary,
            tags=("lego-technic", "540-motor", "550-motor", "coupler", "drivetrain"),
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=1,
        ),
        tolerances=motor_tolerance_contract(
            profile,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=(bed_chamfer > 0.0),
        ),
        environment=motor_environment(load_type="cyclic"),
        material=motor_petg_material(
            role_note="captive high-torque 540/550 motor shaft coupler"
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
                        "Upright on the Ø13.0 mm rear hub keeps the stepped D-shaft "
                        "bore and output socket/hex concentric and support-free."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="brim_outer",
        ),
        structural=StructuralIntent(
            safety_factor=2.0,
            min_wall_loops=6,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=100.0,
            preferred_infill_patterns=("concentric", "gyroid"),
            load_cases=tuple(load_cases),
        ),
        features=tuple(features),
        slicing_hints=motor_slicing_hints(
            layer_height_mm=DRIVETRAIN_LAYER_HEIGHT_RANGE,
            support_reason=(
                "Support-free upright on Z=0: 43-deg internal D-flat bevel, "
                "self-supporting output profile, and small radial M3 tap hole."
            ),
            cooling_note=PETG_DRIVETRAIN_COOLING_NOTE,
        ),
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn=model_fqn,
        ),
        extensions=(
            motor_petg_slicing_extension(cooling_note=PETG_DRIVETRAIN_COOLING_NOTE),
        ),
    )


def build_mod1_gear_intent(
    *,
    teeth: int,
    face_width: float,
    hex_af: float,
    bore_circum_r: float,
    profile: ToleranceProfile,
    bbox_mm: BBox3D,
) -> ManufacturingIntent:
    """Build ``ManufacturingIntent`` v1.0 for :class:`Mod1HexGear`."""
    return ManufacturingIntent(
        part=PartIdentity(
            name=f"mod1_hex_gear_{teeth}t",
            title=f"{teeth}T Module 1.0 LEGO-Compatible Spur Gear ({hex_af:g} mm Hex Bore)",
            summary=(
                f"{teeth}T Module 1.0 (20-deg PA, {face_width:g} mm face width) "
                f"spur gear with slip-fit {hex_af:g} mm hex bore for 540/550 hex coupler."
            ),
            tags=("lego-technic", "540-motor", "550-motor", "spur-gear", "mod1", "drivetrain"),
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=1,
        ),
        tolerances=motor_tolerance_contract(
            profile,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=False,
        ),
        environment=motor_environment(load_type="cyclic"),
        material=motor_petg_material(
            role_note=f"{teeth}T Mod 1 pinion carrying 540/550 motor tooth bending & hex-bore torque"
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
                        "Flat gear face on Z=0 aligns continuous XY filament loops "
                        "around every involute tooth root and the 6.0 mm hex bore "
                        "with zero supports."
                    ),
                    rule_ref="dfam-fdm:O1,S2",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="skirt",
        ),
        structural=StructuralIntent(
            safety_factor=2.0,
            min_wall_loops=6,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=100.0,
            preferred_infill_patterns=("concentric", "gyroid"),
            load_cases=(
                LoadCase(
                    label="gear_tooth_bending_torsion",
                    kind="torsion",
                    axis=(0.0, 0.0, 1.0),
                    duty="cyclic",
                    reason="Mod 1 involute teeth transmit 540/550 motor torque to mating LEGO Technic gears.",
                    rule_ref="structural-integrity:ST1",
                ),
                LoadCase(
                    label="hex_bore_torque_drive",
                    kind="shear",
                    axis=(0.0, 0.0, 1.0),
                    duty="cyclic",
                    reason="6.0 mm hex bore reacts full motor drive torque without stripping.",
                    rule_ref="structural-integrity:ST1",
                ),
            ),
        ),
        features=(
            FeatureIntent(
                id="mod1_hex_bore",
                label=f"Slip-fit {hex_af:g} mm hex drive bore",
                kind="mating_bore",
                fit_grade="slip",
                selector=CylinderSelector(
                    origin_mm=(0.0, 0.0, 0.0),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=_r6(bore_circum_r),
                    length_mm=_r6(face_width),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Vertical straight-extruded hex bore requires zero supports.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Slip-fit hex bore slides smoothly onto Motor540HexCoupler with zero radial slop.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seams on hex bore flats jam slide-on assembly.",
                    ),
                ),
            ),
        ),
        slicing_hints=motor_slicing_hints(
            layer_height_mm=DRIVETRAIN_LAYER_HEIGHT_RANGE,
            support_reason="100% support-free flat-extruded Mod 1 spur gear on Z=0.",
            cooling_note=PETG_DRIVETRAIN_COOLING_NOTE,
        ),
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn="vibe_cading.lego_adapters.motors.mod1_hex_gear.Mod1HexGear",
        ),
        extensions=(
            motor_petg_slicing_extension(cooling_note=PETG_DRIVETRAIN_COOLING_NOTE),
        ),
    )
