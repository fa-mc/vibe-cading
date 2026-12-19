# SPDX-License-Identifier: Apache-2.0

"""Offline local-root asset resolution with symlink containment and SHA-256 verification.

Pure stdlib (zero network I/O, zero CAD kernel imports).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping, Sequence
from pathlib import Path

from vibe_cading.design.schema import AssetRef

_HASH_CHUNK_BYTES = 65536


class AssetError(ValueError):
    """Base error raised by :class:`AssetResolver` with a structured manifest code."""

    code: str = "ASSET_PATH_ERROR"

    def __init__(self, message: str, *, asset_id: str | None = None) -> None:
        super().__init__(message)
        self.asset_id: str | None = asset_id


class MissingAssetError(AssetError):
    """Declared asset is missing from the asset mapping or does not exist on disk."""

    code = "MISSING_ASSET"


class AssetPathError(AssetError):
    """Asset path violates local-root containment, is a URL/URI, blank, or not a regular file."""

    code = "ASSET_PATH_ERROR"


class AssetIntegrityError(AssetError):
    """Asset file size or SHA-256 digest does not match its declared :class:`AssetRef`."""

    code = "ASSET_HASH_MISMATCH"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(_HASH_CHUNK_BYTES)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class AssetResolver:
    """Resolve declared :class:`AssetRef` entries strictly inside *allowed_roots*."""

    def __init__(
        self,
        mapping: Mapping[str, Path | str],
        allowed_roots: Sequence[Path | str],
    ) -> None:
        if not allowed_roots:
            raise AssetPathError("AssetResolver requires at least one allowed_roots directory")
        self._mapping: dict[str, str] = {str(k): str(v) for k, v in mapping.items()}
        self._allowed_roots: tuple[Path, ...] = tuple(
            Path(os.path.realpath(str(root))) for root in allowed_roots
        )

    @property
    def allowed_roots(self) -> tuple[Path, ...]:
        return self._allowed_roots

    def resolve(self, asset_ref: AssetRef) -> Path:
        """Resolve, contain-check, size-check, and SHA-256-verify *asset_ref*."""
        if asset_ref.id not in self._mapping:
            raise MissingAssetError(
                f"Asset {asset_ref.id!r} missing from assets mapping",
                asset_id=asset_ref.id,
            )

        raw = self._mapping[asset_ref.id]
        if not isinstance(raw, str) or not raw.strip():
            raise AssetPathError(
                f"Asset {asset_ref.id!r} path must be a non-empty local path",
                asset_id=asset_ref.id,
            )
        lowered = raw.strip().lower()
        if "://" in raw or lowered.startswith("file:"):
            raise AssetPathError(
                f"Asset {asset_ref.id!r} rejects URL/URI path: {raw!r}",
                asset_id=asset_ref.id,
            )

        candidate = Path(raw)
        resolved = self._resolve_contained(asset_ref.id, candidate)

        if not resolved.is_file():
            raise AssetPathError(
                f"Asset {asset_ref.id!r} does not point to a regular file: {resolved}",
                asset_id=asset_ref.id,
            )

        if asset_ref.size_bytes is not None:
            actual_size = resolved.stat().st_size
            if actual_size != asset_ref.size_bytes:
                raise AssetIntegrityError(
                    f"Asset {asset_ref.id!r} size mismatch: expected {asset_ref.size_bytes} bytes, "
                    f"got {actual_size}",
                    asset_id=asset_ref.id,
                )

        actual_sha = _sha256_file(resolved)
        if actual_sha != asset_ref.sha256:
            raise AssetIntegrityError(
                f"Asset {asset_ref.id!r} SHA-256 mismatch: expected {asset_ref.sha256}, "
                f"got {actual_sha}",
                asset_id=asset_ref.id,
            )

        return resolved

    def _resolve_contained(self, asset_id: str, candidate: Path) -> Path:
        if candidate.is_absolute():
            real_path = Path(os.path.realpath(str(candidate)))
            if not any(real_path.is_relative_to(root) for root in self._allowed_roots):
                raise AssetPathError(
                    f"Asset {asset_id!r} path {candidate} escapes allowed_roots",
                    asset_id=asset_id,
                )
            if not real_path.exists():
                raise MissingAssetError(
                    f"Asset {asset_id!r} file not found: {real_path}",
                    asset_id=asset_id,
                )
            return real_path

        contained_missing: Path | None = None
        for root in self._allowed_roots:
            real_path = Path(os.path.realpath(str(root / candidate)))
            if not real_path.is_relative_to(root):
                continue
            if real_path.exists():
                return real_path
            if contained_missing is None:
                contained_missing = real_path

        if contained_missing is not None:
            raise MissingAssetError(
                f"Asset {asset_id!r} file not found under allowed_roots: {candidate}",
                asset_id=asset_id,
            )

        raise AssetPathError(
            f"Asset {asset_id!r} relative path {candidate} escapes allowed_roots",
            asset_id=asset_id,
        )
