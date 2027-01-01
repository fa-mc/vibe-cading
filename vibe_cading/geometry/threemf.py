# SPDX-License-Identifier: Apache-2.0

"""Pure-stdlib 3MF Core (``.3mf``) packer and reader (zero CAD kernel / zero OCP).

Writes right-handed Z-up millimetre 3MF archives (``unit="millimeter"`` —
identical to ``cad_z_up_mm`` with zero axis conversion), welding shared
B-Rep face-seam vertices into manifold indexed meshes and optionally embedding:

* ``Metadata/manufacturing_intent.json`` — :class:`~vibe_cading.design.intent.ManufacturingIntent`
* ``Metadata/source.step`` — optional exact B-Rep STEP companion

Mirrors :mod:`vibe_cading.geometry.glb`: strictly zero ``OCP``, ``cadquery``,
``build123d``, ``trimesh``, or ``manifold3d`` imports so lightweight hosts and
intelligent slicers can use it directly.
"""

from __future__ import annotations

import io
import math
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from vibe_cading.design.intent import (
    ManufacturingIntent,
    THREEMF_INTENT_PATH,
    THREEMF_SOURCE_STEP_PATH,
    coerce_intent,
    extract_intent_from_3mf,
)
from vibe_cading.geometry.bbox import BBox

_NS_CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
_NS_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
_NS_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
_REL_TYPE_3DMODEL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"

_FIXED_ZIP_TIME: tuple[int, int, int, int, int, int] = (1980, 1, 1, 0, 0, 0)
_WELD_QUANT_DP: int = 6


def _xml_escape(text: str, *, for_attr: bool = False) -> str:
    for ch in text:
        code = ord(ch)
        if (code < 0x20 and ch not in ("\t", "\n", "\r")) or code == 0x7F or (
            0xD800 <= code <= 0xDFFF
        ) or code in (0xFFFE, 0xFFFF):
            raise ValueError(
                f"XML 1.0 forbids control/non-character U+{code:04X} in {text!r}"
            )
    escaped = (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )
    if for_attr:
        escaped = (
            escaped.replace("\t", "&#9;")
            .replace("\n", "&#10;")
            .replace("\r", "&#13;")
        )
    return escaped


def _fmt_coord(val: float) -> str:
    # Normalize -0.0 to 0.0 and strip trailing fractional zeroes.
    rounded = round(float(val), _WELD_QUANT_DP)
    if rounded == 0.0:
        return "0"
    formatted = f"{rounded:.{_WELD_QUANT_DP}f}".rstrip("0").rstrip(".")
    return "0" if formatted in ("", "-0") else formatted


def _rgb_to_hex_rgba(rgb: Sequence[float]) -> str:
    if len(rgb) != 3:
        raise ValueError(f"Expected 3-element RGB tuple, got {rgb!r}")
    channels: list[int] = []
    for c in rgb:
        if isinstance(c, bool):
            raise ValueError(f"RGB channel must be a float, not bool ({c!r})")
        fc = float(c)
        if not math.isfinite(fc):
            raise ValueError(f"RGB color contains non-finite value {c!r}")
        clamped = max(0.0, min(1.0, fc))
        channels.append(int(round(clamped * 255.0)))
    return f"#{channels[0]:02X}{channels[1]:02X}{channels[2]:02X}FF"


def _unpack_part_entry(
    entry: Sequence[Any],
    index: int,
) -> tuple[
    Sequence[tuple[float, float, float]],
    Sequence[tuple[int, int, int]],
    str,
    tuple[float, float, float] | None,
    BBox | Sequence[float] | None,
]:
    if len(entry) == 3:
        verts, tris, name = entry
        rgb = None
        cad_bbox = None
    elif len(entry) == 4:
        verts, tris, name, rgb = entry
        cad_bbox = None
    elif len(entry) == 5:
        verts, tris, name, rgb, cad_bbox = entry
    else:
        raise ValueError(
            f"parts[{index}] must be a 3-, 4-, or 5-tuple "
            f"(vertices, triangles, name[, rgb[, cad_bbox]]), got length {len(entry)}"
        )

    if rgb is not None:
        if (
            not isinstance(rgb, (tuple, list))
            or len(rgb) != 3
            or any(isinstance(c, bool) for c in rgb)
        ):
            raise ValueError(
                f"parts[{index}] rgb must be a 3-element float sequence or None, got {rgb!r}"
            )
        rgb_tuple: tuple[float, float, float] | None = (
            float(rgb[0]),
            float(rgb[1]),
            float(rgb[2]),
        )
    else:
        rgb_tuple = None

    part_name = str(name) if name else f"part_{index + 1}"
    return verts, tris, part_name, rgb_tuple, cad_bbox


def _weld_and_filter_mesh(
    vertices: Sequence[tuple[float, float, float]],
    triangles: Sequence[tuple[int, int, int]],
) -> tuple[
    list[tuple[float, float, float]],
    list[tuple[int, int, int]],
    list[float],
    list[float],
]:
    """Weld shared seam vertices at 1e-6 mm and drop degenerate triangles."""
    if not vertices or not triangles:
        raise ValueError("Mesh has no vertices or triangles")

    n_verts = len(vertices)
    for v in vertices:
        if (
            len(v) != 3
            or any(isinstance(c, bool) for c in v)
            or not all(math.isfinite(float(c)) for c in v)
        ):
            raise ValueError("Mesh contains invalid or non-finite vertex coordinate(s)")
    welded_index: dict[tuple[float, float, float], int] = {}
    out_verts: list[tuple[float, float, float]] = []
    out_tris: list[tuple[int, int, int]] = []
    min_pt = [math.inf, math.inf, math.inf]
    max_pt = [-math.inf, -math.inf, -math.inf]

    def _intern(raw_idx: int) -> tuple[int, tuple[float, float, float]]:
        x, y, z = vertices[raw_idx]
        qx = round(float(x), _WELD_QUANT_DP)
        qy = round(float(y), _WELD_QUANT_DP)
        qz = round(float(z), _WELD_QUANT_DP)
        key = (
            0.0 if qx == 0.0 else qx,
            0.0 if qy == 0.0 else qy,
            0.0 if qz == 0.0 else qz,
        )
        idx = welded_index.get(key)
        if idx is None:
            idx = len(out_verts)
            welded_index[key] = idx
            out_verts.append(key)
        return idx, key

    for i0, i1, i2 in triangles:
        # Validate indices and reject zero-area / collapsed triangles before interning.
        if (
            isinstance(i0, bool)
            or isinstance(i1, bool)
            or isinstance(i2, bool)
            or not (isinstance(i0, int) and isinstance(i1, int) and isinstance(i2, int))
        ):
            raise ValueError(
                f"Triangle indices must be integers (not bool), got ({i0!r}, {i1!r}, {i2!r})"
            )
        if (
            i0 < 0
            or i1 < 0
            or i2 < 0
            or i0 >= n_verts
            or i1 >= n_verts
            or i2 >= n_verts
        ):
            raise ValueError(
                f"Triangle indices ({i0}, {i1}, {i2}) out of range [0, {n_verts})"
            )
        p0 = vertices[i0]
        p1 = vertices[i1]
        p2 = vertices[i2]
        fx0, fy0, fz0 = float(p0[0]), float(p0[1]), float(p0[2])
        fx1, fy1, fz1 = float(p1[0]), float(p1[1]), float(p1[2])
        fx2, fy2, fz2 = float(p2[0]), float(p2[1]), float(p2[2])
        if not all(
            math.isfinite(c)
            for c in (fx0, fy0, fz0, fx1, fy1, fz1, fx2, fy2, fz2)
        ):
            raise ValueError("Mesh contains non-finite vertex coordinate(s)")

        ux, uy, uz = fx1 - fx0, fy1 - fy0, fz1 - fz0
        vx, vy, vz = fx2 - fx0, fy2 - fy0, fz2 - fz0
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
        if not math.isfinite(nlen) or nlen <= 1e-12:
            continue

        w0, k0 = _intern(i0)
        w1, k1 = _intern(i1)
        w2, k2 = _intern(i2)
        if w0 == w1 or w1 == w2 or w0 == w2:
            continue

        out_tris.append((w0, w1, w2))
        for cx, cy, cz in (k0, k1, k2):
            if cx < min_pt[0]:
                min_pt[0] = cx
            if cy < min_pt[1]:
                min_pt[1] = cy
            if cz < min_pt[2]:
                min_pt[2] = cz
            if cx > max_pt[0]:
                max_pt[0] = cx
            if cy > max_pt[1]:
                max_pt[1] = cy
            if cz > max_pt[2]:
                max_pt[2] = cz

    if not out_tris:
        raise ValueError("Mesh contained only degenerate triangles")

    return out_verts, out_tris, min_pt, max_pt


def _write_deterministic_zip_entry(
    zf: zipfile.ZipFile,
    arcname: str,
    data: bytes,
) -> None:
    info = zipfile.ZipInfo(filename=arcname, date_time=_FIXED_ZIP_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3  # Unix
    info.external_attr = 0o644 << 16
    zf.writestr(info, data)


def _build_content_types_xml(*, has_intent: bool, has_source_step: bool) -> bytes:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<Types xmlns="{_NS_TYPES}">',
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml" />',
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml" />',
    ]
    if has_intent:
        lines.append('  <Default Extension="json" ContentType="application/json" />')
    if has_source_step:
        lines.append('  <Default Extension="step" ContentType="application/step" />')
    lines.append("</Types>")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _build_rels_xml() -> bytes:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<Relationships xmlns="{_NS_RELS}">',
        f'  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="{_REL_TYPE_3DMODEL}" />',
        "</Relationships>",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def pack_3mf_bytes(
    parts: Sequence[Sequence[Any]],
    *,
    intent: ManufacturingIntent | Mapping[str, Any] | None = None,
    source_step_bytes: bytes | None = None,
    title: str | None = None,
    application: str = "vibe-cading",
    metadata: Mapping[str, str] | None = None,
    group_components: bool = False,
    assembly_name: str | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Pack one or more CAD Z-up mm triangle meshes into a deterministic ``.3mf`` archive.

    Parameters
    ----------
    parts:
        Non-empty sequence of ``(vertices, triangles, name)``,
        ``(vertices, triangles, name, rgb)``, or
        ``(vertices, triangles, name, rgb, cad_bbox)`` tuples (matching
        :func:`vibe_cading.geometry.glb.pack_glb_bytes` convenience).
    intent:
        Optional :class:`~vibe_cading.design.intent.ManufacturingIntent` (or
        raw mapping validated against v1.0) embedded at
        ``Metadata/manufacturing_intent.json``.
    source_step_bytes:
        Optional UTF-8/ASCII STEP file bytes embedded at ``Metadata/source.step``.
    title:
        Optional 3MF ``<metadata name="Title">`` string.
    application:
        3MF ``<metadata name="Application">`` string (default ``"vibe-cading"``).
    metadata:
        Optional additional 3MF ``<metadata name="...">`` key/value pairs.
    group_components:
        When ``True`` and ``len(parts) > 1``, group all mesh objects under a
        single 3MF Core ``<components>`` assembly parent referenced by one
        ``<build><item>`` so slicers keep sub-bodies rigidly locked in their
        assembled coordinates during bed-drop and auto-arrange while still
        exposing every child ``<object>`` for per-body material/extruder rules.
    assembly_name:
        Optional name for the parent ``<components>`` object when
        *group_components* is active (defaults to *title* or ``"assembly"``).

    Returns
    -------
    tuple[bytes, dict[str, Any]]
        ``(threemf_bytes, summary_meta)``.
    """
    if not parts:
        raise ValueError("pack_3mf_bytes requires at least one part")

    validated_intent = coerce_intent(intent) if intent is not None else None
    if source_step_bytes is not None and not isinstance(
        source_step_bytes, (bytes, bytearray)
    ):
        raise TypeError(
            f"source_step_bytes must be bytes or None, got {type(source_step_bytes).__name__}"
        )

    processed: list[
        tuple[
            int,
            str,
            list[tuple[float, float, float]],
            list[tuple[int, int, int]],
            tuple[float, float, float] | None,
            list[float],
            list[float],
        ]
    ] = []
    has_colors = False

    # Object IDs start at 2 when basematerials occupies resource id=1; otherwise 1.
    for idx, entry in enumerate(parts):
        verts, tris, name, rgb, _cad_bbox = _unpack_part_entry(entry, idx)
        w_verts, w_tris, lo, hi = _weld_and_filter_mesh(verts, tris)
        if rgb is not None:
            has_colors = True
        processed.append((idx, name, w_verts, w_tris, rgb, lo, hi))

    base_mat_id = 1 if has_colors else None
    first_obj_id = 2 if has_colors else 1

    model_lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<model unit="millimeter" xml:lang="en-US" xmlns="{_NS_CORE}">',
    ]

    meta_entries: dict[str, str] = {"Application": str(application)}
    resolved_title = title
    if resolved_title is None and validated_intent is not None:
        resolved_title = validated_intent.part.title or validated_intent.part.name
    if resolved_title is None:
        resolved_title = processed[0][1]
    meta_entries["Title"] = str(resolved_title)
    if metadata:
        for k in sorted(metadata.keys(), key=str):
            k_str = str(k)
            if not k_str.strip():
                raise ValueError("3MF metadata keys must be non-empty strings")
            meta_entries[k_str] = str(metadata[k])

    for k, v in meta_entries.items():
        model_lines.append(
            f'  <metadata name="{_xml_escape(k, for_attr=True)}">{_xml_escape(v)}</metadata>'
        )

    model_lines.append("  <resources>")

    mat_index_by_part: dict[int, int] = {}
    if has_colors and base_mat_id is not None:
        model_lines.append(f'    <basematerials id="{base_mat_id}">')
        mat_idx = 0
        for idx, name, _v, _t, rgb, _lo, _hi in processed:
            if rgb is not None:
                hex_col = _rgb_to_hex_rgba(rgb)
                model_lines.append(
                    f'      <base name="{_xml_escape(name, for_attr=True)}" displaycolor="{hex_col}" />'
                )
                mat_index_by_part[idx] = mat_idx
                mat_idx += 1
        model_lines.append("    </basematerials>")

    global_min = [math.inf, math.inf, math.inf]
    global_max = [-math.inf, -math.inf, -math.inf]
    total_verts = 0
    total_tris = 0
    parts_meta: list[dict[str, Any]] = []
    build_items: list[int] = []

    for offset, (idx, name, w_verts, w_tris, _rgb, lo, hi) in enumerate(processed):
        obj_id = first_obj_id + offset
        build_items.append(obj_id)
        mat_attr = ""
        if idx in mat_index_by_part and base_mat_id is not None:
            mat_attr = f' pid="{base_mat_id}" pindex="{mat_index_by_part[idx]}"'
        model_lines.append(
            f'    <object id="{obj_id}" name="{_xml_escape(name, for_attr=True)}" type="model"{mat_attr}>'
        )
        model_lines.append("      <mesh>")
        model_lines.append("        <vertices>")
        for vx, vy, vz in w_verts:
            model_lines.append(
                f'          <vertex x="{_fmt_coord(vx)}" y="{_fmt_coord(vy)}" z="{_fmt_coord(vz)}" />'
            )
        model_lines.append("        </vertices>")
        model_lines.append("        <triangles>")
        for t0, t1, t2 in w_tris:
            model_lines.append(
                f'          <triangle v1="{t0}" v2="{t1}" v3="{t2}" />'
            )
        model_lines.append("        </triangles>")
        model_lines.append("      </mesh>")
        model_lines.append("    </object>")

        total_verts += len(w_verts)
        total_tris += len(w_tris)
        for ax in range(3):
            if lo[ax] < global_min[ax]:
                global_min[ax] = lo[ax]
            if hi[ax] > global_max[ax]:
                global_max[ax] = hi[ax]
        parts_meta.append(
            {
                "id": obj_id,
                "name": name,
                "vertices": len(w_verts),
                "triangles": len(w_tris),
                "bbox_mm": {
                    "min": [round(lo[0], 4), round(lo[1], 4), round(lo[2], 4)],
                    "max": [round(hi[0], 4), round(hi[1], 4), round(hi[2], 4)],
                },
            }
        )

    is_assembly = bool(group_components and len(build_items) > 1)
    if is_assembly:
        parent_id = first_obj_id + len(processed)
        parent_name = assembly_name or resolved_title or "assembly"
        model_lines.append(
            f'    <object id="{parent_id}" name="{_xml_escape(str(parent_name), for_attr=True)}" type="model">'
        )
        model_lines.append("      <components>")
        for child_id in build_items:
            model_lines.append(f'        <component objectid="{child_id}" />')
        model_lines.append("      </components>")
        model_lines.append("    </object>")
        top_build_items = [parent_id]
    else:
        top_build_items = build_items

    model_lines.append("  </resources>")
    model_lines.append("  <build>")
    for obj_id in top_build_items:
        model_lines.append(f'    <item objectid="{obj_id}" />')
    model_lines.append("  </build>")
    model_lines.append("</model>")
    model_xml_bytes = ("\n".join(model_lines) + "\n").encode("utf-8")

    intent_bytes: bytes | None = (
        validated_intent.to_json(indent=2).encode("utf-8")
        if validated_intent is not None
        else None
    )
    step_bytes: bytes | None = (
        bytes(source_step_bytes) if source_step_bytes is not None else None
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_deterministic_zip_entry(
            zf,
            "[Content_Types].xml",
            _build_content_types_xml(
                has_intent=intent_bytes is not None,
                has_source_step=step_bytes is not None,
            ),
        )
        _write_deterministic_zip_entry(zf, "_rels/.rels", _build_rels_xml())
        _write_deterministic_zip_entry(zf, "3D/3dmodel.model", model_xml_bytes)
        if intent_bytes is not None:
            _write_deterministic_zip_entry(zf, THREEMF_INTENT_PATH, intent_bytes)
        if step_bytes is not None:
            _write_deterministic_zip_entry(zf, THREEMF_SOURCE_STEP_PATH, step_bytes)

    archive_bytes = buf.getvalue()
    summary: dict[str, Any] = {
        "unit": "millimeter",
        "vertices": total_verts,
        "triangles": total_tris,
        "bytes": len(archive_bytes),
        "has_intent": intent_bytes is not None,
        "has_source_step": step_bytes is not None,
        "is_assembly": is_assembly,
        "bbox_mm": {
            "min": [round(global_min[0], 4), round(global_min[1], 4), round(global_min[2], 4)],
            "max": [round(global_max[0], 4), round(global_max[1], 4), round(global_max[2], 4)],
        },
        "parts": parts_meta,
    }
    return archive_bytes, summary


def read_3mf_intent(source: Path | str | bytes) -> ManufacturingIntent | None:
    """Read and validate ``Metadata/manufacturing_intent.json`` from a 3MF file or bytes."""
    return extract_intent_from_3mf(source)


def read_3mf_source_step(source: Path | str | bytes) -> bytes | None:
    """Read embedded ``Metadata/source.step`` bytes from a 3MF archive, or ``None``."""
    if isinstance(source, (bytes, bytearray)):
        zf_ctx = zipfile.ZipFile(io.BytesIO(source), "r")
    else:
        zf_ctx = zipfile.ZipFile(Path(source), "r")
    with zf_ctx as zf:
        if THREEMF_SOURCE_STEP_PATH not in zf.namelist():
            return None
        return zf.read(THREEMF_SOURCE_STEP_PATH)


def _resolve_3mf_model_path(zf: zipfile.ZipFile, entries: Sequence[str]) -> str:
    """Resolve the primary 3D model entry via ``_rels/.rels`` (OPC standard)."""
    if "_rels/.rels" in entries:
        rels_root = ET.fromstring(zf.read("_rels/.rels"))
        for rel in rels_root.findall(f"{{{_NS_RELS}}}Relationship"):
            if rel.attrib.get("Type") == _REL_TYPE_3DMODEL:
                target = rel.attrib.get("Target", "").lstrip("/")
                if target.startswith("./"):
                    target = target[2:]
                if target in entries:
                    return target
    if "3D/3dmodel.model" in entries:
        return "3D/3dmodel.model"
    raise ValueError("Invalid 3MF archive: missing primary 3D model part")


def inspect_3mf(source: Path | str | bytes) -> dict[str, Any]:
    """Inspect a 3MF archive, reporting local mesh bounds in millimeters.

    The returned ``unit`` retains the model's source unit (millimeter if omitted).
    Unsupported model units raise :class:`ValueError`.
    """
    if isinstance(source, (bytes, bytearray)):
        zf_ctx = zipfile.ZipFile(io.BytesIO(source), "r")
    else:
        zf_ctx = zipfile.ZipFile(Path(source), "r")
    with zf_ctx as zf:
        entries = list(zf.namelist())
        model_path = _resolve_3mf_model_path(zf, entries)
        model_xml = zf.read(model_path)

    root = ET.fromstring(model_xml)
    ns = {"m": _NS_CORE}
    unit = root.attrib.get("unit", "millimeter")
    # 3MF Core model units apply to every vertex, including imported non-mm files.
    unit_to_mm = {
        "micron": 0.001,
        "millimeter": 1.0,
        "centimeter": 10.0,
        "inch": 25.4,
        "foot": 304.8,
        "meter": 1000.0,
    }
    if unit not in unit_to_mm:
        raise ValueError(f"Unsupported 3MF model unit: {unit!r}")
    scale = unit_to_mm[unit]
    meta_map: dict[str, str] = {}
    for elem in root.findall("m:metadata", ns):
        key = elem.attrib.get("name")
        if key:
            meta_map[key] = elem.text or ""

    objects: list[dict[str, Any]] = []
    assemblies: list[dict[str, Any]] = []
    for obj in root.findall("./m:resources/m:object", ns):
        comps_elem = obj.find("./m:components", ns)
        if comps_elem is not None:
            comp_ids = [
                c.attrib.get("objectid", "")
                for c in comps_elem.findall("./m:component", ns)
            ]
            assemblies.append(
                {
                    "id": obj.attrib.get("id"),
                    "name": obj.attrib.get("name", ""),
                    "type": obj.attrib.get("type", "model"),
                    "component_ids": comp_ids,
                }
            )
            continue

        verts = obj.findall("./m:mesh/m:vertices/m:vertex", ns)
        tris = obj.findall("./m:mesh/m:triangles/m:triangle", ns)
        lo = [math.inf, math.inf, math.inf]
        hi = [-math.inf, -math.inf, -math.inf]
        for v in verts:
            coords = (
                float(v.attrib["x"]) * scale,
                float(v.attrib["y"]) * scale,
                float(v.attrib["z"]) * scale,
            )
            for ax in range(3):
                if coords[ax] < lo[ax]:
                    lo[ax] = coords[ax]
                if coords[ax] > hi[ax]:
                    hi[ax] = coords[ax]
        bbox = (
            {
                "min": [round(lo[0], 4), round(lo[1], 4), round(lo[2], 4)],
                "max": [round(hi[0], 4), round(hi[1], 4), round(hi[2], 4)],
            }
            if verts
            else None
        )
        objects.append(
            {
                "id": obj.attrib.get("id"),
                "name": obj.attrib.get("name", ""),
                "type": obj.attrib.get("type", "model"),
                "vertices": len(verts),
                "triangles": len(tris),
                "bbox_mm": bbox,
            }
        )

    return {
        "unit": unit,
        "metadata": meta_map,
        "entries": entries,
        "has_intent": THREEMF_INTENT_PATH in entries,
        "has_source_step": THREEMF_SOURCE_STEP_PATH in entries,
        "is_assembly": bool(assemblies),
        "assemblies": assemblies,
        "objects": objects,
    }
