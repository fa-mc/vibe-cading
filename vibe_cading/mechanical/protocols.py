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
