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
            bbox_min_mm=(-42.123456, -28.0, 0.0),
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
            preferred_infill_patterns=("gyroid", "crosshatch", "lightning"),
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
            scarf_seam="forbid",
            wall_generator="arachne",
            wall_order="inner_outer",
            max_volumetric_speed_mm3_s=3.0,
            avoid_crossing_walls=True,
            print_sequence="by_object",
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
    on_disk_text = schema_path.read_text(encoding="utf-8")
    on_disk = json.loads(on_disk_text)
    generated = manufacturing_intent_json_schema()
    assert on_disk_text == json.dumps(generated, indent=2) + "\n"
    assert on_disk == generated
    assert generated["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert generated["additionalProperties"] is False
    assert set(generated["required"]) == {
        "schema_version",
        "coordinate_frame",
        "part",
        "tolerances",
    }

    # Enforce hard Draft 2020-12 check when VIBE_REQUIRE_JSONSCHEMA=1 (CI [mcp] step)
    # or whenever jsonschema is installed locally.
    if os.getenv("VIBE_REQUIRE_JSONSCHEMA") == "1":
        import jsonschema
    else:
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

    # New SlicingHints fields reject invalid types, non-positive speeds, and unknown enums
    with pytest.raises(IntentValidationError, match="max_volumetric_speed_mm3_s"):
        SlicingHints(max_volumetric_speed_mm3_s=0.0)
    with pytest.raises(IntentValidationError, match="max_volumetric_speed_mm3_s"):
        SlicingHints(max_volumetric_speed_mm3_s=-2.5)
    with pytest.raises(IntentValidationError, match="max_volumetric_speed_mm3_s"):
        SlicingHints(max_volumetric_speed_mm3_s=True)  # type: ignore[arg-type]
    with pytest.raises(IntentValidationError, match="max_volumetric_speed_mm3_s"):
        SlicingHints(max_volumetric_speed_mm3_s=math.nan)
    with pytest.raises(IntentValidationError, match="avoid_crossing_walls"):
        SlicingHints(avoid_crossing_walls="yes")  # type: ignore[arg-type]
    with pytest.raises(IntentValidationError, match="print_sequence"):
        SlicingHints(print_sequence="parallel")  # type: ignore[arg-type]
    with pytest.raises(IntentValidationError, match="scarf_seam"):
        SlicingHints(scarf_seam="always")  # type: ignore[arg-type]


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

    # Synthesize baseline when model declares nothing (including source_sha256 & multi-profile list).
    prof = get_profile("fdm_standard")
    petg_prof = get_profile("petg")
    baseline = synthesize_intent(
        declared=None,
        part_name="LegoTechnicBeam",
        bbox_mm=((0.0, -3.9, 0.0), (40.0, 3.9, 7.8)),
        body_count=1,
        source_format="3mf",
        source_sha256=_VALID_SHA256,
        profile_name=prof.name,
        profile_applied=True,
        profile_grades=prof,
        profiles_observed=(prof,),
        model_fqn="vibe_cading.lego.technic_beam.LegoTechnicBeam",
    )
    assert baseline.part.name == slugify_part_name("LegoTechnicBeam")
    assert baseline.tolerances.baked_in is True
    assert baseline.tolerances.profile_name == "fdm_standard"
    assert baseline.tolerances.grades is not None
    assert baseline.tolerances.grades.free.radial_mm == pytest.approx(0.15)
    assert baseline.geometry_ref is not None
    assert baseline.geometry_ref.bbox_max_mm == (40.0, 3.9, 7.8)
    assert baseline.geometry_ref.source_sha256 == _VALID_SHA256
    # Single observed profile (or duplicated identical reads) does not clutter extensions.
    assert baseline.extensions == ()
    dup_only = synthesize_intent(
        declared=None,
        part_name="LegoTechnicBeam",
        profile_name=prof.name,
        profile_applied=True,
        profile_grades=prof,
        profiles_observed=(prof, prof),
    )
    assert dup_only.extensions == ()

    # Synthesize merge preserves author environment/material/features/extensions while updating runtime facts.
    alt_sha = "abcdef0123456789" * 4
    merged = synthesize_intent(
        declared=declared,
        part_name="ignored_when_declared",
        bbox_mm=((-10.0, -10.0, 0.0), (10.0, 10.0, 5.0)),
        body_count=2,
        source_format="3mf",
        source_sha256=alt_sha,
        profile_name="fdm_standard",
        profile_applied=True,
        profile_grades=prof,
        profiles_observed=(prof, petg_prof, prof),
        generator_version="0.18.1",
    )
    assert merged.part == declared.part
    assert merged.material == declared.material
    assert merged.features == declared.features
    assert merged.tolerances.profile_name == "fdm_standard"
    assert merged.tolerances.elephant_foot_relief_modeled is True
    assert merged.geometry_ref is not None
    assert merged.geometry_ref.bbox_max_mm == (10.0, 10.0, 5.0)
    assert merged.geometry_ref.source_sha256 == alt_sha
    ext_vibe = merged.extensions_dict()["x-vibe-cading"]
    assert ext_vibe["custom_flag"] is True
    assert ext_vibe["score"] == 42
    assert [p["name"] for p in ext_vibe["profiles_observed"]] == ["fdm_standard", "petg"]
    assert [p["process"] for p in ext_vibe["profiles_observed"]] == ["fdm", "fdm"]
    assert ext_vibe["profiles_observed"][1]["grades"]["free"]["radial_mm"] == pytest.approx(0.20)

    # source_sha256 also updates declared.geometry_ref even when bbox_mm is omitted.
    merged_sha_only = synthesize_intent(
        declared=declared,
        part_name="ignored",
        source_sha256=alt_sha,
    )
    assert merged_sha_only.geometry_ref is not None
    assert merged_sha_only.geometry_ref.source_sha256 == alt_sha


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


def test_tolerance_grades_from_profile_variants_and_exact_process_mapping():
    """from_profile handles *_mm dicts, radial/axial dicts, and ToleranceProfile objects."""
    from vibe_cading.print_settings import FitGrade, ToleranceProfile

    prof = get_profile("petg")
    grades_from_obj = ToleranceGradesSpec.from_profile(prof)
    # Must NOT raise KeyError when given a *_mm dict from to_dict().
    grades_from_mm = ToleranceGradesSpec.from_profile(grades_from_obj.to_dict())
    assert grades_from_mm == grades_from_obj

    # Plain radial/axial dict (without optional 'slot') also works.
    grades_from_plain = ToleranceGradesSpec.from_profile(
        {
            "free": {"radial": 0.20, "axial": 0.25},
            "slip": {"radial": 0.15, "axial": 0.25, "slot": 0.15},
            "press": {"radial": 0.06, "axial": 0.25},
        }
    )
    assert grades_from_plain == grades_from_obj

    # Process comes from ToleranceProfile.process (never hardcoded name sniffing).
    assert ToleranceContract.from_profile(get_profile("resin_precise")).process == "sla"
    assert ToleranceContract.from_profile(get_profile("cnc")).process == "cnc"
    assert ToleranceContract.from_profile(get_profile("fdm_standard")).process == "fdm"
    assert ToleranceContract.from_profile(get_profile("petg")).process == "fdm"

    custom_sla = ToleranceProfile(
        name="elegoo_saturn4__resin_tough",
        process="sla",
        free=FitGrade(0.05, 0.05),
        slip=FitGrade(0.03, 0.05),
        press=FitGrade(0.02, 0.05),
    )
    assert ToleranceContract.from_profile(custom_sla).process == "sla"
    assert (
        synthesize_intent(
            declared=None,
            part_name="mini_bracket",
            profile_name=custom_sla.name,
            profile_applied=True,
            profile_grades=custom_sla,
        ).tolerances.process
        == "sla"
    )

    custom_cnc = ToleranceProfile(
        name="haas_mini__al6061",
        process="cnc",
        free=FitGrade(0.02, 0.0),
        slip=FitGrade(0.01, 0.0),
        press=FitGrade(0.0, 0.0),
    )
    assert ToleranceContract.from_profile(custom_cnc).process == "cnc"
    assert (
        synthesize_intent(
            declared=None,
            part_name="al_plate",
            profile_name=custom_cnc.name,
            profile_applied=True,
            profile_grades=custom_cnc,
        ).tolerances.process
        == "cnc"
    )

    # Explicit profile_process kwarg works even when profile_grades is a plain dict or None.
    assert (
        synthesize_intent(
            declared=None,
            part_name="sls_clip",
            profile_name="formlabs_fuse1__pa12",
            profile_process="sls",
            profile_applied=False,
        ).tolerances.process
        == "sls"
    )

    # Profile names containing "cnc" or "resin" still honor their declared process="fdm".
    custom_user = ToleranceProfile(
        name="cnc_router_box__pla",
        process="fdm",
        free=FitGrade(0.15, 0.20),
        slip=FitGrade(0.05, 0.20),
        press=FitGrade(0.04, 0.20),
    )
    assert ToleranceContract.from_profile(custom_user).process == "fdm"
    resin_tray_user = ToleranceProfile(
        name="resin_tray__petg",
        process="fdm",
        free=FitGrade(0.20, 0.25),
        slip=FitGrade(0.15, 0.25),
        press=FitGrade(0.06, 0.25),
    )
    assert ToleranceContract.from_profile(resin_tray_user).process == "fdm"
    assert (
        synthesize_intent(
            declared=None,
            part_name="drip_tray",
            profile_name=resin_tray_user.name,
            profile_applied=True,
            profile_grades=resin_tray_user,
        ).tolerances.process
        == "fdm"
    )

    # Explicit process= kwarg overrides profile.process; mapping with/without process works.
    assert ToleranceContract.from_profile(custom_sla, process="other").process == "other"
    assert ToleranceContract.from_profile(None).process == "fdm"
    assert (
        ToleranceContract.from_profile(
            {
                "name": "mapped_sls",
                "process": "sls",
                "free": {"radial": 0.1, "axial": 0.1},
                "slip": {"radial": 0.05, "axial": 0.1},
                "press": {"radial": 0.02, "axial": 0.1},
            }
        ).process
        == "sls"
    )
    assert (
        ToleranceContract.from_profile(
            {
                "free": {"radial": 0.1, "axial": 0.1},
                "slip": {"radial": 0.05, "axial": 0.1},
                "press": {"radial": 0.02, "axial": 0.1},
            }
        ).process
        == "fdm"
    )

    # Invalid process on profile, kwarg, or synthesize_intent raises IntentValidationError.
    with pytest.raises(IntentValidationError, match="tolerances.process"):
        ToleranceContract.from_profile(custom_sla, process="laser")  # type: ignore[arg-type]
    with pytest.raises(IntentValidationError, match="tolerances.process"):
        ToleranceContract.from_profile(
            {
                "process": "laser",
                "free": {"radial": 0.1, "axial": 0.1},
                "slip": {"radial": 0.05, "axial": 0.1},
                "press": {"radial": 0.02, "axial": 0.1},
            }
        )
    with pytest.raises(IntentValidationError, match="tolerances.process"):
        synthesize_intent(
            declared=None,
            part_name="bad_proc",
            profile_name="x",
            profile_process="laser",  # type: ignore[arg-type]
        )
    # Explicit null process in raw mapping is rejected uniformly across all entry points.
    null_proc_map = {
        "process": None,
        "free": {"radial": 0.1, "axial": 0.1},
        "slip": {"radial": 0.05, "axial": 0.1},
        "press": {"radial": 0.02, "axial": 0.1},
    }
    with pytest.raises(IntentValidationError, match="tolerances.process"):
        ToleranceContract.from_profile(null_proc_map)
    with pytest.raises(IntentValidationError, match="tolerances.process"):
        synthesize_intent(
            declared=None,
            part_name="null_proc",
            profile_name="x",
            profile_grades=null_proc_map,
        )
    with pytest.raises(IntentValidationError, match="profiles_observed.process"):
        synthesize_intent(
            declared=None,
            part_name="null_obs",
            profile_name="x",
            profiles_observed=(
                {"name": "p1", "process": None, "grades": grades_from_obj.to_dict()},
                {"name": "p2", "process": "fdm", "grades": grades_from_obj.to_dict()},
            ),
        )

    # Multi-profile observed list preserves distinct process values.
    multi = synthesize_intent(
        declared=None,
        part_name="hybrid_part",
        profile_name=custom_sla.name,
        profile_applied=True,
        profile_grades=custom_sla,
        profiles_observed=(custom_sla, custom_cnc),
    )
    obs_multi = multi.extensions_dict()["x-vibe-cading"]["profiles_observed"]
    assert [(p["name"], p["process"]) for p in obs_multi] == [
        ("elegoo_saturn4__resin_tough", "sla"),
        ("haas_mini__al6061", "cnc"),
    ]

    # Bool coercion and missing keys must raise IntentValidationError (never float(True)=1.0 or KeyError).
    with pytest.raises(IntentValidationError):
        ToleranceGradesSpec.from_profile(
            {
                "free": {"radial": True, "axial": 0.2},
                "slip": {"radial": 0.1, "axial": 0.2},
                "press": {"radial": 0.05, "axial": 0.2},
            }
        )
    with pytest.raises(IntentValidationError, match="Missing required grade"):
        ToleranceGradesSpec.from_profile({"free": {"radial": 0.1, "axial": 0.2}})
    with pytest.raises(IntentValidationError, match="radial_mm"):
        ToleranceGradesSpec.from_profile(
            {
                "free": {"axial": 0.2},
                "slip": {"radial": 0.1, "axial": 0.2},
                "press": {"radial": 0.05, "axial": 0.2},
            }
        )


def test_json_schema_and_from_dict_strict_parity():
    """JSON Schema Draft 2020-12 and ManufacturingIntent.from_dict() agree on all edge cases."""
    import copy

    base = _full_sample_intent().to_dict()
    schema = manufacturing_intent_json_schema()

    if os.getenv("VIBE_REQUIRE_JSONSCHEMA") == "1":
        import jsonschema

        validator = jsonschema.Draft202012Validator(schema)
    else:
        try:
            import jsonschema

            validator = jsonschema.Draft202012Validator(schema)
        except ImportError:
            validator = None

    def _mutate(fn):
        copy_d = copy.deepcopy(base)
        fn(copy_d)
        return copy_d

    invalid_cases = [
        ("missing_coordinate_frame", _mutate(lambda d: d.pop("coordinate_frame"))),
        ("missing_baked_in", _mutate(lambda d: d["tolerances"].pop("baked_in"))),
        ("ws_part_tag", _mutate(lambda d: d["part"].__setitem__("tags", ["   "]))),
        ("ws_body_id", _mutate(lambda d: d["part"]["bodies"][0].__setitem__("id", "\t "))),
        ("ws_profile_name", _mutate(lambda d: d["tolerances"].__setitem__("profile_name", "  "))),
        ("ws_mat_reason", _mutate(lambda d: d["material"]["recommended"][0].__setitem__("reason", " \n "))),
        ("ws_prov_gen", _mutate(lambda d: d["provenance"].__setitem__("generator", "   "))),
        ("ws_feat_id", _mutate(lambda d: d["features"][0].__setitem__("id", "  "))),
        ("ws_pp_desc", _mutate(lambda d: d["post_processing"][0].__setitem__("description", "  "))),
        ("null_geometry_ref", _mutate(lambda d: d.__setitem__("geometry_ref", None))),
        ("null_environment", _mutate(lambda d: d.__setitem__("environment", None))),
        ("null_material", _mutate(lambda d: d.__setitem__("material", None))),
        ("null_orientation", _mutate(lambda d: d.__setitem__("orientation", None))),
        ("null_structural", _mutate(lambda d: d.__setitem__("structural", None))),
        ("null_slicing_hints", _mutate(lambda d: d.__setitem__("slicing_hints", None))),
        ("null_provenance", _mutate(lambda d: d.__setitem__("provenance", None))),
        ("null_extensions", _mutate(lambda d: d.__setitem__("extensions", None))),
        ("null_printer_gates", _mutate(lambda d: d["material"].__setitem__("printer_gates", None))),
        (
            "null_design_assumptions",
            _mutate(lambda d: d["tolerances"].__setitem__("design_assumptions", None)),
        ),
        (
            "null_region_min_loops",
            _mutate(
                lambda d: d["structural"]["reinforced_regions"][0]["requirement"].__setitem__(
                    "min_wall_loops", None
                )
            ),
        ),
        (
            "null_layer_height_min",
            _mutate(lambda d: d["slicing_hints"]["layer_height_mm"].__setitem__("min", None)),
        ),
        (
            "null_slicing_max_nozzle",
            _mutate(lambda d: d["slicing_hints"].__setitem__("max_nozzle_mm", None)),
        ),
        (
            "null_slicing_supports",
            _mutate(lambda d: d["slicing_hints"].__setitem__("supports", None)),
        ),
        (
            "null_slicing_seam",
            _mutate(lambda d: d["slicing_hints"].__setitem__("seam_policy", None)),
        ),
        (
            "null_pp_z_mm",
            _mutate(lambda d: d["post_processing"][0].__setitem__("z_mm", None)),
        ),
        (
            "null_pp_selector",
            _mutate(lambda d: d["post_processing"][0].__setitem__("selector", None)),
        ),
        ("null_prov_notes", _mutate(lambda d: d["provenance"].__setitem__("notes", None))),
    ]

    for label, payload in invalid_cases:
        with pytest.raises(IntentValidationError, match=r".+"):
            ManufacturingIntent.from_dict(payload)
        if validator is not None:
            errs = list(validator.iter_errors(payload))
            assert errs, f"JSON Schema unexpectedly accepted {label}"

    # Exhaustive automated recursive omit/null parity walk across EVERY field in base.
    if validator is not None:
        mismatches: list[tuple[tuple[str | int, ...], str, bool, bool]] = []

        def _walk(node: object, path: tuple[str | int, ...]) -> None:
            if isinstance(node, dict):
                for key in list(node.keys()):
                    for op in ("omit", "null"):
                        mutated = copy.deepcopy(base)
                        cur: object = mutated
                        for seg in path:
                            cur = cur[seg]  # type: ignore[index]
                        assert isinstance(cur, dict)
                        if op == "omit":
                            cur.pop(key)
                        else:
                            cur[key] = None
                        schema_ok = validator.is_valid(mutated)
                        try:
                            ManufacturingIntent.from_dict(mutated)
                            py_ok = True
                        except IntentValidationError:
                            py_ok = False
                        if py_ok != schema_ok:
                            mismatches.append((path + (key,), op, py_ok, schema_ok))
                    _walk(node[key], path + (key,))
            elif isinstance(node, list):
                for idx, item in enumerate(node):
                    _walk(item, path + (idx,))

        _walk(base, ())
        assert not mismatches, f"Python from_dict vs JSON Schema parity drift: {mismatches}"


def test_synthesize_intent_preserves_declared_tolerance_provenance():
    """Unread ambient runtime profile never corrupts declared baked-in or nominal contracts."""
    petg = get_profile("petg")
    fdm = get_profile("fdm_standard")

    # Case 1: Model declares baked-in PETG, but runtime saw zero profile reads (ambient fdm_standard).
    declared_baked = ManufacturingIntent(
        part=PartIdentity(name="petg_mount"),
        tolerances=ToleranceContract.from_profile(petg, baked_in=True, applied=True),
    )
    merged1 = synthesize_intent(
        declared=declared_baked,
        part_name="petg_mount",
        profile_name="fdm_standard",
        profile_applied=False,
        profile_grades=None,
    )
    assert merged1.tolerances.profile_name == "petg"
    assert merged1.tolerances.applied is True
    assert merged1.tolerances.grades == ToleranceGradesSpec.from_profile(petg)

    # Case 2: Model declares nominal CAD (baked_in=False), runtime saw profile_applied=True.
    declared_nominal = ManufacturingIntent(
        part=PartIdentity(name="nominal_bracket"),
        tolerances=ToleranceContract(
            baked_in=False,
            xy_compensation_policy="slicer_managed",
        ),
    )
    merged2 = synthesize_intent(
        declared=declared_nominal,
        part_name="nominal_bracket",
        profile_name="fdm_standard",
        profile_applied=True,
        profile_grades=fdm,
    )
    assert merged2.tolerances.baked_in is False
    assert merged2.tolerances.applied is False
    assert merged2.tolerances.profile_name is None
    assert merged2.tolerances.grades is None

    # Case 3: Runtime profile_name changed with profile_applied=True and profile_grades=None
    # must NOT retain stale declared grades from the previous profile.
    merged3 = synthesize_intent(
        declared=declared_baked,
        part_name="petg_mount",
        profile_name="fdm_standard",
        profile_applied=True,
        profile_grades=None,
    )
    assert merged3.tolerances.profile_name == "fdm_standard"
    assert merged3.tolerances.applied is True
    assert merged3.tolerances.grades is None


def test_step_scanner_iso10303_edge_cases_and_crlf(tmp_path):
    """STEP scanner handles multi-comment lines, */ DATA;, strings with /*, duplicates, and CRLF."""
    intent = ManufacturingIntent(
        part=PartIdentity(name="edge_part", summary="Edge test"),
        tolerances=ToleranceContract(),
    )

    # 1. Multi-comment line with DATA; inside multiline comment must NOT embed inside comment.
    multi_comment = (
        "ISO-10303-21;\n"
        "HEADER;\n"
        "/* c1 */ /* start multiline\n"
        "DATA;\n"
        "end multiline */\n"
        "ENDSEC;\n"
        "DATA;\n"
        "#1=X();\n"
        "ENDSEC;\n"
        "END-ISO-10303-21;\n"
    )
    emb1 = embed_intent_in_step_text(multi_comment, intent)
    assert emb1.index("end multiline */") < emb1.index("MANUFACTURING_INTENT_V1_BEGIN")
    assert emb1.index("MANUFACTURING_INTENT_V1_END */") < emb1.rindex("DATA;")
    assert extract_intent_from_step_text(emb1) == intent

    # 2. Comment close followed by DATA; on the same line.
    same_line_data = (
        "ISO-10303-21;\n"
        "HEADER;\n"
        "ENDSEC;\n"
        "/* trailing comment */ DATA;\n"
        "#1=X();\n"
        "ENDSEC;\n"
        "END-ISO-10303-21;\n"
    )
    emb2 = embed_intent_in_step_text(same_line_data, intent)
    assert extract_intent_from_step_text(emb2) == intent
    p2 = tmp_path / "same_line.step"
    p2.write_text(emb2, encoding="utf-8")
    assert extract_intent_from_step_file(p2) == intent

    # 3. '/*' inside single-quoted STEP string literal (with '' escape) does not hide intent.
    str_literal = (
        "ISO-10303-21;\n"
        "HEADER;\n"
        "FILE_DESCRIPTION(('path /* literal', 'it''s /* fine'),'2;1');\n"
        "ENDSEC;\n"
        "DATA;\n"
        "#1=X();\n"
        "ENDSEC;\n"
        "END-ISO-10303-21;\n"
    )
    emb3 = embed_intent_in_step_text(str_literal, intent)
    assert extract_intent_from_step_text(emb3) == intent
    p3 = tmp_path / "str_lit.step"
    p3.write_text(emb3, encoding="utf-8")
    assert extract_intent_from_step_file(p3) == intent

    # 4. Duplicate intent blocks rejected on extract, collapsed to 1 on embed.
    block = (
        "/* MANUFACTURING_INTENT_V1_BEGIN\n"
        + intent.to_json(indent=2)
        + "MANUFACTURING_INTENT_V1_END */\n"
    )
    dup_step = _MINIMAL_STEP.replace("DATA;\n", block + block + "DATA;\n", 1)
    with pytest.raises(IntentValidationError, match="duplicate"):
        extract_intent_from_step_text(dup_step)
    p_dup = tmp_path / "dup.step"
    p_dup.write_text(dup_step, encoding="utf-8")
    with pytest.raises(IntentValidationError, match="duplicate"):
        extract_intent_from_step_file(p_dup)
    cleaned = embed_intent_in_step_text(dup_step, intent)
    assert cleaned.count("MANUFACTURING_INTENT_V1_BEGIN") == 1
    assert extract_intent_from_step_text(cleaned) == intent

    # 5. Unterminated second intent block raises IntentValidationError.
    unterm = _MINIMAL_STEP.replace(
        "DATA;\n", block + "/* MANUFACTURING_INTENT_V1_BEGIN\n{}\nDATA;\n", 1
    )
    with pytest.raises(IntentValidationError, match="Unterminated"):
        extract_intent_from_step_text(unterm)

    # 6. CRLF preservation on both text and file paths: no bare LF inside a CRLF STEP file.
    crlf_step = _MINIMAL_STEP.replace("\n", "\r\n")
    emb_crlf = embed_intent_in_step_text(crlf_step, intent)
    assert "\r\n" in emb_crlf
    assert "\n" not in emb_crlf.replace("\r\n", "")
    assert extract_intent_from_step_text(emb_crlf) == intent

    crlf_file = tmp_path / "crlf_disk.step"
    crlf_file.write_bytes(crlf_step.encode("utf-8"))
    embed_intent_in_step_file(crlf_file, intent)
    raw_disk = crlf_file.read_bytes()
    assert b"\r\n" in raw_disk
    assert b"\n" not in raw_disk.replace(b"\r\n", b"")
    assert extract_intent_from_step_file(crlf_file) == intent

    # 7. Invalid UTF-8 inside STEP intent block raises IntentValidationError.
    bad_utf8_step = tmp_path / "bad_utf8.step"
    bad_utf8_step.write_bytes(
        b"ISO-10303-21;\nHEADER;\nENDSEC;\n"
        b"/* MANUFACTURING_INTENT_V1_BEGIN\n"
        b'{"part": {"name": "bad\xffbyte"}}\n'
        b"MANUFACTURING_INTENT_V1_END */\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
    )
    with pytest.raises(IntentValidationError, match="Invalid UTF-8"):
        extract_intent_from_step_file(bad_utf8_step)

    # 8. Deterministic JSON serialization for extensions regardless of key insertion order.
    ext_a = ManufacturingIntent(
        part=PartIdentity(name="det_part"),
        tolerances=ToleranceContract(),
        extensions=(("x-z", {"b": 2, "a": 1}), ("x-a", {"k": {"y": 1, "x": 2}})),
    )
    ext_b = ManufacturingIntent(
        part=PartIdentity(name="det_part"),
        tolerances=ToleranceContract(),
        extensions=(("x-a", {"k": {"x": 2, "y": 1}}), ("x-z", {"a": 1, "b": 2})),
    )
    assert ext_a.to_json() == ext_b.to_json()


def test_extract_intent_from_3mf_invalid_utf8_raises_intent_error(tmp_path):
    import zipfile
    from vibe_cading.design import THREEMF_INTENT_PATH, extract_intent_from_3mf

    bad_zip = tmp_path / "bad_utf8.3mf"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr(THREEMF_INTENT_PATH, b"\xff\xfe\xfd")
    with pytest.raises(IntentValidationError, match="Invalid UTF-8"):
        extract_intent_from_3mf(bad_zip)
