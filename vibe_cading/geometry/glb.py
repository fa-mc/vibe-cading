# SPDX-License-Identifier: Apache-2.0

"""Pure-stdlib binary glTF 2.0 (``.glb``) packer (zero CAD kernel / zero OCP).

Converts right-handed CAD Z-up ``(x, y, z)`` triangle meshes into right-handed
glTF 2.0 Y-up ``(x, z, -y)`` flat-shaded PBR binaries. Because
``det([[1,0,0],[0,0,1],[0,-1,0]]) = +1``, outward triangle winding is preserved.

Shared by ``vibe_cading/tools/render_3d.py``, ``vibe_cading/tools/design_build.py``,
and downstream zero-OCP workers without pulling ``OCP``, ``cadquery``,
``build123d``, ``trimesh``, or ``model_loader``.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Mapping, Sequence
from typing import Any

from vibe_cading.geometry.bbox import BBox

_GLTF_MAGIC = 0x46546C67  # b"glTF"
_GLTF_VERSION = 2
_CHUNK_JSON = 0x4E4F534A  # b"JSON"
_CHUNK_BIN = 0x004E4942   # b"BIN\0"
_ARRAY_BUFFER = 34962
_FLOAT = 5126


def _pad4(data: bytes, pad_byte: bytes) -> bytes:
    rem = len(data) % 4
    if rem == 0:
        return data
    return data + pad_byte * (4 - rem)


def _pack_flat_yup_mesh(
    vertices: Sequence[tuple[float, float, float]],
    triangles: Sequence[tuple[int, int, int]],
) -> tuple[bytes, bytes, list[float], list[float], list[float], list[float], int]:
    """Pack Z-up CAD mesh into flat-shaded Y-up float32 POSITION & NORMAL buffers."""
    if not vertices or not triangles:
        raise ValueError("Mesh has no vertices or triangles")

    pos_floats: list[float] = []
    nrm_floats: list[float] = []
    min_yup = [math.inf, math.inf, math.inf]
    max_yup = [-math.inf, -math.inf, -math.inf]
    min_cad = [math.inf, math.inf, math.inf]
    max_cad = [-math.inf, -math.inf, -math.inf]
    kept_tris = 0

    for i0, i1, i2 in triangles:
        x0, y0, z0 = vertices[i0]
        x1, y1, z1 = vertices[i1]
        x2, y2, z2 = vertices[i2]
        fx0, fy0, fz0 = float(x0), float(y0), float(z0)
        fx1, fy1, fz1 = float(x1), float(y1), float(z1)
        fx2, fy2, fz2 = float(x2), float(y2), float(z2)
        if not all(
            math.isfinite(c)
            for c in (fx0, fy0, fz0, fx1, fy1, fz1, fx2, fy2, fz2)
        ):
            raise ValueError("Mesh contains non-finite vertex coordinate(s)")

        # Transform CAD Z-up (x, y, z) -> glTF Y-up (x, z, -y).
        p0 = (fx0, fz0, -fy0)
        p1 = (fx1, fz1, -fy1)
        p2 = (fx2, fz2, -fy2)

        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
        if not math.isfinite(nlen) or nlen <= 1e-12:
            continue
        nx /= nlen
        ny /= nlen
        nz /= nlen

        for cx, cy, cz in ((fx0, fy0, fz0), (fx1, fy1, fz1), (fx2, fy2, fz2)):
            if cx < min_cad[0]:
                min_cad[0] = cx
            if cy < min_cad[1]:
                min_cad[1] = cy
            if cz < min_cad[2]:
                min_cad[2] = cz
            if cx > max_cad[0]:
                max_cad[0] = cx
            if cy > max_cad[1]:
                max_cad[1] = cy
            if cz > max_cad[2]:
                max_cad[2] = cz

        for px, py, pz in (p0, p1, p2):
            pos_floats.extend((px, py, pz))
            nrm_floats.extend((nx, ny, nz))
            if px < min_yup[0]:
                min_yup[0] = px
            if py < min_yup[1]:
                min_yup[1] = py
            if pz < min_yup[2]:
                min_yup[2] = pz
            if px > max_yup[0]:
                max_yup[0] = px
            if py > max_yup[1]:
                max_yup[1] = py
            if pz > max_yup[2]:
                max_yup[2] = pz
        kept_tris += 1

    if kept_tris == 0:
        raise ValueError("Mesh contained only degenerate triangles")

    pos_bytes = struct.pack(f"<{len(pos_floats)}f", *pos_floats)
    nrm_bytes = struct.pack(f"<{len(nrm_floats)}f", *nrm_floats)
    # Accessor bounds describe the serialized float32 coordinates, not rounded CAD doubles.
    min_yup = list(struct.unpack("<3f", struct.pack("<3f", *min_yup)))
    max_yup = list(struct.unpack("<3f", struct.pack("<3f", *max_yup)))
    return pos_bytes, nrm_bytes, min_yup, max_yup, min_cad, max_cad, kept_tris


def _extract_bbox_extents(
    cad_bbox: BBox | Sequence[float] | None,
    fallback_min: list[float],
    fallback_max: list[float],
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    if cad_bbox is None:
        return (
            (fallback_min[0], fallback_min[1], fallback_min[2]),
            (fallback_max[0], fallback_max[1], fallback_max[2]),
        )
    if isinstance(cad_bbox, BBox):
        vals = (
            float(cad_bbox.xmin),
            float(cad_bbox.ymin),
            float(cad_bbox.zmin),
            float(cad_bbox.xmax),
            float(cad_bbox.ymax),
            float(cad_bbox.zmax),
        )
        if not all(math.isfinite(v) for v in vals):
            raise ValueError("cad_bbox contains non-finite coordinate(s)")
        return (vals[0], vals[1], vals[2]), (vals[3], vals[4], vals[5])
    if (
        isinstance(cad_bbox, Sequence)
        and not isinstance(cad_bbox, (str, bytes, bytearray))
        and len(cad_bbox) == 6
    ):
        vals = tuple(float(v) for v in cad_bbox)
        if not all(math.isfinite(v) for v in vals):
            raise ValueError("cad_bbox contains non-finite coordinate(s)")
        return (vals[0], vals[1], vals[2]), (vals[3], vals[4], vals[5])
    raise TypeError(
        "cad_bbox must be a BBox, 6-tuple (xmin, ymin, zmin, xmax, ymax, zmax), or None"
    )


def pack_glb_bytes(
    parts: Sequence[
        tuple[
            Sequence[tuple[float, float, float]],
            Sequence[tuple[int, int, int]],
            str,
            tuple[float, float, float],
            BBox | Sequence[float] | None,
        ]
    ],
    *,
    generator: str = "vibe-cading glb",
    part_extras: Sequence[Mapping[str, Any] | None] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Pack pre-tessellated CAD Z-up mesh parts into a binary glTF 2.0 payload.

    Each element of *parts* is ``(vertices, triangles, name, rgb, cad_bbox)``
    where *rgb* is a pre-resolved ``(r, g, b)`` float tuple in ``[0.0, 1.0]``
    and *cad_bbox* is a :class:`BBox`, a 6-tuple
    ``(xmin, ymin, zmin, xmax, ymax, zmax)``, or ``None`` (computed from kept
    vertices).

    Optional *part_extras* aligns 1-to-1 with *parts*; any non-empty mapping
    is attached to ``nodes[idx]["extras"]`` in the glTF JSON document and to
    ``metadata["parts"][idx]["extras"]`` (omitted when ``None`` or empty so
    existing GLB payloads remain byte-identical).

    Returns ``(glb_bytes, metadata)`` where *metadata* carries CAD Z-up bounds,
    total kept triangle count, and per-part names/colors.
    """
    if not parts:
        raise ValueError("pack_glb_bytes requires at least one part")
    if part_extras is not None and len(part_extras) != len(parts):
        raise ValueError(
            f"part_extras length ({len(part_extras)}) must match parts length ({len(parts)})"
        )

    bin_chunks: list[bytes] = []
    bin_offset = 0
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    meshes: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    parts_meta: list[dict[str, Any]] = []

    cad_min = [math.inf, math.inf, math.inf]
    cad_max = [-math.inf, -math.inf, -math.inf]
    total_tris = 0

    for idx, (vertices, triangles, name, rgb, cad_bbox) in enumerate(parts):
        (
            pos_bytes,
            nrm_bytes,
            min_yup,
            max_yup,
            mesh_min_cad,
            mesh_max_cad,
            tri_count,
        ) = _pack_flat_yup_mesh(vertices, triangles)
        vertex_count = tri_count * 3
        total_tris += tri_count

        bmin, bmax = _extract_bbox_extents(cad_bbox, mesh_min_cad, mesh_max_cad)
        for axis in range(3):
            if bmin[axis] < cad_min[axis]:
                cad_min[axis] = bmin[axis]
            if bmax[axis] > cad_max[axis]:
                cad_max[axis] = bmax[axis]

        pos_bv = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": bin_offset,
                "byteLength": len(pos_bytes),
                "target": _ARRAY_BUFFER,
            }
        )
        bin_chunks.append(pos_bytes)
        bin_offset += len(pos_bytes)

        pos_acc = len(accessors)
        accessors.append(
            {
                "bufferView": pos_bv,
                "componentType": _FLOAT,
                "count": vertex_count,
                "type": "VEC3",
                "min": min_yup,
                "max": max_yup,
            }
        )

        nrm_bv = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": bin_offset,
                "byteLength": len(nrm_bytes),
                "target": _ARRAY_BUFFER,
            }
        )
        bin_chunks.append(nrm_bytes)
        bin_offset += len(nrm_bytes)

        nrm_acc = len(accessors)
        accessors.append(
            {
                "bufferView": nrm_bv,
                "componentType": _FLOAT,
                "count": vertex_count,
                "type": "VEC3",
            }
        )

        if (
            not isinstance(rgb, Sequence)
            or isinstance(rgb, (str, bytes, bytearray))
            or len(rgb) != 3
        ):
            raise ValueError("Part RGB color must be a 3-element sequence of floats in [0.0, 1.0]")
        r, g, b = (float(rgb[0]), float(rgb[1]), float(rgb[2]))
        if not (math.isfinite(r) and math.isfinite(g) and math.isfinite(b)):
            raise ValueError("Part RGB color contains non-finite component(s)")
        if not (0.0 <= r <= 1.0 and 0.0 <= g <= 1.0 and 0.0 <= b <= 1.0):
            raise ValueError(
                f"Part RGB color components must lie in [0.0, 1.0], got {(r, g, b)!r}"
            )
        mat_idx = len(materials)
        materials.append(
            {
                "name": str(name),
                "pbrMetallicRoughness": {
                    "baseColorFactor": [round(r, 4), round(g, 4), round(b, 4), 1.0],
                    "metallicFactor": 0.08,
                    "roughnessFactor": 0.55,
                },
                "doubleSided": True,
            }
        )

        mesh_idx = len(meshes)
        meshes.append(
            {
                "name": str(name),
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": pos_acc,
                            "NORMAL": nrm_acc,
                        },
                        "material": mat_idx,
                    }
                ],
            }
        )
        node_entry: dict[str, Any] = {"name": str(name), "mesh": mesh_idx}
        part_meta_entry: dict[str, Any] = {
            "index": idx,
            "name": str(name),
            "hex": (
                f"#{int(round(r * 255)):02x}"
                f"{int(round(g * 255)):02x}"
                f"{int(round(b * 255)):02x}"
            ),
            "triangles": tri_count,
        }
        if part_extras is not None and part_extras[idx] is not None:
            raw_extra = part_extras[idx]
            if not isinstance(raw_extra, Mapping):
                raise TypeError(
                    f"part_extras[{idx}] must be a mapping or None, "
                    f"got {type(raw_extra).__name__}"
                )
            extra_dict = dict(raw_extra)
            if extra_dict:
                node_entry["extras"] = extra_dict
                part_meta_entry["extras"] = extra_dict
        nodes.append(node_entry)
        parts_meta.append(part_meta_entry)

    bin_blob = _pad4(b"".join(bin_chunks), b"\x00")
    gltf_doc: dict[str, Any] = {
        "asset": {
            "version": "2.0",
            "generator": generator,
        },
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "bufferViews": buffer_views,
        "accessors": accessors,
        "buffers": [{"byteLength": len(bin_blob)}],
    }

    json_blob = _pad4(
        json.dumps(gltf_doc, separators=(",", ":"), allow_nan=False).encode("utf-8"),
        b" ",
    )
    total_len = 12 + 8 + len(json_blob) + 8 + len(bin_blob)
    header = struct.pack("<III", _GLTF_MAGIC, _GLTF_VERSION, total_len)
    json_chunk = struct.pack("<II", len(json_blob), _CHUNK_JSON) + json_blob
    bin_chunk = struct.pack("<II", len(bin_blob), _CHUNK_BIN) + bin_blob

    metadata: dict[str, Any] = {
        "bbox_min": [round(v, 3) for v in cad_min],
        "bbox_max": [round(v, 3) for v in cad_max],
        "bbox_size": [round(cad_max[i] - cad_min[i], 3) for i in range(3)],
        "triangles": total_tris,
        "parts": parts_meta,
    }
    return header + json_chunk + bin_chunk, metadata
