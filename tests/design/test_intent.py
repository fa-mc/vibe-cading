# SPDX-License-Identifier: Apache-2.0

"""Unit tests for :mod:`vibe_cading.design.intent` and :func:`get_manufacturing_intent`."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from vibe_cading.design import (
    BBoxSelector,
    BodySelector,
    BodySpec,
    CylinderSelector,
    DesignAssumptions,
    FeatureConstraint,
    FeatureIntent,
    FitGradeSpec,
    GeometryRef,
    INTENT_SCHEMA_VERSION,
    IntentValidationError,
    LayerHeightRange,
    LoadCase,
    ManufacturingIntent,
    ManufacturingIntentProtocol,
    MaterialExclusion,
    MaterialIntent,
    MaterialRecommendation,
    OrientationCandidate,
    OrientationIntent,
    PartIdentity,
    PlaneFaceSelector,
    PostProcessingStep,
    PrinterGates,
    Provenance,
    RegionRequirement,
    ReinforcedRegion,
    ServiceEnvironment,
    SlicingHints,
    StructuralIntent,
    SupportHint,
    ToleranceContract,
    ToleranceGradesSpec,
    WholePartSelector,
    discover_intent,
    embed_intent_in_step_file,
    embed_intent_in_step_text,
    extract_intent_from_step_file,
    extract_intent_from_step_text,
    get_manufacturing_intent,
    manufacturing_intent_json_schema,
    read_intent_file,
    sidecar_path_for,
    slugify_part_name,
    synthesize_intent,
    write_intent_sidecar,
)
from vibe_cading.print_settings import get_profile

_REPO_ROOT = Path(__file__).resolve().parents[2]
_VALID_SHA256 = "0123456789abcdef" * 4

_MINIMAL_STEP = """\
ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('Test Part'),'2;1');
FILE_NAME('test.step','2026-12-21T00:00:00',('Author'),('Org'),'OCCT','vibe-cading','');
FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));
ENDSEC;
DATA;
#1=APPLICATION_CONTEXT('automotive design');
ENDSEC;
END-ISO-10303-21;
"""


def _full_sample_intent() -> ManufacturingIntent:
    return ManufacturingIntent(
        part=PartIdentity(
            name="arrma_223s_esc_mount",
            title="Arrma Vorteks 223S ESC Mount",
            summary="Chassis plate carrying BLX185 ESC and receiver box.",
            tags=("rc", "mount", "structural"),
            bodies=(
                BodySpec(id="plate", name="esc_plate", role="structural"),
                BodySpec(
                    id="bumper",
                    name="tpu_bumper",
                    role="flexible",
                    material_override=MaterialIntent(
                        recommended=(
                            MaterialRecommendation(
                                family="TPU",
                                grade_hint="95A",
                                strength="must",
                                reason="Impact absorption skirt",
                            ),
                        ),
                    ),
                ),
            ),
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=(-42.0, -28.0, 0.0),
            bbox_max_mm=(42.0, 28.0, 7.0),
            body_count=2,
            source_format="3mf",
            source_sha256=_VALID_SHA256,
        ),
        tolerances=ToleranceContract(
            baked_in=True,
            process="fdm",
            profile_name="petg",
            applied=True,
            grades=ToleranceGradesSpec(
                free=FitGradeSpec(radial_mm=0.20, axial_mm=0.25, slot_mm=0.0),
                slip=FitGradeSpec(radial_mm=0.15, axial_mm=0.25, slot_mm=0.15),
                press=FitGradeSpec(radial_mm=0.06, axial_mm=0.25, slot_mm=0.0),
            ),
            design_assumptions=DesignAssumptions(
                nozzle_mm=0.40,
                line_width_mm=0.45,
                layer_height_mm=0.20,
                max_overhang_deg=45.0,
                max_bridge_mm=10.0,
            ),
            xy_compensation_policy="preserve_zero",
            elephant_foot_relief_modeled=True,
        ),
        environment=ServiceEnvironment(
            service_temp_continuous_c=45.0,
            service_temp_peak_c=65.0,
            load_type="impact",
            uv_outdoor=True,
            moisture_exposure="splash",
            chemical_exposure=("none",),
            flex_required=False,
        ),
        material=MaterialIntent(
            recommended=(
                MaterialRecommendation(
                    family="PETG",
                    strength="prefer",
                    reason="Survives 65C peak ESC heat without enclosure.",
                    rule_ref="material-selection:MAT1",
                ),
                MaterialRecommendation(
                    family="ASA",
                    strength="prefer",
                    reason="Higher thermal margin in enclosed printer.",
                ),
            ),
            excluded=(
                MaterialExclusion(
                    family="PLA",
                    strength="forbid",
                    reason="Softens near 55C ESC heat and creeps under preload.",
                    rule_ref="material-selection:MAT1,MAT2",
                ),
            ),
            printer_gates=PrinterGates(
                nozzle_hardness="brass",
                enclosure_required=False,
                ventilation_required=False,
                drying_recommended=True,
            ),
        ),
        orientation=OrientationIntent(
            candidates=(
                OrientationCandidate(
                    up_axis=(0.0, 0.0, 1.0),
                    bed_face=PlaneFaceSelector(
                        point_mm=(0.0, 0.0, 0.0),
                        normal=(0.0, 0.0, -1.0),
                        tolerance_mm=0.2,
                    ),
                    strength="must",
                    reason="Flat on chassis face for XY bending stiffness.",
                    rule_ref="dfam-fdm:O1",
                ),
            ),
            allow_auto_reorient=False,
            adhesion_hint="none",
        ),
        structural=StructuralIntent(
            safety_factor=3.0,
            min_wall_thickness_mm=1.8,
            min_wall_loops=4,
            min_top_bottom_thickness_mm=1.2,
            min_infill_pct=30.0,
            preferred_infill_patterns=("gyroid", "cubic"),
            load_cases=(
                LoadCase(
                    label="chassis_bending",
                    kind="bending",
                    axis=(1.0, 0.0, 0.0),
                    duty="impact",
                    reason="Maximize continuous XY outer perimeter fibers.",
                    rule_ref="structural-integrity:ST1",
                ),
            ),
            reinforced_regions=(
                ReinforcedRegion(
                    label="rear_boss",
                    selector=CylinderSelector(
                        origin_mm=(-30.0, 0.0, 0.0),
                        axis=(0.0, 0.0, 1.0),
                        radius_mm=7.0,
                        length_mm=7.0,
                        margin_mm=0.5,
                    ),
                    requirement=RegionRequirement(min_wall_loops=6, min_infill_pct=100.0),
                    reason="Resists bolt clamp preload.",
                    strength="prefer",
                ),
            ),
        ),
        features=(
            FeatureIntent(
                id="m3_bore_fl",
                label="Front-left M3 bore",
                kind="screw_hole",
                fit_grade="free",
                selector=BBoxSelector(min_mm=(28.0, 16.0, 0.0), max_mm=(32.0, 20.0, 7.0)),
                constraints=(
                    FeatureConstraint(
                        rule="no_supports",
                        strength="must",
                        reason="Sacrificial bridge is support-free.",
                    ),
                    FeatureConstraint(
                        rule="extra_perimeters",
                        value=5,
                        strength="prefer",
                        reason="Stronger bolt boss walls.",
                    ),
                ),
            ),
            FeatureIntent(
                id="bumper_body",
                label="Flexible skirt",
                kind="cosmetic_surface",
                selector=BodySelector(name="tpu_bumper"),
                constraints=(
                    FeatureConstraint(
                        rule="slow_speed",
                        value=30.0,
                        strength="prefer",
                        reason="Cleaner TPU extrusion.",
                    ),
                ),
            ),
        ),
        slicing_hints=SlicingHints(
            max_nozzle_mm=0.60,
            layer_height_mm=LayerHeightRange(min_mm=0.16, target_mm=0.20, max_mm=0.24),
            supports=SupportHint(
                policy="none",
                type="auto",
                interface_material=None,
                reason="Designed support-free.",
            ),
            seam_policy="avoid_mating_surfaces",
            wall_generator="arachne",
            wall_order="inner_outer",
            cooling_note="Moderate PETG cooling (30-50%).",
        ),
        post_processing=(
            PostProcessingStep(
                kind="drill_sacrificial_bridge",
                description="Clear 0.2 mm sacrificial counterbore bridge with 3.2 mm bit.",
                z_mm=3.2,
                selector=WholePartSelector(),
            ),
        ),
        provenance=Provenance(
            generator="vibe-cading",
            generator_version="0.14.1",
            model_fqn="vibe_cading.rc.arrma_223s_esc_mount.Arrma223sEscMount",
            preset_id="arrma_223s_esc_mount",
            params_sha256=_VALID_SHA256,
            notes="Print flat on Z=0.",
        ),
        extensions=(("x-vibe-cading", {"custom_flag": True, "score": 42}),),
    )


def test_full_intent_json_roundtrip():
    original = _full_sample_intent()
    raw_dict = original.to_dict()
    assert raw_dict["schema_version"] == INTENT_SCHEMA_VERSION
    assert raw_dict["coordinate_frame"] == "cad_z_up_mm"
    assert raw_dict["extensions"] == {"x-vibe-cading": {"custom_flag": True, "score": 42}}

    encoded = original.to_json()
    rehydrated = ManufacturingIntent.from_json(encoded)
    assert rehydrated == original
    assert rehydrated.to_dict() == raw_dict


def test_static_json_schema_file_matches_generator():
    schema_path = (
        _REPO_ROOT
        / "vibe_cading"
        / "design"
        / "schemas"
        / "manufacturing_intent_v1.schema.json"
    )
    assert schema_path.is_file(), f"Missing static schema artifact at {schema_path}"
    on_disk = json.loads(schema_path.read_text(encoding="utf-8"))
    generated = manufacturing_intent_json_schema()
    assert on_disk == generated
    assert generated["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert generated["additionalProperties"] is False
    assert set(generated["required"]) == {
        "schema_version",
        "coordinate_frame",
        "part",
        "tolerances",
    }

    # If jsonschema is installed, validate both positive and negative controls against Draft 2020-12.
    try:
        import jsonschema
    except ImportError:
        return
    validator = jsonschema.Draft202012Validator(on_disk)
    validator.check_schema(on_disk)
    sample_dict = _full_sample_intent().to_dict()
    validator.validate(sample_dict)
    bad = dict(sample_dict)
    bad["unexpected"] = True
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(bad)


def test_validation_rejects_malformed_inputs():
    # Bad schema version
    with pytest.raises(IntentValidationError, match="schema_version"):
        ManufacturingIntent(
            part=PartIdentity(name="ok_part"),
            tolerances=ToleranceContract(),
            schema_version="2.0",
        )

    # Bad part slug
    with pytest.raises(IntentValidationError, match="part.name"):
        PartIdentity(name="Bad Part Name!")

    # Bool-as-int / non-finite traps
    with pytest.raises(IntentValidationError):
        FitGradeSpec(radial_mm=True, axial_mm=0.2)  # type: ignore[arg-type]
    with pytest.raises(IntentValidationError):
        FitGradeSpec(radial_mm=math.nan, axial_mm=0.2)
    with pytest.raises(IntentValidationError):
        StructuralIntent(min_wall_loops=True)  # type: ignore[arg-type]

    # Zero-vector axis/normal
    with pytest.raises(IntentValidationError, match="non-zero"):
        CylinderSelector(origin_mm=(0, 0, 0), axis=(0, 0, 0), radius_mm=2.0, length_mm=5.0)
    with pytest.raises(IntentValidationError, match="non-zero"):
        PlaneFaceSelector(point_mm=(0, 0, 0), normal=(0, 0, 0))

    # Inverted bbox & layer heights
    with pytest.raises(IntentValidationError, match="min_mm"):
        BBoxSelector(min_mm=(5.0, 0.0, 0.0), max_mm=(1.0, 2.0, 3.0))
    with pytest.raises(IntentValidationError, match="layer_height_mm"):
        LayerHeightRange(min_mm=0.24, target_mm=0.20, max_mm=0.16)

    # Peak temp < continuous temp
    with pytest.raises(IntentValidationError, match="service_temp_peak_c"):
        ServiceEnvironment(service_temp_continuous_c=70.0, service_temp_peak_c=50.0)

    # Unknown top-level key rejected by from_dict
    base = _full_sample_intent().to_dict()
    base["unexpected_field"] = 123
    with pytest.raises(IntentValidationError, match="unexpected key"):
        ManufacturingIntent.from_dict(base)

    # Non-x- extension key rejected
    with pytest.raises(IntentValidationError, match="Extension key"):
        ManufacturingIntent(
            part=PartIdentity(name="ok_part"),
            tolerances=ToleranceContract(),
            extensions=(("custom", {"a": 1}),),
        )

    # Duplicate feature IDs rejected
    feat = FeatureIntent(
        id="dup",
        label="Bore",
        kind="mating_bore",
        selector=WholePartSelector(),
    )
    with pytest.raises(IntentValidationError, match="Duplicate feature id"):
        ManufacturingIntent(
            part=PartIdentity(name="ok_part"),
            tolerances=ToleranceContract(),
            features=(feat, feat),
        )


def test_step_comment_embed_extract_and_adversarial_escaping(tmp_path):
    """Verify STEP embedding escapes '*/' and survives 'DATA;' inside JSON strings."""
    tricky = ManufacturingIntent(
        part=PartIdentity(
            name="tricky_part",
            summary="Edge case: contains */ and MANUFACTURING_INTENT_V1_END */ and \nDATA;\n inside text!",
        ),
        tolerances=ToleranceContract.from_profile(get_profile("fdm_standard"), applied=True),
        provenance=Provenance(notes="Keep */ escaped; never break on DATA; line"),
    )

    embedded = embed_intent_in_step_text(_MINIMAL_STEP, tricky)
    # Raw embedded comment payload MUST NOT contain an unescaped closing '*/' before the sentinel end.
    header_part, _sep, _rest = embedded.partition("\nDATA;\n")
    assert header_part.count("*/") == 1, "Unescaped '*/' leaked into STEP comment!"
    assert r"\u002a/" in header_part

    extracted = extract_intent_from_step_text(embedded)
    assert extracted == tricky

    # Idempotency: re-embedding replaces the existing block cleanly without duplicating it.
    updated = ManufacturingIntent(
        part=PartIdentity(name="tricky_part", summary="Updated summary"),
        tolerances=tricky.tolerances,
    )
    re_embedded = embed_intent_in_step_text(embedded, updated)
    assert re_embedded.count("MANUFACTURING_INTENT_V1_BEGIN") == 1
    assert extract_intent_from_step_text(re_embedded) == updated

    # File streaming round-trip + bare STEP returns None.
    bare_path = tmp_path / "bare.step"
    bare_path.write_text(_MINIMAL_STEP, encoding="utf-8")
    assert extract_intent_from_step_file(bare_path) is None

    embed_intent_in_step_file(bare_path, tricky)
    assert extract_intent_from_step_file(bare_path) == tricky


def test_sidecar_and_discovery_precedence(tmp_path):
    """Discovery precedence: explicit > sibling .intent.json > embedded STEP."""
    embedded_intent = ManufacturingIntent(
        part=PartIdentity(name="part_a", summary="from embedded step"),
        tolerances=ToleranceContract(),
    )
    sidecar_intent = ManufacturingIntent(
        part=PartIdentity(name="part_a", summary="from sidecar"),
        tolerances=ToleranceContract(),
    )
    explicit_intent = ManufacturingIntent(
        part=PartIdentity(name="part_a", summary="from explicit path"),
        tolerances=ToleranceContract(),
    )

    step_path = tmp_path / "demo.step"
    step_path.write_text(embed_intent_in_step_text(_MINIMAL_STEP, embedded_intent), encoding="utf-8")

    # 1. No sidecar -> reads embedded STEP intent.
    found = discover_intent(step_path)
    assert found == embedded_intent

    # 2. Sibling sidecar overrides embedded STEP.
    sc_path = write_intent_sidecar(sidecar_path_for(step_path), sidecar_intent)
    assert read_intent_file(sc_path) == sidecar_intent
    assert discover_intent(step_path) == sidecar_intent

    # 3. Explicit path overrides sidecar.
    exp_path = write_intent_sidecar(tmp_path / "override.json", explicit_intent)
    assert discover_intent(step_path, explicit_intent_path=exp_path) == explicit_intent

    # 4. Explicit missing path raises FileNotFoundError.
    with pytest.raises(FileNotFoundError):
        discover_intent(step_path, explicit_intent_path=tmp_path / "missing.json")


def test_protocol_and_synthesize_intent_merge():
    declared = _full_sample_intent()

    class _AttrModel:
        MANUFACTURING_INTENT = declared

    class _MethodModel:
        def manufacturing_intent(self) -> ManufacturingIntent:
            return declared

    class _BadModel:
        def manufacturing_intent(self) -> str:
            return "not-an-intent"

    class _PlainModel:
        pass

    assert get_manufacturing_intent(_AttrModel()) == declared
    m = _MethodModel()
    assert isinstance(m, ManufacturingIntentProtocol)
    assert get_manufacturing_intent(m) == declared
    assert get_manufacturing_intent(_PlainModel()) is None
    with pytest.raises(TypeError, match="ManufacturingIntent"):
        get_manufacturing_intent(_BadModel())

    # Synthesize baseline when model declares nothing.
    prof = get_profile("fdm_standard")
    baseline = synthesize_intent(
        declared=None,
        part_name="LegoTechnicBeam",
        bbox_mm=((0.0, -3.9, 0.0), (40.0, 3.9, 7.8)),
        body_count=1,
        source_format="3mf",
        profile_name=prof.name,
        profile_applied=True,
        profile_grades=prof,
        model_fqn="vibe_cading.lego.technic_beam.LegoTechnicBeam",
    )
    assert baseline.part.name == slugify_part_name("LegoTechnicBeam")
    assert baseline.tolerances.baked_in is True
    assert baseline.tolerances.profile_name == "fdm_standard"
    assert baseline.tolerances.grades is not None
    assert baseline.tolerances.grades.free.radial_mm == pytest.approx(0.15)
    assert baseline.geometry_ref is not None
    assert baseline.geometry_ref.bbox_max_mm == (40.0, 3.9, 7.8)

    # Synthesize merge preserves author environment/material/features while updating runtime bbox/profile.
    merged = synthesize_intent(
        declared=declared,
        part_name="ignored_when_declared",
        bbox_mm=((-10.0, -10.0, 0.0), (10.0, 10.0, 5.0)),
        body_count=2,
        source_format="3mf",
        profile_name="fdm_standard",
        profile_applied=True,
        profile_grades=prof,
        generator_version="0.13.2",
    )
    assert merged.part == declared.part
    assert merged.material == declared.material
    assert merged.features == declared.features
    assert merged.tolerances.profile_name == "fdm_standard"
    assert merged.tolerances.elephant_foot_relief_modeled is True
    assert merged.geometry_ref is not None
    assert merged.geometry_ref.bbox_max_mm == (10.0, 10.0, 5.0)


def test_intent_module_imports_zero_cad_kernels():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_REPO_ROOT)
    code = (
        "import sys; "
        "import vibe_cading.design.intent; "
        "import vibe_cading.design.protocol; "
        "bad = [m for m in sys.modules if m.split('.')[0] in ('OCP','cadquery','build123d','trimesh','manifold3d')]; "
        "assert not bad, f'Forbidden kernel modules loaded: {bad}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
