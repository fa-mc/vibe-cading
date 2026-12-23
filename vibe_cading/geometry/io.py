# SPDX-License-Identifier: Apache-2.0

"""Pure-OCP STEP, STL, and 3MF import/export helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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


def tessellate_solid_parts(
    solid: Solid,
    *,
    tolerance: float = 0.03,
    angular_tolerance: float = 0.1,
    name: str = "part",
    color: tuple[float, float, float] | None = None,
    body_names: Sequence[str] | None = None,
    body_colors: Sequence[tuple[float, float, float] | None] | None = None,
) -> list[
    tuple[
        list[tuple[float, float, float]],
        list[tuple[int, int, int]],
        str,
        tuple[float, float, float] | None,
        Any,
    ]
]:
    """Tessellate *solid* into 3MF/GLB part entries, splitting multi-solid compounds.

    When ``solid.solid_count > 1``, each sub-solid from :meth:`Solid.solids`
    is tessellated into its own named entry (using *body_names* when lengths
    match, otherwise ``<name>_1``, ``<name>_2``, ...). Single-solid shapes
    produce one entry named ``body_names[0]`` when ``len(body_names) == 1``,
    otherwise *name*.

    Emits a :class:`UserWarning` when non-empty *body_names* disagrees with
    the compound's solid count or when any sub-solid tessellates empty and is
    skipped. Optional *body_colors* assigns per-body ``(r, g, b)`` colors by
    index, falling back to *color*.
    """
    import warnings

    sub_solids = solid.solids() if solid.solid_count > 1 else ()
    if len(sub_solids) > 1:
        has_declared_names = body_names is not None and len(body_names) > 0
        if has_declared_names and body_names is not None and len(body_names) != len(sub_solids):
            warnings.warn(
                f"Declared part.bodies count ({len(body_names)}) does not match "
                f"solid_count ({len(sub_solids)}) for {name!r}; falling back to "
                f"sequential body names ({name}_1, ...). Ensure Solid.solids() "
                "iteration order and count match intent.part.bodies.",
                UserWarning,
                stacklevel=2,
            )
            use_declared = False
        else:
            use_declared = has_declared_names

        parts = []
        skipped_indices: list[int] = []
        for idx, sub in enumerate(sub_solids):
            verts, tris = sub.tessellate(
                tolerance=tolerance,
                angular_tolerance=angular_tolerance,
            )
            if not verts or not tris:
                skipped_indices.append(idx)
                continue
            b_name = (
                str(body_names[idx])
                if use_declared and body_names is not None
                else f"{name}_{idx + 1}"
            )
            b_color = (
                body_colors[idx]
                if body_colors is not None
                and idx < len(body_colors)
                and body_colors[idx] is not None
                else color
            )
            parts.append((verts, tris, b_name, b_color, sub.bounding_box()))
        if skipped_indices:
            warnings.warn(
                f"Skipped {len(skipped_indices)} empty sub-solid(s) at index(es) "
                f"{skipped_indices} while tessellating {name!r} "
                f"(exported {len(parts)} of {len(sub_solids)} solids).",
                UserWarning,
                stacklevel=2,
            )
        if parts:
            return parts

    if len(sub_solids) <= 1 and body_names is not None and len(body_names) > 1:
        warnings.warn(
            f"Declared part.bodies count ({len(body_names)}) does not match "
            f"solid_count ({solid.solid_count}) for {name!r}; exporting single "
            f"mesh named {name!r}.",
            UserWarning,
            stacklevel=2,
        )

    part_name = (
        str(body_names[0])
        if body_names is not None and len(body_names) == 1
        else name
    )
    part_color = (
        body_colors[0]
        if body_colors is not None and len(body_colors) >= 1 and body_colors[0] is not None
        else color
    )
    vertices, triangles = solid.tessellate(
        tolerance=tolerance,
        angular_tolerance=angular_tolerance,
    )
    return [(vertices, triangles, part_name, part_color, solid.bounding_box())]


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
    group_components: bool = True,
    source_step_bytes: bytes | None = None,
) -> Path:
    """Tessellate *solid* and write a Z-up mm ``.3mf`` archive.

    Multi-solid compounds (``solid.solid_count > 1``) are split into separate
    named ``<object>`` meshes (matching ``intent.part.bodies[i].name`` when
    aligned) and grouped under a 3MF Core ``<components>`` assembly when
    *group_components* is ``True``.

    When *intent* is provided, embeds ``Metadata/manufacturing_intent.json``.
    When *embed_step* is ``True`` (or *source_step_bytes* is supplied), embeds
    the B-Rep STEP geometry at ``Metadata/source.step`` and sets
    ``geometry_ref.source_sha256`` in the 3MF intent copy to the SHA-256 of
    ``Metadata/source.step`` whenever ``intent.geometry_ref`` is present.
    """
    import hashlib
    import tempfile
    from dataclasses import replace

    from vibe_cading.geometry.threemf import pack_3mf_bytes

    if solid.is_empty:
        raise ValueError("Cannot export empty Solid to 3MF")

    validated_intent = None
    if intent is not None:
        from vibe_cading.design.intent import coerce_intent

        validated_intent = coerce_intent(intent)

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    part_name = name or out.stem or "part"

    body_names = (
        tuple(b.name for b in validated_intent.part.bodies)
        if validated_intent is not None and validated_intent.part.bodies
        else None
    )
    parts = tessellate_solid_parts(
        solid,
        tolerance=tolerance,
        angular_tolerance=angular_tolerance,
        name=part_name,
        color=color,
        body_names=body_names,
    )

    step_bytes: bytes | None = (
        bytes(source_step_bytes) if source_step_bytes is not None else None
    )
    if embed_step and step_bytes is None:
        step_intent = validated_intent
        if (
            step_intent is not None
            and step_intent.geometry_ref is not None
            and step_intent.geometry_ref.source_sha256 is not None
        ):
            step_intent = replace(
                step_intent,
                geometry_ref=replace(step_intent.geometry_ref, source_sha256=None),
            )
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_step = Path(tmp_dir) / "source.step"
            export_step(solid, tmp_step, intent=step_intent)
            step_bytes = tmp_step.read_bytes()

    threemf_intent = validated_intent
    if (
        step_bytes is not None
        and threemf_intent is not None
        and threemf_intent.geometry_ref is not None
    ):
        step_sha = hashlib.sha256(step_bytes).hexdigest()
        threemf_intent = replace(
            threemf_intent,
            geometry_ref=replace(threemf_intent.geometry_ref, source_sha256=step_sha),
        )

    archive_bytes, _meta = pack_3mf_bytes(
        parts,
        intent=threemf_intent,
        source_step_bytes=step_bytes,
        group_components=group_components,
        assembly_name=part_name,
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
