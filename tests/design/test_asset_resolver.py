# SPDX-License-Identifier: Apache-2.0

"""Unit tests for offline :class:`vibe_cading.design.assets.AssetResolver`."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from vibe_cading.design import (
    AssetIntegrityError,
    AssetPathError,
    AssetRef,
    AssetResolver,
    MissingAssetError,
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_ref(
    data: bytes,
    *,
    asset_id: str = "upstream_mesh",
    spdx_license: str = "LicenseRef-MakerWorld-SDFL",
    size_bytes: int | None = None,
) -> AssetRef:
    return AssetRef(
        id=asset_id,
        filename="mesh.stl",
        sha256=_sha256_bytes(data),
        spdx_license=spdx_license,
        redistribution_mode="byo_file",
        units="mm",
        size_bytes=size_bytes,
    )


def test_asset_resolver_valid_single_and_multi_root_and_licenseref(tmp_path: Path):
    root_a = tmp_path / "root_a"
    root_b = tmp_path / "root_b"
    root_a.mkdir()
    root_b.mkdir()

    payload = b"solid cube\nendsolid cube\n"
    asset_file = root_b / "sub" / "mesh.stl"
    asset_file.parent.mkdir(parents=True)
    asset_file.write_bytes(payload)

    ref = _make_ref(
        payload,
        spdx_license="LicenseRef-MakerWorld-SDFL",
        size_bytes=len(payload),
    )

    # Positive control: relative lookup finds regular file in second root.
    resolver = AssetResolver(
        {"upstream_mesh": "sub/mesh.stl"},
        allowed_roots=(root_a, root_b),
    )
    resolved = resolver.resolve(ref)
    assert resolved == asset_file.resolve()

    # Absolute path inside allowed root also passes.
    resolver_abs = AssetResolver(
        {"upstream_mesh": str(asset_file)},
        allowed_roots=(root_a, root_b),
    )
    assert resolver_abs.resolve(ref) == asset_file.resolve()


def test_asset_resolver_tampered_bytes_and_wrong_size_fail_with_integrity_error(tmp_path: Path):
    root = tmp_path / "assets"
    root.mkdir()
    payload = b"original-payload-bytes"
    asset_file = root / "mesh.stl"
    asset_file.write_bytes(payload)

    ref = _make_ref(payload, size_bytes=len(payload))
    resolver = AssetResolver({"upstream_mesh": "mesh.stl"}, allowed_roots=(root,))

    # Positive control passes immediately before tampering.
    assert resolver.resolve(ref) == asset_file.resolve()

    # 1-byte tamper fails with AssetIntegrityError (same size, wrong hash).
    tampered = bytearray(payload)
    tampered[0] ^= 0x01
    asset_file.write_bytes(bytes(tampered))
    with pytest.raises(AssetIntegrityError) as exc_hash:
        resolver.resolve(ref)
    assert exc_hash.value.code == "ASSET_HASH_MISMATCH"

    # Wrong size_bytes also fails with AssetIntegrityError.
    asset_file.write_bytes(payload + b"extra")
    with pytest.raises(AssetIntegrityError) as exc_size:
        resolver.resolve(ref)
    assert exc_size.value.code == "ASSET_HASH_MISMATCH"


def test_asset_resolver_missing_vs_path_errors_and_symlink_escape(tmp_path: Path):
    root = tmp_path / "allowed"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()

    payload = b"mesh-bytes"
    valid_file = root / "ok.stl"
    valid_file.write_bytes(payload)
    outside_file = outside / "secret.stl"
    outside_file.write_bytes(payload)

    ref = _make_ref(payload)

    # Positive control first.
    ok_resolver = AssetResolver({"upstream_mesh": "ok.stl"}, allowed_roots=(root,))
    assert ok_resolver.resolve(ref) == valid_file.resolve()

    # Missing asset ID -> MissingAssetError.
    with pytest.raises(MissingAssetError) as exc_id:
        AssetResolver({}, allowed_roots=(root,)).resolve(ref)
    assert exc_id.value.code == "MISSING_ASSET"

    # Contained but nonexistent file -> MissingAssetError.
    with pytest.raises(MissingAssetError) as exc_missing:
        AssetResolver({"upstream_mesh": "does_not_exist.stl"}, allowed_roots=(root,)).resolve(ref)
    assert exc_missing.value.code == "MISSING_ASSET"

    # Empty, bare str/Path, blank/whitespace, NUL-byte, or non-path allowed_roots -> AssetPathError.
    for bad_roots in (
        (),
        str(root),
        root,
        b"/tmp",
        ("",),
        ("   ",),
        (root, ""),
        (f"{root}\x00evil",),
        (123,),
    ):
        with pytest.raises(AssetPathError):
            AssetResolver({"upstream_mesh": str(outside_file)}, allowed_roots=bad_roots)  # type: ignore[arg-type]

    # Non-string mapping values (null / int / list) -> AssetPathError (never coerced via str()).
    for bad_val in (None, 123, ["ok.stl"], {"path": "ok.stl"}):
        with pytest.raises(AssetPathError) as exc_type:
            AssetResolver({"upstream_mesh": bad_val}, allowed_roots=(root,)).resolve(ref)
        assert exc_type.value.code == "ASSET_PATH_ERROR", bad_val

    # Blank / whitespace / NUL-byte path, URL schemes, file: URI, directory, .. traversal -> AssetPathError.
    subdir = root / "dir_not_file"
    subdir.mkdir()
    bad_paths = [
        "",
        "   ",
        "ok\x00.stl",
        "https://example.com/mesh.stl",
        "http://127.0.0.1/mesh.stl",
        f"file://{valid_file}",
        "dir_not_file",
        "../outside/secret.stl",
        str(outside_file),
    ]
    for bad in bad_paths:
        with pytest.raises(AssetPathError) as exc_bad:
            AssetResolver({"upstream_mesh": bad}, allowed_roots=(root,)).resolve(ref)
        assert exc_bad.value.code == "ASSET_PATH_ERROR", bad

    # Symlink inside allowed root pointing outside -> AssetPathError (single-root, multi-root, & dir symlink).
    escape_link = root / "escape.stl"
    escape_link.symlink_to(outside_file)
    with pytest.raises(AssetPathError) as exc_sym:
        AssetResolver({"upstream_mesh": "escape.stl"}, allowed_roots=(root,)).resolve(ref)
    assert exc_sym.value.code == "ASSET_PATH_ERROR"

    root_b = tmp_path / "allowed_b"
    root_b.mkdir()
    with pytest.raises(AssetPathError) as exc_sym_multi:
        AssetResolver({"upstream_mesh": "escape.stl"}, allowed_roots=(root, root_b)).resolve(ref)
    assert exc_sym_multi.value.code == "ASSET_PATH_ERROR"

    escape_dir = root / "dir_escape"
    escape_dir.symlink_to(outside)
    with pytest.raises(AssetPathError) as exc_dir_multi:
        AssetResolver({"upstream_mesh": "dir_escape/missing.stl"}, allowed_roots=(root, root_b)).resolve(ref)
    assert exc_dir_multi.value.code == "ASSET_PATH_ERROR"
