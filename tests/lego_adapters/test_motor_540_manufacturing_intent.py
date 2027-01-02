# SPDX-License-Identifier: Apache-2.0

"""ManufacturingIntent v1.0 & 3MF round-trip tests for 540/550 LEGO motor adapters.

Verifies:
1. ``ManufacturingIntentProtocol`` and ``get_manufacturing_intent()`` across all
   7 public classes (``Motor540RearPlate``, ``Motor540FrontNose``,
   ``Motor540MountAssembly``, ``Motor540AxleCoupler``, ``Motor540HexCoupler``,
   ``Mod1HexGear``, and ``Motor540MountKit``), JSON round-trip, Draft 2020-12
   JSON Schema compliance, PETG/ASA material guidance, and ``wall_order="inner_outer"``
   / ``scarf_seam="forbid"`` hints.
2. Every spatial selector stays strictly within its target solid bounding box
   in both upright and print-oriented frames.
3. Housing structural floors (``min_wall_loops=4``, ``min_infill_pct=25.0``) vs
   drivetrain structural floors (``min_wall_loops=6``, ``min_infill_pct=100.0``,
   ``solid=True`` via ``BodySelector`` ``ReinforcedRegion``s on multi-body kits).
4. Dual-frame semantics on ``Motor540FrontNose``, ``Motor540MountAssembly``,
   and ``Motor540MountKit`` (``print_oriented=False`` vs ``print_oriented=True``).
5. End-to-end 3MF export & ``extract_intent_from_3mf()`` round-trip for
   single-part ``Solid.export_3mf()``, multi-body ``Assembly.export_3mf()``,
   and the ``export.py`` CLI.
"""

from __future__ import annotations

import pytest

from vibe_cading.design.intent import (
    BodySelector,
    ManufacturingIntent,
    extract_intent_from_3mf,
    manufacturing_intent_json_schema,
)
from vibe_cading.design.protocol import (
    ManufacturingIntentProtocol,
    get_manufacturing_intent,
)
from vibe_cading.lego_adapters.motors import (
    Mod1HexGear,
    Motor540AxleCoupler,
    Motor540FrontNose,
    Motor540HexCoupler,
    Motor540MountAssembly,
    Motor540MountKit,
    Motor540RearPlate,
    build_print_plate,
)
from vibe_cading.lego_adapters.motors._intent_helpers import selector_bbox_mm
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


def _assert_motor_petg_contract(
    intent: ManufacturingIntent,
    *,
    expect_no_supports: bool,
) -> None:
    assert intent.environment is not None
    assert intent.environment.service_temp_continuous_c == pytest.approx(55.0)
    assert intent.environment.service_temp_peak_c == pytest.approx(75.0)

    assert intent.material is not None
    assert intent.material.recommended[0].family == "PETG"
    assert any(r.family == "ASA" for r in intent.material.recommended)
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
    if expect_no_supports:
        assert hints.supports is not None and hints.supports.policy == "none"
    else:
        assert hints.supports is None

    ext = intent.extensions_dict()
    assert "x-petg-slicing" in ext
    assert ext["x-petg-slicing"]["scarf_seam"] == "forbid"
    assert ext["x-petg-slicing"]["wall_order"] == "inner_outer"

    # JSON round-trip
    reparsed = ManufacturingIntent.from_json(intent.to_json())
    assert reparsed.to_dict() == intent.to_dict()

    # Validate against Draft 2020-12 JSON Schema when jsonschema is installed
    try:
        import jsonschema  # type: ignore[import-untyped]
    except ImportError:
        pass
    else:
        jsonschema.validate(
            instance=intent.to_dict(),
            schema=manufacturing_intent_json_schema(),
        )


# ── 1. Protocol conformance & spatial selector bounds across all 7 classes ───


@pytest.mark.parametrize(
    "factory",
    [
        lambda: Motor540RearPlate(profile="petg"),
        lambda: Motor540FrontNose(profile="petg"),
        lambda: Motor540MountAssembly(profile="petg"),
        lambda: Motor540AxleCoupler(profile="petg"),
        lambda: Motor540HexCoupler(profile="petg"),
        lambda: Mod1HexGear(12, profile="petg"),
        lambda: Mod1HexGear(16, profile="petg"),
        lambda: Motor540MountKit(coupler_type="hex6", profile="petg"),
        lambda: Motor540MountKit(coupler_type="female_axle", profile="petg"),
    ],
)
def test_all_motor_classes_satisfy_manufacturing_intent_protocol(factory):
    """Every motor adapter class satisfies ManufacturingIntentProtocol with in-bounds selectors."""
    obj = factory()
    assert isinstance(obj, ManufacturingIntentProtocol)
    intent = get_manufacturing_intent(obj)
    assert isinstance(intent, ManufacturingIntent)
    assert intent.tolerances.baked_in is True
    assert intent.tolerances.profile_name == "petg"
    assert intent.tolerances.applied is True
    assert intent.tolerances.xy_compensation_policy == "preserve_zero"

    is_upright_ref_asm = isinstance(obj, (Motor540MountAssembly, Motor540MountKit))
    _assert_motor_petg_contract(intent, expect_no_supports=not is_upright_ref_asm)

    bb = obj.solid.bounding_box()
    for feat in intent.features:
        sbb = selector_bbox_mm(feat.selector)
        if sbb is not None:
            _assert_bbox_inside(sbb, bb, label=f"{type(obj).__name__}.{feat.id}")


# ── 2. Structural floors & elephant_foot_relief_modeled truthfulness ─────────


def test_structural_floors_and_elephant_foot_truthfulness():
    """Housing uses 4 walls / 25% infill; couplers & gears use 6 walls / 100% solid."""
    rear = Motor540RearPlate(profile="fdm_standard")
    rear_i = rear.manufacturing_intent()
    assert rear_i.structural is not None
    assert rear_i.structural.min_wall_loops == 4
    assert rear_i.structural.min_infill_pct == pytest.approx(25.0)
    assert rear_i.tolerances.elephant_foot_relief_modeled is True
    assert rear_i.orientation is not None and rear_i.orientation.allow_auto_reorient is False

    # Negative check: bed_chamfer=0.0 turns off elephant_foot_relief_modeled
    rear_no_ch = Motor540RearPlate(profile="fdm_standard", bed_chamfer=0.0)
    assert rear_no_ch.manufacturing_intent().tolerances.elephant_foot_relief_modeled is False

    for obj, expected_ef in (
        (Motor540AxleCoupler(profile="fdm_standard"), True),
        (Motor540HexCoupler(profile="fdm_standard"), True),
        (Mod1HexGear(12, profile="fdm_standard"), False),
        (Mod1HexGear(16, profile="fdm_standard"), False),
    ):
        intent = obj.manufacturing_intent()
        assert intent.structural is not None
        assert intent.structural.min_wall_loops == 6
        assert intent.structural.min_infill_pct == pytest.approx(100.0)
        assert intent.tolerances.elephant_foot_relief_modeled is expected_ef
        assert intent.orientation is not None and intent.orientation.allow_auto_reorient is False
        assert intent.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)

    # Conditional feature omission when grub / end-retainer screws are disabled
    hex_plain = Motor540HexCoupler(profile="fdm_standard", grub_screw=None, end_retainer_screw=None)
    plain_ids = {f.id for f in hex_plain.manufacturing_intent().features}
    assert "radial_grub_screw_tap" not in plain_ids
    assert "end_retainer_tap" not in plain_ids
    assert "stepped_d_shaft_bore" in plain_ids
    assert "hex6_output_shaft" in plain_ids


# ── 3. Dual-frame semantics on FrontNose, MountAssembly & MountKit ───────────


def test_dual_frame_intent_front_nose_mount_assembly_and_kit():
    """Upright vs print_oriented=True intents match geometry frames and BodySelectors."""
    # FrontNose: upright instructs flip up_axis=(0,0,-1); print_oriented locks (0,0,1)
    nose = Motor540FrontNose(profile="petg")
    i_up = nose.manufacturing_intent(print_oriented=False)
    i_pr = nose.manufacturing_intent(print_oriented=True)
    assert i_up.orientation is not None
    assert i_up.orientation.candidates[0].up_axis == (0.0, 0.0, -1.0)
    assert i_up.orientation.allow_auto_reorient is True
    assert i_pr.orientation is not None
    assert i_pr.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
    assert i_pr.orientation.allow_auto_reorient is False

    bb_pr = nose.print_solid().bounding_box()
    for feat in i_pr.features:
        sbb = selector_bbox_mm(feat.selector)
        if sbb is not None:
            _assert_bbox_inside(sbb, bb_pr, label=f"FrontNose(print).{feat.id}")

    # MountAssembly: upright -> avoid / supports=None; print_oriented -> must / supports.policy="none"
    mount = Motor540MountAssembly(profile="petg")
    m_up = mount.manufacturing_intent(print_oriented=False)
    m_pr = mount.manufacturing_intent(print_oriented=True, plate_gap=6.0)
    assert m_up.orientation is not None and m_up.orientation.candidates[0].strength == "avoid"
    assert m_up.slicing_hints is not None and m_up.slicing_hints.supports is None
    assert m_pr.orientation is not None and m_pr.orientation.candidates[0].strength == "must"
    assert m_pr.orientation.allow_auto_reorient is False
    assert m_pr.slicing_hints is not None and m_pr.slicing_hints.supports is not None
    assert m_pr.slicing_hints.supports.policy == "none"

    bb_m_pr = mount.print_plate(gap=6.0).bounding_box()
    for feat in m_pr.features:
        sbb = selector_bbox_mm(feat.selector)
        if sbb is not None:
            _assert_bbox_inside(sbb, bb_m_pr, label=f"MountAssembly(print).{feat.id}")

    # Motor540MountKit: upright vs print_oriented=True + BodySelector ReinforcedRegions
    kit = Motor540MountKit(coupler_type="hex6", profile="petg")
    k_up = kit.manufacturing_intent(print_oriented=False)
    k_pr = kit.manufacturing_intent(print_oriented=True, plate_gap=6.0)

    assert k_up.orientation is not None and k_up.orientation.candidates[0].strength == "avoid"
    assert k_up.slicing_hints is not None and k_up.slicing_hints.supports is None
    assert k_up.structural is not None
    assert k_up.structural.min_wall_loops == 4
    assert k_up.structural.min_infill_pct == pytest.approx(25.0)
    up_reinforced_names = {
        r.selector.name
        for r in k_up.structural.reinforced_regions
        if isinstance(r.selector, BodySelector)
    }
    assert up_reinforced_names == {"Motor540HexCoupler", "Mod1HexGear_12T"}

    assert k_pr.orientation is not None and k_pr.orientation.candidates[0].strength == "must"
    assert k_pr.orientation.allow_auto_reorient is False
    assert k_pr.slicing_hints is not None and k_pr.slicing_hints.supports is not None
    assert k_pr.slicing_hints.supports.policy == "none"
    assert k_pr.structural is not None
    assert k_pr.structural.min_wall_loops == 4
    assert k_pr.structural.min_infill_pct == pytest.approx(25.0)

    pr_regions = {
        r.selector.name: r
        for r in k_pr.structural.reinforced_regions
        if isinstance(r.selector, BodySelector)
    }
    expected_dt_bodies = {
        "Motor540AxleCoupler",
        "Motor540HexCoupler",
        "Mod1HexGear_12T",
        "Mod1HexGear_16T",
    }
    assert set(pr_regions) == expected_dt_bodies
    for bname, reg in pr_regions.items():
        assert reg.requirement.min_wall_loops == 6, bname
        assert reg.requirement.min_infill_pct == pytest.approx(100.0), bname
        assert reg.requirement.solid is True, bname

    # x-plate-plan records per-body elephant-foot relief truthfulness
    plan = k_pr.extensions_dict()["x-plate-plan"]
    ef_by_body = plan["elephant_foot_relief_by_body"]
    assert ef_by_body["Motor540RearPlate"] is True
    assert ef_by_body["Motor540FrontNose"] is True
    assert ef_by_body["Motor540HexCoupler"] is True
    assert ef_by_body["Mod1HexGear_12T"] is False
    assert ef_by_body["Mod1HexGear_16T"] is False

    # Every print-plate selector lies strictly inside the print-plate bounding box
    plate_asm = kit.to_print_assembly(gap=6.0)
    bb_plate = plate_asm.bounding_box()
    for feat in k_pr.features:
        sbb = selector_bbox_mm(feat.selector)
        if sbb is not None:
            _assert_bbox_inside(sbb, bb_plate, label=f"Kit(print).{feat.id}")


# ── 4. End-to-end 3MF round-trip (Python API + export.py CLI) ────────────────


def test_3mf_intent_roundtrip_python_api_and_export_cli(tmp_path):
    """Embedded ManufacturingIntent v1.0 survives 3MF round-trip via Assembly, Solid, and export.py."""
    # 1. Full 6-body print plate via build_print_plate() -> Assembly.export_3mf()
    plate_asm, plate_intent = build_print_plate(profile="petg")
    kit_3mf = tmp_path / "motor_540_kit_plate.3mf"
    plate_asm.export_3mf(str(kit_3mf), embed_step=True, intent=plate_intent)

    rt_kit = extract_intent_from_3mf(kit_3mf)
    assert rt_kit is not None
    assert rt_kit.part.name == "motor_540_mount_kit_plate"
    assert rt_kit.geometry_ref is not None and rt_kit.geometry_ref.body_count == 6
    assert rt_kit.structural is not None
    assert rt_kit.structural.min_wall_loops == 4
    assert rt_kit.structural.min_infill_pct == pytest.approx(25.0)
    assert len(rt_kit.structural.reinforced_regions) == 4
    assert rt_kit.slicing_hints is not None
    assert rt_kit.slicing_hints.wall_order == "inner_outer"
    assert rt_kit.slicing_hints.scarf_seam == "forbid"
    assert rt_kit.slicing_hints.supports is not None
    assert rt_kit.slicing_hints.supports.policy == "none"
    assert rt_kit.orientation is not None
    assert rt_kit.orientation.adhesion_hint == "none"

    # 2. Single part Solid.export_3mf() with synthesized/declared intent
    hex_c = Motor540HexCoupler(profile="fdm_standard")
    hex_3mf = tmp_path / "hex_coupler.3mf"
    hex_c.solid.export_3mf(
        str(hex_3mf),
        name="Motor540HexCoupler",
        embed_step=True,
        intent=hex_c.manufacturing_intent(),
    )
    rt_hex = extract_intent_from_3mf(hex_3mf)
    assert rt_hex is not None
    assert rt_hex.orientation is not None
    assert rt_hex.orientation.adhesion_hint == "none"
    assert rt_hex.structural is not None
    assert rt_hex.structural.min_wall_loops == 6
    assert rt_hex.structural.min_infill_pct == pytest.approx(100.0)
    assert rt_hex.tolerances.profile_name == "fdm_standard"

    # 3. export.py CLI auto-embeds ManufacturingIntent on Motor540RearPlate & Mod1HexGear
    cli_out = tmp_path / "rear_plate_cli.3mf"
    rc = export_tool.main(
        [
            "vibe_cading.lego_adapters.motors.motor_540_mount.Motor540RearPlate",
            "--format",
            "3mf",
            "--embed-step",
            "--params",
            "profile=petg",
            "--out",
            str(cli_out),
        ]
    )
    assert rc == 0
    rt_cli = extract_intent_from_3mf(cli_out)
    assert rt_cli is not None
    assert rt_cli.part.name == "motor_540_rear_plate"
    assert rt_cli.orientation is not None
    assert rt_cli.orientation.adhesion_hint == "none"
    assert rt_cli.tolerances.profile_name == "petg"
    assert rt_cli.structural is not None and rt_cli.structural.min_wall_loops == 4
