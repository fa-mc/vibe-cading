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

"""Interchangeable RC wheel face styles and registry (lazy-loaded)."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vibe_cading.print_settings import ProfileSpec
    from vibe_cading.rc.wheels.faces.monster_beetle import MonsterBeetleFace
    from vibe_cading.rc.wheels.faces.protocol import WheelFace
    from vibe_cading.rc.wheels.hub_interfaces import HubInterface
    from vibe_cading.rc.wheels.specs import WheelSpec


def _get_wheel_faces() -> dict[str, Callable[..., WheelFace]]:
    """Lazily populate and return the wheel-face registry."""
    existing = globals().get("WHEEL_FACES")
    if existing is not None:
        return existing
    mod = importlib.import_module("vibe_cading.rc.wheels.faces.monster_beetle")
    faces: dict[str, Callable[..., WheelFace]] = {
        "monster_beetle": mod.MonsterBeetleFace,
    }
    globals()["WHEEL_FACES"] = faces
    return faces


def resolve_wheel_face(
    face: str | WheelFace,
    spec: WheelSpec,
    hub_interface: HubInterface,
    profile: ProfileSpec = None,
) -> WheelFace:
    """Resolve a face registry name or validate a pre-built :class:`WheelFace`."""
    if isinstance(face, str):
        wheel_faces = _get_wheel_faces()
        key = face.lower()
        if key not in wheel_faces:
            raise ValueError(
                f"Unknown wheel face {face!r}. "
                f"Available: {sorted(wheel_faces.keys())}"
            )
        return wheel_faces[key](
            spec=spec,
            hub_interface=hub_interface,
            profile=profile,
        )
    from vibe_cading.rc.wheels.faces.protocol import WheelFace

    if not isinstance(face, WheelFace):
        raise TypeError(
            f"face must be a registry name or WheelFace implementation "
            f"(got {type(face).__name__})"
        )
    if face.spec != spec:
        raise ValueError(
            "Passed WheelFace instance was built for a different WheelSpec "
            "than the assembly"
        )
    if face.hub_interface.name != hub_interface.name:
        raise ValueError(
            f"Passed WheelFace uses hub_interface {face.hub_interface.name!r}, "
            f"expected {hub_interface.name!r}"
        )
    return face


__all__ = [
    "MonsterBeetleFace",
    "WHEEL_FACES",
    "WheelFace",
    "resolve_wheel_face",
]


def __getattr__(name: str) -> Any:
    if name == "WHEEL_FACES":
        return _get_wheel_faces()
    if name == "MonsterBeetleFace":
        mod = importlib.import_module("vibe_cading.rc.wheels.faces.monster_beetle")
        val = mod.MonsterBeetleFace
        globals()["MonsterBeetleFace"] = val
        return val
    if name == "WheelFace":
        mod = importlib.import_module("vibe_cading.rc.wheels.faces.protocol")
        val = mod.WheelFace
        globals()["WheelFace"] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
