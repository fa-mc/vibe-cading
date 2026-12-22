# SPDX-License-Identifier: Apache-2.0

"""Zero-kernel Design Contract subpackage (PEP 562 lazy exports)."""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "AssetRef": ("vibe_cading.design.schema", "AssetRef"),
    "CalloutAnchor": ("vibe_cading.design.schema", "CalloutAnchor"),
    "DesignMeta": ("vibe_cading.design.schema", "DesignMeta"),
    "DesignSpec": ("vibe_cading.design.schema", "DesignSpec"),
    "ParamSpec": ("vibe_cading.design.schema", "ParamSpec"),
    "ParamValidationError": ("vibe_cading.design.schema", "ParamValidationError"),
    "PresetSpec": ("vibe_cading.design.schema", "PresetSpec"),
    "AssetError": ("vibe_cading.design.assets", "AssetError"),
    "AssetIntegrityError": ("vibe_cading.design.assets", "AssetIntegrityError"),
    "AssetPathError": ("vibe_cading.design.assets", "AssetPathError"),
    "AssetResolver": ("vibe_cading.design.assets", "AssetResolver"),
    "MissingAssetError": ("vibe_cading.design.assets", "MissingAssetError"),
    "DesignProtocol": ("vibe_cading.design.protocol", "DesignProtocol"),
    "ManufacturingIntentProtocol": (
        "vibe_cading.design.protocol",
        "ManufacturingIntentProtocol",
    ),
    "get_design_spec": ("vibe_cading.design.protocol", "get_design_spec"),
    "get_manufacturing_intent": (
        "vibe_cading.design.protocol",
        "get_manufacturing_intent",
    ),
    "BBoxSelector": ("vibe_cading.design.intent", "BBoxSelector"),
    "BodySelector": ("vibe_cading.design.intent", "BodySelector"),
    "BodySpec": ("vibe_cading.design.intent", "BodySpec"),
    "CylinderSelector": ("vibe_cading.design.intent", "CylinderSelector"),
    "DesignAssumptions": ("vibe_cading.design.intent", "DesignAssumptions"),
    "FeatureConstraint": ("vibe_cading.design.intent", "FeatureConstraint"),
    "FeatureIntent": ("vibe_cading.design.intent", "FeatureIntent"),
    "FitGradeSpec": ("vibe_cading.design.intent", "FitGradeSpec"),
    "GeometryRef": ("vibe_cading.design.intent", "GeometryRef"),
    "INTENT_SCHEMA_VERSION": ("vibe_cading.design.intent", "INTENT_SCHEMA_VERSION"),
    "IntentValidationError": ("vibe_cading.design.intent", "IntentValidationError"),
    "LayerHeightRange": ("vibe_cading.design.intent", "LayerHeightRange"),
    "LoadCase": ("vibe_cading.design.intent", "LoadCase"),
    "ManufacturingIntent": ("vibe_cading.design.intent", "ManufacturingIntent"),
    "MaterialExclusion": ("vibe_cading.design.intent", "MaterialExclusion"),
    "MaterialIntent": ("vibe_cading.design.intent", "MaterialIntent"),
    "MaterialRecommendation": ("vibe_cading.design.intent", "MaterialRecommendation"),
    "OrientationCandidate": ("vibe_cading.design.intent", "OrientationCandidate"),
    "OrientationIntent": ("vibe_cading.design.intent", "OrientationIntent"),
    "PartIdentity": ("vibe_cading.design.intent", "PartIdentity"),
    "PlaneFaceSelector": ("vibe_cading.design.intent", "PlaneFaceSelector"),
    "PostProcessingStep": ("vibe_cading.design.intent", "PostProcessingStep"),
    "PrinterGates": ("vibe_cading.design.intent", "PrinterGates"),
    "Provenance": ("vibe_cading.design.intent", "Provenance"),
    "RegionRequirement": ("vibe_cading.design.intent", "RegionRequirement"),
    "ReinforcedRegion": ("vibe_cading.design.intent", "ReinforcedRegion"),
    "Selector": ("vibe_cading.design.intent", "Selector"),
    "ServiceEnvironment": ("vibe_cading.design.intent", "ServiceEnvironment"),
    "SlicingHints": ("vibe_cading.design.intent", "SlicingHints"),
    "StructuralIntent": ("vibe_cading.design.intent", "StructuralIntent"),
    "SupportHint": ("vibe_cading.design.intent", "SupportHint"),
    "THREEMF_INTENT_PATH": ("vibe_cading.design.intent", "THREEMF_INTENT_PATH"),
    "THREEMF_SOURCE_STEP_PATH": ("vibe_cading.design.intent", "THREEMF_SOURCE_STEP_PATH"),
    "ToleranceContract": ("vibe_cading.design.intent", "ToleranceContract"),
    "ToleranceGradesSpec": ("vibe_cading.design.intent", "ToleranceGradesSpec"),
    "WholePartSelector": ("vibe_cading.design.intent", "WholePartSelector"),
    "discover_intent": ("vibe_cading.design.intent", "discover_intent"),
    "embed_intent_in_step_file": (
        "vibe_cading.design.intent",
        "embed_intent_in_step_file",
    ),
    "embed_intent_in_step_text": (
        "vibe_cading.design.intent",
        "embed_intent_in_step_text",
    ),
    "extract_intent_from_3mf": ("vibe_cading.design.intent", "extract_intent_from_3mf"),
    "extract_intent_from_step_file": (
        "vibe_cading.design.intent",
        "extract_intent_from_step_file",
    ),
    "extract_intent_from_step_text": (
        "vibe_cading.design.intent",
        "extract_intent_from_step_text",
    ),
    "manufacturing_intent_json_schema": (
        "vibe_cading.design.intent",
        "manufacturing_intent_json_schema",
    ),
    "read_intent_file": ("vibe_cading.design.intent", "read_intent_file"),
    "selector_from_dict": ("vibe_cading.design.intent", "selector_from_dict"),
    "sidecar_path_for": ("vibe_cading.design.intent", "sidecar_path_for"),
    "slugify_part_name": ("vibe_cading.design.intent", "slugify_part_name"),
    "synthesize_intent": ("vibe_cading.design.intent", "synthesize_intent"),
    "write_intent_sidecar": ("vibe_cading.design.intent", "write_intent_sidecar"),
}

__all__ = sorted(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    if name in _EXPORTS:
        mod_name, attr_name = _EXPORTS[name]
        mod = importlib.import_module(mod_name)
        val = getattr(mod, attr_name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + __all__)
