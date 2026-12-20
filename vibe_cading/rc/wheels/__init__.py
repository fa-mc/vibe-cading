# SPDX-License-Identifier: Apache-2.0

"""Parametric RC wheel generator package (basher 2-piece & scale 3-piece, lazy-loaded)."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vibe_cading.rc.wheels.assembly import RcWheel, assemble
    from vibe_cading.rc.wheels.core import WheelCore
    from vibe_cading.rc.wheels.faces import (
        WHEEL_FACEPLATES,
        WHEEL_FACES,
        MeshFaceplate,
        MonsterBeetleFace,
        MonsterBeetleFaceplate,
        WheelFace,
        WheelFaceplate,
        resolve_wheel_face,
        resolve_wheel_faceplate,
    )
    from vibe_cading.rc.wheels.hub import WheelHub
    from vibe_cading.rc.wheels.hub_interfaces import (
        HUB_INTERFACES,
        Basher5BoltInterface,
        Basher6BoltInterface,
        HubInterface,
        HubInterfaceSpec,
        SlwInterface,
        resolve_hub_interface,
    )
    from vibe_cading.rc.wheels.modular_assembly import (
        ModularRcWheel,
        assemble as assemble_modular,
    )
    from vibe_cading.rc.wheels.rim import WheelRim
    from vibe_cading.rc.wheels.specs import (
        WHEEL_PRESETS,
        WheelSpec,
        resolve_wheel_spec,
        validate_spec_with_hub,
    )

_EXPORTS: dict[str, tuple[str, str]] = {
    "Basher5BoltInterface": ("vibe_cading.rc.wheels.hub_interfaces", "Basher5BoltInterface"),
    "Basher6BoltInterface": ("vibe_cading.rc.wheels.hub_interfaces", "Basher6BoltInterface"),
    "HUB_INTERFACES": ("vibe_cading.rc.wheels.hub_interfaces", "HUB_INTERFACES"),
    "HubInterface": ("vibe_cading.rc.wheels.hub_interfaces", "HubInterface"),
    "HubInterfaceSpec": ("vibe_cading.rc.wheels.hub_interfaces", "HubInterfaceSpec"),
    "MeshFaceplate": ("vibe_cading.rc.wheels.faces.mesh", "MeshFaceplate"),
    "ModularRcWheel": ("vibe_cading.rc.wheels.modular_assembly", "ModularRcWheel"),
    "MonsterBeetleFace": ("vibe_cading.rc.wheels.faces.monster_beetle", "MonsterBeetleFace"),
    "MonsterBeetleFaceplate": ("vibe_cading.rc.wheels.faces.monster_beetle", "MonsterBeetleFaceplate"),
    "RcWheel": ("vibe_cading.rc.wheels.assembly", "RcWheel"),
    "SlwInterface": ("vibe_cading.rc.wheels.hub_interfaces", "SlwInterface"),
    "WHEEL_FACEPLATES": ("vibe_cading.rc.wheels.faces", "WHEEL_FACEPLATES"),
    "WHEEL_FACES": ("vibe_cading.rc.wheels.faces", "WHEEL_FACES"),
    "WHEEL_PRESETS": ("vibe_cading.rc.wheels.specs", "WHEEL_PRESETS"),
    "WheelCore": ("vibe_cading.rc.wheels.core", "WheelCore"),
    "WheelFace": ("vibe_cading.rc.wheels.faces.protocol", "WheelFace"),
    "WheelFaceplate": ("vibe_cading.rc.wheels.faces.protocol", "WheelFaceplate"),
    "WheelHub": ("vibe_cading.rc.wheels.hub", "WheelHub"),
    "WheelRim": ("vibe_cading.rc.wheels.rim", "WheelRim"),
    "WheelSpec": ("vibe_cading.rc.wheels.specs", "WheelSpec"),
    "assemble": ("vibe_cading.rc.wheels.assembly", "assemble"),
    "assemble_modular": ("vibe_cading.rc.wheels.modular_assembly", "assemble"),
    "resolve_hub_interface": ("vibe_cading.rc.wheels.hub_interfaces", "resolve_hub_interface"),
    "resolve_wheel_face": ("vibe_cading.rc.wheels.faces", "resolve_wheel_face"),
    "resolve_wheel_faceplate": ("vibe_cading.rc.wheels.faces", "resolve_wheel_faceplate"),
    "resolve_wheel_spec": ("vibe_cading.rc.wheels.specs", "resolve_wheel_spec"),
    "validate_spec_with_hub": ("vibe_cading.rc.wheels.specs", "validate_spec_with_hub"),
}

__all__ = [
    "Basher5BoltInterface",
    "Basher6BoltInterface",
    "HUB_INTERFACES",
    "HubInterface",
    "HubInterfaceSpec",
    "MeshFaceplate",
    "ModularRcWheel",
    "MonsterBeetleFace",
    "MonsterBeetleFaceplate",
    "RcWheel",
    "SlwInterface",
    "WHEEL_FACEPLATES",
    "WHEEL_FACES",
    "WHEEL_PRESETS",
    "WheelCore",
    "WheelFace",
    "WheelFaceplate",
    "WheelHub",
    "WheelRim",
    "WheelSpec",
    "assemble",
    "assemble_modular",
    "resolve_hub_interface",
    "resolve_wheel_face",
    "resolve_wheel_faceplate",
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
