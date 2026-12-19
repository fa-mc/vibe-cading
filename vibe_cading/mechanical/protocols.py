# SPDX-License-Identifier: Apache-2.0

"""Backwards-compatible re-exports of canonical protocols from :mod:`vibe_cading.protocols`."""

from __future__ import annotations

from vibe_cading.protocols import (
    AssemblyPiece,
    ColorSpec,
    CutterProtocol,
    PartProtocol,
)

__all__ = [
    "AssemblyPiece",
    "ColorSpec",
    "CutterProtocol",
    "PartProtocol",
]
