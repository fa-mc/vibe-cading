# SPDX-License-Identifier: Apache-2.0

"""Shared ManufacturingIntent v1.0 helpers for LEGO Technic servo adapters.

Pure stdlib + ``vibe_cading.design.intent`` + ``vibe_cading.print_settings``
(strictly zero ``OCP``, ``build123d``, ``cadquery``, ``trimesh``, ``manifold3d``,
or ``vibe_cading.geometry`` imports) so backend isolation and lightweight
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

FINE_LAYER_HEIGHT_RANGE: LayerHeightRange = LayerHeightRange(
    min_mm=0.10,
    target_mm=0.10,
    max_mm=0.12,
)
MOUNT_LAYER_HEIGHT_RANGE: LayerHeightRange = LayerHeightRange(
    min_mm=0.10,
    target_mm=0.20,
    max_mm=0.20,
)

PETG_FINE_COOLING_NOTE: str = (
    "Dry PETG filament; use inner_outer wall order, forbid scarf seams on "
    "<15 mm cylindrical cam/cone walls (dfam-fdm:SI1,SI2), moderate overhang "
    "fan (~65%), reduced outer-wall speed on 0.10 mm cam/cone layers, and "
    "archimedeanchords bottom fill on small circular first-layer footprints."
)
PETG_MOUNT_COOLING_NOTE: str = (
    "Dry PETG filament; use inner_outer wall order with precise_wall for "
    "support-free 45 deg horizontal dovetails and <=43.5 deg rear-corner "
    "bevels, forbid scarf seams (dfam-fdm:SI1,SI2), and keep overhang fan "
    "moderate (~65%) with reduced overhang speed."
)


def _r6(value: float) -> float:
    """Round coordinate to 1e-6 mm (1 nm) while eliminating negative zero."""
    val = round(float(value), 6)
    return 0.0 if val == 0.0 else val


# ---------------------------------------------------------------------------
# Shared PETG environment, material, tolerance & slicing-hint builders
# ---------------------------------------------------------------------------


def servo_environment(
    *,
    load_type: Literal["static", "cyclic", "impact", "sustained_clamp"] = "impact",
) -> ServiceEnvironment:
    """Return the micro-servo drivetrain service environment."""
    return ServiceEnvironment(
        service_temp_continuous_c=35.0,
        service_temp_peak_c=55.0,
        load_type=load_type,
        uv_outdoor=False,
        moisture_exposure="indoor_dry",
        chemical_exposure=("none",),
        flex_required=False,
    )


def servo_petg_material(*, role_note: str) -> MaterialIntent:
    """Return PETG-first material intent for servo saver & mount components."""
    return MaterialIntent(
        recommended=(
            MaterialRecommendation(
                family="PETG",
                strength="prefer",
                reason=(
                    "PETG resists thermal softening near warm micro-servo housings, "
                    "sustains compression-spring preload without PLA creep, and "
                    f"tolerates impact torque ({role_note})."
                ),
                rule_ref="material-selection:MAT1,MAT3",
            ),
            MaterialRecommendation(
                family="ASA",
                strength="prefer",
                reason=(
                    "Higher-HDT enclosed-printer alternative when servo case "
                    "temperatures exceed 60 C."
                ),
                rule_ref="material-selection:MAT1",
            ),
        ),
        excluded=(
            MaterialExclusion(
                family="PLA",
                strength="avoid",
                reason=(
                    "PLA creeps under sustained servo-saver spring preload and "
                    "softens near warm micro-servo housings (~50-55 C)."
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


def servo_tolerance_contract(
    profile: ToleranceProfile,
    *,
    layer_height_mm: float,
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


def petg_slicing_hints(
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


def petg_slicing_extension(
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
        "bottom_surface_pattern": "archimedeanchords",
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
    ``ServoMountBase.print_solid()`` and ``Injs2065ServoMountBase.print_solid()``.
    Vertical ``-Z`` cylinders after the flip are canonicalized to start at
    their lower Z end with axis ``(0, 0, 1)``.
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
        # Canonicalize vertical -Z cylinders to start at their lower Z face (+Z axis).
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
# Shared mount ManufacturingIntent builders (SG90 & INJS2065 2-piece mounts)
# ---------------------------------------------------------------------------


def build_mount_base_intent(
    *,
    part_name: str,
    title: str,
    summary: str,
    tags: tuple[str, ...],
    model_fqn: str,
    profile: ToleranceProfile,
    bbox_mm: BBox3D,
    total_height: float,
    outer_size: float,
    servo_center_y: float,
    spring_ceiling_z: float,
    shaft_exit_r: float,
    top_plate_z: float,
    top_pin_positions: Sequence[tuple[float, float]],
    axle_tip_r: float,
    pin_cb_r: float,
    stud_pitch: float,
    pin_hole_ys: Sequence[float],
    pin_hole_z: float,
    dovetail_x_in: float,
    dovetail_x_wide: float,
    detent_recess_depth: float,
    dovetail_slot_y_end: float,
    dovetail_slot_top_z: float,
    bottom_screw_y: float,
    bottom_screw_outer_r: float,
    bottom_screw_depth: float,
    bottom_screw_fit_grade: Literal["free", "slip", "press", "nominal"] = "nominal",
    print_oriented: bool = False,
) -> ManufacturingIntent:
    """Build ``ManufacturingIntent`` for a 2-piece LEGO Technic servo mount base.

    When *print_oriented* is ``False`` (default, matching ``.solid``), all
    selectors are emitted in the assembled upright frame and
    ``OrientationCandidate(up_axis=(0, 0, -1))`` instructs slicers to flip the
    flat top LEGO face onto the build plate. When *print_oriented* is ``True``
    (matching ``.print_solid()``), selectors are transformed by
    ``rotate('X', 180).translate((0, 0, total_height))`` and
    ``up_axis=(0, 0, 1)``, ``allow_auto_reorient=False`` lock the print pose.
    """
    half = outer_size / 2.0
    cy = servo_center_y
    clr_xy = profile.slip.radial
    x_in = dovetail_x_in - clr_xy
    x_out = dovetail_x_wide + clr_xy + detent_recess_depth
    rear_y = cy + half
    top_depth = total_height - top_plate_z

    upright_features: list[FeatureIntent] = [
        FeatureIntent(
            id="top_shaft_exit_bore",
            label="Top servo-saver shaft exit bore",
            kind="mating_bore",
            fit_grade="free",
            selector=CylinderSelector(
                origin_mm=(0.0, _r6(cy), _r6(spring_ceiling_z)),
                axis=(0.0, 0.0, 1.0),
                radius_mm=_r6(shaft_exit_r),
                length_mm=_r6(total_height - spring_ceiling_z),
            ),
            constraints=(
                FeatureConstraint(
                    rule="no_supports",
                    strength="must",
                    reason="Shaft exit bore rests flat on the build plate when flipped and needs no supports.",
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="must",
                    reason="Guides the rotating R=3.60 mm ShaftBody barrel with 0.15 mm radial running clearance.",
                ),
                FeatureConstraint(
                    rule="no_seam",
                    strength="must",
                    reason="Z-seam bumps inside the exit guide bore rub against the rotating ShaftBody barrel.",
                ),
            ),
        ),
    ]

    axle_specs = (
        ("pos_y", 0.0, cy + stud_pitch),
        ("neg_y", 0.0, cy - stud_pitch),
        ("neg_x", -stud_pitch, cy),
        ("pos_x", stud_pitch, cy),
    )
    axle_r = _r6(axle_tip_r + clr_xy)
    for suffix, ax_x, ax_y in axle_specs:
        upright_features.append(
            FeatureIntent(
                id=f"top_technic_axle_{suffix}",
                label=f"Top LEGO Technic cross-axle hole ({suffix})",
                kind="mating_slot",
                fit_grade="slip",
                selector=CylinderSelector(
                    origin_mm=(_r6(ax_x), _r6(ax_y), _r6(top_plate_z)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=axle_r,
                    length_mm=_r6(top_depth),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Vertical top Technic axle hole prints cleanly without supports.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="LEGO Technic cross-axle socket requires accurate XY profile.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="prefer",
                        reason="Avoid placing Z-seams inside the cross-axle ribs.",
                    ),
                ),
            )
        )

    for idx, (px, py) in enumerate(top_pin_positions, start=1):
        upright_features.append(
            FeatureIntent(
                id=f"top_technic_pin_{idx}",
                label=f"Top LEGO Technic corner pin hole #{idx}",
                kind="mating_bore",
                fit_grade="slip",
                selector=CylinderSelector(
                    origin_mm=(_r6(px), _r6(py), _r6(top_plate_z)),
                    axis=(0.0, 0.0, 1.0),
                    radius_mm=_r6(pin_cb_r),
                    length_mm=_r6(top_depth),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="45 deg bed-opening counterbore chamfer eliminates OH5 ceilings so zero supports are needed.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="LEGO Technic pin bore and blind retention counterbore require accurate XY sizing.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="prefer",
                        reason="Avoid Z-seam ridges inside the Technic pin bore.",
                    ),
                ),
            )
        )

    for side_label, x0, x1 in (
        ("pos_x", x_in, x_out),
        ("neg_x", -x_out, -x_in),
    ):
        upright_features.append(
            FeatureIntent(
                id=f"dovetail_slot_{side_label}",
                label=f"45 deg horizontal Y-dovetail slot & detent recess ({side_label})",
                kind="mating_slot",
                fit_grade="slip",
                selector=BBoxSelector(
                    min_mm=(_r6(x0), _r6(dovetail_slot_y_end), 0.0),
                    max_mm=(_r6(x1), _r6(rear_y), _r6(dovetail_slot_top_z)),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="45 deg dovetail bevel and 45 deg detent frustum print 100% support-free when Base is flipped.",
                    ),
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="Glue-free clamp interlock and tactile detent rely on exact slip-fit dovetail clearance.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seams on the dovetail sliding walls jam the clamp rails.",
                    ),
                ),
            )
        )

    for y_idx, py in enumerate(pin_hole_ys, start=1):
        for side_label, orig_x, axis_x in (
            ("neg_x", -half, 1.0),
            ("pos_x", half, -1.0),
        ):
            upright_features.append(
                FeatureIntent(
                    id=f"side_technic_pin_{side_label}_{y_idx}",
                    label=f"Horizontal side LEGO Technic pin hole ({side_label} #{y_idx})",
                    kind="mating_bore",
                    fit_grade="slip",
                    selector=CylinderSelector(
                        origin_mm=(_r6(orig_x), _r6(py), _r6(pin_hole_z)),
                        axis=(axis_x, 0.0, 0.0),
                        radius_mm=_r6(pin_cb_r),
                        length_mm=_r6(stud_pitch),
                    ),
                    constraints=(
                        FeatureConstraint(
                            rule="no_supports",
                            strength="must",
                            reason="Standard Ø 4.8 mm horizontal LEGO pin bores print cleanly support-free under inner_outer wall order.",
                        ),
                        FeatureConstraint(
                            rule="precise_wall",
                            strength="prefer",
                            reason="Preserve crisp horizontal Technic pin bore and entry counterbore.",
                        ),
                    ),
                )
            )

    upright_features.append(
        FeatureIntent(
            id="base_front_m2_screw_bore",
            label="Front M2 servo-tab blind screw pilot bore",
            kind="screw_hole",
            fit_grade=bottom_screw_fit_grade,
            selector=CylinderSelector(
                origin_mm=(0.0, _r6(bottom_screw_y), 0.0),
                axis=(0.0, 0.0, 1.0),
                radius_mm=_r6(bottom_screw_outer_r),
                length_mm=_r6(bottom_screw_depth),
            ),
            constraints=(
                FeatureConstraint(
                    rule="no_supports",
                    strength="must",
                    reason="Blind front M2 pilot bore opens upward when Base is flipped onto its top LEGO face.",
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="prefer",
                    reason="Preserves clean M2 self-tapping thread engagement in the front mounting tab boss.",
                ),
            ),
        )
    )

    upright_bed_face = PlaneFaceSelector(
        point_mm=(0.0, _r6(cy), _r6(total_height)),
        normal=(0.0, 0.0, 1.0),
        tolerance_mm=0.1,
    )

    if print_oriented:
        features = tuple(
            flip_x_180_translate_z_feature(feat, total_height)
            for feat in upright_features
        )
        bed_face = flip_x_180_translate_z_selector(upright_bed_face, total_height)
        orientation = OrientationIntent(
            candidates=(
                OrientationCandidate(
                    up_axis=(0.0, 0.0, 1.0),
                    bed_face=bed_face,
                    strength="must",
                    reason=(
                        "Already flipped onto the flat top LEGO Technic face (Z=0): "
                        "45 deg dovetail slots, detent recesses, <=43.5 deg rear-corner "
                        "bevels, and 45 deg bed-opening pin chamfers print 100% support-free."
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
                        "Flip 180 deg so the flat top LEGO Technic face (Z=total_height) "
                        "rests on the build plate: 45 deg dovetail slots, detent recesses, "
                        "<=43.5 deg rear-corner bevels, and 45 deg bed-opening pin chamfers "
                        "print 100% support-free."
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
            name=part_name,
            title=title,
            summary=summary,
            tags=tags,
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=1,
        ),
        tolerances=servo_tolerance_contract(
            profile,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=False,
        ),
        environment=servo_environment(load_type="sustained_clamp"),
        material=servo_petg_material(
            role_note="2-piece dovetail housing sustaining spring preload and steering reaction torque"
        ),
        orientation=orientation,
        structural=StructuralIntent(
            safety_factor=2.5,
            min_wall_loops=4,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=30.0,
            preferred_infill_patterns=("gyroid", "cubic"),
            load_cases=(
                LoadCase(
                    label="spring_ceiling_preload",
                    kind="compression",
                    axis=load_z_axis,
                    duty="sustained_clamp",
                    reason="1.00 mm top spring-pocket ceiling reacts continuous compression-spring preload.",
                    rule_ref="structural-integrity:ST1",
                ),
                LoadCase(
                    label="dovetail_clamp_retention",
                    kind="clamp_preload",
                    axis=load_z_axis,
                    duty="sustained_clamp",
                    reason="Horizontal 45 deg Y-dovetail slots retain the rear clamp arm against spring thrust.",
                    rule_ref="structural-integrity:ST1",
                ),
                LoadCase(
                    label="servo_reaction_torque",
                    kind="torsion",
                    axis=load_z_axis,
                    duty="impact",
                    reason="Transfers servo reaction torque into the 12-hole LEGO Technic frame.",
                    rule_ref="structural-integrity:ST1",
                ),
            ),
        ),
        features=features,
        slicing_hints=petg_slicing_hints(
            layer_height_mm=MOUNT_LAYER_HEIGHT_RANGE,
            support_reason=(
                "100% support-free when flipped onto the flat top LEGO Technic face: "
                "45 deg bed-opening pin chamfers, 45 deg dovetail slots/detents, "
                "and <=43.5 deg rear-corner bevels (round horizontal side pin holes "
                "print cleanly under inner_outer wall order)."
            ),
            cooling_note=PETG_MOUNT_COOLING_NOTE,
        ),
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn=model_fqn,
        ),
        extensions=(petg_slicing_extension(cooling_note=PETG_MOUNT_COOLING_NOTE),),
    )


def build_mount_clamp_intent(
    *,
    part_name: str,
    title: str,
    summary: str,
    tags: tuple[str, ...],
    model_fqn: str,
    profile: ToleranceProfile,
    bbox_mm: BBox3D,
    clamp_height: float,
    dovetail_x_in: float,
    dovetail_x_wide: float,
    detent_bump_depth: float,
    dovetail_rail_y_end: float,
    front_mating_y: float,
    dovetail_rail_height: float,
    dovetail_b1_chamfer: float,
    rear_screw_y: float,
    rear_screw_outer_r: float,
    rear_screw_fit_grade: Literal["free", "slip", "press", "nominal"] = "nominal",
) -> ManufacturingIntent:
    """Build ``ManufacturingIntent`` for a 2-piece LEGO Technic servo mount clamp."""
    x_in = dovetail_x_in
    x_out = dovetail_x_wide + detent_bump_depth

    features: list[FeatureIntent] = []
    for side_label, x0, x1 in (
        ("pos_x", x_in, x_out),
        ("neg_x", -x_out, -x_in),
    ):
        features.append(
            FeatureIntent(
                id=f"clamp_dovetail_rail_{side_label}",
                label=f"45 deg horizontal dovetail rail & tactile detent bump ({side_label})",
                kind="mating_shaft",
                fit_grade="slip",
                selector=BBoxSelector(
                    min_mm=(_r6(x0), _r6(dovetail_rail_y_end), 0.0),
                    max_mm=(_r6(x1), _r6(front_mating_y), _r6(dovetail_rail_height)),
                ),
                constraints=(
                    FeatureConstraint(
                        rule="precise_wall",
                        strength="must",
                        reason="45 deg dovetail rails and 0.20 mm detent bumps require accurate XY profiles for glue-free snap engagement.",
                    ),
                    FeatureConstraint(
                        rule="no_seam",
                        strength="must",
                        reason="Z-seams on the dovetail rail flanks or detent bumps cause binding in the Base slots.",
                    ),
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="45 deg dovetail bevels, tip lead-ins, and detent ramps are 100% support-free.",
                    ),
                ),
            )
        )

    features.append(
        FeatureIntent(
            id="clamp_rear_m2_screw_bore",
            label="Rear M2 servo-tab screw bore",
            kind="screw_hole",
            fit_grade=rear_screw_fit_grade,
            selector=CylinderSelector(
                origin_mm=(0.0, _r6(rear_screw_y), 0.0),
                axis=(0.0, 0.0, 1.0),
                radius_mm=_r6(rear_screw_outer_r),
                length_mm=_r6(clamp_height),
            ),
            constraints=(
                FeatureConstraint(
                    rule="no_supports",
                    strength="must",
                    reason="Vertical rear M2 screw bore (and optional 45 deg countersink) prints cleanly without supports.",
                ),
                FeatureConstraint(
                    rule="precise_wall",
                    strength="prefer",
                    reason="Preserves clean M2 self-tapping thread bite in the rear mounting tab boss.",
                ),
            ),
        )
    )

    return ManufacturingIntent(
        part=PartIdentity(
            name=part_name,
            title=title,
            summary=summary,
            tags=tags,
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=1,
        ),
        tolerances=servo_tolerance_contract(
            profile,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=(dovetail_b1_chamfer > 0.0),
        ),
        environment=servo_environment(load_type="sustained_clamp"),
        material=servo_petg_material(
            role_note="glue-free locking dovetail clamp with compliant snap-detent bumps"
        ),
        orientation=OrientationIntent(
            candidates=(
                OrientationCandidate(
                    up_axis=(0.0, 0.0, 1.0),
                    bed_face=PlaneFaceSelector(
                        point_mm=(0.0, _r6(rear_screw_y), 0.0),
                        normal=(0.0, 0.0, -1.0),
                        tolerance_mm=0.1,
                    ),
                    strength="must",
                    reason=(
                        "Flat bottom face on Z=0 keeps 45 deg dovetail rails, "
                        "45 deg tip chamfers, and detent bumps 100% support-free "
                        "with XY-continuous filament lines along the clamp arms."
                    ),
                    rule_ref="dfam-fdm:O1,S2",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="skirt",
        ),
        structural=StructuralIntent(
            safety_factor=2.5,
            min_wall_loops=4,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=30.0,
            preferred_infill_patterns=("gyroid", "cubic"),
            load_cases=(
                LoadCase(
                    label="dovetail_vertical_retention",
                    kind="clamp_preload",
                    axis=(0.0, 0.0, 1.0),
                    duty="sustained_clamp",
                    reason="Locks rear servo mounting tab against vertical spring-preload thrust.",
                    rule_ref="structural-integrity:ST1",
                ),
                LoadCase(
                    label="detent_snap_engagement",
                    kind="snap_flex",
                    axis=(1.0, 0.0, 0.0),
                    duty="cyclic",
                    reason="Clamp arms flex elastically in XY as tactile detent bumps click into Base recesses.",
                    rule_ref="dfam-fdm:S2",
                ),
            ),
        ),
        features=tuple(features),
        slicing_hints=petg_slicing_hints(
            layer_height_mm=MOUNT_LAYER_HEIGHT_RANGE,
            support_reason=(
                "100% support-free flat on Z=0: 45 deg dovetail rails, 45 deg tip "
                "lead-ins, 45 deg detent ramps, and vertical rear M2 screw bore."
            ),
            cooling_note=PETG_MOUNT_COOLING_NOTE,
        ),
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn=model_fqn,
        ),
        extensions=(petg_slicing_extension(cooling_note=PETG_MOUNT_COOLING_NOTE),),
    )


def build_mount_assembly_intent(
    *,
    part_name: str,
    title: str,
    summary: str,
    tags: tuple[str, ...],
    model_fqn: str,
    profile: ToleranceProfile,
    bodies: tuple[BodySpec, ...],
    bbox_mm: BBox3D,
    base_intent: ManufacturingIntent,
    clamp_intent: ManufacturingIntent,
    clamp_offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    print_oriented: bool = False,
) -> ManufacturingIntent:
    """Compose Base + Clamp intents for a 2-piece servo mount assembly."""
    base_feats_raw = (
        translate_feature(feat, (0.0, 0.0, 0.0), id_prefix="base")
        for feat in base_intent.features
    )
    if print_oriented:
        base_feats = tuple(base_feats_raw)
    else:
        # In the unsplit upright assembly pose, Base is NOT yet flipped onto its
        # top LEGO face, so strip Base's support-free-when-flipped `no_supports`
        # constraints to avoid contradicting the upright geometry's overhangs.
        base_feats = tuple(
            replace(
                feat,
                constraints=tuple(
                    c for c in feat.constraints if c.rule != "no_supports"
                ),
            )
            for feat in base_feats_raw
        )
    clamp_feats = tuple(
        translate_feature(feat, clamp_offset, id_prefix="clamp")
        for feat in clamp_intent.features
    )

    base_loads = (
        base_intent.structural.load_cases if base_intent.structural is not None else ()
    )
    clamp_loads = (
        clamp_intent.structural.load_cases if clamp_intent.structural is not None else ()
    )
    seen_labels: set[str] = set()
    merged_loads: list[LoadCase] = []
    for lc in (*base_loads, *clamp_loads):
        if lc.label not in seen_labels:
            seen_labels.add(lc.label)
            merged_loads.append(lc)

    # Propagate modeled elephant-foot relief conservatively: if ANY body models
    # bottom-edge B1 chamfers (Clamp's 0.20 mm dovetail rail chamfer), the
    # assembly must force slicer compensation to 0 to prevent double erosion.
    elephant_foot_modeled = (
        base_intent.tolerances.elephant_foot_relief_modeled
        or clamp_intent.tolerances.elephant_foot_relief_modeled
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
                        "Bed-ready print plate: Base rests inverted on its flat top "
                        "LEGO Technic face (Z=0) and Clamp rests flat on Z=0."
                    ),
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="skirt",
        )
        slicing_hints = petg_slicing_hints(
            layer_height_mm=MOUNT_LAYER_HEIGHT_RANGE,
            support_reason=(
                "100% support-free when Base is printed inverted on its top LEGO "
                "face and Clamp is printed flat on Z=0."
            ),
            cooling_note=PETG_MOUNT_COOLING_NOTE,
            include_supports=True,
        )
    else:
        orientation = OrientationIntent(
            candidates=(
                OrientationCandidate(
                    up_axis=(0.0, 0.0, 1.0),
                    strength="avoid",
                    reason=(
                        "Assembled upright reference pose cannot be printed "
                        "support-free as a rigid unit (Base has internal ceilings "
                        "upright and Clamp overhangs if flipped whole); split into "
                        "separate bodies (flip Base 180 deg onto its flat top LEGO "
                        "face, keep Clamp flat on Z=0) or export print_plate() / "
                        "shaft_with_saver.build_print_plate()."
                    ),
                    rule_ref="dfam-fdm:O1,O3",
                ),
            ),
            allow_auto_reorient=True,
            adhesion_hint="skirt",
        )
        slicing_hints = petg_slicing_hints(
            layer_height_mm=MOUNT_LAYER_HEIGHT_RANGE,
            support_reason=None,
            cooling_note=(
                f"{PETG_MOUNT_COOLING_NOTE} Split Base (flip 180 deg onto top LEGO "
                "face) and Clamp (flat on Z=0) before slicing for support-free printing."
            ),
            include_supports=False,
        )

    return ManufacturingIntent(
        part=PartIdentity(
            name=part_name,
            title=title,
            summary=summary,
            tags=tags,
            bodies=bodies,
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=bbox_mm[0],
            bbox_max_mm=bbox_mm[1],
            body_count=max(1, len(bodies)),
        ),
        tolerances=servo_tolerance_contract(
            profile,
            layer_height_mm=0.20,
            elephant_foot_relief_modeled=elephant_foot_modeled,
        ),
        environment=servo_environment(load_type="sustained_clamp"),
        material=servo_petg_material(
            role_note="2-piece interlocking LEGO Technic servo mount base and clamp"
        ),
        orientation=orientation,
        structural=StructuralIntent(
            safety_factor=2.5,
            min_wall_loops=4,
            min_top_bottom_thickness_mm=1.0,
            min_infill_pct=30.0,
            preferred_infill_patterns=("gyroid", "cubic"),
            load_cases=tuple(merged_loads),
        ),
        features=base_feats + clamp_feats,
        slicing_hints=slicing_hints,
        provenance=Provenance(
            generator="vibe-cading",
            model_fqn=model_fqn,
        ),
        extensions=(petg_slicing_extension(cooling_note=PETG_MOUNT_COOLING_NOTE),),
    )
