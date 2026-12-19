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

"""On-demand STEP / STL exporter backed by the layered preset registry.

Replaces the legacy batch ``build.py`` → ``output/`` workflow with single-target
exports driven either by a named preset (``build.toml`` overlaid by
``local/presets.toml``) or by an arbitrary dotted class path.

Stays stdlib-only at import time (CAD/model/topology helpers load lazily inside
export execution) and defines **zero public classes** so ``engine_api.json``
stays untouched.

Usage::

    python3 vibe_cading/tools/export.py --list [--tag TAG] [--query TEXT] [--source all|public|local] [--backend all|cadquery|build123d] [--json]
    python3 vibe_cading/tools/export.py --preset technic_beam_5stud [--format stl] [--out path.stl] [--params k=v ...] [--profile NAME] [--check-topology]
    python3 vibe_cading/tools/export.py vibe_cading.lego.technic_beam.LegoTechnicBeam --params length_in_studs=5 --out tmp/exports/beam.stl

Note: place the positional ``target`` before ``--params`` (which uses ``nargs="*"``).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from vibe_cading.tools.presets import (  # noqa: E402
    VALID_BACKENDS,
    VALID_FORMATS,
    VALID_SOURCES,
    get_preset,
    list_presets,
)

_SUFFIX_TO_FORMAT: dict[str, str] = {
    ".stl": "stl",
    ".step": "step",
    ".stp": "step",
}


def _resolve_format(
    explicit_format: str | None,
    out_path: Path | None,
    preset_format: str | None,
) -> str:
    """Resolve export format: explicit --format > --out suffix > preset format > 'step'."""
    if explicit_format is not None:
        return explicit_format
    if out_path is not None:
        inferred = _SUFFIX_TO_FORMAT.get(out_path.suffix.lower())
        if inferred is not None:
            return inferred
    if preset_format is not None:
        return preset_format
    return "step"


def _effective_pinned_profile(params: dict[str, Any]) -> str | None:
    raw = params.get("profile") or params.get("material")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def _print_preset_list(entries: list[dict[str, Any]], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(entries, indent=2))
        return
    if not entries:
        print("No presets found.")
        return
    for entry in entries:
        tags = ",".join(entry["tags"])
        meta = [entry["source"], entry["backend"], entry["format"]]
        if entry["pinned_profile"]:
            meta.append(f"pinned={entry['pinned_profile']}")
        if tags:
            meta.append(f"tags={tags}")
        print(f"  {entry['id']}  [{' | '.join(meta)}]")
        if entry["description"]:
            print(f"    {entry['description']}")
        print(f"    └─ {entry['model']}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export a single STEP or STL file on demand from a preset or model class."
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available public and local presets without building geometry.",
    )
    parser.add_argument("--tag", default=None, help="With --list, filter by exact tag (case-insensitive).")
    parser.add_argument("--query", default=None, help="With --list, case-insensitive substring filter.")
    parser.add_argument(
        "--source",
        choices=VALID_SOURCES,
        default="all",
        help="With --list, filter by registry source (default: all).",
    )
    parser.add_argument(
        "--backend",
        choices=("all",) + VALID_BACKENDS,
        default="all",
        help="With --list, filter by backend tag (default: all).",
    )
    parser.add_argument("--json", action="store_true", help="With --list, emit JSON output.")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Override path to the public preset manifest (default: build.toml).",
    )
    parser.add_argument(
        "--user-config",
        type=Path,
        default=None,
        help="Override path to the user preset manifest (default: local/presets.toml).",
    )
    parser.add_argument(
        "--preset",
        default=None,
        help="Preset ID to export from build.toml / local/presets.toml.",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Dotted model class path (mutually exclusive with --preset).",
    )
    parser.add_argument(
        "--format",
        dest="export_format",
        choices=VALID_FORMATS,
        default=None,
        help="Export format (overrides --out suffix and preset default).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output file path (default: ./tmp/exports/<id_or_ClassName>.<ext>).",
    )
    parser.add_argument(
        "--params",
        nargs="*",
        default=[],
        help="Constructor overrides as key=value pairs (merged over preset params; place positional target before --params).",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="Set PRINT_PROFILE before building; warns if effective params pin a different profile.",
    )
    parser.add_argument(
        "--stl-tolerance",
        type=float,
        default=0.03,
        help="Linear tessellation deflection in mm for STL export (default: 0.03).",
    )
    parser.add_argument(
        "--check-topology",
        action="store_true",
        help="Validate solid contiguity with check_topology.check_solid before succeeding.",
    )
    parser.add_argument(
        "--ignore",
        type=int,
        default=0,
        help="With --check-topology, allow N extra disconnected bodies (default: 0).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.list:
        if args.preset is not None or args.target is not None:
            parser.error("--list cannot be combined with --preset or a positional target")
        try:
            entries = list_presets(
                tag=args.tag,
                query=args.query,
                source=args.source,
                backend=args.backend,
                public_path=args.config,
                user_path=args.user_config,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        _print_preset_list(entries, as_json=args.json)
        return 0

    has_preset = args.preset is not None
    has_target = args.target is not None
    if has_preset == has_target:
        parser.error("provide exactly one of --preset <id> or a positional <module.ClassName>")

    if args.stl_tolerance <= 0:
        parser.error("--stl-tolerance must be > 0")

    preset_entry: dict[str, Any] | None = None
    if has_preset:
        try:
            preset_entry = get_preset(
                args.preset,
                public_path=args.config,
                user_path=args.user_config,
            )
        except KeyError:
            print(f"ERROR: Unknown preset {args.preset!r}. Use --list to inspect available presets.", file=sys.stderr)
            return 1
        except (FileNotFoundError, ValueError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        model_fqn = preset_entry["model"]
        base_params: dict[str, Any] = dict(preset_entry["params"])
        default_stem = preset_entry["id"]
        preset_format: str | None = preset_entry["format"]
    else:
        model_fqn = args.target
        base_params = {}
        default_stem = model_fqn.rsplit(".", 1)[-1]
        preset_format = None

    # Set PRINT_PROFILE before importing model_loader / print_settings so any
    # module-level resolution sees the confirmed profile.
    if args.profile:
        os.environ["PRINT_PROFILE"] = args.profile

    from vibe_cading.tools.model_loader import load_solid, parse_params

    try:
        cli_overrides = parse_params(args.params) if args.params else {}
    except ValueError as exc:
        print(f"ERROR: Invalid --params: {exc}", file=sys.stderr)
        return 1

    effective_params = {**base_params, **cli_overrides}
    fmt = _resolve_format(args.export_format, args.out, preset_format)
    out_path = args.out if args.out is not None else (Path.cwd() / "tmp" / "exports" / f"{default_stem}.{fmt}")

    # Surface the resolved tolerance profile and warn on conflicting pinned params.
    from vibe_cading.print_settings import get_profile

    active_prof = get_profile(args.profile)
    pinned = _effective_pinned_profile(effective_params)
    if args.profile and pinned and pinned != args.profile:
        print(
            f"WARNING: --profile {args.profile!r} requested, but effective params pin "
            f"{pinned!r} (which ignores PRINT_PROFILE). Pass --params profile={args.profile} "
            f"(or material={args.profile}) to override.",
            file=sys.stderr,
        )
    print(f"Profile: {active_prof.name}" + (f" (pinned param: {pinned})" if pinned else ""))

    try:
        _, solid = load_solid(model_fqn, effective_params)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: Failed to build {model_fqn}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.check_topology:
        from vibe_cading.tools.check_topology import check_solid

        if not check_solid(model_fqn, solid, ignore=args.ignore):
            return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if fmt == "step":
            solid.export_step(out_path)
        else:
            solid.export_stl(out_path, tolerance=args.stl_tolerance)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: Export failed for {out_path}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"WROTE {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
