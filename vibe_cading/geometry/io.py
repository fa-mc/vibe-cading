# SPDX-License-Identifier: Apache-2.0

"""Pure-OCP STEP, STL, and 3MF import/export helpers."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vibe_cading.design.intent import ManufacturingIntent
    from vibe_cading.geometry.solid import Solid


def _silence_occt_messenger() -> None:
    """Restrict OCCT default messenger printers to failures only.

    CadQuery performs this at import time (``cadquery/occ_impl/shapes.py:40-41``);
    applying it lazily before STEP/STL I/O keeps pure-OCP / zero-CadQuery runs
    (especially the MCP stdio JSON-RPC stream) free of OCCT banner noise.
    """
    from OCP.Message import Message, Message_Gravity

    for printer in Message.DefaultMessenger_s().Printers():
        printer.SetTraceLevel(Message_Gravity.Message_Fail)


def export_step(
    solid: Solid,
    path: str | Path,
    *,
    intent: ManufacturingIntent | Mapping[str, Any] | None = None,
) -> Path:
    """Write *solid* to an AP214 STEP file in millimetres, creating parent dirs.

    When *intent* is provided, embeds the validated :class:`ManufacturingIntent`
    as a fenced ISO 10303-21 comment block immediately before ``DATA;``.
    """
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    from vibe_cading.geometry.solid import GeometryError

    if solid.is_empty:
        raise ValueError("Cannot export empty Solid to STEP")

    validated_intent = None
    if intent is not None:
        from vibe_cading.design.intent import coerce_intent

        validated_intent = coerce_intent(intent)

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)

    # Set both OCCT unit statics matching CadQuery 2.8.0 (shapes.py:553-556) so
    # write-before-read sequences never inherit stale unit configuration.
    _silence_occt_messenger()
    Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")
    Interface_Static.SetCVal_s("write.step.unit", "MM")

    writer = STEPControl_Writer()
    transfer_status = writer.Transfer(solid.to_ocp(), STEPControl_AsIs)
    if transfer_status != IFSelect_RetDone:
        raise GeometryError(
            f"STEPControl_Writer.Transfer failed for {out} (status={transfer_status})"
        )
    write_status = writer.Write(str(out))
    if write_status != IFSelect_RetDone:
        raise GeometryError(
            f"STEPControl_Writer.Write failed for {out} (status={write_status})"
        )
    if validated_intent is not None:
        from vibe_cading.design.intent import embed_intent_in_step_file

        embed_intent_in_step_file(out, validated_intent)
    return out


def export_3mf(
    solid: Solid,
    path: str | Path,
    *,
    tolerance: float = 0.03,
    angular_tolerance: float = 0.1,
    name: str | None = None,
    color: tuple[float, float, float] | None = None,
    intent: ManufacturingIntent | Mapping[str, Any] | None = None,
    embed_step: bool = False,
) -> Path:
    """Tessellate *solid* and write a Z-up mm ``.3mf`` archive.

    When *intent* is provided, embeds ``Metadata/manufacturing_intent.json``.
    When *embed_step* is ``True``, also exports and embeds the B-Rep STEP
    geometry at ``Metadata/source.step``.
    """
    import tempfile

    from vibe_cading.geometry.threemf import pack_3mf_bytes

    if solid.is_empty:
        raise ValueError("Cannot export empty Solid to 3MF")

    validated_intent = None
    if intent is not None:
        from vibe_cading.design.intent import coerce_intent

        validated_intent = coerce_intent(intent)

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)

    vertices, triangles = solid.tessellate(
        tolerance=tolerance,
        angular_tolerance=angular_tolerance,
    )
    part_name = name or out.stem or "part"

    source_step_bytes: bytes | None = None
    if embed_step:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_step = Path(tmp_dir) / "source.step"
            export_step(solid, tmp_step, intent=validated_intent)
            source_step_bytes = tmp_step.read_bytes()

    archive_bytes, _meta = pack_3mf_bytes(
        [(vertices, triangles, part_name, color, solid.bounding_box())],
        intent=validated_intent,
        source_step_bytes=source_step_bytes,
    )
    out.write_bytes(archive_bytes)
    return out


def export_stl(
    solid: Solid,
    path: str | Path,
    *,
    tolerance: float = 0.03,
    angular_tolerance: float = 0.1,
    ascii: bool = False,
) -> Path:
    """Tessellate *solid* and write an STL mesh (binary by default)."""
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.StlAPI import StlAPI_Writer

    from vibe_cading.geometry.solid import GeometryError

    if solid.is_empty:
        raise ValueError("Cannot export empty Solid to STL")

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)

    _silence_occt_messenger()
    shape = solid.to_ocp()
    BRepMesh_IncrementalMesh(shape, float(tolerance), True, float(angular_tolerance), True)

    writer = StlAPI_Writer()
    writer.ASCIIMode = bool(ascii)
    ok = writer.Write(shape, str(out))
    if not ok:
        raise GeometryError(f"StlAPI_Writer.Write failed for {out}")
    return out


def import_step(path: str | Path) -> Solid:
    """Import a ``.step`` / ``.stp`` file in millimetres into a :class:`Solid`."""
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_Reader

    from vibe_cading.geometry.solid import GeometryError, Solid

    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"STEP file not found: {src}")

    _silence_occt_messenger()
    Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")

    reader = STEPControl_Reader()
    status = reader.ReadFile(str(src))
    if status != IFSelect_RetDone:
        raise GeometryError(f"STEPControl_Reader.ReadFile failed for {src} (status={status})")

    transferred = reader.TransferRoots()
    if transferred <= 0:
        raise GeometryError(f"STEPControl_Reader transferred 0 roots from {src}")

    shape = reader.OneShape()
    if shape is None or shape.IsNull():
        raise GeometryError(f"STEP file produced a null shape: {src}")

    solid = Solid(shape)
    if solid.is_empty:
        raise GeometryError(f"STEP file contains no geometry: {src}")
    return solid
