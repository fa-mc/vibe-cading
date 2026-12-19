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

"""Layered declarative preset registry loader (stdlib-only, zero CAD imports).

Loads curated public presets from ``REPO_ROOT/build.toml`` (``source="public"``)
and overlays personal user presets from ``<user_config_dir>/presets.toml``
(default ``<primary_checkout_root>/local/presets.toml``, overridden by
``VIBE_PRESETS_PATH``; ``source="local"``). Same-ID local entries replace
public entries.

Defines **zero public classes** so ``engine_api.json`` never catalogs preset
tooling helpers as CAD models.
"""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Any

from vibe_cading._env import load_env_file
from vibe_cading._user_config import resolve_user_config_dir

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PUBLIC_MANIFEST = REPO_ROOT / "build.toml"

VALID_FORMATS: tuple[str, ...] = ("step", "stl")
VALID_BACKENDS: tuple[str, ...] = ("cadquery", "build123d")
VALID_SOURCES: tuple[str, ...] = ("all", "public", "local")

_PRESET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def resolve_user_presets_path() -> Path | None:
    """Resolve the user preset registry path, or ``None`` when absent.

    Calls :func:`vibe_cading._env.load_env_file` first so ``VIBE_PRESETS_PATH``
    and ``VIBE_USER_CONFIG_DIR`` in ``.env`` work even before
    ``print_settings`` is imported (test isolation setting ``""`` still blocks
    ``os.environ.setdefault``).

    If ``VIBE_PRESETS_PATH`` is non-empty, its ``Path`` is returned verbatim
    even if it does not yet exist so callers fail loudly with
    ``FileNotFoundError`` on typos. Otherwise resolves
    ``<resolve_user_config_dir>/presets.toml`` and returns ``None`` when the
    directory is ``None`` or the file does not exist.
    """
    load_env_file()
    env_path = os.getenv("VIBE_PRESETS_PATH")
    if env_path:
        return Path(env_path)

    cfg_dir = resolve_user_config_dir(REPO_ROOT)
    if cfg_dir is None:
        return None
    candidate = cfg_dir / "presets.toml"
    return candidate if candidate.exists() else None


def _validate_and_normalize_entry(
    preset_id: str,
    raw: Any,
    *,
    source: str,
    manifest_path: Path,
) -> dict[str, Any]:
    if not isinstance(preset_id, str) or not _PRESET_ID_RE.match(preset_id):
        raise ValueError(
            f"Invalid preset id {preset_id!r} in {manifest_path}: "
            f"must match {_PRESET_ID_RE.pattern}"
        )
    if not isinstance(raw, dict):
        raise ValueError(
            f"Preset {preset_id!r} in {manifest_path} must be a TOML table"
        )

    model = raw.get("model")
    if not isinstance(model, str) or not model.strip() or "." not in model:
        raise ValueError(
            f"Preset {preset_id!r} in {manifest_path} requires a dotted 'model' string "
            f"(got {model!r})"
        )

    description = raw.get("description", "")
    if not isinstance(description, str):
        raise ValueError(
            f"Preset {preset_id!r} in {manifest_path}: 'description' must be a string"
        )

    tags_raw = raw.get("tags", [])
    if not isinstance(tags_raw, list) or any(not isinstance(t, str) for t in tags_raw):
        raise ValueError(
            f"Preset {preset_id!r} in {manifest_path}: 'tags' must be a list of strings"
        )

    fmt = raw.get("format", "step")
    if not isinstance(fmt, str) or fmt not in VALID_FORMATS:
        raise ValueError(
            f"Preset {preset_id!r} in {manifest_path}: 'format' must be one of "
            f"{VALID_FORMATS} (got {fmt!r})"
        )

    backend = raw.get("backend", "cadquery")
    if not isinstance(backend, str) or backend not in VALID_BACKENDS:
        raise ValueError(
            f"Preset {preset_id!r} in {manifest_path}: 'backend' must be one of "
            f"{VALID_BACKENDS} (got {backend!r})"
        )

    notes = raw.get("notes", "")
    if not isinstance(notes, str):
        raise ValueError(
            f"Preset {preset_id!r} in {manifest_path}: 'notes' must be a string"
        )

    params = raw.get("params", {})
    if not isinstance(params, dict):
        raise ValueError(
            f"Preset {preset_id!r} in {manifest_path}: 'params' must be a TOML table"
        )

    pinned_raw = params.get("profile") or params.get("material")
    pinned_profile = (
        pinned_raw if isinstance(pinned_raw, str) and pinned_raw.strip() else None
    )

    return {
        "id": preset_id,
        "model": model.strip(),
        "description": description,
        "tags": list(tags_raw),
        "format": fmt,
        "backend": backend,
        "notes": notes,
        "params": dict(params),
        "source": source,
        "pinned_profile": pinned_profile,
    }


def _parse_manifest(path: Path, *, source: str) -> dict[str, dict[str, Any]]:
    with path.open("rb") as f:
        data = tomllib.load(f)

    if "presets" not in data:
        return {}
    presets_table = data["presets"]
    if not isinstance(presets_table, dict):
        raise ValueError(f"Top-level 'presets' in {path} must be a TOML table")

    out: dict[str, dict[str, Any]] = {}
    for preset_id, raw_entry in presets_table.items():
        out[preset_id] = _validate_and_normalize_entry(
            preset_id,
            raw_entry,
            source=source,
            manifest_path=path,
        )
    return out


def load_presets(
    *,
    public_path: Path | None = None,
    user_path: Path | None = None,
    include_public: bool = True,
    include_local: bool = True,
) -> dict[str, dict[str, Any]]:
    """Load public and/or local presets merged by ID (local overrides public).

    Missing-file semantics:
    * Explicit *public_path*, explicit *user_path*, or non-empty
      ``VIBE_PRESETS_PATH`` pointing to a missing file raises
      ``FileNotFoundError`` loudly so typos never silently vanish.
    * Absent default ``REPO_ROOT/build.toml`` (e.g. wheel-only install) returns
      no public presets without crashing.
    * Absent default ``<user_config_dir>/presets.toml`` (or ``None`` config dir)
      returns no local presets silently.
    """
    merged: dict[str, dict[str, Any]] = {}

    if include_public:
        if public_path is not None:
            pub = Path(public_path)
            if not pub.exists():
                raise FileNotFoundError(f"Preset manifest not found: {pub}")
            merged.update(_parse_manifest(pub, source="public"))
        elif DEFAULT_PUBLIC_MANIFEST.exists():
            merged.update(_parse_manifest(DEFAULT_PUBLIC_MANIFEST, source="public"))

    if include_local:
        if user_path is not None:
            usr = Path(user_path)
            if not usr.exists():
                raise FileNotFoundError(f"User preset manifest not found: {usr}")
            merged.update(_parse_manifest(usr, source="local"))
        else:
            resolved_usr = resolve_user_presets_path()
            if resolved_usr is not None:
                if not resolved_usr.exists():
                    raise FileNotFoundError(
                        f"Configured VIBE_PRESETS_PATH does not exist: {resolved_usr}"
                    )
                merged.update(_parse_manifest(resolved_usr, source="local"))

    return merged


def list_presets(
    *,
    tag: str | None = None,
    query: str | None = None,
    source: str = "all",
    backend: str = "all",
    public_path: Path | None = None,
    user_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return presets sorted deterministically by ``id`` with optional filters."""
    if source not in VALID_SOURCES:
        raise ValueError(
            f"Unknown preset source filter {source!r} (expected one of {VALID_SOURCES})"
        )
    if backend not in ("all",) + VALID_BACKENDS:
        raise ValueError(
            f"Unknown preset backend filter {backend!r} "
            f"(expected 'all' or one of {VALID_BACKENDS})"
        )

    # Load both sources before filtering so a local override replaces the
    # shadowed public entry instead of exposing a stale record under
    # source="public".
    all_entries = load_presets(
        public_path=public_path,
        user_path=user_path,
        include_public=True,
        include_local=True,
    )

    tag_lower = tag.lower() if tag else None
    query_lower = query.lower() if query else None

    results: list[dict[str, Any]] = []
    for preset_id in sorted(all_entries):
        entry = all_entries[preset_id]
        if source != "all" and entry["source"] != source:
            continue
        if backend != "all" and entry["backend"] != backend:
            continue
        if tag_lower is not None and all(t.lower() != tag_lower for t in entry["tags"]):
            continue
        if query_lower is not None:
            haystack = " ".join(
                [
                    entry["id"],
                    entry["model"],
                    entry["description"],
                    entry["notes"],
                    " ".join(entry["tags"]),
                ]
            ).lower()
            if query_lower not in haystack:
                continue
        results.append(entry)
    return results


def get_preset(
    preset_id: str,
    *,
    public_path: Path | None = None,
    user_path: Path | None = None,
) -> dict[str, Any]:
    """Return a single preset by exact ID, raising ``KeyError`` if missing."""
    presets = load_presets(public_path=public_path, user_path=user_path)
    if preset_id not in presets:
        raise KeyError(preset_id)
    return presets[preset_id]
