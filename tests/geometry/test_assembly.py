# SPDX-License-Identifier: Apache-2.0

"""Unit and integration tests for :mod:`vibe_cading.geometry.assembly`."""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from vibe_cading.design import (
    ManufacturingIntent,
    PartIdentity,
    ToleranceContract,
    extract_intent_from_step_file,
)
from vibe_cading.geometry import Assembly, AssemblyPart, Solid, as_assembly, import_step
from vibe_cading.geometry._color import DEFAULT_ASSEMBLY_PALETTE, resolve_color
from vibe_cading.geometry.threemf import inspect_3mf, read_3mf_intent, read_3mf_source_step
from vibe_cading.protocols import AssemblyProtocol, PartProtocol

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _box(dx: float, dy: float, dz: float) -> Solid:
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

    return Solid(BRepPrimAPI_MakeBox(dx, dy, dz).Shape())


def _parse_glb(glb: bytes) -> tuple[dict, bytes]:
    magic, version, total_len = struct.unpack_from("<III", glb, 0)
    assert magic == 0x46546C67
    assert version == 2
    assert total_len == len(glb)
    json_len, json_type = struct.unpack_from("<II", glb, 12)
    assert json_type == 0x4E4F534A
    gltf = json.loads(glb[20 : 20 + json_len].decode("utf-8").rstrip(" "))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", glb, bin_off)
    assert bin_type == 0x004E4942
    return gltf, glb[bin_off + 8 : bin_off + 8 + bin_len]


def test_assembly_part_validation_and_to_piece():
    b = _box(4.0, 5.0, 6.0)
    part = AssemblyPart(
        solid=b,
        name="  BasePlate  ",
        color="royalblue",
        explosion_vector=(0, 0, -1),
        material_role="structural",
        material_hint="PETG",
    )
    assert part.name == "BasePlate"
    assert part.explosion_vector == (0.0, 0.0, -1.0)
    assert part.to_piece() == (b, "BasePlate", "royalblue")

    with pytest.raises(TypeError, match="Solid"):
        AssemblyPart(solid="not_solid", name="A", color="red")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="empty"):
        AssemblyPart(solid=Solid.empty(), name="A", color="red")
    with pytest.raises(ValueError, match="non-empty"):
        AssemblyPart(solid=b, name="   ", color="red")
    with pytest.raises(TypeError, match="finite number"):
        AssemblyPart(solid=b, name="A", color="red", explosion_vector=(True, 0.0, 0.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="finite"):
        AssemblyPart(solid=b, name="A", color="red", explosion_vector=(float("nan"), 0.0, 0.0))
    with pytest.raises(ValueError, match="material_role"):
        AssemblyPart(solid=b, name="A", color="red", material_role="invalid_role")
    with pytest.raises(ValueError, match="material_hint"):
        AssemblyPart(solid=b, name="A", color="red", material_hint="Unobtanium")


def test_assembly_add_coercion_all_sources_and_disambiguation():
    bd = pytest.importorskip("build123d")

    class SimplePart:
        def __init__(self, s: Solid) -> None:
            self._solid = s

        @property
        def solid(self) -> Solid:
            return self._solid

    class PiecesOnlyAsm:
        def assembly_pieces(self):
            return [
                (_box(2.0, 2.0, 2.0), "PinA", "crimson"),
                (_box(2.0, 2.0, 2.0).translate((5.0, 0.0, 0.0)), "PinB", "gold"),
            ]

    class RichAsm:
        def to_assembly(self) -> Assembly:
            sub = Assembly("Rich")
            sub.add(
                _box(3.0, 3.0, 3.0),
                name="FlexPad",
                color="dimgray",
                explosion_vector=(0.0, 0.0, 1.0),
                material_role="flexible",
                material_hint="TPU",
            )
            return sub

        def assembly_pieces(self):
            return self.to_assembly().assembly_pieces()

    asm = Assembly("TestAsm")
    assert isinstance(asm, AssemblyProtocol)
    assert isinstance(asm, PartProtocol)
    assert asm.solid.is_empty

    # 1. Direct Solid (default name + palette color)
    asm.add(_box(4.0, 4.0, 4.0))
    # 2. PartProtocol (default name = class name)
    asm.add(SimplePart(_box(4.0, 4.0, 4.0)), loc=(10.0, 0.0, 0.0))
    # 3. AssemblyProtocol without to_assembly() with prefix
    asm.add(PiecesOnlyAsm(), name="pins", loc=(0.0, 10.0, 0.0))
    # 4. AssemblyProtocol with to_assembly() preserves rich metadata
    asm.add(RichAsm(), name="pad")
    # 5. Native build123d Shape fallback
    asm.add(bd.Box(2.0, 2.0, 2.0), name="NativeBd", loc=(0.0, 0.0, 10.0))

    assert [p.name for p in asm] == [
        "part_1",
        "SimplePart",
        "pins/PinA",
        "pins/PinB",
        "pad/FlexPad",
        "NativeBd",
    ]
    assert asm.parts[0].color == DEFAULT_ASSEMBLY_PALETTE[0]
    assert asm.parts[1].color == DEFAULT_ASSEMBLY_PALETTE[1]
    assert asm.parts[2].color == "crimson"
    assert asm.parts[3].color == "gold"
    assert asm.parts[4].material_role == "flexible"
    assert asm.parts[4].material_hint == "TPU"
    assert asm.parts[4].explosion_vector == (0.0, 0.0, 1.0)
    assert len(asm) == 6
    assert asm.solid.solid_count == 6

    # Deterministic duplicate-name disambiguation including pre-existing _2
    dup = Assembly("DupTest")
    dup.add(_box(1.0, 1.0, 1.0), name="bolt_2")
    dup.add(_box(1.0, 1.0, 1.0), name="bolt")
    dup.add(_box(1.0, 1.0, 1.0), name="bolt")
    dup.add(_box(1.0, 1.0, 1.0), name="bolt")
    assert [p.name for p in dup.parts] == ["bolt_2", "bolt", "bolt_3", "bolt_4"]

    # Self-add snapshots cleanly without infinite loop
    self_asm = Assembly("Self")
    self_asm.add(_box(2.0, 2.0, 2.0), name="A")
    self_asm.add(self_asm, loc=(5.0, 0.0, 0.0))
    assert [p.name for p in self_asm.parts] == ["A", "A_2"]
    assert self_asm.parts[1].solid.bounding_box().xmin == pytest.approx(5.0, abs=1e-4)

    # Atomic rollback: invalid add does not partially mutate assembly
    before_len = len(asm)
    with pytest.raises(ValueError, match="empty"):
        asm.add(Solid.empty(), name="Bad")
    assert len(asm) == before_len
    with pytest.raises(TypeError, match="instance"):
        asm.add(SimplePart)


@pytest.mark.cadquery_vtk
def test_assembly_add_native_cadquery_optional():
    cq = pytest.importorskip("cadquery")
    asm = Assembly("CqInput")
    wp = cq.Workplane("XY").box(6.0, 4.0, 2.0)
    loc = cq.Location(cq.Vector(10.0, 0.0, 0.0), cq.Vector(0.0, 0.0, 1.0), 90.0)
    asm.add(wp, name="CqBox", loc=loc, color="coral")
    bb = asm.parts[0].solid.bounding_box()
    # 6x4 box rotated 90 deg around Z -> 4x6 centered at X=10: X in [8, 12], Y in [-3, 3]
    assert bb.xmin == pytest.approx(8.0, abs=1e-4)
    assert bb.xmax == pytest.approx(12.0, abs=1e-4)
    assert bb.ymin == pytest.approx(-3.0, abs=1e-4)
    assert bb.ymax == pytest.approx(3.0, abs=1e-4)


def test_assembly_rotation_loc_and_nested_explosion_vector_rotation():
    bd = pytest.importorskip("build123d")
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from OCP.TopLoc import TopLoc_Location

    sub = Assembly("Sub")
    sub.add(
        _box(10.0, 2.0, 2.0),
        name="Arm",
        color="steelblue",
        explosion_vector=(1.0, 0.0, 0.0),
        material_role="structural",
    )

    # 1. Rotation=(0, 0, 90) + 3-tuple loc rotates both solid and child explosion_vector
    parent = Assembly("Parent")
    parent.add(sub, name="left", rotation=(0.0, 0.0, 90.0), loc=(5.0, 0.0, 0.0))
    arm = parent.parts[0]
    assert arm.name == "left/Arm"
    # (1, 0, 0) rotated +90 deg around Z -> (0, 1, 0)
    assert arm.explosion_vector == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
    # Box [0..10, 0..2, 0..2] rot +90Z -> [-2..0, 0..10, 0..2] + (5,0,0) -> [3..5, 0..10, 0..2]
    bb = arm.solid.bounding_box()
    assert bb.xmin == pytest.approx(3.0, abs=1e-4)
    assert bb.xmax == pytest.approx(5.0, abs=1e-4)
    assert bb.ymax == pytest.approx(10.0, abs=1e-4)

    # 2. Native build123d.Location with rotation also rotates child explosion_vector
    bd_loc = bd.Location((0.0, 0.0, 20.0), (0.0, -90.0, 0.0))
    parent.add(sub, name="up", loc=bd_loc)
    arm_up = parent.parts[1]
    assert arm_up.name == "up/Arm"
    # (1, 0, 0) rotated -90 deg around Y -> (0, 0, +1)
    assert arm_up.explosion_vector == pytest.approx((0.0, 0.0, 1.0), abs=1e-9)
    assert arm_up.solid.bounding_box().zmax == pytest.approx(30.0, abs=1e-4)

    # 3. Raw OCP gp_Trsf and TopLoc_Location
    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 3.141592653589793 / 2.0)
    trsf.SetTranslationPart(gp_Vec(0.0, 20.0, 0.0))
    parent.add(sub, name="trsf", loc=trsf)
    assert parent.parts[2].explosion_vector == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
    parent.add(sub, name="toploc", loc=TopLoc_Location(trsf))
    assert parent.parts[3].explosion_vector == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)


def test_assembly_explode_is_immutable_and_preserves_metadata():
    asm = Assembly("Explodable")
    asm.add(
        _box(4.0, 4.0, 4.0),
        name="Anchor",
        color="dimgray",
        explosion_vector=(0.0, 0.0, 0.0),
        material_role="structural",
    )
    asm.add(
        _box(4.0, 4.0, 4.0),
        name="Cap",
        color="royalblue",
        explosion_vector=(0.0, 0.0, 1.0),
        material_role="cosmetic",
        material_hint="PLA",
    )
    asm.add(
        _box(4.0, 4.0, 4.0),
        name="Unvectored",
        color="gold",
    )

    orig_cap_zmax = asm.parts[1].solid.bounding_box().zmax
    exploded = asm.explode(15.0)

    # Original untouched
    assert asm.parts[1].solid.bounding_box().zmax == pytest.approx(orig_cap_zmax, abs=1e-6)
    # Exploded translated Cap by +15 mm Z; Anchor and Unvectored unchanged
    assert exploded.parts[0].solid.bounding_box().zmax == pytest.approx(orig_cap_zmax, abs=1e-6)
    assert exploded.parts[1].solid.bounding_box().zmax == pytest.approx(orig_cap_zmax + 15.0, abs=1e-4)
    assert exploded.parts[2].solid.bounding_box().zmax == pytest.approx(orig_cap_zmax, abs=1e-6)
    # Metadata preserved
    assert exploded.parts[1].material_role == "cosmetic"
    assert exploded.parts[1].material_hint == "PLA"
    assert exploded.parts[1].explosion_vector == (0.0, 0.0, 1.0)


def test_assembly_export_glb_3mf_step_stl_and_roundtrips(tmp_path):
    asm = Assembly("DemoAssembly")
    # Include identical Solid added twice (tests XCAF distinct copy) + multi-solid compound part
    base = _box(10.0, 10.0, 4.0)
    cap = _box(6.0, 6.0, 3.0).translate((2.0, 2.0, 4.0))
    twin = Solid.compound((
        _box(2.0, 2.0, 2.0).translate((15.0, 0.0, 0.0)),
        _box(2.0, 2.0, 2.0).translate((20.0, 0.0, 0.0)),
    ))
    asm.add(
        base,
        name="BaseHousing",
        color="royalblue",
        explosion_vector=(0.0, 1.0, 0.0),
        material_role="structural",
    )
    asm.add(
        cap,
        name="FlexSeal",
        color="darkorange",
        explosion_vector=(0.0, 0.0, 1.0),
        material_role="flexible",
        material_hint="TPU",
    )
    asm.add(twin, name="TwinPins", color="#3cb371")

    expected_vol = base.volume + cap.volume + twin.volume

    # 1. GLB export with Y-up node.extras["vibe_cading"]
    glb_path = asm.export_glb(tmp_path / "demo.glb")
    gltf, _bin = _parse_glb(glb_path.read_bytes())
    assert [n["name"] for n in gltf["nodes"]] == ["BaseHousing", "FlexSeal", "TwinPins"]
    # CAD (0, 1, 0) -> glTF Y-up [0, 0, -1]
    assert gltf["nodes"][0]["extras"] == {
        "vibe_cading": {
            "explosion_vector": [0.0, 0.0, -1.0],
            "material_role": "structural",
        }
    }
    # CAD (0, 0, 1) -> glTF Y-up [0, 1, 0]
    assert gltf["nodes"][1]["extras"] == {
        "vibe_cading": {
            "explosion_vector": [0.0, 1.0, 0.0],
            "material_role": "flexible",
            "material_hint": "TPU",
        }
    }
    # TwinPins has no metadata -> no extras key
    assert "extras" not in gltf["nodes"][2]

    # 2. 3MF export with intent + embed_step
    intent = ManufacturingIntent(
        part=PartIdentity(name="demo_assembly", bodies=asm.to_body_specs()),
        tolerances=ToleranceContract(baked_in=True, profile_name="fdm_standard"),
    )
    mf_path = asm.export_3mf(tmp_path / "demo.3mf", intent=intent, embed_step=True)
    info = inspect_3mf(mf_path)
    assert info["is_assembly"] is True
    assert info["assemblies"][0]["name"] == "DemoAssembly"
    assert [o["name"] for o in info["objects"]] == ["BaseHousing", "FlexSeal", "TwinPins"]
    assert info["has_intent"] is True
    assert info["has_source_step"] is True
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(mf_path, "r") as zf:
        root = ET.fromstring(zf.read("3D/3dmodel.model"))
    colors = [b.attrib["displaycolor"] for b in root.findall("./m:resources/m:basematerials/m:base", ns)]
    assert colors == ["#4169E1FF", "#FF8C00FF", "#3CB371FF"]
    loaded_intent = read_3mf_intent(mf_path)
    assert loaded_intent is not None
    assert len(loaded_intent.part.bodies) == 3
    assert loaded_intent.part.bodies[1].material_override is not None
    assert loaded_intent.part.bodies[1].material_override.recommended[0].family == "TPU"
    embedded_step = read_3mf_source_step(mf_path)
    assert embedded_step is not None
    assert b"BaseHousing" in embedded_step and b"FlexSeal" in embedded_step

    # 3. XCAF STEP export: preserves root + piece names, colors, intent, and round-trips geometry
    step_path = asm.export_step(tmp_path / "demo.step", intent=intent)
    step_text = step_path.read_text(encoding="utf-8", errors="replace")
    assert "DemoAssembly" in step_text
    assert "BaseHousing" in step_text
    assert "FlexSeal" in step_text
    assert "TwinPins" in step_text
    assert "COLOUR_RGB" in step_text

    # Verify sRGB values written into COLOUR_RGB lines accurately reflect all 3 part colors
    parsed_rgb = [
        (float(r), float(g), float(b))
        for r, g, b in re.findall(
            r"COLOUR_RGB\('[^']*',([0-9.eE+-]+),([0-9.eE+-]+),([0-9.eE+-]+)\)",
            step_text,
        )
    ]
    assert len(parsed_rgb) >= 3
    for color_name in ("royalblue", "darkorange", "#3cb371"):
        exp_rgb = resolve_color(color_name)
        assert any(
            abs(r - exp_rgb[0]) < 1e-2
            and abs(g - exp_rgb[1]) < 1e-2
            and abs(b - exp_rgb[2]) < 1e-2
            for r, g, b in parsed_rgb
        ), f"Expected COLOUR_RGB matching {color_name!r} ({exp_rgb}) in {parsed_rgb}"

    rt_solid = import_step(step_path)
    assert rt_solid.solid_count == 4  # BaseHousing(1) + FlexSeal(1) + TwinPins(2)
    assert rt_solid.volume == pytest.approx(expected_vol, rel=1e-4)

    step_intent = extract_intent_from_step_file(step_path)
    assert step_intent is not None
    assert step_intent.part.name == "demo_assembly"
    assert [b.name for b in step_intent.part.bodies] == ["BaseHousing", "FlexSeal", "TwinPins"]

    # 4. STL export
    stl_path = asm.export_stl(tmp_path / "demo.stl")
    assert stl_path.is_file() and stl_path.stat().st_size > 84

    # 5. Embedded STEP SHA-256 updates geometry_ref.source_sha256 when geometry_ref present
    from vibe_cading.design import GeometryRef

    bb = asm.bounding_box()
    intent_with_ref = ManufacturingIntent(
        part=PartIdentity(name="demo_assembly", bodies=asm.to_body_specs()),
        geometry_ref=GeometryRef(
            bbox_min_mm=(bb.xmin, bb.ymin, bb.zmin),
            bbox_max_mm=(bb.xmax, bb.ymax, bb.zmax),
            body_count=4,
            source_format="3mf",
        ),
        tolerances=ToleranceContract(baked_in=True, profile_name="fdm_standard"),
    )
    mf_ref_path = asm.export_3mf(tmp_path / "demo_ref.3mf", intent=intent_with_ref, embed_step=True)
    ref_step = read_3mf_source_step(mf_ref_path)
    ref_intent = read_3mf_intent(mf_ref_path)
    assert ref_step is not None and ref_intent is not None and ref_intent.geometry_ref is not None
    assert ref_intent.geometry_ref.source_sha256 == hashlib.sha256(ref_step).hexdigest()


def test_assembly_backend_conversions_and_to_body_specs():
    bd = pytest.importorskip("build123d")
    asm = Assembly("InteropAsm")
    asm.add(_box(4.0, 4.0, 4.0), name="Part-A", color="royalblue", material_role="structural")
    asm.add(
        _box(4.0, 4.0, 4.0).translate((10.0, 0.0, 0.0)),
        name="Part A",
        color="gold",
        material_role="flexible",
        material_hint="TPU",
    )

    # build123d Compound conversion
    bd_comp = asm.to_build123d()
    assert isinstance(bd_comp, bd.Compound)
    assert bd_comp.label == "InteropAsm"
    assert [c.label for c in bd_comp.children] == ["Part-A", "Part A"]
    assert all(c.color is not None for c in bd_comp.children)

    # to_body_specs() produces unique slugs even on slug collisions ("Part-A" vs "Part A")
    specs = asm.to_body_specs()
    assert len(specs) == 2
    assert len({s.id for s in specs}) == 2
    assert specs[0].role == "structural" and specs[0].material_override is None
    assert specs[1].role == "flexible" and specs[1].material_override is not None
    assert specs[1].material_override.recommended[0].family == "TPU"


@pytest.mark.cadquery_vtk
def test_assembly_to_cadquery_optional():
    cq = pytest.importorskip("cadquery")
    asm = Assembly("CqOut")
    asm.add(_box(4.0, 4.0, 4.0), name="Body", color="gold")
    asm.add(_box(2.0, 2.0, 2.0).translate((6.0, 0.0, 0.0)), name="sub/Cap", color="royalblue")

    cq_asm = asm.to_cadquery()
    assert isinstance(cq_asm, cq.Assembly)
    assert cq_asm.name == "CqOut"
    assert [c.name for c in cq_asm.children] == ["Body", "sub/Cap"]
    assert all(c.color is not None for c in cq_asm.children)


def test_empty_assembly_and_as_assembly_edge_cases(tmp_path):
    empty = Assembly("Empty")
    assert len(empty) == 0
    assert empty.solid.is_empty
    with pytest.raises(ValueError, match="empty"):
        empty.bounding_box()
    with pytest.raises(ValueError, match="empty"):
        empty.to_glb_bytes()
    with pytest.raises(ValueError, match="empty"):
        empty.export_glb(tmp_path / "e.glb")
    with pytest.raises(ValueError, match="empty"):
        empty.export_3mf(tmp_path / "e.3mf")
    with pytest.raises(ValueError, match="empty"):
        empty.export_step(tmp_path / "e.step")
    with pytest.raises(ValueError, match="empty"):
        empty.export_stl(tmp_path / "e.stl")

    # as_assembly handles Assembly, AssemblyProtocol, non-assembly, and class objects
    assert as_assembly(empty) is empty
    assert as_assembly(_box(2.0, 2.0, 2.0)) is None
    assert as_assembly(Assembly) is None

    class OnlyPieces:
        def assembly_pieces(self):
            return [(_box(3.0, 3.0, 3.0), "Solo", "teal")]

    coerced = as_assembly(OnlyPieces(), name="CustomName")
    assert isinstance(coerced, Assembly)
    assert coerced.name == "CustomName"
    assert [p.name for p in coerced.parts] == ["Solo"]
    assert as_assembly(OnlyPieces) is None

    # Non-string piece name in assembly_pieces() is rejected (never coerced to "None")
    class BadPieceName:
        def assembly_pieces(self):
            return [(_box(2.0, 2.0, 2.0), None, "red")]

    with pytest.raises(ValueError, match="non-empty string"):
        Assembly("Bad").add(BadPieceName())


def test_to_assembly_only_consistency_getattr_safety_and_scaled_trsf(monkeypatch, tmp_path):
    """Static to_assembly()-only objects behave consistently; dynamic __getattr__ is never triggered."""
    import types

    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    from vibe_cading.tools import model_loader

    class ToAsmOnly:
        def to_assembly(self) -> Assembly:
            return Assembly("ToAsmOnly").add(
                _box(4.0, 4.0, 4.0),
                name="Widget",
                color="crimson",
                explosion_vector=(1.0, 0.0, 0.0),
                material_role="cosmetic",
            )

    inst = ToAsmOnly()
    # 1. as_assembly()
    coerced = as_assembly(inst)
    assert isinstance(coerced, Assembly)
    assert [p.name for p in coerced.parts] == ["Widget"]
    assert coerced.parts[0].color == "crimson"

    # 2. Assembly.add() expands ToAsmOnly consistently (preserving metadata)
    outer = Assembly("Outer").add(inst, name="nested", rotation=(0.0, 0.0, 90.0))
    assert [p.name for p in outer.parts] == ["nested/Widget"]
    assert outer.parts[0].color == "crimson"
    assert outer.parts[0].material_role == "cosmetic"
    assert outer.parts[0].explosion_vector == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)

    # 3. model_loader.load_target_pieces() also honors ToAsmOnly consistently
    mod_name = "_test_to_asm_only_mod"
    mod = types.ModuleType(mod_name)
    mod.ToAsmOnly = ToAsmOnly  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, mod_name, mod)
    label, pieces = model_loader.load_target_pieces(f"{mod_name}.ToAsmOnly")
    assert label == "ToAsmOnly"
    assert [(n, c) for _, n, c in pieces] == [("Widget", "crimson")]

    # 4. Dynamic __getattr__ proxy must NEVER trigger attribute lookup in as_assembly()
    called: list[str] = []

    class DynamicProxy:
        def __getattr__(self, attr: str):
            called.append(attr)
            return lambda: "should_not_be_called"

    proxy = DynamicProxy()
    assert as_assembly(proxy) is None
    assert called == []

    # 5. Scaled gp_Trsf rotates child explosion_vector without distorting its magnitude
    from OCP.gp import gp_Ax2

    trsf_scaled = gp_Trsf()
    trsf_scaled.SetRotation(
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        3.141592653589793 / 2.0,
    )
    trsf_scaled.SetScaleFactor(2.0)
    scaled_outer = Assembly("Scaled").add(inst, loc=trsf_scaled)
    assert scaled_outer.parts[0].explosion_vector == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
    assert scaled_outer.parts[0].solid.bounding_box().xlen == pytest.approx(8.0, abs=1e-4)

    # 6. Mirror gp_Trsf preserves reflection sign on child explosion_vector
    trsf_mirror = gp_Trsf()
    trsf_mirror.SetMirror(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0)))
    mirrored_outer = Assembly("Mirrored").add(inst, loc=trsf_mirror)
    assert mirrored_outer.parts[0].explosion_vector == pytest.approx((-1.0, 0.0, 0.0), abs=1e-9)
    assert mirrored_outer.parts[0].solid.bounding_box().xmin == pytest.approx(-4.0, abs=1e-4)
    assert mirrored_outer.parts[0].solid.bounding_box().xmax == pytest.approx(0.0, abs=1e-4)


def test_color_and_assembly_modules_import_zero_ocp_or_backends():
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    probe = (
        "import sys; "
        "import vibe_cading.geometry._color; "
        "import vibe_cading.geometry.assembly; "
        "from vibe_cading.geometry import Assembly, AssemblyPart, as_assembly; "
        "leaked = [m for m in sys.modules if m.startswith(('OCP', 'cadquery', 'build123d', 'trimesh', 'manifold3d'))]; "
        "assert not leaked, f'leaked: {leaked}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
