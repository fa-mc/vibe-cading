# SPDX-License-Identifier: Apache-2.0

"""Unit and OCCT integration tests for pure-stdlib :mod:`vibe_cading.geometry.threemf`."""

from __future__ import annotations

import hashlib
import io
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path

import pytest

from vibe_cading.design import (
    BodySpec,
    GeometryRef,
    ManufacturingIntent,
    PartIdentity,
    THREEMF_INTENT_PATH,
    THREEMF_SOURCE_STEP_PATH,
    ToleranceContract,
    discover_intent,
    extract_intent_from_step_file,
)
from vibe_cading.geometry.bbox import BBox
from vibe_cading.geometry.threemf import (
    inspect_3mf,
    pack_3mf_bytes,
    read_3mf_intent,
    read_3mf_source_step,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_NS = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}


def _split_face_box_mesh() -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    """2x4x6 mm box with duplicated per-face vertices (mimicking OCCT face triangulation)."""
    faces = [
        [(0, 0, 0), (2, 4, 0), (2, 0, 0), (0, 4, 0)],  # -Z
        [(0, 0, 6), (2, 0, 6), (2, 4, 6), (0, 4, 6)],  # +Z
        [(0, 0, 0), (2, 0, 0), (2, 0, 6), (0, 0, 6)],  # -Y
        [(2, 4, 0), (0, 4, 0), (0, 4, 6), (2, 4, 6)],  # +Y
        [(2, 0, 0), (2, 4, 0), (2, 4, 6), (2, 0, 6)],  # +X
        [(0, 4, 0), (0, 0, 0), (0, 0, 6), (0, 4, 6)],  # -X
    ]
    verts: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    # Face 0 has vertices ordered (0, 2, 1) and (0, 3, 2); others are quads (0,1,2) & (0,2,3).
    base = 0
    for f_idx, quad in enumerate(faces):
        verts.extend((float(x), float(y), float(z)) for x, y, z in quad)
        if f_idx == 0:
            tris.append((base + 0, base + 1, base + 2))
            tris.append((base + 0, base + 3, base + 1))
        else:
            tris.append((base + 0, base + 1, base + 2))
            tris.append((base + 0, base + 2, base + 3))
        base += 4
    return verts, tris


def _assert_watertight_manifold(model_xml: bytes) -> None:
    """Assert every mesh object in 3dmodel.model is closed and edge-manifold."""
    root = ET.fromstring(model_xml)
    objects = root.findall("./m:resources/m:object", _NS)
    assert objects, "Expected at least one <object> in 3dmodel.model"
    mesh_objects = [o for o in objects if o.find("./m:components", _NS) is None]
    assert mesh_objects, "Expected at least one mesh <object> in 3dmodel.model"
    for obj in mesh_objects:
        tris = obj.findall("./m:mesh/m:triangles/m:triangle", _NS)
        assert len(tris) >= 4
        half_edges: Counter[tuple[int, int]] = Counter()
        for t in tris:
            v1 = int(t.attrib["v1"])
            v2 = int(t.attrib["v2"])
            v3 = int(t.attrib["v3"])
            assert len({v1, v2, v3}) == 3
            half_edges[(v1, v2)] += 1
            half_edges[(v2, v3)] += 1
            half_edges[(v3, v1)] += 1
        for (a, b), count in half_edges.items():
            assert count == 1, f"Non-manifold duplicate half-edge {(a, b)} (count={count})"
            assert half_edges.get((b, a), 0) == 1, f"Open boundary edge {(a, b)} without twin {(b, a)}"


def test_pack_3mf_welds_seams_is_deterministic_and_embeds_metadata(tmp_path):
    verts, tris = _split_face_box_mesh()
    assert len(verts) == 24  # 6 faces * 4 duplicated corner vertices

    # Append a degenerate triangle that must be skipped cleanly.
    tris_with_degen = [*tris, (0, 0, 1)]
    intent = ManufacturingIntent(
        part=PartIdentity(name="unit_box", title="Unit Box", summary="2x4x6 mm test box"),
        tolerances=ToleranceContract(baked_in=True, profile_name="fdm_standard"),
    )
    fake_step = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"

    bytes_a, meta_a = pack_3mf_bytes(
        [
            (verts, tris_with_degen, "BoxA", (0.2, 0.4, 0.8), BBox(0, 0, 0, 2, 4, 6)),
            (verts, tris, "BoxB", (0.8, 0.2, 0.2)),
        ],
        intent=intent,
        source_step_bytes=fake_step,
    )
    bytes_b, meta_b = pack_3mf_bytes(
        [
            (verts, tris_with_degen, "BoxA", (0.2, 0.4, 0.8), BBox(0, 0, 0, 2, 4, 6)),
            (verts, tris, "BoxB", (0.8, 0.2, 0.2)),
        ],
        intent=intent,
        source_step_bytes=fake_step,
    )

    # Byte-for-byte deterministic across runs.
    assert bytes_a == bytes_b
    assert meta_a == meta_b
    assert meta_a["unit"] == "millimeter"
    # Seam welding collapsed 24 face-corner vertices down to 8 unique corners per box!
    assert meta_a["parts"][0]["vertices"] == 8
    assert meta_a["parts"][0]["triangles"] == 12
    assert meta_a["parts"][0]["bbox_mm"] == {"min": [0.0, 0.0, 0.0], "max": [2.0, 4.0, 6.0]}
    assert meta_a["has_intent"] is True
    assert meta_a["has_source_step"] is True

    out_path = tmp_path / "multi_box.3mf"
    out_path.write_bytes(bytes_a)

    # Verify ZIP contents, 3MF Core XML, basematerials/pid/pindex, and manifold watertightness.
    with zipfile.ZipFile(out_path, "r") as zf:
        names = set(zf.namelist())
        assert {
            "[Content_Types].xml",
            "_rels/.rels",
            "3D/3dmodel.model",
            THREEMF_INTENT_PATH,
            THREEMF_SOURCE_STEP_PATH,
        }.issubset(names)
        model_xml = zf.read("3D/3dmodel.model")
        _assert_watertight_manifold(model_xml)
        root = ET.fromstring(model_xml)
        base_mats = root.findall("./m:resources/m:basematerials/m:base", _NS)
        assert len(base_mats) == 2
        assert base_mats[0].attrib["displaycolor"] == "#3366CCFF"
        assert base_mats[1].attrib["displaycolor"] == "#CC3333FF"
        objs = root.findall("./m:resources/m:object", _NS)
        assert [(o.attrib.get("pid"), o.attrib.get("pindex")) for o in objs] == [
            ("1", "0"),
            ("1", "1"),
        ]

    info = inspect_3mf(out_path)
    assert info["unit"] == "millimeter"
    assert info["is_assembly"] is False
    assert info["assemblies"] == []
    assert [obj["name"] for obj in info["objects"]] == ["BoxA", "BoxB"]
    assert info["has_intent"] is True
    assert info["has_source_step"] is True

    # Round-trip intent + embedded STEP bytes + discovery helper.
    assert read_3mf_intent(out_path) == intent
    assert read_3mf_intent(bytes_a) == intent
    assert discover_intent(out_path) == intent
    assert read_3mf_source_step(out_path) == fake_step


@pytest.mark.parametrize(
    "unit, expected_min, expected_max",
    [
        ("micron", [-0.0012, -0.0024, -0.0036], [0.0008, 0.0016, 0.0024]),
        ("millimeter", [-1.2, -2.4, -3.6], [0.8, 1.6, 2.4]),
        ("centimeter", [-12.0, -24.0, -36.0], [8.0, 16.0, 24.0]),
        ("inch", [-30.48, -60.96, -91.44], [20.32, 40.64, 60.96]),
        ("foot", [-365.76, -731.52, -1097.28], [243.84, 487.68, 731.52]),
        ("meter", [-1200.0, -2400.0, -3600.0], [800.0, 1600.0, 2400.0]),
        (None, [-1.2, -2.4, -3.6], [0.8, 1.6, 2.4]),
    ],
)
@pytest.mark.parametrize("from_path", [False, True], ids=["bytes", "path"])
def test_inspect_3mf_reports_bounds_in_mm(unit, expected_min, expected_max, from_path, tmp_path):
    verts, tris = _split_face_box_mesh()
    verts = [(x - 1.2, y - 2.4, z - 3.6) for x, y, z in verts]
    archive, _ = pack_3mf_bytes([(verts, tris, "UnitBox")])
    result = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(archive)) as source, zipfile.ZipFile(result, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "3D/3dmodel.model":
                replacement = b"" if unit is None else f' unit="{unit}"'.encode()
                assert b' unit="millimeter"' in data
                data = data.replace(b' unit="millimeter"', replacement)
            target.writestr(name, data)
    payload = result.getvalue()
    if from_path:
        path = tmp_path / "unit-box.3mf"
        path.write_bytes(payload)
        info = inspect_3mf(path)
    else:
        info = inspect_3mf(payload)
    assert info["unit"] == (unit or "millimeter")
    assert len(info["objects"]) == 1
    obj = info["objects"][0]
    assert obj["name"] == "UnitBox"
    assert (obj["vertices"], obj["triangles"]) == (8, 12)
    assert obj["bbox_mm"]["min"] == expected_min
    assert obj["bbox_mm"]["max"] == expected_max


def test_inspect_3mf_rejects_unsupported_unit():
    verts, tris = _split_face_box_mesh()
    archive, _ = pack_3mf_bytes([(verts, tris, "InvalidUnit")])
    result = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(archive)) as source, zipfile.ZipFile(result, "w") as target:
        for name in source.namelist():
            target.writestr(name, source.read(name).replace(b'unit="millimeter"', b'unit="yard"'))
    with pytest.raises(ValueError, match="Unsupported 3MF model unit: 'yard'"):
        inspect_3mf(result.getvalue())


def test_pack_3mf_rejects_empty_or_invalid_inputs():
    with pytest.raises(ValueError, match="at least one part"):
        pack_3mf_bytes([])

    verts, tris = _split_face_box_mesh()
    with pytest.raises(ValueError, match="non-finite"):
        bad_verts = list(verts)
        bad_verts[0] = (float("nan"), 0.0, 0.0)
        pack_3mf_bytes([(bad_verts, tris, "Bad")])

    # Unreferenced NaN vertex must also be rejected.
    with pytest.raises(ValueError, match="non-finite"):
        pack_3mf_bytes([([*verts, (float("inf"), 0.0, 0.0)], tris, "UnrefInf")])

    # XML 1.0 illegal control char must raise ValueError instead of writing corrupt XML.
    with pytest.raises(ValueError, match="XML 1.0 forbids"):
        pack_3mf_bytes([(verts, tris, "Bad\x0bName")])

    # Bool vertex coords, bool indices, bool RGB channels, and empty metadata keys must be rejected.
    with pytest.raises(ValueError, match="non-finite"):
        bad_bool_v = list(verts)
        bad_bool_v[0] = (True, 0.0, 0.0)  # type: ignore[assignment]
        pack_3mf_bytes([(bad_bool_v, tris, "BoolVert")])
    with pytest.raises(ValueError, match="not bool"):
        pack_3mf_bytes([(verts, [(0, 1, True)], "BoolTri")])  # type: ignore[list-item]
    with pytest.raises(ValueError, match="float sequence"):
        pack_3mf_bytes([(verts, tris, "BoolRgb", (True, 0.0, 0.0))])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="non-empty"):
        pack_3mf_bytes([(verts, tris, "EmptyMeta")], metadata={"": "v"})

    # Uncolored-only archive omits <basematerials> and starts object IDs at 1;
    # mixed colored + uncolored assigns pid/pindex only to colored objects.
    uncolored_bytes, _ = pack_3mf_bytes([(verts, tris, "Plain")])
    with zipfile.ZipFile(io.BytesIO(uncolored_bytes), "r") as zf:
        root_plain = ET.fromstring(zf.read("3D/3dmodel.model"))
        assert root_plain.find("./m:resources/m:basematerials", _NS) is None
        plain_obj = root_plain.find("./m:resources/m:object", _NS)
        assert plain_obj is not None and plain_obj.attrib["id"] == "1"
        assert "pid" not in plain_obj.attrib

    mixed_bytes, _ = pack_3mf_bytes(
        [(verts, tris, "Uncolored"), (verts, tris, "Colored", (0.0, 1.0, 0.0))]
    )
    with zipfile.ZipFile(io.BytesIO(mixed_bytes), "r") as zf:
        root_mix = ET.fromstring(zf.read("3D/3dmodel.model"))
        mix_objs = root_mix.findall("./m:resources/m:object", _NS)
        assert len(mix_objs) == 2
        assert "pid" not in mix_objs[0].attrib
        assert (mix_objs[1].attrib.get("pid"), mix_objs[1].attrib.get("pindex")) == ("1", "0")

    # XML-special characters and newlines in attributes escape and round-trip verbatim;
    # metadata key order is deterministic.
    b1, _ = pack_3mf_bytes(
        [(verts, tris, 'Clip <M3> & "1/4"\nLine2')],
        metadata={"ZKey": "1", "AKey": "2"},
    )
    b2, _ = pack_3mf_bytes(
        [(verts, tris, 'Clip <M3> & "1/4"\nLine2')],
        metadata={"AKey": "2", "ZKey": "1"},
    )
    assert b1 == b2
    info = inspect_3mf(b1)
    assert info["objects"][0]["name"] == 'Clip <M3> & "1/4"\nLine2'

    with pytest.raises(ValueError, match="degenerate"):
        pack_3mf_bytes([([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)], [(0, 1, 2)], "Flat")])


def test_solid_export_3mf_and_step_intent_roundtrip_with_occt(tmp_path):
    """End-to-end B-Rep test: OCCT Solid -> 3MF (manifold) & STEP (re-importable via OCCT)."""
    pytest.importorskip("build123d")
    from vibe_cading.geometry import import_step
    from vibe_cading.mechanical.enclosures.cable_clip import CableClip

    clip = CableClip(profile="fdm_standard")
    solid = clip.solid
    orig_vol = solid.volume
    orig_bb = solid.bounding_box()

    intent = ManufacturingIntent(
        part=PartIdentity(
            name="cable_clip",
            title="Cable Clip",
            summary="Snap-in C-saddle clip; contains */ edge-case text",
        ),
        tolerances=ToleranceContract(baked_in=True, profile_name="fdm_standard"),
    )

    # 1. STEP with fenced intent comment MUST re-import cleanly in OCCT with identical volume.
    step_path = tmp_path / "clip.step"
    solid.export_step(step_path, intent=intent)
    assert extract_intent_from_step_file(step_path) == intent
    reimported = import_step(step_path)
    assert reimported.volume == pytest.approx(orig_vol, rel=1e-4)

    # 2. 3MF with embedded intent + embedded STEP MUST be valid, watertight manifold,
    # Z-up mm, and match B-Rep bbox.
    threemf_path = tmp_path / "clip.3mf"
    solid.export_3mf(
        threemf_path,
        name="CableClip",
        intent=intent,
        embed_step=True,
    )
    with zipfile.ZipFile(threemf_path, "r") as zf:
        _assert_watertight_manifold(zf.read("3D/3dmodel.model"))
    info = inspect_3mf(threemf_path)
    assert info["unit"] == "millimeter"
    assert info["has_intent"] is True
    assert info["has_source_step"] is True
    assert len(info["objects"]) == 1
    obj_bb = info["objects"][0]["bbox_mm"]
    assert obj_bb["min"][0] == pytest.approx(orig_bb.xmin, abs=0.05)
    assert obj_bb["min"][1] == pytest.approx(orig_bb.ymin, abs=0.05)
    assert obj_bb["min"][2] == pytest.approx(orig_bb.zmin, abs=0.05)
    assert obj_bb["max"][0] == pytest.approx(orig_bb.xmax, abs=0.05)
    assert obj_bb["max"][1] == pytest.approx(orig_bb.ymax, abs=0.05)
    assert obj_bb["max"][2] == pytest.approx(orig_bb.zmax, abs=0.05)
    assert read_3mf_intent(threemf_path) == intent

    # Re-import the embedded Metadata/source.step through OCCT and verify volume + intent!
    step_bytes = read_3mf_source_step(threemf_path)
    assert step_bytes is not None
    extracted_step = tmp_path / "from_3mf.step"
    extracted_step.write_bytes(step_bytes)
    assert extract_intent_from_step_file(extracted_step) == intent
    assert import_step(extracted_step).volume == pytest.approx(orig_vol, rel=1e-4)


    # 3. Invalid intent must fail BEFORE writing any partial STEP or 3MF file to disk.
    from vibe_cading.design import IntentValidationError

    bad_step_path = tmp_path / "should_not_exist.step"
    with pytest.raises(IntentValidationError):
        solid.export_step(bad_step_path, intent={"schema_version": "9.9"})
    assert not bad_step_path.exists()

    bad_3mf_path = tmp_path / "should_not_exist.3mf"
    with pytest.raises(IntentValidationError):
        solid.export_3mf(bad_3mf_path, intent={"schema_version": "9.9"})
    assert not bad_3mf_path.exists()


def test_pack_3mf_group_components_assembly_and_inspect():
    """group_components=True wraps multi-body parts in a single 3MF Core <components> assembly."""
    verts, tris = _split_face_box_mesh()
    shifted_verts = [(x, y, z + 10.0) for x, y, z in verts]

    asm_bytes, asm_meta = pack_3mf_bytes(
        [
            (verts, tris, "BaseBody", (0.2, 0.4, 0.8)),
            (shifted_verts, tris, "UpperBody", (0.8, 0.2, 0.2)),
        ],
        group_components=True,
        assembly_name="StackedAssembly",
    )
    assert asm_meta["is_assembly"] is True
    with zipfile.ZipFile(io.BytesIO(asm_bytes), "r") as zf:
        model_xml = zf.read("3D/3dmodel.model")
    _assert_watertight_manifold(model_xml)
    root = ET.fromstring(model_xml)
    build_items = root.findall("./m:build/m:item", _NS)
    assert len(build_items) == 1

    info = inspect_3mf(asm_bytes)
    assert info["is_assembly"] is True
    assert len(info["assemblies"]) == 1
    asm = info["assemblies"][0]
    assert asm["name"] == "StackedAssembly"
    assert asm["id"] == build_items[0].attrib["objectid"]
    assert [o["name"] for o in info["objects"]] == ["BaseBody", "UpperBody"]
    assert asm["component_ids"] == [o["id"] for o in info["objects"]]
    assert info["objects"][1]["bbox_mm"]["min"][2] == pytest.approx(10.0)
    assert info["objects"][1]["bbox_mm"]["max"][2] == pytest.approx(16.0)

    # Single-part archive stays flat even when group_components=True.
    single_bytes, single_meta = pack_3mf_bytes([(verts, tris, "Solo")], group_components=True)
    assert single_meta["is_assembly"] is False
    assert inspect_3mf(single_bytes)["is_assembly"] is False
    assert inspect_3mf(single_bytes)["assemblies"] == []


def test_multi_solid_compound_3mf_components_and_source_sha256(tmp_path):
    """Multi-solid OCCT compounds split into named <object> meshes grouped under <components>."""
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from vibe_cading.geometry import Solid

    box_a = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 10.0, 8.0, 4.0).Shape())
    box_b = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 10.0), 6.0, 6.0, 5.0).Shape())
    comp = Solid.compound([box_a, box_b])
    assert comp.solid_count == 2
    bb = comp.bounding_box()

    intent = ManufacturingIntent(
        part=PartIdentity(
            name="dual_mount",
            title="Dual Mount",
            bodies=(
                BodySpec(id="plate", name="esc_plate", role="structural"),
                BodySpec(id="bumper", name="tpu_bumper", role="flexible"),
            ),
        ),
        geometry_ref=GeometryRef(
            bbox_min_mm=(bb.xmin, bb.ymin, bb.zmin),
            bbox_max_mm=(bb.xmax, bb.ymax, bb.zmax),
            body_count=2,
            source_format="3mf",
        ),
        tolerances=ToleranceContract(baked_in=True, profile_name="petg"),
    )

    out_named = tmp_path / "dual_named.3mf"
    comp.export_3mf(out_named, name="DualMount", intent=intent, embed_step=True)
    with zipfile.ZipFile(out_named, "r") as zf:
        _assert_watertight_manifold(zf.read("3D/3dmodel.model"))
    info = inspect_3mf(out_named)
    assert info["is_assembly"] is True
    assert len(info["assemblies"]) == 1
    assert info["assemblies"][0]["name"] == "DualMount"
    assert [o["name"] for o in info["objects"]] == ["esc_plate", "tpu_bumper"]
    assert info["objects"][0]["bbox_mm"]["max"][2] == pytest.approx(4.0, abs=0.05)
    assert info["objects"][1]["bbox_mm"]["min"][2] == pytest.approx(10.0, abs=0.05)
    assert info["objects"][1]["bbox_mm"]["max"][2] == pytest.approx(15.0, abs=0.05)

    # 3MF intent carries SHA-256 of embedded Metadata/source.step; STEP's own intent leaves it null.
    step_bytes = read_3mf_source_step(out_named)
    assert step_bytes is not None
    expected_sha = hashlib.sha256(step_bytes).hexdigest()
    loaded_3mf_intent = read_3mf_intent(out_named)
    assert loaded_3mf_intent is not None
    assert loaded_3mf_intent.geometry_ref is not None
    assert loaded_3mf_intent.geometry_ref.source_sha256 == expected_sha

    extracted_step = tmp_path / "dual_from_3mf.step"
    extracted_step.write_bytes(step_bytes)
    step_intent = extract_intent_from_step_file(extracted_step)
    assert step_intent is not None
    assert step_intent.geometry_ref is not None
    assert step_intent.geometry_ref.source_sha256 is None

    # Without declared part.bodies, fallback body naming uses <name>_1, <name>_2.
    out_unnamed = tmp_path / "dual_unnamed.3mf"
    comp.export_3mf(out_unnamed, name="DualPart")
    info_unnamed = inspect_3mf(out_unnamed)
    assert info_unnamed["is_assembly"] is True
    assert [o["name"] for o in info_unnamed["objects"]] == ["DualPart_1", "DualPart_2"]

    # Direct caller supplying source_step_bytes overwrites any stale source_sha256.
    stale_intent = ManufacturingIntent(
        part=intent.part,
        geometry_ref=GeometryRef(
            bbox_min_mm=(bb.xmin, bb.ymin, bb.zmin),
            bbox_max_mm=(bb.xmax, bb.ymax, bb.zmax),
            body_count=2,
            source_format="3mf",
            source_sha256="0" * 64,
        ),
        tolerances=intent.tolerances,
    )
    out_stale = tmp_path / "dual_stale.3mf"
    comp.export_3mf(
        out_stale,
        name="DualMount",
        intent=stale_intent,
        source_step_bytes=step_bytes,
    )
    refreshed_intent = read_3mf_intent(out_stale)
    assert refreshed_intent is not None and refreshed_intent.geometry_ref is not None
    assert refreshed_intent.geometry_ref.source_sha256 == expected_sha


def test_tessellate_solid_parts_mismatch_warnings_empty_subsolid_and_body_colors():
    """tessellate_solid_parts warns on part.bodies mismatch / empty sub-solids and applies body_colors."""
    pytest.importorskip("OCP")
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    from vibe_cading.geometry import Solid
    from vibe_cading.geometry.io import tessellate_solid_parts

    box_a = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 10.0, 8.0, 4.0).Shape())
    box_b = Solid(BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 10.0), 6.0, 6.0, 5.0).Shape())
    comp = Solid.compound([box_a, box_b])

    # 1. Multi-solid compound with mismatched declared body_names warns and falls back.
    with pytest.warns(UserWarning, match="Declared part.bodies count"):
        parts_mis = tessellate_solid_parts(
            comp,
            name="Dual",
            body_names=("a", "b", "c"),
            body_colors=[(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
        )
    assert [p[2] for p in parts_mis] == ["Dual_1", "Dual_2"]
    assert [p[3] for p in parts_mis] == [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]

    # 2. Single-solid shape with >1 declared body_names warns (catches accidental fusion).
    with pytest.warns(UserWarning, match="Declared part.bodies count"):
        parts_fused = tessellate_solid_parts(
            box_a,
            name="FusedPart",
            body_names=("plate", "bumper"),
        )
    assert len(parts_fused) == 1
    assert parts_fused[0][2] == "FusedPart"

    # 3. Skipping an empty sub-solid mid-loop emits a UserWarning.
    verts, tris = _split_face_box_mesh()

    class _StubSub:
        def __init__(self, empty: bool):
            self._empty = empty

        def tessellate(self, **_kw):
            return ([], []) if self._empty else (verts, tris)

        def bounding_box(self):
            return BBox(0, 0, 0, 2, 4, 6)

    class _StubCompound:
        solid_count = 2

        def solids(self):
            return (_StubSub(False), _StubSub(True))

    with pytest.warns(UserWarning, match="Skipped 1 empty sub-solid"):
        parts_skip = tessellate_solid_parts(_StubCompound(), name="Partial")  # type: ignore[arg-type]
    assert len(parts_skip) == 1
    assert parts_skip[0][2] == "Partial_1"


def test_threemf_module_imports_zero_cad_kernels():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_REPO_ROOT)
    code = (
        "import sys; "
        "import vibe_cading.geometry.threemf; "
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
