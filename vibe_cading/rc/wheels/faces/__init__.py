# SPDX-License-Identifier: Apache-2.0

"""Interchangeable RC wheel face & modular faceplate styles and registries (lazy-loaded)."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vibe_cading.print_settings import ProfileSpec
    from vibe_cading.rc.wheels.faces.mesh import MeshFaceplate
    from vibe_cading.rc.wheels.faces.monster_beetle import (
        MonsterBeetleFace,
        MonsterBeetleFaceplate,
    )
    from vibe_cading.rc.wheels.faces.protocol import WheelFace, WheelFaceplate
    from vibe_cading.rc.wheels.hub_interfaces import HubInterface
    from vibe_cading.rc.wheels.specs import WheelSpec


def _get_wheel_faces() -> dict[str, Callable[..., WheelFace]]:
    """Lazily populate and return the monolithic basher wheel-face registry."""
    existing = globals().get("WHEEL_FACES")
    if existing is not None:
        return existing
    mod = importlib.import_module("vibe_cading.rc.wheels.faces.monster_beetle")
    faces: dict[str, Callable[..., WheelFace]] = {
        "monster_beetle": mod.MonsterBeetleFace,
    }
    globals()["WHEEL_FACES"] = faces
    return faces


def _get_wheel_faceplates() -> dict[str, Callable[..., WheelFaceplate]]:
    """Lazily populate and return the modular scale wheel-faceplate registry."""
    existing = globals().get("WHEEL_FACEPLATES")
    if existing is not None:
        return existing
    mesh_mod = importlib.import_module("vibe_cading.rc.wheels.faces.mesh")
    mb_mod = importlib.import_module("vibe_cading.rc.wheels.faces.monster_beetle")
    faceplates: dict[str, Callable[..., WheelFaceplate]] = {
        "mesh": mesh_mod.MeshFaceplate,
        "monster_beetle": mb_mod.MonsterBeetleFaceplate,
    }
    globals()["WHEEL_FACEPLATES"] = faceplates
    return faceplates


def resolve_wheel_face(
    face: str | WheelFace,
    spec: WheelSpec,
    hub_interface: HubInterface,
    profile: ProfileSpec = None,
) -> WheelFace:
    """Resolve a basher face registry name or validate a pre-built :class:`WheelFace`."""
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


def resolve_wheel_faceplate(
    faceplate: str | WheelFaceplate,
    spec: WheelSpec,
    hub_interface: HubInterface,
    center_hole: bool | None = None,
    profile: ProfileSpec = None,
) -> WheelFaceplate:
    """Resolve a faceplate registry name or validate a pre-built :class:`WheelFaceplate`."""
    if isinstance(faceplate, str):
        registry = _get_wheel_faceplates()
        key = faceplate.lower()
        if key not in registry:
            raise ValueError(
                f"Unknown wheel faceplate {faceplate!r}. "
                f"Available: {sorted(registry.keys())}"
            )
        resolved_center_hole = True if center_hole is None else bool(center_hole)
        return registry[key](
            spec=spec,
            hub_interface=hub_interface,
            center_hole=resolved_center_hole,
            profile=profile,
        )

    from vibe_cading.rc.wheels.faces.protocol import WheelFaceplate

    if not isinstance(faceplate, WheelFaceplate):
        raise TypeError(
            f"faceplate must be a registry name or WheelFaceplate implementation "
            f"(got {type(faceplate).__name__})"
        )
    if faceplate.spec != spec:
        raise ValueError(
            "Passed WheelFaceplate instance was built for a different WheelSpec "
            "than the assembly"
        )
    if faceplate.hub_interface.name != hub_interface.name:
        raise ValueError(
            f"Passed WheelFaceplate uses hub_interface {faceplate.hub_interface.name!r}, "
            f"expected {hub_interface.name!r}"
        )
    if center_hole is not None and bool(center_hole) != faceplate.center_hole:
        raise ValueError(
            f"Passed WheelFaceplate has center_hole={faceplate.center_hole!r}, "
            f"conflicting with center_hole={center_hole!r}"
        )
    return faceplate


__all__ = [
    "MeshFaceplate",
    "MonsterBeetleFace",
    "MonsterBeetleFaceplate",
    "WHEEL_FACEPLATES",
    "WHEEL_FACES",
    "WheelFace",
    "WheelFaceplate",
    "resolve_wheel_face",
    "resolve_wheel_faceplate",
]


def __getattr__(name: str) -> Any:
    if name == "WHEEL_FACES":
        return _get_wheel_faces()
    if name == "WHEEL_FACEPLATES":
        return _get_wheel_faceplates()
    if name == "MeshFaceplate":
        mod = importlib.import_module("vibe_cading.rc.wheels.faces.mesh")
        val = mod.MeshFaceplate
        globals()["MeshFaceplate"] = val
        return val
    if name == "MonsterBeetleFace":
        mod = importlib.import_module("vibe_cading.rc.wheels.faces.monster_beetle")
        val = mod.MonsterBeetleFace
        globals()["MonsterBeetleFace"] = val
        return val
    if name == "MonsterBeetleFaceplate":
        mod = importlib.import_module("vibe_cading.rc.wheels.faces.monster_beetle")
        val = mod.MonsterBeetleFaceplate
        globals()["MonsterBeetleFaceplate"] = val
        return val
    if name == "WheelFace":
        mod = importlib.import_module("vibe_cading.rc.wheels.faces.protocol")
        val = mod.WheelFace
        globals()["WheelFace"] = val
        return val
    if name == "WheelFaceplate":
        mod = importlib.import_module("vibe_cading.rc.wheels.faces.protocol")
        val = mod.WheelFaceplate
        globals()["WheelFaceplate"] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
