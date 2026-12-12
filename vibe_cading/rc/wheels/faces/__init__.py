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

"""Interchangeable RC wheel face styles and registry."""

from __future__ import annotations

from collections.abc import Callable

from vibe_cading.print_settings import ToleranceProfile
from vibe_cading.rc.wheels.faces.monster_beetle import MonsterBeetleFace
from vibe_cading.rc.wheels.faces.protocol import WheelFace
from vibe_cading.rc.wheels.hub_interfaces import HubInterface
from vibe_cading.rc.wheels.specs import WheelSpec

WHEEL_FACES: dict[str, Callable[..., WheelFace]] = {
    "monster_beetle": MonsterBeetleFace,
}


def resolve_wheel_face(
    face: str | WheelFace,
    spec: WheelSpec,
    hub_interface: HubInterface,
    profile: ToleranceProfile | str | None = None,
) -> WheelFace:
    """Resolve a face registry name or validate a pre-built :class:`WheelFace`."""
    if isinstance(face, str):
        key = face.lower()
        if key not in WHEEL_FACES:
            raise ValueError(
                f"Unknown wheel face {face!r}. "
                f"Available: {sorted(WHEEL_FACES.keys())}"
            )
        return WHEEL_FACES[key](
            spec=spec,
            hub_interface=hub_interface,
            profile=profile,
        )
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
