# SPDX-License-Identifier: Apache-2.0

"""Opt-in structural protocol and inspection helper for Platform-ready Designs.

Pure stdlib (zero CAD kernel imports).
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from vibe_cading.design.schema import DesignSpec


@runtime_checkable
class DesignProtocol(Protocol):
    """Structural contract for classes exposing declarative Platform Design metadata."""

    DESIGN: DesignSpec


def get_design_spec(target: Any) -> DesignSpec | None:
    """Return the validated :class:`DesignSpec` from *target*, or ``None`` if absent.

    Checks a class/instance ``DESIGN`` attribute first, then a callable
    ``design_spec()`` hook. Raises :class:`TypeError` if either is present but
    does not yield a :class:`DesignSpec`.
    """
    raw = getattr(target, "DESIGN", None)
    if raw is not None:
        if not isinstance(raw, DesignSpec):
            raise TypeError(
                f"{target!r}.DESIGN must be a DesignSpec, got {type(raw).__name__}"
            )
        return raw

    spec_fn = getattr(target, "design_spec", None)
    if callable(spec_fn):
        spec = spec_fn()
        if not isinstance(spec, DesignSpec):
            raise TypeError(
                f"{target!r}.design_spec() must return a DesignSpec, got {type(spec).__name__}"
            )
        return spec

    return None
