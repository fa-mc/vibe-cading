#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Two-layer guard keeping CAD kernel backends out of backend-neutral surfaces.

Enforces two invariants across all backend-agnostic modules:

**Layer A — static AST guard.** Parses every scanned file and rejects any
``import cadquery`` / ``from cadquery ...`` / ``import build123d`` /
``from build123d ...`` statement (top-level or local), except function-local
outward interop converters (``to_cadquery``, ``to_build123d``) inside
``vibe_cading/geometry/_interop.py``.

**Layer B — clean-subprocess runtime check.** Imports every backend-neutral
public module in a fresh Python interpreter and asserts zero ``cadquery``,
``build123d``, or ``OCP`` modules appear in ``sys.modules``, and asserts bare
``import vibe_cading`` leaves ``vibe_cading.print_settings`` and
``vibe_cading.geometry`` unloaded.

Note: deliberately defines zero classes so ``engine_api.json`` stays unaffected.
"""

from __future__ import annotations

import ast
import os
import pathlib
import subprocess
import sys

_FORBIDDEN_BACKENDS: tuple[str, ...] = ("cadquery", "build123d")
_STRICT_ZERO_OCP_EXTRA_FORBIDDEN: tuple[str, ...] = ("OCP", "trimesh", "manifold3d")
_STRICT_ZERO_OCP_FORBIDDEN: tuple[str, ...] = (
    _FORBIDDEN_BACKENDS + _STRICT_ZERO_OCP_EXTRA_FORBIDDEN
)
_FORBIDDEN_RUNTIME_ROOTS: tuple[str, ...] = ("cadquery", "build123d", "OCP")

_SINGLE_FILES: tuple[str, ...] = (
    "vibe_cading/__init__.py",
    "vibe_cading/_user_config.py",
    "vibe_cading/protocols.py",
    "vibe_cading/print_settings.py",
    "vibe_cading/lego/constants.py",
    "vibe_cading/mechanical/protocols.py",
    "vibe_cading/mechanical/_intent_helpers.py",
    "vibe_cading/mechanical/screws/__init__.py",
    "vibe_cading/mechanical/screws/constants.py",
    "vibe_cading/mechanical/screws/protocol.py",
    "vibe_cading/mechanical/nuts/__init__.py",
    "vibe_cading/mechanical/nuts/protocol.py",
    "vibe_cading/mechanical/joints/__init__.py",
    "vibe_cading/mechanical/joints/protocol.py",
    "vibe_cading/mechanical/gears/__init__.py",
    "vibe_cading/mechanical/gears/base.py",
    "vibe_cading/mechanical/belts/__init__.py",
    "vibe_cading/mechanical/belts/spec.py",
    "vibe_cading/mechanical/threads/__init__.py",
    "vibe_cading/mechanical/threads/spec.py",
    "vibe_cading/lego/belts/__init__.py",
    "vibe_cading/mechanical/enclosures/__init__.py",
    "vibe_cading/mechanical/bearings/__init__.py",
    "vibe_cading/mechanical/mounts/__init__.py",
    "vibe_cading/rc/wheels/__init__.py",
    "vibe_cading/rc/wheels/faces/__init__.py",
    "vibe_cading/rc/wheels/faces/protocol.py",
    "vibe_cading/lego_adapters/motors/__init__.py",
    "vibe_cading/lego_adapters/motors/_constants.py",
    "vibe_cading/lego_adapters/motors/_intent_helpers.py",
    "vibe_cading/lego_adapters/servos/_intent_helpers.py",
    "vibe_cading/lego_adapters/servos/injs2065/__init__.py",
)

_SCAN_DIRS: tuple[str, ...] = (
    "vibe_cading/design",
    "vibe_cading/geometry",
    "vibe_cading/tools",
    "vibe_cading/mcp",
)

_STRICT_ZERO_OCP_FILES: tuple[str, ...] = (
    "vibe_cading/geometry/_color.py",
    "vibe_cading/geometry/glb.py",
    "vibe_cading/geometry/threemf.py",
    "vibe_cading/print_settings.py",
    "vibe_cading/lego/constants.py",
    "vibe_cading/mechanical/screws/constants.py",
    "vibe_cading/mechanical/belts/spec.py",
    "vibe_cading/mechanical/threads/spec.py",
    "vibe_cading/mechanical/_intent_helpers.py",
    "vibe_cading/lego_adapters/motors/_constants.py",
    "vibe_cading/lego_adapters/motors/_intent_helpers.py",
    "vibe_cading/lego_adapters/servos/_intent_helpers.py",
    "vibe_cading/tools/select_affected_tests.py",
)

_STRICT_ZERO_OCP_DIRS: tuple[str, ...] = (
    "vibe_cading/design",
)

_ALLOW_LOCAL_BY_RELPATH: dict[str, frozenset[str]] = {
    "vibe_cading/geometry/_interop.py": frozenset(
        {"to_cadquery", "to_build123d", "to_cadquery_assembly", "to_build123d_assembly"}
    ),
}

LAYER_B_MODULES: tuple[str, ...] = (
    "vibe_cading",
    "vibe_cading._user_config",
    "vibe_cading.design",
    "vibe_cading.design.schema",
    "vibe_cading.design.assets",
    "vibe_cading.design.intent",
    "vibe_cading.design.protocol",
    "vibe_cading.geometry",
    "vibe_cading.geometry._color",
    "vibe_cading.geometry.assembly",
    "vibe_cading.geometry.glb",
    "vibe_cading.geometry.threemf",
    "vibe_cading.protocols",
    "vibe_cading.print_settings",
    "vibe_cading.lego.constants",
    "vibe_cading.mechanical.protocols",
    "vibe_cading.mechanical._intent_helpers",
    "vibe_cading.mechanical.screws.constants",
    "vibe_cading.mechanical.screws.protocol",
    "vibe_cading.mechanical.nuts.protocol",
    "vibe_cading.mechanical.joints.protocol",
    "vibe_cading.mechanical.gears.base",
    "vibe_cading.mechanical.enclosures.cable_clip",
    "vibe_cading.mechanical.enclosures.electronics_enclosure",
    "vibe_cading.mechanical.enclosures.gridfinity_bin",
    "vibe_cading.mechanical.enclosures.hinged_storage_box",
    "vibe_cading.mechanical.enclosures.threaded_container",
    "vibe_cading.mechanical.mounts",
    "vibe_cading.mechanical.mounts.desk_clamp_hook",
    "vibe_cading.mechanical.mounts.device_stand",
    "vibe_cading.mechanical.mounts.mounting_bracket",
    "vibe_cading.mechanical.mounts.stepper_motor_mount",
    "vibe_cading.rc.wheels.hub_interfaces",
    "vibe_cading.rc.wheels.faces.protocol",
    "vibe_cading.tools.model_loader",
    "vibe_cading.tools.design_build",
    "vibe_cading.tools.presets",
    "vibe_cading.tools.export",
    "vibe_cading.tools.preview",
    "vibe_cading.tools.dfam_check",
    "vibe_cading.tools.structural_check",
    "vibe_cading.tools.render_png",
    "vibe_cading.tools.render_3d",
    "vibe_cading.tools.select_affected_tests",
    "vibe_cading.tools.step_primitives",
    "vibe_cading.mcp.tools",
    "vibe_cading._b123d_utils",
    "vibe_cading.mechanical.holes",
    "vibe_cading.mechanical.couplers",
    "vibe_cading.mechanical.bearings",
    "vibe_cading.mechanical.bearings.bearing",
    "vibe_cading.mechanical.bearings.pillow_block",
    "vibe_cading.mechanical.inserts",
    "vibe_cading.mechanical.magnets",
    "vibe_cading.mechanical.standoffs",
    "vibe_cading.mechanical.enclosures.knob",
    "vibe_cading.mechanical.enclosures.pcb_standoff",
    "vibe_cading.mechanical.enclosures.ventilation",
    "vibe_cading.mechanical.enclosures.zip_tie",
    "vibe_cading.mechanical.joints.dovetail",
    "vibe_cading.mechanical.joints.snap_fit",
    "vibe_cading.mechanical.screws._thread_helpers",
    "vibe_cading.mechanical.screws.drives",
    "vibe_cading.mechanical.screws.metric",
    "vibe_cading.mechanical.screws.imperial",
    "vibe_cading.mechanical.screws.plastics",
    "vibe_cading.mechanical.screws.setscrew",
    "vibe_cading.mechanical.screws.wood",
    "vibe_cading.mechanical.nuts.metric",
    "vibe_cading.mechanical.nuts.tnut",
    "vibe_cading.mechanical.hinge",
    "vibe_cading.mechanical.gears.spur",
    "vibe_cading.mechanical.gears.helical",
    "vibe_cading.mechanical.gears.bevel",
    "vibe_cading.mechanical.gears.rack",
    "vibe_cading.mechanical.gears.ring",
    "vibe_cading.mechanical.gears.planetary",
    "vibe_cading.mechanical.belts",
    "vibe_cading.mechanical.belts.spec",
    "vibe_cading.mechanical.belts.pulley",
    "vibe_cading.mechanical.belts.belt",
    "vibe_cading.mechanical.belts.drive",
    "vibe_cading.mechanical.threads",
    "vibe_cading.mechanical.threads.spec",
    "vibe_cading.mechanical.threads.thread",
    "vibe_cading.lego",
    "vibe_cading.lego.belts",
    "vibe_cading.lego.belts.pulley",
    "vibe_cading.lego.belts.belt",
    "vibe_cading.lego.belts.drive",
    "vibe_cading.lego.belts.diff_pulley",
    "vibe_cading.lego.block",
    "vibe_cading.lego.cutters",
    "vibe_cading.lego.cutters.hole_mouth_selector",
    "vibe_cading.lego.cutters.technic_axle_hole",
    "vibe_cading.lego.cutters.technic_diff_65414_coupler",
    "vibe_cading.lego.cutters.technic_pin_hole",
    "vibe_cading.lego.gears.gear_28t",
    "vibe_cading.lego.technic_axle",
    "vibe_cading.lego.technic_beam",
    "vibe_cading.lego.technic_beam_perp",
    "vibe_cading.lego.technic_l_liftarm",
    "vibe_cading.mechanical.calibration",
    "vibe_cading.mechanical.calibration._layout",
    "vibe_cading.mechanical.calibration.m3_fit_gauge",
    "vibe_cading.mechanical.calibration.technic_axle_fit_gauge",
    "vibe_cading.mechanical.calibration.profile_calibration_gauge",
    "vibe_cading.rc",
    "vibe_cading.rc.arrma_223s_esc_mount",
    "vibe_cading.rc.arrma_granite_wing_spacer",
    "vibe_cading.rc.freespin_hex_hub",
    "vibe_cading.rc.hex_hub_bearing",
    "vibe_cading.rc.hex_hub_bearing.bearing_hex_housing",
    "vibe_cading.rc.hex_hub_bearing.hex_hub_nut",
    "vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing",
    "vibe_cading.rc.servo",
    "vibe_cading.rc.servo.injs2065",
    "vibe_cading.rc.servo.sg90",
    "vibe_cading.rc.wheels",
    "vibe_cading.rc.wheels._barrel_shell",
    "vibe_cading.rc.wheels.assembly",
    "vibe_cading.rc.wheels.core",
    "vibe_cading.rc.wheels.faces",
    "vibe_cading.rc.wheels.faces._common",
    "vibe_cading.rc.wheels.faces.mesh",
    "vibe_cading.rc.wheels.faces.monster_beetle",
    "vibe_cading.rc.wheels.hub",
    "vibe_cading.rc.wheels.modular_assembly",
    "vibe_cading.rc.wheels.rim",
    "vibe_cading.rc.wheels.specs",
    "parts.arrma_vorteks_223s.motor_mount_plate",
    "vibe_cading.lego_adapters",
    "vibe_cading.lego_adapters._wall_helpers",
    "vibe_cading.lego_adapters.axle_hex_hub",
    "vibe_cading.lego_adapters.axle_hex_hub.axle_hex_hub_adapter",
    "vibe_cading.lego_adapters.axle_hex_hub.compression_collet",
    "vibe_cading.lego_adapters.axle_hex_hub.hex_insert_hub",
    "vibe_cading.lego_adapters.axle_to_pin_bore_adapter",
    "vibe_cading.lego_adapters.motors",
    "vibe_cading.lego_adapters.motors._constants",
    "vibe_cading.lego_adapters.motors._coupler_helpers",
    "vibe_cading.lego_adapters.motors._intent_helpers",
    "vibe_cading.lego_adapters.motors.mod1_hex_gear",
    "vibe_cading.lego_adapters.motors.motor_540_couplers",
    "vibe_cading.lego_adapters.motors.motor_540_kit",
    "vibe_cading.lego_adapters.motors.motor_540_mount",
    "vibe_cading.lego_adapters.poweredup_hub",
    "vibe_cading.lego_adapters.poweredup_hub.assembly",
    "vibe_cading.lego_adapters.poweredup_hub.battery_tray",
    "vibe_cading.lego_adapters.poweredup_hub.battery_tray_cap",
    "vibe_cading.lego_adapters.poweredup_hub.cover",
    "vibe_cading.lego_adapters.poweredup_hub.housing",
    "vibe_cading.lego_adapters.poweredup_hub.latch_geometry",
    "vibe_cading.lego_adapters.servos._intent_helpers",
    "vibe_cading.lego_adapters.servos.cam_utils",
    "vibe_cading.lego_adapters.servos.injs2065",
    "vibe_cading.lego_adapters.servos.injs2065.servo_mount",
    "vibe_cading.lego_adapters.servos.sg90.servo_mount",
    "vibe_cading.lego_adapters.servos.shaft_body",
    "vibe_cading.lego_adapters.servos.shaft_crown",
    "vibe_cading.lego_adapters.servos.shaft_with_saver",
    "vibe_cading.lego_adapters.servos.spring_seat_washer",
    "vibe_cading.lego_adapters.technic_axle_to_bearing_sleeve",
    "vibe_cading.lego_adapters.technic_pin_hole_bushing",
)

# Backwards-compatible alias kept for callers importing the PR 1 constant name.
PR1_LAYER_B_MODULES = LAYER_B_MODULES


def _matches_prefix(name: str | None, prefixes: tuple[str, ...]) -> str | None:
    if not name:
        return None
    for prefix in prefixes:
        if name == prefix or name.startswith(prefix + "."):
            return prefix
    return None


def _scan_node_for_imports(
    node: ast.AST,
    *,
    display_path: str,
    allow_local_funcs: frozenset[str],
    forbidden: tuple[str, ...],
    violations: list[str],
) -> None:
    if isinstance(node, ast.Import):
        for alias in node.names:
            mod = _matches_prefix(alias.name, forbidden)
            if mod is not None:
                violations.append(
                    f"{display_path}:{node.lineno}: forbidden import {alias.name}"
                )
        return

    if isinstance(node, ast.ImportFrom):
        if node.level == 0:
            mod = _matches_prefix(node.module, forbidden)
            if mod is not None:
                violations.append(
                    f"{display_path}:{node.lineno}: forbidden import {node.module}"
                )
        return

    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if node.name in allow_local_funcs:
            return

    for child in ast.iter_child_nodes(node):
        _scan_node_for_imports(
            child,
            display_path=display_path,
            allow_local_funcs=frozenset(),
            forbidden=forbidden,
            violations=violations,
        )


def check_file_ast(
    path: pathlib.Path,
    *,
    allow_local_funcs: frozenset[str] = frozenset(),
    repo_root: pathlib.Path | None = None,
    forbidden: tuple[str, ...] = _FORBIDDEN_BACKENDS,
) -> list[str]:
    """Return formatted AST violation lines for *path*."""
    display = str(path.relative_to(repo_root)) if repo_root is not None else str(path)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=display)
    except SyntaxError as exc:  # pragma: no cover
        return [f"{display}:{exc.lineno or 0}: syntax error {exc.msg}"]

    violations: list[str] = []
    if isinstance(tree, ast.Module):
        for stmt in tree.body:
            _scan_node_for_imports(
                stmt,
                display_path=display,
                allow_local_funcs=allow_local_funcs,
                forbidden=forbidden,
                violations=violations,
            )
    return violations


def _collect_paths(
    repo_root: pathlib.Path,
    single_files: tuple[str, ...],
    scan_dirs: tuple[str, ...],
) -> list[pathlib.Path]:
    files: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()

    for rel in single_files:
        candidate = repo_root / rel
        if candidate.exists() and candidate not in seen:
            seen.add(candidate)
            files.append(candidate)

    for rel_dir in scan_dirs:
        base = repo_root / rel_dir
        if not base.exists():
            continue
        for candidate in sorted(base.rglob("*.py")):
            if "__pycache__" in candidate.parts or "tmp" in candidate.parts:
                continue
            if candidate not in seen:
                seen.add(candidate)
                files.append(candidate)

    return files


def collect_scanned_files(repo_root: pathlib.Path) -> list[pathlib.Path]:
    """Return the ordered list of files covered by Layer A in *repo_root*."""
    return _collect_paths(repo_root, _SINGLE_FILES, _SCAN_DIRS)


def collect_strict_zero_ocp_files(repo_root: pathlib.Path) -> list[pathlib.Path]:
    """Return files subject to strict zero-OCP / zero-mesh static AST enforcement."""
    return _collect_paths(repo_root, _STRICT_ZERO_OCP_FILES, _STRICT_ZERO_OCP_DIRS)


def find_strict_zero_ocp_violations(
    repo_root: pathlib.Path,
    extra_files: list[pathlib.Path] | None = None,
) -> list[str]:
    """Reject any cadquery/build123d/OCP/trimesh/manifold3d import in strict zero-OCP files."""
    violations: list[str] = []
    all_files = collect_strict_zero_ocp_files(repo_root)
    if extra_files:
        all_files.extend(extra_files)
    for path in all_files:
        base_root = repo_root if path.is_relative_to(repo_root) else None
        violations.extend(
            check_file_ast(
                path,
                repo_root=base_root,
                forbidden=_STRICT_ZERO_OCP_FORBIDDEN,
            )
        )
    return violations


def find_ast_violations(
    repo_root: pathlib.Path,
    extra_files: list[pathlib.Path] | None = None,
) -> list[str]:
    """Run Layer A across all scanned files (plus strict zero-OCP/zero-mesh guard)."""
    violations: list[str] = []
    all_files = collect_scanned_files(repo_root)
    if extra_files:
        all_files.extend(extra_files)

    for path in all_files:
        try:
            rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            rel = str(path)
        allow_funcs = _ALLOW_LOCAL_BY_RELPATH.get(rel, frozenset())
        base_root = repo_root if path.is_relative_to(repo_root) else None
        violations.extend(
            check_file_ast(path, allow_local_funcs=allow_funcs, repo_root=base_root)
        )

    for path in collect_strict_zero_ocp_files(repo_root):
        base_root = repo_root if path.is_relative_to(repo_root) else None
        violations.extend(
            check_file_ast(
                path,
                repo_root=base_root,
                forbidden=_STRICT_ZERO_OCP_EXTRA_FORBIDDEN,
            )
        )
    return violations


def run_layer_b(
    repo_root: pathlib.Path | None = None,
    modules: tuple[str, ...] = LAYER_B_MODULES,
) -> tuple[int, str]:
    """Verify clean subprocess imports load zero backend or OCCT modules."""
    root = repo_root or pathlib.Path(__file__).resolve().parent.parent.parent
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{root}{os.pathsep}{existing_pp}" if existing_pp else str(root)

    # 1. Bare import vibe_cading must not eagerly pull print_settings (load_env_file) or geometry.
    bare_probe = (
        "import sys; import vibe_cading; "
        "eager = sorted(m for m in sys.modules "
        "if m == 'vibe_cading.print_settings' or m.startswith('vibe_cading.print_settings.') "
        "or m == 'vibe_cading.geometry' or m.startswith('vibe_cading.geometry.')); "
        "print('EAGER:' + ','.join(eager)); "
        "sys.exit(1 if eager else 0)"
    )
    proc_bare = subprocess.run(
        [sys.executable, "-c", bare_probe],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
    )

    # 2. All Layer B modules must leave cadquery / build123d / OCP unloaded.
    import_stmts = "; ".join(f"__import__({m!r})" for m in modules)
    mod_probe = (
        f"import sys; {import_stmts}; "
        f"roots = {_FORBIDDEN_RUNTIME_ROOTS!r}; "
        "leaked = sorted(m for m in sys.modules "
        "if any(m == r or m.startswith(r + '.') for r in roots)); "
        "print('LEAKED:' + ','.join(leaked)); "
        "sys.exit(1 if leaked else 0)"
    )
    proc_mods = subprocess.run(
        [sys.executable, "-c", mod_probe],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
    )

    combined = "\n".join(
        part.strip()
        for part in (
            proc_bare.stdout,
            proc_bare.stderr,
            proc_mods.stdout,
            proc_mods.stderr,
        )
        if part.strip()
    )
    rc = 0 if (proc_bare.returncode == 0 and proc_mods.returncode == 0) else 1
    return rc, combined


def main() -> int:
    repo_root = pathlib.Path(__file__).resolve().parent.parent.parent
    rc = 0

    violations = find_ast_violations(repo_root)
    if violations:
        print("Layer A FAILED — forbidden CAD kernel import(s) found:")
        for line in violations:
            print(line)
        rc = 1
    else:
        print("Layer A OK: zero forbidden cadquery/build123d imports in scanned files.")

    b_rc, b_out = run_layer_b(repo_root)
    if b_rc != 0:
        print("Layer B FAILED — clean subprocess imported forbidden backend/OCCT modules:")
        if b_out:
            print(b_out)
        rc = 1
    else:
        print("Layer B OK: clean subprocess imports load zero cadquery, build123d, or OCP modules.")

    return rc


if __name__ == "__main__":
    sys.exit(main())
