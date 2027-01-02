# SPDX-License-Identifier: Apache-2.0

"""Pure-AST guard ensuring every in-repo ``demo()``/``assemble()`` color resolves cleanly.

Kept in its own fast, zero-CadQuery test file (part of ``CORE_CONTRACT_TESTS``)
so every PR touching ``vibe_cading/`` validates color names across the tree
without pulling in VTK/CadQuery tests from ``test_render_3d.py``.
"""

from __future__ import annotations

import ast
from pathlib import Path

from vibe_cading.tools import model_loader, render_3d, render_png


def test_shared_color_resolver_covers_all_in_repo_demo_and_assembly_colors(capsys):
    """Every color string used by any in-repo demo()/assemble() resolves without fallback.

    Falsifier: dropping CSS color names such as lightblue/lightgreen/tan causes
    CantileverSnapFit or Technic demos to fall back to royalblue and emit warnings.
    """
    # Both renderers share the exact same resolver function.
    assert render_3d.resolve_color is model_loader.resolve_color
    assert render_png.resolve_color is model_loader.resolve_color

    # Walk every demo() and assemble() function in vibe_cading/ and collect color literals.
    repo_root = Path(__file__).resolve().parent.parent.parent
    discovered_colors: set[str] = set()
    for py_path in (repo_root / "vibe_cading").rglob("*.py"):
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in ("demo", "assemble"):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Tuple) and len(sub.elts) == 3:
                        col_node = sub.elts[2]
                        if isinstance(col_node, ast.Constant) and isinstance(col_node.value, str):
                            discovered_colors.add(col_node.value)

    # Sanity: ensure the scan actually found the previously-broken CSS names.
    assert {"lightblue", "lightgreen", "tan"}.issubset(discovered_colors)

    model_loader._WARNED_UNKNOWN_COLORS.clear()
    for name in sorted(discovered_colors):
        rgb = model_loader.resolve_color(name)
        assert len(rgb) == 3
        assert all(0.0 <= c <= 1.0 for c in rgb)
    assert capsys.readouterr().err == ""

    # Positive control: distinct colors for CantileverSnapFit's documented demo palette.
    assert model_loader.resolve_color("lightblue") != model_loader.resolve_color("lightgreen")
    assert model_loader.resolve_color("tan") != model_loader.resolve_color("royalblue")

    # Unknown color name emits a one-time stderr warning rather than failing silently.
    model_loader.resolve_color("not_a_real_css_color_xyz")
    assert "WARNING: unknown color 'not_a_real_css_color_xyz'" in capsys.readouterr().err
