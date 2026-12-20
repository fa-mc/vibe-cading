# SPDX-License-Identifier: Apache-2.0

"""Shared lazy-import helper for native ``build123d`` model modules.

Deliberately defines zero classes so ``engine_api.json`` stays unaffected and
imports zero CAD kernels at module load time.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import sys
from typing import Any


def _cadquery_ocp_present() -> bool:
    """Return True if ``cadquery`` or ``cadquery-ocp`` appears installed/loaded."""
    if "cadquery" in sys.modules:
        return True
    try:
        if importlib.util.find_spec("cadquery") is not None:
            return True
    except (ImportError, ValueError):
        pass
    try:
        importlib.metadata.distribution("cadquery-ocp")
        return True
    except importlib.metadata.PackageNotFoundError:
        return False


def require_build123d(owner: str = "This component") -> Any:
    """Lazily import and return the ``build123d`` module.

    Raises an actionable ``ImportError`` naming *owner* when the optional
    ``build123d`` backend is not installed. When ``cadquery`` /
    ``cadquery-ocp`` is present, recommends the non-clobbering dual-backend
    ``--no-deps`` command so ``cadquery-ocp-novtk`` does not overwrite ``OCP``.
    """
    try:
        import build123d as bd
    except ImportError as exc:
        if _cadquery_ocp_present():
            raise ImportError(
                f"{owner} requires the 'build123d' backend. CadQuery / cadquery-ocp "
                "is installed — install build123d without replacing OCP via: "
                "pip install --no-deps build123d==0.12.0 && "
                "pip install -r requirements-ci-build123d-deps.txt (see README.md)."
            ) from exc
        raise ImportError(
            f"{owner} requires the 'build123d' backend. "
            "Install it with: pip install 'build123d>=0.12,<1.0'"
        ) from exc
    return bd
