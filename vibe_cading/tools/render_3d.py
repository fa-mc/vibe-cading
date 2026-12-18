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

#!/usr/bin/env python3
"""Zero-server interactive 3D HTML & binary glTF 2.0 (.glb) exporter.

Exports any vibe-cading model class, ``--demo``, ``--assembly``, or ``.step``
file to a self-contained single-file HTML5 WebGL viewer (opens directly from
``file://`` with zero local server and zero CDN requests) and/or a standard
binary glTF 2.0 ``.glb`` file.

Pure stdlib + backend-neutral ``Solid.tessellate()`` — works identically under
CadQuery and zero-CadQuery ``build123d`` environments with no VTK or IDE viewer
dependency.

Note: This module deliberately defines **no public classes** so AST crawlers
(``engine_api.json``) never catalog CLI internals as CAD model classes.

Usage::

    python3 vibe_cading/tools/render_3d.py vibe_cading.lego.technic_beam.LegoTechnicBeam --params length_in_studs=5
    python3 vibe_cading/tools/render_3d.py vibe_cading.mechanical.screws.metric.MetricMachineScrew --demo --format both
    python3 vibe_cading/tools/render_3d.py --assembly vibe_cading.rc.wheels.assembly --explode Z=15
"""

from __future__ import annotations

import argparse
import base64
import html as html_lib
import json
import math
import re
import struct
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from vibe_cading.geometry.svg import NAMED_VIEWS  # noqa: E402
from vibe_cading.tools.model_loader import (  # noqa: E402
    explode_pieces,
    export_pieces_step,
    load_target_pieces,
    parse_params,
    resolve_color,
)

# Canonical HTML toolbar view presets — sourced directly from NAMED_VIEWS so
# every button matches render_png.py and orthographic SVG projections identically.
HTML_PRESET_VIEWS: tuple[str, ...] = (
    "iso_ne",
    "iso_sw",
    "top",
    "bottom",
    "front",
    "right",
)

_GLTF_MAGIC = 0x46546C67       # b"glTF"
_GLTF_VERSION = 2
_CHUNK_JSON = 0x4E4F534A       # b"JSON"
_CHUNK_BIN = 0x004E4942        # b"BIN\0"
_ARRAY_BUFFER = 34962
_FLOAT = 5126

_DEFAULT_PALETTE: tuple[str, ...] = (
    "royalblue",
    "coral",
    "seagreen",
    "gold",
    "mediumpurple",
    "steelblue",
    "khaki",
    "cyan",
)


def _tessellate_flat_yup(
    solid: Any,
    tolerance: float,
    angular_tolerance: float,
) -> tuple[bytes, bytes, list[float], list[float], int]:
    """Tessellate *solid* into glTF Y-up flat-shaded float32 position & normal bytes.

    CAD coordinates are right-handed Z-up ``(x, y, z)``; glTF 2.0 specifies
    right-handed Y-up ``(x, z, -y)``. Because ``det([[1,0,0],[0,0,1],[0,-1,0]]) = +1``,
    outward triangle winding is preserved.
    """
    from vibe_cading.geometry import Solid

    if not isinstance(solid, Solid):
        raise TypeError(f"Expected Solid, got {type(solid).__name__}")

    verts, tris = solid.tessellate(
        tolerance=tolerance,
        angular_tolerance=angular_tolerance,
    )
    if not verts or not tris:
        raise ValueError("Solid tessellated to an empty mesh")

    pos_floats: list[float] = []
    nrm_floats: list[float] = []
    min_xyz = [math.inf, math.inf, math.inf]
    max_xyz = [-math.inf, -math.inf, -math.inf]
    kept_tris = 0

    for i0, i1, i2 in tris:
        x0, y0, z0 = verts[i0]
        x1, y1, z1 = verts[i1]
        x2, y2, z2 = verts[i2]

        # Transform CAD Z-up (x, y, z) -> glTF Y-up (x, z, -y).
        p0 = (x0, z0, -y0)
        p1 = (x1, z1, -y1)
        p2 = (x2, z2, -y2)

        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
        if nlen <= 1e-12:
            continue
        nx /= nlen
        ny /= nlen
        nz /= nlen

        for px, py, pz in (p0, p1, p2):
            pos_floats.extend((px, py, pz))
            nrm_floats.extend((nx, ny, nz))
            if px < min_xyz[0]:
                min_xyz[0] = px
            if py < min_xyz[1]:
                min_xyz[1] = py
            if pz < min_xyz[2]:
                min_xyz[2] = pz
            if px > max_xyz[0]:
                max_xyz[0] = px
            if py > max_xyz[1]:
                max_xyz[1] = py
            if pz > max_xyz[2]:
                max_xyz[2] = pz
        kept_tris += 1

    if kept_tris == 0:
        raise ValueError("Solid tessellation contained only degenerate triangles")

    pos_bytes = struct.pack(f"<{len(pos_floats)}f", *pos_floats)
    nrm_bytes = struct.pack(f"<{len(nrm_floats)}f", *nrm_floats)
    return pos_bytes, nrm_bytes, min_xyz, max_xyz, kept_tris


def _pad4(data: bytes, pad_byte: bytes) -> bytes:
    rem = len(data) % 4
    if rem == 0:
        return data
    return data + pad_byte * (4 - rem)


def pieces_to_glb_bytes(
    pieces: list[tuple[Any, str, Any]],
    *,
    tolerance: float = 0.03,
    angular_tolerance: float = 0.1,
) -> tuple[bytes, dict[str, Any]]:
    """Pack labeled :class:`Solid` pieces into a binary glTF 2.0 (``.glb``) payload.

    Returns ``(glb_bytes, metadata)`` where *metadata* carries CAD Z-up bounding
    box extents, total triangle count, and per-part names/colors.
    """
    if not pieces:
        raise ValueError("pieces_to_glb_bytes requires at least one piece")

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

    for idx, (solid, name, color) in enumerate(pieces):
        pos_bytes, nrm_bytes, min_yup, max_yup, tri_count = _tessellate_flat_yup(
            solid, tolerance=tolerance, angular_tolerance=angular_tolerance
        )
        vertex_count = tri_count * 3
        total_tris += tri_count

        # Exact CAD Z-up bounds from B-Rep bounding_box().
        bb = solid.bounding_box()
        cad_min[0] = min(cad_min[0], bb.xmin)
        cad_min[1] = min(cad_min[1], bb.ymin)
        cad_min[2] = min(cad_min[2], bb.zmin)
        cad_max[0] = max(cad_max[0], bb.xmax)
        cad_max[1] = max(cad_max[1], bb.ymax)
        cad_max[2] = max(cad_max[2], bb.zmax)

        # POSITION bufferView + accessor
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
                "min": [round(v, 6) for v in min_yup],
                "max": [round(v, 6) for v in max_yup],
            }
        )

        # NORMAL bufferView + accessor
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

        r, g, b = resolve_color(color)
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
        nodes.append({"name": str(name), "mesh": mesh_idx})
        parts_meta.append(
            {
                "index": idx,
                "name": str(name),
                "hex": f"#{int(round(r * 255)):02x}{int(round(g * 255)):02x}{int(round(b * 255)):02x}",
                "triangles": tri_count,
            }
        )

    bin_blob = _pad4(b"".join(bin_chunks), b"\x00")
    gltf_doc: dict[str, Any] = {
        "asset": {
            "version": "2.0",
            "generator": "vibe-cading render_3d",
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
        json.dumps(gltf_doc, separators=(",", ":")).encode("utf-8"),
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


def export_glb(
    pieces: list[tuple[Any, str, Any]],
    out_path: str | Path,
    *,
    tolerance: float = 0.03,
    angular_tolerance: float = 0.1,
) -> Path:
    """Write a binary glTF 2.0 (``.glb``) file for *pieces*."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    glb_bytes, _ = pieces_to_glb_bytes(
        pieces, tolerance=tolerance, angular_tolerance=angular_tolerance
    )
    out.write_bytes(glb_bytes)
    return out


_HTML_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>__TITLE__ — vibe-cading 3D Preview</title>
<style>
  :root {
    --bg: #111827;
    --panel: rgba(17, 24, 39, 0.88);
    --border: rgba(148, 163, 184, 0.25);
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
    background: var(--bg); color: var(--text);
    font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
  }
  #glcanvas { display: block; width: 100vw; height: 100vh; cursor: grab; }
  #glcanvas:active { cursor: grabbing; }
  .hud {
    position: fixed; top: 12px; left: 12px; max-width: 300px;
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 14px; backdrop-filter: blur(8px);
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35); font-size: 12px;
  }
  .hud h1 { margin: 0 0 4px 0; font-size: 14px; font-weight: 600; word-break: break-word; }
  .meta { color: var(--muted); line-height: 1.5; margin-bottom: 8px; }
  .parts {
    max-height: 180px; overflow-y: auto; border-top: 1px solid var(--border);
    padding-top: 8px; margin-top: 6px;
  }
  .part-row {
    display: flex; align-items: center; gap: 6px; padding: 2px 0;
    cursor: pointer; user-select: none;
  }
  .swatch { width: 10px; height: 10px; border-radius: 2px; flex-shrink: 0; }
  .toolbar {
    position: fixed; bottom: 14px; left: 50%; transform: translateX(-50%);
    display: flex; flex-wrap: wrap; gap: 6px; justify-content: center;
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; padding: 8px 10px; backdrop-filter: blur(8px);
  }
  button {
    background: rgba(30, 41, 59, 0.9); color: var(--text);
    border: 1px solid var(--border); border-radius: 6px;
    padding: 5px 9px; font-size: 12px; cursor: pointer;
  }
  button:hover { border-color: var(--accent); color: #fff; }
  button.active { background: #0369a1; border-color: var(--accent); color: #fff; }
  .help {
    position: fixed; top: 12px; right: 12px;
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 8px; padding: 8px 10px; font-size: 11px; color: var(--muted);
  }
  .fallback {
    position: fixed; inset: 0; display: none; align-items: center; justify-content: center;
    text-align: center; padding: 24px;
  }
</style>
</head>
<body>
<canvas id="glcanvas"></canvas>
<div class="hud">
  <h1>__TITLE__</h1>
  <div class="meta" id="meta">__META_TEXT__</div>
  <div class="parts" id="parts"></div>
</div>
<div class="help">Left-drag: orbit · Right/Shift-drag: pan · Wheel: zoom · Dbl-click: reset</div>
<div class="toolbar">
  <button data-view="iso_ne">Iso NE</button>
  <button data-view="iso_sw">Iso SW</button>
  <button data-view="top">Top</button>
  <button data-view="bottom">Bottom</button>
  <button data-view="front">Front</button>
  <button data-view="right">Right</button>
  <button id="btn-wire">Wireframe</button>
  <button id="btn-grid" class="active">Grid</button>
  <button id="btn-reset">Reset</button>
  <button id="btn-dl">Download .glb</button>
</div>
<div class="fallback" id="fallback">
  <div>
    <h2>WebGL unavailable in this browser</h2>
    <p>Click <strong>Download .glb</strong> below to open in an external 3D viewer.</p>
  </div>
</div>
<script>
(() => {
  const GLB_B64 = "__GLB_B64__";
  const META = __META_JSON__;
  const FILE_STEM = __FILE_STEM_JSON__;
  const VIEW_DIRS = __VIEW_DIRS_JSON__;

  function b64ToBytes(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  const glbBytes = b64ToBytes(GLB_B64);

  document.getElementById("btn-dl").addEventListener("click", () => {
    const blob = new Blob([glbBytes], { type: "model/gltf-binary" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = FILE_STEM + ".glb";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  function parseGlb(bytes) {
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const jsonLen = dv.getUint32(12, true);
    const jsonText = new TextDecoder().decode(bytes.subarray(20, 20 + jsonLen));
    const doc = JSON.parse(jsonText);
    const binHeaderOff = 20 + jsonLen;
    const binLen = dv.getUint32(binHeaderOff, true);
    const binStart = binHeaderOff + 8;
    const bin = bytes.subarray(binStart, binStart + binLen);

    function readVec3(accIdx) {
      const acc = doc.accessors[accIdx];
      const bv = doc.bufferViews[acc.bufferView];
      const off = (bv.byteOffset || 0) + (acc.byteOffset || 0);
      const src = new Float32Array(bin.buffer, bin.byteOffset + off, acc.count * 3);
      // Map glTF Y-up (gx, gy, gz) back to CAD Z-up (gx, -gz, gy) so Z=0 is the print bed.
      const out = new Float32Array(src.length);
      for (let i = 0; i < src.length; i += 3) {
        out[i]     = src[i];
        out[i + 1] = -src[i + 2];
        out[i + 2] = src[i + 1];
      }
      return out;
    }

    return doc.meshes.map((mesh, idx) => {
      const prim = mesh.primitives[0];
      const mat = doc.materials[prim.material];
      const rgba = (mat && mat.pbrMetallicRoughness && mat.pbrMetallicRoughness.baseColorFactor) || [0.3, 0.5, 0.9, 1.0];
      return {
        index: idx,
        name: mesh.name || ("part_" + idx),
        positions: readVec3(prim.attributes.POSITION),
        normals: readVec3(prim.attributes.NORMAL),
        color: rgba.slice(0, 3),
        visible: true,
      };
    });
  }

  const canvas = document.getElementById("glcanvas");
  const gl = canvas.getContext("webgl", { antialias: true, preserveDrawingBuffer: false });
  if (!gl) {
    document.getElementById("fallback").style.display = "flex";
    return;
  }

  const parts = parseGlb(glbBytes);

  // Build parts checklist UI
  const partsEl = document.getElementById("parts");
  parts.forEach((p, idx) => {
    const row = document.createElement("label");
    row.className = "part-row";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = true;
    cb.addEventListener("change", () => { p.visible = cb.checked; requestRender(); });
    const sw = document.createElement("span");
    sw.className = "swatch";
    sw.style.background = (META.parts[idx] && META.parts[idx].hex) || "#4169e1";
    const txt = document.createElement("span");
    txt.textContent = p.name;
    row.appendChild(cb);
    row.appendChild(sw);
    row.appendChild(txt);
    partsEl.appendChild(row);
  });

  // Shaders: crisp two-sided CAD Phong + hemisphere lighting
  const vsSrc = `
    attribute vec3 aPos;
    attribute vec3 aNrm;
    uniform mat4 uMVP;
    varying vec3 vNrm;
    varying vec3 vPos;
    void main() {
      vNrm = aNrm;
      vPos = aPos;
      gl_Position = uMVP * vec4(aPos, 1.0);
    }
  `;
  const fsSrc = `
    precision mediump float;
    uniform vec3 uColor;
    uniform vec3 uCamPos;
    uniform float uUnlit;
    varying vec3 vNrm;
    varying vec3 vPos;
    void main() {
      if (uUnlit > 0.5) {
        gl_FragColor = vec4(uColor, 1.0);
        return;
      }
      vec3 N = normalize(vNrm);
      if (!gl_FrontFacing) N = -N;
      vec3 V = normalize(uCamPos - vPos);
      vec3 L1 = normalize(vec3(0.65, -0.55, 0.90));
      vec3 L2 = normalize(vec3(-0.70, 0.60, 0.35));
      float d1 = max(dot(N, L1), 0.0);
      float d2 = max(dot(N, L2), 0.0);
      float hemi = 0.24 + 0.16 * (0.5 * N.z + 0.5);
      vec3 H = normalize(L1 + V);
      float spec = pow(max(dot(N, H), 0.0), 36.0) * 0.24;
      vec3 col = uColor * (hemi + 0.62 * d1 + 0.28 * d2) + vec3(spec);
      gl_FragColor = vec4(min(col, vec3(1.0)), 1.0);
    }
  `;

  function compile(type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    return sh;
  }
  const prog = gl.createProgram();
  gl.attachShader(prog, compile(gl.VERTEX_SHADER, vsSrc));
  gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fsSrc));
  gl.linkProgram(prog);
  gl.useProgram(prog);

  const locPos = gl.getAttribLocation(prog, "aPos");
  const locNrm = gl.getAttribLocation(prog, "aNrm");
  const locMVP = gl.getUniformLocation(prog, "uMVP");
  const locCol = gl.getUniformLocation(prog, "uColor");
  const locCam = gl.getUniformLocation(prog, "uCamPos");
  const locUnlit = gl.getUniformLocation(prog, "uUnlit");

  function buildWire(positions) {
    const triCount = positions.length / 9;
    const lines = new Float32Array(triCount * 6 * 3);
    let o = 0;
    for (let t = 0; t < triCount; t++) {
      const b = t * 9;
      const a0 = b, a1 = b + 3, a2 = b + 6;
      const edges = [[a0, a1], [a1, a2], [a2, a0]];
      for (const [u, v] of edges) {
        lines[o++] = positions[u]; lines[o++] = positions[u + 1]; lines[o++] = positions[u + 2];
        lines[o++] = positions[v]; lines[o++] = positions[v + 1]; lines[o++] = positions[v + 2];
      }
    }
    return lines;
  }

  parts.forEach((p) => {
    p.posBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, p.posBuf);
    gl.bufferData(gl.ARRAY_BUFFER, p.positions, gl.STATIC_DRAW);

    p.nrmBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, p.nrmBuf);
    gl.bufferData(gl.ARRAY_BUFFER, p.normals, gl.STATIC_DRAW);

    p.wireVerts = null;
    p.wireBuf = null;
    p.vertCount = p.positions.length / 3;
  });

  // Model bounds & initial camera
  const bMin = META.bbox_min;
  const bMax = META.bbox_max;
  const center0 = [
    0.5 * (bMin[0] + bMax[0]),
    0.5 * (bMin[1] + bMax[1]),
    0.5 * (bMin[2] + bMax[2]),
  ];
  const diag = Math.max(
    1.0,
    Math.hypot(bMax[0] - bMin[0], bMax[1] - bMin[1], bMax[2] - bMin[2])
  );

  // Build ground grid slightly below Z=0 (or part bottom) to avoid Z-fighting
  const gridZ = Math.min(0.0, bMin[2]) - Math.max(0.02, diag * 0.0005);
  const gridStep = Math.pow(10, Math.floor(Math.log10(Math.max(diag * 0.15, 1.0))));
  const gridHalf = Math.ceil((diag * 0.9) / gridStep) * gridStep;
  const gridPts = [];
  for (let x = -gridHalf; x <= gridHalf + 1e-6; x += gridStep) {
    gridPts.push(center0[0] + x, center0[1] - gridHalf, gridZ, center0[0] + x, center0[1] + gridHalf, gridZ);
  }
  for (let y = -gridHalf; y <= gridHalf + 1e-6; y += gridStep) {
    gridPts.push(center0[0] - gridHalf, center0[1] + y, gridZ, center0[0] + gridHalf, center0[1] + y, gridZ);
  }
  const gridBuf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(gridPts), gl.STATIC_DRAW);
  const gridCount = gridPts.length / 3;

  const axisLen = diag * 0.35;
  const axisData = [
    { pts: new Float32Array([0, 0, 0, axisLen, 0, 0]), col: [0.95, 0.25, 0.25] },
    { pts: new Float32Array([0, 0, 0, 0, axisLen, 0]), col: [0.25, 0.90, 0.35] },
    { pts: new Float32Array([0, 0, 0, 0, 0, axisLen]), col: [0.25, 0.60, 0.98] },
  ].map((a) => {
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, a.pts, gl.STATIC_DRAW);
    return { buf, col: a.col };
  });

  // Camera state derived from canonical NAMED_VIEWS (viewer -> model vectors).
  // Exact preset direction & up vector match vibe_cading/tools/render_png.py.
  let target = center0.slice();
  let yaw = 0.0;
  let pitch = 0.0;
  let dist = diag * 1.65;
  let presetFromTarget = null;
  let presetUp = [0, 0, 1];
  let wireframe = false;
  let showGrid = true;

  function setPreset(name) {
    const d = VIEW_DIRS[name] || VIEW_DIRS["iso_ne"];
    const mag = Math.hypot(d[0], d[1], d[2]) || 1.0;
    // Viewer position offset from target is -dir / |dir| (matching render_png.py).
    const fx = -d[0] / mag;
    const fy = -d[1] / mag;
    const fz = -d[2] / mag;
    target = center0.slice();
    dist = diag * 1.65;
    presetFromTarget = [fx, fy, fz];
    if (Math.hypot(fx, fy) < 1e-6) {
      presetUp = [0, 1, 0];
      yaw = -Math.PI * 0.5;
      pitch = fz >= 0 ? 1.55 : -1.55;
    } else {
      presetUp = [0, 0, 1];
      yaw = Math.atan2(fy, fx);
      pitch = Math.asin(Math.max(-1.0, Math.min(1.0, fz)));
    }
    requestRender();
  }

  document.querySelectorAll("button[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => setPreset(btn.dataset.view));
  });
  document.getElementById("btn-reset").addEventListener("click", () => setPreset("iso_ne"));
  const btnWire = document.getElementById("btn-wire");
  btnWire.addEventListener("click", () => {
    wireframe = !wireframe;
    btnWire.classList.toggle("active", wireframe);
    requestRender();
  });
  const btnGrid = document.getElementById("btn-grid");
  btnGrid.addEventListener("click", () => {
    showGrid = !showGrid;
    btnGrid.classList.toggle("active", showGrid);
    requestRender();
  });

  // Minimal 4x4 column-major matrix math
  function sub(a, b) { return [a[0]-b[0], a[1]-b[1], a[2]-b[2]]; }
  function cross(a, b) { return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]; }
  function dot(a, b) { return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]; }
  function norm(a) { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0]/l, a[1]/l, a[2]/l]; }

  function lookAt(eye, tgt, up) {
    const f = norm(sub(tgt, eye));
    const s = norm(cross(f, up));
    const u = cross(s, f);
    return new Float32Array([
      s[0], u[0], -f[0], 0,
      s[1], u[1], -f[1], 0,
      s[2], u[2], -f[2], 0,
      -dot(s, eye), -dot(u, eye), dot(f, eye), 1,
    ]);
  }
  function perspective(fovy, aspect, near, far) {
    const f = 1.0 / Math.tan(fovy / 2);
    const nf = 1 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, (2 * far * near) * nf, 0,
    ]);
  }
  function mul4(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++) {
      for (let r = 0; r < 4; r++) {
        o[c * 4 + r] =
          a[0 * 4 + r] * b[c * 4 + 0] +
          a[1 * 4 + r] * b[c * 4 + 1] +
          a[2 * 4 + r] * b[c * 4 + 2] +
          a[3 * 4 + r] * b[c * 4 + 3];
      }
    }
    return o;
  }

  function getEye() {
    if (presetFromTarget) {
      return [
        target[0] + dist * presetFromTarget[0],
        target[1] + dist * presetFromTarget[1],
        target[2] + dist * presetFromTarget[2],
      ];
    }
    const cp = Math.cos(pitch);
    return [
      target[0] + dist * cp * Math.cos(yaw),
      target[1] + dist * cp * Math.sin(yaw),
      target[2] + dist * Math.sin(pitch),
    ];
  }

  function getUp() {
    return presetFromTarget ? presetUp : [0, 0, 1];
  }

  let rafPending = false;
  function requestRender() {
    if (!rafPending) {
      rafPending = true;
      requestAnimationFrame(draw);
    }
  }

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(window.innerWidth * dpr);
    canvas.height = Math.floor(window.innerHeight * dpr);
    gl.viewport(0, 0, canvas.width, canvas.height);
    requestRender();
  }
  window.addEventListener("resize", resize);

  function draw() {
    rafPending = false;
    gl.clearColor(0.07, 0.10, 0.16, 1.0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);

    const eye = getEye();
    const view = lookAt(eye, target, getUp());
    const proj = perspective(
      Math.PI / 4,
      canvas.width / Math.max(1, canvas.height),
      Math.max(0.05, dist * 0.005),
      dist * 20.0
    );
    const mvp = mul4(proj, view);
    gl.uniformMatrix4fv(locMVP, false, mvp);
    gl.uniform3fv(locCam, eye);

    if (showGrid) {
      gl.uniform1f(locUnlit, 1.0);
      gl.disableVertexAttribArray(locNrm);
      gl.vertexAttrib3f(locNrm, 0, 0, 1);
      gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
      gl.enableVertexAttribArray(locPos);
      gl.vertexAttribPointer(locPos, 3, gl.FLOAT, false, 0, 0);
      gl.uniform3f(locCol, 0.22, 0.27, 0.36);
      gl.drawArrays(gl.LINES, 0, gridCount);

      axisData.forEach((a) => {
        gl.bindBuffer(gl.ARRAY_BUFFER, a.buf);
        gl.vertexAttribPointer(locPos, 3, gl.FLOAT, false, 0, 0);
        gl.uniform3fv(locCol, a.col);
        gl.drawArrays(gl.LINES, 0, 2);
      });
    }

    parts.forEach((p) => {
      if (!p.visible) return;
      if (wireframe) {
        if (!p.wireBuf) {
          p.wireVerts = buildWire(p.positions);
          p.wireBuf = gl.createBuffer();
          gl.bindBuffer(gl.ARRAY_BUFFER, p.wireBuf);
          gl.bufferData(gl.ARRAY_BUFFER, p.wireVerts, gl.STATIC_DRAW);
        }
        gl.uniform1f(locUnlit, 1.0);
        gl.disableVertexAttribArray(locNrm);
        gl.bindBuffer(gl.ARRAY_BUFFER, p.wireBuf);
        gl.enableVertexAttribArray(locPos);
        gl.vertexAttribPointer(locPos, 3, gl.FLOAT, false, 0, 0);
        gl.uniform3fv(locCol, p.color);
        gl.drawArrays(gl.LINES, 0, p.wireVerts.length / 3);
      } else {
        gl.uniform1f(locUnlit, 0.0);
        gl.bindBuffer(gl.ARRAY_BUFFER, p.posBuf);
        gl.enableVertexAttribArray(locPos);
        gl.vertexAttribPointer(locPos, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, p.nrmBuf);
        gl.enableVertexAttribArray(locNrm);
        gl.vertexAttribPointer(locNrm, 3, gl.FLOAT, false, 0, 0);
        gl.uniform3fv(locCol, p.color);
        gl.drawArrays(gl.TRIANGLES, 0, p.vertCount);
      }
    });
  }

  // Pointer orbit / pan / zoom
  let dragging = null;
  let lastX = 0, lastY = 0;
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  canvas.addEventListener("mousedown", (e) => {
    dragging = (e.button === 2 || e.shiftKey) ? "pan" : "orbit";
    lastX = e.clientX; lastY = e.clientY;
  });
  window.addEventListener("mouseup", () => { dragging = null; });
  window.addEventListener("mousemove", (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    lastX = e.clientX; lastY = e.clientY;
    if (dragging === "orbit") {
      presetFromTarget = null;
      yaw -= dx * 0.008;
      pitch = Math.max(-1.55, Math.min(1.55, pitch + dy * 0.008));
    } else {
      const eye = getEye();
      const f = norm(sub(target, eye));
      const right = norm(cross(f, getUp()));
      const up = cross(right, f);
      const scale = dist * 0.0014;
      for (let i = 0; i < 3; i++) {
        target[i] += (-dx * right[i] + dy * up[i]) * scale;
      }
    }
    requestRender();
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    dist = Math.max(diag * 0.15, Math.min(diag * 12.0, dist * Math.exp(e.deltaY * 0.0012)));
    requestRender();
  }, { passive: false });
  canvas.addEventListener("dblclick", () => setPreset("iso_ne"));

  setPreset("iso_ne");
  resize();
})();
</script>
</body>
</html>
"""


_PLACEHOLDER_RE = re.compile(
    r"__(?:TITLE|META_TEXT|GLB_B64|META_JSON|FILE_STEM_JSON|VIEW_DIRS_JSON)__"
)


def _json_for_script(obj: Any) -> str:
    """Serialize *obj* to JSON safe for inline ``<script>`` embedding."""
    return (
        json.dumps(obj)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _write_html_from_glb(
    glb_bytes: bytes,
    meta: dict[str, Any],
    out_path: str | Path,
    *,
    title: str,
    part_count: int,
) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    glb_b64 = base64.b64encode(glb_bytes).decode("ascii")
    sx, sy, sz = meta["bbox_size"]
    meta_text = (
        f"{sx:.2f} × {sy:.2f} × {sz:.2f} mm · "
        f"{part_count} part{'s' if part_count != 1 else ''} · "
        f"{meta['triangles']:,} tris"
    )
    view_dirs = {name: list(NAMED_VIEWS[name]) for name in HTML_PRESET_VIEWS}
    replacements = {
        "__TITLE__": html_lib.escape(title),
        "__META_TEXT__": html_lib.escape(meta_text),
        "__GLB_B64__": glb_b64,
        "__META_JSON__": _json_for_script(meta),
        "__FILE_STEM_JSON__": _json_for_script(out.stem),
        "__VIEW_DIRS_JSON__": _json_for_script(view_dirs),
    }
    page = _PLACEHOLDER_RE.sub(lambda m: replacements[m.group(0)], _HTML_TEMPLATE)
    out.write_text(page, encoding="utf-8")
    return out


def render_html(
    pieces: list[tuple[Any, str, Any]],
    out_path: str | Path,
    *,
    title: str | None = None,
    tolerance: float = 0.03,
    angular_tolerance: float = 0.1,
) -> Path:
    """Write a zero-server, zero-CDN interactive 3D HTML viewer for *pieces*."""
    glb_bytes, meta = pieces_to_glb_bytes(
        pieces, tolerance=tolerance, angular_tolerance=angular_tolerance
    )
    display_title = title or (pieces[0][1] if pieces else "vibe-cading")
    return _write_html_from_glb(
        glb_bytes, meta, out_path, title=display_title, part_count=len(pieces)
    )


def _load_cli_targets(
    targets: list[str],
    params: dict[str, Any],
    *,
    assembly: bool,
    demo: bool,
    explode: str | None,
) -> tuple[str, list[tuple[Any, str, Any]]]:
    if len(targets) == 1:
        return load_target_pieces(
            targets[0], params, assembly=assembly, demo=demo, explode=explode
        )
    if assembly or demo:
        raise ValueError("--assembly and --demo accept exactly one target")
    combined: list[tuple[Any, str, Any]] = []
    for idx, target in enumerate(targets):
        lbl, sub_pieces = load_target_pieces(target, params)
        fallback_color = _DEFAULT_PALETTE[idx % len(_DEFAULT_PALETTE)]
        for solid, name, _color in sub_pieces:
            combined.append((solid, name or lbl, fallback_color))
    if explode:
        combined = explode_pieces(combined, explode)
    label = "_".join(t.rsplit(".", 1)[-1] for t in targets[:2])
    if len(targets) > 2:
        label += f"_plus_{len(targets) - 2}"
    return label, combined


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Export a zero-server interactive 3D HTML viewer and/or binary "
            "glTF 2.0 (.glb) for a vibe-cading model, demo, assembly, or STEP."
        ),
    )
    parser.add_argument(
        "targets",
        nargs="+",
        help="Dotted module.ClassName path(s), assembly module (--assembly), or .step file",
    )
    parser.add_argument(
        "--params",
        nargs="*",
        default=[],
        metavar="key=value",
        help="Optional constructor / demo / assemble keyword arguments",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--assembly",
        action="store_true",
        help="Treat target as an assembly module exposing assemble()",
    )
    mode.add_argument(
        "--demo",
        action="store_true",
        help="Invoke ClassName.demo(**params) on the target class",
    )
    parser.add_argument(
        "--explode",
        default=None,
        metavar="AXIS=MM",
        help="Explode multi-piece targets along X/Y/Z by N mm per piece",
    )
    parser.add_argument(
        "--format",
        choices=["html", "glb", "both"],
        default="html",
        help="Output format: html (default, self-contained WebGL viewer), glb, or both",
    )
    parser.add_argument(
        "--out",
        default=str(REPO_ROOT / "tmp" / "preview"),
        help="Output directory or explicit .html/.glb path (default: tmp/preview/)",
    )
    parser.add_argument(
        "--export",
        default=None,
        metavar="PATH",
        help="Also export the target(s) as a STEP file (multi-body compound for assemblies/demos)",
    )
    parser.add_argument(
        "--tolerance",
        type=float,
        default=0.03,
        help="Linear tessellation deflection in mm (default: 0.03)",
    )
    parser.add_argument(
        "--angular-tolerance",
        type=float,
        default=0.1,
        help="Angular tessellation deflection in radians (default: 0.1)",
    )
    args = parser.parse_args(argv)

    params = parse_params(args.params) if args.params else {}
    label, pieces = _load_cli_targets(
        args.targets,
        params,
        assembly=args.assembly,
        demo=args.demo,
        explode=args.explode,
    )

    out_arg = Path(args.out)
    is_file_target = out_arg.suffix.lower() in (".html", ".glb")
    # Tessellate once and reuse for both HTML and GLB when --format both is set.
    glb_bytes, meta = pieces_to_glb_bytes(
        pieces,
        tolerance=args.tolerance,
        angular_tolerance=args.angular_tolerance,
    )
    if args.format in ("html", "both"):
        html_path = (
            out_arg.with_suffix(".html")
            if is_file_target
            else out_arg / f"{label}_3d.html"
        )
        _write_html_from_glb(
            glb_bytes, meta, html_path, title=label, part_count=len(pieces)
        )
        print(f"WROTE {html_path}")

    if args.format in ("glb", "both"):
        glb_path = (
            out_arg.with_suffix(".glb")
            if is_file_target
            else out_arg / f"{label}.glb"
        )
        glb_path.parent.mkdir(parents=True, exist_ok=True)
        glb_path.write_bytes(glb_bytes)
        print(f"WROTE {glb_path}")

    if args.export:
        step_path = export_pieces_step(pieces, args.export)
        print(f"WROTE {step_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
