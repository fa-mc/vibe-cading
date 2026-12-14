#!/usr/bin/env python3
"""
Central build script — generates STEP files from build.toml into output/.

Usage
-----
    python build.py              # build everything in build.toml
    python build.py --list       # list configured outputs without building
    python build.py --config path/to/other.toml
"""

import sys
import argparse
import tomllib
from pathlib import Path

import cadquery as cq

# Shared model-class loader.  ``ensure_models_on_path`` inserts the repo root
# on ``sys.path`` so that fully-qualified dotted paths in ``build.toml``
# (e.g. ``vibe_cading.mechanical.hinge.PrintInPlaceHinge`` or
# ``parts.arrma_vorteks_223s.motor_mount_plate.MotorMountPlate``) resolve.
# See ``vibe_cading/tools/model_loader.py`` for the full sys.path contract.
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for vibe_cading.* import
from vibe_cading.tools.model_loader import ensure_models_on_path, load_solid  # noqa: E402

REPO_ROOT  = Path(__file__).parent
OUTPUT_DIR = REPO_ROOT / "output"

ensure_models_on_path()


def _load_config(config_path: Path) -> list[dict]:
    with open(config_path, "rb") as f:
        return tomllib.load(f).get("build", [])


def build_all(
    config_path: Path,
    *,
    check_topology: bool = False,
    ignore_overrides: dict[str, int] | None = None,
) -> int:
    entries = _load_config(config_path)
    OUTPUT_DIR.mkdir(exist_ok=True)
    overrides = ignore_overrides or {}

    if check_topology:
        from vibe_cading.tools.check_topology import check_workplane

    passed = 0
    failed = 0
    for entry in entries:
        output_rel = entry["output"]
        model      = entry["model"]
        params     = entry.get("params", {})

        output_path = OUTPUT_DIR / output_rel
        output_path.parent.mkdir(parents=True, exist_ok=True)

        print(f"  building  {output_rel} ...", end=" ", flush=True)

        _, solid = load_solid(model, params)

        cq.exporters.export(solid, str(output_path))
        print("ok")

        if check_topology:
            ignore = overrides.get(model, 0)
            if check_workplane(model, solid, ignore=ignore):
                passed += 1
            else:
                failed += 1

    if check_topology:
        known_models = {entry["model"] for entry in entries}
        stale = sorted(set(overrides) - known_models)
        for model in stale:
            print(
                f"WARNING: --ignore-override for {model!r} matched no [[build]] entry.",
                file=sys.stderr,
            )
        print("=" * 64)
        print(f"Topology: {passed} / {len(entries)} targets passed, {failed} failed")
        return 0 if failed == 0 else 1
    return 0


def list_outputs(config_path: Path) -> None:
    for entry in _load_config(config_path):
        params = entry.get("params", {})
        param_str = ", ".join(f"{k}={v}" for k, v in params.items())
        print(f"  {entry['output']}")
        if param_str:
            print(f"    └─ {entry['model']}({param_str})")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build STEP files from build.toml")
    parser.add_argument("--config", default=str(REPO_ROOT / "build.toml"),
                        help="Path to build config (default: build.toml)")
    parser.add_argument("--list", action="store_true",
                        help="List configured outputs without building")
    parser.add_argument("--check-topology", action="store_true",
                        help="Validate solid contiguity of each built target in-memory")
    parser.add_argument("--ignore-override", action="append", default=[],
                        metavar="MODEL=N",
                        help="With --check-topology, allow N extra disconnected bodies for MODEL (repeatable)")
    args = parser.parse_args()

    config_path = Path(args.config)

    if args.list:
        list_outputs(config_path)
        return

    overrides: dict[str, int] = {}
    if args.ignore_override:
        from vibe_cading.tools.check_topology import parse_ignore_overrides
        overrides = parse_ignore_overrides(args.ignore_override)

    entries = _load_config(config_path)
    print(f"Building {len(entries)} output(s) → {OUTPUT_DIR}/")
    rc = build_all(
        config_path,
        check_topology=args.check_topology,
        ignore_overrides=overrides,
    )
    print("Done.")
    if rc != 0:
        sys.exit(rc)


if __name__ == "__main__":
    import subprocess
    import sys
    print("Checking license headers...")
    res = subprocess.run(["python3", "vibe_cading/tools/check_license_headers.py"])
    if res.returncode != 0:
        sys.exit(res.returncode)
    main()
