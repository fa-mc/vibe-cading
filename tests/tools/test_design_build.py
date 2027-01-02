# SPDX-License-Identifier: Apache-2.0

"""End-to-end and unit tests for :mod:`vibe_cading.tools.design_build`."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from vibe_cading.design import (
    AssetRef,
    CalloutAnchor,
    DesignMeta,
    DesignSpec,
    ParamSpec,
    PresetSpec,
)
from vibe_cading.print_settings import FitGrade, ToleranceProfile, get_profile, resolve_profile
from vibe_cading.tools import design_build as DB

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_ocp_box_solid(dx: float = 10.0, dy: float = 10.0, dz: float = 10.0):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

    from vibe_cading.geometry import Solid

    return Solid(BRepPrimAPI_MakeBox(float(dx), float(dy), float(dz)).Shape())


def _register_temp_module(monkeypatch: pytest.MonkeyPatch, name: str, attrs: dict[str, Any]) -> str:
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    monkeypatch.setitem(sys.modules, name, mod)
    return name


# ---------------------------------------------------------------------------
# Backend-free DESIGN fixtures (--describe, canonical hash, assets, errors)
# ---------------------------------------------------------------------------


def test_describe_mode_valid_and_missing(monkeypatch, tmp_path, capsys):
    spec = DesignSpec(
        meta=DesignMeta(
            slug="box-widget",
            name="Box Widget",
            version="1.0.0",
            summary="Simple parametric box widget.",
            backend="cadquery",
            source_license="Apache-2.0",
            instance_license="Apache-2.0",
            print_rights="commercial",
            callout_anchors=(
                CalloutAnchor(param_name="width", point=(5, 0, 5), normal=(1, 0, 0)),
            ),
        ),
        params=(
            ParamSpec(name="width", type="float", default=20.0, label="Width", unit="mm", min=5.0, max=100.0),
            ParamSpec(name="depth", type="float", default=10.0, label="Depth", unit="mm", min=2.0, max=100.0),
        ),
        presets=(PresetSpec(id="small", label="Small", values=(("width", 10.0),)),),
    )

    class DescribedWidget:
        DESIGN = spec

        def __init__(self, width: float = 20.0, depth: float = 10.0):
            self.width = width
            self.depth = depth

    class UndescribedWidget:
        def __init__(self):
            pass

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_design_describe_mod",
        {"DescribedWidget": DescribedWidget, "UndescribedWidget": UndescribedWidget},
    )

    rc = DB.main(["--design", f"{mod_name}.DescribedWidget", "--describe"])
    assert rc == 0
    out_schema = json.loads(capsys.readouterr().out)
    assert out_schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert out_schema["additionalProperties"] is False
    assert out_schema["x-param-order"] == ["width", "depth"]
    assert out_schema["x-vibe-design"]["slug"] == "box-widget"
    assert out_schema["x-vibe-design"]["coordinate_frame"] == "cad_z_up_mm"

    # Undescribed class fails with INVALID_DESIGN on stderr + error manifest when --out is given.
    err_out = tmp_path / "desc_err"
    rc_bad = DB.main(
        ["--design", f"{mod_name}.UndescribedWidget", "--describe", "--out", str(err_out)]
    )
    assert rc_bad == 1
    err_payload = json.loads(capsys.readouterr().err)
    assert err_payload["code"] == "INVALID_DESIGN"
    manifest = json.loads((err_out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "error"
    assert manifest["errors"][0]["code"] == "INVALID_DESIGN"


def test_design_spec_build_canonical_param_hash_parity_and_errors(monkeypatch, tmp_path):
    pytest.importorskip("OCP")

    spec = DesignSpec(
        meta=DesignMeta(
            slug="parity-box",
            name="Parity Box",
            version="1.2.3",
            summary="Tests post-default/post-coercion canonical param hash parity.",
            backend="build123d",
            source_license="Apache-2.0",
            instance_license="Apache-2.0",
            print_rights="commercial",
        ),
        params=(
            ParamSpec(name="width", type="float", default=20.0, label="Width", unit="mm", min=5.0, max=100.0),
            ParamSpec(name="height", type="float", default=10.0, label="Height", unit="mm", min=2.0, max=100.0),
        ),
    )

    class ParityBox:
        DESIGN = spec

        def __init__(self, width: float = 20.0, height: float = 10.0):
            self._solid = _make_ocp_box_solid(width, 10.0, height)

        @property
        def solid(self):
            return self._solid

    class MeshOnlyDesign:
        DESIGN = DesignSpec(
            meta=DesignMeta(
                slug="mesh-only",
                name="Mesh Only",
                version="1.0.0",
                summary="Targets Platform mesh worker.",
                backend="mesh",
                source_license="Apache-2.0",
                instance_license="Apache-2.0",
                print_rights="personal",
            ),
            params=(ParamSpec(name="scale", type="float", default=1.0, label="Scale"),),
        )

        def __init__(self, scale: float = 1.0):
            self.scale = scale

    class PlainLegacyNoSpec:
        def __init__(self):
            self._solid = _make_ocp_box_solid()

        @property
        def solid(self):
            return self._solid

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_design_parity_mod",
        {
            "ParityBox": ParityBox,
            "MeshOnlyDesign": MeshOnlyDesign,
            "PlainLegacyNoSpec": PlainLegacyNoSpec,
        },
    )

    # 1. Default omitted params vs explicit int-coerced defaults produce identical params_canonical_sha256.
    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"
    assert DB.main(["--design", f"{mod_name}.ParityBox", "--params", "{}", "--out", str(out_a)]) == 0
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.ParityBox",
                "--params",
                '{"width": 20, "height": 10}',
                "--out",
                str(out_b),
            ]
        )
        == 0
    )
    m_a = json.loads((out_a / "manifest.json").read_text(encoding="utf-8"))
    m_b = json.loads((out_b / "manifest.json").read_text(encoding="utf-8"))
    assert m_a["status"] == "ok" and m_b["status"] == "ok"
    assert (
        m_a["cache_key_inputs"]["params_canonical_sha256"]
        == m_b["cache_key_inputs"]["params_canonical_sha256"]
    )
    assert m_a["profile"]["applied"] is False
    assert m_a["cache_key_inputs"]["profile_sha256"] is None

    # 2. Invalid param surfaces INVALID_PARAM with exact .field.
    out_bad_param = tmp_path / "bad_param"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.ParityBox",
                "--params",
                '{"width": 1.0}',
                "--out",
                str(out_bad_param),
            ]
        )
        == 1
    )
    m_bad = json.loads((out_bad_param / "manifest.json").read_text(encoding="utf-8"))
    assert m_bad["status"] == "error"
    assert m_bad["errors"][0]["code"] == "INVALID_PARAM"
    assert m_bad["errors"][0]["field"] == "width"

    # 3. backend="mesh" rejected with INVALID_BACKEND.
    out_mesh = tmp_path / "mesh_err"
    assert DB.main(["--design", f"{mod_name}.MeshOnlyDesign", "--out", str(out_mesh)]) == 1
    m_mesh = json.loads((out_mesh / "manifest.json").read_text(encoding="utf-8"))
    assert m_mesh["errors"][0]["code"] == "INVALID_BACKEND"

    # 4. Legacy class without --allow-legacy rejected with INVALID_DESIGN.
    out_leg = tmp_path / "leg_err"
    assert DB.main(["--design", f"{mod_name}.PlainLegacyNoSpec", "--out", str(out_leg)]) == 1
    m_leg = json.loads((out_leg / "manifest.json").read_text(encoding="utf-8"))
    assert m_leg["errors"][0]["code"] == "INVALID_DESIGN"


def test_design_build_asset_injection_and_error_codes(monkeypatch, tmp_path):
    pytest.importorskip("OCP")

    assets_root = tmp_path / "readonly_assets"
    assets_root.mkdir()
    payload = b"upstream-asset-data-v1"
    asset_file = assets_root / "ref.stl"
    asset_file.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()

    asset_ref = AssetRef(
        id="base_ref",
        filename="ref.stl",
        sha256=digest,
        spdx_license="LicenseRef-MakerWorld-SDFL",
        redistribution_mode="byo_file",
        units="mm",
        size_bytes=len(payload),
    )

    seen_assets: dict[str, Path] = {}

    class AssetAwareDesign:
        DESIGN = DesignSpec(
            meta=DesignMeta(
                slug="asset-aware",
                name="Asset Aware",
                version="1.0.0",
                summary="Accepts verified offline assets.",
                backend="build123d",
                source_license="Apache-2.0",
                instance_license="Apache-2.0",
                print_rights="commercial",
                assets=(asset_ref,),
            ),
            params=(ParamSpec(name="pad", type="float", default=10.0, label="Pad", min=2.0),),
        )

        def __init__(self, pad: float = 10.0, assets: dict[str, Path] | None = None):
            assert assets is not None
            seen_assets.update(assets)
            self._solid = _make_ocp_box_solid(pad, pad, pad)

        @property
        def solid(self):
            return self._solid

    class AssetRejectingCtorDesign:
        DESIGN = AssetAwareDesign.DESIGN

        def __init__(self, pad: float = 10.0):
            self._solid = _make_ocp_box_solid(pad, pad, pad)

        @property
        def solid(self):
            return self._solid

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_design_assets_mod",
        {
            "AssetAwareDesign": AssetAwareDesign,
            "AssetRejectingCtorDesign": AssetRejectingCtorDesign,
        },
    )

    assets_map_file = tmp_path / "assets.json"
    assets_map_file.write_text(json.dumps({"base_ref": "ref.stl"}), encoding="utf-8")

    # 1. Missing --assets -> MISSING_ASSET.
    out_no_assets = tmp_path / "no_assets"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.AssetAwareDesign",
                "--assets-root",
                str(assets_root),
                "--out",
                str(out_no_assets),
            ]
        )
        == 1
    )
    assert (
        json.loads((out_no_assets / "manifest.json").read_text(encoding="utf-8"))["errors"][0]["code"]
        == "MISSING_ASSET"
    )

    # 2. Missing --assets-root -> ASSET_PATH_ERROR.
    out_no_root = tmp_path / "no_root"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.AssetAwareDesign",
                "--assets",
                f"@{assets_map_file}",
                "--out",
                str(out_no_root),
            ]
        )
        == 1
    )
    assert (
        json.loads((out_no_root / "manifest.json").read_text(encoding="utf-8"))["errors"][0]["code"]
        == "ASSET_PATH_ERROR"
    )

    # 3. Constructor without assets or **kwargs -> INVALID_DESIGN.
    out_bad_ctor = tmp_path / "bad_ctor"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.AssetRejectingCtorDesign",
                "--assets",
                f"@{assets_map_file}",
                "--assets-root",
                str(assets_root),
                "--out",
                str(out_bad_ctor),
            ]
        )
        == 1
    )
    assert (
        json.loads((out_bad_ctor / "manifest.json").read_text(encoding="utf-8"))["errors"][0]["code"]
        == "INVALID_DESIGN"
    )

    # 4. Valid asset resolution & injection + deterministic assets_sha256.
    out_ok = tmp_path / "ok_assets"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.AssetAwareDesign",
                "--assets",
                f"@{assets_map_file}",
                "--assets-root",
                str(assets_root),
                "--formats",
                "stl",
                "--out",
                str(out_ok),
            ]
        )
        == 0
    )
    assert seen_assets["base_ref"] == asset_file.resolve()
    manifest_ok = json.loads((out_ok / "manifest.json").read_text(encoding="utf-8"))
    expected_assets_hash = hashlib.sha256(
        json.dumps(
            [{"id": "base_ref", "sha256": digest, "units": "mm"}],
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    assert manifest_ok["cache_key_inputs"]["assets_sha256"] == expected_assets_hash

    # 5. Tampered asset fails with ASSET_HASH_MISMATCH.
    asset_file.write_bytes(b"tampered-asset-data-v2")
    out_tampered = tmp_path / "tampered_assets"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.AssetAwareDesign",
                "--assets",
                f"@{assets_map_file}",
                "--assets-root",
                str(assets_root),
                "--out",
                str(out_tampered),
            ]
        )
        == 1
    )
    assert (
        json.loads((out_tampered / "manifest.json").read_text(encoding="utf-8"))["errors"][0]["code"]
        == "ASSET_HASH_MISMATCH"
    )

    # 6. Blank --assets-root "" is rejected with ASSET_PATH_ERROR (never widens to cwd).
    out_blank_root = tmp_path / "blank_root"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.AssetAwareDesign",
                "--assets",
                f"@{assets_map_file}",
                "--assets-root",
                "",
                "--out",
                str(out_blank_root),
            ]
        )
        == 1
    )
    assert (
        json.loads((out_blank_root / "manifest.json").read_text(encoding="utf-8"))["errors"][0]["code"]
        == "ASSET_PATH_ERROR"
    )


def test_extract_solid_single_evaluation_and_attribute_error_propagation(monkeypatch, tmp_path):
    """Uncached @property def solid evaluates once and never swallows AttributeError into to_cutter()."""
    pytest.importorskip("OCP")

    solid_calls = 0
    cutter_calls = 0

    class UncachedSolidModel:
        def __init__(self):
            pass

        @property
        def solid(self):
            nonlocal solid_calls
            solid_calls += 1
            return _make_ocp_box_solid(10.0, 10.0, 10.0)

    class BuggyDualCapabilityModel:
        def __init__(self):
            pass

        @property
        def solid(self):
            raise AttributeError("simulated internal NoneType bug inside .solid")

        def to_cutter(self):
            nonlocal cutter_calls
            cutter_calls += 1
            return _make_ocp_box_solid(99.0, 99.0, 99.0)

    class ZeroInitLegacyModel:
        @property
        def solid(self):
            return _make_ocp_box_solid(5.0, 5.0, 5.0)

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_extract_solid_mod",
        {
            "UncachedSolidModel": UncachedSolidModel,
            "BuggyDualCapabilityModel": BuggyDualCapabilityModel,
            "ZeroInitLegacyModel": ZeroInitLegacyModel,
        },
    )

    # 1. Uncached @property def solid is evaluated exactly once.
    out_once = tmp_path / "once"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.UncachedSolidModel",
                "--allow-legacy",
                "--formats",
                "stl",
                "--out",
                str(out_once),
            ]
        )
        == 0
    )
    assert solid_calls == 1

    # 2. AttributeError inside .solid fails as GEOMETRY_ERROR and never invokes to_cutter().
    out_buggy = tmp_path / "buggy"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.BuggyDualCapabilityModel",
                "--allow-legacy",
                "--formats",
                "stl",
                "--out",
                str(out_buggy),
            ]
        )
        == 1
    )
    assert cutter_calls == 0
    m_buggy = json.loads((out_buggy / "manifest.json").read_text(encoding="utf-8"))
    assert m_buggy["status"] == "error"
    assert m_buggy["errors"][0]["code"] == "GEOMETRY_ERROR"

    # 3. Zero-__init__ class rejects unknown kwargs with INVALID_PARAM (inspect.signature(cls) == ()).
    out_zero = tmp_path / "zero_init"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.ZeroInitLegacyModel",
                "--allow-legacy",
                "--params",
                '{"bogus": 1}',
                "--out",
                str(out_zero),
            ]
        )
        == 1
    )
    m_zero = json.loads((out_zero / "manifest.json").read_text(encoding="utf-8"))
    assert m_zero["errors"][0]["code"] == "INVALID_PARAM"
    assert m_zero["errors"][0]["field"] == "bogus"

    # 4. Stray 'assets' key in --params on legacy class fails with INVALID_PARAM (not silently dropped).
    out_stray_assets = tmp_path / "stray_assets"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.ZeroInitLegacyModel",
                "--allow-legacy",
                "--params",
                '{"assets": "bogus"}',
                "--out",
                str(out_stray_assets),
            ]
        )
        == 1
    )
    m_stray = json.loads((out_stray_assets / "manifest.json").read_text(encoding="utf-8"))
    assert m_stray["errors"][0]["code"] == "INVALID_PARAM"
    assert m_stray["errors"][0]["field"] == "assets"


def test_untrusted_params_cannot_trigger_at_profile_file_read_and_sourceless_module(
    monkeypatch, tmp_path
):
    """Security & robustness: --params cannot use '@file' profile indirection; sourceless modules do not crash."""
    pytest.importorskip("OCP")

    # Build a valid profile snapshot file outside any assets root.
    outside_snap = tmp_path / "outside_secret_profile.json"
    outside_snap.write_text(
        json.dumps(
            {
                "name": "exfiltrated_snap",
                "process": "fdm",
                "free": {"radial": 0.42, "axial": 0.20, "slot": 0.0},
                "slip": {"radial": 0.08, "axial": 0.20, "slot": 0.10},
                "press": {"radial": 0.04, "axial": 0.20, "slot": 0.0},
            }
        ),
        encoding="utf-8",
    )

    # Create a class whose __module__ points to a synthetic sourceless types.ModuleType
    # (so inspect.getsource(mod) raises TypeError, exercising _infer_legacy_backend).
    mod_name = "_test_sourceless_dyn_mod"
    SourcelessLegacy = type(
        "SourcelessLegacy",
        (),
        {
            "__module__": mod_name,
            "__init__": lambda self, x=10.0, profile=None: setattr(
                self,
                "_solid",
                _make_ocp_box_solid(x + resolve_profile(profile).free.radial, 10.0, 10.0),
            ),
            "solid": property(lambda self: self._solid),
        },
    )
    _register_temp_module(monkeypatch, mod_name, {"SourcelessLegacy": SourcelessLegacy})

    # 1. Positive control: sourceless module builds cleanly with normal --profile.
    out_ok = tmp_path / "sourceless_ok"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.SourcelessLegacy",
                "--allow-legacy",
                "--params",
                '{"x": 10.0}',
                "--profile",
                "fdm_standard",
                "--formats",
                "stl",
                "--out",
                str(out_ok),
            ]
        )
        == 0
    )
    assert json.loads((out_ok / "manifest.json").read_text(encoding="utf-8"))["status"] == "ok"

    # 2. Security negative control: --params '{"profile": "@<file>"}' is rejected with UNKNOWN_PROFILE
    # without reading the file (even when the file is a valid snapshot JSON).
    out_sec = tmp_path / "params_at_profile"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.SourcelessLegacy",
                "--allow-legacy",
                "--params",
                json.dumps({"x": 10.0, "profile": f"@{outside_snap}"}),
                "--formats",
                "stl",
                "--out",
                str(out_sec),
            ]
        )
        == 1
    )
    m_sec = json.loads((out_sec / "manifest.json").read_text(encoding="utf-8"))
    assert m_sec["status"] == "error"
    assert m_sec["errors"][0]["code"] == "UNKNOWN_PROFILE"
    assert m_sec["errors"][0]["field"] == "profile"


# ---------------------------------------------------------------------------
# Per-shell OCP watertightness controls & NON_WATERTIGHT_OUTPUT gate
# ---------------------------------------------------------------------------


def test_watertight_controls_and_non_watertight_output_gate(monkeypatch, tmp_path):
    pytest.importorskip("OCP")
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pln, gp_Pnt, gp_Dir
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shell

    from vibe_cading.geometry import Solid

    # 1. Positive control: closed box -> True.
    box_shape = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    box_solid = Solid(box_shape)
    assert DB.check_solid_watertight(box_solid) is True

    # Collect the 6 faces of the box.
    faces = []
    exp = TopExp_Explorer(box_shape, TopAbs_FACE)
    while exp.More():
        faces.append(TopoDS.Face_s(exp.Current()))
        exp.Next()
    assert len(faces) == 6

    # 2. Open 5-face sewn shell -> False.
    sew5 = BRepBuilderAPI_Sewing()
    for f in faces[:5]:
        sew5.Add(f)
    sew5.Perform()
    open_shell_solid = Solid(sew5.SewedShape())
    assert DB.check_solid_watertight(open_shell_solid) is False

    # 3. Closed box + loose face compound -> False.
    loose_face = BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, 20.0), gp_Dir(0.0, 0.0, 1.0)), -2.0, 2.0, -2.0, 2.0
    ).Face()
    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    builder.Add(comp, box_shape)
    builder.Add(comp, loose_face)
    assert DB.check_solid_watertight(Solid(comp)) is False

    # 4. Raw unsewn BRep_Builder.Add() 1-reversed-face shell -> False (no auto-reorienting sewer).
    rev_shell = TopoDS_Shell()
    builder.MakeShell(rev_shell)
    for idx, f in enumerate(faces):
        builder.Add(rev_shell, f.Reversed() if idx == 0 else f)
    rev_shell.Closed(True)
    reversed_shell_solid = Solid(rev_shell)
    assert DB.check_solid_watertight(reversed_shell_solid) is False

    # 5. Single loose 2D face & Solid.empty() -> None.
    single_face_solid = Solid(loose_face)
    assert DB.check_solid_watertight(single_face_solid) is None
    assert DB.check_solid_watertight(Solid.empty()) is None

    # 6. CLI NON_WATERTIGHT_OUTPUT gate rejects BOTH reversed shell (False) and 0-shell 2D face (None).
    class ReversedShellModel:
        def __init__(self):
            self._solid = reversed_shell_solid

        @property
        def solid(self):
            return self._solid

    class SingleFaceModel:
        def __init__(self):
            self._solid = single_face_solid

        @property
        def solid(self):
            return self._solid

    class EmptySolidModel:
        def __init__(self):
            self._solid = Solid.empty()

        @property
        def solid(self):
            return self._solid

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_watertight_gate_mod",
        {
            "ReversedShellModel": ReversedShellModel,
            "SingleFaceModel": SingleFaceModel,
            "EmptySolidModel": EmptySolidModel,
        },
    )

    out_rev = tmp_path / "rev_shell"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.ReversedShellModel",
                "--allow-legacy",
                "--formats",
                "stl",
                "--out",
                str(out_rev),
            ]
        )
        == 1
    )
    m_rev = json.loads((out_rev / "manifest.json").read_text(encoding="utf-8"))
    assert m_rev["status"] == "error"
    assert m_rev["geometry"]["is_watertight"] is False
    assert any(e["code"] == "NON_WATERTIGHT_OUTPUT" for e in m_rev["errors"])
    assert "stl" in m_rev["artifacts"] and (out_rev / m_rev["artifacts"]["stl"]["path"]).is_file()

    out_face = tmp_path / "single_face"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.SingleFaceModel",
                "--allow-legacy",
                "--formats",
                "stl",
                "--out",
                str(out_face),
            ]
        )
        == 1
    )
    m_face = json.loads((out_face / "manifest.json").read_text(encoding="utf-8"))
    assert m_face["status"] == "error"
    assert m_face["geometry"]["is_watertight"] is None
    assert any(e["code"] == "NON_WATERTIGHT_OUTPUT" for e in m_face["errors"])

    out_empty = tmp_path / "empty_solid"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.EmptySolidModel",
                "--allow-legacy",
                "--out",
                str(out_empty),
            ]
        )
        == 1
    )
    m_empty = json.loads((out_empty / "manifest.json").read_text(encoding="utf-8"))
    assert m_empty["status"] == "error"
    assert m_empty["errors"][0]["code"] == "GEOMETRY_ERROR"


# ---------------------------------------------------------------------------
# Runtime profile read-tracking (single- & multi-profile internal readers)
# ---------------------------------------------------------------------------


def test_legacy_internal_profile_readers_single_and_multi_profile(monkeypatch, tmp_path):
    pytest.importorskip("OCP")

    class InternalSingleProfileReader:
        """Legacy class with NO profile constructor kwarg that calls get_profile() internally."""

        def __init__(self, size: float = 10.0):
            prof = get_profile()
            self._solid = _make_ocp_box_solid(size + prof.free.radial, size, size)

        @property
        def solid(self):
            return self._solid

    class InternalMultiProfileReader:
        """Legacy class reading two distinct ToleranceProfiles (like MotorMountPlate)."""

        def __init__(self, size: float = 10.0):
            p1 = resolve_profile(None)
            p2 = resolve_profile(
                ToleranceProfile(
                    name="legacy_zero",
                    process="other",
                    free=FitGrade(0.0, 0.0, 0.0),
                    slip=FitGrade(0.0, 0.0, 0.0),
                    press=FitGrade(0.0, 0.0, 0.0),
                )
            )
            self._solid = _make_ocp_box_solid(size + p1.free.radial + p2.free.radial, size, size)

        @property
        def solid(self):
            return self._solid

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_internal_profile_mod",
        {
            "InternalSingleProfileReader": InternalSingleProfileReader,
            "InternalMultiProfileReader": InternalMultiProfileReader,
        },
    )

    snap_file = tmp_path / "snap.json"
    snap_file.write_text(
        json.dumps(
            {
                "name": "snapshot_replay_v1",
                "process": "sla",
                "free": {"radial": 0.50, "axial": 0.20, "slot": 0.0},
                "slip": {"radial": 0.08, "axial": 0.20, "slot": 0.12},
                "press": {"radial": 0.04, "axial": 0.20, "slot": 0.0},
            }
        ),
        encoding="utf-8",
    )

    # Single-profile internal reader honors --profile @snap.json and records applied=True + process.
    out_single = tmp_path / "single"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.InternalSingleProfileReader",
                "--allow-legacy",
                "--profile",
                f"@{snap_file}",
                "--formats",
                "stl",
                "--out",
                str(out_single),
            ]
        )
        == 0
    )
    m_single = json.loads((out_single / "manifest.json").read_text(encoding="utf-8"))
    assert m_single["profile"]["applied"] is True
    assert m_single["profile"]["name"] == "snapshot_replay_v1"
    assert m_single["profile"]["process"] == "sla"
    assert m_single["profile"]["grades"]["free"]["radial"] == pytest.approx(0.50)
    assert m_single["manufacturing_intent"]["tolerances"]["process"] == "sla"
    assert m_single["cache_key_inputs"]["profile_sha256"] is not None
    # Geometry actually shifted by +0.50 mm from the snapshot!
    assert m_single["geometry"]["bbox"]["xlen"] == pytest.approx(10.50, abs=1e-3)
    assert "extensions" not in m_single["manufacturing_intent"]
    assert (
        m_single["manufacturing_intent"]["geometry_ref"]["source_sha256"]
        == m_single["artifacts"]["stl"]["sha256"]
    )

    # Identical grades with a different process must produce a distinct profile_sha256.
    snap_cnc = tmp_path / "snap_cnc.json"
    snap_cnc.write_text(
        json.dumps(
            {
                "name": "snapshot_replay_v1",
                "process": "cnc",
                "free": {"radial": 0.50, "axial": 0.20, "slot": 0.0},
                "slip": {"radial": 0.08, "axial": 0.20, "slot": 0.12},
                "press": {"radial": 0.04, "axial": 0.20, "slot": 0.0},
            }
        ),
        encoding="utf-8",
    )
    out_cnc = tmp_path / "single_cnc"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.InternalSingleProfileReader",
                "--allow-legacy",
                "--profile",
                f"@{snap_cnc}",
                "--formats",
                "stl",
                "--out",
                str(out_cnc),
            ]
        )
        == 0
    )
    m_cnc = json.loads((out_cnc / "manifest.json").read_text(encoding="utf-8"))
    assert m_cnc["profile"]["process"] == "cnc"
    assert m_cnc["manufacturing_intent"]["tolerances"]["process"] == "cnc"
    assert m_cnc["cache_key_inputs"]["profile_sha256"] != m_single["cache_key_inputs"]["profile_sha256"]

    # Snapshot missing 'process' is rejected cleanly with UNKNOWN_PROFILE.
    snap_no_proc = tmp_path / "snap_missing_process.json"
    snap_no_proc.write_text(
        json.dumps(
            {
                "name": "snapshot_missing_proc",
                "free": {"radial": 0.50, "axial": 0.20, "slot": 0.0},
                "slip": {"radial": 0.08, "axial": 0.20, "slot": 0.12},
                "press": {"radial": 0.04, "axial": 0.20, "slot": 0.0},
            }
        ),
        encoding="utf-8",
    )
    out_no_proc = tmp_path / "no_proc"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.InternalSingleProfileReader",
                "--allow-legacy",
                "--profile",
                f"@{snap_no_proc}",
                "--formats",
                "stl",
                "--out",
                str(out_no_proc),
            ]
        )
        == 1
    )
    m_no_proc = json.loads((out_no_proc / "manifest.json").read_text(encoding="utf-8"))
    assert m_no_proc["status"] == "error"
    assert m_no_proc["errors"][0]["code"] == "UNKNOWN_PROFILE"
    assert "process" in m_no_proc["errors"][0]["message"]

    # Multi-profile internal reader emits profiles_observed (including process) and hashes both.
    out_multi = tmp_path / "multi"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.InternalMultiProfileReader",
                "--allow-legacy",
                "--profile",
                f"@{snap_file}",
                "--formats",
                "stl",
                "--out",
                str(out_multi),
            ]
        )
        == 0
    )
    m_multi = json.loads((out_multi / "manifest.json").read_text(encoding="utf-8"))
    assert m_multi["profile"]["applied"] is True
    assert m_multi["profile"]["process"] == "sla"
    assert len(m_multi["profile"]["profiles_observed"]) == 2
    assert [(p["name"], p["process"]) for p in m_multi["profile"]["profiles_observed"]] == [
        ("snapshot_replay_v1", "sla"),
        ("legacy_zero", "other"),
    ]
    assert m_multi["cache_key_inputs"]["profile_sha256"] != m_single["cache_key_inputs"]["profile_sha256"]
    intent_obs = m_multi["manufacturing_intent"]["extensions"]["x-vibe-cading"]["profiles_observed"]
    assert [(p["name"], p["process"]) for p in intent_obs] == [
        ("snapshot_replay_v1", "sla"),
        ("legacy_zero", "other"),
    ]


# ---------------------------------------------------------------------------
# Subprocess --no-user-profiles isolation (cold-start .env + local/ suppression)
# ---------------------------------------------------------------------------


def test_subprocess_no_user_profiles_ignores_planted_dotenv_and_local_json(tmp_path):
    pytest.importorskip("OCP")

    # Plant an isolated working directory containing poisoned .env and local/print_profiles_user.json.
    work_cwd = tmp_path / "sandbox_cwd"
    (work_cwd / "local").mkdir(parents=True)
    (work_cwd / ".env").write_text("PRINT_PROFILE=ambient_evil\n", encoding="utf-8")
    (work_cwd / "local" / "print_profiles_user.json").write_text(
        json.dumps(
            {
                "ambient_evil": {
                    "process": "fdm",
                    "free": {"radial": 0.99, "axial": 0.99},
                    "slip": {"radial": 0.99, "axial": 0.99},
                    "press": {"radial": 0.99, "axial": 0.99},
                },
                "fdm_standard": {
                    "free": {"radial": 0.88, "axial": 0.88},
                    "slip": {"radial": 0.88, "axial": 0.88},
                    "press": {"radial": 0.88, "axial": 0.88},
                },
            }
        ),
        encoding="utf-8",
    )

    # Write a tiny backend-neutral test model module on PYTHONPATH.
    helper_mod_dir = tmp_path / "extra_mods"
    helper_mod_dir.mkdir()
    (helper_mod_dir / "probe_box.py").write_text(
        "from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox\n"
        "from vibe_cading.geometry import Solid\n"
        "from vibe_cading.print_settings import get_profile\n\n"
        "class ProbeBox:\n"
        "    def __init__(self):\n"
        "        p = get_profile()\n"
        "        self._solid = Solid(BRepPrimAPI_MakeBox(10.0 + p.free.radial, 10.0, 10.0).Shape())\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return self._solid\n",
        encoding="utf-8",
    )

    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "PRINT_PROFILE",
            "VIBE_ENV_PATH",
            "VIBE_IGNORE_USER_PROFILES",
            "VIBE_PRINT_PROFILES_USER_PATH",
            "VIBE_USER_CONFIG_DIR",
        )
    }
    env["PYTHONPATH"] = f"{_REPO_ROOT}{os.pathsep}{helper_mod_dir}"

    out_isolated = tmp_path / "out_isolated"
    proc = subprocess.run(
        [
            sys.executable,
            str(_REPO_ROOT / "vibe_cading" / "tools" / "design_build.py"),
            "--design",
            "probe_box.ProbeBox",
            "--allow-legacy",
            "--strict-profile",
            "--no-user-profiles",
            "--formats",
            "stl",
            "--out",
            str(out_isolated),
        ],
        cwd=str(work_cwd),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    manifest = json.loads((out_isolated / "manifest.json").read_text(encoding="utf-8"))
    # Must resolve shipped fdm_standard (radial 0.15), NOT ambient_evil (.env) or 0.88 override!
    assert manifest["profile"]["name"] == "fdm_standard"
    assert manifest["profile"]["grades"]["free"]["radial"] == pytest.approx(0.15)
    assert manifest["geometry"]["bbox"]["xlen"] == pytest.approx(10.15, abs=1e-3)

    # Asking explicitly for ambient_evil under --no-user-profiles --strict-profile fails UNKNOWN_PROFILE.
    out_evil = tmp_path / "out_evil"
    proc_evil = subprocess.run(
        [
            sys.executable,
            str(_REPO_ROOT / "vibe_cading" / "tools" / "design_build.py"),
            "--design",
            "probe_box.ProbeBox",
            "--allow-legacy",
            "--strict-profile",
            "--no-user-profiles",
            "--profile",
            "ambient_evil",
            "--out",
            str(out_evil),
        ],
        cwd=str(work_cwd),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc_evil.returncode == 1
    m_evil = json.loads((out_evil / "manifest.json").read_text(encoding="utf-8"))
    assert m_evil["errors"][0]["code"] == "UNKNOWN_PROFILE"


# ---------------------------------------------------------------------------
# Backend-gated model E2E tests (CadQuery legacy module & build123d CableClip)
# ---------------------------------------------------------------------------


@pytest.mark.cadquery_vtk
def test_cadquery_legacy_model_end_to_end_and_error_modes(monkeypatch, tmp_path):
    pytest.importorskip("cadquery")

    mod_dir = tmp_path / "cq_legacy_mods"
    mod_dir.mkdir()
    mod_name = "_test_cq_legacy_box_mod"
    (mod_dir / f"{mod_name}.py").write_text(
        "import cadquery as cq\n"
        "from vibe_cading.geometry import Solid\n\n"
        "class LegacyCqBox:\n"
        "    def __init__(self, size: float = 10.0):\n"
        "        self._solid = Solid.from_native(cq.Workplane('XY').box(size, size, size))\n"
        "    @property\n"
        "    def solid(self) -> Solid:\n"
        "        return self._solid\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(mod_dir))
    sys.modules.pop(mod_name, None)
    try:
        params_file = tmp_path / "cq_params.json"
        params_file.write_text(
            json.dumps({"size": 12.0}),
            encoding="utf-8",
        )
        out_dir = tmp_path / "cq_out"

        rc = DB.main(
            [
                "--design",
                f"{mod_name}.LegacyCqBox",
                "--allow-legacy",
                "--params",
                f"@{params_file}",
                "--profile",
                "fdm_standard",
                "--strict-profile",
                "--no-user-profiles",
                "--formats",
                "stl,glb,step",
                "--out",
                str(out_dir),
            ]
        )
        assert rc == 0
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["manifest_version"] == "1.0"
        assert manifest["status"] == "ok"
        assert manifest["coordinate_frame"] == "cad_z_up_mm"
        assert manifest["parts"] is None
        assert manifest["design"]["backend"] == "cadquery"
        assert manifest["profile"]["applied"] is False
        assert manifest["profile"]["grades"] is None
        assert manifest["cache_key_inputs"]["profile_sha256"] is None
        assert manifest["cache_key_inputs"]["assets_sha256"] is None
        assert "cadquery" in manifest["cache_key_inputs"]["kernel_versions"]
        assert any(
            k in manifest["cache_key_inputs"]["kernel_versions"]
            for k in ("cadquery-ocp", "cadquery-ocp-novtk")
        )
        assert manifest["geometry"]["is_watertight"] is True
        assert manifest["geometry"]["solid_count"] >= 1
        assert manifest["geometry"]["volume_mm3"] > 0.0
        assert manifest["geometry"]["triangle_count"] > 0

        for fmt in ("stl", "glb", "step"):
            art = manifest["artifacts"][fmt]
            assert art["path"] == f"legacy-cq-box.{fmt}"
            assert not Path(art["path"]).is_absolute()
            art_path = out_dir / art["path"]
            assert art_path.is_file()
            assert art["bytes"] == art_path.stat().st_size
            assert art["sha256"] == _sha256_file(art_path)

        # --formats 3mf succeeds with embedded ManufacturingIntent (+ optional sidecar and STEP).
        from vibe_cading.design import read_intent_file
        from vibe_cading.geometry.threemf import inspect_3mf, read_3mf_intent, read_3mf_source_step

        out_3mf = tmp_path / "cq_3mf"
        rc_3mf = DB.main(
            [
                "--design",
                f"{mod_name}.LegacyCqBox",
                "--allow-legacy",
                "--params",
                f"@{params_file}",
                "--formats",
                "3mf",
                "--embed-step",
                "--intent-sidecar",
                "--out",
                str(out_3mf),
            ]
        )
        assert rc_3mf == 0
        m_3mf = json.loads((out_3mf / "manifest.json").read_text(encoding="utf-8"))
        assert m_3mf["status"] == "ok"
        assert m_3mf["manufacturing_intent"]["schema_version"] == "1.0"
        art_3mf = m_3mf["artifacts"]["3mf"]
        path_3mf = out_3mf / art_3mf["path"]
        assert path_3mf.is_file()
        assert art_3mf["sha256"] == _sha256_file(path_3mf)
        assert inspect_3mf(path_3mf)["has_intent"] is True
        assert inspect_3mf(path_3mf)["has_source_step"] is True
        assert read_3mf_intent(path_3mf) is not None
        assert read_3mf_source_step(path_3mf) is not None
        sidecar_path = out_3mf / m_3mf["artifacts"]["intent"]["path"]
        assert read_intent_file(sidecar_path) == read_3mf_intent(path_3mf)

        # Truly unsupported format (e.g. 'obj') and --embed-step without '3mf' fail FORMAT_UNSUPPORTED.
        out_obj = tmp_path / "cq_obj"
        rc_obj = DB.main(
            [
                "--design",
                f"{mod_name}.LegacyCqBox",
                "--allow-legacy",
                "--params",
                f"@{params_file}",
                "--formats",
                "obj",
                "--out",
                str(out_obj),
            ]
        )
        assert rc_obj == 1
        m_obj = json.loads((out_obj / "manifest.json").read_text(encoding="utf-8"))
        assert m_obj["status"] == "error"
        assert m_obj["errors"][0]["code"] == "FORMAT_UNSUPPORTED"

        out_bad_embed = tmp_path / "cq_bad_embed"
        rc_embed = DB.main(
            [
                "--design",
                f"{mod_name}.LegacyCqBox",
                "--allow-legacy",
                "--params",
                f"@{params_file}",
                "--formats",
                "stl",
                "--embed-step",
                "--out",
                str(out_bad_embed),
            ]
        )
        assert rc_embed == 1
        m_embed = json.loads((out_bad_embed / "manifest.json").read_text(encoding="utf-8"))
        assert m_embed["status"] == "error"
        assert m_embed["errors"][0]["code"] == "FORMAT_UNSUPPORTED"

        # --strict-profile rejects unknown name, empty string, and malformed @profile.json.
        bad_prof = tmp_path / "bad_profile.json"
        bad_prof.write_text('{"name": "broken", "free": {"radial": 0.1}}', encoding="utf-8")
        for prof_arg in ("does_not_exist", "", f"@{bad_prof}"):
            out_prof = tmp_path / f"prof_err_{abs(hash(prof_arg))}"
            rc_p = DB.main(
                [
                    "--design",
                    f"{mod_name}.LegacyCqBox",
                    "--allow-legacy",
                    "--params",
                    f"@{params_file}",
                    "--profile",
                    prof_arg,
                    "--strict-profile",
                    "--out",
                    str(out_prof),
                ]
            )
            assert rc_p == 1
            m_p = json.loads((out_prof / "manifest.json").read_text(encoding="utf-8"))
            assert m_p["errors"][0]["code"] == "UNKNOWN_PROFILE"
    finally:
        sys.modules.pop(mod_name, None)


def test_build123d_cable_clip_end_to_end(tmp_path):
    pytest.importorskip("build123d")

    out_dir = tmp_path / "clip_out"
    rc = DB.main(
        [
            "--design",
            "vibe_cading.mechanical.enclosures.cable_clip.CableClip",
            "--allow-legacy",
            "--params",
            '{"cable_diameter": 6.0, "width": 10.0}',
            "--profile",
            "fdm_standard",
            "--strict-profile",
            "--no-user-profiles",
            "--formats",
            "stl,glb,step,3mf",
            "--out",
            str(out_dir),
        ]
    )
    assert rc == 0
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == "1.0"
    assert manifest["status"] == "ok"
    assert manifest["design"]["backend"] == "build123d"
    assert manifest["profile"]["applied"] is True
    assert manifest["profile"]["name"] == "fdm_standard"
    assert manifest["cache_key_inputs"]["profile_sha256"] is not None
    assert "build123d" in manifest["cache_key_inputs"]["kernel_versions"]
    assert any(
        k in manifest["cache_key_inputs"]["kernel_versions"]
        for k in ("cadquery-ocp", "cadquery-ocp-novtk")
    )
    assert manifest["geometry"]["is_watertight"] is True
    assert manifest["manufacturing_intent"]["schema_version"] == "1.0"
    assert manifest["manufacturing_intent"]["tolerances"]["profile_name"] == "fdm_standard"
    assert manifest["manufacturing_intent"]["tolerances"]["applied"] is True
    for fmt in ("stl", "glb", "step", "3mf"):
        art = manifest["artifacts"][fmt]
        art_path = out_dir / art["path"]
        assert art_path.is_file()
        assert art["sha256"] == _sha256_file(art_path)
    from vibe_cading.geometry.threemf import read_3mf_intent

    parsed_intent = read_3mf_intent(out_dir / manifest["artifacts"]["3mf"]["path"])
    assert parsed_intent is not None
    assert parsed_intent.to_dict() == manifest["manufacturing_intent"]


def test_design_build_declared_and_invalid_manufacturing_intent(tmp_path, monkeypatch):
    """design_build merges declared manufacturing_intent() and maps bad hooks to INVALID_DESIGN."""
    pytest.importorskip("build123d")
    from vibe_cading.geometry.threemf import read_3mf_intent

    mod_dir = tmp_path / "db_intent_mods"
    mod_dir.mkdir()
    mod_name = "_test_db_intent_models"
    (mod_dir / f"{mod_name}.py").write_text(
        "from vibe_cading.design import (\n"
        "    ManufacturingIntent, MaterialIntent, MaterialRecommendation,\n"
        "    PartIdentity, ToleranceContract,\n"
        ")\n"
        "from vibe_cading.mechanical.enclosures.cable_clip import CableClip\n"
        "class GoodIntentClip:\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return CableClip(profile='petg').solid\n"
        "    def manufacturing_intent(self) -> ManufacturingIntent:\n"
        "        return ManufacturingIntent(\n"
        "            part=PartIdentity(name='good_intent_clip'),\n"
        "            tolerances=ToleranceContract(baked_in=True, profile_name='petg'),\n"
        "            material=MaterialIntent(\n"
        "                recommended=(MaterialRecommendation(family='ASA', reason='Outdoor UV'),),\n"
        "            ),\n"
        "        )\n"
        "class BadIntentClip:\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return CableClip(profile='fdm_standard').solid\n"
        "    def manufacturing_intent(self):\n"
        "        return 'not_a_ManufacturingIntent'\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(mod_dir))
    sys.modules.pop(mod_name, None)
    try:
        out_ok = tmp_path / "good_out"
        rc_ok = DB.main(
            [
                "--design",
                f"{mod_name}.GoodIntentClip",
                "--allow-legacy",
                "--formats",
                "3mf",
                "--out",
                str(out_ok),
            ]
        )
        assert rc_ok == 0
        m_ok = json.loads((out_ok / "manifest.json").read_text(encoding="utf-8"))
        assert m_ok["manufacturing_intent"]["material"]["recommended"][0]["family"] == "ASA"
        loaded = read_3mf_intent(out_ok / m_ok["artifacts"]["3mf"]["path"])
        assert loaded is not None and loaded.to_dict() == m_ok["manufacturing_intent"]

        out_bad = tmp_path / "bad_out"
        rc_bad = DB.main(
            [
                "--design",
                f"{mod_name}.BadIntentClip",
                "--allow-legacy",
                "--formats",
                "3mf",
                "--out",
                str(out_bad),
            ]
        )
        assert rc_bad == 1
        m_bad = json.loads((out_bad / "manifest.json").read_text(encoding="utf-8"))
        assert m_bad["status"] == "error"
        assert m_bad["errors"][0]["code"] == "INVALID_DESIGN"
    finally:
        sys.modules.pop(mod_name, None)


def test_design_build_3mf_embed_step_sha256_and_multi_solid_assembly(monkeypatch, tmp_path):
    """design_build splits multi-solid compounds under <components> and hashes embedded STEP."""
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from vibe_cading.design import (
        BodySpec,
        ManufacturingIntent,
        PartIdentity,
        ToleranceContract,
        extract_intent_from_step_file,
        read_intent_file,
    )
    from vibe_cading.geometry import Solid
    from vibe_cading.geometry.threemf import inspect_3mf, read_3mf_intent, read_3mf_source_step

    class DualBodyDesign:
        def __init__(self):
            b1 = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 10.0, 8.0, 4.0).Shape())
            b2 = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 10.0), 6.0, 6.0, 5.0).Shape())
            self._solid = Solid.compound([b1, b2])

        @property
        def solid(self):
            return self._solid

        def manufacturing_intent(self) -> ManufacturingIntent:
            return ManufacturingIntent(
                part=PartIdentity(
                    name="dual_body_design",
                    bodies=(
                        BodySpec(id="base", name="base_plate", role="structural"),
                        BodySpec(id="cap", name="top_cap", role="flexible"),
                    ),
                ),
                tolerances=ToleranceContract(baked_in=True, profile_name="petg"),
            )

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_db_dual_body_mod",
        {"DualBodyDesign": DualBodyDesign},
    )

    out_dir = tmp_path / "dual_out"
    rc = DB.main(
        [
            "--design",
            f"{mod_name}.DualBodyDesign",
            "--allow-legacy",
            "--formats",
            "3mf,step",
            "--embed-step",
            "--intent-sidecar",
            "--out",
            str(out_dir),
        ]
    )
    assert rc == 0
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "ok"
    assert manifest["geometry"]["solid_count"] == 2

    path_3mf = out_dir / manifest["artifacts"]["3mf"]["path"]
    path_step = out_dir / manifest["artifacts"]["step"]["path"]
    path_sc = out_dir / manifest["artifacts"]["intent"]["path"]

    info = inspect_3mf(path_3mf)
    assert info["is_assembly"] is True
    assert len(info["assemblies"]) == 1
    assert [o["name"] for o in info["objects"]] == ["base_plate", "top_cap"]
    assert info["objects"][1]["bbox_mm"]["min"][2] == pytest.approx(10.0, abs=0.05)

    # Distinct per-body <basematerials> colors separate structural vs flexible bodies.
    import xml.etree.ElementTree as ET
    import zipfile

    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(path_3mf, "r") as zf:
        root = ET.fromstring(zf.read("3D/3dmodel.model"))
    base_colors = [b.attrib["displaycolor"] for b in root.findall("./m:resources/m:basematerials/m:base", ns)]
    assert base_colors == ["#4169E1FF", "#FF8C00FF"]

    embedded_step = read_3mf_source_step(path_3mf)
    assert embedded_step is not None
    assert embedded_step == path_step.read_bytes()
    expected_sha = hashlib.sha256(embedded_step).hexdigest()

    assert manifest["manufacturing_intent"]["geometry_ref"]["source_sha256"] == expected_sha
    intent_3mf = read_3mf_intent(path_3mf)
    assert intent_3mf is not None
    assert intent_3mf.to_dict() == manifest["manufacturing_intent"]
    assert read_intent_file(path_sc) == intent_3mf

    step_intent = extract_intent_from_step_file(path_step)
    assert step_intent is not None
    assert step_intent.geometry_ref is not None
    assert step_intent.geometry_ref.source_sha256 is None


def test_design_build_body_colors_same_role_mismatch_warning_and_stale_stl_sha(monkeypatch, tmp_path):
    """design_build separates same-role bodies, warns on fused body mismatch, and refreshes stale STL SHA."""
    pytest.importorskip("OCP")
    import xml.etree.ElementTree as ET
    import zipfile

    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from vibe_cading.design import (
        BodySpec,
        GeometryRef,
        ManufacturingIntent,
        PartIdentity,
        ToleranceContract,
        read_intent_file,
    )
    from vibe_cading.geometry import Solid

    class TwoStructuralBodies:
        def __init__(self):
            b1 = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 8.0, 8.0, 4.0).Shape())
            b2 = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 8.0), 8.0, 8.0, 4.0).Shape())
            self._solid = Solid.compound([b1, b2])

        @property
        def solid(self):
            return self._solid

        def manufacturing_intent(self) -> ManufacturingIntent:
            return ManufacturingIntent(
                part=PartIdentity(
                    name="two_structural",
                    bodies=(
                        BodySpec(id="a", name="left_half", role="structural"),
                        BodySpec(id="b", name="right_half", role="structural"),
                    ),
                ),
                tolerances=ToleranceContract(baked_in=True, profile_name="fdm_standard"),
            )

    class FusedMismatchAndStaleStl:
        def __init__(self):
            self._solid = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 10.0, 10.0, 5.0).Shape())

        @property
        def solid(self):
            return self._solid

        def manufacturing_intent(self) -> ManufacturingIntent:
            bb = self._solid.bounding_box()
            return ManufacturingIntent(
                part=PartIdentity(
                    name="fused_stale",
                    bodies=(
                        BodySpec(id="a", name="body_a", role="structural"),
                        BodySpec(id="b", name="body_b", role="flexible"),
                    ),
                ),
                geometry_ref=GeometryRef(
                    bbox_min_mm=(bb.xmin, bb.ymin, bb.zmin),
                    bbox_max_mm=(bb.xmax, bb.ymax, bb.zmax),
                    body_count=1,
                    source_format="stl",
                    source_sha256="0" * 64,
                ),
                tolerances=ToleranceContract(baked_in=True, profile_name="fdm_standard"),
            )

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_db_issue143_mod",
        {
            "TwoStructuralBodies": TwoStructuralBodies,
            "FusedMismatchAndStaleStl": FusedMismatchAndStaleStl,
        },
    )

    # 1. Two same-role structural bodies still get distinct <basematerials> colors.
    out_two = tmp_path / "two_struct"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.TwoStructuralBodies",
                "--allow-legacy",
                "--formats",
                "3mf",
                "--out",
                str(out_two),
            ]
        )
        == 0
    )
    m_two = json.loads((out_two / "manifest.json").read_text(encoding="utf-8"))
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(out_two / m_two["artifacts"]["3mf"]["path"], "r") as zf:
        root = ET.fromstring(zf.read("3D/3dmodel.model"))
    colors = [b.attrib["displaycolor"] for b in root.findall("./m:resources/m:basematerials/m:base", ns)]
    assert len(colors) == 2 and len(set(colors)) == 2

    # 2. Single-solid model declaring 2 part.bodies warns on 3mf export.
    out_fused = tmp_path / "fused_3mf"
    with pytest.warns(UserWarning, match="Declared part.bodies count"):
        assert (
            DB.main(
                [
                    "--design",
                    f"{mod_name}.FusedMismatchAndStaleStl",
                    "--allow-legacy",
                    "--formats",
                    "3mf",
                    "--out",
                    str(out_fused),
                ]
            )
            == 0
        )

    # 3. STL export overwrites stale declared source_sha256 with actual STL digest.
    out_stl = tmp_path / "stale_stl"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.FusedMismatchAndStaleStl",
                "--allow-legacy",
                "--formats",
                "stl",
                "--intent-sidecar",
                "--out",
                str(out_stl),
            ]
        )
        == 0
    )
    m_stl = json.loads((out_stl / "manifest.json").read_text(encoding="utf-8"))
    stl_sha = m_stl["artifacts"]["stl"]["sha256"]
    assert stl_sha != "0" * 64
    assert m_stl["manufacturing_intent"]["geometry_ref"]["source_sha256"] == stl_sha
    sc_intent = read_intent_file(out_stl / m_stl["artifacts"]["intent"]["path"])
    assert sc_intent.geometry_ref is not None and sc_intent.geometry_ref.source_sha256 == stl_sha


def test_design_build_assembly_emits_multi_node_glb_named_3mf_xcaf_step_and_manifest_parts(
    monkeypatch, tmp_path
):
    """Assemblies emit multi-node GLB with Y-up extras, named 3MF, XCAF STEP, and manifest['parts']."""
    pytest.importorskip("build123d")
    import struct
    import xml.etree.ElementTree as ET
    import zipfile

    from vibe_cading.design import (
        BodySpec,
        ManufacturingIntent,
        PartIdentity,
        ToleranceContract,
        extract_intent_from_step_file,
    )
    from vibe_cading.geometry import Assembly, import_step
    from vibe_cading.geometry.threemf import inspect_3mf, read_3mf_intent, read_3mf_source_step

    # 1. Real shipped assembly: RcWheel
    out_wheel = tmp_path / "rc_wheel_out"
    rc = DB.main(
        [
            "--design",
            "vibe_cading.rc.wheels.assembly.RcWheel",
            "--allow-legacy",
            "--params",
            '{"preset": "2.2_mt"}',
            "--profile",
            "fdm_standard",
            "--formats",
            "glb,3mf,step,stl",
            "--embed-step",
            "--out",
            str(out_wheel),
        ]
    )
    assert rc == 0
    manifest = json.loads((out_wheel / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "ok"
    assert manifest["geometry"]["component_count"] == 2
    assert isinstance(manifest["parts"], list) and len(manifest["parts"]) == 2
    assert [p["name"] for p in manifest["parts"]] == ["WheelRim", "WheelHub"]
    assert manifest["parts"][0]["color_hex"] == "#ffd700"
    assert manifest["parts"][1]["color_hex"] == "#4169e1"
    # Manifest explosion_vector is CAD Z-up
    assert manifest["parts"][0]["explosion_vector"] == [0.0, 0.0, 0.0]
    assert manifest["parts"][1]["explosion_vector"] == [0.0, 0.0, -1.0]
    assert manifest["parts"][0]["material_role"] == "structural"
    assert manifest["parts"][0]["solid_count"] == 1
    assert manifest["parts"][0]["triangles"] > 0
    assert "xlen" in manifest["parts"][0]["bbox_mm"]

    # GLB has 2 nodes with glTF Y-up explosion_vector ([0, 0, -1] CAD -> [0, -1, 0] glTF)
    glb_bytes = (out_wheel / manifest["artifacts"]["glb"]["path"]).read_bytes()
    json_len, _ = struct.unpack_from("<II", glb_bytes, 12)
    gltf = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8").rstrip(" "))
    assert [n["name"] for n in gltf["nodes"]] == ["WheelRim", "WheelHub"]
    assert gltf["nodes"][1]["extras"]["vibe_cading"]["explosion_vector"] == [0.0, -1.0, 0.0]

    # 3MF has named colored components + synthesized part.bodies + embedded XCAF STEP
    path_3mf = out_wheel / manifest["artifacts"]["3mf"]["path"]
    info_3mf = inspect_3mf(path_3mf)
    assert info_3mf["is_assembly"] is True
    assert [o["name"] for o in info_3mf["objects"]] == ["WheelRim", "WheelHub"]
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(path_3mf, "r") as zf:
        root = ET.fromstring(zf.read("3D/3dmodel.model"))
    colors = [b.attrib["displaycolor"] for b in root.findall("./m:resources/m:basematerials/m:base", ns)]
    assert colors == ["#FFD700FF", "#4169E1FF"]
    intent_3mf = read_3mf_intent(path_3mf)
    assert intent_3mf is not None
    assert [b.name for b in intent_3mf.part.bodies] == ["WheelRim", "WheelHub"]

    # XCAF STEP preserves names, colors, intent, and round-trips solid_count == 2
    path_step = out_wheel / manifest["artifacts"]["step"]["path"]
    step_text = path_step.read_text(encoding="utf-8", errors="replace")
    assert "WheelRim" in step_text and "WheelHub" in step_text and "COLOUR_RGB" in step_text
    assert read_3mf_source_step(path_3mf) == path_step.read_bytes()
    assert import_step(path_step).solid_count == 2
    assert extract_intent_from_step_file(path_step) is not None

    # 2. AssemblyProtocol-only class (no .solid!) succeeds and preserves declared part.bodies when present
    class ProtocolOnlyAsm:
        def assembly_pieces(self):
            return [
                (_make_ocp_box_solid(6.0, 6.0, 3.0), "BottomPlate", "steelblue"),
                (_make_ocp_box_solid(4.0, 4.0, 3.0).translate((0.0, 0.0, 4.0)), "TopLid", "gold"),
            ]

    class DeclaredBodiesAsm:
        def to_assembly(self):
            asm = Assembly("DeclaredBodiesAsm")
            asm.add(_make_ocp_box_solid(5.0, 5.0, 3.0), name="PartOne", color="coral")
            asm.add(
                _make_ocp_box_solid(5.0, 5.0, 3.0).translate((0.0, 0.0, 5.0)),
                name="PartTwo",
                color="teal",
                material_role="flexible",
                material_hint="TPU",
            )
            return asm

        def assembly_pieces(self):
            return self.to_assembly().assembly_pieces()

        def manufacturing_intent(self) -> ManufacturingIntent:
            return ManufacturingIntent(
                part=PartIdentity(
                    name="declared_bodies_asm",
                    bodies=(
                        BodySpec(id="custom_one", name="PartOne", role="cosmetic"),
                        BodySpec(id="custom_two", name="PartTwo", role="flexible"),
                    ),
                ),
                tolerances=ToleranceContract(baked_in=True, profile_name="fdm_standard"),
            )

    mod_name = _register_temp_module(
        monkeypatch,
        "_test_db_asm_proto_mod",
        {
            "ProtocolOnlyAsm": ProtocolOnlyAsm,
            "DeclaredBodiesAsm": DeclaredBodiesAsm,
        },
    )

    out_proto = tmp_path / "proto_only_out"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.ProtocolOnlyAsm",
                "--allow-legacy",
                "--formats",
                "glb,3mf",
                "--out",
                str(out_proto),
            ]
        )
        == 0
    )
    m_proto = json.loads((out_proto / "manifest.json").read_text(encoding="utf-8"))
    assert m_proto["geometry"]["component_count"] == 2
    assert [p["name"] for p in m_proto["parts"]] == ["BottomPlate", "TopLid"]

    out_decl = tmp_path / "decl_bodies_out"
    assert (
        DB.main(
            [
                "--design",
                f"{mod_name}.DeclaredBodiesAsm",
                "--allow-legacy",
                "--formats",
                "3mf",
                "--out",
                str(out_decl),
            ]
        )
        == 0
    )
    m_decl = json.loads((out_decl / "manifest.json").read_text(encoding="utf-8"))
    # Declared part.bodies must be preserved verbatim (id='custom_one', role='cosmetic')
    assert m_decl["manufacturing_intent"]["part"]["bodies"][0]["id"] == "custom_one"
    assert m_decl["manufacturing_intent"]["part"]["bodies"][0]["role"] == "cosmetic"
