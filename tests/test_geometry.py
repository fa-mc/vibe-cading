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

"""Core unit tests for :mod:`vibe_cading.geometry` (Tests #1–#6 & D4 #14)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from OCP.BRep import BRep_Builder
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.TopoDS import TopoDS_Compound, TopoDS_Shape

from vibe_cading.geometry import (
    BBox,
    GeometryError,
    Solid,
    export_step,
    export_stl,
    import_step,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_SVG = _REPO_ROOT / "tests" / "fixtures" / "canonical_box_with_hole_iso_ne.svg"


def _make_box(lx: float = 10.0, ly: float = 6.0, lz: float = 4.0) -> Solid:
    return Solid(BRepPrimAPI_MakeBox(lx, ly, lz).Shape())


def _signed_mesh_volume(
    verts: list[tuple[float, float, float]],
    tris: list[tuple[int, int, int]],
) -> float:
    total = 0.0
    for i0, i1, i2 in tris:
        x0, y0, z0 = verts[i0]
        x1, y1, z1 = verts[i1]
        x2, y2, z2 = verts[i2]
        cx = y1 * z2 - z1 * y2
        cy = z1 * x2 - x1 * z2
        cz = x1 * y2 - y1 * x2
        total += (x0 * cx + y0 * cy + z0 * cz) / 6.0
    return total


def test_solid_immutability_on_translate():
    a = _make_box(10.0, 6.0, 4.0)
    bb_before = a.bounding_box()
    b = a.translate((10.0, -3.0, 2.0))
    bb_after = a.bounding_box()
    bb_moved = b.bounding_box()

    assert isinstance(bb_before, BBox)
    assert bb_after == bb_before
    assert bb_moved.xmin == pytest.approx(bb_before.xmin + 10.0, abs=1e-6)
    assert bb_moved.xmax == pytest.approx(bb_before.xmax + 10.0, abs=1e-6)
    assert bb_moved.ymin == pytest.approx(bb_before.ymin - 3.0, abs=1e-6)
    assert bb_moved.zmin == pytest.approx(bb_before.zmin + 2.0, abs=1e-6)


def test_solid_self_boolean_aliasing_and_empty_identities():
    a = _make_box(10.0, 6.0, 4.0)
    expected_vol = 240.0
    assert a.volume == pytest.approx(expected_vol)

    assert a.cut(a).is_empty is True
    assert a.union(a).volume == pytest.approx(expected_vol)
    assert a.intersect(a).volume == pytest.approx(expected_vol)

    empty = Solid.empty()
    assert a.cut(empty).volume == pytest.approx(expected_vol)
    assert a.union(empty).volume == pytest.approx(expected_vol)
    assert empty.union(a).volume == pytest.approx(expected_vol)
    assert a.intersect(empty).is_empty is True
    assert empty.cut(a).is_empty is True

    with pytest.raises(TypeError):
        a.cut("not-a-solid")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        a.union("not-a-solid")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        a.intersect("not-a-solid")  # type: ignore[arg-type]


def test_solid_rotate_mirror_conventions_and_errors():
    # Box spanning [0..10, 0..2, 0..1]
    a = _make_box(10.0, 2.0, 1.0)

    # +90° right-hand CCW around Z at origin maps +X -> +Y and +Y -> -X.
    rot = a.rotate("Z", 90.0)
    rbb = rot.bounding_box()
    assert rbb.xmin == pytest.approx(-2.0, abs=1e-6)
    assert rbb.xmax == pytest.approx(0.0, abs=1e-6)
    assert rbb.ymin == pytest.approx(0.0, abs=1e-6)
    assert rbb.ymax == pytest.approx(10.0, abs=1e-6)
    assert rbb.zmin == pytest.approx(0.0, abs=1e-6)
    assert rbb.zmax == pytest.approx(1.0, abs=1e-6)

    # Custom axis tuple produces same result.
    assert a.rotate((0.0, 0.0, 2.0), 90.0).bounding_box() == pytest.approx(rbb)

    # Mirror across YZ negates X: [-10..0, 0..2, 0..1].
    mir = a.mirror("YZ")
    mbb = mir.bounding_box()
    assert mbb.xmin == pytest.approx(-10.0, abs=1e-6)
    assert mbb.xmax == pytest.approx(0.0, abs=1e-6)
    assert mbb.ymin == pytest.approx(0.0, abs=1e-6)
    assert mbb.ymax == pytest.approx(2.0, abs=1e-6)

    # Error validation.
    with pytest.raises(ValueError):
        a.rotate((0.0, 0.0, 0.0), 45.0)
    with pytest.raises(ValueError):
        a.rotate("W", 45.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        a.mirror("ZZ")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        a.mirror((0.0, 0.0, 0.0))
    with pytest.raises(ValueError):
        a.translate((1.0, 2.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Solid(None)
    with pytest.raises(TypeError):
        Solid("not-an-ocp-shape")
    with pytest.raises(ValueError):
        Solid(TopoDS_Shape())


def test_solid_compound_vs_union_and_nested_empty():
    a = _make_box(4.0, 4.0, 4.0)
    b = _make_box(4.0, 4.0, 4.0).translate((4.0, 0.0, 0.0))  # touching face at X=4

    comp = Solid.compound((a, b))
    assert comp.solid_count == 2
    assert len(comp.solids()) == 2
    assert comp.volume == pytest.approx(a.volume + b.volume)

    fused = a.union(b)
    assert fused.solid_count == 1
    assert fused.volume == pytest.approx(a.volume + b.volume)

    empty = Solid.empty()
    assert empty.is_empty is True
    assert empty.solid_count == 0
    assert empty.solids() == ()
    assert empty.volume == 0.0
    assert empty.area == 0.0
    assert empty.tessellate() == ([], [])

    # Nested empty compound must also report is_empty=True.
    outer = TopoDS_Compound()
    inner = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(inner)
    builder.MakeCompound(outer)
    builder.Add(outer, inner)
    nested = Solid(outer)
    assert nested.is_empty is True
    assert nested.solid_count == 0
    assert nested.volume == 0.0

    with pytest.raises(ValueError):
        empty.bounding_box()
    with pytest.raises(ValueError):
        empty.center_of_mass
    with pytest.raises(ValueError):
        Solid.compound([])
    with pytest.raises(ValueError):
        Solid.compound((empty,))


def test_solid_cadquery_empty_interop():
    cq = pytest.importorskip("cadquery")

    with pytest.raises(ValueError, match="empty cadquery.Workplane"):
        Solid.from_native(cq.Workplane("XY"))

    wp = Solid.empty().to_cadquery()
    assert isinstance(wp, cq.Workplane)

    native = cq.Workplane("XY").box(5.0, 4.0, 3.0)
    wrapped = Solid.from_native(native)
    assert wrapped.volume == pytest.approx(60.0)
    assert Solid.from_native(wrapped) is wrapped


def test_tessellate_outward_winding_and_step_stl_roundtrip(tmp_path, capsys):
    # Box with off-center through-hole, then translated + rotated to exercise
    # reversed faces and non-identity TopLoc_Location transforms.
    box = _make_box(16.0, 10.0, 6.0).translate((-8.0, -5.0, 0.0))
    hole = Solid(
        BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(2.0, -1.0, -1.0), gp_Dir(0.0, 0.0, 1.0)), 2.5, 8.0
        ).Shape()
    )
    part = box.cut(hole).rotate("Z", 35.0).translate((12.0, -7.0, 4.0))

    verts, tris = part.tessellate(tolerance=0.01, angular_tolerance=0.05)
    assert len(verts) > 0 and len(tris) > 0
    signed_vol = _signed_mesh_volume(verts, tris)
    assert signed_vol > 0.0
    assert signed_vol == pytest.approx(part.volume, rel=0.01)

    bb = part.bounding_box()
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    assert min(xs) == pytest.approx(bb.xmin, abs=0.05)
    assert max(xs) == pytest.approx(bb.xmax, abs=0.05)
    assert min(ys) == pytest.approx(bb.ymin, abs=0.05)
    assert max(ys) == pytest.approx(bb.ymax, abs=0.05)
    assert min(zs) == pytest.approx(bb.zmin, abs=0.05)
    assert max(zs) == pytest.approx(bb.zmax, abs=0.05)

    # STEP round-trip: MM unit header + silent OCCT messenger + preserved volume/bbox.
    step_path = tmp_path / "sub" / "part.step"
    returned = export_step(part, step_path)
    assert returned == step_path
    assert "SI_UNIT(.MILLI.,.METRE.)" in step_path.read_text(
        encoding="utf-8", errors="ignore"
    )

    reimported = import_step(step_path)
    assert reimported.volume == pytest.approx(part.volume, abs=1e-4)
    rbb = reimported.bounding_box()
    assert (rbb.xmin, rbb.ymin, rbb.zmin, rbb.xmax, rbb.ymax, rbb.zmax) == pytest.approx(
        (bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax), abs=1e-4
    )

    # STL ASCII and binary exports.
    stl_ascii = tmp_path / "part_ascii.stl"
    export_stl(part, stl_ascii, ascii=True)
    ascii_bytes = stl_ascii.read_bytes()
    assert ascii_bytes.lstrip().startswith(b"solid")
    assert b"facet normal" in ascii_bytes

    stl_bin = tmp_path / "part_bin.stl"
    export_stl(part, stl_bin, ascii=False)
    bin_bytes = stl_bin.read_bytes()
    n_tris = int.from_bytes(bin_bytes[80:84], "little")
    assert n_tris > 0
    assert len(bin_bytes) == 84 + 50 * n_tris

    captured = capsys.readouterr()
    assert captured.out == ""

    with pytest.raises(FileNotFoundError):
        import_step(tmp_path / "does_not_exist.step")
    bad_step = tmp_path / "corrupt.step"
    bad_step.write_text("not a step file", encoding="utf-8")
    with pytest.raises(GeometryError):
        import_step(bad_step)


def test_from_native_zero_import_guard():
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    )
    probe = (
        "import sys; "
        "from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox; "
        "from vibe_cading.geometry import Solid; "
        "s = Solid.from_native(BRepPrimAPI_MakeBox(1, 1, 1).Shape()); "
        "assert abs(s.volume - 1.0) < 1e-6, f'bad volume {s.volume}'; "
        "assert 'cadquery' not in sys.modules, 'cadquery loaded'; "
        "assert 'build123d' not in sys.modules, 'build123d loaded'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_svg_render_errors_and_d4_golden_parity():
    box = _make_box(4.0, 4.0, 4.0)
    with pytest.raises(ValueError):
        Solid.empty().to_svg()
    with pytest.raises(ValueError):
        box.to_svg("no_such_view")
    with pytest.raises(ValueError):
        box.to_svg((0.0, 0.0, 0.0))

    # D4 Test #14 pure-OCP parity against golden fixture.
    canon_box = Solid(BRepPrimAPI_MakeBox(20.0, 12.0, 8.0).Shape()).translate(
        (-10.0, -6.0, -4.0)
    )
    canon_hole = Solid(
        BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(0.0, 0.0, 4.0), gp_Dir(0.0, 0.0, -1.0)), 3.0, 8.0
        ).Shape()
    )
    canon_svg = canon_box.cut(canon_hole).to_svg("iso_ne").encode("utf-8")
    assert canon_svg == _FIXTURE_SVG.read_bytes()

    # D4 Test #14 native CadQuery parity against exact same golden fixture.
    cq = pytest.importorskip("cadquery")
    cq_part = cq.Workplane("XY").box(20.0, 12.0, 8.0).faces(">Z").workplane().hole(6.0)
    assert Solid.from_native(cq_part).to_svg("iso_ne").encode("utf-8") == _FIXTURE_SVG.read_bytes()
