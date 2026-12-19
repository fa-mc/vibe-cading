#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""License-header gate for ``vibe_cading/`` and ``examples/``.

Per ``CONTRIBUTING.md`` §1 ("License"), every new Python file in
``vibe_cading/`` (including ``vibe_cading/tools/``) must carry the Apache-2.0
SPDX header near the top of the file (within the first 5 lines).  Empty
``__init__.py`` files are exempt.

``examples/*.py`` is also walked — the release teaching surface ships under
Apache-2.0 alongside the library it demonstrates (non-recursive: the four
example scripts sit directly under ``examples/``; subpackages are not part of
the v1 surface).

``parts/`` is intentionally NOT walked — project-specific end-products under
``parts/`` are not the OSS library distribution surface.  Contributors are
still welcome to add the header on a per-file basis for clarity, but it is not
enforced.

``experiments/`` is intentionally NOT walked — R&D code carries no release
contract.
"""
from pathlib import Path
import sys

HEADER_SNIPPET = "SPDX-License-Identifier: Apache-2.0"
HEADER_LINE = f"# {HEADER_SNIPPET}"
HEADER_SCAN_LINES = 5
REPO_ROOT = Path(__file__).resolve().parents[2]
SCAN_PATTERNS = ("vibe_cading/**/*.py", "examples/*.py")


def find_missing_headers(root: Path = REPO_ROOT) -> tuple[int, list[str]]:
    """Return ``(checked_count, missing_relative_paths)`` under ``root``."""
    checked = 0
    missing: list[str] = []
    for pattern in SCAN_PATTERNS:
        for file_path in sorted(root.glob(pattern)):
            if not file_path.is_file():
                continue
            content = file_path.read_text(encoding="utf-8")
            if file_path.name == "__init__.py" and not content.strip():
                continue
            checked += 1
            head_lines = content.splitlines()[:HEADER_SCAN_LINES]
            if not any(line.strip() == HEADER_LINE for line in head_lines):
                missing.append(file_path.relative_to(root).as_posix())
    return checked, missing


def check_headers(root: Path = REPO_ROOT) -> None:
    checked, missing = find_missing_headers(root)
    if checked == 0:
        print(f"ERROR: no Python files found to check under {root}.")
        sys.exit(1)
    if missing:
        print("The following files are missing the Apache-2.0 SPDX license header:")
        for m in missing:
            print(f"  - {m}")
        sys.exit(1)
    print(f"All {checked} Python files have the Apache-2.0 SPDX license header.")
    sys.exit(0)


if __name__ == "__main__":
    check_headers()
