#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Print-tolerance calibration helper for ``ProfileCalibrationGauge``.

Records measured fits from the composable calibration gauges
(:class:`~vibe_cading.mechanical.calibration.M3FitGauge`,
:class:`~vibe_cading.mechanical.calibration.TechnicAxleFitGauge`, and
:class:`~vibe_cading.mechanical.calibration.ProfileCalibrationGauge`) and writes
them into ``local/print_profiles_user.json`` via a single atomic field-level
JSON update — preserving untouched profiles and untouched fields.

Usage::

    # Interactive prompt mode (prompts for press / slip / free / optional slot)
    python3 vibe_cading/tools/calibrate.py

    # One-shot non-interactive update
    python3 vibe_cading/tools/calibrate.py \
        --press-diameter 2.90 --slip-diameter 3.05 --free-diameter 3.30 \
        --slot 0.10 --profile bambu_p1s__tpu72d --yes

    # Optional positional 'profile' is also accepted
    python3 vibe_cading/tools/calibrate.py profile --press-diameter 2.90 --yes --profile bambu_p1s__pla

Zero CAD-kernel imports at module load time so ``--help`` stays instant and
works in pure-stdlib environments.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from vibe_cading._user_config import resolve_user_config_dir  # noqa: E402
from vibe_cading.mechanical.screws.constants import METRIC_SIZES  # noqa: E402
from vibe_cading.print_settings import (  # noqa: E402
    PROCESS_TYPES,
    _resolve_user_file,
    get_default_profile_name,
)

_DEFAULT_USER_FILE = _REPO_ROOT / "local" / "print_profiles_user.json"
_USER_FILE = _DEFAULT_USER_FILE
_SHIPPED_PROFILES_PATH = _REPO_ROOT / "vibe_cading" / "print_profiles.json"

_M3_MAJOR_DIA: float = float(METRIC_SIZES["M3"]["major"])           # 3.0 mm
_M3_CLEARANCE_DIA: float = float(METRIC_SIZES["M3"]["clearance"])   # 3.2 mm
_DEFAULT_GAUGE_SLOT_RADIAL: float = 0.05
_SHIPPED_FDM_AXIAL_FLOOR: float = 0.20

_PROFILE_NESTED_DEFAULTS: dict[tuple[str, str], float] = {
    ("free", "radial"): 0.15,
    ("free", "axial"): 0.20,
    ("slip", "radial"): 0.05,
    ("slip", "axial"): 0.00,
    ("press", "radial"): 0.04,
    ("press", "axial"): 0.00,
}

_DESCRIPTION = """Record measured fits from ProfileCalibrationGauge / M3FitGauge / TechnicAxleFitGauge
into local/print_profiles_user.json via one atomic field-level merge.

Back-solves radial allowances against live M3 nominals:
  press.radial = (D_press - D_shank) / 2   (D_shank defaults to 3.00 mm)
  slip.radial  = (D_slip  - D_shank) / 2   (pass --shank-diameter for rolled 6g threads)
  free.radial  = (D_free  - 3.20)    / 2

Optional flags:
  --process P            manufacturing process (cnc, fdm, other, sla, sls)
  --axial A              explicitly write free/slip/press.axial (warns if < 0.20 mm)
  --slot S               write slip.slot from TechnicAxleFitGauge S+ row
  --slot-built-radial R  slip.radial used when printing S+ row (default: 0.05 mm)
"""


def _resolve_calibrate_user_file() -> Path:
    """Resolve the user-profiles path for calibration reads and atomic writes."""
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


def _load_shipped_profiles() -> dict[str, dict[str, Any]]:
    try:
        with open(_SHIPPED_PROFILES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, json.JSONDecodeError):
        pass
    return {
        "fdm_standard": {"process": "fdm", "slip": {"radial": 0.05, "axial": 0.20, "slot": 0.10}},
        "resin_precise": {"process": "sla", "slip": {"radial": 0.03, "axial": 0.05}},
        "cnc": {"process": "cnc", "slip": {"radial": 0.01, "axial": 0.00}},
        "petg": {"process": "fdm", "slip": {"radial": 0.15, "axial": 0.25, "slot": 0.15}},
    }


def _read_user_profiles_raw(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} contains invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a top-level JSON object")
    return data


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.calibrate.tmp.{os.getpid()}"
    serialised = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(serialised)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def _resolve_active_profile_name(args: argparse.Namespace) -> tuple[str, str]:
    if args.profile is not None:
        return args.profile.strip(), "--profile flag"
    env_name = (os.getenv("PRINT_PROFILE") or "").strip()
    if env_name:
        return env_name, "PRINT_PROFILE"
    return get_default_profile_name(), "default fallback"


def _compute_radial(measured_diameter: float, nominal: float) -> float:
    return round((measured_diameter - nominal) / 2.0, 4)


def _format_value(val: float) -> str:
    return f"{val:.4f}".rstrip("0").rstrip(".")


def _entry_has_grade_field(entry: dict[str, Any], grade: str, field: str) -> bool:
    sub = entry.get(grade)
    return isinstance(sub, dict) and field in sub and sub[field] is not None


def _set_grade_field(
    entry: dict[str, Any], grade: str, field: str, value: float
) -> dict[str, Any]:
    updated = copy.deepcopy(entry)
    grade_dict = updated.get(grade)
    if not isinstance(grade_dict, dict):
        grade_dict = {}
    grade_dict[field] = value
    updated[grade] = grade_dict
    return updated


def _effective_grade_radial(
    entry: dict[str, Any],
    grade: str,
    profile_name: str,
    shipped: dict[str, dict[str, Any]],
) -> float:
    if _entry_has_grade_field(entry, grade, "radial"):
        return float(entry[grade]["radial"])
    shipped_entry = shipped.get(profile_name)
    if isinstance(shipped_entry, dict):
        sub = shipped_entry.get(grade)
        if isinstance(sub, dict) and sub.get("radial") is not None:
            return float(sub["radial"])
    return _PROFILE_NESTED_DEFAULTS[(grade, "radial")]


def _validate_finite(name: str, val: float | None, *, positive: bool = False) -> None:
    if val is None:
        return
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite (got {val!r})")
    if positive and val <= 0.0:
        raise ValueError(f"{name} must be positive (got {val!r})")


def _prompt_optional_float(prompt: str, *, positive: bool = False) -> float | None:
    while True:
        raw = input(prompt).strip()
        if not raw:
            return None
        try:
            val = float(raw)
        except ValueError:
            print(f"  Invalid number {raw!r}; enter a value in mm or press Enter to skip.")
            continue
        if not math.isfinite(val) or (positive and val <= 0.0):
            print("  Value must be finite" + (" and positive." if positive else "."))
            continue
        return val


def _prompt_profile_name(default_name: str) -> str:
    raw = input(
        f"Profile '{default_name}' does not exist yet. "
        f"Press Enter to create '{default_name}', or type another name: "
    ).strip()
    return raw if raw else default_name


def _prompt_confirm() -> bool:
    ans = input("Write these updates? [y/N]: ").strip().lower()
    return ans in ("y", "yes")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vibe_cading/tools/calibrate.py",
        description=_DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default=None,
        choices=("profile",),
        help="Optional legacy positional 'profile' (flags work directly without a subcommand).",
    )
    parser.add_argument(
        "--press-diameter",
        type=float,
        default=None,
        help="M3 press-fit hole diameter in mm (nominal 3.0 or --shank-diameter).",
    )
    parser.add_argument(
        "--slip-diameter",
        type=float,
        default=None,
        help="M3 slip-fit hole diameter in mm (nominal 3.0 or --shank-diameter).",
    )
    parser.add_argument(
        "--free-diameter",
        type=float,
        default=None,
        help="M3 free-fit hole diameter in mm (nominal 3.2).",
    )
    parser.add_argument(
        "--shank-diameter",
        type=float,
        default=None,
        help="Caliper-measured M3 screw shank/major diameter in mm for press/slip math (default 3.00).",
    )
    parser.add_argument(
        "--axial",
        type=float,
        default=None,
        help="Explicit opt-in axial allowance override in mm (writes free/slip/press.axial; warns if < 0.20).",
    )
    parser.add_argument(
        "--slot",
        type=float,
        default=None,
        help="Optional Technic cross-slot S+ offset in mm (auto-compensated if slip.radial changes).",
    )
    parser.add_argument(
        "--slot-built-radial",
        type=float,
        default=None,
        help="slip.radial (mm) used when printing the Technic S+ gauge (default: 0.05).",
    )
    parser.add_argument(
        "--process",
        choices=sorted(PROCESS_TYPES),
        default=None,
        help="Manufacturing process for the target profile (defaults to 'fdm' on fresh custom profiles).",
    )
    parser.add_argument(
        "--profile",
        type=str,
        default=None,
        help="Target profile name (defaults to PRINT_PROFILE or 'fdm_standard').",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip y/N confirmation (creating a fresh non-shipped profile with --yes also requires --profile).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.profile is not None and not args.profile.strip():
        print("ERROR: --profile must be a non-empty profile name.", file=sys.stderr)
        return 2

    try:
        _validate_finite("--press-diameter", args.press_diameter, positive=True)
        _validate_finite("--slip-diameter", args.slip_diameter, positive=True)
        _validate_finite("--free-diameter", args.free_diameter, positive=True)
        _validate_finite("--shank-diameter", args.shank_diameter, positive=True)
        _validate_finite("--axial", args.axial)
        _validate_finite("--slot", args.slot)
        _validate_finite("--slot-built-radial", args.slot_built_radial)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    shipped = _load_shipped_profiles()
    shipped_names = frozenset(shipped.keys())
    profile_name, profile_source = _resolve_active_profile_name(args)
    user_file = _resolve_calibrate_user_file()

    print(f"Profile: {profile_name}  (resolved from {profile_source})")
    print(f"File:    {user_file}")
    print()

    try:
        raw = _read_user_profiles_raw(user_file)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    profile_existed = profile_name in raw
    if (
        args.yes
        and not args.profile
        and not profile_existed
        and profile_name not in shipped_names
    ):
        print(
            f"ERROR: --yes was passed for fresh non-shipped profile '{profile_name}' "
            f"(resolved from {profile_source}). Pass --profile {profile_name} explicitly "
            f"to guard against env-var typos.",
            file=sys.stderr,
        )
        return 2

    press_d = args.press_diameter
    slip_d = args.slip_diameter
    free_d = args.free_diameter
    shank_d = args.shank_diameter
    axial = args.axial
    slot = args.slot
    slot_built_radial = args.slot_built_radial
    process_arg = args.process

    any_flag = any(
        v is not None for v in (press_d, slip_d, free_d, axial, slot, process_arg)
    )
    if not any_flag:
        if args.yes:
            print(
                "ERROR: --yes requires at least one measurement flag or --process "
                "(--press-diameter, --slip-diameter, --free-diameter, --axial, --slot, or --process).",
                file=sys.stderr,
            )
            return 2
        print("Enter best-fitting gauge values in mm (press Enter to skip any field):")
        if shank_d is None:
            shank_d = _prompt_optional_float(
                f"  Measured M3 shank OD [Enter for nominal {_M3_MAJOR_DIA:.2f} mm]: ",
                positive=True,
            )
        press_d = _prompt_optional_float("  Press-fit hole diameter (firm push, zero wobble): ", positive=True)
        slip_d = _prompt_optional_float("  Slip-fit hole diameter (smooth slide, zero play): ", positive=True)
        free_d = _prompt_optional_float("  Free-fit hole diameter (drops freely): ", positive=True)
        slot = _prompt_optional_float("  Optional Technic S+ slot offset [Enter to skip]: ")
        if all(v is None for v in (press_d, slip_d, free_d, axial, slot, process_arg)):
            print("No measurements entered; nothing written.")
            return 0

    if (
        not profile_existed
        and profile_name not in shipped_names
        and not args.yes
        and not args.profile
    ):
        chosen_name = _prompt_profile_name(profile_name)
        if chosen_name != profile_name:
            profile_name = chosen_name
            profile_source = "interactive prompt"
        profile_existed = profile_name in raw

    pre_entry = raw.get(profile_name, {})
    if not isinstance(pre_entry, dict):
        pre_entry = {}
    after_entry = copy.deepcopy(pre_entry)

    pre_process_raw = pre_entry.get("process")
    pre_process: str | None = (
        pre_process_raw
        if isinstance(pre_process_raw, str) and pre_process_raw.strip()
        else None
    )
    process_update: tuple[str | None, str] | None = None
    if process_arg is not None:
        after_entry["process"] = process_arg
        process_update = (pre_process, process_arg)
    elif pre_process is None and profile_name not in shipped_names:
        after_entry["process"] = "fdm"
        process_update = (None, "fdm")

    updates: list[tuple[str, str, float | None, float]] = []
    warnings_to_show: list[str] = []

    def _pre_val(grade: str, field: str) -> float | None:
        return float(pre_entry[grade][field]) if _entry_has_grade_field(pre_entry, grade, field) else None

    shank_nominal = float(shank_d) if shank_d is not None else _M3_MAJOR_DIA
    r_pre_effective = _effective_grade_radial(pre_entry, "slip", profile_name, shipped)
    r_effective = r_pre_effective

    if slot_built_radial is not None and slot is None:
        warnings_to_show.append(
            "WARNING: --slot-built-radial was passed without --slot and has no effect."
        )
    if slot_built_radial is not None and abs(slot_built_radial) > 1.0:
        warnings_to_show.append(
            f"WARNING: --slot-built-radial={slot_built_radial:.4f} mm is unusually large; "
            f"verify units (expected small radial allowance in mm, e.g. 0.05)."
        )

    if press_d is not None:
        val = _compute_radial(press_d, shank_nominal)
        updates.append(("press", "radial", _pre_val("press", "radial"), val))
        after_entry = _set_grade_field(after_entry, "press", "radial", val)
    if slip_d is not None:
        val = _compute_radial(slip_d, shank_nominal)
        updates.append(("slip", "radial", _pre_val("slip", "radial"), val))
        after_entry = _set_grade_field(after_entry, "slip", "radial", val)
        r_effective = val
    if free_d is not None:
        val = _compute_radial(free_d, _M3_CLEARANCE_DIA)
        updates.append(("free", "radial", _pre_val("free", "radial"), val))
        after_entry = _set_grade_field(after_entry, "free", "radial", val)
    if axial is not None:
        val = round(float(axial), 4)
        if val < _SHIPPED_FDM_AXIAL_FLOOR:
            warnings_to_show.append(
                f"WARNING: --axial {val:.2f} mm is below shipped fdm_standard "
                f"({_SHIPPED_FDM_AXIAL_FLOOR:.2f} mm); top-entry counterbores do not "
                f"measure downward-pocket ceiling sag."
            )
        for grade in ("free", "slip", "press"):
            updates.append((grade, "axial", _pre_val(grade, "axial"), val))
            after_entry = _set_grade_field(after_entry, grade, "axial", val)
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
                f"r_new={r_effective:+.4f} mm) to preserve TechnicAxleHole ARM_WIDTH; "
                f"TIP_TO_TIP shifts by {tip_shift:+.3f} mm — re-verify critical "
                f"Technic fits with TechnicAxleFitGauge(slot_slip_radial={r_effective:.4f})."
            )
            if compensated_slot < 0.0:
                warnings_to_show.append(
                    f"WARNING: compensated slip.slot ({compensated_slot:.4f} mm) is negative; "
                    f"print a Stage 2 TechnicAxleFitGauge(slot_slip_radial={r_effective:.4f})."
                )
        updates.append(("slip", "slot", _pre_val("slip", "slot"), compensated_slot))
        after_entry = _set_grade_field(after_entry, "slip", "slot", compensated_slot)
    elif slip_d is not None and abs(r_effective - r_pre_effective) > 1e-6:
        existing_slot: float | None = _pre_val("slip", "slot")
        if existing_slot is None:
            shipped_slip = shipped.get(profile_name, {}).get("slip")
            if isinstance(shipped_slip, dict) and shipped_slip.get("slot") is not None:
                existing_slot = float(shipped_slip["slot"])
        if existing_slot is not None and abs(existing_slot) > 1e-9:
            delta_r = round(r_effective - r_pre_effective, 4)
            shift = 2.0 * delta_r
            warnings_to_show.append(
                f"WARNING: slip.radial changed by {delta_r:+.4f} mm while existing "
                f"slip.slot ({existing_slot:.4f} mm) stayed unchanged, shifting "
                f"TechnicAxleHole ARM_WIDTH and TIP_TO_TIP by {shift:+.3f} mm. Re-verify "
                f"with TechnicAxleFitGauge(slot_slip_radial={r_effective:.4f})."
            )

    if any(v is not None for v in (press_d, slip_d, free_d)):
        eff_press = _effective_grade_radial(after_entry, "press", profile_name, shipped)
        eff_slip = _effective_grade_radial(after_entry, "slip", profile_name, shipped)
        eff_free = _effective_grade_radial(after_entry, "free", profile_name, shipped)
        if eff_free <= eff_slip:
            shift_mm = _M3_CLEARANCE_DIA - shank_nominal
            shift_note = (
                f" M3FitGauge uses {_M3_CLEARANCE_DIA:.2f} mm nominal for --free-diameter "
                f"vs {shank_nominal:.2f} mm for --slip-diameter ({shift_mm:+.2f} mm shift), "
                f"which inverts free <= slip whenever the free hole is <= {shift_mm:.2f} mm "
                f"larger than the slip hole."
                if shift_mm > 0.0
                else ""
            )
            hint = ""
            if free_d is not None:
                shank_rel = _compute_radial(free_d, shank_nominal)
                if shank_rel > eff_slip:
                    hint = (
                        f" (e.g. {_format_value(shank_rel)} mm relative to "
                        f"{shank_nominal:.2f} mm shank)"
                    )
            warnings_to_show.append(
                f"WARNING: resolved free.radial ({eff_free:+.4f} mm) <= slip.radial "
                f"({eff_slip:+.4f} mm).{shift_note} Same-nominal consumers "
                f"(TechnicPinHole, Bearing, PrintInPlaceHinge) expect "
                f"free.radial > slip.radial; consider raising free.radial above "
                f"{eff_slip:+.4f} mm{hint}."
            )
        if eff_slip < eff_press:
            warnings_to_show.append(
                f"WARNING: resolved slip.radial ({eff_slip:+.4f} mm) < press.radial "
                f"({eff_press:+.4f} mm); same-nominal consumers expect "
                f"slip.radial >= press.radial (verify --slip-diameter >= --press-diameter)."
            )

    for msg in warnings_to_show:
        print(msg)

    print(f"Planned updates for {profile_name} ({profile_source}):")
    if process_update is not None:
        before_proc, after_proc = process_update
        before_proc_str = before_proc if before_proc is not None else "(unset)"
        print(f"  process: {before_proc_str} -> {after_proc}")
    for grade, field, before_val, after_val in updates:
        before_str = f"{_format_value(before_val)} mm" if before_val is not None else "(unset)"
        print(f"  {grade}.{field}: {before_str} -> {_format_value(after_val)} mm")
    print(f"Target file: {user_file}")

    if not args.yes and not _prompt_confirm():
        print("Aborted; no changes written.")
        return 0

    new_raw = copy.deepcopy(raw)
    new_raw[profile_name] = after_entry
    _atomic_write_json(user_file, new_raw)
    total_updates = len(updates) + (1 if process_update is not None else 0)
    print(f"WROTE {total_updates} field(s) to {user_file} under '{profile_name}'.")

    if not profile_existed and profile_name not in shipped_names:
        expected_fields = [
            (g, f) for g in ("free", "slip", "press") for f in ("radial", "axial")
        ]
        missing = [
            f"{g}.{f}={_PROFILE_NESTED_DEFAULTS[(g, f)]:.2f}"
            for g, f in expected_fields
            if not _entry_has_grade_field(after_entry, g, f)
        ]
        if missing:
            axial_unset = any(
                not _entry_has_grade_field(after_entry, g, "axial")
                for g in ("slip", "press")
            )
            suffix = (
                " — note unset slip/press axial fields default to 0.00 (not 0.20)"
                if axial_unset
                else ""
            )
            print(
                f"Note: fresh profile '{profile_name}' leaves uncalibrated fields unset "
                f"({', '.join(missing)}){suffix}."
            )
        if not _entry_has_grade_field(after_entry, "slip", "slot"):
            print(
                "Note: fresh profile has no `slip.slot`, so it resolves to 0.0 "
                "(not fdm_standard 0.10 mm). Pass --slot or add `\"slot\": 0.10` "
                "under \"slip\" in print_profiles_user.json if needed."
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
