# SPDX-License-Identifier: Apache-2.0

"""Unit tests for :mod:`vibe_cading.design.schema` and :mod:`vibe_cading.design.protocol`."""

from __future__ import annotations

import math

import pytest

from vibe_cading.design import (
    AssetRef,
    CalloutAnchor,
    DesignMeta,
    DesignProtocol,
    DesignSpec,
    ParamSpec,
    ParamValidationError,
    PresetSpec,
    get_design_spec,
)

_VALID_SHA256 = "0123456789abcdef" * 4


def _sample_meta(**overrides) -> DesignMeta:
    base = dict(
        slug="sample-bracket",
        name="Sample Bracket",
        version="1.0.0",
        summary="Parametric sample bracket for schema tests.",
        backend="cadquery",
        source_license="Apache-2.0",
        instance_license="Apache-2.0",
        print_rights="commercial",
        uses_profile=True,
    )
    base.update(overrides)
    return DesignMeta(**base)


def test_design_spec_valid_roundtrip_and_json_schema_2020_12():
    spec = DesignSpec(
        meta=_sample_meta(
            assets=(
                AssetRef(
                    id="scan_mesh",
                    filename="scan.stl",
                    sha256=_VALID_SHA256,
                    spdx_license="LicenseRef-MakerWorld-SDFL",
                    redistribution_mode="byo_file",
                    units="mm",
                    size_bytes=512,
                ),
            ),
            callout_anchors=(
                CalloutAnchor(
                    param_name="width",
                    point=(10.0, 0.0, 5.0),
                    normal=(1.0, 0.0, 0.0),
                    label="Width",
                ),
            ),
        ),
        params=(
            ParamSpec(
                name="width",
                type="float",
                default=20,  # int coerced to float
                label="Width",
                unit="mm",
                min=5.0,
                max=100.0,
                step=0.5,
                description="Outer width",
            ),
            ParamSpec(name="holes", type="int", default=4, label="Holes", unit="count", min=1, max=12, step=1),
            ParamSpec(name="infill", type="float", default=25.0, label="Infill", unit="%", min=0.0, max=100.0),
            ParamSpec(name="aspect", type="float", default=1.5, label="Aspect", unit="ratio", min=0.5, max=3.0),
            ParamSpec(name="chamfer", type="bool", default=True, label="Chamfer"),
            ParamSpec(
                name="style",
                type="enum",
                default="hex",
                label="Style",
                choices=("hex", "round"),
                choice_labels=(("hex", "Hexagonal"), ("round", "Circular")),
            ),
            ParamSpec(name="label_text", type="str", default="V1", label="Label", max_length=12),
        ),
        presets=(
            PresetSpec(
                id="compact",
                label="Compact",
                values=(("width", 12), ("holes", 2), ("style", "round")),
                recommended_profile="fdm_standard",
            ),
        ),
    )

    # Default int on float param was normalized to float.
    assert spec.params[0].default == 20.0
    assert type(spec.params[0].default) is float

    # Enum default matching numeric choice normalizes to choice member type.
    enum_norm = ParamSpec(name="tier", type="enum", default=1.0, label="Tier", choices=(1, 2))
    assert enum_norm.default == 1 and type(enum_norm.default) is int

    # validate_params fills defaults, preserves order, coerces int -> float.
    canonical_default = spec.validate_params({})
    assert list(canonical_default.keys()) == [p.name for p in spec.params]
    assert canonical_default["width"] == 20.0
    assert type(canonical_default["width"]) is float

    canonical_custom = spec.validate_params({"width": 30, "style": "round", "label_text": "OK"})
    assert canonical_custom["width"] == 30.0
    assert type(canonical_custom["width"]) is float
    assert canonical_custom["style"] == "round"
    assert canonical_custom["label_text"] == "OK"

    # JSON Schema 2020-12 structure.
    schema = spec.to_json_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["additionalProperties"] is False
    assert schema["x-param-order"] == [
        "width", "holes", "infill", "aspect", "chamfer", "style", "label_text",
    ]
    assert schema["properties"]["width"]["type"] == "number"
    assert schema["properties"]["width"]["minimum"] == 5.0
    assert schema["properties"]["width"]["maximum"] == 100.0
    assert schema["properties"]["width"]["x-step"] == 0.5
    assert schema["properties"]["width"]["x-unit"] == "mm"
    assert schema["properties"]["infill"]["x-unit"] == "%"
    assert schema["properties"]["aspect"]["x-unit"] == "ratio"
    assert schema["properties"]["label_text"]["maxLength"] == 12
    assert schema["properties"]["style"]["enum"] == ["hex", "round"]
    assert schema["properties"]["style"]["x-choice-labels"] == {
        "hex": "Hexagonal",
        "round": "Circular",
    }
    assert schema["x-vibe-design"]["coordinate_frame"] == "cad_z_up_mm"
    assert schema["x-vibe-design"]["visibility"] == "open"
    assert len(schema["x-presets"]) == 1
    assert schema["x-presets"][0]["values"] == {"width": 12, "holes": 2, "style": "round"}


def test_validate_params_rejects_unknown_key_and_type_violations():
    spec = DesignSpec(
        meta=_sample_meta(),
        params=(
            ParamSpec(name="width", type="float", default=10.0, label="Width", min=2.0, max=50.0),
            ParamSpec(name="count", type="int", default=2, label="Count", min=1, max=10),
            ParamSpec(name="flag", type="bool", default=False, label="Flag"),
            ParamSpec(name="mode", type="enum", default=1, label="Mode", choices=(1, 2)),
            ParamSpec(name="text", type="str", default="hi", label="Text", max_length=4),
        ),
    )

    with pytest.raises(ParamValidationError) as exc_unknown:
        spec.validate_params({"nonexistent": 5})
    assert exc_unknown.value.field == "nonexistent"

    # bool rejected for int and float (Python bool subclasses int).
    with pytest.raises(ParamValidationError) as exc_bool_float:
        spec.validate_params({"width": True})
    assert exc_bool_float.value.field == "width"

    with pytest.raises(ParamValidationError) as exc_bool_int:
        spec.validate_params({"count": True})
    assert exc_bool_int.value.field == "count"

    # bool == int collision guarded in enum choices=(1, 2).
    with pytest.raises(ParamValidationError) as exc_bool_enum:
        spec.validate_params({"mode": True})
    assert exc_bool_enum.value.field == "mode"

    # Bounds and NaN/Inf rejected.
    with pytest.raises(ParamValidationError) as exc_low:
        spec.validate_params({"width": 1.0})
    assert exc_low.value.field == "width"

    with pytest.raises(ParamValidationError) as exc_nan:
        spec.validate_params({"width": math.nan})
    assert exc_nan.value.field == "width"

    # max_length enforced.
    with pytest.raises(ParamValidationError) as exc_len:
        spec.validate_params({"text": "12345"})
    assert exc_len.value.field == "text"

    # Non-bool rejected for bool.
    with pytest.raises(ParamValidationError) as exc_flag:
        spec.validate_params({"flag": 1})
    assert exc_flag.value.field == "flag"


@pytest.mark.parametrize(
    "kwargs",
    [
        # bool default on int/float
        dict(name="a", type="int", default=True, label="A"),
        dict(name="a", type="float", default=False, label="A"),
        # enum missing choices or non-enum with choices
        dict(name="a", type="enum", default="x", label="A"),
        dict(name="a", type="str", default="x", label="A", choices=("x",)),
        # choice_labels on non-enum or with unknown key
        dict(name="a", type="str", default="x", label="A", choice_labels=(("x", "X"),)),
        dict(
            name="a",
            type="enum",
            default="x",
            label="A",
            choices=("x", "y"),
            choice_labels=(("z", "Z"),),
        ),
        # enum bool == int trap in default / duplicate choices / non-finite choice
        dict(name="a", type="enum", default=True, label="A", choices=(1, 2)),
        dict(name="a", type="enum", default=1, label="A", choices=(1, 1)),
        dict(name="a", type="enum", default="x", label="A", choices=("x", math.nan)),
        dict(name="a", type="enum", default="x", label="A", choices=("x", math.inf)),
        # max_length on non-str, <= 0, or bool
        dict(name="a", type="int", default=1, label="A", max_length=5),
        dict(name="a", type="str", default="", label="A", max_length=0),
        dict(name="a", type="str", default="", label="A", max_length=True),
        # min/max/step on non-numeric or invalid bounds
        dict(name="a", type="bool", default=True, label="A", min=0),
        dict(name="a", type="str", default="x", label="A", max=10),
        dict(name="a", type="enum", default="x", label="A", choices=("x",), step=1),
        dict(name="a", type="float", default=5.0, label="A", min=10.0, max=2.0),
        dict(name="a", type="float", default=5.0, label="A", step=0.0),
        dict(name="a", type="float", default=5.0, label="A", min=math.inf),
        dict(name="a", type="float", default=5.0, label="A", min=True),
        # bad unit
        dict(name="a", type="float", default=5.0, label="A", unit="inches"),
    ],
)
def test_param_spec_invalid_invariants_fail_fast(kwargs):
    with pytest.raises((ValueError, ParamValidationError)):
        ParamSpec(**kwargs)


def test_meta_asset_anchor_and_design_spec_invariants():
    # Bad slug (including trailing newline which `$` would erroneously allow)
    with pytest.raises(ValueError, match="slug"):
        _sample_meta(slug="Bad_Slug!")
    with pytest.raises(ValueError, match="slug"):
        _sample_meta(slug="valid-slug\n")

    # Bad default_view
    with pytest.raises(ValueError, match="NAMED_VIEWS"):
        _sample_meta(default_view="upside_down_mars")

    # Bad sha256 (including trailing newline) & negative / bool size_bytes
    with pytest.raises(ValueError, match="sha256"):
        AssetRef(
            id="a",
            filename="a.stl",
            sha256="NOTHEX",
            spdx_license="CC-BY-4.0",
            redistribution_mode="byo_file",
        )
    with pytest.raises(ValueError, match="sha256"):
        AssetRef(
            id="a",
            filename="a.stl",
            sha256=_VALID_SHA256 + "\n",
            spdx_license="CC-BY-4.0",
            redistribution_mode="byo_file",
        )
    with pytest.raises(ValueError, match="size_bytes"):
        AssetRef(
            id="a",
            filename="a.stl",
            sha256=_VALID_SHA256,
            spdx_license="CC-BY-4.0",
            redistribution_mode="byo_file",
            size_bytes=-1,
        )
    with pytest.raises(ValueError, match="size_bytes"):
        AssetRef(
            id="a",
            filename="a.stl",
            sha256=_VALID_SHA256,
            spdx_license="CC-BY-4.0",
            redistribution_mode="byo_file",
            size_bytes=True,  # type: ignore[arg-type]
        )

    # Zero normal rejected
    with pytest.raises(ValueError, match="normal"):
        CalloutAnchor(param_name="w", point=(0, 0, 0), normal=(0, 0, 0))

    # Dangling CalloutAnchor param_name rejected by DesignSpec
    with pytest.raises(ValueError, match="unknown param_name"):
        DesignSpec(
            meta=_sample_meta(
                callout_anchors=(
                    CalloutAnchor(param_name="ghost", point=(0, 0, 0), normal=(0, 0, 1)),
                )
            ),
            params=(ParamSpec(name="w", type="float", default=10.0, label="W"),),
        )

    # Unknown preset key rejected
    with pytest.raises(ValueError, match="unknown parameter"):
        DesignSpec(
            meta=_sample_meta(),
            params=(ParamSpec(name="w", type="float", default=10.0, label="W"),),
            presets=(PresetSpec(id="p", label="P", values=(("missing", 1),)),),
        )


def test_design_protocol_and_get_design_spec():
    spec = DesignSpec(
        meta=_sample_meta(),
        params=(ParamSpec(name="w", type="float", default=10.0, label="W"),),
    )

    class AttrDesign:
        DESIGN = spec

    class HookDesign:
        @classmethod
        def design_spec(cls) -> DesignSpec:
            return spec

    class PlainLegacy:
        pass

    class BadAttr:
        DESIGN = "not a DesignSpec"

    assert isinstance(AttrDesign, DesignProtocol)
    assert isinstance(AttrDesign(), DesignProtocol)
    assert get_design_spec(AttrDesign) is spec
    assert get_design_spec(HookDesign) is spec
    assert get_design_spec(PlainLegacy) is None
    with pytest.raises(TypeError):
        get_design_spec(BadAttr)
