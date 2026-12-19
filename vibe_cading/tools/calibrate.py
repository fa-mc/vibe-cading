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
"""Generic multi-knob print-tolerance calibration helper.

Walks a contributor through calibrating the most-consumed print-tolerance
knobs against printable mechanical gauges (M3 clearance hole, M3 nut
press-fit pocket, opt-in Lego axle hole), and writes the calibrated
values into the active ``<machine>__<material>[__<brand>]`` entry of
``local/print_profiles_user.json`` via per-knob field-level merged atomic
writes — so every downstream ``get_profile()`` consumer inherits the
calibrated values on the next call with zero source edits.

Sanctioned in-tree consumer of two underscored helpers from
``vibe_cading.print_settings`` (``_is_legacy_flat_entry`` and
``_migrate_flat_to_nested``) — see design brief Architecture
*Alternatives rejected R1*. The legacy-flat → nested migration is run
**per-target-entry on write** so the user file's untouched profiles
remain JSON-semantically identical.

Subcommand layout
-----------------
::

    python3 tools/calibrate.py                  # sequence: free, press
    python3 tools/calibrate.py all              # explicit sequence
    python3 tools/calibrate.py free             # only free.radial
    python3 tools/calibrate.py press            # only press.radial
    python3 tools/calibrate.py slip             # opt-in slip.radial
    python3 tools/calibrate.py free --diameter 3.30 --yes \\
        --profile bambu_p1s__pla_overture

CadQuery is **lazy-imported** — running ``--help`` does NOT trigger
the CadQuery import cascade, keeping the help path under the runtime
budget (design Success Criterion 3).
"""

from __future__ import annotations

import argparse
import copy
import errno
import glob
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

# IMPORTANT: only stdlib imports + ``vibe_cading.print_settings`` may
# appear at module load time — the help path runs without any CadQuery
# or gauge import. Gauge classes and ``METRIC_SIZES`` / ``MetricHexNut``
# / ``AXLE_HOLE_TIP_TO_TIP`` are imported lazily inside
# ``_load_knob_runtime``.

# Self-bootstrap sys.path so the script runs as a fresh subprocess from
# any cwd (mirrors export.py). Required when invoked via
# ``python tools/calibrate.py …`` without PYTHONPATH set — most notably
# by tests/tools/test_calibrate.py which subprocess.runs the --help path.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from vibe_cading._user_config import resolve_user_config_dir
from vibe_cading.print_settings import (
    _is_legacy_flat_entry,
    _migrate_flat_to_nested,
    _resolve_user_file,
    get_default_profile_name,
)


_DEFAULT_USER_FILE = _REPO_ROOT / "local" / "print_profiles_user.json"
_USER_FILE = _DEFAULT_USER_FILE


def _resolve_calibrate_user_file() -> Path:
    """Return the user-profiles path for calibrate reads and atomic writes.

    Respects an explicit monkeypatch of ``_USER_FILE`` (used by unit tests).
    Otherwise honors an explicit ``VIBE_PRINT_PROFILES_USER_PATH`` (even before
    creation), then explicit ``VIBE_USER_CONFIG_DIR``, else updates the
    existing file resolved by ``print_settings._resolve_user_file()`` in place
    so calibrating inside a worktree never creates a shadowing copy. When no
    user file exists yet, defaults to ``<resolve_user_config_dir>/print_profiles_user.json``
    (``<primary_root>/local/print_profiles_user.json`` in a checkout/worktree,
    or XDG fallback outside a checkout).
    """
    if _USER_FILE != _DEFAULT_USER_FILE:
        return _USER_FILE
    env_path = os.getenv("VIBE_PRINT_PROFILES_USER_PATH")
    if env_path:
        return Path(env_path)
    env_dir = os.getenv("VIBE_USER_CONFIG_DIR")
    if env_dir:
        return Path(env_dir) / "print_profiles_user.json"
    resolved = _resolve_user_file()
    if isinstance(resolved, Path):
        return resolved
    cfg_dir = resolve_user_config_dir(_REPO_ROOT)
    if cfg_dir is not None:
        return cfg_dir / "print_profiles_user.json"
    return _DEFAULT_USER_FILE

_SHIPPED_PROFILES_PATH = _REPO_ROOT / "vibe_cading" / "print_profiles.json"


def _load_shipped_profile_names() -> frozenset[str]:
    """Return shipped profile names from print_profiles.json."""
    try:
        with open(_SHIPPED_PROFILES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data:
            return frozenset(str(k) for k in data.keys())
    except (OSError, json.JSONDecodeError):
        pass
    return frozenset({"fdm_standard", "resin_precise", "cnc", "petg"})


# Profile names that may freely receive calibrations even with ``--yes``
# and no ``--profile``. These are shipped fallback names in print_profiles.json
# and cannot be "typo'd into existence".
_SHIPPED_PROFILE_NAMES: frozenset[str] = _load_shipped_profile_names()

# Hardcoded representative consumer lists per knob. The full inventory
# lives in the design brief §2; here we name 3-4 prominent ones each so
# the user sees what they just dialled in. Auto-discovery (AST/grep) is
# out of scope per design Out of Scope.
_CONSUMERS: dict[str, tuple[str, ...]] = {
    "free": (
        "MetricMachineScrew.to_cutter (shaft clearance)",
        "ClearanceHole, CounterboreHole, CountersinkHole, HexHole, Bore "
        "(every vibe_cading/mechanical/holes.py class)",
        "Standoff.to_cutter, Hinge.to_cutter",
        "FreespinHexHub.bearing_seat_diameter",
    ),
    "press": (
        "Bearing.outer_pocket (vibe_cading/mechanical/bearings.py)",
        "MetricHexNut.to_cutter(fit='press') "
        "(vibe_cading/mechanical/nuts/metric.py)",
        "(every future press-fit pocket consumer)",
    ),
    "slip": (
        "TechnicAxleHole (vibe_cading/lego/cutters/technic_axle_hole.py)",
        "Magnet.to_cutter (vibe_cading/mechanical/magnets.py)",
        "Bearing.shaft_cutter (vibe_cading/mechanical/bearings.py)",
    ),
}


# --------------------------------------------------------------------------
# Knob runtime — gauges + nominals (lazy-loaded)
# --------------------------------------------------------------------------

class _KnobRuntime:
    """Bundle of (gauge class, nominal, valid sweep, grade, field) for a knob.

    Constructed lazily inside ``_load_knob_runtime`` so the ``--help``
    code path never touches CadQuery or the gauge modules.
    """

    def __init__(
        self,
        knob: str,
        gauge: Any,
        nominal: float,
        valid: tuple[float, ...],
        grade: str,
        field: str,
        gauge_fqn: str,
    ) -> None:
        self.knob = knob
        self.gauge = gauge
        self.nominal = nominal
        self.valid = valid
        self.grade = grade
        self.field = field
        self.gauge_fqn = gauge_fqn


def _load_knob_runtime(knob: str) -> _KnobRuntime:
    """Resolve the live gauge sweep tuple + nominal for a knob.

    Reads the canonical default sweep tuples directly from the gauge modules
    without instantiating full 3D ``cq.Workplane.text()``-engraved solids
    (``calibrate.py`` only validates user measurements against the sweep tuple
    and never exports geometry). Lazy-imported so ``--help`` stays fast.
    """
    if knob == "free":
        from vibe_cading.mechanical.calibration.m3_clearance_gauge import (
            DEFAULT_DIAMETERS,
            MThreeClearanceGauge,
        )
        from vibe_cading.mechanical.screws.constants import METRIC_SIZES
        return _KnobRuntime(
            knob="free",
            gauge=MThreeClearanceGauge,
            nominal=float(METRIC_SIZES["M3"]["clearance"]),
            valid=tuple(float(d) for d in DEFAULT_DIAMETERS),
            grade="free",
            field="radial",
            gauge_fqn=(
                "vibe_cading.mechanical.calibration."
                "m3_clearance_gauge.MThreeClearanceGauge"
            ),
        )
    if knob == "press":
        from vibe_cading.mechanical.calibration.m3_nut_pocket_gauge import (
            DEFAULT_WIDTHS,
            MThreeNutPocketGauge,
        )
        from vibe_cading.mechanical.nuts.metric import MetricHexNut
        return _KnobRuntime(
            knob="press",
            gauge=MThreeNutPocketGauge,
            nominal=float(MetricHexNut.DIMENSIONS["M3"]["width_flats"]),
            valid=tuple(float(w) for w in DEFAULT_WIDTHS),
            grade="press",
            field="radial",
            gauge_fqn=(
                "vibe_cading.mechanical.calibration."
                "m3_nut_pocket_gauge.MThreeNutPocketGauge"
            ),
        )
    if knob == "slip":
        import inspect

        from vibe_cading.lego.axle_hole_gauge import AxleHoleGauge
        from vibe_cading.lego.constants import AXLE_HOLE_TIP_TO_TIP
        default_diameters = (
            inspect.signature(AxleHoleGauge.__init__)
            .parameters["diameters"]
            .default
        )
        return _KnobRuntime(
            knob="slip",
            gauge=AxleHoleGauge,
            nominal=float(AXLE_HOLE_TIP_TO_TIP),
            valid=tuple(float(d) for d in default_diameters),
            grade="slip",
            field="radial",
            gauge_fqn=(
                "vibe_cading.lego.axle_hole_gauge.AxleHoleGauge"
            ),
        )
    raise ValueError(f"unknown knob {knob!r}")


# --------------------------------------------------------------------------
# Calibration formula (uniform across knobs — see design §1)
# --------------------------------------------------------------------------

def _compute_radial(diameter: float, nominal: float) -> float:
    """``radial = (D - N) / 2`` — see design brief §1 calibration table.

    Rounded to 4 decimal places so the value persisted to
    ``print_profiles_user.json`` is readable (the sweep tuples
    themselves are quantised to 0.01 mm, so the calibrated value has
    at most 3 significant decimal digits of physical meaning; 4dp
    leaves a digit of headroom and dodges the binary-float artefact
    ``0.05 → 0.04999999999999982`` that ``(D - N) / 2`` produces).
    """
    return round((float(diameter) - float(nominal)) / 2.0, 4)


# --------------------------------------------------------------------------
# Data assembly layer (T6)
# --------------------------------------------------------------------------

def _read_user_profiles_raw(path: Path = _USER_FILE) -> dict:
    """Return the raw user-profile dict. ``{}`` if the file is missing.

    A JSON parse error is fatal (FR23) — surface the error and the
    file path on stderr, leave the file untouched, and let ``main``
    return non-zero.
    """
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise SystemExit(
            f"ERROR: failed to parse {path}: {e}\n"
            f"The file is left untouched. Fix the JSON syntax manually "
            f"and re-run."
        )


def _resolve_target_entry(
    raw: dict, name: str
) -> tuple[dict, bool]:
    """Return ``(entry, was_legacy_flat)`` for the target profile name.

    Missing entry → ``({}, False)``. A legacy-flat entry is returned
    as-is; the caller invokes ``_migrate_if_legacy_flat`` before
    setting the calibrated leaf.
    """
    if name not in raw:
        return ({}, False)
    entry = raw[name]
    if not isinstance(entry, dict):
        # Defensive: a non-dict at the profile slot is malformed; treat
        # as missing rather than corrupting it further.
        return ({}, False)
    return (entry, _is_legacy_flat_entry(entry))


def _migrate_if_legacy_flat(entry: dict) -> dict:
    """Thin wrapper around ``_migrate_flat_to_nested``.

    Returns the nested-schema equivalent. No-op if already nested.
    """
    if _is_legacy_flat_entry(entry):
        return _migrate_flat_to_nested(entry)
    return entry


def _build_after_entry(
    entry: dict, grade: str, field: str, value: float
) -> dict:
    """Deep-copy ``entry`` and set ``entry[grade][field] = value``.

    Sibling fields are preserved verbatim. The nested grade dict is
    created if absent.
    """
    out = copy.deepcopy(entry) if entry else {}
    if grade not in out or not isinstance(out.get(grade), dict):
        out[grade] = {}
    out[grade][field] = float(value)
    return out


# --------------------------------------------------------------------------
# Atomic-write layer (T8)
# --------------------------------------------------------------------------

# Pinned canonical serialisation form — see design §3 normalisation
# contract. Any handwritten formatting in the user's
# ``print_profiles_user.json`` WILL be normalised to this form on the
# first calibrate.py write; JSON-semantic content is preserved.
_JSON_INDENT = 2
_JSON_SORT_KEYS = True


def _serialise_canonical(data: dict) -> str:
    """Canonical JSON serialisation pinned by the §3 contract."""
    return json.dumps(
        data, indent=_JSON_INDENT, sort_keys=_JSON_SORT_KEYS
    ) + "\n"


def _cleanup_tempfiles(path: Path, knob: str) -> None:
    """Best-effort sweep of stale ``<path>.tmp.*.<knob>`` files.

    Runs after a successful write and on cleanup paths. Silent on
    failure — never mask the original exception.
    """
    pattern = f"{path}.tmp.*.{knob}"
    for stale in glob.glob(pattern):
        try:
            os.remove(stale)
        except OSError:
            pass


def _atomic_write_json(path: Path, data: dict, knob: str) -> None:
    """Atomic write: tempfile → fsync → ``os.replace`` → cleanup.

    Tempfile name includes ``<pid>.<knob>`` so a parallel calibration
    session writing the same file does not race into a half-written
    file. ``os.replace`` is atomic on POSIX.
    """
    payload = _serialise_canonical(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()
    tmp_path = Path(f"{path}.tmp.{pid}.{knob}")
    try:
        # Open in text mode; explicit encoding avoids surprises on
        # exotic system locales.
        fd = os.open(
            str(tmp_path),
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            0o644,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
        except BaseException:
            # If write/fsync fails, the file descriptor is already
            # consumed by fdopen and closed by its context manager.
            raise
        # Atomic rename. Failure here means the tempfile may still
        # exist; the except branch cleans it up.
        os.replace(str(tmp_path), str(path))
    except BaseException:
        # Best-effort cleanup; preserve the original exception.
        try:
            if tmp_path.exists():
                os.remove(str(tmp_path))
        except OSError as cleanup_err:
            if cleanup_err.errno != errno.ENOENT:
                pass
        raise
    finally:
        _cleanup_tempfiles(path, knob)


# --------------------------------------------------------------------------
# Interaction layer (T7)
# --------------------------------------------------------------------------

def _prompt_diameter(
    valid: tuple[float, ...], gauge_name: str
) -> float:
    """Prompt for the best-fitting gauge variant. Validates strictly.

    Per design Q3 + FR11 — only values in the live gauge sweep tuple
    are accepted. A custom diameter must be supplied via a v2 escape
    hatch (out of scope).
    """
    choices = ", ".join(f"{d:.2f}" for d in valid)
    while True:
        prompt = (
            f"Best-fitting {gauge_name} variant (mm) "
            f"[valid: {choices}]: "
        )
        try:
            raw = input(prompt).strip()
        except EOFError:
            raise SystemExit(
                "ERROR: no input provided (stdin closed). "
                "Re-run with --diameter <value> for non-interactive use."
            )
        if not raw:
            print(
                "Please enter one of the valid variants.",
                file=sys.stderr,
            )
            continue
        try:
            value = float(raw)
        except ValueError:
            print(
                f"'{raw}' is not a number. "
                f"Valid choices: {choices}",
                file=sys.stderr,
            )
            continue
        if not _value_in_valid(value, valid):
            print(
                f"{value:.2f} is not a valid choice. "
                f"Valid choices: {choices}",
                file=sys.stderr,
            )
            continue
        return value


def _value_in_valid(value: float, valid: tuple[float, ...]) -> bool:
    """True if ``value`` matches any sweep entry within float tolerance."""
    return any(abs(value - v) <= 1e-6 for v in valid)


def _prompt_profile_name_confirmation(name: str) -> str:
    """Confirm a fresh non-shipped profile name. Default-Enter accepts.

    The user may re-type to fix a typo. See design §4 step 3 / FR20.
    """
    print(
        f"The profile name '{name}' does not yet exist in "
        f"print_profiles_user.json and does not match any shipped "
        f"fallback."
    )
    print(
        "It will be CREATED. Recommended convention: "
        "<machine>__<material>[__<brand>]."
    )
    try:
        raw = input(f"Confirm key name [{name}]: ").strip()
    except EOFError:
        # Non-interactive run; default-accept.
        return name
    return raw or name


def _prompt_confirm() -> bool:
    """Plain y/N; default N. Per design §6."""
    try:
        raw = input("Apply this change? [y/N]: ").strip().lower()
    except EOFError:
        return False
    return raw in ("y", "yes")


def _format_value(v: float) -> str:
    """Three-decimal pretty-format used in the change preview."""
    return f"{v:.3f}"


def _render_preview(
    *,
    user_file: Path,
    user_file_exists: bool,
    profile_name: str,
    profile_existed: bool,
    profile_source: str,
    grade: str,
    field: str,
    before_value: float | None,
    before_inherited_from: str | None,
    after_value: float,
    diameter: float,
    nominal: float,
    nominal_source: str,
    was_legacy_flat: bool,
    knob: str,
) -> str:
    """Render the change preview block. See design §6 wire format."""
    file_qualifier = " (will be CREATED)" if not user_file_exists else ""
    profile_qualifier = (
        " (will be CREATED)" if not profile_existed else ""
    )
    lines = [
        "Calibration target",
        f"  File:    {user_file.name}{file_qualifier}",
        f"  Profile: {profile_name}{profile_qualifier}",
        f"                                                  "
        f"(resolved from {profile_source})",
        f"  Grade:   {grade}",
        f"  Field:   {field}",
        "",
        "Change",
    ]
    if before_value is None:
        # Fresh leaf — show the safety-default value for clarity.
        lines.append(
            f"  Before:  {grade}.{field} = (unset; would resolve via "
            f"_fitgrade_from_dict safety defaults)"
        )
    else:
        inherited_qualifier = (
            f" (inherited from {before_inherited_from})"
            if before_inherited_from
            else ""
        )
        lines.append(
            f"  Before:  {grade}.{field} = "
            f"{_format_value(before_value)} mm{inherited_qualifier}"
        )
    lines.extend([
        f"  After:   {grade}.{field} = "
        f"{_format_value(after_value)} mm",
        "",
        "Derivation",
        f"  Best-fitting gauge variant D = "
        f"{diameter:.3f} mm         (your input)",
        f"  Nominal N                    = "
        f"{nominal:.3f} mm         ({nominal_source})",
        f"  {grade}.{field} = (D − N) / 2 = "
        f"{_format_value(after_value)} mm",
        "",
        "Migration",
    ])
    if was_legacy_flat:
        lines.extend([
            "  Will migrate the existing legacy-flat entry to the nested",
            "  schema before applying the calibration",
            "  (z_clearance → axial on every grade).",
        ])
    else:
        lines.append("  (none — profile is in nested schema)")
    lines.extend([
        "",
        f"Downstream consumers that will inherit "
        f"{grade}.{field} = {_format_value(after_value)} mm:",
    ])
    for consumer in _CONSUMERS[knob]:
        lines.append(f"  - {consumer}")
    lines.extend([
        "",
        "Other grades and fields are preserved verbatim.",
        "",
    ])
    return "\n".join(lines)


def _render_success(
    *,
    profile_name: str,
    grade: str,
    field: str,
    after_value: float,
    knob: str,
    fresh_profile_with_slip_only: bool,
    fresh_profile_without_slot: bool,
    next_knob: str | None,
    user_file: Path | None = None,
) -> str:
    """Render the post-write success block. See design Q8 resolution."""
    target_label = str(user_file) if user_file is not None else _USER_FILE.name
    lines = [
        "",
        f"WROTE {profile_name}.{grade}.{field} = "
        f"{_format_value(after_value)} mm to "
        f"{target_label}",
        "",
        f"Downstream consumers now resolve "
        f"{grade}.{field} = {_format_value(after_value)} mm:",
    ]
    for consumer in _CONSUMERS[knob]:
        lines.append(f"  - {consumer}")

    # Stage-2b slip.slot floor surface (NOT seed) — see design §4
    # and the Independent Domain Expert C1 condition. Only fires for
    # fresh profiles whose calibrated grade is ``slip`` and which
    # carry no ``slot`` value yet.
    if knob == "slip" and fresh_profile_without_slot:
        lines.extend([
            "",
            "Note: this fresh profile has no `slip.slot` value, so it "
            "will resolve to 0.0",
            "(NOT the shipped fdm_standard floor of 0.10 mm). If you "
            "want the conservative",
            "narrow-slot floor, add `\"slot\": 0.10` under \"slip\" in "
            "print_profiles_user.json,",
            "or copy the value from print_profiles.json:fdm_standard.",
        ])
    elif knob in ("free", "press") and fresh_profile_with_slip_only:
        # ``fresh_profile_with_slip_only`` is a misnomer for this
        # branch — we re-use it as the generic "fresh profile, other
        # knobs uncalibrated" signal. Surfaces the same gap for
        # uncalibrated siblings.
        lines.extend([
            "",
            "Note: uncalibrated knobs in this profile will use "
            "`_fitgrade_from_dict`'s safety",
            "defaults (0.0 across the board), NOT the shipped "
            "fdm_standard values. Calibrate the",
            "remaining knobs by running this tool again, or copy "
            "specific fields from",
            "print_profiles.json:fdm_standard.",
        ])

    if next_knob:
        lines.extend([
            "",
            f"Next in sequence: {next_knob}. Print the corresponding "
            f"gauge and re-run.",
        ])
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Per-knob orchestration
# --------------------------------------------------------------------------

def _resolve_active_profile_name(
    args: argparse.Namespace,
) -> tuple[str, str]:
    """Return ``(name, source_label)`` for stdout messages."""
    if args.profile:
        return (args.profile, "--profile flag")
    env_value = os.getenv("PRINT_PROFILE")
    if env_value:
        return (env_value, "PRINT_PROFILE env var")
    return (get_default_profile_name(), "hardcoded default")


def _knob_was_uncalibrated(
    entry: dict, grade: str, field: str
) -> bool:
    """True if the (grade, field) leaf is absent in the pre-write entry."""
    grade_dict = entry.get(grade, {}) if isinstance(entry, dict) else {}
    return field not in grade_dict


def _entry_has_grade_field(entry: dict, grade: str, field: str) -> bool:
    """True if ``entry[grade][field]`` exists and is set."""
    grade_dict = entry.get(grade, {}) if isinstance(entry, dict) else {}
    return isinstance(grade_dict, dict) and field in grade_dict


def _run_one_knob(
    knob: str,
    args: argparse.Namespace,
    profile_name: str,
    profile_source: str,
    next_knob: str | None,
    user_file: Path | None = None,
) -> int:
    """Run the T6 → T7 → T8 cycle for a single knob.

    Returns 0 on successful write, 0 also on user abort (default-N),
    non-zero on error. Re-reads the raw user file from disk per
    invocation so a concurrent edit between knobs is picked up rather
    than silently clobbered.
    """
    rt = _load_knob_runtime(knob)

    # 1. Diameter input.
    if args.diameter is not None:
        diameter = float(args.diameter)
        if not _value_in_valid(diameter, rt.valid):
            choices = ", ".join(f"{d:.2f}" for d in rt.valid)
            print(
                f"ERROR: --diameter {diameter:.2f} is not a valid "
                f"choice for the {knob} gauge. "
                f"Valid choices: {choices}",
                file=sys.stderr,
            )
            return 2
    else:
        diameter = _prompt_diameter(rt.valid, rt.gauge_fqn.rsplit(".", 1)[-1])

    # 2. Compute calibrated value.
    after_value = _compute_radial(diameter, rt.nominal)

    # 3. Read raw user file, locate target entry.
    target_user_file = (
        user_file if user_file is not None else _resolve_calibrate_user_file()
    )
    raw = _read_user_profiles_raw(target_user_file)
    user_file_existed = target_user_file.exists()
    target_entry, was_legacy_flat = _resolve_target_entry(
        raw, profile_name
    )
    profile_existed = profile_name in raw

    # 4. Compute the after-entry on a deep-copy.
    pre_entry = _migrate_if_legacy_flat(target_entry)
    after_entry = _build_after_entry(
        pre_entry, rt.grade, rt.field, after_value
    )

    # 5. Determine the "before" value for the preview.
    before_value: float | None = None
    before_inherited_from: str | None = None
    if _entry_has_grade_field(pre_entry, rt.grade, rt.field):
        before_value = float(pre_entry[rt.grade][rt.field])
    elif profile_name == "fdm_standard":
        # Surface the shipped value if we have it cheaply.
        before_inherited_from = "print_profiles.json:fdm_standard"
    # else: fresh profile, no inherited value — preview shows "unset".

    # 6. Render and confirm.
    nominal_source = {
        "free": "vibe_cading/mechanical/screws/constants.py",
        "press": "vibe_cading/mechanical/nuts/metric.py:28",
        "slip": "vibe_cading/lego/constants.py:91",
    }[knob]

    # First-write profile-name confirmation (FR20 / §4 step 3).
    # Skipped when: (a) --yes AND --profile explicit; OR (b) --yes AND
    # the resolved name is in the shipped fallback set.
    if (
        not profile_existed
        and profile_name not in _SHIPPED_PROFILE_NAMES
        and not args.yes
        and not args.profile
    ):
        confirmed_name = _prompt_profile_name_confirmation(profile_name)
        if confirmed_name != profile_name:
            profile_name = confirmed_name
            # Re-resolve the target entry against the corrected name.
            target_entry, was_legacy_flat = _resolve_target_entry(
                raw, profile_name
            )
            profile_existed = profile_name in raw
            pre_entry = _migrate_if_legacy_flat(target_entry)
            after_entry = _build_after_entry(
                pre_entry, rt.grade, rt.field, after_value
            )

    preview = _render_preview(
        user_file=target_user_file,
        user_file_exists=user_file_existed,
        profile_name=profile_name,
        profile_existed=profile_existed,
        profile_source=profile_source,
        grade=rt.grade,
        field=rt.field,
        before_value=before_value,
        before_inherited_from=before_inherited_from,
        after_value=after_value,
        diameter=diameter,
        nominal=rt.nominal,
        nominal_source=nominal_source,
        was_legacy_flat=was_legacy_flat,
        knob=knob,
    )
    print(preview)

    if args.yes:
        confirmed = True
    else:
        confirmed = _prompt_confirm()
    if not confirmed:
        print("Aborted; no changes written.")
        return 0

    # 7. Atomic write.
    new_raw = copy.deepcopy(raw)
    new_raw[profile_name] = after_entry
    _atomic_write_json(target_user_file, new_raw, knob)

    # 8. Success block.
    fresh_profile = not profile_existed
    fresh_without_slot = (
        knob == "slip"
        and fresh_profile
        and "slot" not in after_entry.get("slip", {})
    )
    # Surface the "uncalibrated knobs use 0.0 defaults" gap for fresh
    # profiles that just calibrated free or press.
    fresh_other_uncalibrated = fresh_profile and knob in ("free", "press")

    success = _render_success(
        profile_name=profile_name,
        grade=rt.grade,
        field=rt.field,
        after_value=after_value,
        knob=knob,
        fresh_profile_with_slip_only=fresh_other_uncalibrated,
        fresh_profile_without_slot=fresh_without_slot,
        next_knob=next_knob,
        user_file=target_user_file,
    )
    print(success)
    return 0


# --------------------------------------------------------------------------
# CLI layer (T9 + T10)
# --------------------------------------------------------------------------

_DESCRIPTION = """\
Walk through calibrating the most-consumed print-tolerance knobs
against printable mechanical gauges and write the calibrated values
into print_profiles_user.json.

Knobs and their default gauges:
  free.radial   → MThreeClearanceGauge (M3 clearance hole, nominal 3.2 mm)
                  consumers: MetricMachineScrew.to_cutter, every
                  vibe_cading/mechanical/holes.py class, Standoff/Hinge,
                  FreespinHexHub.bearing_seat_diameter
  press.radial  → MThreeNutPocketGauge (M3 nut WAF, nominal 5.5 mm)
                  consumers: Bearing.outer_pocket,
                  MetricHexNut.to_cutter(fit='press')
  slip.radial   → AxleHoleGauge (Lego axle, nominal 4.80 mm) — opt-in
                  consumers: TechnicAxleHole, Magnet.to_cutter,
                  Bearing.shaft_cutter
  profile       → ProfileCalibrationGauge (all-in-one M3 screw gauge:
                  press/slip/free radial + optional slip.slot; explicit
                  --axial override available for measured head heights)

Prerequisite: print the relevant gauge first. Generate a preview SVG
with:
  python3 tools/preview.py \\
      vibe_cading.mechanical.calibration.profile_calibration_gauge.ProfileCalibrationGauge \\
      --views iso_ne
(or MThreeClearanceGauge / MThreeNutPocketGauge / AxleHoleGauge).

Writes the calibrated values into print_profiles_user.json under the
active profile name (resolved via --profile, PRINT_PROFILE, or
the hardcoded 'fdm_standard' default). Each calibrated value is
field-level deep-merged onto the shipped defaults at get_profile()
time — your override file stays a diff from shipped, never a full
snapshot.

Atomicity: each knob's confirmation triggers an independent atomic
write (tempfile → fsync → os.replace). A multi-knob 'all' run is a
sequence of per-knob atomic writes; Ctrl-C between knobs leaves
earlier writes persisted.

Normalisation: print_profiles_user.json is re-serialised on every
write via json.dumps(..., indent=2, sort_keys=True), so any
handwritten indentation or key ordering will be normalised on first
calibration. JSON-semantic content of untouched profiles is
preserved.

Examples:
  python3 tools/calibrate.py
  python3 tools/calibrate.py free --diameter 3.30 --yes \\
      --profile bambu_p1s__pla_overture
  python3 tools/calibrate.py press
  python3 tools/calibrate.py slip
  python3 tools/calibrate.py profile --press-diameter 2.95 --slip-diameter 3.05 \\
      --free-diameter 3.30 --yes --profile bambu_p1s__tpu72d
"""


# Per-field dataclass defaults used by ``print_settings._profile_from_nested``
# when a fresh non-shipped profile omits a field. Kept in sync so the
# fresh-profile warning accurately tells users what omitted fields resolve to.
_PROFILE_NESTED_DEFAULTS: dict[tuple[str, str], float] = {
    ("free", "radial"): 0.15,
    ("free", "axial"): 0.20,
    ("slip", "radial"): 0.05,
    ("slip", "axial"): 0.0,
    ("press", "radial"): 0.04,
    ("press", "axial"): 0.0,
}

# Shipped ``fdm_standard`` axial allowance floor (mm). Passing ``--axial``
# below this threshold triggers a warning because ISO 4762 M3 head height
# tolerance (2.86-3.00 mm) biases top-entry counterbores toward Z+0.00.
_SHIPPED_FDM_AXIAL_FLOOR = 0.20

# Universal Stage-1 ``ProfileCalibrationGauge(include_slot=True)`` baseline
# ``slot_slip_radial`` (mm). Kept in sync with ``DEFAULT_SLOT_SLIP_RADIAL`` in
# ``profile_calibration_gauge.py`` without importing CadQuery on the CLI path.
_DEFAULT_GAUGE_SLOT_RADIAL = 0.05


def _shipped_profile_entry(profile_name: str) -> dict[str, Any]:
    """Return shipped profile dict if ``profile_name`` exists, else fdm_standard."""
    try:
        with open(_SHIPPED_PROFILES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    if isinstance(data, dict):
        entry = data.get(profile_name)
        if isinstance(entry, dict):
            return entry
        fallback = data.get("fdm_standard")
        if isinstance(fallback, dict):
            return fallback
    return {}


def _effective_pre_slip_radial(pre_entry: dict, profile_name: str) -> float:
    """Return the target profile's pre-write effective ``slip.radial``."""
    if _entry_has_grade_field(pre_entry, "slip", "radial"):
        return float(pre_entry["slip"]["radial"])
    shipped = _shipped_profile_entry(profile_name)
    slip = shipped.get("slip")
    if isinstance(slip, dict) and "radial" in slip:
        return float(slip["radial"])
    return _DEFAULT_GAUGE_SLOT_RADIAL


def _prompt_optional_float(
    label: str, *, min_value: float | None = None
) -> float | None:
    """Prompt for an optional float measurement; blank Enter returns None.

    Propagates ``EOFError`` so callers can short-circuit remaining prompts
    after the first EOF instead of repeating the notice.
    """
    while True:
        raw = input(f"  {label} (mm, Enter to skip): ").strip()
        if not raw:
            return None
        try:
            val = float(raw)
        except ValueError:
            print(
                f"  Invalid number: {raw!r}. "
                f"Enter a number in mm or press Enter to skip."
            )
            continue
        if not math.isfinite(val):
            print("  Value must be finite.")
            continue
        if min_value is not None and val < min_value:
            print(f"  Value must be >= {min_value}.")
            continue
        return val


def _run_profile_calibration(
    args: argparse.Namespace,
    profile_name: str,
    profile_source: str,
    user_file: Path,
) -> int:
    """Calibrate multiple ToleranceProfile knobs from ProfileCalibrationGauge."""
    from vibe_cading.mechanical.screws.constants import METRIC_SIZES

    m3_major = float(METRIC_SIZES["M3"]["major"])          # 3.0 mm
    m3_clearance = float(METRIC_SIZES["M3"]["clearance"])  # 3.2 mm

    press_d = args.press_diameter
    slip_d = args.slip_diameter
    free_d = args.free_diameter
    axial = args.axial
    slot = args.slot
    shank_d = args.shank_diameter
    slot_built_radial = args.slot_built_radial

    for flag_name, val, min_v in (
        ("--press-diameter", press_d, 0.001),
        ("--slip-diameter", slip_d, 0.001),
        ("--free-diameter", free_d, 0.001),
        ("--shank-diameter", shank_d, 0.001),
        ("--axial", axial, 0.0),
        ("--slot", slot, 0.0),
    ):
        if val is not None:
            if not math.isfinite(val) or val < min_v:
                print(
                    f"ERROR: {flag_name} must be finite and >= {min_v} "
                    f"(got {val!r}).",
                    file=sys.stderr,
                )
                return 2

    if slot_built_radial is not None and not math.isfinite(slot_built_radial):
        print(
            f"ERROR: --slot-built-radial must be finite "
            f"(got {slot_built_radial!r}).",
            file=sys.stderr,
        )
        return 2

    any_cli_value = any(
        v is not None for v in (press_d, slip_d, free_d, axial, slot)
    )
    if not any_cli_value:
        if args.yes:
            print(
                "ERROR: 'calibrate.py profile --yes' requires at least one "
                "measurement (--press-diameter, --slip-diameter, "
                "--free-diameter, --axial, or --slot).",
                file=sys.stderr,
            )
            return 2
        print("Enter your readings from ProfileCalibrationGauge:")
        try:
            press_d = _prompt_optional_float(
                "M3 press-fit hole diameter", min_value=0.001
            )
            slip_d = _prompt_optional_float(
                "M3 slip-fit hole diameter", min_value=0.001
            )
            free_d = _prompt_optional_float(
                "M3 free-fit hole diameter", min_value=0.001
            )
            slot = _prompt_optional_float(
                "Optional Technic cross-slot offset (S+)", min_value=0.0
            )
        except EOFError:
            print("  (EOF on stdin; skipping remaining prompts.)")
        if all(v is None for v in (press_d, slip_d, free_d, axial, slot)):
            print("No measurements entered; nothing written.")
            return 0

    raw = _read_user_profiles_raw(user_file)
    profile_existed = profile_name in raw
    if (
        not profile_existed
        and profile_name not in _SHIPPED_PROFILE_NAMES
        and not args.yes
        and not args.profile
    ):
        confirmed_name = _prompt_profile_name_confirmation(profile_name)
        if confirmed_name != profile_name:
            profile_name = confirmed_name
            profile_existed = profile_name in raw

    target_entry, _ = _resolve_target_entry(raw, profile_name)
    pre_entry = _migrate_if_legacy_flat(target_entry)
    after_entry = copy.deepcopy(pre_entry)

    updates: list[tuple[str, str, float | None, float]] = []
    warnings_to_show: list[str] = []

    def _pre_val(grade: str, field: str) -> float | None:
        if _entry_has_grade_field(pre_entry, grade, field):
            return float(pre_entry[grade][field])
        return None

    shank_nominal = float(shank_d) if shank_d is not None else m3_major
    r_pre_effective = _effective_pre_slip_radial(pre_entry, profile_name)
    r_effective = r_pre_effective

    if slot_built_radial is not None and slot is None:
        warnings_to_show.append(
            "WARNING: --slot-built-radial was passed without --slot and has "
            "no effect."
        )

    if press_d is not None:
        val = _compute_radial(press_d, shank_nominal)
        updates.append(("press", "radial", _pre_val("press", "radial"), val))
        after_entry = _build_after_entry(after_entry, "press", "radial", val)
    if slip_d is not None:
        val = _compute_radial(slip_d, shank_nominal)
        updates.append(("slip", "radial", _pre_val("slip", "radial"), val))
        after_entry = _build_after_entry(after_entry, "slip", "radial", val)
        r_effective = val
    if free_d is not None:
        val = _compute_radial(free_d, m3_clearance)
        updates.append(("free", "radial", _pre_val("free", "radial"), val))
        after_entry = _build_after_entry(after_entry, "free", "radial", val)
    if axial is not None:
        val = round(float(axial), 4)
        if val < _SHIPPED_FDM_AXIAL_FLOOR:
            warnings_to_show.append(
                f"WARNING: --axial {val:.2f} mm is below the shipped "
                f"fdm_standard allowance ({_SHIPPED_FDM_AXIAL_FLOOR:.2f} mm). "
                f"ISO 4762 M3 socket head height runs 2.86-3.00 mm (up to "
                f"0.14 mm under the 3.00 mm pocket nominal) and top-entry "
                f"counterbores do not measure downward-facing ceiling sag. "
                f"Writing {val:.2f} mm to free/slip/press.axial removes the "
                f"sag allowance for nut/bearing/magnet pockets; omit --axial "
                f"unless you measured head height and verified downward "
                f"pockets."
            )
        for grade in ("free", "slip", "press"):
            updates.append((grade, "axial", _pre_val(grade, "axial"), val))
            after_entry = _build_after_entry(after_entry, grade, "axial", val)
    if slot is not None:
        r_built = (
            float(slot_built_radial)
            if slot_built_radial is not None
            else _DEFAULT_GAUGE_SLOT_RADIAL
        )
        delta_r = round(r_effective - r_built, 4)
        compensated_slot = round(float(slot) + (r_built - r_effective), 4)
        if abs(delta_r) > 1e-6:
            tip_shift = 2.0 * delta_r
            warnings_to_show.append(
                f"WARNING: slip.slot compensated from {float(slot):.4f} to "
                f"{compensated_slot:.4f} mm (r_built={r_built:+.4f} -> "
                f"r_new={r_effective:+.4f} mm) so TechnicAxleHole ARM_WIDTH "
                f"matches the cross-slot approved on the gauge. TIP_TO_TIP "
                f"still shifts by {tip_shift:+.3f} mm under the new "
                f"slip.radial — for critical Lego Technic fits, re-verify "
                f"with a Stage 2 gauge built at "
                f"slot_slip_radial={r_effective:.4f} (or calibrate "
                f"slip.radial directly with 'calibrate.py slip')."
            )
            if compensated_slot < 0.0:
                warnings_to_show.append(
                    f"WARNING: compensated slip.slot ({compensated_slot:.4f} "
                    f"mm) is negative; strongly recommend printing a Stage 2 "
                    f"gauge at slot_slip_radial={r_effective:.4f} before "
                    f"relying on narrow-slot fits."
                )
        updates.append(
            ("slip", "slot", _pre_val("slip", "slot"), compensated_slot)
        )
        after_entry = _build_after_entry(
            after_entry, "slip", "slot", compensated_slot
        )
    elif (
        slip_d is not None
        and _entry_has_grade_field(pre_entry, "slip", "slot")
        and abs(r_effective - r_pre_effective) > 1e-6
    ):
        delta_r = round(r_effective - r_pre_effective, 4)
        shift = 2.0 * delta_r
        warnings_to_show.append(
            f"WARNING: slip.radial changed by {delta_r:+.4f} mm while "
            f"existing slip.slot ({_pre_val('slip', 'slot'):.4f} mm) was left "
            f"unchanged, shifting TechnicAxleHole ARM_WIDTH and TIP_TO_TIP by "
            f"{shift:+.3f} mm. Re-verify Technic fits with AxleHoleGauge or a "
            f"Stage 2 gauge built with include_slot=True."
        )

    for msg in warnings_to_show:
        print(msg)

    print(f"Planned updates for {profile_name} ({profile_source}):")
    for grade, field, before_val, after_val in updates:
        before_str = (
            f"{_format_value(before_val)} mm"
            if before_val is not None
            else "(unset)"
        )
        print(
            f"  {grade}.{field}: {before_str} -> {_format_value(after_val)} mm"
        )
    print(f"Target file: {user_file}")

    confirmed = True if args.yes else _prompt_confirm()
    if not confirmed:
        print("Aborted; no changes written.")
        return 0

    new_raw = copy.deepcopy(raw)
    new_raw[profile_name] = after_entry
    _atomic_write_json(user_file, new_raw, "profile")
    print(f"WROTE {len(updates)} field(s) to {user_file} under '{profile_name}'.")

    # Fresh-profile safety notes (matching legacy single-knob contract):
    # surface exact _profile_from_nested defaults for omitted fields and the
    # Stage-2b slip.slot floor gap when slot was not written.
    if not profile_existed and profile_name not in _SHIPPED_PROFILE_NAMES:
        expected_fields = [
            (g, f)
            for g in ("free", "slip", "press")
            for f in ("radial", "axial")
        ]
        missing_details = [
            f"{g}.{f}={_PROFILE_NESTED_DEFAULTS[(g, f)]:.2f}"
            for g, f in expected_fields
            if not _entry_has_grade_field(after_entry, g, f)
        ]
        if missing_details:
            print(
                f"Note: fresh profile '{profile_name}' leaves uncalibrated "
                f"fields unset; they resolve to _profile_from_nested defaults "
                f"({', '.join(missing_details)}) — note that slip.axial and "
                f"press.axial default to 0.00 (NOT fdm_standard 0.20)."
            )
        if not _entry_has_grade_field(after_entry, "slip", "slot"):
            print(
                "Note: this fresh profile has no `slip.slot` value, so it "
                "will resolve to 0.0 (NOT the shipped fdm_standard floor of "
                "0.10 mm). If you want the conservative narrow-slot floor, "
                'add `"slot": 0.10` under "slip" in print_profiles_user.json '
                "(or re-run with --slot)."
            )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools/calibrate.py",
        description=_DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "knob",
        nargs="?",
        default="all",
        choices=("all", "free", "press", "slip", "profile"),
        help="Knob to calibrate. Default 'all' runs free then press in "
             "sequence (slip is opt-in; 'profile' records all knobs from "
             "ProfileCalibrationGauge in one atomic write).",
    )
    parser.add_argument(
        "--diameter",
        type=float,
        default=None,
        help="Best-fitting gauge variant in mm (for free/press/slip). If "
             "omitted, the tool prompts interactively.",
    )
    parser.add_argument(
        "--press-diameter",
        type=float,
        default=None,
        help="M3 press-fit hole diameter in mm (profile mode; nominal 3.0 "
             "or --shank-diameter).",
    )
    parser.add_argument(
        "--slip-diameter",
        type=float,
        default=None,
        help="M3 slip-fit hole diameter in mm (profile mode; nominal 3.0 "
             "or --shank-diameter).",
    )
    parser.add_argument(
        "--free-diameter",
        type=float,
        default=None,
        help="M3 free-fit hole diameter in mm (profile mode; nominal 3.2).",
    )
    parser.add_argument(
        "--shank-diameter",
        type=float,
        default=None,
        help="Caliper-measured M3 screw shank/major diameter in mm for "
             "press/slip radial math (profile mode; default 3.00). Pass this "
             "when testing with rolled 6g threads (2.874-2.980 mm) to avoid "
             "negative radial bias.",
    )
    parser.add_argument(
        "--axial",
        type=float,
        default=None,
        help="Explicit opt-in axial allowance override in mm (profile mode; "
             "writes free/slip/press.axial; warns if below 0.20 mm).",
    )
    parser.add_argument(
        "--slot",
        type=float,
        default=None,
        help="Optional Technic cross-slot offset S+ in mm (profile mode). "
             "Auto-compensated when slip.radial changes vs. the gauge's "
             "build-time radial.",
    )
    parser.add_argument(
        "--slot-built-radial",
        type=float,
        default=None,
        help="slip.radial value (mm) used when the printed gauge's S+ cross "
             "row was generated (profile mode; defaults to 0.05 mm, the "
             "universal ProfileCalibrationGauge baseline).",
    )
    parser.add_argument(
        "--profile",
        type=str,
        default=None,
        help="Override the active profile name (else uses "
             "PRINT_PROFILE env var or 'fdm_standard').",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip the y/N confirmation. For fresh non-shipped profile "
             "names, also requires --profile (so an env-var typo "
             "cannot silently create a stray entry).",
    )
    parser.add_argument(
        "--gauge",
        type=str,
        default=None,
        help="(v2 placeholder) Select an opt-in alternate gauge for a "
             "knob. v1 has only one valid value per knob, defaulting "
             "to it — this flag exists to keep the CLI surface stable "
             "for v2 additions (e.g. bearing-pocket for press).",
    )
    return parser


_PROFILE_ONLY_FLAGS: tuple[tuple[str, str], ...] = (
    ("press_diameter", "--press-diameter"),
    ("slip_diameter", "--slip-diameter"),
    ("free_diameter", "--free-diameter"),
    ("shank_diameter", "--shank-diameter"),
    ("axial", "--axial"),
    ("slot", "--slot"),
    ("slot_built_radial", "--slot-built-radial"),
)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    # Reject mismatched mode flags explicitly rather than silently ignoring them.
    if args.knob == "profile" and args.diameter is not None:
        print(
            "ERROR: --diameter cannot be used with 'profile' mode. "
            "Use --press-diameter, --slip-diameter, and/or --free-diameter.",
            file=sys.stderr,
        )
        return 2
    if args.knob != "profile":
        bad_flags = [
            flag
            for attr, flag in _PROFILE_ONLY_FLAGS
            if getattr(args, attr) is not None
        ]
        if bad_flags:
            print(
                f"ERROR: {', '.join(bad_flags)} can only be used with "
                f"'profile' mode (got '{args.knob}'). Use --diameter for "
                f"single-knob modes.",
                file=sys.stderr,
            )
            return 2

    if args.gauge is not None:
        # v1: only the per-knob default gauge is valid. Accept the
        # flag for forward-compat surface stability, but reject any
        # value the v1 helper cannot route.
        print(
            f"WARNING: --gauge {args.gauge!r} is a v2 placeholder; "
            f"v1 routes every knob to its single default gauge "
            f"(MThreeClearanceGauge for free, MThreeNutPocketGauge "
            f"for press, AxleHoleGauge for slip, ProfileCalibrationGauge "
            f"for profile).",
            file=sys.stderr,
        )

    profile_name, profile_source = _resolve_active_profile_name(args)
    user_file = _resolve_calibrate_user_file()

    # FR17 — print resolved profile name BEFORE any prompt or write.
    print(
        f"Profile: {profile_name}  "
        f"(resolved from {profile_source})"
    )
    print(f"File:    {user_file}")
    print()

    if args.knob == "all":
        knobs = ["free", "press"]
    else:
        knobs = [args.knob]

    # Snapshot fresh-profile state BEFORE the session loop runs so a
    # mid-session write (which creates the entry on disk) doesn't mask
    # the fact that the profile was freshly created by THIS session.
    # Used by the end-of-session slot-gap surfacing below.
    pre_session_raw = _read_user_profiles_raw(user_file)
    profile_was_fresh_at_session_start = (
        profile_name not in pre_session_raw
    )

    # FR20 hard guard — non-interactive (`--yes`) creation of a fresh
    # non-shipped profile MUST be explicitly confirmed via `--profile`.
    # Without this, an env-var typo
    # (e.g. ``PRINT_PROFILE=bumbu_p1s__pla`` instead of
    # ``bambu_p1s__pla``) would silently materialise a stray entry on
    # the next ``--yes`` run. The interactive path (no ``--yes``)
    # already prompts for confirmation inside ``_run_one_knob``; this
    # guard closes the matching ``--yes`` hole that the ``--yes`` flag's
    # own help text already advertises. Fires ONCE at the top of
    # ``main()`` so it short-circuits before any per-knob prompting.
    if (
        args.yes
        and not args.profile
        and profile_was_fresh_at_session_start
        and profile_name not in _SHIPPED_PROFILE_NAMES
    ):
        print(
            f"ERROR: --yes was passed but the resolved profile "
            f"'{profile_name}' does not yet exist in "
            f"print_profiles_user.json and is not a shipped fallback.\n"
            f"To create a new profile entry non-interactively, also "
            f"pass:\n"
            f"    --profile {profile_name}\n"
            f"This guard prevents silent stray entries from an env-var "
            f"typo.\n"
            f"(Resolved from: {profile_source}.)",
            file=sys.stderr,
        )
        return 2

    if args.knob == "profile":
        return _run_profile_calibration(
            args, profile_name, profile_source, user_file
        )

    for i, knob in enumerate(knobs):
        next_knob = knobs[i + 1] if i + 1 < len(knobs) else None
        rc = _run_one_knob(
            knob, args, profile_name, profile_source, next_knob,
            user_file=user_file,
        )
        if rc != 0:
            return rc

    # End-of-session Stage-2b surface for the slot-gap. Fires when:
    #   1. ``slip`` was NOT part of the session's knob sequence
    #      (i.e. ``all`` or single-knob ``free``/``press``), AND
    #   2. The profile name was freshly created by this session, AND
    #   3. The post-write entry has no ``slip.slot`` value.
    # Surfaces the same Stage-2b contract as the per-knob slip warning
    # so a contributor running ``calibrate.py all`` against a fresh
    # ``<machine>__<material>__<brand>`` profile is told that
    # ``slip.slot`` will resolve to 0.0 (NOT the shipped fdm_standard
    # floor of 0.10). See design Open Concern OC2 (2026-05-25).
    if (
        "slip" not in knobs
        and profile_was_fresh_at_session_start
    ):
        post_session_raw = _read_user_profiles_raw(user_file)
        post_entry = post_session_raw.get(profile_name, {})
        post_slip = (
            post_entry.get("slip", {})
            if isinstance(post_entry, dict)
            else {}
        )
        if (
            isinstance(post_slip, dict)
            and "slot" not in post_slip
        ):
            print(
                "Note: this session created a fresh profile without "
                "calibrating `slip`, so"
            )
            print(
                "`slip.slot` will resolve to 0.0 (NOT the shipped "
                "fdm_standard floor of 0.10 mm)."
            )
            print(
                "If you want the conservative narrow-slot floor for "
                "downstream TechnicAxleHole"
            )
            print(
                "consumers, run `python3 tools/calibrate.py slip "
                "--gauge axle`, or add"
            )
            print(
                "`\"slot\": 0.10` under \"slip\" in "
                "print_profiles_user.json (copy the value from"
            )
            print("print_profiles.json:fdm_standard).")
            print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
