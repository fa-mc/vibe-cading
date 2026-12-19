# SPDX-License-Identifier: Apache-2.0

"""Unit tests for ``vibe_cading/tools/check_license_headers.py``."""

from __future__ import annotations

from pathlib import Path

import pytest

from vibe_cading.tools.check_license_headers import (
    HEADER_LINE,
    HEADER_SNIPPET,
    check_headers,
    find_missing_headers,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_valid_headers_exemptions_and_exit_zero(tmp_path: Path) -> None:
    _write(tmp_path / "vibe_cading" / "__init__.py", "")
    _write(
        tmp_path / "vibe_cading" / "mod.py",
        f"{HEADER_LINE}\n\nx = 1\n",
    )
    _write(
        tmp_path / "vibe_cading" / "tools" / "cli.py",
        f"#!/usr/bin/env python3\n{HEADER_LINE}\n\"\"\"CLI.\"\"\"\n",
    )
    _write(
        tmp_path / "examples" / "demo.py",
        f"{HEADER_LINE}\n\nprint('ok')\n",
    )
    # parts/ and experiments/ are intentionally excluded from the gate.
    _write(tmp_path / "parts" / "custom_bracket.py", "x = 1\n")
    _write(tmp_path / "experiments" / "prototype.py", "x = 1\n")

    checked, missing = find_missing_headers(tmp_path)
    assert checked == 3
    assert missing == []
    with pytest.raises(SystemExit) as exc:
        check_headers(tmp_path)
    assert exc.value.code == 0


def test_missing_old_agpl_late_compound_docstring_and_examples_fail(
    tmp_path: Path,
) -> None:
    _write(tmp_path / "vibe_cading" / "missing.py", "x = 1\n")
    _write(
        tmp_path / "vibe_cading" / "old_agpl.py",
        "# vibe-cading is free software: you can redistribute it and/or modify\n",
    )
    _write(
        tmp_path / "vibe_cading" / "late_spdx.py",
        f"a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n{HEADER_LINE}\n",
    )
    _write(
        tmp_path / "vibe_cading" / "compound_spdx.py",
        f"{HEADER_LINE} OR GPL-3.0-or-later\n",
    )
    _write(
        tmp_path / "vibe_cading" / "docstring_spdx.py",
        f'"""Not a header: {HEADER_SNIPPET}"""\n',
    )
    _write(tmp_path / "vibe_cading" / "nonempty" / "__init__.py", "X = 1\n")
    _write(tmp_path / "examples" / "missing_example.py", "print('no header')\n")

    checked, missing = find_missing_headers(tmp_path)
    assert checked == 7
    assert missing == [
        "vibe_cading/compound_spdx.py",
        "vibe_cading/docstring_spdx.py",
        "vibe_cading/late_spdx.py",
        "vibe_cading/missing.py",
        "vibe_cading/nonempty/__init__.py",
        "vibe_cading/old_agpl.py",
        "examples/missing_example.py",
    ]
    with pytest.raises(SystemExit) as exc:
        check_headers(tmp_path)
    assert exc.value.code == 1


def test_zero_files_checked_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        check_headers(tmp_path)
    assert exc.value.code == 1
