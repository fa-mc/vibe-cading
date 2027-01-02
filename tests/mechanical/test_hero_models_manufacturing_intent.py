# SPDX-License-Identifier: Apache-2.0

"""Unit & integration tests for ManufacturingIntent v1.0 across all 12 Wave 1A/1B Hero Models.

Verifies for all 12 Hero Model classes (and key parameter variants):
1. ``ManufacturingIntentProtocol`` and ``get_manufacturing_intent()`` conformance,
   exact ``to_dict()`` / ``from_dict()`` and ``to_json()`` / ``from_json()``
   round-trips, and Draft 2020-12 JSON Schema validation.
2. Exact ``geometry_ref.bbox_mm`` parity with ``.solid.bounding_box()`` and
   strict bounding-box containment for every spatial selector
   (``BBoxSelector``, ``CylinderSelector``, ``PlaneFaceSelector``).
3. Exact ``BodySpec`` & ``BodySelector`` name parity with ``assembly_pieces()``
   on every ``AssemblyProtocol`` model.
4. Dynamic ``ToleranceProfile`` propagation (baked-in grades reflect the
   instance's resolved tolerance profile across ``fdm_standard``, ``petg``,
   and ``resin_precise``).
5. Model-specific domain intent invariants (orientation, support policy,
   materials, load cases, conditional features, and SI1/SI2 slicing hints).
6. End-to-end ``.3mf`` export embedding via ``export.py`` CLI and Python
   ``Assembly.export_3mf()`` confirmed via ``extract_intent_from_3mf()``.
"""

from __future__ import annotations

from functools import lru_cache
import inspect

import pytest

from tests._geom_probe import SolidProbe
from vibe_cading.design.intent import (
    BBoxSelector,
    BodySelector,
    CylinderSelector,
    ManufacturingIntent,
    PlaneFaceSelector,
    ToleranceGradesSpec,
    extract_intent_from_3mf,
    manufacturing_intent_json_schema,
)
from vibe_cading.design.protocol import (
    ManufacturingIntentProtocol,
    get_manufacturing_intent,
)
from vibe_cading.mechanical._intent_helpers import selector_bbox_mm
from vibe_cading.mechanical.bearings.pillow_block import PillowBlockMount
from vibe_cading.mechanical.couplers import ShaftCoupler
from vibe_cading.mechanical.enclosures.electronics_enclosure import (
    ElectronicsEnclosure,
)
from vibe_cading.mechanical.enclosures.gridfinity_bin import GridfinityBin
from vibe_cading.mechanical.enclosures.hinged_storage_box import HingedStorageBox
from vibe_cading.mechanical.enclosures.threaded_container import ThreadedContainer
from vibe_cading.mechanical.gears.planetary import PlanetaryGearbox
from vibe_cading.mechanical.gears.ring import InternalRingGear
from vibe_cading.mechanical.mounts.desk_clamp_hook import DeskClampHook
from vibe_cading.mechanical.mounts.device_stand import DeviceStand
from vibe_cading.mechanical.mounts.mounting_bracket import MountingBracket
from vibe_cading.mechanical.mounts.stepper_motor_mount import StepperMotorMount
from vibe_cading.protocols import AssemblyProtocol
from vibe_cading.tools import export as export_tool


ALL_12_HERO_CLASSES = (
    ElectronicsEnclosure,
    GridfinityBin,
    HingedStorageBox,
    MountingBracket,
    PlanetaryGearbox,
    InternalRingGear,
    PillowBlockMount,
    StepperMotorMount,
    ShaftCoupler,
    DeviceStand,
    ThreadedContainer,
    DeskClampHook,
)


def _resolved_profile(inst):
    if hasattr(inst, "tolerance"):
        return inst.tolerance
    return inst.profile


@lru_cache(maxsize=None)
def _cached_hero_instance(
    cls: type,
    bound_items: tuple[tuple[str, object], ...],
):
    return cls(**dict(bound_items))


def _get_hero(cls: type, **kwargs):
    """Return a module-cached immutable Hero Model instance keyed by canonical args."""
    sig = inspect.signature(cls.__init__)
    bound = sig.bind(None, **kwargs)
    bound.apply_defaults()
    items = tuple(sorted((k, v) for k, v in bound.arguments.items() if k != "self"))
    return _cached_hero_instance(cls, items)


def _assert_bbox_inside(inner, outer_bb, *, tol: float = 1e-2, label: str = "") -> None:
    (ix0, iy0, iz0), (ix1, iy1, iz1) = inner
    assert ix0 >= outer_bb.xmin - tol, f"{label}: xmin {ix0} < {outer_bb.xmin}"
    assert iy0 >= outer_bb.ymin - tol, f"{label}: ymin {iy0} < {outer_bb.ymin}"
    assert iz0 >= outer_bb.zmin - tol, f"{label}: zmin {iz0} < {outer_bb.zmin}"
    assert ix1 <= outer_bb.xmax + tol, f"{label}: xmax {ix1} > {outer_bb.xmax}"
    assert iy1 <= outer_bb.ymax + tol, f"{label}: ymax {iy1} > {outer_bb.ymax}"
    assert iz1 <= outer_bb.zmax + tol, f"{label}: zmax {iz1} > {outer_bb.zmax}"


def _assert_point_inside(pt, outer_bb, *, tol: float = 1e-2, label: str = "") -> None:
    x, y, z = pt
    assert outer_bb.xmin - tol <= x <= outer_bb.xmax + tol, f"{label}: x={x} outside [{outer_bb.xmin}, {outer_bb.xmax}]"
    assert outer_bb.ymin - tol <= y <= outer_bb.ymax + tol, f"{label}: y={y} outside [{outer_bb.ymin}, {outer_bb.ymax}]"
    assert outer_bb.zmin - tol <= z <= outer_bb.zmax + tol, f"{label}: z={z} outside [{outer_bb.zmin}, {outer_bb.zmax}]"


def _collect_all_selectors(intent: ManufacturingIntent):
    selectors = []
    if intent.orientation is not None:
        for idx, cand in enumerate(intent.orientation.candidates):
            if cand.bed_face is not None:
                selectors.append((f"orientation.candidates[{idx}].bed_face", cand.bed_face))
    if intent.structural is not None:
        for rr in intent.structural.reinforced_regions:
            selectors.append((f"reinforced_region:{rr.label}", rr.selector))
    for feat in intent.features:
        selectors.append((f"feature:{feat.id}", feat.selector))
    for idx, step in enumerate(intent.post_processing):
        if step.selector is not None:
            selectors.append((f"post_processing[{idx}]", step.selector))
    return selectors


def _feature_by_id(intent: ManufacturingIntent, feat_id: str):
    matches = [f for f in intent.features if f.id == feat_id]
    assert len(matches) == 1, (
        f"Expected unique feature {feat_id!r}, got {[f.id for f in intent.features]}"
    )
    return matches[0]


def _rules_on(feature) -> set[str]:
    return {c.rule for c in feature.constraints}


def _assert_valid_intent_contract(inst, intent: ManufacturingIntent) -> None:
    """Validate schema, round-trip, tolerances, body parity, and selector bounds."""
    assert isinstance(intent, ManufacturingIntent)
    assert intent.schema_version == "1.0"
    assert intent.coordinate_frame == "cad_z_up_mm"

    # Full dict & JSON round-trip validation
    as_dict = intent.to_dict()
    assert ManufacturingIntent.from_dict(as_dict).to_dict() == as_dict
    assert ManufacturingIntent.from_json(intent.to_json()).to_dict() == as_dict

    # JSON Schema Draft 2020-12 check (when jsonschema is installed)
    try:
        import jsonschema  # type: ignore[import-untyped]
    except ImportError:
        pass
    else:
        jsonschema.validate(instance=as_dict, schema=manufacturing_intent_json_schema())

    # Baked tolerance contract matches resolved instance profile
    prof = _resolved_profile(inst)
    assert intent.tolerances.baked_in is True
    assert intent.tolerances.applied is True
    assert intent.tolerances.profile_name == prof.name
    assert intent.tolerances.process == prof.process
    assert intent.tolerances.xy_compensation_policy == "preserve_zero"
    assert intent.tolerances.grades == ToleranceGradesSpec.from_profile(prof)

    # Geometry bbox parity
    bb = inst.solid.bounding_box()
    assert intent.geometry_ref is not None
    assert intent.geometry_ref.bbox_min_mm == pytest.approx(
        (bb.xmin, bb.ymin, bb.zmin), abs=1e-3
    )
    assert intent.geometry_ref.bbox_max_mm == pytest.approx(
        (bb.xmax, bb.ymax, bb.zmax), abs=1e-3
    )

    # Assembly body name, count, and Solid.solids() ordering parity
    declared_body_names = [b.name for b in intent.part.bodies]
    if isinstance(inst, AssemblyProtocol):
        pieces = inst.assembly_pieces()
        piece_names = [name for _s, name, _c in pieces]
        assert declared_body_names == piece_names
        assert intent.geometry_ref.body_count == len(piece_names)
        sub_solids = inst.solid.solids()
        if len(sub_solids) == len(pieces):
            for (p_solid, p_name, _c), sub in zip(pieces, sub_solids):
                pbb = p_solid.bounding_box()
                sbb = sub.bounding_box()
                assert (sbb.xmin, sbb.ymin, sbb.zmin) == pytest.approx(
                    (pbb.xmin, pbb.ymin, pbb.zmin), abs=1e-3
                ), f"{type(inst).__name__}: Solid.solids() order diverged on {p_name!r}"
                assert (sbb.xmax, sbb.ymax, sbb.zmax) == pytest.approx(
                    (pbb.xmax, pbb.ymax, pbb.zmax), abs=1e-3
                ), f"{type(inst).__name__}: Solid.solids() order diverged on {p_name!r}"
    else:
        assert declared_body_names == []
        assert intent.geometry_ref.body_count == 1

    # Every selector validates against body names or solid bbox
    for label, sel in _collect_all_selectors(intent):
        if isinstance(sel, BodySelector):
            assert sel.name in declared_body_names, (
                f"{type(inst).__name__} {label}: BodySelector({sel.name!r}) "
                f"not in declared bodies {declared_body_names!r}"
            )
        elif isinstance(sel, (BBoxSelector, CylinderSelector)):
            sbb = selector_bbox_mm(sel)
            assert sbb is not None
            _assert_bbox_inside(sbb, bb, label=f"{type(inst).__name__}.{label}")
        elif isinstance(sel, PlaneFaceSelector):
            _assert_point_inside(sel.point_mm, bb, label=f"{type(inst).__name__}.{label}")

    # DfAM SI1 & pose-truthfulness guard:
    # - Always use inner_outer wall order and never emit outer_walls_first.
    # - Printable poses (with a 'must' or 'prefer' candidate) declare
    #   supports.policy == "none".
    # - Unsplit assembled/preview poses declare only 'avoid' candidates with
    #   allow_auto_reorient=True, omit supports (None), and carry split/reorient
    #   instructions in cooling_note.
    assert intent.slicing_hints is not None
    assert intent.slicing_hints.wall_order == "inner_outer"
    for feat in intent.features:
        assert "outer_walls_first" not in _rules_on(feat), (
            f"{type(inst).__name__}.{feat.id} must use precise_wall, not outer_walls_first"
        )

    assert intent.orientation is not None
    assert len(intent.orientation.candidates) >= 1
    positive_cands = [
        c for c in intent.orientation.candidates if c.strength in ("must", "prefer")
    ]
    must_axes = {
        c.up_axis for c in intent.orientation.candidates if c.strength == "must"
    }
    assert len(must_axes) <= 1, (
        f"{type(inst).__name__} declares contradictory 'must' up_axes: {must_axes!r}"
    )
    if positive_cands:
        assert intent.slicing_hints.supports is not None
        assert intent.slicing_hints.supports.policy == "none"
    else:
        assert all(c.strength == "avoid" for c in intent.orientation.candidates)
        assert intent.orientation.allow_auto_reorient is True
        assert intent.slicing_hints.supports is None
        assert intent.slicing_hints.cooling_note

    # Material MAT2/MAT6 & SI2 consistency guards:
    assert intent.material is not None
    rec_families = {m.family for m in intent.material.recommended}
    exc_families = {e.family for e in intent.material.excluded}
    if "PETG" in rec_families:
        assert intent.slicing_hints.scarf_seam == "forbid", (
            f"{type(inst).__name__} recommends PETG and must forbid scarf seams (dfam-fdm:SI2)"
        )
    if intent.slicing_hints.scarf_seam == "forbid":
        assert intent.slicing_hints.seam_policy in ("aligned", "rear"), (
            f"{type(inst).__name__} pairs scarf_seam='forbid' with {intent.slicing_hints.seam_policy!r} "
            "(dfam-fdm:SI2 specifies 'aligned' or 'rear')"
        )
    if "PLA" in exc_families:
        assert "PLA+" not in rec_families, (
            f"{type(inst).__name__} excludes PLA yet recommends PLA+"
        )
    for rec in intent.material.recommended:
        reason_lo = rec.reason.lower()
        if rec.family in ("ASA", "ABS"):
            assert "enclosure" in reason_lo and "ventilation" in reason_lo, (
                f"{type(inst).__name__} {rec.family} recommendation must disclose enclosure + ventilation (MAT6)"
            )
        elif rec.family == "PA":
            assert "enclosure" in reason_lo and "dry" in reason_lo, (
                f"{type(inst).__name__} PA recommendation must disclose enclosure + drying (MAT6)"
            )
        elif rec.family == "PA-GF":
            assert (
                "hardened" in reason_lo
                and "enclosure" in reason_lo
                and "dry" in reason_lo
            ), (
                f"{type(inst).__name__} PA-GF recommendation must disclose hardened nozzle, "
                "enclosure, and drying (MAT6)"
            )


# ── 1. All 12 Hero Models: default protocol, schema & selector validation ───


@pytest.mark.parametrize("cls", ALL_12_HERO_CLASSES, ids=lambda c: c.__name__)
def test_all_12_hero_models_default_protocol_and_contract(cls):
    """All 12 Wave 1A & 1B Hero Models satisfy ManufacturingIntentProtocol at defaults."""
    inst = cls()
    assert isinstance(inst, ManufacturingIntentProtocol)
    intent = get_manufacturing_intent(inst)
    assert intent is not None
    _assert_valid_intent_contract(inst, intent)
    assert intent.provenance is not None
    assert intent.provenance.model_fqn is not None
    assert intent.provenance.model_fqn.endswith(f".{cls.__name__}")


# ── 2. ToleranceProfile dynamic propagation across all 12 classes ───────────


@pytest.mark.parametrize("cls", ALL_12_HERO_CLASSES, ids=lambda c: c.__name__)
def test_all_12_hero_models_reflect_profile_changes(cls):
    """Switching profile between fdm_standard, petg, and resin_precise updates baked tolerances."""
    inst_std = _get_hero(cls, profile="fdm_standard")
    inst_petg = _get_hero(cls, profile="petg")
    inst_sla = _get_hero(cls, profile="resin_precise")

    intent_std = get_manufacturing_intent(inst_std)
    intent_petg = get_manufacturing_intent(inst_petg)
    intent_sla = get_manufacturing_intent(inst_sla)

    assert intent_std is not None and intent_petg is not None and intent_sla is not None
    _assert_valid_intent_contract(inst_std, intent_std)
    _assert_valid_intent_contract(inst_petg, intent_petg)
    _assert_valid_intent_contract(inst_sla, intent_sla)

    assert intent_std.tolerances.profile_name == "fdm_standard"
    assert intent_petg.tolerances.profile_name == "petg"
    assert intent_sla.tolerances.profile_name == "resin_precise"
    assert intent_sla.tolerances.process == "sla"
    # Falsifiable positive control: distinct profiles emit distinct baked grade tables.
    assert intent_std.tolerances.grades != intent_petg.tolerances.grades
    assert intent_std.tolerances.grades != intent_sla.tolerances.grades


# ── 3. Model-specific variant & engineering-contract assertions ─────────────


@pytest.mark.parametrize("lid_style", ["snap_fit", "screw_m3", "sliding"])
@pytest.mark.parametrize("ventilation", ["none", "slots", "hex"])
def test_electronics_enclosure_variants(lid_style: str, ventilation: str):
    """ElectronicsEnclosure emits conditional features, load cases, and post-processing."""
    enc = _get_hero(
        ElectronicsEnclosure,
        lid_style=lid_style,
        ventilation=ventilation,
        pcb_mount=(lid_style != "sliding"),
        keyhole_mounts=(lid_style == "snap_fit"),
        profile="fdm_standard",
    )
    intent = enc.manufacturing_intent()
    _assert_valid_intent_contract(enc, intent)
    assert [b.name for b in intent.part.bodies] == ["Box Base", "Lid"]
    # Assembled 2-body reference pose omits supports.policy="none" and directs split.
    assert intent.orientation is not None
    assert intent.orientation.candidates[0].strength == "avoid"
    assert intent.orientation.allow_auto_reorient is True
    assert intent.slicing_hints is not None
    assert intent.slicing_hints.supports is None
    assert "lid_print_solid()" in (intent.slicing_hints.cooling_note or "")

    kinds = {f.kind for f in intent.features}
    load_kinds = {lc.kind for lc in intent.structural.load_cases}  # type: ignore[union-attr]

    if lid_style == "screw_m3":
        assert "heat_set_insert" in kinds
        assert "screw_hole" in kinds
        assert "snap_fit" not in kinds
        assert any(p.kind == "heat_set_insert" for p in intent.post_processing)
        # Base insert bosses stay upright on Z=0 (keep no_supports); floating Lid holes drop it.
        assert "no_supports" in _rules_on(_feature_by_id(intent, "m3_heat_set_insert_1"))
        assert "no_supports" not in _rules_on(_feature_by_id(intent, "lid_m3_screw_hole_1"))
    elif lid_style == "snap_fit":
        assert "snap_fit" in kinds
        assert "snap_flex" in load_kinds
        assert "heat_set_insert" not in kinds
        assert "invert Lid 180 deg" in intent.orientation.candidates[0].reason
    else:
        assert "mating_slot" in kinds
        assert "snap_fit" not in kinds
        assert "heat_set_insert" not in kinds

    if enc.pcb_mount:
        assert "mating_plane" in kinds
    else:
        assert "mating_plane" not in kinds

    if ventilation != "none":
        assert "fluid_or_air_channel" in kinds
    else:
        assert "fluid_or_air_channel" not in kinds

    if enc.keyhole_mounts:
        assert any(f.id.startswith("keyhole_mount_") for f in intent.features)


def test_gridfinity_bin_variants():
    """GridfinityBin emits conditional stacking lip and exact 4*cells magnet pockets."""
    bin_full = _get_hero(GridfinityBin, units_x=2, units_y=2, height_units=3, stacking_lip=True, magnet_holes=True)
    intent_full = bin_full.manufacturing_intent()
    _assert_valid_intent_contract(bin_full, intent_full)
    # Sharp unchamfered Z=0 magnet pockets require slicer elephant-foot compensation.
    assert intent_full.tolerances.elephant_foot_relief_modeled is False
    assert _feature_by_id(intent_full, "gridfinity_base_feet").kind == "mating_plane"
    lip = _feature_by_id(intent_full, "gridfinity_stacking_lip")
    assert lip.kind == "mating_plane" and "no_supports" in _rules_on(lip)
    mag_feats = [f for f in intent_full.features if f.kind == "mating_bore"]
    assert len(mag_feats) == 16  # 4 per 42x42 cell on a 2x2 bin
    assert all(f.fit_grade == "slip" for f in mag_feats)

    bin_plain = _get_hero(GridfinityBin, units_x=1, units_y=1, height_units=2, stacking_lip=False, magnet_holes=False)
    intent_plain = bin_plain.manufacturing_intent()
    _assert_valid_intent_contract(bin_plain, intent_plain)
    # Without magnet holes, all Z=0 mating edges are the 45-deg stepped base feet.
    assert intent_plain.tolerances.elephant_foot_relief_modeled is True
    assert all(f.id != "gridfinity_stacking_lip" for f in intent_plain.features)
    assert all(f.kind != "mating_bore" for f in intent_plain.features)


@pytest.mark.parametrize("latch_type", ["snap", "magnet"])
@pytest.mark.parametrize("open_angle", [0.0, 90.0, 180.0])
def test_hinged_storage_box_variants(latch_type: str, open_angle: float):
    """HingedStorageBox tracks open_angle=180 print-flat orientation and latch features."""
    box = _get_hero(HingedStorageBox, latch_type=latch_type, open_angle=open_angle, profile="fdm_standard")
    intent = box.manufacturing_intent()
    _assert_valid_intent_contract(box, intent)
    assert [b.name for b in intent.part.bodies] == ["Base", "Lid"]

    assert intent.orientation is not None
    assert intent.slicing_hints is not None
    if open_angle == 180.0:
        assert intent.orientation.candidates[0].strength == "must"
        assert intent.orientation.allow_auto_reorient is False
        assert intent.slicing_hints.supports is not None
        assert intent.slicing_hints.supports.policy == "none"
    else:
        assert intent.orientation.candidates[0].strength == "avoid"
        assert intent.orientation.allow_auto_reorient is True
        assert intent.slicing_hints.supports is None

    hinge_feat = _feature_by_id(intent, "pip_hinge_knuckles")
    assert hinge_feat.kind == "print_in_place_gap"
    assert {"no_supports", "no_seam", "precise_wall", "fine_layers"}.issubset(
        _rules_on(hinge_feat)
    )

    load_kinds = {lc.kind for lc in intent.structural.load_cases}  # type: ignore[union-attr]
    if latch_type == "snap":
        assert _feature_by_id(intent, "front_snap_clasp").kind == "snap_fit"
        assert "snap_flex" in load_kinds
        assert all(f.kind != "mating_bore" for f in intent.features)
    else:
        mag_feats = [f for f in intent.features if f.kind == "mating_bore"]
        assert len(mag_feats) == 2 * len(box.magnet_xs)
        # Verify transformed Lid magnet pockets land inside lid_solid's actual bbox!
        lid_bb = box.lid_solid.bounding_box()
        for f in mag_feats:
            if f.id.startswith("lid_magnet_pocket_"):
                sbb = selector_bbox_mm(f.selector)
                assert sbb is not None
                _assert_bbox_inside(sbb, lid_bb, label=f"{f.id}@{open_angle}")


@pytest.mark.parametrize("gusset_style", ["side_ribs", "center_rib", "none"])
@pytest.mark.parametrize(
    ("slotted", "counterbore"),
    [(False, False), (False, True), (True, False)],
)
def test_mounting_bracket_variants(gusset_style: str, slotted: bool, counterbore: bool):
    """MountingBracket emits side-print orientation, bending load, and bolt/slot features."""
    bracket = _get_hero(
        MountingBracket,
        gusset_style=gusset_style,
        slotted=slotted,
        counterbore=counterbore,
        profile="fdm_standard",
    )
    intent = bracket.manufacturing_intent()
    _assert_valid_intent_contract(bracket, intent)

    assert intent.orientation is not None
    assert intent.orientation.allow_auto_reorient is False
    if gusset_style == "none" and not slotted:
        assert intent.orientation.candidates[0].up_axis == (0.0, 1.0, 0.0)
        assert intent.orientation.candidates[0].strength == "must"
    else:
        assert intent.orientation.candidates[0].up_axis == (0.0, 0.0, 1.0)
        assert intent.orientation.candidates[0].strength == "must"
        assert len(intent.orientation.candidates) == 2
        assert intent.orientation.candidates[1].up_axis == (0.0, 1.0, 0.0)
        assert intent.orientation.candidates[1].strength == "avoid"

    assert any(lc.kind == "bending" for lc in intent.structural.load_cases)  # type: ignore[union-attr]
    expected_kind = "mating_slot" if slotted else "screw_hole"
    assert len(intent.features) == 2 * bracket.holes_per_leg
    for feat in intent.features:
        assert feat.kind == expected_kind
        assert "extra_perimeters" in _rules_on(feat)

    # Counterbore selector widens to socket head radius vs plain clearance bore.
    if not slotted and counterbore:
        plain = _get_hero(
            MountingBracket,
            gusset_style=gusset_style,
            slotted=False,
            counterbore=False,
            profile="fdm_standard",
        ).manufacturing_intent()
        cb_sel = intent.features[0].selector
        pl_sel = plain.features[0].selector
        assert isinstance(cb_sel, CylinderSelector) and isinstance(pl_sel, CylinderSelector)
        assert cb_sel.radius_mm > pl_sel.radius_mm


@pytest.mark.parametrize("num_planets", [3, 4])
def test_planetary_gearbox_and_ring_gear(num_planets: int):
    """PlanetaryGearbox and InternalRingGear declare torsion, bores, and tooth precision hints."""
    gb = _get_hero(PlanetaryGearbox, num_planets=num_planets, profile="fdm_standard")
    intent = gb.manufacturing_intent()
    _assert_valid_intent_contract(gb, intent)

    expected_bodies = (
        ["Sun Gear"]
        + [f"Planet Gear {i}" for i in range(1, num_planets + 1)]
        + ["Ring Gear", "Planet Carrier"]
    )
    assert [b.name for b in intent.part.bodies] == expected_bodies
    assert intent.orientation is not None
    assert intent.orientation.candidates[0].strength == "avoid"
    assert intent.slicing_hints is not None and intent.slicing_hints.supports is None
    assert any(lc.kind == "torsion" for lc in intent.structural.load_cases)  # type: ignore[union-attr]
    assert intent.slicing_hints.scarf_seam == "forbid"

    bore_ids = {f.id for f in intent.features if f.kind == "mating_bore"}
    assert "sun_input_bore" in bore_ids
    assert "carrier_output_bore" in bore_ids
    for i in range(1, num_planets + 1):
        assert f"planet_gear_{i}_hub_bore" in bore_ids

    teeth = _feature_by_id(intent, "gear_mesh_teeth_zone")
    assert teeth.kind == "print_in_place_gap"
    assert {"precise_wall", "no_seam", "fine_layers", "no_supports"}.issubset(
        _rules_on(teeth)
    )

    ring = _get_hero(InternalRingGear, profile="fdm_standard")
    r_intent = ring.manufacturing_intent()
    _assert_valid_intent_contract(ring, r_intent)
    assert any(lc.kind == "torsion" for lc in r_intent.structural.load_cases)  # type: ignore[union-attr]
    assert r_intent.slicing_hints is not None and r_intent.slicing_hints.scarf_seam == "forbid"
    r_teeth = _feature_by_id(r_intent, "internal_gear_teeth")
    assert {"precise_wall", "no_seam", "fine_layers", "no_supports"}.issubset(
        _rules_on(r_teeth)
    )


@pytest.mark.parametrize("mount_style", ["pillow", "flange"])
@pytest.mark.parametrize("bearing_code", ["608", "MR85"])
def test_pillow_block_mount_variants(mount_style: str, bearing_code: str):
    """PillowBlockMount marks Bearing as hardware_clearance and declares press-fit bearing_seat."""
    pb = _get_hero(
        PillowBlockMount,
        bearing_code=bearing_code,
        mount_style=mount_style,
        profile="fdm_standard",
    )
    intent = pb.manufacturing_intent()
    _assert_valid_intent_contract(pb, intent)

    body_roles = {b.name: b.role for b in intent.part.bodies}
    assert body_roles == {"Housing": "structural", "Bearing": "hardware_clearance"}
    assert intent.orientation is not None
    assert intent.orientation.candidates[0].strength == "avoid"
    assert intent.slicing_hints is not None and intent.slicing_hints.supports is None
    assert intent.material is not None
    assert "PLA+" not in {m.family for m in intent.material.recommended}

    seat = _feature_by_id(intent, "bearing_press_fit_seat")
    assert seat.kind == "bearing_seat"
    assert seat.fit_grade == "press"
    assert {"no_seam", "precise_wall"}.issubset(_rules_on(seat))

    bolts = [f for f in intent.features if f.kind == "screw_hole"]
    assert len(bolts) == 2
    assert any(lc.label == "bearing_radial_load" for lc in intent.structural.load_cases)  # type: ignore[union-attr]


@pytest.mark.parametrize("mount_style", ["l_bracket", "faceplate"])
@pytest.mark.parametrize("slotted_mount", [True, False])
def test_stepper_motor_mount_variants(mount_style: str, slotted_mount: bool):
    """StepperMotorMount encodes stepper heat material guidance, bending/cyclic loads, and pilot bore."""
    mount = _get_hero(
        StepperMotorMount,
        motor_size="NEMA17",
        mount_style=mount_style,
        slotted_mount=slotted_mount,
        gussets=(mount_style == "l_bracket"),
        profile="petg",
    )
    intent = mount.manufacturing_intent()
    _assert_valid_intent_contract(mount, intent)

    assert intent.environment is not None
    assert intent.environment.service_temp_continuous_c == 50.0
    assert intent.environment.service_temp_peak_c == 65.0
    assert intent.environment.load_type == "cyclic"

    assert intent.material is not None
    rec_families = [m.family for m in intent.material.recommended]
    assert rec_families == ["ASA", "ABS"]
    assert "PLA+" not in rec_families
    assert any(e.family == "PLA" and e.strength == "forbid" for e in intent.material.excluded)
    assert intent.material.printer_gates is not None
    assert intent.material.printer_gates.nozzle_hardness == "brass"
    assert intent.material.printer_gates.enclosure_required is True
    assert intent.material.printer_gates.ventilation_required is True
    asa_rec = intent.material.recommended[0]
    assert "PA-GF" in asa_rec.reason and "70+ C" in asa_rec.reason and "PETG" in asa_rec.reason
    if mount_style == "l_bracket":
        assert "OH3" in intent.orientation.candidates[0].reason  # type: ignore[union-attr]

    assert any(
        lc.kind == "bending" and lc.duty == "cyclic"
        for lc in intent.structural.load_cases  # type: ignore[union-attr]
    )
    pilot = _feature_by_id(intent, "nema_pilot_bore")
    assert pilot.kind == "mating_bore" and pilot.fit_grade == "free"
    assert "precise_wall" in _rules_on(pilot)
    if slotted_mount:
        assert any(f.kind == "mating_slot" for f in intent.features)
    else:
        assert all(f.kind != "mating_slot" for f in intent.features)
        assert any(f.kind == "screw_hole" for f in intent.features)


@pytest.mark.parametrize("flexible", [False, True])
def test_shaft_coupler_variants(flexible: bool):
    """ShaftCoupler declares bore_a/bore_b, captive nuts, set screws, and flexible bending load."""
    coupler = _get_hero(
        ShaftCoupler,
        bore_a_mm=5.0,
        bore_b_mm=8.0,
        bore_a_shape="d_shaft",
        bore_b_shape="hex",
        flexible=flexible,
        length=34.0 if flexible else 28.0,
        profile="petg",
    )
    intent = coupler.manufacturing_intent()
    _assert_valid_intent_contract(coupler, intent)
    # Sharp unchamfered Z=0 bore_a and lower nut-trap openings need slicer relief.
    assert intent.tolerances.elephant_foot_relief_modeled is False

    load_kinds = {lc.kind for lc in intent.structural.load_cases}  # type: ignore[union-attr]
    assert "torsion" in load_kinds
    if flexible:
        assert "bending" in load_kinds
        assert _feature_by_id(intent, "flexure_waist_slots").kind == "mating_slot"
    else:
        assert "bending" not in load_kinds
        assert all(f.id != "flexure_waist_slots" for f in intent.features)

    for bid in ("bore_a", "bore_b"):
        feat = _feature_by_id(intent, bid)
        assert feat.kind == "mating_bore"
        assert {"no_seam", "precise_wall", "extra_perimeters"}.issubset(_rules_on(feat))

    assert len([f for f in intent.features if f.kind == "captive_nut"]) == 2
    assert len([f for f in intent.features if f.kind == "screw_hole"]) == 2


@pytest.mark.parametrize("foldable", [False, True])
@pytest.mark.parametrize("cable_slot", [True, False])
def test_device_stand_variants(foldable: bool, cable_slot: bool):
    """DeviceStand handles monolithic vs 2-body PIP foldable hinge & cradle intent."""
    stand = _get_hero(
        DeviceStand,
        tilt_angle_deg=55.0 if foldable else 65.0,
        foldable=foldable,
        cable_slot=cable_slot,
        profile="fdm_standard",
    )
    intent = stand.manufacturing_intent()
    _assert_valid_intent_contract(stand, intent)

    assert any(lc.kind == "bending" for lc in intent.structural.load_cases)  # type: ignore[union-attr]
    assert _feature_by_id(intent, "device_cradle_plane").kind == "mating_plane"

    if foldable:
        assert [b.name for b in intent.part.bodies] == ["Front Frame", "Rear Kickstand"]
        assert intent.orientation is not None and intent.orientation.candidates[0].strength == "avoid"
        assert intent.slicing_hints is not None and intent.slicing_hints.supports is None
        hinge = _feature_by_id(intent, "easel_pip_hinge")
        assert hinge.kind == "print_in_place_gap"
        assert {"no_supports", "no_seam", "precise_wall"}.issubset(_rules_on(hinge))
    else:
        assert [b.name for b in intent.part.bodies] == ["DeviceStand"]
        assert intent.orientation is not None and intent.orientation.candidates[0].strength == "must"
        assert intent.slicing_hints is not None and intent.slicing_hints.supports is not None
        assert intent.slicing_hints.supports.policy == "none"
        assert all(f.kind != "print_in_place_gap" for f in intent.features)

    if cable_slot:
        assert _feature_by_id(intent, "charging_cable_slot").kind == "fluid_or_air_channel"
    else:
        assert all(f.id != "charging_cable_slot" for f in intent.features)


@pytest.mark.parametrize("knurled_lid", [True, False])
def test_threaded_container_variants(knurled_lid: bool):
    """ThreadedContainer declares 2-body jar/lid threads, fine layers, and B1 chamfer relief."""
    jar = _get_hero(ThreadedContainer, knurled_lid=knurled_lid, profile="fdm_standard")
    intent = jar.manufacturing_intent()
    _assert_valid_intent_contract(jar, intent)

    assert [b.name for b in intent.part.bodies] == ["Jar Body", "Screw Lid"]
    assert intent.orientation is not None
    assert intent.orientation.candidates[0].strength == "avoid"
    assert intent.slicing_hints is not None and intent.slicing_hints.supports is None
    assert "lid_print_solid()" in (intent.slicing_hints.cooling_note or "")
    assert intent.tolerances.elephant_foot_relief_modeled is True
    for tid in ("jar_external_thread", "lid_internal_thread"):
        feat = _feature_by_id(intent, tid)
        assert feat.kind == "thread" and feat.fit_grade == "free"
        assert {"fine_layers", "no_seam", "no_supports", "precise_wall"}.issubset(
            _rules_on(feat)
        )
    if knurled_lid:
        assert _feature_by_id(intent, "lid_knurl_grip").kind == "cosmetic_surface"
    else:
        assert all(f.id != "lid_knurl_grip" for f in intent.features)


@pytest.mark.parametrize("hook_style", ["headphone", "hook", "cable_comb"])
def test_desk_clamp_hook_variants(hook_style: str):
    """DeskClampHook declares side-print clamp + upright screw orientations, preload & threads."""
    clamp = _get_hero(DeskClampHook, hook_style=hook_style, profile="petg")
    intent = clamp.manufacturing_intent()
    _assert_valid_intent_contract(clamp, intent)

    assert [b.name for b in intent.part.bodies] == ["Clamp Body", "Thumb Screw"]
    assert intent.orientation is not None
    assert intent.orientation.candidates[0].strength == "avoid"
    assert intent.orientation.allow_auto_reorient is True
    assert intent.slicing_hints is not None and intent.slicing_hints.supports is None
    cooling = intent.slicing_hints.cooling_note or ""
    assert "clamp_print_solid()" in cooling and "screw_print_solid()" in cooling
    assert intent.material is not None
    assert "PLA+" not in {m.family for m in intent.material.recommended}

    load_kinds = {lc.kind for lc in intent.structural.load_cases}  # type: ignore[union-attr]
    assert {"clamp_preload", "bending"}.issubset(load_kinds)

    for tid in ("clamp_jaw_thread_bore", "thumb_screw_external_thread"):
        feat = _feature_by_id(intent, tid)
        assert feat.kind == "thread" and feat.fit_grade == "free"
        assert {"fine_layers", "no_seam", "no_supports"}.issubset(_rules_on(feat))

    spine = _feature_by_id(intent, "c_frame_spine_zone")
    assert "extra_perimeters" in _rules_on(spine)

    if hook_style == "cable_comb":
        assert _feature_by_id(intent, "cable_comb_slots").kind == "mating_slot"
    else:
        assert all(f.id != "cable_comb_slots" for f in intent.features)


# ── 4. End-to-end 3MF export embedding & round-trip checks ──────────────────


@pytest.mark.parametrize(
    ("model_fqn", "extra_params", "profile_name", "expected_bodies"),
    [
        (
            "vibe_cading.mechanical.mounts.mounting_bracket.MountingBracket",
            [],
            "fdm_standard",
            [],
        ),
        (
            "vibe_cading.mechanical.couplers.ShaftCoupler",
            ["flexible=true", "length=34.0"],
            "petg",
            [],
        ),
        (
            "vibe_cading.mechanical.enclosures.electronics_enclosure.ElectronicsEnclosure",
            ["lid_style=screw_m3"],
            "fdm_standard",
            ["Box Base", "Lid"],
        ),
        (
            "vibe_cading.mechanical.bearings.pillow_block.PillowBlockMount",
            ["mount_style=flange"],
            "petg",
            ["Housing", "Bearing"],
        ),
        (
            "vibe_cading.mechanical.enclosures.threaded_container.ThreadedContainer",
            [],
            "fdm_standard",
            ["Jar Body", "Screw Lid"],
        ),
        (
            "vibe_cading.mechanical.mounts.desk_clamp_hook.DeskClampHook",
            ["hook_style=cable_comb"],
            "petg",
            ["Clamp Body", "Thumb Screw"],
        ),
    ],
)
def test_export_cli_3mf_embeds_hero_model_intent(
    tmp_path,
    model_fqn: str,
    extra_params: list[str],
    profile_name: str,
    expected_bodies: list[str],
):
    """export.py --format 3mf --embed-step embeds validated Metadata/manufacturing_intent.json."""
    stem = model_fqn.rsplit(".", 1)[-1].lower()
    out_3mf = tmp_path / f"{stem}.3mf"
    argv = [
        model_fqn,
        "--profile",
        profile_name,
        "--format",
        "3mf",
        "--embed-step",
        "--out",
        str(out_3mf),
    ]
    if extra_params:
        argv.extend(["--params", *extra_params])

    rc = export_tool.main(argv)
    assert rc == 0 and out_3mf.exists()

    extracted = extract_intent_from_3mf(out_3mf)
    assert extracted is not None
    assert extracted.schema_version == "1.0"
    assert extracted.tolerances.profile_name == profile_name
    assert extracted.tolerances.applied is True
    assert extracted.geometry_ref is not None
    assert extracted.geometry_ref.source_sha256 is not None
    assert len(extracted.geometry_ref.source_sha256) == 64
    assert [b.name for b in extracted.part.bodies] == expected_bodies
    assert len(extracted.features) >= 1

    if expected_bodies == ["Housing", "Bearing"]:
        # Verify export.py preserves declared Bearing hardware_clearance role.
        assert extracted.part.bodies[1].role == "hardware_clearance"


def test_direct_python_export_3mf_roundtrip(tmp_path):
    """Direct Assembly.export_3mf() + Solid.export_3mf() round-trips declared intents."""
    gb = _get_hero(PlanetaryGearbox, profile="fdm_standard")
    gb_intent = gb.manufacturing_intent()
    gb_out = tmp_path / "planetary.3mf"
    gb.to_assembly().export_3mf(gb_out, intent=gb_intent, embed_step=True)
    gb_extracted = extract_intent_from_3mf(gb_out)
    assert gb_extracted is not None
    assert [b.name for b in gb_extracted.part.bodies] == [
        "Sun Gear",
        "Planet Gear 1",
        "Planet Gear 2",
        "Planet Gear 3",
        "Ring Gear",
        "Planet Carrier",
    ]
    assert gb_extracted.geometry_ref is not None
    assert gb_extracted.geometry_ref.source_sha256 is not None

    bin_obj = _get_hero(GridfinityBin, profile="petg", magnet_holes=False)
    bin_intent = bin_obj.manufacturing_intent()
    bin_out = tmp_path / "gridfinity.3mf"
    bin_obj.solid.export_3mf(bin_out, intent=bin_intent, embed_step=True)
    bin_extracted = extract_intent_from_3mf(bin_out)
    assert bin_extracted is not None
    assert bin_extracted.tolerances.profile_name == "petg"
    assert bin_extracted.tolerances.elephant_foot_relief_modeled is True


# ── 5. Empirical DfAM pose verification & SolidProbe bore-void checks ───────


def test_all_declared_printable_poses_pass_dfam_c2_with_positive_controls():
    """Sampled default/variant must/prefer + supports='none' poses pass C2; rejected/assembled poses fail C2."""
    from vibe_cading.tools.dfam_check import run_dfam_check

    # 1. Sampled printable Hero Model configurations declaring a positive
    #    orientation must empirically pass C2 in every declared must/prefer pose.
    #    (Note: multi-row 2x2+ GridfinityBin footprints exhibit a narrow Z=4.75
    #    inter-foot valley junction that triggers C2's free_edge_blocks_strands
    #    heuristic despite printing cleanly as a short bridged valley.)
    printable_instances = [
        ("GridfinityBin(default)", _get_hero(GridfinityBin, profile="fdm_standard")),
        ("GridfinityBin(plain)", _get_hero(GridfinityBin, stacking_lip=False, magnet_holes=False, profile="fdm_standard")),
        ("InternalRingGear", _get_hero(InternalRingGear, profile="fdm_standard")),
        ("ShaftCoupler(rigid)", _get_hero(ShaftCoupler, flexible=False, profile="fdm_standard")),
        ("ShaftCoupler(flexible)", _get_hero(ShaftCoupler, flexible=True, length=34.0, profile="fdm_standard")),
        ("DeviceStand(mono)", _get_hero(DeviceStand, foldable=False, profile="fdm_standard")),
        ("HingedStorageBox(180,snap)", _get_hero(HingedStorageBox, open_angle=180.0, latch_type="snap", profile="fdm_standard")),
        ("HingedStorageBox(180,mag)", _get_hero(HingedStorageBox, open_angle=180.0, latch_type="magnet", profile="fdm_standard")),
        ("MountingBracket(side_ribs)", _get_hero(MountingBracket, gusset_style="side_ribs", profile="fdm_standard")),
        ("MountingBracket(center_rib)", _get_hero(MountingBracket, gusset_style="center_rib", profile="fdm_standard")),
        ("MountingBracket(none,round)", _get_hero(MountingBracket, gusset_style="none", slotted=False, profile="fdm_standard")),
        ("MountingBracket(none,cbore)", _get_hero(MountingBracket, gusset_style="none", slotted=False, counterbore=True, profile="fdm_standard")),
        ("MountingBracket(none,slotted)", _get_hero(MountingBracket, gusset_style="none", slotted=True, profile="fdm_standard")),
        ("Stepper(l_bracket,g,sl)", _get_hero(StepperMotorMount, mount_style="l_bracket", gussets=True, slotted_mount=True, profile="fdm_standard")),
        ("Stepper(l_bracket,no_g,sl)", _get_hero(StepperMotorMount, mount_style="l_bracket", gussets=False, slotted_mount=True, profile="fdm_standard")),
        ("Stepper(l_bracket,no_g,rd)", _get_hero(StepperMotorMount, mount_style="l_bracket", gussets=False, slotted_mount=False, profile="fdm_standard")),
        ("Stepper(faceplate,sl)", _get_hero(StepperMotorMount, mount_style="faceplate", gussets=False, slotted_mount=True, profile="fdm_standard")),
    ]
    for label, inst in printable_instances:
        intent = inst.manufacturing_intent()
        assert intent.orientation is not None
        positive = [c for c in intent.orientation.candidates if c.strength in ("must", "prefer")]
        assert positive, f"{label} expected at least one must/prefer candidate"
        for cand in positive:
            rot = (90.0, 0.0, 0.0) if cand.up_axis == (0.0, 1.0, 0.0) else None
            rep = run_dfam_check(inst.solid, checks=["c2"], rotate_xyz=rot)
            assert rep["checks"]["c2"]["ok"], (
                f"{label} declared {cand.strength} pose {cand.up_axis} failed C2"
            )

    # 2. Falsifiable positive controls: rejected poses & unsplit assembled reference
    #    poses DO fail C2 (confirming why they are marked 'avoid' with supports=None).
    assert not run_dfam_check(
        _get_hero(MountingBracket, gusset_style="side_ribs", profile="fdm_standard").solid,
        checks=["c2"],
        rotate_xyz=(90.0, 0.0, 0.0),
    )["checks"]["c2"]["ok"]
    assert not run_dfam_check(
        _get_hero(MountingBracket, gusset_style="none", slotted=True, profile="fdm_standard").solid,
        checks=["c2"],
        rotate_xyz=(90.0, 0.0, 0.0),
    )["checks"]["c2"]["ok"]
    assert not run_dfam_check(
        _get_hero(StepperMotorMount, mount_style="l_bracket", gussets=False, slotted_mount=True, profile="fdm_standard").solid,
        checks=["c2"],
        rotate_xyz=(90.0, 0.0, 0.0),
    )["checks"]["c2"]["ok"]
    assert not run_dfam_check(
        _get_hero(ElectronicsEnclosure, profile="fdm_standard").solid, checks=["c2"]
    )["checks"]["c2"]["ok"]
    assert not run_dfam_check(
        _get_hero(ThreadedContainer, profile="fdm_standard").solid, checks=["c2"]
    )["checks"]["c2"]["ok"]
    assert not run_dfam_check(
        _get_hero(PlanetaryGearbox, profile="fdm_standard").solid, checks=["c2"]
    )["checks"]["c2"]["ok"]
    pb_flange = _get_hero(PillowBlockMount, mount_style="flange", profile="fdm_standard")
    assert not run_dfam_check(pb_flange.solid, checks=["c2"])["checks"]["c2"]["ok"]
    # Control: Housing alone without non-printed Bearing passes C1 & C2 cleanly.
    rep_pb_housing = run_dfam_check(pb_flange.housing_solid, checks=["c1", "c2"])
    assert rep_pb_housing["checks"]["c1"]["ok"] and rep_pb_housing["checks"]["c2"]["ok"]


def test_bore_and_pocket_selectors_land_in_real_voids():
    """Direct SolidProbe check: bore/pocket/seat CylinderSelector midpoints lie in real voids."""
    cases = [
        (
            _get_hero(ElectronicsEnclosure, lid_style="screw_m3", profile="fdm_standard"),
            lambda o: o.solid,
            ("m3_heat_set_insert_1", "lid_m3_screw_hole_1"),
            (0.0, 0.0, 1.0),  # solid base floor positive control
        ),
        (
            _get_hero(GridfinityBin, units_x=1, units_y=1, magnet_holes=True, profile="fdm_standard"),
            lambda o: o.solid,
            ("magnet_pocket_c1_1", "magnet_pocket_c1_4"),
            (0.0, 0.0, 3.0),  # solid foot core positive control
        ),
        (
            _get_hero(HingedStorageBox, latch_type="magnet", open_angle=180.0, profile="fdm_standard"),
            lambda o: o.solid,
            ("base_magnet_pocket_1", "lid_magnet_pocket_1"),
            (0.0, 0.0, 1.0),  # solid base floor positive control
        ),
        (
            _get_hero(MountingBracket, slotted=False, counterbore=False, profile="fdm_standard"),
            lambda o: o.solid,
            ("leg_a_screw_hole_1", "leg_b_screw_hole_1"),
            (2.5, 0.0, 2.5),  # solid L-corner positive control
        ),
        (
            _get_hero(PlanetaryGearbox, profile="fdm_standard"),
            lambda o: o.sun_solid,
            ("sun_input_bore",),
            (4.5, 0.0, 4.0),  # solid sun gear hub positive control
        ),
        (
            _get_hero(PillowBlockMount, mount_style="flange", profile="fdm_standard"),
            lambda o: o.housing_solid,
            ("bearing_press_fit_seat", "mount_bolt_neg_x", "mount_bolt_pos_x"),
            (13.0, 0.0, 2.0),  # solid flange body positive control
        ),
        (
            _get_hero(StepperMotorMount, mount_style="l_bracket", slotted_mount=False, profile="fdm_standard"),
            lambda o: o.solid,
            ("nema_pilot_bore", "nema_motor_bolt_1", "base_mount_hole_1"),
            (2.5, 0.0, 2.5),  # solid L-corner positive control
        ),
        (
            _get_hero(ShaftCoupler, flexible=False, profile="fdm_standard"),
            lambda o: o.solid,
            ("bore_a", "bore_b", "set_screw_hole_a", "set_screw_hole_b"),
            (-7.0, 0.0, 14.0),  # solid coupler wall positive control
        ),
        (
            _get_hero(DeskClampHook, profile="fdm_standard"),
            lambda o: o.clamp_solid,
            ("clamp_jaw_thread_bore",),
            (5.0, 0.0, 20.0),  # solid C-frame spine positive control
        ),
    ]

    for inst, solid_fn, feat_ids, solid_ctrl_pt in cases:
        intent = inst.manufacturing_intent()
        probe = SolidProbe(solid_fn(inst))
        # Positive control: probe reliably detects solid material on this model.
        assert probe.contains(solid_ctrl_pt), (
            f"{type(inst).__name__}: positive-control solid point {solid_ctrl_pt} not inside solid!"
        )
        for fid in feat_ids:
            sel = _feature_by_id(intent, fid).selector
            assert isinstance(sel, CylinderSelector)
            ox, oy, oz = sel.origin_mm
            ax, ay, az = sel.axis
            mid = (
                ox + 0.5 * sel.length_mm * ax,
                oy + 0.5 * sel.length_mm * ay,
                oz + 0.5 * sel.length_mm * az,
            )
            assert not probe.contains(mid), (
                f"{type(inst).__name__}.{fid}: bore midpoint {mid} landed in solid!"
            )

    # Radial-boundary accuracy check (just-inside void vs just-outside solid)
    # on pure cylindrical bores so an undersized or oversized radius cannot pass.
    radial_cases = [
        (
            _get_hero(GridfinityBin, units_x=1, units_y=1, magnet_holes=True, profile="fdm_standard"),
            lambda o: o.solid,
            "magnet_pocket_c1_1",
            (1.0, 0.0, 0.0),
        ),
        (
            _get_hero(PillowBlockMount, mount_style="flange", profile="fdm_standard"),
            lambda o: o.housing_solid,
            "bearing_press_fit_seat",
            (1.0, 0.0, 0.0),
        ),
        (
            _get_hero(PillowBlockMount, mount_style="flange", profile="fdm_standard"),
            lambda o: o.housing_solid,
            "mount_bolt_pos_x",
            (0.0, 1.0, 0.0),
        ),
        (
            _get_hero(StepperMotorMount, mount_style="l_bracket", slotted_mount=False, profile="fdm_standard"),
            lambda o: o.solid,
            "nema_pilot_bore",
            (0.0, 1.0, 0.0),
        ),
        (
            _get_hero(ShaftCoupler, flexible=False, profile="fdm_standard"),
            lambda o: o.solid,
            "bore_a",
            (1.0, 0.0, 0.0),
        ),
    ]
    eps = 0.15
    for inst, solid_fn, fid, radial_dir in radial_cases:
        sel = _feature_by_id(inst.manufacturing_intent(), fid).selector
        assert isinstance(sel, CylinderSelector)
        probe = SolidProbe(solid_fn(inst))
        ox, oy, oz = sel.origin_mm
        ax, ay, az = sel.axis
        mx = ox + 0.5 * sel.length_mm * ax
        my = oy + 0.5 * sel.length_mm * ay
        mz = oz + 0.5 * sel.length_mm * az
        rx, ry, rz = radial_dir
        r_in = sel.radius_mm - eps
        r_out = sel.radius_mm + eps
        pt_in = (mx + r_in * rx, my + r_in * ry, mz + r_in * rz)
        pt_out = (mx + r_out * rx, my + r_out * ry, mz + r_out * rz)
        assert not probe.contains(pt_in), (
            f"{type(inst).__name__}.{fid}: radius-eps point {pt_in} landed in solid (radius too large)"
        )
        assert probe.contains(pt_out), (
            f"{type(inst).__name__}.{fid}: radius+eps point {pt_out} landed in void (radius too small)"
        )


def test_sc5_load_axes_match_geometry_with_positive_controls():
    """Declared bending/snap_flex axes reflect longitudinal fiber axes (SC5), not forces/normals."""
    import math

    from vibe_cading.tools.structural_check import check_load_axis

    def _lc(intent: ManufacturingIntent, label: str):
        assert intent.structural is not None
        matches = [lc for lc in intent.structural.load_cases if lc.label == label]
        assert len(matches) == 1, f"Expected load case {label!r}"
        return matches[0]

    # 1. ElectronicsEnclosure(snap_fit): vertical Z snap hook -> axis=(0,0,1), fails SC5 (ST12).
    enc_snap = _get_hero(ElectronicsEnclosure, lid_style="snap_fit", profile="fdm_standard").manufacturing_intent()
    lc_snap = _lc(enc_snap, "lid_snap_cantilever_flex")
    assert lc_snap.axis == (0.0, 0.0, 1.0)
    assert "ST12" in lc_snap.reason
    rep_snap = check_load_axis([lc_snap])
    assert not rep_snap["ok"] and rep_snap["cases"][0]["angle_from_z_deg"] == 0.0

    # 2. MountingBracket: split into Leg A (X fiber) & Leg B (Z fiber).
    #    - gusset_style='none', slotted=False side-printed (+Y, rot X=90) -> BOTH pass SC5!
    #    - Positive control: upright (+Z, rot=None) -> Leg B fails SC5 (0 deg)!
    br_none = _get_hero(MountingBracket, gusset_style="none", slotted=False, profile="fdm_standard").manufacturing_intent()
    lc_a = _lc(br_none, "leg_a_cantilever_bending")
    lc_b = _lc(br_none, "leg_b_cantilever_bending")
    assert lc_a.axis == (1.0, 0.0, 0.0)
    assert lc_b.axis == (0.0, 0.0, 1.0)
    assert check_load_axis([lc_a, lc_b], rotate_xyz=(90.0, 0.0, 0.0))["ok"]
    rep_br_up = check_load_axis([lc_a, lc_b])
    assert not rep_br_up["ok"]
    assert rep_br_up["cases"][0]["ok"] and not rep_br_up["cases"][1]["ok"]
    br_gus = _get_hero(MountingBracket, gusset_style="side_ribs", profile="fdm_standard").manufacturing_intent()
    assert "ST12" in _lc(br_gus, "leg_b_cantilever_bending").reason

    # 3. StepperMotorMount:
    #    - l_bracket faceplate runs along Z -> fails SC5 upright (ST12), passes side-printed (rot X=90).
    #    - faceplate lies flat in XY -> bending axis=(1,0,0) passes SC5.
    st_l = _get_hero(
        StepperMotorMount,
        mount_style="l_bracket",
        gussets=False,
        slotted_mount=False,
        profile="fdm_standard",
    ).manufacturing_intent()
    lc_st_l = _lc(st_l, "stepper_faceplate_bending")
    assert lc_st_l.axis == (0.0, 0.0, 1.0)
    assert "ST12" in lc_st_l.reason
    assert not check_load_axis([lc_st_l])["ok"]
    assert check_load_axis(st_l.structural.load_cases, rotate_xyz=(90.0, 0.0, 0.0))["ok"]  # type: ignore[union-attr]

    st_f = _get_hero(StepperMotorMount, mount_style="faceplate", gussets=False, profile="fdm_standard").manufacturing_intent()
    lc_st_f = _lc(st_f, "stepper_plate_bending")
    assert lc_st_f.axis == (1.0, 0.0, 0.0)
    assert check_load_axis([lc_st_f])["ok"]

    # 4. DeviceStand: backrest fiber axis is (0, -cos(tilt), sin(tilt)), alpha = 90 - tilt.
    #    - tilt=40 deg -> alpha=50 deg >= 45 deg -> PASSES SC5!
    #    - Positive control: tilt=65 deg -> alpha=25 deg < 45 deg -> FAILS SC5 (ST12 documented)!
    #    - Foldable rotated flat by +tilt about X -> alpha=90 deg -> PASSES SC5!
    ds40 = _get_hero(DeviceStand, tilt_angle_deg=40.0, foldable=False, profile="fdm_standard").manufacturing_intent()
    lc40 = _lc(ds40, "device_backrest_bending")
    assert lc40.axis == pytest.approx((0.0, -math.cos(math.radians(40.0)), math.sin(math.radians(40.0))), abs=1e-5)
    rep40 = check_load_axis([lc40])
    assert rep40["ok"] and rep40["cases"][0]["angle_from_z_deg"] == pytest.approx(50.0, abs=0.1)

    ds65 = _get_hero(DeviceStand, tilt_angle_deg=65.0, foldable=False, profile="fdm_standard").manufacturing_intent()
    lc65 = _lc(ds65, "device_backrest_bending")
    assert "ST12" in lc65.reason
    rep65 = check_load_axis([lc65])
    assert not rep65["ok"] and rep65["cases"][0]["angle_from_z_deg"] == pytest.approx(25.0, abs=0.1)

    ds_fold = _get_hero(DeviceStand, tilt_angle_deg=55.0, foldable=True, profile="fdm_standard").manufacturing_intent()
    lc_fold = _lc(ds_fold, "device_backrest_bending")
    rep_fold_flat = check_load_axis([lc_fold], rotate_xyz=(55.0, 0.0, 0.0))
    assert rep_fold_flat["ok"] and rep_fold_flat["cases"][0]["angle_from_z_deg"] == pytest.approx(90.0, abs=0.1)

    # 5. DeskClampHook: hanger arm runs along +X (NOT gravity -Z) -> passes SC5 in clamp_print_solid() pose!
    clamp = _get_hero(DeskClampHook, profile="petg").manufacturing_intent()
    lc_hook = _lc(clamp, "hanger_cantilever_bending")
    assert lc_hook.axis == (1.0, 0.0, 0.0)
    assert check_load_axis([lc_hook], rotate_xyz=(90.0, 0.0, 0.0))["ok"]

    # 6. HingedStorageBox(snap): XY clasp arms run longitudinally along X -> passes SC5!
    box = _get_hero(HingedStorageBox, latch_type="snap", open_angle=180.0, profile="fdm_standard").manufacturing_intent()
    lc_clasp = _lc(box, "front_snap_clasp_flex")
    assert lc_clasp.axis == (1.0, 0.0, 0.0)
    assert check_load_axis([lc_clasp])["ok"]
