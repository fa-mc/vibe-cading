# SPDX-License-Identifier: Apache-2.0

"""Unit tests for pure-stdlib :mod:`vibe_cading.geometry.glb`."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from vibe_cading.geometry.bbox import BBox
from vibe_cading.geometry.glb import pack_glb_bytes

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _unit_box_mesh() -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    # 2x4x6 mm box in CAD Z-up: X in [0, 2], Y in [0, 4], Z in [0, 6].
    verts = [
        (0.0, 0.0, 0.0),
        (2.0, 0.0, 0.0),
        (2.0, 4.0, 0.0),
        (0.0, 4.0, 0.0),
        (0.0, 0.0, 6.0),
        (2.0, 0.0, 6.0),
        (2.0, 4.0, 6.0),
        (0.0, 4.0, 6.0),
    ]
    tris = [
        (0, 2, 1), (0, 3, 2),  # bottom -Z
        (4, 5, 6), (4, 6, 7),  # top +Z
        (0, 1, 5), (0, 5, 4),  # front -Y
        (2, 3, 7), (2, 7, 6),  # back +Y
        (1, 2, 6), (1, 6, 5),  # right +X
        (3, 0, 4), (3, 4, 7),  # left -X
    ]
    return verts, tris


def _parse_glb(glb: bytes) -> tuple[dict, bytes]:
    magic, version, total_len = struct.unpack_from("<III", glb, 0)
    assert magic == 0x46546C67
    assert version == 2
    assert total_len == len(glb)

    json_len, json_type = struct.unpack_from("<II", glb, 12)
    assert json_type == 0x4E4F534A
    json_chunk = glb[20 : 20 + json_len]
    gltf = json.loads(json_chunk.decode("utf-8").rstrip(" "))

    bin_offset = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", glb, bin_offset)
    assert bin_type == 0x004E4942
    bin_chunk = glb[bin_offset + 8 : bin_offset + 8 + bin_len]
    return gltf, bin_chunk


def test_pack_glb_bytes_bbox_variants_yup_transform_and_degenerate_skip():
    verts, tris = _unit_box_mesh()
    # Append a degenerate zero-area triangle that must be skipped.
    tris_with_degen = [*tris, (0, 0, 1)]
    rgb = (0.25, 0.5, 0.75)

    bbox_obj = BBox(0.0, 0.0, 0.0, 2.0, 4.0, 6.0)
    glb_obj, meta_obj = pack_glb_bytes([(verts, tris_with_degen, "Box", rgb, bbox_obj)])
    glb_tup, meta_tup = pack_glb_bytes([(verts, tris_with_degen, "Box", rgb, (0.0, 0.0, 0.0, 2.0, 4.0, 6.0))])
    glb_none, meta_none = pack_glb_bytes([(verts, tris_with_degen, "Box", rgb, None)])

    # All three cad_bbox forms produce identical GLB bytes and identical metadata.
    assert glb_obj == glb_tup == glb_none
    assert meta_obj == meta_tup == meta_none

    # Degenerate triangle skipped: 12 kept triangles.
    assert meta_obj["triangles"] == 12
    assert meta_obj["parts"][0]["triangles"] == 12
    assert meta_obj["bbox_min"] == [0.0, 0.0, 0.0]
    assert meta_obj["bbox_max"] == [2.0, 4.0, 6.0]
    assert meta_obj["bbox_size"] == [2.0, 4.0, 6.0]

    # Verify Y-up coordinate transform (x, y, z) -> (x, z, -y) in POSITION accessor.
    gltf, _bin = _parse_glb(glb_obj)
    pos_accessor = gltf["accessors"][0]
    assert pos_accessor["count"] == 12 * 3
    assert pos_accessor["min"] == [0.0, 0.0, -4.0]
    assert pos_accessor["max"] == [2.0, 6.0, 0.0]


def test_pack_glb_bytes_rejects_empty_degenerate_or_non_finite():
    with pytest.raises(ValueError):
        pack_glb_bytes([])
    with pytest.raises(ValueError):
        pack_glb_bytes([([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)], [(0, 0, 1)], "Deg", (1.0, 0.0, 0.0), None)])
    with pytest.raises(ValueError, match="non-finite"):
        pack_glb_bytes(
            [([(float("nan"), 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)], [(0, 1, 2)], "NaN", (1.0, 0.0, 0.0), None)]
        )
    with pytest.raises(ValueError, match="non-finite"):
        pack_glb_bytes(
            [([(float("inf"), 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)], [(0, 1, 2)], "Inf", (1.0, 0.0, 0.0), None)]
        )
    tri_verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
    with pytest.raises(ValueError, match="non-finite"):
        pack_glb_bytes([(tri_verts, [(0, 1, 2)], "BadBBox", (1.0, 0.0, 0.0), (float("nan"), 0.0, 0.0, 1.0, 1.0, 1.0))])
    with pytest.raises(TypeError, match="cad_bbox"):
        pack_glb_bytes([(tri_verts, [(0, 1, 2)], "StrBBox", (1.0, 0.0, 0.0), "123456")])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="non-finite"):
        pack_glb_bytes([(tri_verts, [(0, 1, 2)], "BadRGB", (float("nan"), 0.5, 0.5), None)])
    with pytest.raises(ValueError, match=r"\[0\.0, 1\.0\]"):
        pack_glb_bytes([(tri_verts, [(0, 1, 2)], "OutOfRangeRGB", (2.0, -0.5, 0.5), None)])


@pytest.mark.parametrize("scale, offset", [
    (1.0, (0.0000001, -0.0000002, 0.0000003)),
    (1.23456789, (-0.87654321, 0.33333333, -1.23456789)),
    (1.0, (-1e-46, 1e-40, 1e-46)),
    (1.0, (0.0, 0.0, 0.0)),
])
def test_position_accessor_bounds_match_serialized_float32_vertices(scale, offset):
    verts, tris = _unit_box_mesh()
    verts = [tuple(scale * v[axis] + offset[axis] for axis in range(3)) for v in verts]
    glb, meta = pack_glb_bytes([(verts, tris, "Bounds", (0.5, 0.5, 0.5), None)])
    gltf, binary = _parse_glb(glb)

    accessor = gltf["accessors"][gltf["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    view = gltf["bufferViews"][accessor["bufferView"]]
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    positions = list(struct.iter_unpack("<fff", binary[start : start + accessor["count"] * 12]))
    for bound, reducer in (("min", min), ("max", max)):
        # Compare parsed JSON floats directly (without re-packing to float32) so
        # raw float64 or 6-decimal rounded bounds fail just as glTF validators do.
        expected = tuple(reducer(p[axis] for p in positions) for axis in range(3))
        assert tuple(accessor[bound]) == expected

    # CAD-space summary metadata remains 3-decimal rounded CAD bounds.
    assert meta["bbox_min"] == [round(min(v[axis] for v in verts), 3) for axis in range(3)]
    assert meta["bbox_max"] == [round(max(v[axis] for v in verts), 3) for axis in range(3)]


def test_glb_module_imports_and_packs_with_zero_ocp_or_backends():
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{_REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(_REPO_ROOT)
    probe = (
        "import sys; "
        "from vibe_cading.geometry.glb import pack_glb_bytes; "
        "verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]; "
        "glb, meta = pack_glb_bytes([(verts, [(0, 1, 2)], 'Tri', (0.5, 0.5, 0.5), None)]); "
        "assert glb[:4] == b'glTF' and meta['parts'][0]['triangles'] == 1; "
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


def test_pack_glb_bytes_part_extras_and_omitted_byte_identity():
    verts, tris = _unit_box_mesh()
    part_a = (verts, tris, "Base", (0.25, 0.41, 0.88), None)
    part_b = (verts, tris, "Cap", (1.0, 0.84, 0.0), None)

    # Omitting part_extras, passing [None, None], or passing [{}, None] must be byte-identical.
    glb_base, meta_base = pack_glb_bytes([part_a, part_b])
    glb_nones, meta_nones = pack_glb_bytes([part_a, part_b], part_extras=[None, None])
    glb_empty, meta_empty = pack_glb_bytes([part_a, part_b], part_extras=[{}, None])
    assert glb_base == glb_nones == glb_empty
    assert meta_base == meta_nones == meta_empty
    gltf_base, _ = _parse_glb(glb_base)
    assert all("extras" not in n for n in gltf_base["nodes"])
    assert all("extras" not in p for p in meta_base["parts"])

    # Populated extras attach to glTF node["extras"] and metadata["parts"][i]["extras"].
    extras = [
        {"vibe_cading": {"explosion_vector": [0.0, 0.0, 0.0], "material_role": "structural"}},
        {"vibe_cading": {"explosion_vector": [0.0, 1.0, 0.0], "material_hint": "TPU"}},
    ]
    glb_ext, meta_ext = pack_glb_bytes([part_a, part_b], part_extras=extras)
    gltf_ext, _ = _parse_glb(glb_ext)
    assert gltf_ext["nodes"][0]["extras"] == extras[0]
    assert gltf_ext["nodes"][1]["extras"] == extras[1]
    assert meta_ext["parts"][0]["extras"] == extras[0]
    assert meta_ext["parts"][1]["extras"] == extras[1]

    # Validation errors
    with pytest.raises(ValueError, match="part_extras length"):
        pack_glb_bytes([part_a, part_b], part_extras=[extras[0]])
    with pytest.raises(TypeError, match="mapping or None"):
        pack_glb_bytes([part_a], part_extras=["not_a_mapping"])  # type: ignore[list-item]
