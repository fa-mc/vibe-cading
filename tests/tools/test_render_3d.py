# SPDX-License-Identifier: Apache-2.0

"""Tests for zero-server 3D HTML / glTF 2.0 (.glb) export and STEP compound export."""

from __future__ import annotations

import base64
import json
import re
import struct
import sys
import types

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

from vibe_cading.geometry import Solid, import_step
from vibe_cading.tools import model_loader, render_3d


def _make_box(dx: float, dy: float, dz: float) -> Solid:
    return Solid(BRepPrimAPI_MakeBox(dx, dy, dz).Shape())


def _parse_glb(glb: bytes) -> tuple[dict, bytes]:
    magic, version, total_len = struct.unpack_from("<III", glb, 0)
    assert magic == 0x46546C67
    assert version == 2
    assert total_len == len(glb)
    json_len, json_type = struct.unpack_from("<II", glb, 12)
    assert json_type == 0x4E4F534A
    assert json_len % 4 == 0
    doc = json.loads(glb[20:20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", glb, bin_off)
    assert bin_type == 0x004E4942
    assert bin_len % 4 == 0
    bin_data = glb[bin_off + 8:bin_off + 8 + bin_len]
    assert len(bin_data) == bin_len
    return doc, bin_data


def test_glb_export_structure_yup_bounds_and_materials(tmp_path):
    """Pure-OCP box exports as a valid glTF 2.0 binary with exact Y-up bounds.

    Falsifier: corrupt GLB chunk framing, wrong Z-up -> Y-up axis swap, or
    missing POSITION min/max fails the exact binary assertions.
    """
    box_a = _make_box(10.0, 20.0, 5.0)
    box_b = _make_box(4.0, 4.0, 4.0).translate((12.0, 0.0, 0.0))
    out_glb = tmp_path / "pair.glb"

    render_3d.export_glb(
        [(box_a, "Base", "royalblue"), (box_b, "Cap", "#ff8000")],
        out_glb,
    )
    doc, bin_data = _parse_glb(out_glb.read_bytes())

    assert doc["asset"]["version"] == "2.0"
    assert len(doc["meshes"]) == 2
    assert len(doc["materials"]) == 2
    assert doc["nodes"][0]["name"] == "Base"
    assert doc["nodes"][1]["name"] == "Cap"

    # Base CAD bbox is X:[0,10], Y:[0,20], Z:[0,5] -> glTF Y-up (x, z, -y):
    # X:[0,10], Y:[0,5], Z:[-20,0]
    pos_acc = doc["accessors"][0]
    assert pos_acc["min"] == pytest.approx([0.0, 0.0, -20.0], abs=1e-4)
    assert pos_acc["max"] == pytest.approx([10.0, 5.0, 0.0], abs=1e-4)
    assert pos_acc["count"] >= 36  # >= 12 triangles * 3 vertices

    # Verify normalized unit normals in BIN chunk
    nrm_acc = doc["accessors"][1]
    nrm_bv = doc["bufferViews"][nrm_acc["bufferView"]]
    nrm_raw = bin_data[nrm_bv["byteOffset"]:nrm_bv["byteOffset"] + nrm_bv["byteLength"]]
    first_nrm = struct.unpack_from("<3f", nrm_raw, 0)
    assert sum(c * c for c in first_nrm) == pytest.approx(1.0, abs=1e-4)

    # Cap color #ff8000 -> ~(1.0, 0.502, 0.0, 1.0)
    cap_rgba = doc["materials"][1]["pbrMetallicRoughness"]["baseColorFactor"]
    assert cap_rgba[0] == pytest.approx(1.0, abs=1e-2)
    assert cap_rgba[1] == pytest.approx(128.0 / 255.0, abs=1e-2)
    assert cap_rgba[2] == pytest.approx(0.0, abs=1e-2)


def test_html_viewer_is_self_contained_zero_cdn(tmp_path):
    """Rendered HTML embeds valid GLB payload with zero external http(s) URLs.

    Falsifier: adding an external CDN <script> or breaking base64 GLB embedding
    fails these assertions.
    """
    box = _make_box(12.0, 8.0, 6.0)
    out_html = tmp_path / "box_3d.html"

    render_3d.render_html([(box, "TestBox", "seagreen")], out_html, title="TestBox")
    text = out_html.read_text(encoding="utf-8")

    assert "<!DOCTYPE html>" in text
    assert "TestBox" in text
    assert "12.00 × 8.00 × 6.00 mm" in text
    assert "http://" not in text
    assert "https://" not in text

    match = re.search(r'const GLB_B64 = "([A-Za-z0-9+/=]+)";', text)
    assert match is not None
    embedded_glb = base64.b64decode(match.group(1))
    doc, _ = _parse_glb(embedded_glb)
    assert doc["nodes"][0]["name"] == "TestBox"


def test_html_presets_match_canonical_named_views(tmp_path):
    """Every HTML toolbar preset matches vibe_cading.geometry.svg.NAMED_VIEWS.

    Falsifier: hardcoding mismatched yaw/pitch or drifting from NAMED_VIEWS
    fails the exact button-to-vector assertions.
    """
    from vibe_cading.geometry.svg import NAMED_VIEWS

    box = _make_box(10.0, 6.0, 4.0)
    out_html = tmp_path / "presets.html"
    render_3d.render_html([(box, "Box", "blue")], out_html)
    text = out_html.read_text(encoding="utf-8")

    button_views = re.findall(r'data-view="([a-z0-9_]+)"', text)
    assert set(button_views) == set(render_3d.HTML_PRESET_VIEWS)
    assert len(button_views) == len(render_3d.HTML_PRESET_VIEWS)

    m = re.search(r"const VIEW_DIRS = (\{[^\n]+\});", text)
    assert m is not None
    injected = json.loads(m.group(1))
    assert set(injected.keys()) == set(button_views)
    for name in button_views:
        assert name in NAMED_VIEWS
        assert tuple(injected[name]) == NAMED_VIEWS[name]


def test_html_escapes_script_breakout_and_placeholders_in_part_name(tmp_path):
    """Malicious part names cannot break out of inline <script> or double-substitute."""
    box = _make_box(5.0, 5.0, 5.0)
    evil = "</script><script>window.__pwned=1</script>__GLB_B64__"
    out_html = tmp_path / "safe.html"
    render_3d.render_html([(box, evil, "coral")], out_html, title=evil)
    text = out_html.read_text(encoding="utf-8")

    assert text.count("</script>") == 1
    assert "<script>window.__pwned=1</script>" not in text
    meta_slice = text.split("const META = ", 1)[1].split(";\n", 1)[0]
    assert "</script" not in meta_slice
    assert "__GLB_B64__" not in text.split('const GLB_B64 = "', 1)[1].split('";', 1)[0]


def test_shared_color_resolver_covers_all_in_repo_demo_and_assembly_colors(capsys):
    """Every color string used by any in-repo demo()/assemble() resolves without fallback.

    Falsifier: dropping CSS color names such as lightblue/lightgreen/tan causes
    CantileverSnapFit or Technic demos to fall back to royalblue and emit warnings.
    """
    import ast
    from pathlib import Path

    from vibe_cading.tools import render_png

    # Both renderers share the exact same resolver function.
    assert render_3d.resolve_color is model_loader.resolve_color
    assert render_png.resolve_color is model_loader.resolve_color

    # Walk every demo() and assemble() function in vibe_cading/ and collect color literals.
    repo_root = Path(__file__).resolve().parent.parent.parent
    discovered_colors: set[str] = set()
    for py_path in (repo_root / "vibe_cading").rglob("*.py"):
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in ("demo", "assemble"):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Tuple) and len(sub.elts) == 3:
                        col_node = sub.elts[2]
                        if isinstance(col_node, ast.Constant) and isinstance(col_node.value, str):
                            discovered_colors.add(col_node.value)

    # Sanity: ensure the scan actually found the previously-broken CSS names.
    assert {"lightblue", "lightgreen", "tan"}.issubset(discovered_colors)

    model_loader._WARNED_UNKNOWN_COLORS.clear()
    for name in sorted(discovered_colors):
        rgb = model_loader.resolve_color(name)
        assert len(rgb) == 3
        assert all(0.0 <= c <= 1.0 for c in rgb)
    assert capsys.readouterr().err == ""

    # Positive control: distinct colors for CantileverSnapFit's documented demo palette.
    assert model_loader.resolve_color("lightblue") != model_loader.resolve_color("lightgreen")
    assert model_loader.resolve_color("tan") != model_loader.resolve_color("royalblue")

    # Unknown color name emits a one-time stderr warning rather than failing silently.
    model_loader.resolve_color("not_a_real_css_color_xyz")
    assert "WARNING: unknown color 'not_a_real_css_color_xyz'" in capsys.readouterr().err


def test_cli_multi_target_explode_separates_parts(tmp_path):
    """Multi-target ``--explode`` shifts subsequent targets rather than no-oping."""
    box_a = tmp_path / "a.step"
    box_b = tmp_path / "b.step"
    _make_box(4.0, 4.0, 4.0).export_step(box_a)
    _make_box(4.0, 4.0, 4.0).export_step(box_b)

    out_glb = tmp_path / "exploded.glb"
    rc = render_3d.main([
        str(box_a),
        str(box_b),
        "--explode", "Z=20",
        "--format", "glb",
        "--out", str(out_glb),
    ])
    assert rc == 0
    doc, _ = _parse_glb(out_glb.read_bytes())
    # In glTF Y-up, CAD Z maps to glTF Y: piece 0 at Y=[0,4], piece 1 shifted by +20 -> Y=[20,24].
    assert doc["accessors"][0]["min"][1] == pytest.approx(0.0, abs=1e-4)
    assert doc["accessors"][2]["min"][1] == pytest.approx(20.0, abs=1e-4)


def test_cli_out_file_path_with_format_both_writes_siblings(tmp_path):
    """``--format both --out x.html`` writes sibling x.html and x.glb files."""
    box = _make_box(8.0, 8.0, 4.0)
    step_in = tmp_path / "in.step"
    box.export_step(step_in)

    target_html = tmp_path / "custom_out.html"
    rc = render_3d.main([str(step_in), "--format", "both", "--out", str(target_html)])
    assert rc == 0
    assert target_html.is_file()
    assert (tmp_path / "custom_out.glb").is_file()


@pytest.mark.cadquery_vtk
def test_preview_and_render_png_demo_html_glb_and_mutual_exclusion(tmp_path, monkeypatch):
    """preview.py supports --demo/--format html|glb/--export; --demo --assembly errors cleanly."""
    pytest.importorskip("build123d")
    import importlib.util

    from vibe_cading.tools import preview, render_png

    # Mutual exclusion raises SystemExit(2) cleanly across all three CLIs
    with pytest.raises(SystemExit) as exc_png:
        render_png.main(["--demo", "--assembly", "foo.Bar"])
    assert exc_png.value.code == 2

    monkeypatch.setattr(sys, "argv", ["preview.py", "--demo", "--assembly", "foo.Bar"])
    with pytest.raises(SystemExit) as exc_prev:
        preview.main()
    assert exc_prev.value.code == 2

    # preview.py --demo --format html + --export
    prev_out = tmp_path / "prev_demo"
    step_out = tmp_path / "prev_demo.step"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "preview.py",
            "vibe_cading.mechanical.screws.metric.MetricMachineScrew",
            "--demo",
            "--format",
            "html",
            "--out",
            str(prev_out),
            "--export",
            str(step_out),
        ],
    )
    preview.main()
    assert (prev_out / "MetricMachineScrew_3d.html").is_file()
    assert import_step(step_out).solid_count >= 2

    # preview.py --demo --format glb
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "preview.py",
            "vibe_cading.mechanical.screws.metric.MetricMachineScrew",
            "--demo",
            "--format",
            "glb",
            "--out",
            str(prev_out),
        ],
    )
    preview.main()
    assert (prev_out / "MetricMachineScrew.glb").is_file()

    # render_png.py --demo --sheet (requires VTK)
    if importlib.util.find_spec("vtk") is not None:
        png_out = tmp_path / "png_demo"
        rc = render_png.main([
            "vibe_cading.mechanical.screws.metric.MetricMachineScrew",
            "--demo",
            "--sheet",
            "--out",
            str(png_out),
            "--size",
            "160",
        ])
        assert rc == 0
        assert (png_out / "MetricMachineScrew_sheet.png").is_file()


def test_compound_step_export_preserves_touching_bodies(tmp_path):
    """export_pieces_step preserves touching bodies as distinct STEP solids."""
    a = _make_box(10.0, 10.0, 5.0)
    b = _make_box(10.0, 10.0, 5.0).translate((10.0, 0.0, 0.0))
    out_step = tmp_path / "touching_compound.step"

    model_loader.export_pieces_step([(a, "a", "blue"), (b, "b", "coral")], out_step)

    reimported = import_step(out_step)
    assert reimported.solid_count == 2
    assert reimported.volume == pytest.approx(a.volume + b.volume, rel=1e-4)


def test_cli_multi_target_demo_and_assembly_exports(tmp_path):
    """CLI handles multi-target, --demo, --assembly, and --export STEP compounds."""
    pytest.importorskip("build123d")

    from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
        ServoMountBase,
        ServoMountClamp,
    )
    from vibe_cading.mechanical.screws.metric import MetricMachineScrew
    from vibe_cading.rc.wheels import assembly as wheel_assembly

    # 1. Multi-target + STEP export
    base = ServoMountBase()
    clamp = ServoMountClamp(outer_x=base.outer_size / 2, arm_inner_x=base.arm_inner_x)
    multi_step = tmp_path / "servo_multi.step"
    rc = render_3d.main([
        "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountBase",
        "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountClamp",
        "--format", "glb",
        "--out", str(tmp_path / "servo.glb"),
        "--export", str(multi_step),
    ])
    assert rc == 0
    assert (tmp_path / "servo.glb").exists()
    imported_multi = import_step(multi_step)
    assert imported_multi.solid_count == 2
    assert imported_multi.volume == pytest.approx(
        base.solid.volume + clamp.solid.volume, rel=1e-3
    )

    # 2. --assembly + --export
    wheel_pieces = [p[0] for p in wheel_assembly.assemble()]
    wheel_step = tmp_path / "rc_wheel.step"
    rc = render_3d.main([
        "--assembly",
        "vibe_cading.rc.wheels.assembly",
        "--out", str(tmp_path / "wheel_3d.html"),
        "--export", str(wheel_step),
    ])
    assert rc == 0
    assert (tmp_path / "wheel_3d.html").exists()
    imported_wheel = import_step(wheel_step)
    assert imported_wheel.solid_count == sum(p.solid_count for p in wheel_pieces)
    assert imported_wheel.volume == pytest.approx(
        sum(p.volume for p in wheel_pieces), rel=1e-3
    )

    # 3. --demo + --export
    demo_pieces = MetricMachineScrew.demo()
    demo_step = tmp_path / "demo.step"
    rc = render_3d.main([
        "--demo",
        "vibe_cading.mechanical.screws.metric.MetricMachineScrew",
        "--format", "both",
        "--out", str(tmp_path / "demo_out"),
        "--export", str(demo_step),
    ])
    assert rc == 0
    assert (tmp_path / "demo_out" / "MetricMachineScrew_3d.html").exists()
    assert (tmp_path / "demo_out" / "MetricMachineScrew.glb").exists()
    reimported_demo = import_step(demo_step)
    assert reimported_demo.solid_count == sum(p[0].solid_count for p in demo_pieces)
    assert reimported_demo.volume == pytest.approx(
        sum(p[0].volume for p in demo_pieces), rel=1e-3
    )


def _register_fake_bad_module(monkeypatch, module_name: str, bad_value: object) -> None:
    mod = types.ModuleType(module_name)

    class BadSolidModel:
        solid = bad_value

    class NoSolidModel:
        pass

    class BadDemoModel:
        @classmethod
        def demo(cls, **kwargs):
            return [(bad_value, "bad_part", "gold")]

    def assemble():
        return [(bad_value, "bad_part", "tomato")]

    mod.BadSolidModel = BadSolidModel
    mod.NoSolidModel = NoSolidModel
    mod.BadDemoModel = BadDemoModel
    mod.assemble = assemble
    monkeypatch.setitem(sys.modules, module_name, mod)


def test_strict_solid_enforcement_rejects_non_solid(tmp_path, monkeypatch):
    """model_loader & render_3d reject non-Solid outputs with TypeError/ValueError."""
    mod_name = "_fake_strict_solid_render3d_mod"
    _register_fake_bad_module(monkeypatch, mod_name, "not-a-solid")
    mod = sys.modules[mod_name]

    with pytest.raises(TypeError):
        model_loader.resolve_solid(mod.BadSolidModel())
    with pytest.raises(ValueError):
        model_loader.resolve_solid(mod.NoSolidModel(), missing="raise")
    with pytest.raises(TypeError):
        model_loader.load_assembly(mod_name)
    with pytest.raises(TypeError):
        model_loader.load_demo(f"{mod_name}.BadDemoModel")

    bad_out = tmp_path / "bad.step"
    with pytest.raises(TypeError):
        render_3d.main([f"{mod_name}.BadSolidModel", "--export", str(bad_out)])
    assert not bad_out.exists()

    with pytest.raises(ValueError):
        render_3d.main([f"{mod_name}.NoSolidModel", "--export", str(bad_out)])
    assert not bad_out.exists()

    with pytest.raises(TypeError):
        render_3d.main(["--demo", f"{mod_name}.BadDemoModel", "--export", str(bad_out)])
    assert not bad_out.exists()

    with pytest.raises(TypeError):
        render_3d.main(["--assembly", mod_name, "--export", str(bad_out)])
    assert not bad_out.exists()


@pytest.mark.cadquery_vtk
def test_strict_solid_enforcement_rejects_raw_cadquery_workplane(tmp_path, monkeypatch):
    """Raw CadQuery Workplanes are rejected at every loader/exporter boundary."""
    cq = pytest.importorskip("cadquery")
    mod_name = "_fake_strict_solid_cq_render3d_mod"
    raw_wp = cq.Workplane("XY").box(4.0, 4.0, 4.0)
    _register_fake_bad_module(monkeypatch, mod_name, raw_wp)
    mod = sys.modules[mod_name]

    with pytest.raises(TypeError):
        model_loader.resolve_solid(mod.BadSolidModel())
    with pytest.raises(TypeError):
        model_loader.load_assembly(mod_name)
    with pytest.raises(TypeError):
        model_loader.load_demo(f"{mod_name}.BadDemoModel")
    with pytest.raises(TypeError):
        render_3d.main([f"{mod_name}.BadSolidModel", "--out", str(tmp_path / "a.glb")])


def test_compact_preset_reduces_mesh_size_and_allows_explicit_override(tmp_path, monkeypatch):
    """--compact coarsens curved tessellation (0.12 mm / 0.22 rad) and forwards via preview.py."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere

    from vibe_cading.tools import preview

    sphere_step = tmp_path / "sphere.step"
    Solid(BRepPrimAPI_MakeSphere(20.0).Shape()).export_step(sphere_step)

    out_default = tmp_path / "default"
    out_compact = tmp_path / "compact"
    out_override = tmp_path / "override"
    out_preview = tmp_path / "preview"

    assert render_3d.main([str(sphere_step), "--format", "both", "--out", str(out_default)]) == 0
    assert render_3d.main([str(sphere_step), "--compact", "--format", "both", "--out", str(out_compact)]) == 0

    default_glb = (out_default / "sphere.glb").read_bytes()
    compact_glb = (out_compact / "sphere.glb").read_bytes()
    default_html = (out_default / "sphere_3d.html").read_bytes()
    compact_html = (out_compact / "sphere_3d.html").read_bytes()

    doc_default, _ = _parse_glb(default_glb)
    doc_compact, _ = _parse_glb(compact_glb)
    assert doc_compact["accessors"][0]["count"] < doc_default["accessors"][0]["count"]
    assert len(compact_glb) < len(default_glb)
    assert len(compact_html) < len(default_html)

    # Explicit --tolerance overrides --compact linear deflection while keeping compact angular deflection.
    seen_tols: list[tuple[float, float]] = []
    orig_pack = render_3d.pieces_to_glb_bytes

    def _spy_pack(pieces, *, tolerance=render_3d.DEFAULT_TOLERANCE, angular_tolerance=render_3d.DEFAULT_ANGULAR_TOLERANCE):
        seen_tols.append((tolerance, angular_tolerance))
        return orig_pack(pieces, tolerance=tolerance, angular_tolerance=angular_tolerance)

    monkeypatch.setattr(render_3d, "pieces_to_glb_bytes", _spy_pack)
    assert render_3d.main([
        str(sphere_step),
        "--compact",
        "--tolerance", "0.05",
        "--format", "glb",
        "--out", str(out_override),
    ]) == 0
    assert render_3d.main([
        str(sphere_step),
        "--compact",
        "--angular-tolerance", "0.15",
        "--format", "glb",
        "--out", str(out_override),
    ]) == 0
    assert seen_tols == [
        (0.05, render_3d.COMPACT_ANGULAR_TOLERANCE),
        (render_3d.COMPACT_TOLERANCE, 0.15),
    ]

    # preview.py --format html|glb --compact matches render_3d --compact identically.
    preview.main([str(sphere_step), "--format", "html", "--compact", "--out", str(out_preview)])
    assert (out_preview / "sphere_3d.html").read_bytes() == compact_html
    preview.main([str(sphere_step), "--format", "glb", "--compact", "--out", str(out_preview)])
    assert (out_preview / "sphere.glb").read_bytes() == compact_glb

    # Non-positive / non-finite tolerances are rejected.
    for bad_args in (
        ["--tolerance", "0"],
        ["--tolerance", "-0.1"],
        ["--tolerance", "inf"],
        ["--angular-tolerance", "nan"],
    ):
        with pytest.raises(SystemExit) as exc:
            render_3d.main([str(sphere_step), *bad_args, "--out", str(tmp_path / "bad")])
        assert exc.value.code == 2


def test_plain_class_target_auto_detects_assembly_protocol_colors_and_names(tmp_path):
    """Plain class targets implementing AssemblyProtocol render colored named pieces automatically."""
    pytest.importorskip("build123d")

    label, pieces = model_loader.load_target_pieces(
        "vibe_cading.rc.wheels.assembly.RcWheel",
        params={"preset": "2.2_mt"},
    )
    assert label == "RcWheel"
    assert [(name, color) for _, name, color in pieces] == [
        ("WheelRim", "gold"),
        ("WheelHub", "royalblue"),
    ]

    out_glb = tmp_path / "rc_wheel.glb"
    rc = render_3d.main(
        [
            "vibe_cading.rc.wheels.assembly.RcWheel",
            "--params",
            "preset=2.2_mt",
            "--format",
            "glb",
            "--compact",
            "--out",
            str(out_glb),
        ]
    )
    assert rc == 0
    doc, _ = _parse_glb(out_glb.read_bytes())
    assert [n["name"] for n in doc["nodes"]] == ["WheelRim", "WheelHub"]
    assert len(doc["materials"]) == 2
    rim_rgb = doc["materials"][0]["pbrMetallicRoughness"]["baseColorFactor"][:3]
    hub_rgb = doc["materials"][1]["pbrMetallicRoughness"]["baseColorFactor"][:3]
    assert rim_rgb != hub_rgb
