# This file is part of vibe-cading.
#
# vibe-cading is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# vibe-cading is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Tests for headless VTK PNG rendering, contact sheets, and preview annotations."""

from __future__ import annotations

import ctypes.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from PIL import Image

from vibe_cading.geometry import Solid
from vibe_cading.tools import model_loader, preview, render_png, section_slicer

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _box_with_hole_solid() -> Solid:
    box = Solid(BRepPrimAPI_MakeBox(12.0, 8.0, 5.0).Shape()).translate((-6.0, -4.0, 0.0))
    hole = Solid(
        BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(0.0, 0.0, -1.0), gp_Dir(0.0, 0.0, 1.0)), 2.0, 7.0
        ).Shape()
    )
    return box.cut(hole)


def _assert_valid_non_uniform_png(path: Path) -> None:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    im = Image.open(path).convert("RGB")
    colors = im.getcolors(maxcolors=200000)
    assert colors is None or len(colors) > 3, f"Rendered PNG {path} looks blank/uniform"


def test_render_png_single_and_top_view(tmp_path, monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    box = _box_with_hole_solid()
    out = tmp_path / "box_iso.png"
    render_png.render_png([(box, "royalblue")], out, view="iso_ne", size=(300, 300))
    _assert_valid_non_uniform_png(out)

    top_out = tmp_path / "box_top.png"
    render_png.render_png([(box, "gold")], top_out, view="top", size=(300, 300))
    _assert_valid_non_uniform_png(top_out)


def test_render_contact_sheet_multi_piece_and_explode(tmp_path, monkeypatch):
    pytest.importorskip("cadquery")
    monkeypatch.delenv("DISPLAY", raising=False)
    label, pieces = model_loader.load_target_pieces(
        "vibe_cading.rc.wheels.assembly",
        params={"preset": "2.2_mt"},
        assembly=True,
        explode="Z=15",
    )
    assert len(pieces) == 2
    out = tmp_path / f"{label}_sheet.png"
    render_png.render_contact_sheet(pieces, out, cell_size=260, title=label)
    _assert_valid_non_uniform_png(out)
    im = Image.open(out)
    assert im.size == (520, 520)

    # Also verify multi-solid class explosion (ServoMountAssembly has 2 bodies)
    cls_label, cls_pieces = model_loader.load_target_pieces(
        "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountAssembly",
        explode="Z=15",
    )
    assert cls_label == "ServoMountAssembly"
    assert len(cls_pieces) == 2


def test_preview_annotate_vs_clean_svg(tmp_path):
    pytest.importorskip("cadquery")
    clean_dir = tmp_path / "clean"
    ann_dir = tmp_path / "ann"
    clean_paths = preview.export_previews(
        "vibe_cading.lego.technic_beam.LegoTechnicBeam",
        clean_dir,
        params={"length_in_studs": 3},
        views=["iso_ne"],
        quiet=True,
        annotate=False,
    )
    ann_paths = preview.export_previews(
        "vibe_cading.lego.technic_beam.LegoTechnicBeam",
        ann_dir,
        params={"length_in_studs": 3},
        views=["iso_ne"],
        quiet=True,
        annotate=True,
    )
    clean_text = clean_paths[0].read_text(encoding="utf-8")
    ann_text = ann_paths[0].read_text(encoding="utf-8")
    assert "vibe-annotation" not in clean_text
    assert "vibe-annotation" in ann_text
    assert "mm" in ann_text


def test_preview_both_format_step_and_gen_gallery_help(tmp_path):
    step_path = tmp_path / "sample.step"
    Solid(BRepPrimAPI_MakeBox(10.0, 10.0, 6.0).Shape()).translate((-5.0, -5.0, -3.0)).export_step(step_path)

    env = dict(os.environ)
    env.pop("DISPLAY", None)

    proc = subprocess.run(
        [
            sys.executable,
            "vibe_cading/tools/preview.py",
            str(step_path),
            "--format",
            "both",
            "--annotate",
            "--views",
            "iso_ne",
            "--out",
            str(tmp_path / "out"),
        ],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "out" / "sample_iso_ne.svg").exists()
    assert (tmp_path / "out" / "sample_sheet.png").exists()
    _assert_valid_non_uniform_png(tmp_path / "out" / "sample_sheet.png")

    help_proc = subprocess.run(
        [sys.executable, "vibe_cading/tools/gen_gallery.py", "--help"],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert help_proc.returncode == 0


def test_section_collision_render_size_and_expand_all(tmp_path):
    box = Solid(BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()).translate((-5.0, -5.0, 0.0))
    sec_res = section_slicer.slice_solid(box, "Z", [5.001, 5.002], tmp_path / "sec", "box")
    paths = [Path(s["svg_path"]) for s in sec_res["slices"]]
    assert len(paths) == 2
    assert paths[0] != paths[1]
    assert paths[0].exists() and paths[1].exists()

    assert len(model_loader.expand_views(["all"], ["top"])) == len(model_loader.NAMED_VIEWS)

    step_path = tmp_path / "cube.step"
    box.export_step(step_path)
    env = dict(os.environ)
    env.pop("DISPLAY", None)

    sheet_dir = tmp_path / "sheet_dir"
    proc_sheet = subprocess.run(
        [
            sys.executable,
            "vibe_cading/tools/render_png.py",
            str(step_path),
            "--sheet",
            "--size",
            "600",
            "--out",
            str(sheet_dir),
        ],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc_sheet.returncode == 0, proc_sheet.stderr
    assert Image.open(sheet_dir / "cube_sheet.png").size == (1200, 1200)

    png_dir = tmp_path / "all_png"
    proc_all = subprocess.run(
        [
            sys.executable,
            "vibe_cading/tools/preview.py",
            str(step_path),
            "--format",
            "png",
            "--views",
            "all",
            "--out",
            str(png_dir),
        ],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc_all.returncode == 0, proc_all.stderr
    for view_name in model_loader.NAMED_VIEWS:
        assert (png_dir / f"cube_{view_name}.png").exists()


def test_ensure_gl_backend_raises_when_missing(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setattr(ctypes.util, "find_library", lambda _name: None)

    with pytest.raises(RuntimeError, match="OSMesa"):
        render_png._ensure_gl_backend()


def test_render_png_missing_vtk_raises_actionable_import_error(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "vtk", None)
    box = _box_with_hole_solid()
    with pytest.raises(ImportError, match="vtk"):
        render_png.render_png([(box, "blue")], tmp_path / "missing_vtk.png")
