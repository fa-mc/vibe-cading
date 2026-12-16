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

"""Parametric 2-piece RC wheel generator package (lazy-loaded)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vibe_cading.rc.wheels.assembly import RcWheel, assemble
    from vibe_cading.rc.wheels.faces import (
        WHEEL_FACES,
        MonsterBeetleFace,
        WheelFace,
        resolve_wheel_face,
    )
    from vibe_cading.rc.wheels.hub import WheelHub
    from vibe_cading.rc.wheels.hub_interfaces import (
        HUB_INTERFACES,
        Basher6BoltInterface,
        HubInterface,
        HubInterfaceSpec,
        SlwInterface,
        resolve_hub_interface,
    )
    from vibe_cading.rc.wheels.rim import WheelRim
    from vibe_cading.rc.wheels.specs import (
        WHEEL_PRESETS,
        WheelSpec,
        resolve_wheel_spec,
        validate_spec_with_hub,
    )

_EXPORTS: dict[str, tuple[str, str]] = {
    "Basher6BoltInterface": ("vibe_cading.rc.wheels.hub_interfaces", "Basher6BoltInterface"),
    "HUB_INTERFACES": ("vibe_cading.rc.wheels.hub_interfaces", "HUB_INTERFACES"),
    "HubInterface": ("vibe_cading.rc.wheels.hub_interfaces", "HubInterface"),
    "HubInterfaceSpec": ("vibe_cading.rc.wheels.hub_interfaces", "HubInterfaceSpec"),
    "MonsterBeetleFace": ("vibe_cading.rc.wheels.faces.monster_beetle", "MonsterBeetleFace"),
    "RcWheel": ("vibe_cading.rc.wheels.assembly", "RcWheel"),
    "SlwInterface": ("vibe_cading.rc.wheels.hub_interfaces", "SlwInterface"),
    "WHEEL_FACES": ("vibe_cading.rc.wheels.faces", "WHEEL_FACES"),
    "WHEEL_PRESETS": ("vibe_cading.rc.wheels.specs", "WHEEL_PRESETS"),
    "WheelFace": ("vibe_cading.rc.wheels.faces.protocol", "WheelFace"),
    "WheelHub": ("vibe_cading.rc.wheels.hub", "WheelHub"),
    "WheelRim": ("vibe_cading.rc.wheels.rim", "WheelRim"),
    "WheelSpec": ("vibe_cading.rc.wheels.specs", "WheelSpec"),
    "assemble": ("vibe_cading.rc.wheels.assembly", "assemble"),
    "resolve_hub_interface": ("vibe_cading.rc.wheels.hub_interfaces", "resolve_hub_interface"),
    "resolve_wheel_face": ("vibe_cading.rc.wheels.faces", "resolve_wheel_face"),
    "resolve_wheel_spec": ("vibe_cading.rc.wheels.specs", "resolve_wheel_spec"),
    "validate_spec_with_hub": ("vibe_cading.rc.wheels.specs", "validate_spec_with_hub"),
}

__all__ = [
    "Basher6BoltInterface",
    "HUB_INTERFACES",
    "HubInterface",
    "HubInterfaceSpec",
    "MonsterBeetleFace",
    "RcWheel",
    "SlwInterface",
    "WHEEL_FACES",
    "WHEEL_PRESETS",
    "WheelFace",
    "WheelHub",
    "WheelRim",
    "WheelSpec",
    "assemble",
    "resolve_hub_interface",
    "resolve_wheel_face",
    "resolve_wheel_spec",
    "validate_spec_with_hub",
]


def __getattr__(name: str) -> Any:
    if name in _EXPORTS:
        mod_path, attr = _EXPORTS[name]
        val = getattr(importlib.import_module(mod_path), attr)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
