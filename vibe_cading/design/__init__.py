# SPDX-License-Identifier: Apache-2.0

"""Zero-kernel Design Contract subpackage (PEP 562 lazy exports)."""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "AssetRef": ("vibe_cading.design.schema", "AssetRef"),
    "CalloutAnchor": ("vibe_cading.design.schema", "CalloutAnchor"),
    "DesignMeta": ("vibe_cading.design.schema", "DesignMeta"),
    "DesignSpec": ("vibe_cading.design.schema", "DesignSpec"),
    "ParamSpec": ("vibe_cading.design.schema", "ParamSpec"),
    "ParamValidationError": ("vibe_cading.design.schema", "ParamValidationError"),
    "PresetSpec": ("vibe_cading.design.schema", "PresetSpec"),
    "AssetError": ("vibe_cading.design.assets", "AssetError"),
    "AssetIntegrityError": ("vibe_cading.design.assets", "AssetIntegrityError"),
    "AssetPathError": ("vibe_cading.design.assets", "AssetPathError"),
    "AssetResolver": ("vibe_cading.design.assets", "AssetResolver"),
    "MissingAssetError": ("vibe_cading.design.assets", "MissingAssetError"),
    "DesignProtocol": ("vibe_cading.design.protocol", "DesignProtocol"),
    "get_design_spec": ("vibe_cading.design.protocol", "get_design_spec"),
}

__all__ = sorted(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    if name in _EXPORTS:
        mod_name, attr_name = _EXPORTS[name]
        mod = importlib.import_module(mod_name)
        val = getattr(mod, attr_name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + __all__)
