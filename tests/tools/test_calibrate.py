# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the unified calibration helper CLI (``vibe_cading/tools/calibrate.py``)."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import vibe_cading.tools.calibrate as calibrate_mod

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_help_is_fast_and_zero_cadquery():
    t0 = time.monotonic()
    proc = subprocess.run(
        [sys.executable, str(_REPO_ROOT / "vibe_cading" / "tools" / "calibrate.py"), "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 3.0, f"--help took {elapsed:.2f}s (expected < 3s without CadQuery)"
    assert "--press-diameter" in proc.stdout
    assert "--slip-diameter" in proc.stdout
    assert "--free-diameter" in proc.stdout
    assert "--slot" in proc.stdout


def test_one_shot_profile_update_direct_flags_and_positional(tmp_path, monkeypatch, capsys):
    user_file = tmp_path / "print_profiles_user.json"
    user_file.write_text(
        json.dumps({"other_profile": {"free": {"radial": 0.12}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)

    rc = calibrate_mod.main([
        "--press-diameter", "2.90",
        "--slip-diameter", "3.05",
        "--free-diameter", "3.30",
        "--profile", "bambu_p1s__tpu72d",
        "--yes",
    ])
    assert rc == 0
    data = json.loads(user_file.read_text(encoding="utf-8"))
    # Untouched profile preserved
    assert data["other_profile"]["free"]["radial"] == 0.12
    prof = data["bambu_p1s__tpu72d"]
    assert prof["press"]["radial"] == -0.05
    assert prof["slip"]["radial"] == 0.025
    assert prof["free"]["radial"] == 0.05

    # Optional legacy positional 'profile' still accepted with --shank-diameter
    rc2 = calibrate_mod.main([
        "profile",
        "--press-diameter", "2.95",
        "--shank-diameter", "2.90",
        "--profile", "bambu_p1s__tpu72d",
        "--yes",
    ])
    assert rc2 == 0
    data2 = json.loads(user_file.read_text(encoding="utf-8"))
    assert data2["bambu_p1s__tpu72d"]["press"]["radial"] == 0.025
    # Previous slip/free preserved on partial update
    assert data2["bambu_p1s__tpu72d"]["slip"]["radial"] == 0.025
    assert data2["bambu_p1s__tpu72d"]["free"]["radial"] == 0.05


def test_axial_override_warning_and_fresh_profile_note_accuracy(tmp_path, monkeypatch, capsys):
    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)

    rc = calibrate_mod.main([
        "--free-diameter", "3.40",
        "--axial", "0.10",
        "--profile", "bambu_p1s__test_axial",
        "--yes",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "below shipped fdm_standard (0.20 mm)" in out
    # Because --axial was explicitly written, note must NOT claim slip/press axial=0.00
    assert "unset slip/press axial fields default to 0.00" not in out

    data = json.loads(user_file.read_text(encoding="utf-8"))
    for grade in ("free", "slip", "press"):
        assert data["bambu_p1s__test_axial"][grade]["axial"] == 0.1


def test_slot_compensation_and_petg_slot_only_and_sanity_warning(tmp_path, monkeypatch, capsys):
    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)

    # --slot alone on shipped 'petg' (shipped slip.radial=0.15 vs built 0.05 -> delta +0.10)
    rc = calibrate_mod.main(["--slot", "0.15", "--profile", "petg", "--yes"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "slip.slot compensated" in out
    data = json.loads(user_file.read_text(encoding="utf-8"))
    assert data["petg"]["slip"]["slot"] == 0.05

    # Extreme --slot-built-radial triggers sanity warning
    rc2 = calibrate_mod.main([
        "--slot", "0.10",
        "--slot-built-radial", "5.0",
        "--profile", "fdm_standard",
        "--yes",
    ])
    assert rc2 == 0
    assert "unusually large" in capsys.readouterr().out


def test_yes_guard_blocks_fresh_non_shipped_profile_without_explicit_flag(tmp_path, monkeypatch, capsys):
    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)
    monkeypatch.setenv("PRINT_PROFILE", "typo_machine__pla")

    rc = calibrate_mod.main(["--free-diameter", "3.40", "--yes"])
    assert rc == 2
    assert not user_file.exists()
    assert "--profile typo_machine__pla" in capsys.readouterr().err


def test_yes_without_any_measurement_flag_fails(tmp_path, monkeypatch, capsys):
    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)
    rc = calibrate_mod.main(["--profile", "fdm_standard", "--yes"])
    assert rc == 2
    assert "at least one measurement flag" in capsys.readouterr().err


def test_resolve_calibrate_user_file_prefers_existing_xdg_in_place(tmp_path, monkeypatch):
    """Existing resolved user file (including XDG) is updated in place."""
    xdg_dir = tmp_path / "xdg"
    xdg_file = xdg_dir / "vibe-cading" / "print_profiles_user.json"
    xdg_file.parent.mkdir(parents=True)
    xdg_file.write_text("{}", encoding="utf-8")

    monkeypatch.delenv("VIBE_PRINT_PROFILES_USER_PATH", raising=False)
    monkeypatch.delenv("VIBE_USER_CONFIG_DIR", raising=False)
    monkeypatch.setattr(calibrate_mod, "_resolve_user_file", lambda: xdg_file)
    assert calibrate_mod._resolve_calibrate_user_file() == xdg_file


def test_interactive_mode_preserves_cli_shank_diameter(tmp_path, monkeypatch):
    """Passing --shank-diameter on CLI must not be overwritten by interactive prompts."""
    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)
    # Only 4 prompts (press, slip, free, slot) + confirm — shank must NOT be prompted.
    answers = iter(["2.90", "", "", "", "y"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    rc = calibrate_mod.main(["--shank-diameter", "2.95", "--profile", "fdm_standard"])
    assert rc == 0
    data = json.loads(user_file.read_text(encoding="utf-8"))
    # (2.90 - 2.95) / 2 = -0.025 (would be -0.05 if shank_d had been wiped to 3.00)
    assert data["fdm_standard"]["press"]["radial"] == -0.025


def test_blank_profile_flag_and_whitespace_env_handled_safely(tmp_path, monkeypatch, capsys):
    """Empty/whitespace --profile fails loudly; whitespace PRINT_PROFILE falls back safely."""
    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)

    for bad_profile in ("", "   "):
        rc = calibrate_mod.main([
            "--free-diameter", "3.40",
            "--profile", bad_profile,
            "--yes",
        ])
        assert rc == 2
        assert not user_file.exists()
        assert "non-empty" in capsys.readouterr().err

    monkeypatch.setenv("PRINT_PROFILE", "   ")
    rc_ws = calibrate_mod.main(["--free-diameter", "3.40", "--yes"])
    assert rc_ws == 0
    data = json.loads(user_file.read_text(encoding="utf-8"))
    assert "" not in data
    assert "fdm_standard" in data
