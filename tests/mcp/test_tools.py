# SPDX-License-Identifier: Apache-2.0

"""Handler unit tests for ``vibe_cading.mcp.tools`` (R2/R4/R10).

These call each tool handler **directly** — no MCP SDK, no subprocess.  They run
in the ``mcp``-absent test stages, which is what *enforces* the SDK-free
discipline of ``tools.py`` (a stray top-level ``import mcp`` would fail
collection here).  Geometry rows require ``build123d`` (and PNG/sheet rows
require ``vtk``).
"""

from __future__ import annotations

import json
import sys
import tempfile
import types
from pathlib import Path

import pytest

from vibe_cading.mcp import tools as T
from vibe_cading.mcp.contract import TOOL_CONTRACT_VERSION

# A real, cheap class present in the committed engine_api.json.
_REAL_FQN = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
_REAL_NAME = "LegoTechnicBeam"
_REAL_PARAMS = {"length_in_studs": 3}


# --------------------------------------------------------------------------
# Test #2 — list_engine_classes: reads committed JSON, deterministic, filters
# --------------------------------------------------------------------------

def test_list_engine_classes_reads_committed_json():
    r = T.list_engine_classes({})
    assert r["tool_contract_version"] == TOOL_CONTRACT_VERSION
    # engine_api_schema_version comes verbatim from the committed JSON.
    assert r["engine_api_schema_version"]
    # count == len(classes) invariant.
    assert r["count"] == len(r["classes"])
    assert r["count"] > 0
    # summary fields only (not the full record).
    sample = r["classes"][0]
    assert set(sample.keys()) == {"fqn", "name", "module", "doc_summary"}


def test_list_engine_classes_deterministic():
    # Same JSON ⇒ byte-identical introspection output (R2 / NFC determinism).
    a = json.dumps(T.list_engine_classes({}), sort_keys=True)
    b = json.dumps(T.list_engine_classes({}), sort_keys=True)
    assert a == b


def test_list_engine_classes_module_prefix_filter():
    full = T.list_engine_classes({})["count"]
    filtered = T.list_engine_classes({"module_prefix": "vibe_cading.mechanical"})
    assert 0 < filtered["count"] < full
    assert all(
        c["fqn"].startswith("vibe_cading.mechanical")
        or c["module"].startswith("vibe_cading.mechanical")
        for c in filtered["classes"]
    )


def test_list_engine_classes_name_contains_filter():
    filtered = T.list_engine_classes({"name_contains": "beam"})
    assert filtered["count"] >= 1
    # case-insensitive substring on the short name.
    assert all("beam" in c["name"].lower() for c in filtered["classes"])


# --------------------------------------------------------------------------
# Test #3 — query_engine_class: fqn hit, short fallback, ambiguous, miss
# --------------------------------------------------------------------------

def test_query_engine_class_exact_fqn():
    r = T.query_engine_class({"class_key": _REAL_FQN})
    assert r["class"]["fqn"] == _REAL_FQN
    assert r["class"]["name"] == _REAL_NAME
    # full record carries constructors/result_accessor verbatim.
    assert "constructors" in r["class"]
    assert "result_accessor" in r["class"]
    assert r["tool_contract_version"] == TOOL_CONTRACT_VERSION


def test_query_engine_class_short_name_fallback():
    r = T.query_engine_class({"class_key": _REAL_NAME})
    assert r["class"]["fqn"] == _REAL_FQN


def test_query_engine_class_miss_raises_class_not_found():
    with pytest.raises(T._ToolError) as exc:
        T.query_engine_class({"class_key": "no.such.Class"})
    assert exc.value.error_code == "class_not_found"


def test_query_engine_class_ambiguous_short_name(monkeypatch):
    # The real catalog has no duplicate short names, so synthesize one to prove
    # ambiguity is reported (never silently resolved).
    fake_api = {
        "schema_version": "1.1",
        "classes": [
            {"fqn": "a.b.Dup", "name": "Dup", "module": "a.b"},
            {"fqn": "c.d.Dup", "name": "Dup", "module": "c.d"},
        ],
    }
    monkeypatch.setattr(T, "_load_engine_api", lambda: fake_api)
    with pytest.raises(T._ToolError) as exc:
        T.query_engine_class({"class_key": "Dup"})
    assert exc.value.error_code == "ambiguous_class"
    # both candidate fqns are surfaced in the detail.
    assert "a.b.Dup" in exc.value.detail and "c.d.Dup" in exc.value.detail


def test_query_engine_class_match_short_forces_short_path(monkeypatch):
    # match='short' must NOT match on fqn even if the key looks like an fqn.
    fake_api = {
        "schema_version": "1.1",
        "classes": [{"fqn": "a.b.Widget", "name": "Widget", "module": "a.b"}],
    }
    monkeypatch.setattr(T, "_load_engine_api", lambda: fake_api)
    # key == the fqn but match='short' -> short-name lookup fails -> miss.
    with pytest.raises(T._ToolError) as exc:
        T.query_engine_class({"class_key": "a.b.Widget", "match": "short"})
    assert exc.value.error_code == "class_not_found"


# --------------------------------------------------------------------------
# Test #6 — compile_model step output under a namespaced OS-temp dir
# --------------------------------------------------------------------------

def test_compile_model_step_output_under_temp():
    pytest.importorskip("build123d")
    r = T.compile_model({"class_path": _REAL_FQN, "params": _REAL_PARAMS})
    assert r["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert r["geometry_summary"]["solids"] == 1
    assert r["geometry_summary"]["topology_ok"] is True
    assert r["geometry_summary"]["volume_mm3"] > 0.0
    assert "xspan" in r["geometry_summary"]["bbox"]
    assert len(r["artifacts"]) == 1
    art = r["artifacts"][0]
    assert art["format"] == "step"
    p = Path(art["path"])
    assert p.exists()
    # under the OS temp root, namespaced, NOT in the repo tree.
    assert str(p).startswith(tempfile.gettempdir())
    assert "vibe_cading_mcp_" in str(p)
    repo_root = Path(__file__).resolve().parent.parent.parent
    assert not str(p).startswith(str(repo_root))


@pytest.mark.cadquery_vtk
def test_compile_model_single_instantiation_across_outputs(monkeypatch):
    pytest.importorskip("build123d")
    pytest.importorskip("vtk")
    from vibe_cading.tools import model_loader

    calls = 0
    orig_load_class = model_loader.load_class

    def _counting_load_class(dotted):
        nonlocal calls
        calls += 1
        return orig_load_class(dotted)

    monkeypatch.setattr(model_loader, "load_class", _counting_load_class)
    r = T.compile_model(
        {
            "class_path": _REAL_FQN,
            "params": _REAL_PARAMS,
            "outputs": ["step", "svg", "png", "sheet"],
            "return_inline": True,
        }
    )
    assert calls == 1
    fmts = {a["format"] for a in r["artifacts"]}
    assert fmts == {"step", "svg", "png", "sheet"}
    for art in r["artifacts"]:
        assert Path(art["path"]).exists()
        if art["format"] in ("png", "sheet"):
            assert art["inline_attached"] is True


@pytest.mark.cadquery_vtk
def test_compile_model_png_over_cap_omits_inline_attached(monkeypatch):
    pytest.importorskip("build123d")
    pytest.importorskip("vtk")
    monkeypatch.setattr(T, "MAX_INLINE_PNG_BYTES", 1)
    r = T.compile_model(
        {
            "class_path": _REAL_FQN,
            "params": _REAL_PARAMS,
            "outputs": ["png"],
            "return_inline": True,
        }
    )
    art = r["artifacts"][0]
    assert "inline_attached" not in art
    assert art["note"] == "png exceeded inline cap; path-only"
    assert Path(art["path"]).exists()


def test_compile_model_stl_output():
    pytest.importorskip("build123d")
    r = T.compile_model(
        {"class_path": _REAL_FQN, "params": _REAL_PARAMS, "outputs": ["stl"]}
    )
    art = r["artifacts"][0]
    assert art["format"] == "stl"
    assert Path(art["path"]).exists()


# --------------------------------------------------------------------------
# Test #7 — compile_model svg via export_previews; inline cap behaviour
# --------------------------------------------------------------------------

def test_compile_model_svg_inline_under_cap():
    pytest.importorskip("build123d")
    r = T.compile_model(
        {
            "class_path": _REAL_FQN,
            "params": _REAL_PARAMS,
            "outputs": ["svg"],
            "return_inline": True,
        }
    )
    art = r["artifacts"][0]
    assert art["format"] == "svg"
    assert art["view"] == "iso_ne"
    assert Path(art["path"]).exists()
    # a small beam SVG is well under 256 KiB -> inline present, no note.
    assert "inline" in art
    assert art["inline"].lstrip().startswith("<")
    assert "note" not in art


def test_compile_model_svg_no_inline_by_default():
    pytest.importorskip("build123d")
    r = T.compile_model(
        {"class_path": _REAL_FQN, "params": _REAL_PARAMS, "outputs": ["svg"]}
    )
    art = r["artifacts"][0]
    assert "inline" not in art  # default return_inline=false -> path only
    assert "path" in art


def test_compile_model_svg_over_cap_omits_inline(monkeypatch):
    pytest.importorskip("build123d")
    # Force the cap to 1 byte so any real SVG exceeds it.
    monkeypatch.setattr(T, "MAX_INLINE_SVG_BYTES", 1)
    r = T.compile_model(
        {
            "class_path": _REAL_FQN,
            "params": _REAL_PARAMS,
            "outputs": ["svg"],
            "return_inline": True,
        }
    )
    art = r["artifacts"][0]
    assert "inline" not in art
    assert art["note"] == "svg exceeded inline cap; path-only"
    assert Path(art["path"]).exists()  # path still returned


# --------------------------------------------------------------------------
# Test #14 — Apache-2.0 SPDX header presence on every non-empty MCP .py
# --------------------------------------------------------------------------

def test_new_mcp_files_carry_license_header():
    repo_root = Path(__file__).resolve().parent.parent.parent
    snippet = "SPDX-License-Identifier: Apache-2.0"
    new_files = [
        repo_root / "vibe_cading" / "mcp" / "__init__.py",
        repo_root / "vibe_cading" / "mcp" / "__main__.py",
        repo_root / "vibe_cading" / "mcp" / "server.py",
        repo_root / "vibe_cading" / "mcp" / "tools.py",
        repo_root / "vibe_cading" / "mcp" / "context.py",
        repo_root / "vibe_cading" / "mcp" / "contract.py",
        repo_root / "vibe_cading" / "tools" / "check_mcp_import_isolation.py",
    ]
    for f in new_files:
        assert f.exists(), f"{f} missing"
        head = "\n".join(f.read_text(encoding="utf-8").splitlines()[:5])
        assert snippet in head, f"{f} missing Apache-2.0 SPDX header"


# --------------------------------------------------------------------------
# Tools 5-7 — inspect_model, section_model, check_interference
# --------------------------------------------------------------------------

def test_inspect_model_pass_and_step_fail(tmp_path):
    pytest.importorskip("build123d")
    from tests._geom_probe import box_solid

    r_ok = T.inspect_model(
        {
            "class_path": _REAL_FQN,
            "params": _REAL_PARAMS,
            "checks": ["topology", "summary", "holes", "faces"],
        }
    )
    assert r_ok["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert r_ok["ok"] is True
    assert r_ok["topology"]["solids"] == 1
    assert len(r_ok["holes"]) >= 2
    assert len(r_ok["faces"]) > 0

    # Positive control for DfAM failure: cantilever shelf on STEP file
    wall = box_solid(4.0, 10.0, 8.0, center=(-2.0, 0.0, 0.0))
    shelf = box_solid(12.0, 10.0, 2.0, center=(6.0, 0.0, 6.0))
    bad_step = tmp_path / "cantilever.step"
    wall.union(shelf).export_step(bad_step)
    r_bad = T.inspect_model(
        {"step_path": str(bad_step), "checks": ["topology", "dfam"]}
    )
    assert r_bad["ok"] is False
    assert r_bad["dfam"]["checks"]["c2"]["ok"] is False

    # Missing/both target params -> bad_params
    with pytest.raises(T._ToolError) as exc_none:
        T.inspect_model({})
    assert exc_none.value.error_code == "bad_params"
    with pytest.raises(T._ToolError) as exc_both:
        T.inspect_model({"class_path": _REAL_FQN, "step_path": str(bad_step)})
    assert exc_both.value.error_code == "bad_params"


def test_section_model_writes_svg_and_report():
    pytest.importorskip("build123d")
    r = T.section_model(
        {
            "class_path": _REAL_FQN,
            "params": _REAL_PARAMS,
            "axis": "Z",
            "positions": [0.0],
            "include_report": True,
            "return_inline": True,
        }
    )
    assert r["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert r["axis"] == "Z"
    assert len(r["slices"]) == 1
    sl = r["slices"][0]
    assert Path(sl["svg_path"]).exists()
    assert sl["edge_count"] > 0
    assert isinstance(sl["report"], list) and len(sl["report"]) > 0
    assert sl["inline"].lstrip().startswith("<")


def test_check_interference_positive_and_negative_controls():
    pytest.importorskip("build123d")
    spec_a = {"class_path": _REAL_FQN, "params": {"length_in_studs": 3}}
    # Overlapping at same origin -> positive control
    overlap = T.check_interference({"model_a": spec_a, "model_b": spec_a})
    assert overlap["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert overlap["interferes"] is True
    assert overlap["intersection_volume_mm3"] > 100.0

    # Translated well clear along Z -> negative control
    clear = T.check_interference(
        {
            "model_a": spec_a,
            "model_b": {**spec_a, "translate": [0, 0, 50]},
        }
    )
    assert clear["interferes"] is False
    assert clear["intersection_volume_mm3"] == pytest.approx(0.0)


@pytest.mark.cadquery_vtk
def test_compile_model_views_all_and_validation(monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    pytest.importorskip("build123d")
    import importlib.util

    r_svg_all = T.compile_model(
        {"class_path": _REAL_FQN, "params": _REAL_PARAMS, "outputs": ["svg"], "views": ["all"]}
    )
    assert len(r_svg_all["artifacts"]) == 14
    assert all(Path(a["path"]).exists() for a in r_svg_all["artifacts"])

    if importlib.util.find_spec("vtk") is not None:
        r_sheet_all = T.compile_model(
            {
                "class_path": _REAL_FQN,
                "params": _REAL_PARAMS,
                "outputs": ["sheet", "png"],
                "views": ["all"],
                "return_inline": True,
            }
        )
        sheet_arts = [a for a in r_sheet_all["artifacts"] if a["format"] == "sheet"]
        png_arts = [a for a in r_sheet_all["artifacts"] if a["format"] == "png"]
        assert len(sheet_arts) == 1 and len(sheet_arts[0]["views"]) == 14
        assert sheet_arts[0]["inline_attached"] is True
        assert len(png_arts) == 14
        assert all(a["inline_attached"] is True and Path(a["path"]).exists() for a in png_arts)

    for bad_args in (
        {"class_path": _REAL_FQN, "outputs": "svg"},
        {"class_path": _REAL_FQN, "outputs": []},
        {"class_path": _REAL_FQN, "views": "top"},
        {"class_path": _REAL_FQN, "views": []},
        {"class_path": _REAL_FQN, "return_inline": "yes"},
    ):
        with pytest.raises(T._ToolError) as exc:
            T.compile_model(bad_args)
        assert exc.value.error_code == "bad_params"


def test_inspect_section_and_interference_edge_cases(tmp_path):
    pytest.importorskip("build123d")
    from tests._geom_probe import box_solid

    # Invalid dfam_params rejected cleanly with bad_params
    for bad_dfam in (
        {"nozzle": -1},
        {"nozzle": "x"},
        {"nozzle": True},
        {"expected_solids": 0},
        {"expected_solids": True},
        {"max_overhang_deg": 90},
        {"strict_grid": "yes"},
        {"unknown_key": 1},
    ):
        with pytest.raises(T._ToolError) as exc:
            T.inspect_model({"class_path": _REAL_FQN, "dfam_params": bad_dfam})
        assert exc.value.error_code == "bad_params"

    # inspect_model assembly=True against RC wheel + rim assembly
    r_asm = T.inspect_model(
        {
            "class_path": "vibe_cading.rc.wheels.assembly",
            "params": {"preset": "2.2_mt"},
            "assembly": True,
            "checks": ["topology", "summary"],
            "dfam_params": {"expected_solids": 2},
        }
    )
    assert r_asm["ok"] is True
    assert r_asm["topology"]["solids"] == 2

    # section_model via step_path + empty positions -> bad_params
    box_step = tmp_path / "box.step"
    box_solid(10.0, 10.0, 10.0).export_step(box_step)
    r_sec = T.section_model({"step_path": str(box_step), "axis": "Z", "positions": [5.0]})
    assert len(r_sec["slices"]) == 1
    assert Path(r_sec["slices"][0]["svg_path"]).exists()

    with pytest.raises(T._ToolError) as exc_pos:
        T.section_model({"step_path": str(box_step), "axis": "Z", "positions": []})
    assert exc_pos.value.error_code == "bad_params"

    # check_interference rotate_xyz-then-translate ordering proof
    bar_step = tmp_path / "bar.step"
    ref_step = tmp_path / "ref.step"
    # [0, 10] x [-1, 1] x [0, 2] rotated +90 about Y becomes [0, 2] x [-1, 1] x [-10, 0]
    box_solid(10.0, 2.0, 2.0, centered=(False, True, False)).export_step(bar_step)
    box_solid(2.0, 2.0, 10.0, centered=(False, True, False)).export_step(ref_step)
    pose_res = T.check_interference(
        {
            "model_a": {"step_path": str(bar_step), "rotate_xyz": [0, 90, 0], "translate": [0, 0, 10]},
            "model_b": {"step_path": str(ref_step)},
        }
    )
    assert pose_res["interferes"] is True
    assert pose_res["jaccard"] == pytest.approx(1.0, abs=1e-4)

    # Boolean / non-finite validation parity across inspect_model and section_model
    with pytest.raises(T._ToolError) as exc_asm:
        T.inspect_model({"class_path": _REAL_FQN, "assembly": "false"})
    assert exc_asm.value.error_code == "bad_params"

    for bad_sec in (
        {"step_path": str(box_step), "axis": "Z", "positions": [5.0], "include_report": "false"},
        {"step_path": str(box_step), "axis": "Z", "positions": [5.0], "return_inline": "false"},
        {"step_path": str(box_step), "axis": "Z", "positions": [float("nan")]},
        {"step_path": str(box_step), "axis": "Z", "positions": [float("inf")]},
    ):
        with pytest.raises(T._ToolError) as exc_sec:
            T.section_model(bad_sec)
        assert exc_sec.value.error_code == "bad_params"


def test_compile_model_non_solid_maps_type_error_to_model_error(monkeypatch):
    """Strict resolve_solid TypeError (unwrapped .solid) maps cleanly to model_error."""
    mod_name = "_fake_mcp_non_solid_mod"
    mod = types.ModuleType(mod_name)

    class UnwrappedSolidModel:
        solid = "not-a-solid"

    class MissingSolidModel:
        pass

    mod.UnwrappedSolidModel = UnwrappedSolidModel
    mod.MissingSolidModel = MissingSolidModel
    monkeypatch.setitem(sys.modules, mod_name, mod)

    with pytest.raises(T._ToolError) as exc_bad:
        T.compile_model({"class_path": f"{mod_name}.UnwrappedSolidModel"})
    assert exc_bad.value.error_code == "model_error"
    assert exc_bad.value.to_payload()["error_code"] == "model_error"
    assert "Solid" in exc_bad.value.message

    with pytest.raises(T._ToolError) as exc_missing:
        T.compile_model({"class_path": f"{mod_name}.MissingSolidModel"})
    assert exc_missing.value.error_code == "model_error"


@pytest.mark.cadquery_vtk
def test_compile_model_raw_cadquery_workplane_maps_to_model_error(monkeypatch):
    cq = pytest.importorskip("cadquery")
    mod_name = "_fake_mcp_raw_cq_mod"
    mod = types.ModuleType(mod_name)

    class RawWorkplaneModel:
        @property
        def solid(self):
            return cq.Workplane("XY").box(2.0, 2.0, 2.0)

    mod.RawWorkplaneModel = RawWorkplaneModel
    monkeypatch.setitem(sys.modules, mod_name, mod)

    with pytest.raises(T._ToolError) as exc:
        T.compile_model({"class_path": f"{mod_name}.RawWorkplaneModel"})
    assert exc.value.error_code == "model_error"
    assert "Workplane" in (exc.value.detail or "")


def test_inspect_model_assembly_non_solid_maps_to_model_error(monkeypatch):
    """Non-Solid assembly pieces map to model_error while bad kwargs stay bad_params."""
    mod_name = "_fake_mcp_bad_assembly_mod"
    mod = types.ModuleType(mod_name)

    def assemble(count: int = 1):
        return [("not-a-solid", "piece", "red")] * count

    mod.assemble = assemble
    monkeypatch.setitem(sys.modules, mod_name, mod)

    with pytest.raises(T._ToolError) as exc_solid:
        T.inspect_model({"class_path": mod_name, "assembly": True})
    assert exc_solid.value.error_code == "model_error"

    with pytest.raises(T._ToolError) as exc_params:
        T.inspect_model(
            {"class_path": mod_name, "assembly": True, "params": {"bogus": 1}}
        )
    assert exc_params.value.error_code == "bad_params"


def test_zero_cadquery_mcp_step_tools(tmp_path):
    """Un-skipped pure-OCP STEP tests proving inspect/section/interference run without CadQuery."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from vibe_cading.geometry import Solid

    box = Solid.from_native(BRepPrimAPI_MakeBox(gp_Pnt(-5, -5, 0), 10.0, 10.0, 8.0).Shape())
    step_path = tmp_path / "pure_ocp_box.step"
    box.export_step(step_path)

    insp = T.inspect_model(
        {"step_path": str(step_path), "checks": ["topology", "summary", "faces", "dfam"]}
    )
    assert insp["ok"] is True
    assert insp["topology"]["solids"] == 1
    assert insp["summary"]["volume"] == pytest.approx(800.0, abs=1e-2)
    assert insp["dfam"]["ok"] is True

    sec = T.section_model(
        {"step_path": str(step_path), "axis": "Z", "positions": [4.0], "return_inline": True}
    )
    assert len(sec["slices"]) == 1
    assert sec["slices"][0]["edge_count"] == 4
    assert sec["slices"][0]["inline"].lstrip().startswith("<")

    inter_hit = T.check_interference(
        {
            "model_a": {"step_path": str(step_path)},
            "model_b": {"step_path": str(step_path), "translate": [5.0, 0.0, 0.0]},
        }
    )
    assert inter_hit["interferes"] is True
    assert inter_hit["intersection_volume_mm3"] == pytest.approx(400.0, abs=1e-2)

    inter_clear = T.check_interference(
        {
            "model_a": {"step_path": str(step_path)},
            "model_b": {"step_path": str(step_path), "translate": [20.0, 0.0, 0.0]},
        }
    )
    assert inter_clear["interferes"] is False
    assert inter_clear["intersection_volume_mm3"] == pytest.approx(0.0)


def test_zero_cadquery_mcp_cable_clip_build123d():
    """Compile/inspect CableClip via MCP in a build123d environment (zero CadQuery)."""
    pytest.importorskip("build123d")
    fqn = "vibe_cading.mechanical.enclosures.cable_clip.CableClip"
    r = T.compile_model(
        {"class_path": fqn, "params": {"profile": "fdm_standard"}, "outputs": ["step", "svg"]}
    )
    assert r["geometry_summary"]["solids"] == 1
    assert r["geometry_summary"]["topology_ok"] is True
    assert {a["format"] for a in r["artifacts"]} == {"step", "svg"}
    for art in r["artifacts"]:
        assert Path(art["path"]).exists()


def test_list_presets_and_validation(tmp_path, monkeypatch):
    """list_presets merges local over public and filters deterministically (zero CAD)."""
    local_cfg = tmp_path / "local"
    local_cfg.mkdir()
    (local_cfg / "presets.toml").write_text(
        """
[presets.technic_beam_5stud]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
description = "Local override beam"
tags = ["lego", "custom"]
format = "stl"
backend = "cadquery"
[presets.technic_beam_5stud.params]
length_in_studs = 7

[presets.local_clip]
model = "vibe_cading.mechanical.enclosures.cable_clip.CableClip"
description = "Personal cable clip"
tags = ["enclosure"]
format = "stl"
backend = "build123d"
profile = "bambu_p1s__tpu72d"
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("VIBE_USER_CONFIG_DIR", str(local_cfg))

    all_res = T.list_presets({})
    assert all_res["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert all_res["count"] == len(all_res["presets"])
    by_id = {p["id"]: p for p in all_res["presets"]}
    assert by_id["technic_beam_5stud"]["source"] == "local"
    assert by_id["technic_beam_5stud"]["params"]["length_in_studs"] == 7
    assert by_id["technic_beam_5stud"]["profile"] is None
    assert by_id["local_clip"]["format"] == "stl"
    assert by_id["local_clip"]["profile"] == "bambu_p1s__tpu72d"

    only_bd = T.list_presets({"backend": "build123d"})
    assert {p["id"] for p in only_bd["presets"]} == {
        "technic_perp_liftarm_5hole",
        "print_in_place_hinge",
        "hex_hub_with_bearing",
        "arrma_223s_esc_mount",
        "cable_clip",
        "local_clip",
    }
    only_cq = T.list_presets({"backend": "cadquery"})
    assert {p["id"] for p in only_cq["presets"]} == {"technic_beam_5stud"}

    only_custom = T.list_presets({"tag": "custom"})
    assert [p["id"] for p in only_custom["presets"]] == ["technic_beam_5stud"]

    only_q = T.list_presets({"query": "local override beam"})
    assert [p["id"] for p in only_q["presets"]] == ["technic_beam_5stud"]

    for bad_args in (
        {"source": "bogus"},
        {"backend": "blender"},
        {"tag": 123},
        {"query": ["x"]},
    ):
        with pytest.raises(T._ToolError) as exc:
            T.list_presets(bad_args)
        assert exc.value.error_code == "bad_params"


def test_compile_model_preset_validation_errors():
    """compile_model rejects neither/both target, bad preset type, and unknown preset."""
    for bad_args in (
        {},
        {"class_path": _REAL_FQN, "preset": "technic_beam_5stud"},
        {"preset": ""},
        {"preset": 123},
        {"class_path": ""},
        {"class_path": _REAL_FQN, "preset": ""},
    ):
        with pytest.raises(T._ToolError) as exc:
            T.compile_model(bad_args)
        assert exc.value.error_code == "bad_params"

    with pytest.raises(T._ToolError) as exc:
        T.compile_model({"preset": "no_such_preset_id"})
    assert exc.value.error_code == "preset_not_found"


def test_compile_model_preset_preserves_typed_list_param(tmp_path, monkeypatch):
    """compile_model(preset=...) bypasses stringify/reparse so list params survive intact."""
    pytest.importorskip("build123d")
    from vibe_cading.lego import technic_beam_perp

    seen_hole_axes: list[object] = []
    orig_init = technic_beam_perp.PerpendicularHolesLiftarm.__init__

    def _spy_init(self, *args, **kwargs):
        seen_hole_axes.append(kwargs.get("hole_axes"))
        return orig_init(self, *args, **kwargs)

    monkeypatch.setattr(technic_beam_perp.PerpendicularHolesLiftarm, "__init__", _spy_init)

    user_presets = tmp_path / "presets.toml"
    user_presets.write_text(
        """
[presets.perp_list_test]
model = "vibe_cading.lego.technic_beam_perp.PerpendicularHolesLiftarm"
description = "Test preset with list-typed hole_axes"
format = "stl"
backend = "build123d"
[presets.perp_list_test.params]
num_holes = 3
hole_axes = ["perp", "main", "perp"]
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("VIBE_PRESETS_PATH", str(user_presets))

    r = T.compile_model({"preset": "perp_list_test"})
    assert seen_hole_axes == [["perp", "main", "perp"]]
    assert isinstance(seen_hole_axes[0], list)
    assert r["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert r["preset"] == "perp_list_test"
    assert [a["format"] for a in r["artifacts"]] == ["stl"]
    assert Path(r["artifacts"][0]["path"]).exists()
    assert r["geometry_summary"]["solids"] == 1


def test_compile_model_preset_cable_clip_build123d():
    """compile_model(preset='cable_clip') runs in zero-CadQuery build123d environments."""
    pytest.importorskip("build123d")
    r = T.compile_model({"preset": "cable_clip", "outputs": ["step"]})
    assert r["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert r["preset"] == "cable_clip"
    assert r["geometry_summary"]["solids"] == 1
    assert r["geometry_summary"]["topology_ok"] is True
    assert Path(r["artifacts"][0]["path"]).exists()


def test_compile_model_preset_top_level_profile(tmp_path, monkeypatch):
    """compile_model(preset=...) honors top-level preset `profile` without leaking PRINT_PROFILE."""
    pytest.importorskip("build123d")
    import os

    profiles_file = tmp_path / "print_profiles_user.json"
    profiles_file.write_text(
        json.dumps({
            "mcp_tight": {
                "process": "fdm",
                "free": {"radial": 0.01, "axial": 0.05},
                "slip": {"radial": 0.01, "axial": 0.05, "slot": 0.02},
                "press": {"radial": 0.01, "axial": 0.05},
            },
            "mcp_loose": {
                "process": "fdm",
                "free": {"radial": 0.35, "axial": 0.35},
                "slip": {"radial": 0.35, "axial": 0.35, "slot": 0.25},
                "press": {"radial": 0.20, "axial": 0.35},
            },
        }),
        encoding="utf-8",
    )
    user_presets = tmp_path / "presets.toml"
    user_presets.write_text(
        """
[presets.beam_tight]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
profile = "mcp_tight"
format = "step"
[presets.beam_tight.params]
length_in_studs = 3

[presets.beam_loose]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
profile = "mcp_loose"
format = "step"
[presets.beam_loose.params]
length_in_studs = 3
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", str(profiles_file))
    monkeypatch.setenv("VIBE_PRESETS_PATH", str(user_presets))
    monkeypatch.setenv("PRINT_PROFILE", "fdm_standard")

    r_tight = T.compile_model({"preset": "beam_tight"})
    r_loose = T.compile_model({"preset": "beam_loose"})
    assert r_loose["geometry_summary"]["volume_mm3"] < r_tight["geometry_summary"]["volume_mm3"]
    assert os.environ["PRINT_PROFILE"] == "fdm_standard"

    # Unknown preset profile fails loudly with structured bad_params (never silent fdm_standard fallback).
    typo_presets = tmp_path / "typo_presets.toml"
    typo_presets.write_text(
        """
[presets.beam_typo]
model = "vibe_cading.lego.technic_beam.LegoTechnicBeam"
profile = "definitely_missing_profile_xyz"
format = "step"
[presets.beam_typo.params]
length_in_studs = 3
""".lstrip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("VIBE_PRESETS_PATH", str(typo_presets))
    with pytest.raises(T._ToolError) as exc_unknown:
        T.compile_model({"preset": "beam_typo"})
    assert exc_unknown.value.error_code == "bad_params"
    assert "definitely_missing_profile_xyz" in exc_unknown.value.message

    # Malformed print_profiles_user.json (null leaf) raises structured _ToolError, not raw ValueError.
    monkeypatch.setenv("VIBE_PRESETS_PATH", str(user_presets))
    bad_profiles = tmp_path / "bad_profiles.json"
    bad_profiles.write_text(json.dumps({"mcp_tight": {"slip": {"radial": None}}}), encoding="utf-8")
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", str(bad_profiles))
    with pytest.raises(T._ToolError) as exc:
        T.compile_model({"preset": "beam_tight"})
    assert exc.value.error_code == "bad_params"


def test_inspect_model_structural_opt_in_and_validation(tmp_path):
    """Opt-in checks=['structural'] runs SC1/SC2/SC4/SC5 (load_axis) while default checks stay unaffected."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
    from OCP.gp import gp_Pnt, gp_Vec

    from vibe_cading.geometry import Solid

    # Clean box STEP -> passes structural check; default checks omit 'structural'
    box_step = tmp_path / "struct_box.step"
    Solid(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 12.0, 12.0, 12.0).Shape()).export_step(box_step)

    r_default = T.inspect_model({"step_path": str(box_step)})
    assert r_default["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert "structural" not in r_default
    assert r_default["ok"] is True

    r_pass = T.inspect_model(
        {
            "step_path": str(box_step),
            "checks": ["structural"],
            "structural_params": {"axis": "X", "step": 3.0, "process": "fdm"},
        }
    )
    assert r_pass["tool_contract_version"] == TOOL_CONTRACT_VERSION
    assert r_pass["ok"] is True
    assert r_pass["structural"]["ok"] is True
    assert set(r_pass["structural"]["checks"]) == {"sc1", "sc2", "sc4"}

    # Positive control: sharp unfilleted L-bracket fails SC2 via MCP
    poly = BRepBuilderAPI_MakePolygon()
    for x, y in [(0, 0), (20, 0), (20, 3), (3, 3), (3, 20), (0, 20)]:
        poly.Add(gp_Pnt(x, y, 0.0))
    poly.Close()
    l_step = tmp_path / "sharp_l.step"
    Solid(
        BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(poly.Wire(), True).Face(), gp_Vec(0, 0, 10)).Shape()
    ).export_step(l_step)

    r_fail = T.inspect_model({"step_path": str(l_step), "checks": ["structural"]})
    assert r_fail["ok"] is False
    assert r_fail["structural"]["checks"]["sc2"]["ok"] is False

    # Load-axis SC5 through structural_params: +Z fails FDM, passes rotated or CNC
    r_z_fail = T.inspect_model(
        {
            "step_path": str(box_step),
            "checks": ["structural"],
            "structural_params": {
                "load_axes": [{"label": "z_pull", "axis": [0, 0, 1], "kind": "tension"}]
            },
        }
    )
    assert r_z_fail["ok"] is False
    assert r_z_fail["structural"]["checks"]["sc5"]["ok"] is False

    r_z_rot = T.inspect_model(
        {
            "step_path": str(box_step),
            "checks": ["structural"],
            "structural_params": {
                "load_axes": [[0, 0, 1]],
                "rotate_xyz": [90, 0, 0],
            },
        }
    )
    assert r_z_rot["ok"] is True
    assert r_z_rot["structural"]["checks"]["sc5"]["ok"] is True

    # Invalid structural_params rejected cleanly with bad_params
    for bad_sp in (
        {"unknown_key": 1},
        {"step": 0},
        {"step": True},
        {"min_r_over_t": -0.1},
        {"process": "laser"},
        {"axis": "W"},
        {"axis": [0, 0, 0]},
        {"force_n": -10},
        {"load_axes": [[0, 0, 0]]},
        {"load_axes": [{"axis": [1, 0, 0], "kind": "magic"}]},
        {"checks": []},
        {"checks": ["sc3"]},
        {"checks": ["sc9"]},
        {"axis": "+X"},
        {"axis": "x"},
        {"axis": " X "},
        {"axis": None},
        {"step": None},
        {"force_n": None},
        {"process": "FDM"},
        {"process": None},
        {"rotate_xyz": None},
        {"checks": ["SC1"]},
        {"checks": None},
        {"load_axes": None},
        {"load_axes": [{"axis": [1, 0, 0], "label": ""}]},
        {"load_axes": [{"axis": [1, 0, 0], "label": None}]},
        {"load_axes": [{"axis": [1, 0, 0], "kind": None}]},
    ):
        with pytest.raises(T._ToolError) as exc_sp:
            T.inspect_model(
                {
                    "step_path": str(box_step),
                    "checks": ["structural"],
                    "structural_params": bad_sp,
                }
            )
        assert exc_sp.value.error_code == "bad_params"


def test_inspect_model_structural_auto_discovers_manufacturing_intent(monkeypatch, tmp_path):
    """MCP inspect_model(checks=['structural']) auto-discovers ManufacturingIntent on models."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from vibe_cading.design.intent import (
        LoadCase,
        ManufacturingIntent,
        PartIdentity,
        StructuralIntent,
        ToleranceContract,
    )
    from vibe_cading.geometry import Solid

    mod_name = "_fake_mcp_structural_intent_mod"
    mod = types.ModuleType(mod_name)

    class IntentBox:
        @property
        def solid(self) -> Solid:
            return Solid(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 12.0, 12.0, 12.0).Shape())

        def manufacturing_intent(self) -> ManufacturingIntent:
            return ManufacturingIntent(
                part=PartIdentity(name="intent_box"),
                tolerances=ToleranceContract(baked_in=True, process="fdm"),
                structural=StructuralIntent(
                    load_cases=(
                        LoadCase(
                            label="z_tension",
                            kind="tension",
                            axis=(0.0, 0.0, 1.0),
                            reason="inter-layer pull",
                        ),
                    )
                ),
            )

    mod.IntentBox = IntentBox
    monkeypatch.setitem(sys.modules, mod_name, mod)

    r_fail = T.inspect_model(
        {"class_path": f"{mod_name}.IntentBox", "checks": ["structural"]}
    )
    assert r_fail["ok"] is False
    assert r_fail["structural"]["checks"]["sc5"]["ok"] is False

    r_rot = T.inspect_model(
        {
            "class_path": f"{mod_name}.IntentBox",
            "checks": ["structural"],
            "structural_params": {"rotate_xyz": [90, 0, 0]},
        }
    )
    assert r_rot["ok"] is True
    assert r_rot["structural"]["checks"]["sc5"]["ok"] is True

    # Malformed ManufacturingIntent (IntentValidationError) maps to structured model_error
    from vibe_cading.design.intent import IntentValidationError

    class BadIntentBox:
        @property
        def solid(self) -> Solid:
            return Solid(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 12.0, 12.0, 12.0).Shape())

        def manufacturing_intent(self) -> ManufacturingIntent:
            raise IntentValidationError("invalid intent spec")

    mod.BadIntentBox = BadIntentBox
    with pytest.raises(T._ToolError) as exc_bad_intent:
        T.inspect_model(
            {"class_path": f"{mod_name}.BadIntentBox", "checks": ["structural"]}
        )
    assert exc_bad_intent.value.error_code == "model_error"

    # Malformed sibling .intent.json sidecar & embedded STEP intent header map to model_error
    sidecar_step = tmp_path / "bad_sidecar.step"
    Solid(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 12.0, 12.0, 12.0).Shape()).export_step(sidecar_step)
    sidecar_step.with_suffix(".intent.json").write_text(
        json.dumps({"schema_version": "99.0"}), encoding="utf-8"
    )
    with pytest.raises(T._ToolError) as exc_sidecar:
        T.inspect_model({"step_path": str(sidecar_step), "checks": ["structural"]})
    assert exc_sidecar.value.error_code == "model_error"

    from vibe_cading.design.intent import STEP_INTENT_BEGIN, STEP_INTENT_END

    embed_step = tmp_path / "bad_embed.step"
    Solid(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 12.0, 12.0, 12.0).Shape()).export_step(embed_step)
    raw_step = embed_step.read_text(encoding="utf-8")
    embed_step.write_text(
        raw_step.replace(
            "ENDSEC;",
            f"{STEP_INTENT_BEGIN}\n{{not valid json}}\n{STEP_INTENT_END}\nENDSEC;",
            1,
        ),
        encoding="utf-8",
    )
    with pytest.raises(T._ToolError) as exc_embed:
        T.inspect_model({"step_path": str(embed_step), "checks": ["structural"]})
    assert exc_embed.value.error_code == "model_error"
