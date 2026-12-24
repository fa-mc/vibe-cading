# SPDX-License-Identifier: Apache-2.0

"""On-demand STEP / STL / 3MF exporter backed by the layered preset registry.

Replaces the legacy batch ``build.py`` → ``output/`` workflow with single-target
exports driven either by a named preset (``build.toml`` overlaid by
``local/presets.toml``) or by an arbitrary dotted class path.

Embeds a validated :class:`~vibe_cading.design.intent.ManufacturingIntent`
(v1.0) into ``.3mf`` (``Metadata/manufacturing_intent.json``) and ``.step``
(fenced ISO 10303-21 header comment) by default, and optionally writes a
``<stem>.intent.json`` sidecar or bundles ``Metadata/source.step`` inside
``.3mf``.

Stays stdlib-only at import time (CAD/model/topology helpers load lazily inside
export execution) and defines **zero public classes** so ``engine_api.json``
stays untouched.

Usage::

    python3 vibe_cading/tools/export.py --list [--tag TAG] [--query TEXT] [--source all|public|local] [--backend all|cadquery|build123d] [--json]
    python3 vibe_cading/tools/export.py --preset technic_beam_5stud [--format step|stl|3mf] [--out path.3mf] [--embed-step] [--intent-sidecar] [--no-intent] [--params k=v ...] [--profile NAME] [--check-topology]
    python3 vibe_cading/tools/export.py vibe_cading.lego.technic_beam.LegoTechnicBeam --params length_in_studs=5 --out tmp/exports/beam.3mf

Note: place the positional ``target`` before ``--params`` (which uses ``nargs="*"``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
    ".3mf": "3mf",
}


def _params_sha256(params: dict[str, Any]) -> str | None:
    if not params:
        return None
    try:
        canonical = json.dumps(
            params, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _resolve_package_version() -> str | None:
    try:
        import vibe_cading

        ver = getattr(vibe_cading, "__version__", None)
        return str(ver) if isinstance(ver, str) and ver.strip() else None
    except Exception:  # noqa: BLE001
        return None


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
        if entry.get("profile"):
            meta.append(f"profile={entry['profile']}")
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
        description="Export a single STEP, STL, or 3MF file on demand from a preset or model class."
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
        help="Tolerance profile override for this export (overrides preset profile and PRINT_PROFILE).",
    )
    parser.add_argument(
        "--stl-tolerance",
        type=float,
        default=0.03,
        help="Linear tessellation deflection in mm for STL / 3MF export (default: 0.03).",
    )
    parser.add_argument(
        "--embed-step",
        action="store_true",
        help="With --format 3mf, also bundle exact B-Rep geometry at Metadata/source.step.",
    )
    parser.add_argument(
        "--intent-sidecar",
        action="store_true",
        help="Write a sibling <stem>.intent.json ManufacturingIntent sidecar next to the output.",
    )
    parser.add_argument(
        "--no-intent",
        action="store_true",
        help="Disable automatic ManufacturingIntent embedding in .3mf and .step outputs.",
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
    if args.no_intent and args.intent_sidecar:
        parser.error("--no-intent cannot be combined with --intent-sidecar")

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
        preset_profile: str | None = preset_entry.get("profile")
    else:
        model_fqn = args.target
        base_params = {}
        default_stem = model_fqn.rsplit(".", 1)[-1]
        preset_format = None
        preset_profile = None

    from vibe_cading.tools.model_loader import (
        load_model_with_profile_reads,
        parse_params,
    )

    try:
        cli_overrides = parse_params(args.params) if args.params else {}
    except ValueError as exc:
        print(f"ERROR: Invalid --params: {exc}", file=sys.stderr)
        return 1

    effective_params = {**base_params, **cli_overrides}
    fmt = _resolve_format(args.export_format, args.out, preset_format)
    if args.embed_step and fmt != "3mf":
        print("ERROR: --embed-step is only supported when exporting format '3mf'.", file=sys.stderr)
        return 1
    out_path = args.out if args.out is not None else (Path.cwd() / "tmp" / "exports" / f"{default_stem}.{fmt}")

    # Precedence: CLI --profile > preset top-level profile > active PRINT_PROFILE / .env > fdm_standard.
    if args.profile is not None and not args.profile.strip():
        print("ERROR: --profile must be a non-empty profile name.", file=sys.stderr)
        return 1
    cli_profile = args.profile.strip() if args.profile is not None else None
    selected_profile = cli_profile or preset_profile

    from vibe_cading.print_settings import get_profile

    try:
        active_prof = get_profile(
            selected_profile,
            strict=(selected_profile is not None),
        )
    except ValueError as exc:
        print(f"ERROR: Failed to load tolerance profile {selected_profile!r}: {exc}", file=sys.stderr)
        return 1
    pinned = _effective_pinned_profile(effective_params)
    cli_pinned = _effective_pinned_profile(cli_overrides)
    if cli_profile and pinned and pinned != cli_profile:
        print(
            f"WARNING: --profile {cli_profile!r} requested, but effective params pin "
            f"{pinned!r}. Pass --params profile={cli_profile} "
            f"(or material={cli_profile}) to override.",
            file=sys.stderr,
        )
    elif preset_profile and not cli_profile and pinned and not cli_pinned and pinned != preset_profile:
        print(
            f"WARNING: preset profile={preset_profile!r} conflicts with preset params "
            f"pinning {pinned!r}.",
            file=sys.stderr,
        )
    print(f"Profile: {active_prof.name}" + (f" (pinned param: {pinned})" if pinned else ""))

    try:
        instance, solid, asm, observed_reads = load_model_with_profile_reads(
            model_fqn,
            effective_params,
            profile=selected_profile,
            assembly_name=default_stem,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: Failed to build {model_fqn}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.check_topology:
        from vibe_cading.tools.check_topology import check_solid

        if not check_solid(model_fqn, solid, ignore=args.ignore):
            return 1

    if solid.is_empty:
        print(f"ERROR: Export failed for {out_path}: Solid is empty", file=sys.stderr)
        return 1

    intent_obj = None
    if not args.no_intent and (fmt in ("step", "3mf") or args.intent_sidecar):
        from vibe_cading.design.intent import synthesize_intent
        from vibe_cading.design.protocol import get_manufacturing_intent

        try:
            declared_intent = get_manufacturing_intent(instance)
        except Exception as exc:  # noqa: BLE001
            print(
                f"ERROR: Failed to read manufacturing intent from {model_fqn}: "
                f"{type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
            return 1

        bb = solid.bounding_box()
        profile_applied = bool(observed_reads)
        effective_prof = observed_reads[0] if observed_reads else active_prof
        if len(observed_reads) > 1:
            prof_names = ", ".join(p.name for p in observed_reads)
            print(
                f"WARNING: multiple tolerance profiles observed during build ({prof_names}); "
                f"tolerances records primary profile {effective_prof.name!r} and all observed "
                "profiles are stored in extensions['x-vibe-cading']['profiles_observed'].",
                file=sys.stderr,
            )
        intent_obj = synthesize_intent(
            declared=declared_intent,
            part_name=default_stem,
            title=(
                preset_entry["description"]
                if preset_entry is not None and preset_entry.get("description")
                else default_stem
            ),
            summary=(
                preset_entry["description"]
                if preset_entry is not None and preset_entry.get("description")
                else ""
            ),
            tags=preset_entry["tags"] if preset_entry is not None else (),
            bbox_mm=(
                (bb.xmin, bb.ymin, bb.zmin),
                (bb.xmax, bb.ymax, bb.zmax),
            ),
            body_count=max(1, int(solid.solid_count)),
            source_format=fmt,  # type: ignore[arg-type]
            profile_name=effective_prof.name,
            profile_process=effective_prof.process,
            profile_applied=profile_applied,
            profile_grades=effective_prof if profile_applied else None,
            profiles_observed=observed_reads if len(observed_reads) > 1 else None,
            generator_version=_resolve_package_version(),
            model_fqn=model_fqn,
            preset_id=preset_entry["id"] if preset_entry is not None else None,
            params_sha256=_params_sha256(effective_params),
            notes=preset_entry["notes"] if preset_entry is not None and preset_entry.get("notes") else None,
        )
        if asm is not None and not intent_obj.part.bodies:
            from dataclasses import replace

            intent_obj = replace(
                intent_obj,
                part=replace(intent_obj.part, bodies=asm.to_body_specs()),
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sidecar_intent = intent_obj
    try:
        if fmt == "step":
            step_intent = intent_obj
            if (
                step_intent is not None
                and step_intent.geometry_ref is not None
                and step_intent.geometry_ref.source_sha256 is not None
            ):
                from dataclasses import replace

                step_intent = replace(
                    step_intent,
                    geometry_ref=replace(
                        step_intent.geometry_ref, source_sha256=None
                    ),
                )
                sidecar_intent = step_intent
            if asm is not None:
                asm.export_step(out_path, intent=step_intent)
            else:
                solid.export_step(out_path, intent=step_intent)
        elif fmt == "3mf":
            source_step_bytes: bytes | None = None
            threemf_intent = intent_obj
            if args.embed_step:
                import tempfile
                from dataclasses import replace

                step_intent = intent_obj
                if (
                    step_intent is not None
                    and step_intent.geometry_ref is not None
                    and step_intent.geometry_ref.source_sha256 is not None
                ):
                    step_intent = replace(
                        step_intent,
                        geometry_ref=replace(
                            step_intent.geometry_ref, source_sha256=None
                        ),
                    )
                with tempfile.TemporaryDirectory() as tmp_step_dir:
                    tmp_step_path = Path(tmp_step_dir) / "source.step"
                    if asm is not None:
                        asm.export_step(tmp_step_path, intent=step_intent)
                    else:
                        solid.export_step(tmp_step_path, intent=step_intent)
                    source_step_bytes = tmp_step_path.read_bytes()
                if threemf_intent is not None and threemf_intent.geometry_ref is not None:
                    step_sha = hashlib.sha256(source_step_bytes).hexdigest()
                    threemf_intent = replace(
                        threemf_intent,
                        geometry_ref=replace(
                            threemf_intent.geometry_ref, source_sha256=step_sha
                        ),
                    )
                    sidecar_intent = threemf_intent
            elif (
                threemf_intent is not None
                and threemf_intent.geometry_ref is not None
                and threemf_intent.geometry_ref.source_sha256 is not None
            ):
                from dataclasses import replace

                threemf_intent = replace(
                    threemf_intent,
                    geometry_ref=replace(
                        threemf_intent.geometry_ref, source_sha256=None
                    ),
                )
                sidecar_intent = threemf_intent
            if asm is not None:
                asm.export_3mf(
                    out_path,
                    tolerance=args.stl_tolerance,
                    intent=threemf_intent,
                    embed_step=args.embed_step,
                    source_step_bytes=source_step_bytes,
                )
            else:
                solid.export_3mf(
                    out_path,
                    tolerance=args.stl_tolerance,
                    name=default_stem,
                    intent=threemf_intent,
                    embed_step=args.embed_step,
                    source_step_bytes=source_step_bytes,
                )
        else:
            if asm is not None:
                asm.export_stl(out_path, tolerance=args.stl_tolerance)
            else:
                solid.export_stl(out_path, tolerance=args.stl_tolerance)
            if (
                args.intent_sidecar
                and sidecar_intent is not None
                and sidecar_intent.geometry_ref is not None
            ):
                from dataclasses import replace

                stl_sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
                sidecar_intent = replace(
                    sidecar_intent,
                    geometry_ref=replace(
                        sidecar_intent.geometry_ref, source_sha256=stl_sha
                    ),
                )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: Export failed for {out_path}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"WROTE {out_path}")
    if args.intent_sidecar and sidecar_intent is not None:
        from vibe_cading.design.intent import sidecar_path_for, write_intent_sidecar

        sidecar_path = write_intent_sidecar(sidecar_path_for(out_path), sidecar_intent)
        print(f"WROTE {sidecar_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
