#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0

"""Offline sandbox-ready B-Rep design build & schema inspection CLI.

Single entrypoint invoked identically by local agents, CI, and Platform B-Rep
sandbox workers. Performs zero network I/O, supports ``@/path/file.json`` file
indirection for ``--params``, ``--profile``, and ``--assets``, enforces strict
offline asset integrity via :class:`vibe_cading.design.AssetResolver`, tracks
runtime :class:`~vibe_cading.print_settings.ToleranceProfile` reads empirically,
checks per-shell B-Rep watertightness, and writes deterministic ``manifest.json``
(``manifest_version: "1.0"``) plus requested ``.stl`` / ``.glb`` / ``.step``
artifacts.

Note: deliberately defines zero public classes so ``engine_api.json`` stays
unaffected, and keeps top-level imports pure stdlib so ``--no-user-profiles``
can configure ``VIBE_ENV_PATH`` / ``VIBE_IGNORE_USER_PROFILES`` before
``vibe_cading.print_settings`` or ``vibe_cading.lego.constants`` are imported.
"""

from __future__ import annotations

import argparse
import ast
from collections.abc import Sequence
import hashlib
import importlib.metadata
import inspect
import json
import os
from pathlib import Path
import re
import sys
import traceback
from typing import Any

MANIFEST_VERSION: str = "1.0"
COORDINATE_FRAME: str = "cad_z_up_mm"
SUPPORTED_FORMATS: frozenset[str] = frozenset({"stl", "glb", "step", "3mf"})

_BODY_ROLE_COLORS: dict[str, str] = {
    "structural": "royalblue",
    "flexible": "darkorange",
    "cosmetic": "mediumseagreen",
    "hardware_clearance": "crimson",
    "other": "slateblue",
}

_MULTI_BODY_PALETTE: tuple[str, ...] = (
    "royalblue",
    "darkorange",
    "mediumseagreen",
    "goldenrod",
    "mediumpurple",
    "tomato",
    "lightseagreen",
    "orchid",
)


def _resolve_body_colors(
    solid_count: int,
    bodies: Sequence[Any],
    resolve_color_fn: Any,
) -> list[tuple[float, float, float]]:
    """Pick visually distinct RGB colors per body for multi-body ``.3mf`` exports."""
    count = max(1, int(solid_count))
    if count == 1:
        if len(bodies) == 1:
            role = getattr(bodies[0], "role", "structural")
            return [resolve_color_fn(_BODY_ROLE_COLORS.get(str(role), "royalblue"))]
        return [resolve_color_fn("royalblue")]

    palette_rgbs = [resolve_color_fn(name) for name in _MULTI_BODY_PALETTE]
    colors: list[tuple[float, float, float]] = []
    used: set[tuple[float, float, float]] = set()
    aligned = len(bodies) == count

    for idx in range(count):
        if aligned:
            role = getattr(bodies[idx], "role", "structural")
            candidate = resolve_color_fn(_BODY_ROLE_COLORS.get(str(role), "royalblue"))
            if candidate in used:
                next_free = next((c for c in palette_rgbs if c not in used), None)
                candidate = (
                    next_free
                    if next_free is not None
                    else palette_rgbs[idx % len(palette_rgbs)]
                )
        else:
            candidate = palette_rgbs[idx % len(palette_rgbs)]
        colors.append(candidate)
        used.add(candidate)
    return colors

_UNSET = object()


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _ensure_repo_on_path() -> None:
    root_str = str(_repo_root())
    if root_str not in sys.path:
        sys.path.insert(0, root_str)


def _make_error(
    code: str,
    message: str,
    *,
    field: str | None = None,
    detail: str | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "field": field,
        "detail": detail,
    }


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_canonical(obj: Any) -> str:
    return _sha256_bytes(_canonical_json(obj).encode("utf-8"))


def _sha256_file(path: Path) -> tuple[int, str]:
    hasher = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            total += len(chunk)
            hasher.update(chunk)
    return total, hasher.hexdigest()


def _slugify_class_name(name: str) -> str:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", name)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1-\2", s)
    s = re.sub(r"[^a-z0-9_-]+", "-", s.lower()).strip("-_")
    return s or "design"


def _grades_dict(profile: Any) -> dict[str, dict[str, float]]:
    return {
        "free": {
            "radial": float(profile.free.radial),
            "axial": float(profile.free.axial),
            "slot": float(profile.free.slot),
        },
        "slip": {
            "radial": float(profile.slip.radial),
            "axial": float(profile.slip.axial),
            "slot": float(profile.slip.slot),
        },
        "press": {
            "radial": float(profile.press.radial),
            "axial": float(profile.press.axial),
            "slot": float(profile.press.slot),
        },
    }


def _parse_json_object_arg(
    raw: str,
    *,
    arg_name: str,
    allow_inline_json: bool = True,
) -> dict[str, Any]:
    """Load a JSON object from ``@/path/file.json``, a file path, or inline JSON."""
    text = raw.strip()
    if not text:
        raise ValueError(f"{arg_name} must not be empty")

    if text.startswith("@"):
        file_path = Path(text[1:])
        if not file_path.is_file():
            raise FileNotFoundError(f"{arg_name} file not found: {file_path}")
        parsed = json.loads(file_path.read_text(encoding="utf-8"))
    elif allow_inline_json and text.startswith("{"):
        parsed = json.loads(text)
    else:
        file_path = Path(text)
        if not file_path.is_file():
            raise FileNotFoundError(f"{arg_name} file not found: {file_path}")
        parsed = json.loads(file_path.read_text(encoding="utf-8"))

    if not isinstance(parsed, dict):
        raise ValueError(
            f"{arg_name} must decode to a JSON object, got {type(parsed).__name__}"
        )
    return parsed


def _parse_formats(raw: str) -> list[str]:
    tokens = [part.strip().lower() for part in raw.split(",") if part.strip()]
    seen: set[str] = set()
    ordered: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            ordered.append(tok)
    return ordered


def _collect_kernel_versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    if "cadquery" in sys.modules:
        try:
            versions["cadquery"] = importlib.metadata.version("cadquery")
        except importlib.metadata.PackageNotFoundError:
            pass
    if "build123d" in sys.modules:
        try:
            versions["build123d"] = importlib.metadata.version("build123d")
        except importlib.metadata.PackageNotFoundError:
            pass
    if "OCP" in sys.modules:
        for dist_name in ("cadquery-ocp", "cadquery-ocp-novtk"):
            try:
                versions[dist_name] = importlib.metadata.version(dist_name)
            except importlib.metadata.PackageNotFoundError:
                pass
    return versions


def _scan_module_backends(mod: Any) -> tuple[bool, bool]:
    """Return ``(has_build123d, has_cadquery)`` from *mod*'s globals and AST imports."""
    has_b123d = False
    has_cq = False

    mod_dict = getattr(mod, "__dict__", {})
    for val in mod_dict.values():
        mod_name = str(getattr(val, "__name__", ""))
        if mod_name == "build123d" or mod_name.startswith("build123d."):
            has_b123d = True
        elif mod_name == "cadquery" or mod_name.startswith("cadquery."):
            has_cq = True

    try:
        src = inspect.getsource(mod)
        tree = ast.parse(src)
    except (OSError, TypeError, SyntaxError):
        return has_b123d, has_cq

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                if (
                    name == "build123d"
                    or name.startswith("build123d.")
                    or name == "vibe_cading._b123d_utils"
                ):
                    has_b123d = True
                elif (
                    name == "cadquery"
                    or name.startswith("cadquery.")
                    or name == "vibe_cading.cq_utils"
                ):
                    has_cq = True
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            mod_name = node.module
            if (
                mod_name == "build123d"
                or mod_name.startswith("build123d.")
                or mod_name == "vibe_cading._b123d_utils"
            ):
                has_b123d = True
            elif (
                mod_name == "cadquery"
                or mod_name.startswith("cadquery.")
                or mod_name == "vibe_cading.cq_utils"
            ):
                has_cq = True

    return has_b123d, has_cq


def _infer_legacy_backend(
    cls: type,
    *,
    before_cq: bool,
    before_b123d: bool,
) -> str:
    # 1. Inspect the target class's own module first so an unmigrated CadQuery
    #    model that lazily invokes a migrated build123d helper isn't mislabeled.
    mod = sys.modules.get(cls.__module__)
    if mod is not None:
        has_b123d, has_cq = _scan_module_backends(mod)
        if has_b123d and not has_cq:
            return "build123d"
        if has_cq and not has_b123d:
            return "cadquery"

    # 2. Fall back to process-wide sys.modules delta only when unambiguous.
    new_b123d = not before_b123d and "build123d" in sys.modules
    new_cq = not before_cq and "cadquery" in sys.modules
    if new_b123d and not new_cq:
        return "build123d"
    if new_cq and not new_b123d:
        return "cadquery"

    if "build123d" in sys.modules and "cadquery" not in sys.modules:
        return "build123d"
    return "cadquery"


def _reconcile_profiles(
    *,
    requested_name: str | None,
    requested_process: str | None = None,
    passed_to_ctor: Any | None,
    observed_reads: list[Any],
) -> tuple[dict[str, Any], str | None, bool]:
    """Deterministically reconcile passed & observed profiles into manifest + hash."""
    applied: list[Any] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for prof in observed_reads:
        key = (prof.name, prof.process, _canonical_json(_grades_dict(prof)))
        if key not in seen_keys:
            seen_keys.add(key)
            applied.append(prof)

    if passed_to_ctor is not None:
        key = (
            passed_to_ctor.name,
            passed_to_ctor.process,
            _canonical_json(_grades_dict(passed_to_ctor)),
        )
        if key not in seen_keys:
            seen_keys.add(key)
            applied.append(passed_to_ctor)

    if not applied:
        return (
            {
                "name": requested_name,
                "process": requested_process,
                "applied": False,
                "grades": None,
            },
            None,
            False,
        )

    if len(applied) == 1:
        prof0 = applied[0]
        g0 = _grades_dict(prof0)
        return (
            {
                "name": prof0.name,
                "process": prof0.process,
                "applied": True,
                "grades": g0,
            },
            _sha256_canonical({"process": prof0.process, "grades": g0}),
            True,
        )

    grades_list = [_grades_dict(p) for p in applied]
    hash_payload = [
        {"process": p.process, "grades": g}
        for p, g in zip(applied, grades_list)
    ]
    return (
        {
            "name": applied[0].name,
            "process": applied[0].process,
            "applied": True,
            "grades": grades_list[0],
            "profiles_observed": [
                {"name": p.name, "process": p.process, "grades": g}
                for p, g in zip(applied, grades_list)
            ],
        },
        _sha256_canonical(hash_payload),
        True,
    )


def check_solid_watertight(solid: Any) -> bool | None:
    """Return per-shell B-Rep watertightness for a :class:`Solid` or ``TopoDS_Shape``.

    Returns
    -------
    ``None``
        When *solid* is null or contains zero ``TopAbs_SHELL`` sub-shapes
        (e.g. ``Solid.empty()`` or a single loose 2D face).
    ``False``
        When any loose ``TopAbs_FACE`` exists outside shells, or any shell fails
        ``BRep_Tool.IsClosed_s(sh)``, ``ShapeAnalysis_Shell.CheckOrientedShells(sh, True, True)``,
        ``HasFreeEdges()``, or ``HasBadEdges()``.
    ``True``
        When at least one shell exists, zero loose faces exist, and every shell
        is closed, validly oriented, and free of open/bad edges.
    """
    from OCP.BRep import BRep_Tool
    from OCP.ShapeAnalysis import ShapeAnalysis_Shell
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    shape = solid.to_ocp() if hasattr(solid, "to_ocp") else solid
    if shape is None or shape.IsNull():
        return None

    shell_exp = TopExp_Explorer(shape, TopAbs_SHELL)
    if not shell_exp.More():
        return None

    if TopExp_Explorer(shape, TopAbs_FACE, TopAbs_SHELL).More():
        return False

    while shell_exp.More():
        sh = TopoDS.Shell_s(shell_exp.Current())
        if not BRep_Tool.IsClosed_s(sh):
            return False
        sa = ShapeAnalysis_Shell()
        if sa.CheckOrientedShells(sh, True, True):
            return False
        if sa.HasFreeEdges() or sa.HasBadEdges():
            return False
        shell_exp.Next()

    return True


def _extract_solid(instance: Any) -> tuple[bool, Any]:
    """Extract ``(found_accessor, Solid)`` via ``.solid``, ``.to_cutter()``, ``.male()``, or ``AssemblyProtocol``.

    Uses :func:`inspect.getattr_static` to detect accessor presence without
    invoking descriptors twice or swallowing ``AttributeError`` raised inside
    a ``@property def solid`` getter.
    """
    from vibe_cading.geometry import Solid
    from vibe_cading.geometry.assembly import as_assembly

    if inspect.getattr_static(instance, "solid", _UNSET) is not _UNSET:
        val = instance.solid
    elif inspect.getattr_static(instance, "to_cutter", _UNSET) is not _UNSET:
        fn = instance.to_cutter
        if not callable(fn):
            return (False, None)
        val = fn()
    elif inspect.getattr_static(instance, "male", _UNSET) is not _UNSET:
        fn = instance.male
        if not callable(fn):
            return (False, None)
        val = fn()
    else:
        asm = as_assembly(instance)
        if asm is None:
            return (False, None)
        val = asm.solid
    if not isinstance(val, Solid):
        raise RuntimeError(
            f"Expected Solid from {type(instance).__name__}, got {type(val).__name__}"
        )
    return (True, val)


def _write_manifest(out_dir: Path, manifest: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return manifest_path


def _base_manifest(
    *,
    engine_version: str,
    engine_commit_sha: str,
    design_block: dict[str, Any] | None = None,
    profile_block: dict[str, Any] | None = None,
    params_sha256: str | None = None,
    profile_sha256: str | None = None,
    assets_sha256: str | None = None,
    kernel_versions: dict[str, str] | None = None,
    geometry_block: dict[str, Any] | None = None,
    manufacturing_intent: dict[str, Any] | None = None,
    parts: list[dict[str, Any]] | None = None,
    artifacts: dict[str, dict[str, Any]] | None = None,
    errors: list[dict[str, Any]] | None = None,
    status: str = "error",
) -> dict[str, Any]:
    return {
        "manifest_version": MANIFEST_VERSION,
        "status": status,
        "engine_version": engine_version,
        "engine_commit_sha": engine_commit_sha,
        "coordinate_frame": COORDINATE_FRAME,
        "design": design_block,
        "profile": profile_block,
        "cache_key_inputs": {
            "params_canonical_sha256": params_sha256,
            "profile_sha256": profile_sha256,
            "assets_sha256": assets_sha256,
            "engine_version": engine_version,
            "engine_commit_sha": engine_commit_sha,
            "kernel_versions": kernel_versions if kernel_versions is not None else {},
        },
        "geometry": geometry_block,
        "manufacturing_intent": manufacturing_intent,
        "parts": parts,
        "artifacts": artifacts if artifacts is not None else {},
        "errors": errors if errors is not None else [],
    }


def _emit_error_and_exit(
    errors: list[dict[str, Any]],
    *,
    out_dir: Path | None,
    engine_version: str,
    engine_commit_sha: str,
    design_block: dict[str, Any] | None = None,
    profile_block: dict[str, Any] | None = None,
    params_sha256: str | None = None,
    profile_sha256: str | None = None,
    assets_sha256: str | None = None,
    kernel_versions: dict[str, str] | None = None,
    geometry_block: dict[str, Any] | None = None,
    manufacturing_intent: dict[str, Any] | None = None,
    parts: list[dict[str, Any]] | None = None,
    artifacts: dict[str, dict[str, Any]] | None = None,
) -> int:
    if out_dir is not None:
        manifest = _base_manifest(
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            profile_block=profile_block,
            params_sha256=params_sha256,
            profile_sha256=profile_sha256,
            assets_sha256=assets_sha256,
            kernel_versions=kernel_versions,
            geometry_block=geometry_block,
            manufacturing_intent=manufacturing_intent,
            parts=parts,
            artifacts=artifacts,
            errors=errors,
            status="error",
        )
        _write_manifest(out_dir, manifest)
    payload: Any = errors[0] if len(errors) == 1 else {"errors": errors}
    print(json.dumps(payload, indent=2), file=sys.stderr)
    return 1


def _build_design_block(
    *,
    fqn: str,
    cls: type,
    spec: Any | None,
    engine_version: str,
    backend: str,
    uses_profile: bool | None,
) -> dict[str, Any]:
    if spec is not None:
        meta = spec.meta
        return {
            "fqn": fqn,
            "slug": meta.slug,
            "name": meta.name,
            "version": meta.version,
            "backend": meta.backend,
            "visibility": meta.visibility,
            "source_license": meta.source_license,
            "instance_license": meta.instance_license,
            "print_rights": meta.print_rights,
            "uses_profile": meta.uses_profile if meta.uses_profile is not None else uses_profile,
            "assets": [a.to_dict() for a in meta.assets],
        }
    return {
        "fqn": fqn,
        "slug": _slugify_class_name(cls.__name__),
        "name": cls.__name__,
        "version": engine_version,
        "backend": backend,
        "visibility": "open",
        "source_license": "Apache-2.0",
        "instance_license": "Apache-2.0",
        "print_rights": "commercial",
        "uses_profile": uses_profile,
        "assets": [],
    }


def _compute_assets_sha256(spec: Any | None) -> str | None:
    if spec is None or not spec.meta.assets:
        return None
    canonical_items = [
        {"id": a.id, "sha256": a.sha256, "units": a.units}
        for a in sorted(spec.meta.assets, key=lambda item: item.id)
    ]
    return _sha256_canonical(canonical_items)


def _signature_accepts(
    sig: inspect.Signature,
    param_name: str,
    *,
    allow_var_keyword: bool,
) -> bool:
    for name, param in sig.parameters.items():
        if name == "self":
            continue
        if name == param_name and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True
        if allow_var_keyword and param.kind == inspect.Parameter.VAR_KEYWORD:
            return True
    return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="design_build.py",
        description="Offline sandbox-ready B-Rep design builder and DesignSpec inspector.",
    )
    parser.add_argument(
        "--design",
        required=True,
        help="Dotted Python class path (e.g. 'vibe_cading.mechanical.gears.spur.SpurGear').",
    )
    parser.add_argument(
        "--params",
        default=None,
        help="Parameter JSON object, file path, or '@/path/params.json'.",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="ToleranceProfile name or '@/path/profile.json' resolved snapshot file.",
    )
    parser.add_argument(
        "--assets",
        default=None,
        help="Asset ID->path mapping JSON file or '@/path/assets.json'.",
    )
    parser.add_argument(
        "--assets-root",
        action="append",
        default=None,
        dest="assets_root",
        help="Repeatable allowed root directory for offline AssetResolver containment.",
    )
    parser.add_argument(
        "--formats",
        default="stl,glb",
        help="Comma-separated output formats (supported: stl, glb, step, 3mf; default: stl,glb).",
    )
    parser.add_argument(
        "--embed-step",
        action="store_true",
        help="With '3mf' in --formats, also bundle Metadata/source.step inside the 3MF archive.",
    )
    parser.add_argument(
        "--intent-sidecar",
        action="store_true",
        help="Write a sibling <slug>.intent.json sidecar artifact alongside the outputs.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output directory for artifacts and manifest.json (required unless --describe).",
    )
    parser.add_argument(
        "--describe",
        action="store_true",
        help="Print authoritative DesignSpec JSON Schema 2020-12 to stdout without building.",
    )
    parser.add_argument(
        "--strict-profile",
        action="store_true",
        help="Fail with UNKNOWN_PROFILE on empty or unknown profile names (no fallback).",
    )
    parser.add_argument(
        "--no-user-profiles",
        action="store_true",
        help="Ignore ambient .env and user profile files (local/, cwd, repo root, XDG).",
    )
    parser.add_argument(
        "--allow-legacy",
        action="store_true",
        help="Allow running legacy model classes that do not declare DESIGN / design_spec().",
    )
    return parser


def _run_with_args(args: argparse.Namespace) -> int:
    _ensure_repo_on_path()

    import vibe_cading
    from vibe_cading.design.assets import (
        AssetIntegrityError,
        AssetPathError,
        AssetResolver,
        MissingAssetError,
    )
    from vibe_cading.design.protocol import get_design_spec
    from vibe_cading.design.schema import ParamValidationError
    from vibe_cading.geometry._color import rgb_to_hex
    from vibe_cading.geometry.assembly import as_assembly
    from vibe_cading.geometry.glb import pack_glb_bytes
    from vibe_cading.print_settings import (
        load_profile_file,
        resolve_profile,
        track_profile_reads,
    )
    from vibe_cading.tools.model_loader import load_class, resolve_color

    engine_version = vibe_cading.__version__
    engine_commit_sha = vibe_cading.__commit__
    out_dir = Path(args.out) if args.out is not None else None

    # 1. Load target class (tracking backend import delta for legacy backend inference).
    before_cq = "cadquery" in sys.modules
    before_b123d = "build123d" in sys.modules
    try:
        cls = load_class(args.design)
    except Exception as exc:
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_DESIGN",
                    f"Failed to load design class {args.design!r}: {exc}",
                    detail=traceback.format_exc(),
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            kernel_versions=_collect_kernel_versions(),
        )

    if not inspect.isclass(cls):
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_DESIGN",
                    f"{args.design!r} resolved to {type(cls).__name__}, expected a class",
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            kernel_versions=_collect_kernel_versions(),
        )

    # 2. Inspect DesignSpec via get_design_spec().
    try:
        spec = get_design_spec(cls)
    except Exception as exc:
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_DESIGN",
                    f"Invalid DesignSpec on {args.design!r}: {exc}",
                    detail=traceback.format_exc(),
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            kernel_versions=_collect_kernel_versions(),
        )

    # 3. --describe mode (zero geometry execution).
    if args.describe:
        if spec is None:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "INVALID_DESIGN",
                        f"Design class {args.design!r} does not declare DESIGN or design_spec()",
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                kernel_versions=_collect_kernel_versions(),
            )
        print(json.dumps(spec.to_json_schema(), indent=2, allow_nan=False))
        return 0

    # 4. Require --out for build mode.
    if out_dir is None:
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_PARAM",
                    "--out directory is required when building (omit only with --describe)",
                    field="out",
                )
            ],
            out_dir=None,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            kernel_versions=_collect_kernel_versions(),
        )

    # 5. Enforce DESIGN requirement unless --allow-legacy.
    if spec is None and not args.allow_legacy:
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_DESIGN",
                    f"Design class {args.design!r} has no DESIGN spec; pass --allow-legacy to run legacy classes",
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            kernel_versions=_collect_kernel_versions(),
        )

    initial_backend = (
        spec.meta.backend
        if spec is not None
        else _infer_legacy_backend(cls, before_cq=before_cq, before_b123d=before_b123d)
    )
    design_block = _build_design_block(
        fqn=args.design,
        cls=cls,
        spec=spec,
        engine_version=engine_version,
        backend=initial_backend,
        uses_profile=spec.meta.uses_profile if spec is not None else None,
    )
    assets_sha256 = _compute_assets_sha256(spec)

    # 6. Reject backend="mesh" (owned by Platform's separate mesh worker).
    if spec is not None and spec.meta.backend == "mesh":
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_BACKEND",
                    f"Design {args.design!r} targets backend='mesh', which is not supported by the B-Rep runner",
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            assets_sha256=assets_sha256,
            kernel_versions=_collect_kernel_versions(),
        )

    # 7. Parse and validate output formats upfront.
    formats = _parse_formats(args.formats)
    if not formats:
        return _emit_error_and_exit(
            [
                _make_error(
                    "FORMAT_UNSUPPORTED",
                    "At least one output format must be specified via --formats",
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            assets_sha256=assets_sha256,
            kernel_versions=_collect_kernel_versions(),
        )

    unsupported = [fmt for fmt in formats if fmt not in SUPPORTED_FORMATS]
    if unsupported:
        return _emit_error_and_exit(
            [
                _make_error(
                    "FORMAT_UNSUPPORTED",
                    f"Unsupported B-Rep output format(s): {', '.join(unsupported)} "
                    f"(supported: {', '.join(sorted(SUPPORTED_FORMATS))})",
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            assets_sha256=assets_sha256,
            kernel_versions=_collect_kernel_versions(),
        )

    if args.embed_step and "3mf" not in formats:
        return _emit_error_and_exit(
            [
                _make_error(
                    "FORMAT_UNSUPPORTED",
                    "--embed-step requires '3mf' in --formats",
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            assets_sha256=assets_sha256,
            kernel_versions=_collect_kernel_versions(),
        )

    # 8. Parse raw --params JSON object.
    raw_params: dict[str, Any] = {}
    if args.params is not None:
        try:
            raw_params = _parse_json_object_arg(args.params, arg_name="--params")
        except Exception as exc:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "INVALID_PARAM",
                        f"Failed to parse --params: {exc}",
                        field=None,
                        detail=traceback.format_exc(),
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )

    # 9. Resolve tolerance profile upfront (outside track_profile_reads).
    # File indirection ``@/path/profile.json`` is ONLY allowed via the trusted
    # CLI ``--profile`` flag, never via untrusted ``--params`` JSON.
    profile_from_cli = args.profile is not None
    profile_arg = args.profile
    if not profile_from_cli and spec is None and "profile" in raw_params:
        legacy_prof_val = raw_params["profile"]
        if isinstance(legacy_prof_val, str) and legacy_prof_val.startswith("@"):
            return _emit_error_and_exit(
                [
                    _make_error(
                        "UNKNOWN_PROFILE",
                        "Profile snapshot file indirection ('@...') is only allowed via --profile, not --params",
                        field="profile",
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )
        if isinstance(legacy_prof_val, str) or legacy_prof_val is None:
            profile_arg = legacy_prof_val
        else:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "UNKNOWN_PROFILE",
                        f"Legacy 'profile' param must be a string or null, got {type(legacy_prof_val).__name__}",
                        field="profile",
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )

    try:
        if profile_from_cli and isinstance(profile_arg, str) and profile_arg.startswith("@"):
            resolved_profile = load_profile_file(profile_arg[1:])
        else:
            resolved_profile = resolve_profile(
                profile_arg,
                strict=args.strict_profile,
                ignore_user_profiles=args.no_user_profiles,
            )
    except Exception as exc:
        return _emit_error_and_exit(
            [
                _make_error(
                    "UNKNOWN_PROFILE",
                    f"Failed to resolve print profile: {exc}",
                    detail=traceback.format_exc(),
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            assets_sha256=assets_sha256,
            kernel_versions=_collect_kernel_versions(),
        )

    # 10. Validate parameters and compute post-default, post-coercion params_canonical_sha256.
    sig = inspect.signature(cls)
    accepts_profile = _signature_accepts(
        sig,
        "profile",
        allow_var_keyword=(spec is not None and spec.meta.uses_profile is True),
    )
    accepts_assets = _signature_accepts(sig, "assets", allow_var_keyword=True)

    if spec is not None:
        try:
            canonical_params = spec.validate_params(raw_params)
        except ParamValidationError as exc:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "INVALID_PARAM",
                        str(exc),
                        field=exc.field,
                        detail=traceback.format_exc(),
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )
        ctor_kwargs: dict[str, Any] = dict(canonical_params)
    else:
        filtered_raw = {
            k: v for k, v in raw_params.items() if k != "profile"
        }
        has_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
        known_names = {
            name
            for name, p in sig.parameters.items()
            if name != "self"
            and p.kind
            in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            )
        }
        if not has_var_kw:
            for key in filtered_raw:
                if key not in known_names:
                    return _emit_error_and_exit(
                        [
                            _make_error(
                                "INVALID_PARAM",
                                f"Unknown parameter {key!r} for {args.design}",
                                field=str(key),
                            )
                        ],
                        out_dir=out_dir,
                        engine_version=engine_version,
                        engine_commit_sha=engine_commit_sha,
                        design_block=design_block,
                        assets_sha256=assets_sha256,
                        kernel_versions=_collect_kernel_versions(),
                    )

        bind_kwargs = dict(filtered_raw)
        if accepts_profile:
            bind_kwargs["profile"] = resolved_profile
        try:
            bound = sig.bind(**bind_kwargs)
            bound.apply_defaults()
        except TypeError as exc:
            missing_field: str | None = None
            for name, p in sig.parameters.items():
                if name in ("self", "profile", "assets"):
                    continue
                if (
                    p.kind
                    in (
                        inspect.Parameter.POSITIONAL_OR_KEYWORD,
                        inspect.Parameter.KEYWORD_ONLY,
                    )
                    and p.default is inspect.Parameter.empty
                    and name not in bind_kwargs
                ):
                    missing_field = name
                    break
            return _emit_error_and_exit(
                [
                    _make_error(
                        "INVALID_PARAM",
                        f"Invalid parameters for {args.design}: {exc}",
                        field=missing_field,
                        detail=traceback.format_exc(),
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )

        canonical_params = {}
        for name, val in bound.arguments.items():
            if name in ("self", "profile", "assets"):
                continue
            param_obj = sig.parameters.get(name)
            if param_obj is not None and param_obj.kind == inspect.Parameter.VAR_KEYWORD:
                for kw_k, kw_v in val.items():
                    if kw_k not in ("profile", "assets"):
                        canonical_params[kw_k] = kw_v
            elif param_obj is not None and param_obj.kind == inspect.Parameter.VAR_POSITIONAL:
                continue
            else:
                canonical_params[name] = val
        ctor_kwargs = dict(filtered_raw)

    try:
        params_canonical_sha256 = _sha256_canonical(canonical_params)
    except (TypeError, ValueError) as exc:
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_PARAM",
                    f"Parameters are not canonical-JSON serializable: {exc}",
                    detail=traceback.format_exc(),
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            assets_sha256=assets_sha256,
            kernel_versions=_collect_kernel_versions(),
        )

    # 11. Resolve declared assets offline when DesignMeta.assets is non-empty.
    resolved_assets: dict[str, Path] = {}
    if spec is not None and spec.meta.assets:
        if args.assets is None:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "MISSING_ASSET",
                        "Design declares external assets but --assets was not provided",
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                params_sha256=params_canonical_sha256,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )
        if not args.assets_root:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "ASSET_PATH_ERROR",
                        "Design declares external assets but no --assets-root was provided",
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                params_sha256=params_canonical_sha256,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )
        if not accepts_assets:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "INVALID_DESIGN",
                        f"Design {args.design!r} declares assets in DESIGN.meta.assets "
                        "but its constructor does not accept 'assets' or **kwargs",
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                params_sha256=params_canonical_sha256,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )

        try:
            asset_mapping = _parse_json_object_arg(
                args.assets,
                arg_name="--assets",
                allow_inline_json=True,
            )
            allowed_roots = tuple(args.assets_root)
            resolver = AssetResolver(asset_mapping, allowed_roots=allowed_roots)
            for asset_ref in spec.meta.assets:
                resolved_assets[asset_ref.id] = resolver.resolve(asset_ref)
        except MissingAssetError as exc:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "MISSING_ASSET",
                        str(exc),
                        detail=traceback.format_exc(),
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                params_sha256=params_canonical_sha256,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )
        except AssetIntegrityError as exc:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "ASSET_HASH_MISMATCH",
                        str(exc),
                        detail=traceback.format_exc(),
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                params_sha256=params_canonical_sha256,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )
        except (AssetPathError, Exception) as exc:
            return _emit_error_and_exit(
                [
                    _make_error(
                        "ASSET_PATH_ERROR",
                        str(exc),
                        detail=traceback.format_exc(),
                    )
                ],
                out_dir=out_dir,
                engine_version=engine_version,
                engine_commit_sha=engine_commit_sha,
                design_block=design_block,
                params_sha256=params_canonical_sha256,
                assets_sha256=assets_sha256,
                kernel_versions=_collect_kernel_versions(),
            )

    # 12. Instantiate design & extract Solid under empirical profile read tracking.
    passed_profile: Any | None = None
    if accepts_profile:
        ctor_kwargs["profile"] = resolved_profile
        passed_profile = resolved_profile
    if resolved_assets:
        ctor_kwargs["assets"] = resolved_assets

    asm: Any | None = None
    try:
        with track_profile_reads(default_profile=resolved_profile) as observed_reads:
            instance = cls(**ctor_kwargs)
            asm = as_assembly(instance, name=str(design_block["name"]))
            if asm is not None:
                has_accessor = True
                solid = asm.solid
            else:
                has_accessor, solid = _extract_solid(instance)
    except Exception as exc:
        return _emit_error_and_exit(
            [
                _make_error(
                    "GEOMETRY_ERROR",
                    f"Design geometry build failed: {exc}",
                    detail=traceback.format_exc(),
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            params_sha256=params_canonical_sha256,
            assets_sha256=assets_sha256,
            kernel_versions=_collect_kernel_versions(),
        )

    if not has_accessor:
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_DESIGN",
                    f"Instance of {type(instance).__name__!r} exposes neither "
                    "'.solid', '.to_cutter()', '.male()', nor AssemblyProtocol",
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            params_sha256=params_canonical_sha256,
            assets_sha256=assets_sha256,
            kernel_versions=_collect_kernel_versions(),
        )

    final_backend = (
        spec.meta.backend
        if spec is not None
        else _infer_legacy_backend(cls, before_cq=before_cq, before_b123d=before_b123d)
    )
    profile_block, profile_sha256, profile_applied = _reconcile_profiles(
        requested_name=resolved_profile.name,
        requested_process=resolved_profile.process,
        passed_to_ctor=passed_profile,
        observed_reads=observed_reads,
    )
    design_block = _build_design_block(
        fqn=args.design,
        cls=cls,
        spec=spec,
        engine_version=engine_version,
        backend=final_backend,
        uses_profile=profile_applied,
    )
    kernel_versions = _collect_kernel_versions()

    # 13. Check non-empty Solid before metrics / export.
    if solid.is_empty:
        return _emit_error_and_exit(
            [
                _make_error(
                    "GEOMETRY_ERROR",
                    f"Design {args.design!r} produced an empty Solid",
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            profile_block=profile_block,
            params_sha256=params_canonical_sha256,
            profile_sha256=profile_sha256,
            assets_sha256=assets_sha256,
            kernel_versions=kernel_versions,
        )

    # 14. Compute B-Rep geometry metrics & per-shell watertightness.
    vertices: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    parts_manifest: list[dict[str, Any]] | None = None
    try:
        bbox = solid.bounding_box()
        volume_mm3 = round(float(solid.volume), 4)
        solid_count = int(solid.solid_count)
        is_watertight = check_solid_watertight(solid)
        if asm is not None:
            parts_manifest = []
            total_part_tris = 0
            for idx, part in enumerate(asm.parts):
                _p_verts, p_tris = part.solid.tessellate()
                p_rgb = resolve_color(part.color)
                p_bb = part.solid.bounding_box()
                part_tri_count = len(p_tris)
                total_part_tris += part_tri_count
                parts_manifest.append(
                    {
                        "index": idx,
                        "name": part.name,
                        "color_hex": rgb_to_hex(p_rgb),
                        "explosion_vector": (
                            list(part.explosion_vector)
                            if part.explosion_vector is not None
                            else None
                        ),
                        "material_role": part.material_role,
                        "material_hint": part.material_hint,
                        "solid_count": int(part.solid.solid_count),
                        "triangles": part_tri_count,
                        "bbox_mm": p_bb.to_dict(round_dp=4),
                    }
                )
            triangle_count = total_part_tris
            component_count: int | None = len(asm.parts)
        else:
            vertices, triangles = solid.tessellate()
            triangle_count = len(triangles)
            component_count = None
    except Exception as exc:
        return _emit_error_and_exit(
            [
                _make_error(
                    "GEOMETRY_ERROR",
                    f"Failed to inspect built Solid: {exc}",
                    detail=traceback.format_exc(),
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            profile_block=profile_block,
            params_sha256=params_canonical_sha256,
            profile_sha256=profile_sha256,
            assets_sha256=assets_sha256,
            kernel_versions=kernel_versions,
        )

    geometry_block: dict[str, Any] = {
        "bbox": bbox.to_dict(round_dp=4),
        "volume_mm3": volume_mm3,
        "is_watertight": is_watertight,
        "solid_count": solid_count,
        "component_count": component_count,
        "triangle_count": triangle_count,
        "default_view": spec.meta.default_view if spec is not None else "iso_ne",
        "callout_anchors": (
            [c.to_dict() for c in spec.meta.callout_anchors] if spec is not None else []
        ),
    }

    # 15. Synthesize ManufacturingIntent and write requested format artifacts
    # (preserving diagnostic outputs even if non-watertight).
    from dataclasses import replace

    from vibe_cading.design.intent import synthesize_intent, write_intent_sidecar
    from vibe_cading.design.protocol import get_manufacturing_intent
    from vibe_cading.geometry.threemf import pack_3mf_bytes

    out_dir.mkdir(parents=True, exist_ok=True)
    slug = str(design_block["slug"])
    display_name = str(design_block["name"])

    try:
        declared_intent = get_manufacturing_intent(instance)
    except Exception as exc:
        return _emit_error_and_exit(
            [
                _make_error(
                    "INVALID_DESIGN",
                    f"Failed to read manufacturing intent from {args.design!r}: {exc}",
                    detail=traceback.format_exc(),
                )
            ],
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            profile_block=profile_block,
            params_sha256=params_canonical_sha256,
            profile_sha256=profile_sha256,
            assets_sha256=assets_sha256,
            kernel_versions=kernel_versions,
            geometry_block=geometry_block,
            parts=parts_manifest,
        )

    primary_src_fmt = (
        "3mf"
        if "3mf" in formats
        else ("step" if "step" in formats else ("stl" if "stl" in formats else "other"))
    )
    obs_profiles = (
        profile_block.get("profiles_observed")
        if (profile_block and profile_applied)
        else None
    )
    base_intent = synthesize_intent(
        declared=declared_intent,
        part_name=slug,
        title=display_name,
        summary=spec.meta.summary if spec is not None else "",
        bbox_mm=(
            (bbox.xmin, bbox.ymin, bbox.zmin),
            (bbox.xmax, bbox.ymax, bbox.zmax),
        ),
        body_count=max(1, solid_count),
        source_format=primary_src_fmt,  # type: ignore[arg-type]
        profile_name=profile_block.get("name") if profile_block else None,
        profile_process=profile_block.get("process") if profile_block else None,
        profile_applied=profile_applied,
        profile_grades=profile_block.get("grades") if (profile_block and profile_applied) else None,
        profiles_observed=obs_profiles,
        generator_version=engine_version,
        model_fqn=args.design,
        params_sha256=params_canonical_sha256,
    )
    if asm is not None and not base_intent.part.bodies:
        base_intent = replace(
            base_intent,
            part=replace(base_intent.part, bodies=asm.to_body_specs()),
        )

    artifacts: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    cached_step_bytes: bytes | None = None
    embed_step_failed = False
    step_intent = base_intent
    if (
        step_intent.geometry_ref is not None
        and step_intent.geometry_ref.source_sha256 is not None
    ):
        step_intent = replace(
            step_intent,
            geometry_ref=replace(step_intent.geometry_ref, source_sha256=None),
        )
    intent_obj = step_intent

    if "3mf" in formats and args.embed_step:
        import tempfile

        try:
            with tempfile.TemporaryDirectory() as tmp_step_dir:
                tmp_step_path = Path(tmp_step_dir) / f"{slug}.step"
                if asm is not None:
                    asm.export_step(tmp_step_path, intent=step_intent)
                else:
                    solid.export_step(tmp_step_path, intent=step_intent)
                cached_step_bytes = tmp_step_path.read_bytes()
            if intent_obj.geometry_ref is not None:
                intent_obj = replace(
                    intent_obj,
                    geometry_ref=replace(
                        intent_obj.geometry_ref,
                        source_sha256=_sha256_bytes(cached_step_bytes),
                    ),
                )
        except Exception as exc:
            embed_step_failed = True
            errors.append(
                _make_error(
                    "GEOMETRY_ERROR",
                    f"Failed to export embedded STEP for '3mf': {exc}",
                    detail=traceback.format_exc(),
                )
            )

    for fmt in formats:
        rel_name = f"{slug}.{fmt}"
        dest = out_dir / rel_name
        try:
            if fmt == "stl":
                if asm is not None:
                    asm.export_stl(dest)
                else:
                    solid.export_stl(dest)
                size, digest = _sha256_file(dest)
            elif fmt == "step":
                if cached_step_bytes is not None:
                    dest.write_bytes(cached_step_bytes)
                else:
                    if asm is not None:
                        asm.export_step(dest, intent=step_intent)
                    else:
                        solid.export_step(dest, intent=step_intent)
                    cached_step_bytes = dest.read_bytes()
                size = len(cached_step_bytes)
                digest = _sha256_bytes(cached_step_bytes)
            elif fmt == "glb":
                if asm is not None:
                    glb_bytes, _meta = asm.to_glb_bytes()
                else:
                    glb_bytes, _meta = pack_glb_bytes(
                        [
                            (
                                vertices,
                                triangles,
                                display_name,
                                resolve_color("royalblue"),
                                bbox,
                            )
                        ]
                    )
                dest.write_bytes(glb_bytes)
                size = len(glb_bytes)
                digest = _sha256_bytes(glb_bytes)
            elif fmt == "3mf":
                if args.embed_step and (embed_step_failed or cached_step_bytes is None):
                    continue
                step_companion: bytes | None = cached_step_bytes if args.embed_step else None
                if asm is not None:
                    asm.export_3mf(
                        dest,
                        intent=intent_obj,
                        group_components=True,
                        source_step_bytes=step_companion,
                    )
                    size, digest = _sha256_file(dest)
                else:
                    body_colors = _resolve_body_colors(
                        solid_count,
                        intent_obj.part.bodies,
                        resolve_color,
                    )
                    if solid_count > 1:
                        from vibe_cading.geometry.io import tessellate_solid_parts

                        body_names = (
                            tuple(b.name for b in intent_obj.part.bodies)
                            if intent_obj.part.bodies
                            else None
                        )
                        threemf_parts = tessellate_solid_parts(
                            solid,
                            name=display_name,
                            color=resolve_color("royalblue"),
                            body_names=body_names,
                            body_colors=body_colors,
                        )
                    else:
                        if len(intent_obj.part.bodies) > 1:
                            import warnings

                            warnings.warn(
                                f"Declared part.bodies count ({len(intent_obj.part.bodies)}) "
                                f"does not match solid_count ({solid_count}) for "
                                f"{display_name!r}; exporting single mesh named "
                                f"{display_name!r}.",
                                UserWarning,
                                stacklevel=2,
                            )
                        single_name = (
                            intent_obj.part.bodies[0].name
                            if len(intent_obj.part.bodies) == 1
                            else display_name
                        )
                        threemf_parts = [
                            (
                                vertices,
                                triangles,
                                single_name,
                                body_colors[0],
                                bbox,
                            )
                        ]
                    threemf_bytes, _meta = pack_3mf_bytes(
                        threemf_parts,
                        intent=intent_obj,
                        source_step_bytes=step_companion,
                        group_components=True,
                        assembly_name=display_name,
                    )
                    dest.write_bytes(threemf_bytes)
                    size = len(threemf_bytes)
                    digest = _sha256_bytes(threemf_bytes)
            else:  # pragma: no cover - guarded upfront
                errors.append(
                    _make_error("FORMAT_UNSUPPORTED", f"Unsupported format: {fmt}")
                )
                continue
            artifacts[fmt] = {
                "path": rel_name,
                "bytes": size,
                "sha256": digest,
            }
        except Exception as exc:
            errors.append(
                _make_error(
                    "GEOMETRY_ERROR",
                    f"Failed to export format {fmt!r}: {exc}",
                    detail=traceback.format_exc(),
                )
            )

    if (
        primary_src_fmt == "stl"
        and "stl" in artifacts
        and intent_obj.geometry_ref is not None
    ):
        intent_obj = replace(
            intent_obj,
            geometry_ref=replace(
                intent_obj.geometry_ref,
                source_sha256=artifacts["stl"]["sha256"],
            ),
        )

    intent_dict = intent_obj.to_dict()

    if args.intent_sidecar:
        sidecar_rel = f"{slug}.intent.json"
        sidecar_dest = out_dir / sidecar_rel
        write_intent_sidecar(sidecar_dest, intent_obj)
        s_size, s_digest = _sha256_file(sidecar_dest)
        artifacts["intent"] = {
            "path": sidecar_rel,
            "bytes": s_size,
            "sha256": s_digest,
        }

    # 16. Enforce watertightness gate (reject both False and None / 0-shell outputs).
    if is_watertight is not True:
        reason = (
            "no closed shells (0-shell 2D face/wire geometry)"
            if is_watertight is None
            else "open, unoriented, bad-edge, or loose-face shell geometry"
        )
        errors.append(
            _make_error(
                "NON_WATERTIGHT_OUTPUT",
                f"Built Solid failed B-Rep watertightness check: {reason}",
                detail=f"is_watertight={is_watertight!r}, solid_count={solid_count}",
            )
        )

    if errors:
        return _emit_error_and_exit(
            errors,
            out_dir=out_dir,
            engine_version=engine_version,
            engine_commit_sha=engine_commit_sha,
            design_block=design_block,
            profile_block=profile_block,
            params_sha256=params_canonical_sha256,
            profile_sha256=profile_sha256,
            assets_sha256=assets_sha256,
            kernel_versions=kernel_versions,
            geometry_block=geometry_block,
            manufacturing_intent=intent_dict,
            parts=parts_manifest,
            artifacts=artifacts,
        )

    manifest = _base_manifest(
        engine_version=engine_version,
        engine_commit_sha=engine_commit_sha,
        design_block=design_block,
        profile_block=profile_block,
        params_sha256=params_canonical_sha256,
        profile_sha256=profile_sha256,
        assets_sha256=assets_sha256,
        kernel_versions=kernel_versions,
        geometry_block=geometry_block,
        manufacturing_intent=intent_dict,
        parts=parts_manifest,
        artifacts=artifacts,
        errors=[],
        status="ok",
    )
    _write_manifest(out_dir, manifest)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint parsing flags before importing ``print_settings``."""
    parser = build_parser()
    args = parser.parse_args(argv)

    saved_env_path: Any = os.environ.get("VIBE_ENV_PATH", _UNSET)
    saved_ignore_user: Any = os.environ.get("VIBE_IGNORE_USER_PROFILES", _UNSET)
    if args.no_user_profiles:
        os.environ["VIBE_ENV_PATH"] = os.devnull
        os.environ["VIBE_IGNORE_USER_PROFILES"] = "1"

    try:
        return _run_with_args(args)
    finally:
        if args.no_user_profiles:
            if saved_env_path is _UNSET:
                os.environ.pop("VIBE_ENV_PATH", None)
            else:
                os.environ["VIBE_ENV_PATH"] = saved_env_path
            if saved_ignore_user is _UNSET:
                os.environ.pop("VIBE_IGNORE_USER_PROFILES", None)
            else:
                os.environ["VIBE_IGNORE_USER_PROFILES"] = saved_ignore_user


if __name__ == "__main__":
    sys.exit(main())
