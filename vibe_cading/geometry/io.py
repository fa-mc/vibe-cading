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

"""Pure-OCP STEP and STL import/export helpers."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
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


def export_step(solid: Solid, path: str | Path) -> Path:
    """Write *solid* to an AP214 STEP file in millimetres, creating parent dirs."""
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    from vibe_cading.geometry.solid import GeometryError

    if solid.is_empty:
        raise ValueError("Cannot export empty Solid to STEP")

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
