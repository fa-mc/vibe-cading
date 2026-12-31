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
    assert "--process" in proc.stdout


def test_one_shot_profile_update_direct_flags_and_positional(tmp_path, monkeypatch, capsys):
    user_file = tmp_path / "print_profiles_user.json"
    user_file.write_text(
        json.dumps({"other_profile": {"process": "fdm", "free": {"radial": 0.12}}}),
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
    out = capsys.readouterr().out
    assert "process: (unset) -> fdm" in out
    data = json.loads(user_file.read_text(encoding="utf-8"))
    # Untouched profile preserved
    assert data["other_profile"]["free"]["radial"] == 0.12
    assert data["other_profile"]["process"] == "fdm"
    prof = data["bambu_p1s__tpu72d"]
    assert prof["process"] == "fdm"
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
    assert data2["bambu_p1s__tpu72d"]["process"] == "fdm"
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


def test_process_flag_defaults_preservation_and_roundtrip_get_profile(
    tmp_path, monkeypatch, capsys
):
    """--process standalone/combined, fresh default 'fdm', preservation, and shipped inheritance."""
    from vibe_cading.print_settings import get_profile

    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", str(user_file))

    # 1. Fresh non-shipped profile without --process defaults to 'fdm' and loads cleanly.
    rc1 = calibrate_mod.main([
        "--slip-diameter", "3.10",
        "--profile", "bambu_p1s__petg_hf",
        "--yes",
    ])
    assert rc1 == 0
    out1 = capsys.readouterr().out
    assert "process: (unset) -> fdm" in out1
    loaded_fdm = get_profile("bambu_p1s__petg_hf", strict=True)
    assert loaded_fdm.process == "fdm"
    assert loaded_fdm.slip.radial == 0.05

    # 2. Fresh custom SLA profile with --process sla combined with diameter flag.
    rc2 = calibrate_mod.main([
        "--process", "sla",
        "--free-diameter", "3.30",
        "--profile", "saturn4__tough_resin",
        "--yes",
    ])
    assert rc2 == 0
    out2 = capsys.readouterr().out
    assert "process: (unset) -> sla" in out2
    loaded_sla = get_profile("saturn4__tough_resin", strict=True)
    assert loaded_sla.process == "sla"
    assert loaded_sla.free.radial == 0.05

    # 3. Subsequent partial update omitting --process preserves existing custom 'sla'.
    rc3 = calibrate_mod.main([
        "--press-diameter", "3.04",
        "--profile", "saturn4__tough_resin",
        "--yes",
    ])
    assert rc3 == 0
    out3 = capsys.readouterr().out
    assert "process:" not in out3
    loaded_sla2 = get_profile("saturn4__tough_resin", strict=True)
    assert loaded_sla2.process == "sla"
    assert loaded_sla2.press.radial == 0.02

    # 4. Standalone --process updates an existing profile without measurement flags.
    rc4 = calibrate_mod.main([
        "--process", "sls",
        "--profile", "saturn4__tough_resin",
        "--yes",
    ])
    assert rc4 == 0
    out4 = capsys.readouterr().out
    assert "process: sla -> sls" in out4
    assert get_profile("saturn4__tough_resin", strict=True).process == "sls"

    # 5. Updating a shipped profile without --process omits 'process' (inherits from shipped).
    rc5 = calibrate_mod.main([
        "--slip-diameter", "3.06",
        "--profile", "resin_precise",
        "--yes",
    ])
    assert rc5 == 0
    raw = json.loads(user_file.read_text(encoding="utf-8"))
    assert "process" not in raw["resin_precise"]
    assert get_profile("resin_precise", strict=True).process == "sla"

    # 6. Updating a legacy custom entry missing 'process' repairs it to 'fdm'.
    raw["legacy_custom"] = {"slip": {"radial": 0.06}}
    user_file.write_text(json.dumps(raw), encoding="utf-8")
    rc6 = calibrate_mod.main([
        "--free-diameter", "3.40",
        "--profile", "legacy_custom",
        "--yes",
    ])
    assert rc6 == 0
    out6 = capsys.readouterr().out
    assert "process: (unset) -> fdm" in out6
    assert get_profile("legacy_custom", strict=True).process == "fdm"


def test_radial_grade_monotonicity_warnings(tmp_path, monkeypatch, capsys):
    """Warn loudly when resolved radials violate free > slip >= press."""
    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)

    # 1. M3FitGauge 3.20 vs 3.00 nominal inversion: slip=3.25 (+0.125), free=3.35 (+0.075).
    rc1 = calibrate_mod.main([
        "--press-diameter", "3.08",
        "--slip-diameter", "3.25",
        "--free-diameter", "3.35",
        "--profile", "bambu_p1s__tpu72d_inv",
        "--yes",
    ])
    assert rc1 == 0
    out1 = capsys.readouterr().out
    assert "WARNING: resolved free.radial (+0.0750 mm) <= slip.radial (+0.1250 mm)" in out1
    assert "0.175 mm relative to 3.00 mm shank" in out1
    assert "slip.radial (+0.1250 mm) < press.radial" not in out1

    # 2. Inverted slip < press triggers the slip/press warning only.
    rc2 = calibrate_mod.main([
        "--press-diameter", "3.20",
        "--slip-diameter", "3.10",
        "--free-diameter", "3.60",
        "--profile", "bambu_p1s__slip_inv",
        "--yes",
    ])
    assert rc2 == 0
    out2 = capsys.readouterr().out
    assert "WARNING: resolved slip.radial (+0.0500 mm) < press.radial (+0.1000 mm)" in out2
    assert "resolved free.radial" not in out2

    # 3. Partial update pushing slip.radial above existing free.radial warns too.
    rc3 = calibrate_mod.main([
        "--slip-diameter", "3.45",
        "--profile", "bambu_p1s__slip_inv",
        "--yes",
    ])
    assert rc3 == 0
    out3 = capsys.readouterr().out
    assert "WARNING: resolved free.radial (+0.2000 mm) <= slip.radial (+0.2250 mm)" in out3

    # 4. Positive control: strictly ordered free (0.175) > slip (0.125) >= press (0.04) stays quiet.
    rc4 = calibrate_mod.main([
        "--press-diameter", "3.08",
        "--slip-diameter", "3.25",
        "--free-diameter", "3.55",
        "--profile", "bambu_p1s__ordered",
        "--yes",
    ])
    assert rc4 == 0
    out4 = capsys.readouterr().out
    assert "resolved free.radial" not in out4
    assert "resolved slip.radial" not in out4


def test_load_shipped_profiles_fallback_and_new_material_profile_override(
    tmp_path, monkeypatch, capsys
):
    """Fallback mirrors _FALLBACK_PROFILES (all 8 keys) and shipped material overrides inherit process."""
    from vibe_cading.print_settings import _FALLBACK_PROFILES, get_profile

    monkeypatch.setattr(calibrate_mod, "_SHIPPED_PROFILES_PATH", tmp_path / "missing.json")
    fallback = calibrate_mod._load_shipped_profiles()
    assert set(fallback.keys()) == set(_FALLBACK_PROFILES.keys())
    assert {"pla", "tpu_95a", "tpu_72d", "abs_asa"}.issubset(fallback.keys())
    # Returning a copy ensures callers cannot mutate print_settings._FALLBACK_PROFILES.
    fallback["tpu_72d"]["slip"]["radial"] = 99.0
    assert _FALLBACK_PROFILES["tpu_72d"]["slip"]["radial"] == 0.125

    user_file = tmp_path / "print_profiles_user.json"
    monkeypatch.setattr(calibrate_mod, "_USER_FILE", user_file)
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", str(user_file))

    # Calibrating shipped 'tpu_72d' with --slot compensates against shipped slip.radial=0.125
    # (delta +0.075 vs built 0.05 -> 0.20 - 0.075 = 0.125, distinct from shipped 0.075 so the
    # resolved-profile check is falsifiable) and omits 'process' so deep-merge inherits 'fdm'.
    rc = calibrate_mod.main(["--slot", "0.20", "--profile", "tpu_72d", "--yes"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "slip.slot compensated" in out
    raw = json.loads(user_file.read_text(encoding="utf-8"))
    assert "process" not in raw["tpu_72d"]
    assert raw["tpu_72d"]["slip"]["slot"] == 0.125
    prof = get_profile("tpu_72d", strict=True)
    assert prof.process == "fdm"
    assert prof.slip.radial == 0.125
    assert prof.slip.slot == 0.125
