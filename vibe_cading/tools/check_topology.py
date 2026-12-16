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

#!/usr/bin/env python3
"""
Topological validation tool for CadQuery models and STEP files.
Detects disconnected geometric bodies (floating artifacts, un-merged unions).
"""

import sys
import os
import argparse
import tomllib
from pathlib import Path
from typing import Any

# vibe_cading/tools/model_loader.py owns sys.path management.  Add REPO_ROOT
# here so the ``from vibe_cading.tools.model_loader import …`` resolves; the
# loader then inserts REPO_ROOT + MODELS_DIR idempotently for the model
# imports below.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from vibe_cading.geometry import Solid  # noqa: E402
from vibe_cading.tools.model_loader import instantiate, parse_params, resolve_solid  # noqa: E402
from vibe_cading.tools.step_primitives import as_solid, load_step  # noqa: E402


def load_target(target: str, kwargs: dict) -> Solid:
    if target.lower().endswith(('.step', '.stp')):
        return load_step(target).solid

    parts = target.split(".")
    if len(parts) < 2:
        print("Error: Target must be a .step file or a python module path (e.g. vibe_cading.lego.gears.Gear)", file=sys.stderr)
        sys.exit(1)

    class_name = parts[-1]

    try:
        instance = instantiate(target, kwargs)
    except ModuleNotFoundError as e:
        print(f"Error loading module {'.'.join(parts[:-1])}: {e}", file=sys.stderr)
        sys.exit(1)
    except AttributeError:
        print(f"Error: Class {class_name} not found in {'.'.join(parts[:-1])}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error instantiating {target}: {e}", file=sys.stderr)
        raise e

    resolved = resolve_solid(instance, missing="instance")
    if resolved is instance:
        try:
            return Solid.from_native(instance)
        except (TypeError, ValueError):
            print(f"Error: Instance of {class_name} has no '.solid' property and is not a valid geometry object.", file=sys.stderr)
            sys.exit(1)
    return resolved


def check_solid(
    target_label: str,
    solid: Any,
    ignore: int = 0,
    export: bool = False,
) -> bool:
    """Validate that *solid* contains at most ``ignore + 1`` solid bodies.

    Returns True on PASS, False on FAIL.
    """
    s = as_solid(solid, label=target_label)
    solids = s.solids()
    num_solids = len(solids)

    if num_solids == 0:
        print("ERROR: Result contains no solids at all (empty geometry).")
        return False

    expected_solids = ignore + 1

    if num_solids > expected_solids:
        print(f"\n[FAIL] Topological Error: Found {num_solids} disconnected solid bodies (expected {expected_solids}).")
        print("This typically indicates floating artifacts, failed boolean cuts, or un-merged outer components.")
        print("\nBreakdown by Volume:")

        sorted_solids = sorted(enumerate(solids, 1), key=lambda x: x[1].volume, reverse=True)

        for idx, body in sorted_solids:
            vol = body.volume
            print(f"  Solid {idx}: {vol:10.2f} mm³")
            if export:
                out_path = f"tmp/topology_error_{target_label.split('.')[-1]}_body_{idx}.step"
                body.export_step(out_path)
                print(f"    -> Exported: {out_path}")
        return False

    print(f"\n[PASS] Topology is contiguous. Found {num_solids} solid(s).")
    return True


check_workplane = check_solid


def parse_ignore_overrides(raw: list[str]) -> dict[str, int]:
    overrides: dict[str, int] = {}
    for item in raw:
        if "=" not in item:
            raise ValueError(f"Expected MODEL=N for --ignore-override, got {item!r}")
        model, count_str = item.rsplit("=", 1)
        overrides[model.strip()] = int(count_str.strip())
    return overrides


def run_config_batch(
    config_path: Path,
    ignore_overrides: dict[str, int],
    from_output: Path | None = None,
    export: bool = False,
) -> int:
    """Validate every ``[[build]]`` target in *config_path* in a single process.

    When *from_output* is set, loads the pre-exported STEP files from
    ``<from_output>/<entry.output>`` (avoiding a redundant rebuild right after
    ``python build.py`` while also verifying the exported STEP artifacts).
    """
    with open(config_path, "rb") as f:
        entries = tomllib.load(f).get("build", [])

    total = len(entries)
    passed = 0
    failed = 0
    for entry in entries:
        model = entry["model"]
        params = entry.get("params", {})
        ignore = ignore_overrides.get(model, 0)
        if from_output is not None:
            step_path = from_output / entry["output"]
            print(f"::: {model} [{step_path}] (--ignore {ignore})")
            if not step_path.exists():
                print(f"ERROR: expected STEP artifact not found: {step_path}")
                failed += 1
                print()
                continue
            workplane = load_target(str(step_path), {})
        else:
            print(f"::: {model} (--ignore {ignore})")
            workplane = load_target(model, params)

        if check_solid(model, workplane, ignore=ignore, export=export):
            passed += 1
        else:
            failed += 1
        print()

    known_models = {entry["model"] for entry in entries}
    for model in sorted(set(ignore_overrides) - known_models):
        print(
            f"WARNING: --ignore-override for {model!r} matched no [[build]] entry.",
            file=sys.stderr,
        )

    print("=" * 64)
    print(f"{passed} / {total} targets passed, {failed} failed")
    return 0 if failed == 0 else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Check CAD topology for disconnected floating bodies.")
    parser.add_argument("target", nargs="?", help="Module path (vibe_cading.pkg.Class) or .step file")
    parser.add_argument("--params", nargs="*", help="key=value constructor args for python classes", default=[])
    parser.add_argument("--export", action="store_true", help="Export floating bodies to tmp/ as STEP files if found")
    parser.add_argument("--ignore", type=int, default=0, help="Allow exactly N disconnected bodies if intentional (default: 0)")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Batch-validate every [[build]] entry in a build.toml manifest in one Python process.",
    )
    parser.add_argument(
        "--from-output",
        type=Path,
        default=None,
        help="With --config, load pre-built STEP files from this directory instead of rebuilding each class.",
    )
    parser.add_argument(
        "--ignore-override",
        action="append",
        default=[],
        metavar="MODEL=N",
        help="With --config, allow N extra disconnected bodies for a specific FQ model path (repeatable).",
    )

    args = parser.parse_args()

    if args.config is not None:
        overrides = parse_ignore_overrides(args.ignore_override)
        sys.exit(
            run_config_batch(
                args.config,
                ignore_overrides=overrides,
                from_output=args.from_output,
                export=args.export,
            )
        )

    if not args.target:
        parser.error("either a positional target or --config is required")

    # Parse kwargs.  ``tools.model_loader.parse_params`` skips entries with
    # no ``=`` by raising; preserve the legacy "skip silently" behavior here
    # by filtering before delegating, since the legacy parser used
    # ``continue`` on missing ``=``.
    kwargs = parse_params([p for p in args.params if "=" in p])

    # ``tools.model_loader.instantiate`` calls ``ensure_models_on_path``
    # internally, so no explicit sys.path mutation is needed here.

    print(f"Loading '{args.target}'...")
    workplane = load_target(args.target, kwargs)

    ok = check_solid(args.target, workplane, ignore=args.ignore, export=args.export)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
