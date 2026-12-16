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

"""Shared STEP-analysis and pure-OCP geometry helpers for ``vibe_cading.tools``.

Provides backend-neutral STEP loading (:func:`load_step` returning a
:class:`LoadedStep` ``NamedTuple``), native-to-:class:`Solid` normalization
(:func:`as_solid`, plus compatibility alias :data:`as_shape`), extrinsic XYZ
rotation (:func:`rotate_xyz`), and OCP vector/face-area helpers (:func:`vec3`,
:func:`face_area`).

Imports zero ``cadquery``, ``build123d``, or ``OCP`` packages at module load
time; ``OCP`` is imported lazily inside functions that inspect raw OCCT handles.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

if TYPE_CHECKING:
    from vibe_cading.geometry import Solid


class StepLoadError(OSError):
    """Raised by :func:`load_step` on missing / empty / invalid STEP files.

    Subclass of :class:`OSError` (not :class:`RuntimeError`) so that
    consumers' broad ``except OSError:`` blocks catch this error cleanly.
    """


class LoadedStep(NamedTuple):
    """Pair returned by :func:`load_step` so consumers reach ``Solid`` or raw OCP.

    Kept as a :class:`typing.NamedTuple` so AST contract extraction leaves
    ``engine_api.json`` unchanged.
    """

    solid: Solid
    occ_compound: Any


def load_step(path: str | Path) -> LoadedStep:
    """Load a STEP file via pure OCP and return a :class:`LoadedStep`."""
    from vibe_cading.geometry import GeometryError, import_step

    p = Path(path)
    try:
        solid = import_step(p)
    except (FileNotFoundError, GeometryError, ValueError, OSError) as exc:
        raise StepLoadError(f"Failed to load STEP file {p}: {exc}") from exc

    return LoadedStep(solid=solid, occ_compound=solid.to_ocp())


def vec3(gp_obj: Any) -> dict[str, float]:
    """Convert an OCP ``gp_Pnt`` / ``gp_Dir`` / ``gp_Vec`` to ``{x, y, z}``.

    Each component is rounded to 4 decimals, preserving the historical CLI JSON
    precision contract.
    """
    return {
        "x": round(gp_obj.X(), 4),
        "y": round(gp_obj.Y(), 4),
        "z": round(gp_obj.Z(), 4),
    }


def as_solid(obj: Any, label: str = "shape") -> Solid:
    """Normalize a :class:`Solid`, native backend handle, or ``TopoDS_Shape``."""
    from vibe_cading.geometry import Solid

    if isinstance(obj, Solid):
        return obj
    return Solid.from_native(obj)


# Compatibility alias for external callers importing ``as_shape``.
as_shape = as_solid


def rotate_xyz(solid: Any, angles_deg: tuple[float, float, float]) -> Solid:
    """Apply extrinsic ``(rx, ry, rz)`` degree rotations around world X, Y, Z."""
    rx, ry, rz = angles_deg
    obj = as_solid(solid, label="rotate_xyz")
    if rx:
        obj = obj.rotate("X", float(rx))
    if ry:
        obj = obj.rotate("Y", float(ry))
    if rz:
        obj = obj.rotate("Z", float(rz))
    return obj


def face_area(occ_face: Any) -> float:
    """Un-rounded surface area (mm²) of an OCC ``TopoDS_Face``."""
    import OCP.BRepGProp as bgp
    import OCP.GProp as gprop

    props = gprop.GProp_GProps()
    bgp.BRepGProp.SurfaceProperties_s(occ_face, props)
    return float(props.Mass())
