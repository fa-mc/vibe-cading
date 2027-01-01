# SPDX-License-Identifier: Apache-2.0

"""Regression tests for servo-saver & servo-mount ManufacturingIntent + print plate.

Verifies:
1. ``ManufacturingIntentProtocol`` and ``get_manufacturing_intent()`` conformance
   across all 9 servo classes (``ShaftCrown`` for ``SG90``/``SPMSA370``/``INJS2065``,
   ``ShaftBody``, ``SpringSeatWasher`` across heights, ``ServoMountBase`` /
   ``Clamp`` / ``Assembly``, and ``Injs2065ServoMountBase`` / ``Clamp`` /
   ``Assembly``), JSON round-trip validity, and PETG / ``x-petg-slicing`` hints.
2. Fine-layer (``0.10 mm`` target, ``0.12 mm`` max), 100% infill / 4-wall
   structural floors, explicit ``fine_layers=0.10`` (``strength="must"``)
   feature constraints, and dynamic selector bounds (e.g. ``SG90`` vs
   ``INJS2065`` cam Z ranges and washer heights ``1.4`` / ``2.0`` / ``2.6``).
3. Dual-frame support on ``ServoMountBase`` / ``Injs2065ServoMountBase`` and
   their assemblies (``print_oriented=False`` upright with flip-onto-bed
   ``up_axis=(0, 0, -1)`` vs ``print_oriented=True`` matching ``print_solid()`` /
   ``print_plate()`` with ``up_axis=(0, 0, 1)``, ``allow_auto_reorient=False``).
4. End-to-end ``export.py`` CLI and ``Assembly.export_3mf()`` round-trip
   preserving embedded ``Metadata/manufacturing_intent.json`` and
   ``fine_layers == 0.10`` via ``extract_intent_from_3mf()``.
5. Shared ``build_print_plate()`` layout & intent composition across ``SG90``,
   ``SPMSA370``, and ``INJS2065``: flat on ``Z = 0``, strictly zero XY & 3D
   body overlap, per-body ``BodySelector`` ``ReinforcedRegion``s,
   ``x-plate-plan`` Plate 1 / Plate 2 split, and translated spatial selectors
   lying strictly within each placed body's bounding box.
"""

from __future__ import annotations

import pytest

from tests._geom_probe import SolidProbe
from vibe_cading.design.intent import (
    BBoxSelector,
    BodySelector,
    CylinderSelector,
    ManufacturingIntent,
    extract_intent_from_3mf,
    manufacturing_intent_json_schema,
    slugify_part_name,
)
from vibe_cading.design.protocol import (
    ManufacturingIntentProtocol,
    get_manufacturing_intent,
)
from vibe_cading.geometry import Assembly
from vibe_cading.lego_adapters.servos._intent_helpers import selector_bbox_mm
from vibe_cading.lego_adapters.servos.injs2065 import (
    Injs2065ServoMountAssembly,
    Injs2065ServoMountBase,
    Injs2065ServoMountClamp,
)
from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
    ServoMountAssembly,
    ServoMountBase,
    ServoMountClamp,
)
from vibe_cading.lego_adapters.servos.shaft_body import ShaftBody
from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown
from vibe_cading.lego_adapters.servos.shaft_with_saver import build_print_plate
from vibe_cading.lego_adapters.servos.spring_seat_washer import SpringSeatWasher
from vibe_cading.tools import export as export_tool


def _assert_bbox_inside(
    inner: tuple[tuple[float, float, float], tuple[float, float, float]],
    outer_bb,
    *,
    tol: float = 1e-3,
    label: str = "",
) -> None:
    (ix0, iy0, iz0), (ix1, iy1, iz1) = inner
    assert ix0 >= outer_bb.xmin - tol, f"{label}: xmin {ix0} < {outer_bb.xmin}"
    assert iy0 >= outer_bb.ymin - tol, f"{label}: ymin {iy0} < {outer_bb.ymin}"
    assert iz0 >= outer_bb.zmin - tol, f"{label}: zmin {iz0} < {outer_bb.zmin}"
    assert ix1 <= outer_bb.xmax + tol, f"{label}: xmax {ix1} > {outer_bb.xmax}"
    assert iy1 <= outer_bb.ymax + tol, f"{label}: ymax {iy1} > {outer_bb.ymax}"
    assert iz1 <= outer_bb.zmax + tol, f"{label}: zmax {iz1} > {outer_bb.zmax}"


def _feature_by_id(intent: ManufacturingIntent, feat_id: str):
    matches = [f for f in intent.features if f.id == feat_id]
    assert len(matches) == 1, f"Expected unique feature {feat_id!r}, got {[f.id for f in intent.features]}"
    return matches[0]


def _constraints_by_rule(feature, rule: str):
    return [c for c in feature.constraints if c.rule == rule]


def _assert_petg_slicing_contract(
    intent: ManufacturingIntent,
    *,
    expect_no_supports: bool = True,
) -> None:
    assert intent.environment is not None
    assert intent.material is not None
    assert intent.material.recommended[0].family == "PETG"
    assert any(e.family == "PLA" for e in intent.material.excluded)
    assert intent.material.printer_gates is not None
    assert intent.material.printer_gates.drying_recommended is True

    hints = intent.slicing_hints
    assert hints is not None
    assert hints.seam_policy == "aligned"
    assert hints.scarf_seam == "forbid"
    assert hints.wall_generator == "arachne"
    assert hints.wall_order == "inner_outer"
    assert hints.avoid_crossing_walls is True
    assert hints.cooling_note and "65%" in hints.cooling_note
    if expect_no_supports:
        assert hints.supports is not None and hints.supports.policy == "none"
    else:
        assert hints.supports is None

    ext = intent.extensions_dict()
    assert "x-petg-slicing" in ext
    petg_ext = ext["x-petg-slicing"]
    assert petg_ext["scarf_seam"] == "forbid"
    assert petg_ext["wall_generator"] == "arachne"
    assert petg_ext["wall_order"] == "inner_outer"
    assert petg_ext["avoid_crossing_walls"] is True
    assert petg_ext["cooling_note"]

    # Full JSON round-trip check
    reparsed = ManufacturingIntent.from_json(intent.to_json())
    assert reparsed.to_dict() == intent.to_dict()

    # Validate against Draft 2020-12 JSON Schema when jsonschema is available.
    try:
        import jsonschema  # type: ignore[import-untyped]
    except ImportError:
        pass
    else:
        jsonschema.validate(
            instance=intent.to_dict(),
            schema=manufacturing_intent_json_schema(),
        )


# ── 1. Protocol conformance across all 9 servo classes ───────────────────────


@pytest.mark.parametrize(
    "factory",
    [
        lambda: ShaftCrown(servo_profile="SG90", profile="petg"),
        lambda: ShaftCrown(servo_profile="SPMSA370", profile="petg"),
        lambda: ShaftCrown(servo_profile="INJS2065", profile="petg"),
        lambda: ShaftBody(profile="petg"),
        lambda: SpringSeatWasher(height=1.4, profile="petg"),
        lambda: SpringSeatWasher(height=2.0, profile="petg"),
        lambda: SpringSeatWasher(height=2.6, profile="petg"),
        lambda: ServoMountBase(profile="petg"),
        lambda: ServoMountClamp(profile="petg"),
        lambda: ServoMountAssembly(profile="petg"),
        lambda: Injs2065ServoMountBase(profile="petg"),
        lambda: Injs2065ServoMountClamp(profile="petg"),
        lambda: Injs2065ServoMountAssembly(profile="petg"),
    ],
)
def test_all_servo_classes_satisfy_manufacturing_intent_protocol(factory):
    """Every servo saver and servo mount class implements ManufacturingIntentProtocol."""
    obj = factory()
    assert isinstance(obj, ManufacturingIntentProtocol)
    intent = get_manufacturing_intent(obj)
    assert isinstance(intent, ManufacturingIntent)
    assert intent.tolerances.baked_in is True
    assert intent.tolerances.profile_name == "petg"
    assert intent.tolerances.applied is True
    assert intent.tolerances.xy_compensation_policy == "preserve_zero"
    is_upright_mount_asm = isinstance(
        obj, (ServoMountAssembly, Injs2065ServoMountAssembly)
    )
    _assert_petg_slicing_contract(intent, expect_no_supports=not is_upright_mount_asm)

    # Every spatial feature selector must stay inside the object's .solid bbox.
    bb = obj.solid.bounding_box()
    for feat in intent.features:
        sbb = selector_bbox_mm(feat.selector)
        if sbb is not None:
            _assert_bbox_inside(sbb, bb, label=f"{type(obj).__name__}.{feat.id}")


# ── 2. Fine-layer servo saver parts & dynamic selector bounds ────────────────


@pytest.mark.parametrize(
    ("servo_profile", "expected_cam_z", "expected_spline_r", "expected_socket_depth", "expected_pilot_z"),
    [
        ("SG90", (1.80, 3.20), 2.30, 2.60, (1.80, 4.20)),
        ("SPMSA370", (1.80, 3.20), 2.25, 2.60, (1.80, 4.20)),
        ("INJS2065", (5.40, 6.80), 3.15, 3.20, (5.40, 7.40)),
    ],
)
def test_shaft_crown_intent_dynamic_bounds_and_fine_layers(
    servo_profile: str,
    expected_cam_z: tuple[float, float],
    expected_spline_r: float,
    expected_socket_depth: float,
    expected_pilot_z: tuple[float, float],
):
    """ShaftCrown declares 0.10 mm fine layers and dynamically tracks servo_profile bounds."""
    crown = ShaftCrown(servo_profile=servo_profile, profile="petg")
    intent = crown.manufacturing_intent()

    assert intent.slicing_hints is not None
    assert intent.slicing_hints.layer_height_mm is not None
    assert intent.slicing_hints.layer_height_mm.min_mm == pytest.approx(0.10)
    assert intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.10)
    assert intent.slicing_hints.layer_height_mm.max_mm == pytest.approx(0.12)

    assert intent.structural is not None
    assert intent.structural.min_wall_loops == 4
    assert intent.structural.min_infill_pct == pytest.approx(100.0)
    assert len(intent.structural.load_cases) >= 2

    assert intent.orientation is not None
    assert intent.orientation.allow_auto_reorient is False
    assert intent.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert intent.tolerances.elephant_foot_relief_modeled is True

    # Negative check: bed_chamfer=0.0 toggles elephant_foot_relief_modeled off.
    crown_no_ch = ShaftCrown(servo_profile=servo_profile, bed_chamfer=0.0, profile="petg")
    assert crown_no_ch.manufacturing_intent().tolerances.elephant_foot_relief_modeled is False

    # Custom servo_profile=None with explicit spline_bore_r falls back cleanly.
    custom_crown = ShaftCrown(
        servo_profile=None, spline_bore_r=2.50, disc_height=2.20, profile="petg"
    )
    custom_intent = custom_crown.manufacturing_intent()
    assert custom_intent.part.name == "shaft_crown"
    assert _feature_by_id(custom_intent, "crown_servo_spline_bore").selector.radius_mm == pytest.approx(2.50)
    assert _feature_by_id(custom_intent, "crown_3lobe_cam_ramps").selector.min_mm[2] == pytest.approx(2.20)
    assert _feature_by_id(custom_intent, "crown_3lobe_cam_ramps").selector.max_mm[2] == pytest.approx(3.60)

    # Degenerate spline_socket_depth=0.0 omits spline selector cleanly instead of raising.
    zero_sock = ShaftCrown(servo_profile=servo_profile, spline_socket_depth=0.0, profile="petg")
    zero_sock_intent = zero_sock.manufacturing_intent()
    assert all(f.id != "crown_servo_spline_bore" for f in zero_sock_intent.features)
    assert _feature_by_id(zero_sock_intent, "crown_3lobe_cam_ramps") is not None

    # 1. Spline bore selector + constraints
    spline = _feature_by_id(intent, "crown_servo_spline_bore")
    assert isinstance(spline.selector, CylinderSelector)
    assert spline.selector.radius_mm == pytest.approx(expected_spline_r)
    assert spline.selector.length_mm == pytest.approx(expected_socket_depth)
    if servo_profile == "INJS2065":
        assert spline.fit_grade == "slip"
        assert "25T fluted" in spline.label
        screw_feat = _feature_by_id(intent, "crown_retaining_screw_bore")
        assert screw_feat.kind == "screw_hole"
        assert "countersink" in screw_feat.label.lower()
        assert screw_feat.selector.radius_mm == pytest.approx(2.65)
    else:
        assert spline.fit_grade == "press"
        screw_feat = _feature_by_id(intent, "crown_retaining_screw_bore")
        assert screw_feat.kind == "screw_hole"
        assert screw_feat.selector.radius_mm == pytest.approx(1.50)
    assert _constraints_by_rule(spline, "precise_wall")[0].strength == "must"
    assert _constraints_by_rule(spline, "no_seam")[0].strength == "must"
    assert _constraints_by_rule(spline, "solid_region")[0].strength == "must"

    # 2. 3-lobe cam ramps selector + fine_layers=0.10 must
    cam = _feature_by_id(intent, "crown_3lobe_cam_ramps")
    assert isinstance(cam.selector, BBoxSelector)
    assert cam.selector.min_mm[2] == pytest.approx(expected_cam_z[0])
    assert cam.selector.max_mm[2] == pytest.approx(expected_cam_z[1])
    fine = _constraints_by_rule(cam, "fine_layers")[0]
    assert fine.value == pytest.approx(0.10)
    assert fine.strength == "must"
    assert _constraints_by_rule(cam, "no_seam")[0].strength == "must"
    assert _constraints_by_rule(cam, "slow_speed")[0].strength == "prefer"

    # 3. Centering pilot selector + constraints
    pilot = _feature_by_id(intent, "crown_centering_pilot")
    assert isinstance(pilot.selector, CylinderSelector)
    assert pilot.selector.origin_mm[2] == pytest.approx(expected_pilot_z[0])
    assert pilot.selector.origin_mm[2] + pilot.selector.length_mm == pytest.approx(expected_pilot_z[1])
    assert _constraints_by_rule(pilot, "fine_layers")[0].value == pytest.approx(0.10)
    assert _constraints_by_rule(pilot, "fine_layers")[0].strength == "prefer"
    assert _constraints_by_rule(pilot, "no_seam")[0].strength == "must"
    assert _constraints_by_rule(pilot, "precise_wall")[0].strength == "prefer"


def test_shaft_body_intent_print_frame_and_dynamic_params():
    """ShaftBody declares 0.10 mm fine layers on 44 deg flare & cam valleys in print frame."""
    body = ShaftBody(profile="petg")
    intent = body.manufacturing_intent()

    assert intent.slicing_hints is not None
    assert intent.slicing_hints.layer_height_mm is not None
    assert intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.10)
    assert intent.slicing_hints.layer_height_mm.max_mm == pytest.approx(0.12)
    assert intent.structural is not None
    assert intent.structural.min_wall_loops == 4
    assert intent.structural.min_infill_pct == pytest.approx(100.0)
    assert intent.orientation is not None
    assert intent.orientation.allow_auto_reorient is False
    assert intent.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert intent.tolerances.elephant_foot_relief_modeled is True

    axle = _feature_by_id(intent, "shaft_body_cross_axle_socket")
    assert isinstance(axle.selector, CylinderSelector)
    assert axle.selector.origin_mm[2] == pytest.approx(0.0)
    assert axle.selector.length_mm == pytest.approx(body.total_height - body.cone_top_z)
    assert _constraints_by_rule(axle, "precise_wall")[0].strength == "must"
    assert _constraints_by_rule(axle, "no_seam")[0].strength == "must"

    flare = _feature_by_id(intent, "shaft_body_44deg_flare")
    assert isinstance(flare.selector, BBoxSelector)
    assert flare.selector.min_mm[2] == pytest.approx(7.0)
    assert flare.selector.max_mm[2] == pytest.approx(8.4)
    assert _constraints_by_rule(flare, "fine_layers")[0].value == pytest.approx(0.10)
    assert _constraints_by_rule(flare, "fine_layers")[0].strength == "must"
    assert _constraints_by_rule(flare, "no_seam")[0].strength == "prefer"

    valleys = _feature_by_id(intent, "shaft_body_3lobe_cam_valleys")
    assert isinstance(valleys.selector, BBoxSelector)
    assert valleys.selector.min_mm[2] == pytest.approx(9.2)
    assert valleys.selector.max_mm[2] == pytest.approx(10.6)
    assert _constraints_by_rule(valleys, "fine_layers")[0].value == pytest.approx(0.10)
    assert _constraints_by_rule(valleys, "fine_layers")[0].strength == "must"
    assert _constraints_by_rule(valleys, "no_seam")[0].strength == "must"
    assert _constraints_by_rule(valleys, "slow_speed")[0].strength == "prefer"

    # Custom shaft_height shifts flare and cam valley Z bounds dynamically.
    short_body = ShaftBody(shaft_height=5.0, bed_chamfer=0.0, profile="petg")
    short_intent = short_body.manufacturing_intent()
    assert short_intent.tolerances.elephant_foot_relief_modeled is False
    assert _feature_by_id(short_intent, "shaft_body_44deg_flare").selector.min_mm[2] == pytest.approx(5.0)
    assert _feature_by_id(short_intent, "shaft_body_44deg_flare").selector.max_mm[2] == pytest.approx(6.4)
    assert _feature_by_id(short_intent, "shaft_body_3lobe_cam_valleys").selector.min_mm[2] == pytest.approx(7.2)
    assert _feature_by_id(short_intent, "shaft_body_3lobe_cam_valleys").selector.max_mm[2] == pytest.approx(8.6)


@pytest.mark.parametrize("height", [1.4, 2.0, 2.6, 7.1])
def test_spring_seat_washer_intent_dynamic_height_and_fine_layers(height: float):
    """SpringSeatWasher dynamically updates cone Z=[0, height] with 0.10 mm fine layers."""
    washer = SpringSeatWasher(height=height, profile="petg")
    intent = washer.manufacturing_intent()

    assert intent.slicing_hints is not None
    assert intent.slicing_hints.layer_height_mm is not None
    assert intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.10)
    assert intent.slicing_hints.layer_height_mm.max_mm == pytest.approx(0.12)
    assert intent.structural is not None
    assert intent.structural.min_wall_loops == 4
    assert intent.structural.min_infill_pct == pytest.approx(100.0)
    assert intent.orientation is not None
    assert intent.orientation.allow_auto_reorient is False
    assert intent.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert intent.tolerances.elephant_foot_relief_modeled is False

    cone = _feature_by_id(intent, "spring_seat_washer_cone")
    assert isinstance(cone.selector, BBoxSelector)
    assert cone.selector.min_mm[2] == pytest.approx(0.0)
    assert cone.selector.max_mm[2] == pytest.approx(height)
    assert _constraints_by_rule(cone, "solid_region")[0].strength == "must"
    assert _constraints_by_rule(cone, "precise_wall")[0].strength == "must"
    assert _constraints_by_rule(cone, "fine_layers")[0].value == pytest.approx(0.10)
    assert _constraints_by_rule(cone, "fine_layers")[0].strength == "must"
    assert _constraints_by_rule(cone, "no_seam")[0].strength == "prefer"


# ── 3. Mount classes: upright vs print_oriented dual frames ──────────────────


@pytest.mark.parametrize(
    ("base_cls", "clamp_cls", "asm_cls", "expected_h"),
    [
        (ServoMountBase, ServoMountClamp, ServoMountAssembly, 21.2),
        (Injs2065ServoMountBase, Injs2065ServoMountClamp, Injs2065ServoMountAssembly, 23.2),
    ],
)
def test_mount_base_clamp_and_assembly_dual_frame_intents(
    base_cls, clamp_cls, asm_cls, expected_h: float
):
    """Mount bases flip cleanly between upright (.solid) and bed-ready (.print_solid()) frames."""
    base = base_cls(profile="petg")
    clamp = clamp_cls(profile="petg")
    asm = asm_cls(profile="petg")

    # Upright Base (.solid)
    up_intent = base.manufacturing_intent(print_oriented=False)
    assert up_intent.slicing_hints is not None
    assert up_intent.slicing_hints.layer_height_mm is not None
    assert up_intent.slicing_hints.layer_height_mm.min_mm == pytest.approx(0.10)
    assert up_intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.20)
    assert up_intent.slicing_hints.layer_height_mm.max_mm == pytest.approx(0.20)
    assert up_intent.orientation is not None
    assert up_intent.orientation.candidates[0].up_axis == (0.0, 0.0, -1.0)
    assert up_intent.orientation.allow_auto_reorient is True

    up_exit = _feature_by_id(up_intent, "top_shaft_exit_bore")
    assert isinstance(up_exit.selector, CylinderSelector)
    assert up_exit.selector.origin_mm[2] == pytest.approx(base.SPRING_CEILING_Z)
    assert up_exit.selector.origin_mm[2] + up_exit.selector.length_mm == pytest.approx(expected_h)
    up_slot = _feature_by_id(up_intent, "dovetail_slot_pos_x")
    assert isinstance(up_slot.selector, BBoxSelector)
    assert up_slot.selector.min_mm[2] == pytest.approx(0.0)
    assert up_slot.selector.max_mm[2] == pytest.approx(base.dovetail_slot_top_z)
    assert _constraints_by_rule(up_slot, "no_supports")[0].strength == "must"
    assert _constraints_by_rule(up_slot, "precise_wall")[0].strength == "must"
    # Verify all 4 top pin holes and 4 top axle holes declare no_supports=must.
    for idx in range(1, 5):
        pin = _feature_by_id(up_intent, f"top_technic_pin_{idx}")
        assert _constraints_by_rule(pin, "no_supports")[0].strength == "must"
    for suffix in ("pos_y", "neg_y", "neg_x", "pos_x"):
        axle = _feature_by_id(up_intent, f"top_technic_axle_{suffix}")
        assert _constraints_by_rule(axle, "no_supports")[0].strength == "must"
    front_m2 = _feature_by_id(up_intent, "base_front_m2_screw_bore")
    assert isinstance(front_m2.selector, CylinderSelector)
    assert front_m2.selector.origin_mm == pytest.approx((0.0, base.BOTTOM_SCREW_Y, 0.0))
    assert front_m2.selector.length_mm == pytest.approx(base.BOTTOM_SCREW_DEPTH)
    if base_cls is Injs2065ServoMountBase:
        assert front_m2.fit_grade == "free"
        assert front_m2.selector.radius_mm == pytest.approx(base.bottom_screw_r)
    else:
        assert front_m2.fit_grade == "nominal"
    assert _constraints_by_rule(front_m2, "no_supports")[0].strength == "must"

    # Print-oriented Base (.print_solid())
    pr_intent = base.manufacturing_intent(print_oriented=True)
    assert pr_intent.orientation is not None
    assert pr_intent.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert pr_intent.orientation.allow_auto_reorient is False
    pr_bb = base.print_solid().bounding_box()
    for feat in pr_intent.features:
        sbb = selector_bbox_mm(feat.selector)
        if sbb is not None:
            _assert_bbox_inside(sbb, pr_bb, label=f"{base_cls.__name__}(print).{feat.id}")
    pr_exit = _feature_by_id(pr_intent, "top_shaft_exit_bore")
    assert isinstance(pr_exit.selector, CylinderSelector)
    assert pr_exit.selector.origin_mm[2] == pytest.approx(0.0)
    assert pr_exit.selector.origin_mm[1] == pytest.approx(-base.servo_center_y)
    pr_slot = _feature_by_id(pr_intent, "dovetail_slot_pos_x")
    assert isinstance(pr_slot.selector, BBoxSelector)
    assert pr_slot.selector.min_mm[2] == pytest.approx(expected_h - base.dovetail_slot_top_z)
    assert pr_slot.selector.max_mm[2] == pytest.approx(expected_h)
    pr_front_m2 = _feature_by_id(pr_intent, "base_front_m2_screw_bore")
    assert isinstance(pr_front_m2.selector, CylinderSelector)
    assert pr_front_m2.selector.origin_mm[1] == pytest.approx(-base.BOTTOM_SCREW_Y)
    assert pr_front_m2.selector.origin_mm[2] == pytest.approx(expected_h - base.BOTTOM_SCREW_DEPTH)

    # Clamp (.solid, print-ready on Z=0)
    cl_intent = clamp.manufacturing_intent()
    assert cl_intent.orientation is not None
    assert cl_intent.orientation.allow_auto_reorient is False
    assert cl_intent.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert cl_intent.slicing_hints is not None
    assert cl_intent.slicing_hints.layer_height_mm is not None
    assert cl_intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.20)
    rail = _feature_by_id(cl_intent, "clamp_dovetail_rail_pos_x")
    assert _constraints_by_rule(rail, "precise_wall")[0].strength == "must"
    assert _constraints_by_rule(rail, "no_seam")[0].strength == "must"
    screw = _feature_by_id(cl_intent, "clamp_rear_m2_screw_bore")
    if clamp_cls is Injs2065ServoMountClamp:
        assert screw.fit_grade == "free"
        assert screw.selector.radius_mm == pytest.approx(clamp.rear_screw_r)
    else:
        assert screw.fit_grade == "nominal"
    assert _constraints_by_rule(screw, "no_supports")[0].strength == "must"

    # Direct geometric probe: verify bore selectors land on real open bores (void at axis midpoint)
    # in BOTH upright (.solid) and flipped (.print_solid()) frames.
    for solid_obj, intent_obj, bore_ids in (
        (
            base.solid,
            up_intent,
            (
                "top_shaft_exit_bore",
                "top_technic_pin_1",
                "top_technic_axle_pos_y",
                "base_front_m2_screw_bore",
            ),
        ),
        (
            base.print_solid(),
            pr_intent,
            (
                "top_shaft_exit_bore",
                "top_technic_pin_1",
                "top_technic_axle_pos_y",
                "base_front_m2_screw_bore",
            ),
        ),
        (clamp.solid, cl_intent, ("clamp_rear_m2_screw_bore",)),
    ):
        probe = SolidProbe(solid_obj)
        for bid in bore_ids:
            sel = _feature_by_id(intent_obj, bid).selector
            assert isinstance(sel, CylinderSelector)
            ox, oy, oz = sel.origin_mm
            ax, ay, az = sel.axis
            mid = (
                ox + 0.5 * sel.length_mm * ax,
                oy + 0.5 * sel.length_mm * ay,
                oz + 0.5 * sel.length_mm * az,
            )
            assert not probe.contains(mid), f"Bore selector {bid!r} midpoint {mid} landed in solid!"

    # Assembly: upright (reference pose) vs print_plate() (support-free bed pose)
    asm_up = asm.manufacturing_intent(print_oriented=False)
    assert len(asm_up.part.bodies) == 2
    assert len(asm_up.features) == len(up_intent.features) + len(cl_intent.features)
    assert asm_up.tolerances.elephant_foot_relief_modeled is True
    assert asm_up.orientation is not None
    assert asm_up.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert asm_up.orientation.candidates[0].strength == "avoid"
    assert asm_up.orientation.allow_auto_reorient is True
    assert asm_up.slicing_hints is not None and asm_up.slicing_hints.supports is None
    # Upright assembly must not attach no_supports constraints onto unflipped Base features.
    for feat in asm_up.features:
        if feat.id.startswith("base_"):
            assert _constraints_by_rule(feat, "no_supports") == []

    asm_pr = asm.manufacturing_intent(print_oriented=True, plate_gap=6.0)
    assert asm_pr.tolerances.elephant_foot_relief_modeled is True
    assert asm_pr.orientation is not None
    assert asm_pr.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert asm_pr.orientation.candidates[0].strength == "must"
    assert asm_pr.orientation.allow_auto_reorient is False
    assert asm_pr.slicing_hints is not None
    assert asm_pr.slicing_hints.supports is not None
    assert asm_pr.slicing_hints.supports.policy == "none"
    plate_sols = asm.print_plate(gap=6.0).solids()
    assert len(plate_sols) == 2
    base_plate_bb, clamp_plate_bb = plate_sols[0].bounding_box(), plate_sols[1].bounding_box()
    for feat in asm_pr.features:
        sbb = selector_bbox_mm(feat.selector)
        assert sbb is not None
        if feat.id.startswith("base_"):
            _assert_bbox_inside(sbb, base_plate_bb, label=feat.id)
        else:
            assert feat.id.startswith("clamp_")
            _assert_bbox_inside(sbb, clamp_plate_bb, label=feat.id)
    # Flipped Base features retain no_supports=must on the print plate.
    assert _constraints_by_rule(
        _feature_by_id(asm_pr, "base_dovetail_slot_pos_x"), "no_supports"
    )[0].strength == "must"

    with pytest.raises(ValueError, match="plate_gap"):
        asm.manufacturing_intent(print_oriented=True, plate_gap=0.0)


# ── 4. export.py CLI round-trip into .3mf ────────────────────────────────────


def test_export_cli_3mf_roundtrip_preserves_servo_intent(tmp_path):
    """export.py --format 3mf --embed-step preserves 0.10 mm fine_layers & mount flip intent."""
    crown_out = tmp_path / "injs2065_crown.3mf"
    rc = export_tool.main(
        [
            "vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown",
            "--params",
            "servo_profile=INJS2065",
            "--profile",
            "petg",
            "--format",
            "3mf",
            "--embed-step",
            "--out",
            str(crown_out),
        ]
    )
    assert rc == 0 and crown_out.exists()
    extracted = extract_intent_from_3mf(crown_out)
    assert extracted is not None
    assert extracted.slicing_hints is not None
    assert extracted.slicing_hints.layer_height_mm is not None
    assert extracted.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.10)
    assert extracted.slicing_hints.layer_height_mm.max_mm == pytest.approx(0.12)
    assert extracted.structural is not None
    assert extracted.structural.min_infill_pct == pytest.approx(100.0)
    assert extracted.tolerances.profile_name == "petg"
    assert extracted.tolerances.applied is True
    assert extracted.geometry_ref is not None
    assert extracted.geometry_ref.source_sha256 is not None
    assert len(extracted.geometry_ref.source_sha256) == 64

    cam = _feature_by_id(extracted, "crown_3lobe_cam_ramps")
    assert isinstance(cam.selector, BBoxSelector)
    assert cam.selector.min_mm[2] == pytest.approx(5.40)
    assert cam.selector.max_mm[2] == pytest.approx(6.80)
    fine = _constraints_by_rule(cam, "fine_layers")[0]
    assert fine.value == pytest.approx(0.10)
    assert fine.strength == "must"

    # Also verify ShaftBody and ServoMountBase round-trip via export.py.
    body_out = tmp_path / "shaft_body.3mf"
    assert (
        export_tool.main(
            [
                "vibe_cading.lego_adapters.servos.shaft_body.ShaftBody",
                "--profile",
                "petg",
                "--format",
                "3mf",
                "--out",
                str(body_out),
            ]
        )
        == 0
    )
    body_intent = extract_intent_from_3mf(body_out)
    assert body_intent is not None
    assert body_intent.slicing_hints is not None
    assert body_intent.slicing_hints.layer_height_mm is not None
    assert body_intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.10)

    mount_out = tmp_path / "sg90_mount_base.3mf"
    assert (
        export_tool.main(
            [
                "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountBase",
                "--profile",
                "petg",
                "--format",
                "3mf",
                "--out",
                str(mount_out),
            ]
        )
        == 0
    )
    mount_intent = extract_intent_from_3mf(mount_out)
    assert mount_intent is not None
    assert mount_intent.orientation is not None
    assert mount_intent.orientation.candidates[0].up_axis == (0.0, 0.0, -1.0)

    # Verify SpringSeatWasher and ServoMountAssembly round-trip via export.py as well.
    washer_out = tmp_path / "washer_2mm.3mf"
    assert (
        export_tool.main(
            [
                "vibe_cading.lego_adapters.servos.spring_seat_washer.SpringSeatWasher",
                "--params",
                "height=2.0",
                "--profile",
                "petg",
                "--format",
                "3mf",
                "--out",
                str(washer_out),
            ]
        )
        == 0
    )
    washer_intent = extract_intent_from_3mf(washer_out)
    assert washer_intent is not None
    assert washer_intent.slicing_hints is not None
    assert washer_intent.slicing_hints.layer_height_mm is not None
    assert washer_intent.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.10)
    w_cone = _feature_by_id(washer_intent, "spring_seat_washer_cone")
    assert isinstance(w_cone.selector, BBoxSelector)
    assert w_cone.selector.max_mm[2] == pytest.approx(2.0)

    asm_out = tmp_path / "injs2065_mount_asm.3mf"
    assert (
        export_tool.main(
            [
                "vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountAssembly",
                "--profile",
                "petg",
                "--format",
                "3mf",
                "--out",
                str(asm_out),
            ]
        )
        == 0
    )
    asm_intent = extract_intent_from_3mf(asm_out)
    assert asm_intent is not None
    assert [b.name for b in asm_intent.part.bodies] == [
        "Injs2065ServoMountBase",
        "Injs2065ServoMountClamp",
    ]


# ── 5. Shared build_print_plate() layout, intent composition & 3MF export ───


@pytest.mark.parametrize("servo_profile", ["SG90", "SPMSA370", "INJS2065"])
def test_build_print_plate_zero_overlap_and_aligned_composed_intent(
    servo_profile: str, tmp_path
):
    """build_print_plate arranges all bodies on Z=0 with zero overlap & aligned selectors."""
    asm, intent = build_print_plate(
        servo_profile=servo_profile,
        profile="petg",
        washer_heights=(1.4, 2.0, 2.6),
        include_lockout=False,
        include_mount=True,
    )
    assert isinstance(asm, Assembly)
    assert isinstance(intent, ManufacturingIntent)
    _assert_petg_slicing_contract(intent)

    expected_mount_names = (
        ["Injs2065ServoMountBase", "Injs2065ServoMountClamp"]
        if servo_profile == "INJS2065"
        else ["ServoMountBase", "ServoMountClamp"]
    )
    expected_fine_names = [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher_1.4mm",
        "SpringSeatWasher_2mm",
        "SpringSeatWasher_2.6mm",
    ]
    part_names = [p.name for p in asm.parts]
    assert part_names == expected_mount_names + expected_fine_names
    assert [b.name for b in intent.part.bodies] == part_names

    # Every body sits flat on Z=0 and has strictly zero XY & 3D overlap with every other body.
    part_bbs = {p.name: p.solid.bounding_box() for p in asm.parts}
    for name, bb in part_bbs.items():
        assert bb.zmin == pytest.approx(0.0, abs=1e-4), f"{name} not on Z=0: {bb.zmin}"

    parts_list = list(asm.parts)
    for i in range(len(parts_list)):
        for j in range(i + 1, len(parts_list)):
            p_i, p_j = parts_list[i], parts_list[j]
            bi, bj = part_bbs[p_i.name], part_bbs[p_j.name]
            separated_xy = (
                bi.xmax + 5.9 < bj.xmin
                or bj.xmax + 5.9 < bi.xmin
                or bi.ymax + 5.9 < bj.ymin
                or bj.ymax + 5.9 < bi.ymin
            )
            assert separated_xy, f"XY overlap between {p_i.name} ({bi}) and {p_j.name} ({bj})"
            assert p_i.solid.intersect(p_j.solid).volume == pytest.approx(0.0, abs=1e-5)

    # ReinforcedRegion on every fine-layer body via BodySelector
    assert intent.structural is not None
    rr_by_body = {
        rr.selector.name: rr
        for rr in intent.structural.reinforced_regions
        if isinstance(rr.selector, BodySelector)
    }
    assert set(rr_by_body.keys()) == set(expected_fine_names)
    for name in expected_fine_names:
        rr = rr_by_body[name]
        assert rr.strength == "must"
        assert rr.requirement.min_wall_loops == 4
        assert rr.requirement.min_infill_pct == pytest.approx(100.0)
        assert rr.requirement.solid is True

    # x-plate-plan splits Plate 1 (mount at 0.20 mm) and Plate 2 (fine saver at 0.10 / 0.12 mm)
    # and propagates modeled elephant-foot relief so slicers force compensation to 0.
    assert intent.tolerances.elephant_foot_relief_modeled is True
    ext = intent.extensions_dict()
    assert "x-plate-plan" in ext
    plates = ext["x-plate-plan"]["plates"]
    assert len(plates) == 2
    assert plates[0]["plate"] == 1
    assert plates[0]["bodies"] == expected_mount_names
    assert plates[0]["layer_height_mm"]["target"] == pytest.approx(0.20)
    assert plates[0]["elephant_foot_relief_modeled"] is True
    assert plates[1]["plate"] == 2
    assert plates[1]["bodies"] == expected_fine_names
    assert plates[1]["layer_height_mm"]["target"] == pytest.approx(0.10)
    assert plates[1]["layer_height_mm"]["fallback_mm"] == pytest.approx(0.12)
    assert plates[1]["elephant_foot_relief_modeled"] is True
    ef_by_body = ext["x-plate-plan"]["elephant_foot_relief_by_body"]
    assert ef_by_body[expected_mount_names[0]] is False
    assert ef_by_body[expected_mount_names[1]] is True
    assert ef_by_body["ShaftCrown"] is True
    assert ef_by_body["ShaftBody"] is True
    assert ef_by_body["SpringSeatWasher_1.4mm"] is False

    # Every feature selector on the plate lies strictly inside its owner body's placed bbox,
    # and every fine body has at least one translated fine_layers=0.10 must feature inside its bbox.
    prefix_to_body = {slugify_part_name(name): name for name in part_names}
    fine_feature_hits: dict[str, int] = {name: 0 for name in expected_fine_names}
    for feat in intent.features:
        owner = None
        for prefix, bname in sorted(prefix_to_body.items(), key=lambda kv: -len(kv[0])):
            if feat.id.startswith(prefix + "_"):
                owner = bname
                break
        assert owner is not None, f"Could not map feature {feat.id!r} to a placed body"
        sbb = selector_bbox_mm(feat.selector)
        assert sbb is not None
        _assert_bbox_inside(sbb, part_bbs[owner], label=f"{owner}:{feat.id}")
        if owner in fine_feature_hits:
            for c in feat.constraints:
                if c.rule == "fine_layers" and c.strength == "must" and c.value == pytest.approx(0.10):
                    fine_feature_hits[owner] += 1

    for name, count in fine_feature_hits.items():
        assert count >= 1, f"Fine body {name!r} missing translated fine_layers=0.10 must feature"

    # Full 3MF export + embedded STEP round-trip for SG90 and INJS2065 plates.
    if servo_profile in ("SG90", "INJS2065"):
        out_3mf = tmp_path / f"plate_{servo_profile.lower()}.3mf"
        asm.export_3mf(out_3mf, embed_step=True, intent=intent)
        roundtrip = extract_intent_from_3mf(out_3mf)
        assert roundtrip is not None
        assert roundtrip.geometry_ref is not None
        assert roundtrip.geometry_ref.source_sha256 is not None
        assert [b.name for b in roundtrip.part.bodies] == part_names
        assert roundtrip.extensions_dict()["x-plate-plan"] == ext["x-plate-plan"]


def test_build_print_plate_options_lockout_saver_only_and_guards():
    """build_print_plate handles include_lockout=True, include_mount=False, and bad args."""
    asm_lock, intent_lock = build_print_plate(
        servo_profile="INJS2065",
        profile="petg",
        washer_heights=(1.4,),
        include_lockout=True,
        include_mount=False,
    )
    names = [p.name for p in asm_lock.parts]
    assert names == [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher_1.4mm",
        "SpringSeatWasher_lockout_7.1mm",
    ]
    assert intent_lock.slicing_hints is not None
    assert intent_lock.slicing_hints.layer_height_mm is not None
    assert intent_lock.slicing_hints.layer_height_mm.target_mm == pytest.approx(0.10)
    assert intent_lock.slicing_hints.layer_height_mm.max_mm == pytest.approx(0.12)
    assert intent_lock.structural is not None
    assert intent_lock.structural.min_infill_pct == pytest.approx(100.0)
    assert intent_lock.tolerances.elephant_foot_relief_modeled is True
    plates = intent_lock.extensions_dict()["x-plate-plan"]["plates"]
    assert len(plates) == 1
    assert plates[0]["bodies"] == names
    # Lockout washer bbox height is 7.1 mm and its translated cone feature reaches Z=7.1.
    lock_bb = asm_lock.parts[-1].solid.bounding_box()
    assert lock_bb.zmax == pytest.approx(7.1, abs=1e-4)
    lock_feat = [f for f in intent_lock.features if "lockout" in f.id][0]
    assert isinstance(lock_feat.selector, BBoxSelector)
    assert lock_feat.selector.max_mm[2] == pytest.approx(7.1)

    # Duplicate washer heights disambiguate body names, BodySelectors, and feature IDs cleanly.
    asm_dup, intent_dup = build_print_plate(
        servo_profile="SG90",
        profile="petg",
        washer_heights=(1.4, 1.4),
        include_mount=False,
    )
    assert [p.name for p in asm_dup.parts] == [
        "ShaftCrown",
        "ShaftBody",
        "SpringSeatWasher_1.4mm",
        "SpringSeatWasher_1.4mm_2",
    ]
    assert len({f.id for f in intent_dup.features}) == len(intent_dup.features)
    assert intent_dup.structural is not None
    assert [
        rr.selector.name
        for rr in intent_dup.structural.reinforced_regions
        if isinstance(rr.selector, BodySelector)
    ] == [p.name for p in asm_dup.parts]

    with pytest.raises(ValueError, match="servo_profile"):
        build_print_plate(servo_profile="injs2065")
    with pytest.raises(ValueError, match="gap"):
        build_print_plate(gap=0.0)
    with pytest.raises(ValueError, match="washer_heights"):
        build_print_plate(washer_heights=(-1.0,))
    with pytest.raises(ValueError, match="lockout_height"):
        build_print_plate(include_lockout=True, lockout_height=0.0)
