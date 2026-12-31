# SPDX-License-Identifier: Apache-2.0

"""Tolerance-profile schema + legacy-bridge regression tests.

Design reference: §Tests T1–T22 + §Success Criteria 1–9 in
``.agents/plans/2026-05-23-print-profile-foundation_design.md`` (current
foundation refactor); earlier history in
``.agents/plans/2026-05-13-pre-oss-models-structure_design.md``.

The Phase 3 refactor restructured ``ToleranceProfile`` from a flat
``z_clearance``/``free_fit``/``slip_fit``/``press_fit`` shape into a
nested ``{free, slip, press}`` of ``FitGrade(radial, axial)`` slots.
A legacy-flat → nested bridge keeps old ``print_profiles_user.json``
files working transparently.  The 2026-05-23 refactor adds
field-level deep-merge semantics (a user can override one leaf
without restating its siblings) and the file/env-var rename to
``print_profiles*`` / ``PRINT_PROFILE``.

This module asserts:

1. The dataclass slot shape (``ToleranceProfile.free.radial``, etc.).
2. The legacy → nested migration is geometry-preserving.
3. The default-name resolution path (``get_profile()`` with no args).
4. The 2026-05-23 ``_deep_merge_profiles`` algorithm — branch
   semantics, type-mismatch + null hard-rejection, unrecognized leaf
   keys pass through without shifting downstream tolerances.
5. The deprecation-warning emitter — one stderr line + one
   ``DeprecationWarning`` per (process, key).
6. The shipped-profile backward-compat snapshot — the shipped
   profiles resolve to their pinned 11-tuples (name + process + 9 grades)
   bit-identically under the new loader.
"""

from __future__ import annotations

import json
import warnings

import pytest

import vibe_cading.print_settings as print_settings_module
from vibe_cading.print_settings import (
    FitGrade,
    ToleranceProfile,
    _deep_merge_profiles,
    _profile_from_nested,
    get_default_profile_name,
    get_profile,
    resolve_profile,
)


def _reset_deprecation_state() -> None:
    """Clear the module-level ``_emitted_warnings`` set between tests."""
    print_settings_module._emitted_warnings.clear()


@pytest.fixture(autouse=False)
def reset_deprecations():
    """Fixture-style reset wrapper for tests that opt in."""
    _reset_deprecation_state()
    yield
    _reset_deprecation_state()


# --------------------------------------------------------------------------
# FitGrade — the radial/axial slot shape (Phase 3 §1)
# --------------------------------------------------------------------------

def test_fitgrade_required_radial():
    """A ``FitGrade`` carries a required ``radial`` and optional ``axial``."""
    grade = FitGrade(radial=0.15)
    assert grade.radial == 0.15
    assert grade.axial == 0.0  # default


def test_fitgrade_both_slots():
    """Both slots assignable explicitly."""
    grade = FitGrade(radial=0.15, axial=0.20)
    assert grade.radial == 0.15
    assert grade.axial == 0.20


# --------------------------------------------------------------------------
# FitGrade.slot — narrow-slot allowance (Stage 2b §T1)
# --------------------------------------------------------------------------

def test_fitgrade_slot_defaults_zero():
    """``slot`` is the optional third allowance — defaults to 0.0.

    Stage 2b Test #1: a ``FitGrade`` built without ``slot`` reports
    ``slot == 0.0`` (no narrow-slot widening), keeping every pre-Stage-2b
    ``FitGrade(...)`` call site unaffected.
    """
    grade = FitGrade(radial=0.05, axial=0.20)
    assert grade.slot == 0.0


def test_fitgrade_slot_assignable():
    """``slot`` is assignable explicitly alongside ``radial`` / ``axial``."""
    grade = FitGrade(radial=0.05, axial=0.20, slot=0.10)
    assert grade.radial == 0.05
    assert grade.axial == 0.20
    assert grade.slot == 0.10


# --------------------------------------------------------------------------
# ToleranceProfile — nested ``free`` / ``slip`` / ``press`` access (Phase 3 §2)
# --------------------------------------------------------------------------

def test_tolerance_profile_nested_access():
    """The five-field shape: name + process + three ``FitGrade`` slots."""
    prof = ToleranceProfile(
        name="example",
        process="fdm",
        free=FitGrade(radial=0.15, axial=0.20),
        slip=FitGrade(radial=0.05, axial=0.10),
        press=FitGrade(radial=-0.04, axial=0.05),
    )
    # Nested access pattern that every cutter callsite uses.
    assert prof.process == "fdm"
    assert prof.free.radial == 0.15
    assert prof.free.axial == 0.20
    assert prof.slip.radial == 0.05
    assert prof.slip.axial == 0.10
    assert prof.press.radial == -0.04
    assert prof.press.axial == 0.05


def test_profile_from_nested_dict():
    """``_profile_from_nested`` builds a ``ToleranceProfile`` from a nested dict."""
    prof = _profile_from_nested(
        "fdm_test",
        {
            "process": "fdm",
            "free": {"radial": 0.15, "axial": 0.20},
            "slip": {"radial": 0.05, "axial": 0.20},
            "press": {"radial": -0.04, "axial": 0.20},
        },
    )
    assert prof.name == "fdm_test"
    assert prof.process == "fdm"
    assert prof.free.radial == 0.15
    assert prof.slip.radial == 0.05
    assert prof.press.radial == -0.04
    # All three carry the matching axial value
    assert prof.free.axial == 0.20
    assert prof.slip.axial == 0.20
    assert prof.press.axial == 0.20


def test_profile_from_nested_dict_omitting_slot_defaults_zero():
    """A nested entry without a ``slot`` key loads ``slot == 0.0``.

    Stage 2b Test #2: ``_fitgrade_from_dict`` defaults the optional
    ``slot`` key to 0.0 — a pre-Stage-2b nested profile (no ``slot``
    anywhere) keeps pre-Stage-2b narrow-slot behaviour.
    """
    prof = _profile_from_nested(
        "no_slot",
        {
            "process": "fdm",
            "free": {"radial": 0.15, "axial": 0.20},
            "slip": {"radial": 0.05, "axial": 0.20},
            "press": {"radial": 0.04, "axial": 0.20},
        },
    )
    assert prof.free.slot == 0.0
    assert prof.slip.slot == 0.0
    assert prof.press.slot == 0.0


def test_profile_from_nested_dict_reads_slot():
    """An explicit per-grade ``slot`` key is read into ``FitGrade.slot``."""
    prof = _profile_from_nested(
        "with_slot",
        {
            "process": "fdm",
            "free": {"radial": 0.15, "axial": 0.20},
            "slip": {"radial": 0.05, "axial": 0.20, "slot": 0.10},
            "press": {"radial": 0.04, "axial": 0.20},
        },
    )
    assert prof.slip.slot == 0.10
    # Grades omitting the key still default to 0.0.
    assert prof.free.slot == 0.0
    assert prof.press.slot == 0.0


# --------------------------------------------------------------------------
# Default resolver — ``get_profile()`` with no args (Phase 3 §4)
# --------------------------------------------------------------------------

def test_get_profile_returns_tolerance_profile():
    """``get_profile()`` with no name returns a fully-shaped profile."""
    prof = get_profile()
    assert isinstance(prof, ToleranceProfile)
    assert isinstance(prof.free, FitGrade)
    assert isinstance(prof.slip, FitGrade)
    assert isinstance(prof.press, FitGrade)


def test_get_profile_named_fdm_standard():
    """``fdm_standard`` is the tracked default and always resolves."""
    prof = get_profile("fdm_standard")
    assert isinstance(prof, ToleranceProfile)
    assert prof.name == "fdm_standard"
    # Sanity bounds — fdm_standard has positive radial allowances.
    assert prof.free.radial > 0.0
    assert prof.free.axial >= 0.0


def test_get_profile_unknown_falls_back_to_hardcoded(capsys):
    """Unknown names emit a stderr warning and return ``fdm_standard``.

    Updated 2026-05-23 (Test T13 / Q2 resolution): the substring-classification
    heuristic was dropped — unknown profile names no longer silently propagate
    as the resolved profile's label.  Instead, ``get_profile`` emits a stderr
    warning and returns a profile labelled ``"fdm_standard"`` (the coarse-default
    fallback).  This surfaces calibration mistakes (typos in ``PRINT_PROFILE``,
    missing profile entries) that the old silent-pass-through hid.
    """
    prof = get_profile("some_unknown_profile_name_xyz")
    assert isinstance(prof, ToleranceProfile)
    # New behaviour: the resolved profile is labelled "fdm_standard", NOT the
    # unknown requested name — so a downstream calibration mistake is visible.
    assert prof.name == "fdm_standard"

    captured = capsys.readouterr()
    assert "some_unknown_profile_name_xyz" in captured.err
    assert "fdm_standard" in captured.err
    for shipped_name in print_settings_module._FALLBACK_PROFILES:
        assert shipped_name in captured.err


def test_get_profile_unknown_warning_emitted_once_per_process(capsys):
    """Follow-up 3: unknown-profile-name warning fires exactly once per process per name.

    Before the follow-up, ``get_profile()``'s unknown-profile-name warning
    was an unconditional ``print(..., file=sys.stderr)`` — fine for one-shot
    CLI use but spammy in a build loop that resolves the same unknown name
    once per model class.  The follow-up factors out a generic ``_emit_once``
    helper that handles the once-per-process guard for any warning category,
    and routes the unknown-profile-name warning through it under the
    ``UserWarning`` category with a ``WARNING:`` stderr prefix.

    This test verifies:
      1. The first ``get_profile("nonexistent_profile_xyz")`` call emits the
         ``WARNING: unknown print profile 'nonexistent_profile_xyz'`` line.
      2. A second call with the same unknown name does NOT re-emit it.
      3. Both calls return a profile labelled ``fdm_standard`` — the unknown
         name is NOT silently propagated.
    """
    # Reset the module-level once-per-process guard so this test's emission
    # is not suppressed by a prior unrelated test that used the same key.
    print_settings_module._emitted_warnings.clear()

    prof_first = get_profile("nonexistent_profile_xyz")
    prof_second = get_profile("nonexistent_profile_xyz")

    # Both calls return the coarse-default fallback labelled "fdm_standard"
    # — the unknown name is NOT silently propagated as the resolved label.
    assert isinstance(prof_first, ToleranceProfile)
    assert isinstance(prof_second, ToleranceProfile)
    assert prof_first.name == "fdm_standard"
    assert prof_second.name == "fdm_standard"

    # Exactly one WARNING line in stderr across the two calls — the guard
    # suppresses the second emission.
    captured = capsys.readouterr()
    assert captured.err.count(
        "WARNING: unknown print profile 'nonexistent_profile_xyz'"
    ) == 1


def test_get_default_profile_name_env_var():
    """The default-name resolver returns a non-empty string."""
    name = get_default_profile_name()
    assert isinstance(name, str)
    assert name  # non-empty


# --------------------------------------------------------------------------
# T1–T5: _deep_merge_profiles algorithm (Data Contract §1)
# --------------------------------------------------------------------------

def test_deep_merge_leaf_wins():
    """T1 (FR8): user overrides ``slip.radial`` only; siblings inherit from base.

    Worked example from Data Contract §1: base ``slip = {radial: 0.05,
    axial: 0.20, slot: 0.10}``; user override carries only ``radial =
    0.11``; the merged dict carries ``radial = 0.11`` (user wins) and
    ``axial = 0.20`` + ``slot = 0.10`` (inherited from base via branch (a)).
    """
    base = {"fdm_standard": {"slip": {"radial": 0.05, "axial": 0.20, "slot": 0.10}}}
    override = {"fdm_standard": {"slip": {"radial": 0.11}}}
    merged = _deep_merge_profiles(base, override)
    assert merged == {
        "fdm_standard": {"slip": {"radial": 0.11, "axial": 0.20, "slot": 0.10}}
    }


def test_deep_merge_disjoint_keys():
    """T2 (FR8, FR9): user defines a profile that base does not; both top-level keys survive.

    Branch (b): key absent from base, present in override → override value
    copied through verbatim.  Branch (a) on the other top-level key keeps
    the base entry unchanged.
    """
    base = {
        "fdm_standard": {"slip": {"radial": 0.05, "axial": 0.20, "slot": 0.10}},
        "resin_precise": {"slip": {"radial": 0.03, "axial": 0.05}},
    }
    override = {"bambu_p1s__pla_overture": {"slip": {"radial": 0.11}}}
    merged = _deep_merge_profiles(base, override)
    assert set(merged.keys()) == {"fdm_standard", "resin_precise", "bambu_p1s__pla_overture"}
    assert merged["resin_precise"] == {"slip": {"radial": 0.03, "axial": 0.05}}
    assert merged["bambu_p1s__pla_overture"] == {"slip": {"radial": 0.11}}


def test_deep_merge_type_mismatch_raises():
    """T3 (FR8, FR11, Domain integrity): primitive-vs-dict mismatch raises.

    Branch (e): the user puts a primitive where the base has a dict —
    silent shape coercion downstream is exactly the silent-tolerance-shift
    the domain-integrity gate guards against.  The merge must raise
    ``ValueError`` naming the JSON-pointer-style key path.
    """
    base = {"fdm_standard": {"slip": {"radial": 0.05, "axial": 0.20}}}
    override = {"fdm_standard": {"slip": 0.11}}  # primitive where dict expected
    with pytest.raises(ValueError) as exc_info:
        _deep_merge_profiles(base, override)
    msg = str(exc_info.value)
    # Key path should be present (JSON-pointer-style with `/` separator).
    assert "fdm_standard/slip" in msg
    assert "type mismatch" in msg


def test_deep_merge_null_leaf_raises():
    """T4 (FR11, Q3): a null leaf override raises ``ValueError``.

    Branch (f): silent "reset to default via null" is too easy a foot-gun;
    ``null`` is not a tolerance-domain-valid value.  The merge must raise
    ``ValueError`` naming the JSON-pointer-style key path and the word
    "null".
    """
    base = {"fdm_standard": {"slip": {"radial": 0.05, "axial": 0.20, "slot": 0.10}}}
    override = {"fdm_standard": {"slip": {"slot": None}}}
    with pytest.raises(ValueError) as exc_info:
        _deep_merge_profiles(base, override)
    msg = str(exc_info.value)
    assert "fdm_standard/slip/slot" in msg
    assert "null" in msg


def test_deep_merge_typo_does_not_shift_tolerance():
    """T5 (FR8, Domain integrity): a typo'd override leaf does not shift the resolved value.

    Data Contract §1's deliberate trade-off: unrecognized leaf keys are
    silently accepted into the merged dict but never read by any consumer
    (``_fitgrade_from_dict`` reads only ``radial`` / ``axial`` / ``slot``).
    A typo'd ``radail`` therefore loads but does NOT shift the resolved
    ``slip.radial`` value — the failure mode is *visible in test output*
    (the typo is preserved in the merged dict but ignored downstream),
    not a silent tolerance shift.
    """
    base = {"fdm_standard": {"process": "fdm", "slip": {"radial": 0.05, "axial": 0.20, "slot": 0.10}}}
    override = {"fdm_standard": {"slip": {"radail": 0.11}}}  # typo!
    merged = _deep_merge_profiles(base, override)
    # The typo lands in the merged dict — visible in test output.
    assert merged["fdm_standard"]["slip"]["radail"] == 0.11
    # But the resolved profile's slip.radial still equals the BASE value.
    prof = _profile_from_nested("fdm_standard", merged["fdm_standard"])
    assert prof.process == "fdm"
    assert prof.slip.radial == 0.05  # unchanged by typo — base value wins
    assert prof.slip.axial == 0.20  # untouched
    assert prof.slip.slot == 0.10  # untouched


def test_deep_merge_does_not_mutate_inputs():
    """Sanity check: ``_deep_merge_profiles`` returns a NEW dict.

    Invariant in Data Contract §1: base and override are unmodified.
    """
    base = {"fdm_standard": {"slip": {"radial": 0.05}}}
    override = {"fdm_standard": {"slip": {"radial": 0.11}}}
    base_snapshot = json.dumps(base, sort_keys=True)
    override_snapshot = json.dumps(override, sort_keys=True)
    _deep_merge_profiles(base, override)
    assert json.dumps(base, sort_keys=True) == base_snapshot
    assert json.dumps(override, sort_keys=True) == override_snapshot


def test_deep_merge_null_leaf_in_override_only_subtree_raises():
    """Follow-up 1: a null leaf nested inside an override-only sub-tree raises.

    Before the follow-up, ``_deep_merge_profiles`` Pass 2 (the branch (b)
    loop over override-only keys) only checked ``override_v is None`` at
    the immediate level of the override-only sub-tree.  A user override
    that introduces a brand-new top-level profile key with a nested null
    leaf — e.g. ``{"new_profile": {"slip": {"radial": null}}}`` — bypassed
    the §1 branch (f) rejection because ``new_profile``'s value is a dict
    (passes the top-level ``is None`` check) and the function did not
    recurse into override-only dict values.

    The follow-up adds ``_validate_no_null_leaves`` which recursively
    walks any override-only dict value, raising ``ValueError`` on the
    first ``None`` leaf using the same JSON-pointer-style key-path
    message format as branch (f).
    """
    with pytest.raises(
        ValueError,
        match=r"null tolerance at new_profile/slip/radial is not a valid override",
    ):
        _deep_merge_profiles({}, {"new_profile": {"slip": {"radial": None}}})


# --------------------------------------------------------------------------
# T6: file-resolution chain (Data Contract §4)
# --------------------------------------------------------------------------

def _import_print_settings_against(tmp_path, monkeypatch):
    """Re-point ``print_settings`` file resolution at ``tmp_path``.

    Do NOT call ``importlib.reload(print_settings_module)`` here: reloading
    re-defines ``ToleranceProfile``, which breaks ``isinstance`` checks in
    previously imported modules (e.g. ``vibe_cading.rc.wheels.hub_interfaces``).
    ``monkeypatch`` plus ``_emitted_warnings.clear()`` already isolate all
    mutable module state.
    """
    monkeypatch.setattr(print_settings_module, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(print_settings_module, "_resolve_shipped_file", lambda: tmp_path / "print_profiles.json" if (tmp_path / "print_profiles.json").exists() else None)
    monkeypatch.setattr(print_settings_module, "_resolve_user_file", lambda: tmp_path / "print_profiles_user.json" if (tmp_path / "print_profiles_user.json").exists() else None)
    print_settings_module._emitted_warnings.clear()
    return print_settings_module


def test_loader_prefers_new_shipped_filename(tmp_path, monkeypatch, capsys):
    """T6 (FR1, FR12): ``print_profiles.json`` present → loaded with no deprecation warning."""
    mod = _import_print_settings_against(tmp_path, monkeypatch)
    (tmp_path / "print_profiles.json").write_text(json.dumps({
        "fdm_standard": {
            "process": "fdm",
            "free":  {"radial": 0.15, "axial": 0.20},
            "slip":  {"radial": 0.05, "axial": 0.20, "slot": 0.10},
            "press": {"radial": 0.04, "axial": 0.20},
        },
    }))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        profiles = mod._load_json_profiles()
    assert "fdm_standard" in profiles
    captured = capsys.readouterr()
    assert "DEPRECATION" not in captured.err
    assert not any(issubclass(w.category, DeprecationWarning) for w in caught)


def test_resolvers_return_canonical_paths_or_none(tmp_path, monkeypatch):
    """Regression guard for the OSS-publication hard-cut of legacy filenames.

    Without this guard, a future contributor accidentally re-introducing a
    legacy branch with the wrong precedence order goes undetected.  Asserts
    each resolver returns the canonical file when present and ``None`` when
    absent — no dual-path or legacy-name behaviour is permitted.
    """
    mod = _import_print_settings_against(tmp_path, monkeypatch)

    assert mod._resolve_shipped_file() is None
    assert mod._resolve_user_file() is None

    shipped = tmp_path / "print_profiles.json"
    shipped.write_text("{}")
    user = tmp_path / "print_profiles_user.json"
    user.write_text("{}")
    assert mod._resolve_shipped_file() == shipped
    assert mod._resolve_user_file() == user

    # Legacy-named files are NOT honoured post-hard-cut.
    (tmp_path / "machine_profiles.json").write_text("{}")
    (tmp_path / "machine_profiles_user.json").write_text("{}")
    shipped.unlink()
    user.unlink()
    assert mod._resolve_shipped_file() is None
    assert mod._resolve_user_file() is None


# --------------------------------------------------------------------------
# T9 + T9b: backward-compat snapshot (Data Contract §8)
# --------------------------------------------------------------------------

def test_backward_compat_snapshot(tmp_path, monkeypatch):
    """T9 (FR9, NFC backward-compat floor, Domain integrity).

    Snapshot the resolved 11-tuple for the maintainer's actual current
    user-file shape — a full-grade override of a new top-level profile
    key (``bambu_p1s``).  Under the new loader the merge is branch-(b):
    the new top-level key flows through verbatim because the base does
    not carry it.  The resolved tuple must equal the pinned snapshot
    bit-identically (the floor the §8 invariant claims).
    """
    mod = _import_print_settings_against(tmp_path, monkeypatch)
    # Shipped: today's print_profiles.json content (verbatim).
    (tmp_path / "print_profiles.json").write_text(json.dumps({
        "fdm_standard": {
            "process": "fdm",
            "free":  {"radial": 0.15, "axial": 0.20, "slot": 0.00},
            "slip":  {"radial": 0.05, "axial": 0.20, "slot": 0.10},
            "press": {"radial": 0.04, "axial": 0.20, "slot": 0.00},
        },
        "resin_precise": {
            "process": "sla",
            "free":  {"radial": 0.05, "axial": 0.05},
            "slip":  {"radial": 0.03, "axial": 0.05},
            "press": {"radial": 0.02, "axial": 0.05},
        },
        "cnc": {
            "process": "cnc",
            "free":  {"radial": 0.02, "axial": 0.00},
            "slip":  {"radial": 0.01, "axial": 0.00},
            "press": {"radial": 0.00, "axial": 0.00},
        },
    }))
    # User: maintainer print_profiles_user.json content with required process.
    (tmp_path / "print_profiles_user.json").write_text(json.dumps({
        "bambu_p1s": {
            "process": "fdm",
            "free":  {"radial": 0.15, "axial": 0.20},
            "slip":  {"radial": 0.11, "axial": 0.20, "slot": 0.10},
            "press": {"radial": 0.04, "axial": 0.20},
        },
    }))
    prof = mod.get_profile("bambu_p1s")
    resolved = (
        prof.name,
        prof.process,
        prof.free.radial, prof.free.axial, prof.free.slot,
        prof.slip.radial, prof.slip.axial, prof.slip.slot,
        prof.press.radial, prof.press.axial, prof.press.slot,
    )
    # Pinned snapshot — the maintainer's bambu_p1s profile resolved under
    # the new loader.  Branch (b) of the merge takes the user dict verbatim;
    # _fitgrade_from_dict defaults free.slot and press.slot to 0.0.
    assert resolved == ("bambu_p1s", "fdm", 0.15, 0.20, 0.0, 0.11, 0.20, 0.10, 0.04, 0.20, 0.0)


def test_shipped_profiles_pinned_tuples(tmp_path, monkeypatch):
    """T9b (FR9, NFC backward-compat floor, Domain integrity).

    Snapshot the new loader's resolution of each shipped profile name in
    ``_FALLBACK_PROFILES``.  The pinned tuples below include each profile's
    required ``process`` plus all 9 leaf-float grades (72 floats total across
    8 shipped profiles).  A regression (e.g. accidentally zeroing
    ``fdm_standard.slip.slot``, changing a ``process``, dropping a profile,
    or mis-routing deep-merge) will fail loudly.
    """
    # Exercise the loader against an empty repo root so no JSON files exist
    # — get_profile() must then hit the hardcoded _FALLBACK_PROFILES path
    # via _fallback_profile().  This is the disaster-recovery floor.
    mod = _import_print_settings_against(tmp_path, monkeypatch)
    expected = {
        "fdm_standard":  ("fdm_standard",  "fdm", 0.15, 0.20, 0.0,  0.05,  0.20, 0.10,  0.04, 0.20, 0.0),
        "resin_precise": ("resin_precise", "sla", 0.05, 0.05, 0.0,  0.03,  0.05, 0.0,   0.02, 0.05, 0.0),
        "cnc":           ("cnc",           "cnc", 0.02, 0.0,  0.0,  0.01,  0.0,  0.0,   0.0,  0.0,  0.0),
        "petg":          ("petg",          "fdm", 0.20, 0.25, 0.0,  0.15,  0.25, 0.15,  0.06, 0.25, 0.0),
        "pla":           ("pla",           "fdm", 0.15, 0.20, 0.0,  0.05,  0.20, 0.10,  0.04, 0.20, 0.0),
        "tpu_95a":       ("tpu_95a",       "fdm", 0.25, 0.30, 0.0,  0.18,  0.30, 0.15,  0.00, 0.30, 0.0),
        "tpu_72d":       ("tpu_72d",       "fdm", 0.18, 0.20, 0.0,  0.125, 0.20, 0.075, 0.04, 0.20, 0.0),
        "abs_asa":       ("abs_asa",       "fdm", 0.20, 0.25, 0.0,  0.10,  0.25, 0.12,  0.05, 0.25, 0.0),
    }
    assert set(expected.keys()) == set(mod._FALLBACK_PROFILES.keys()), (
        "T9b pinned map must cover every key in _FALLBACK_PROFILES"
    )
    for name, expected_tuple in expected.items():
        prof = mod.get_profile(name)
        resolved = (
            prof.name,
            prof.process,
            prof.free.radial, prof.free.axial, prof.free.slot,
            prof.slip.radial, prof.slip.axial, prof.slip.slot,
            prof.press.radial, prof.press.axial, prof.press.slot,
        )
        assert resolved == expected_tuple, (
            f"shipped profile {name!r} resolved to {resolved}, "
            f"expected {expected_tuple}"
        )


def test_shipped_json_and_fallback_parity_and_invariants():
    """Shipped print_profiles.json and _FALLBACK_PROFILES stay in exact 1:1 parity.

    Also enforces two structural invariants on every shipped profile:
    - radial grade monotonicity: ``free.radial >= slip.radial >= press.radial``
      (required by same-nominal consumers such as TechnicPinHole, Bearing,
      and PrintInPlaceHinge);
    - key disjointness: no shipped key contains ``__`` (reserved for user
      ``<machine>__<material>[__<brand>]`` calibration keys).
    """
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[1]
    shipped = json.loads(
        (repo_root / "vibe_cading" / "print_profiles.json").read_text(encoding="utf-8")
    )
    fallback = print_settings_module._FALLBACK_PROFILES

    assert list(shipped.keys()) == list(fallback.keys()), (
        f"Shipped JSON keys {list(shipped.keys())} drifted from "
        f"_FALLBACK_PROFILES keys {list(fallback.keys())}"
    )

    for name in shipped:
        assert "__" not in name, (
            f"Shipped key {name!r} must not contain '__' "
            f"(reserved for user <machine>__<material> keys)"
        )
        prof_json = _profile_from_nested(name, shipped[name])
        prof_fb = _profile_from_nested(name, fallback[name])
        tuple_json = (
            prof_json.process,
            prof_json.free.radial, prof_json.free.axial, prof_json.free.slot,
            prof_json.slip.radial, prof_json.slip.axial, prof_json.slip.slot,
            prof_json.press.radial, prof_json.press.axial, prof_json.press.slot,
        )
        tuple_fb = (
            prof_fb.process,
            prof_fb.free.radial, prof_fb.free.axial, prof_fb.free.slot,
            prof_fb.slip.radial, prof_fb.slip.axial, prof_fb.slip.slot,
            prof_fb.press.radial, prof_fb.press.axial, prof_fb.press.slot,
        )
        assert tuple_json == tuple_fb, (
            f"Parity mismatch for {name!r}: print_profiles.json={tuple_json} "
            f"vs _FALLBACK_PROFILES={tuple_fb}"
        )
        assert prof_json.free.radial >= prof_json.slip.radial >= prof_json.press.radial, (
            f"Shipped profile {name!r} violates radial monotonicity: "
            f"free={prof_json.free.radial}, slip={prof_json.slip.radial}, "
            f"press={prof_json.press.radial}"
        )


# --------------------------------------------------------------------------
# T10–T12: env-var resolution chain (Data Contract §3)
# --------------------------------------------------------------------------

def test_env_new_var_wins(monkeypatch, capsys, reset_deprecations):
    """T10 (FR1): ``PRINT_PROFILE`` set → wins; no deprecation warning."""
    monkeypatch.setenv("PRINT_PROFILE", "my_custom_profile")
    monkeypatch.delenv("VIBE_PRINT_PROFILE", raising=False)
    monkeypatch.delenv("VIBE_MACHINE_PROFILE", raising=False)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        name = get_default_profile_name()
    assert name == "my_custom_profile"
    captured = capsys.readouterr()
    assert "DEPRECATION" not in captured.err
    assert not any(issubclass(w.category, DeprecationWarning) for w in caught)


def test_env_legacy_vars_no_longer_read(monkeypatch, capsys, reset_deprecations):
    """T11 (FR1, FR4): legacy ``VIBE_*_PROFILE`` env vars set, canonical
    ``PRINT_PROFILE`` unset → resolves to ``"fdm_standard"``.

    Hard-cut regression guard added 2026-05-28 (env-var-prefix-drop PR,
    superseded by the supersession note in
    ``.agents/plans/2026-05-28-env-var-prefix-drop_req.md``).  The PR #8
    deprecation window for the ``VIBE_`` prefix is closed — neither
    ``VIBE_PRINT_PROFILE`` nor ``VIBE_MACHINE_PROFILE`` is consulted by
    the resolver any longer.  A future contributor accidentally
    re-introducing the legacy branch trips this test.  Per Admin's
    hard-cut posture (Open Question Q1 resolution), the fallback is
    silent — no deprecation warning is emitted; the contributor
    discovers the rename via tooling / docs / first-print fit drift.
    """
    monkeypatch.delenv("PRINT_PROFILE", raising=False)
    monkeypatch.setenv("VIBE_PRINT_PROFILE", "should_be_ignored_legacy")
    monkeypatch.setenv("VIBE_MACHINE_PROFILE", "should_also_be_ignored")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        name = get_default_profile_name()
    assert name == "fdm_standard", (
        "Legacy VIBE_*_PROFILE env vars must NOT influence the resolved "
        "profile name post-2026-05-28 hard-cut."
    )
    captured = capsys.readouterr()
    assert "DEPRECATION" not in captured.err, (
        "Hard-cut posture (Q1): no deprecation warning on legacy env var; "
        "silent fallback to fdm_standard."
    )
    assert not any(issubclass(w.category, DeprecationWarning) for w in caught)


def test_env_neither_returns_default(monkeypatch, capsys, reset_deprecations):
    """T12 (FR1): no env var set → ``"fdm_standard"``."""
    monkeypatch.delenv("PRINT_PROFILE", raising=False)
    monkeypatch.delenv("VIBE_PRINT_PROFILE", raising=False)
    monkeypatch.delenv("VIBE_MACHINE_PROFILE", raising=False)
    name = get_default_profile_name()
    assert name == "fdm_standard"
    captured = capsys.readouterr()
    assert "DEPRECATION" not in captured.err


# --------------------------------------------------------------------------
# T17: module docstring covers the new contracts (FR4, FR15)
# --------------------------------------------------------------------------

def test_module_docstring_documents_new_contracts():
    """T17 (FR4, FR15): module docstring names every Q1–Q6-resolved contract.

    The docstring is the in-code source of truth for the loader contract;
    a refactor that drops one of these references silently breaks the
    contributor's primary onboarding surface.
    """
    doc = print_settings_module.__doc__
    assert doc is not None
    # Canonical env var name (post-2026-05-28 hard-cut of VIBE_ prefix).
    assert "PRINT_PROFILE" in doc
    # Q4 — canonical file name.
    assert "print_profiles.json" in doc
    # Q4 — key convention with `__` separator (search both quoted and unquoted).
    assert "<machine>__<material>" in doc
    # Q1 — field-level deep merge documented.
    assert "deep-merge" in doc.lower() or "deep merge" in doc.lower()
    # Q3 — null rejection rule.
    assert "null" in doc.lower()


# --------------------------------------------------------------------------
# T18: smoke — a profile-consuming model class loads (FR3, NFC loader-runtime)
# --------------------------------------------------------------------------

def test_resolve_profile_variants(monkeypatch):
    """PR 1 Contract 4: resolve_profile honors PRINT_PROFILE, str, passthrough, and rejects bad types."""
    monkeypatch.setenv("PRINT_PROFILE", "cnc")
    assert resolve_profile(None) == get_profile("cnc")
    assert resolve_profile() == get_profile("cnc")

    prof_petg = resolve_profile("petg")
    prof_resin = resolve_profile("resin_precise")
    assert isinstance(prof_petg, ToleranceProfile)
    assert isinstance(prof_resin, ToleranceProfile)
    assert prof_petg != prof_resin

    # Existing ToleranceProfile passes through by identity.
    assert resolve_profile(prof_petg) is prof_petg

    with pytest.raises(TypeError):
        resolve_profile(123)  # type: ignore[arg-type]


def test_profile_calibration_gauge_loads_cleanly():
    """Smoke test: composable ProfileCalibrationGauge constructs without error."""
    pytest.importorskip("build123d")
    from vibe_cading.mechanical.calibration import ProfileCalibrationGauge

    gauge = ProfileCalibrationGauge(labels=False)
    assert gauge.solid.solid_count == 1
    prof = get_profile()
    assert prof.slip.radial > 0.0


# --------------------------------------------------------------------------
# PR 2 Test #7: PRINT_PROFILE honoring, holes.py .tolerance / .solid, &
# two-tier constructor-vs-call-time precedence (gated on build123d)
# --------------------------------------------------------------------------

def test_print_profile_env_honored_by_holes_and_hinge(monkeypatch):
    """PR 2 Test #7: ``ClearanceHole`` and ``PrintInPlaceHinge`` track ``PRINT_PROFILE``.

    Switching ``PRINT_PROFILE`` across ``"fdm_standard"`` -> ``"cnc"`` ->
    ``"petg"`` must shift ``ClearanceHole(3.0, 5.0).tolerance``, ``.solid``,
    ``.to_cutter()``, and ``PrintInPlaceHinge()`` clearances/geometry.

    Falsifier: hardcoded ``"fdm_standard"`` defaults ignore ``PRINT_PROFILE``,
    yielding identical diameters/clearances across all three settings.
    """
    pytest.importorskip("build123d")
    from vibe_cading.geometry import Solid
    from vibe_cading.mechanical.hinge import PrintInPlaceHinge
    from vibe_cading.mechanical.holes import ClearanceHole

    hole_solid_dias: dict[str, float] = {}
    hole_cutter_dias: dict[str, float] = {}
    hinge_clearances: dict[str, float] = {}
    hinge_volumes: dict[str, float] = {}

    for profile_name in ("fdm_standard", "cnc", "petg"):
        monkeypatch.setenv("PRINT_PROFILE", profile_name)
        expected_prof = get_profile(profile_name)
        expected_dia = 3.0 + 2.0 * expected_prof.free.radial

        hole = ClearanceHole(3.0, 5.0)
        assert hole.tolerance == expected_prof

        solid = hole.solid
        cutter = hole.to_cutter()
        assert isinstance(solid, Solid)
        assert isinstance(cutter, Solid)

        solid_dia = solid.bounding_box().xlen
        cutter_dia = cutter.bounding_box().xlen
        assert solid_dia == pytest.approx(expected_dia, abs=1e-4)
        assert cutter_dia == pytest.approx(expected_dia, abs=1e-4)

        hinge = PrintInPlaceHinge()
        assert hinge.clearance == pytest.approx(expected_prof.free.radial, abs=1e-9)
        assert hinge.face_gap == pytest.approx(expected_prof.free.radial, abs=1e-9)

        hole_solid_dias[profile_name] = solid_dia
        hole_cutter_dias[profile_name] = cutter_dia
        hinge_clearances[profile_name] = hinge.clearance
        hinge_volumes[profile_name] = hinge.leaf_a.volume

    assert hole_solid_dias["cnc"] < hole_solid_dias["fdm_standard"] < hole_solid_dias["petg"]
    assert hole_cutter_dias["cnc"] < hole_cutter_dias["fdm_standard"] < hole_cutter_dias["petg"]
    assert hinge_clearances["cnc"] < hinge_clearances["fdm_standard"] < hinge_clearances["petg"]
    # Tighter clearances remove less material from the hinge leaf.
    assert hinge_volumes["cnc"] > hinge_volumes["fdm_standard"] > hinge_volumes["petg"]


def test_print_profile_env_honored_by_clearance_hole(monkeypatch):
    """``ClearanceHole`` honors ``PRINT_PROFILE`` cleanly in zero-CadQuery runs."""
    pytest.importorskip("build123d")
    from vibe_cading.geometry import Solid
    from vibe_cading.mechanical.holes import ClearanceHole

    dias: dict[str, float] = {}
    for profile_name in ("fdm_standard", "cnc", "petg"):
        monkeypatch.setenv("PRINT_PROFILE", profile_name)
        expected_prof = get_profile(profile_name)
        expected_dia = 3.0 + 2.0 * expected_prof.free.radial
        hole = ClearanceHole(3.0, 5.0)
        assert hole.tolerance == expected_prof
        solid = hole.solid
        cutter = hole.to_cutter()
        assert isinstance(solid, Solid) and isinstance(cutter, Solid)
        dias[profile_name] = solid.bounding_box().xlen
        assert dias[profile_name] == pytest.approx(expected_dia, abs=1e-4)
        assert cutter.bounding_box().xlen == pytest.approx(expected_dia, abs=1e-4)
    assert dias["cnc"] < dias["fdm_standard"] < dias["petg"]


def test_holes_two_tier_profile_precedence(monkeypatch):
    """PR 2 Test #7: call-time profile > constructor profile > ``PRINT_PROFILE``.

    Falsifier: dropping ``self._profile`` precedence causes
    ``ClearanceHole(3.0, 5.0, profile="cnc").to_cutter()`` to pick up
    ``PRINT_PROFILE="petg"`` instead of ``"cnc"``, or causes call-time
    ``to_cutter(profile="petg")`` to stay pinned at ``"cnc"``.
    """
    pytest.importorskip("build123d")
    from vibe_cading.geometry import Solid
    from vibe_cading.mechanical.holes import ClearanceHole

    monkeypatch.setenv("PRINT_PROFILE", "petg")
    cnc_prof = get_profile("cnc")
    petg_prof = get_profile("petg")
    fdm_prof = get_profile("fdm_standard")

    cnc_dia = 3.0 + 2.0 * cnc_prof.free.radial
    petg_dia = 3.0 + 2.0 * petg_prof.free.radial
    fdm_dia = 3.0 + 2.0 * fdm_prof.free.radial

    hole = ClearanceHole(3.0, 5.0, profile="cnc")
    assert hole.tolerance == cnc_prof

    # Constructor profile ("cnc") beats ambient PRINT_PROFILE ("petg").
    solid = hole.solid
    cutter_default = hole.to_cutter()
    assert isinstance(solid, Solid)
    assert isinstance(cutter_default, Solid)
    assert solid.bounding_box().xlen == pytest.approx(cnc_dia, abs=1e-4)
    assert cutter_default.bounding_box().xlen == pytest.approx(cnc_dia, abs=1e-4)

    # Call-time profile ("petg" str) overrides constructor profile ("cnc").
    cutter_petg = hole.to_cutter(profile="petg")
    assert isinstance(cutter_petg, Solid)
    assert cutter_petg.bounding_box().xlen == pytest.approx(petg_dia, abs=1e-4)
    assert cutter_petg.bounding_box().xlen > cutter_default.bounding_box().xlen

    # Call-time ToleranceProfile instance also overrides constructor profile.
    cutter_fdm = hole.to_cutter(profile=fdm_prof)
    assert isinstance(cutter_fdm, Solid)
    assert cutter_fdm.bounding_box().xlen == pytest.approx(fdm_dia, abs=1e-4)


def test_all_seven_holes_default_tolerance_and_solid(monkeypatch):
    """PR 2 Test #7: all 7 ``holes.py`` classes resolve ``.tolerance`` and build ``.solid``.

    Falsifier: leaving ``self.tolerance = profile`` returns ``None`` for default
    ``profile=None``, crashing ``.solid`` with ``AttributeError: 'NoneType'``.
    """
    pytest.importorskip("build123d")
    from vibe_cading.geometry import Solid
    from vibe_cading.mechanical.holes import (
        CaptiveNutPocket,
        ClearanceHole,
        CounterboreHole,
        Keyhole,
        SlottedHole,
        TaperedHole,
        TeardropHole,
    )

    monkeypatch.setenv("PRINT_PROFILE", "cnc")
    expected_prof = get_profile("cnc")

    holes = [
        ClearanceHole(diameter=3.0, depth=5.0),
        CounterboreHole(
            shaft_diameter=3.0, shaft_depth=5.0,
            head_diameter=5.5, head_depth=3.0,
        ),
        TeardropHole(diameter=3.0, depth=5.0),
        SlottedHole(diameter=3.0, length=10.0, depth=5.0),
        TaperedHole(top_diameter=5.5, bottom_diameter=3.0, depth=5.0),
        Keyhole(
            head_diameter=5.5, shaft_diameter=3.0,
            length=4.0, depth=5.0,
        ),
        CaptiveNutPocket(width_across_flats=5.5, thickness=2.4),
    ]

    for hole in holes:
        tol = hole.tolerance
        assert isinstance(tol, ToleranceProfile), (
            f"{type(hole).__name__}.tolerance returned {tol!r}, expected ToleranceProfile"
        )
        assert tol == expected_prof

        solid = hole.solid
        assert isinstance(solid, Solid), (
            f"{type(hole).__name__}.solid returned {type(solid).__name__}, expected Solid"
        )
        assert solid.solid_count == 1


# --------------------------------------------------------------------------
# _resolve_user_file precedence (env > cwd > repo root > XDG config > None)
# --------------------------------------------------------------------------

def test_resolve_user_file_cascade_including_xdg_config(tmp_path, monkeypatch):
    """Verify full ``_resolve_user_file`` precedence including ``~/.config/vibe-cading/``.

    Falsifier: if the XDG config fallback is missing or ordered ahead of
    cwd / repo-root overrides, either the worktree-shared config is ignored
    or a local worktree override fails to shadow it.
    """
    env_dir = tmp_path / "env"
    cwd_dir = tmp_path / "cwd"
    repo_dir = tmp_path / "repo"
    xdg_dir = tmp_path / "xdg"
    home_dir = tmp_path / "home"
    for d in (env_dir, cwd_dir, repo_dir, xdg_dir, home_dir):
        d.mkdir()

    monkeypatch.delenv("VIBE_PRINT_PROFILES_USER_PATH", raising=False)
    monkeypatch.delenv("VIBE_USER_CONFIG_DIR", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_dir))
    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.chdir(cwd_dir)
    monkeypatch.setattr(print_settings_module, "_REPO_ROOT", repo_dir)

    # Nothing present → None.
    assert print_settings_module._resolve_user_file() is None

    # Default ~/.config fallback when XDG_CONFIG_HOME is unset/empty.
    monkeypatch.setenv("XDG_CONFIG_HOME", "")
    home_cfg = home_dir / ".config" / "vibe-cading" / "print_profiles_user.json"
    home_cfg.parent.mkdir(parents=True)
    home_cfg.write_text("{}")
    assert print_settings_module._resolve_user_file() == home_cfg

    # Relative XDG_CONFIG_HOME is ignored per XDG Base Directory spec.
    rel_cfg = cwd_dir / "rel_xdg" / "vibe-cading" / "print_profiles_user.json"
    rel_cfg.parent.mkdir(parents=True)
    rel_cfg.write_text("{}")
    monkeypatch.setenv("XDG_CONFIG_HOME", "rel_xdg")
    assert print_settings_module._resolve_user_file() == home_cfg

    # Absolute XDG_CONFIG_HOME takes precedence over ~/.config.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_dir))
    xdg_cfg = xdg_dir / "vibe-cading" / "print_profiles_user.json"
    xdg_cfg.parent.mkdir(parents=True)
    xdg_cfg.write_text("{}")
    assert print_settings_module._resolve_user_file() == xdg_cfg

    # Repo-root legacy override beats XDG config.
    repo_cfg = repo_dir / "print_profiles_user.json"
    repo_cfg.write_text("{}")
    assert print_settings_module._resolve_user_file() == repo_cfg

    # Repo-root local/ override beats legacy repo root.
    repo_local_cfg = repo_dir / "local" / "print_profiles_user.json"
    repo_local_cfg.parent.mkdir(parents=True)
    repo_local_cfg.write_text("{}")
    assert print_settings_module._resolve_user_file() == repo_local_cfg

    # CWD legacy override beats repo root.
    cwd_cfg = cwd_dir / "print_profiles_user.json"
    cwd_cfg.write_text("{}")
    assert print_settings_module._resolve_user_file() == cwd_cfg

    # CWD local/ override beats CWD legacy.
    cwd_local_cfg = cwd_dir / "local" / "print_profiles_user.json"
    cwd_local_cfg.parent.mkdir(parents=True)
    cwd_local_cfg.write_text("{}")
    assert print_settings_module._resolve_user_file() == cwd_local_cfg

    # VIBE_USER_CONFIG_DIR beats CWD/repo/XDG and short-circuits to None if absent.
    iso_dir = tmp_path / "isolated_dir"
    iso_dir.mkdir()
    monkeypatch.setenv("VIBE_USER_CONFIG_DIR", str(iso_dir))
    assert print_settings_module._resolve_user_file() is None
    iso_cfg = iso_dir / "print_profiles_user.json"
    iso_cfg.write_text("{}")
    assert print_settings_module._resolve_user_file() == iso_cfg

    # Explicit VIBE_PRINT_PROFILES_USER_PATH beats everything else.
    env_cfg = env_dir / "custom_profiles.json"
    env_cfg.write_text("{}")
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", str(env_cfg))
    assert print_settings_module._resolve_user_file() == env_cfg


def test_user_config_primary_checkout_root_and_env_isolation(tmp_path, monkeypatch):
    """Linked worktree resolves to <primary>/local and '' blocks .env setdefault."""
    from vibe_cading._env import load_env_file
    from vibe_cading._user_config import (
        primary_checkout_root,
        resolve_user_config_dir,
    )

    # Build a realistic primary checkout + linked worktree with relative commondir.
    primary = tmp_path / "primary"
    primary_git = primary / ".git"
    wt_admin = primary_git / "worktrees" / "feat"
    wt_dir = primary / ".worktrees" / "feat"
    wt_admin.mkdir(parents=True)
    wt_dir.mkdir(parents=True)
    (wt_admin / "commondir").write_text("../..\n", encoding="utf-8")
    (wt_dir / ".git").write_text(f"gitdir: {wt_admin}\n", encoding="utf-8")

    assert primary_checkout_root(primary) == primary
    assert primary_checkout_root(wt_dir) == primary

    monkeypatch.delenv("VIBE_USER_CONFIG_DIR", raising=False)
    monkeypatch.delenv("VIBE_PRINT_PROFILES_USER_PATH", raising=False)
    assert resolve_user_config_dir(wt_dir) == primary / "local"

    # Non-repo directory falls back to XDG config dir.
    non_repo = tmp_path / "wheel_only"
    non_repo.mkdir()
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    assert resolve_user_config_dir(non_repo) == xdg / "vibe-cading"

    # Worktree sees <primary>/local/print_profiles_user.json automatically.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(print_settings_module, "_REPO_ROOT", wt_dir)
    primary_local_file = primary / "local" / "print_profiles_user.json"
    primary_local_file.parent.mkdir(parents=True)
    primary_local_file.write_text("{}", encoding="utf-8")
    assert print_settings_module._resolve_user_file() == primary_local_file

    # Airtight VIBE_USER_CONFIG_DIR override wins even when nonexistent.
    custom_dir = tmp_path / "nonexistent_cfg"
    monkeypatch.setenv("VIBE_USER_CONFIG_DIR", str(custom_dir))
    assert resolve_user_config_dir(wt_dir) == custom_dir
    assert print_settings_module._resolve_user_file() is None

    # Negative control: .env setting both override vars cannot defeat "" pinning.
    poison_env = tmp_path / ".env"
    poison_profile = tmp_path / "poison_profiles.json"
    poison_presets = tmp_path / "poison_presets.toml"
    poison_profile.write_text("{}", encoding="utf-8")
    poison_presets.write_text("[presets]\n", encoding="utf-8")
    poison_env.write_text(
        f"VIBE_PRINT_PROFILES_USER_PATH={poison_profile}\n"
        f"VIBE_PRESETS_PATH={poison_presets}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", "")
    monkeypatch.setenv("VIBE_PRESETS_PATH", "")
    load_env_file(poison_env)
    import os

    assert os.environ["VIBE_PRINT_PROFILES_USER_PATH"] == ""
    assert os.environ["VIBE_PRESETS_PATH"] == ""
    assert print_settings_module._resolve_user_file() is None
    from vibe_cading.tools import presets as presets_module

    assert presets_module.resolve_user_presets_path() is None


def test_strict_profile_mode_rejects_empty_and_unknown():
    """strict=True raises ValueError on '' or unknown profile names (no silent fallback)."""
    assert get_profile("fdm_standard", strict=True).name == "fdm_standard"
    assert resolve_profile("petg", strict=True).name == "petg"

    with pytest.raises(ValueError, match="Empty print profile"):
        get_profile("", strict=True)
    with pytest.raises(ValueError, match="Empty print profile"):
        resolve_profile("", strict=True)
    with pytest.raises(ValueError, match="Unknown print profile"):
        get_profile("nonexistent_printer_xyz", strict=True)
    with pytest.raises(ValueError, match="Unknown print profile"):
        resolve_profile("nonexistent_printer_xyz", strict=True)


def test_load_profile_file_strict_layouts_and_rejections(tmp_path):
    """load_profile_file accepts unwrapped & single-key snapshots and rejects malformed inputs."""
    from vibe_cading.print_settings import load_profile_file

    # 1. Unwrapped single-profile object (with omitted slot -> 0.0).
    unwrapped = tmp_path / "unwrapped.json"
    unwrapped.write_text(
        json.dumps(
            {
                "name": "snapshot_unwrapped",
                "process": "fdm",
                "free": {"radial": 0.18, "axial": 0.22},
                "slip": {"radial": 0.06, "axial": 0.20, "slot": 0.11},
                "press": {"radial": 0.03, "axial": 0.18},
            }
        ),
        encoding="utf-8",
    )
    prof_u = load_profile_file(unwrapped)
    assert prof_u.name == "snapshot_unwrapped"
    assert prof_u.process == "fdm"
    assert prof_u.free.radial == pytest.approx(0.18)
    assert prof_u.free.slot == pytest.approx(0.0)
    assert prof_u.slip.slot == pytest.approx(0.11)

    # 2. Single-key mapping layout.
    mapped = tmp_path / "mapped.json"
    mapped.write_text(
        json.dumps(
            {
                "snapshot_mapped": {
                    "process": "sla",
                    "free": {"radial": 0.12, "axial": 0.14},
                    "slip": {"radial": 0.04, "axial": 0.14},
                    "press": {"radial": 0.02, "axial": 0.14},
                }
            }
        ),
        encoding="utf-8",
    )
    prof_m = load_profile_file(mapped)
    assert prof_m.name == "snapshot_mapped"
    assert prof_m.process == "sla"
    assert prof_m.press.radial == pytest.approx(0.02)
    assert prof_m.press.slot == pytest.approx(0.0)

    # 3. Missing 'process' on unwrapped object raises a clear error mentioning 'process'.
    missing_proc_unwrapped = tmp_path / "missing_proc_unwrapped.json"
    missing_proc_unwrapped.write_text(
        json.dumps(
            {
                "name": "no_proc_unwrapped",
                "free": {"radial": 0.1, "axial": 0.1},
                "slip": {"radial": 0.1, "axial": 0.1},
                "press": {"radial": 0.1, "axial": 0.1},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="process"):
        load_profile_file(missing_proc_unwrapped)

    # Missing 'process' on single-key mapping raises a clear error mentioning 'process'.
    missing_proc_mapped = tmp_path / "missing_proc_mapped.json"
    missing_proc_mapped.write_text(
        json.dumps(
            {
                "no_proc_mapped": {
                    "free": {"radial": 0.1, "axial": 0.1},
                    "slip": {"radial": 0.1, "axial": 0.1},
                    "press": {"radial": 0.1, "axial": 0.1},
                }
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="process"):
        load_profile_file(missing_proc_mapped)

    # 4. Malformed snapshots rejected loudly.
    bad_payloads = [
        # Missing grade
        {
            "name": "bad",
            "process": "fdm",
            "free": {"radial": 0.1, "axial": 0.1},
            "slip": {"radial": 0.1, "axial": 0.1},
        },
        # Invalid process string (unwrapped)
        {
            "name": "bad_proc",
            "process": "laser",
            "free": {"radial": 0.1, "axial": 0.1},
            "slip": {"radial": 0.1, "axial": 0.1},
            "press": {"radial": 0.1, "axial": 0.1},
        },
        # Null process (unwrapped)
        {
            "name": "null_proc",
            "process": None,
            "free": {"radial": 0.1, "axial": 0.1},
            "slip": {"radial": 0.1, "axial": 0.1},
            "press": {"radial": 0.1, "axial": 0.1},
        },
        # Non-str process (single-key)
        {
            "int_proc": {
                "process": 42,
                "free": {"radial": 0.1, "axial": 0.1},
                "slip": {"radial": 0.1, "axial": 0.1},
                "press": {"radial": 0.1, "axial": 0.1},
            }
        },
        # Bool instead of float
        {
            "name": "bad_bool",
            "process": "fdm",
            "free": {"radial": True, "axial": 0.1},
            "slip": {"radial": 0.1, "axial": 0.1},
            "press": {"radial": 0.1, "axial": 0.1},
        },
        # Multi-key mapping
        {
            "p1": {
                "process": "fdm",
                "free": {"radial": 0.1, "axial": 0.1},
                "slip": {"radial": 0.1, "axial": 0.1},
                "press": {"radial": 0.1, "axial": 0.1},
            },
            "p2": {
                "process": "sla",
                "free": {"radial": 0.2, "axial": 0.2},
                "slip": {"radial": 0.2, "axial": 0.2},
                "press": {"radial": 0.2, "axial": 0.2},
            },
        },
        # Extra top-level key on unwrapped object
        {
            "name": "bad_extra",
            "process": "fdm",
            "free": {"radial": 0.1, "axial": 0.1},
            "slip": {"radial": 0.1, "axial": 0.1},
            "press": {"radial": 0.1, "axial": 0.1},
            "unexpected": 1,
        },
        # Extra key on single-key mapping
        {
            "bad_mapped_extra": {
                "process": "cnc",
                "free": {"radial": 0.1, "axial": 0.1},
                "slip": {"radial": 0.1, "axial": 0.1},
                "press": {"radial": 0.1, "axial": 0.1},
                "unexpected": 1,
            }
        },
    ]
    for idx, payload in enumerate(bad_payloads):
        p = tmp_path / f"bad_{idx}.json"
        p.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(ValueError):
            load_profile_file(p)

    # NaN / Inf rejected (raw text because stdlib json.loads parses NaN/Infinity).
    nan_file = tmp_path / "bad_nan.json"
    nan_file.write_text(
        '{"name": "nan_prof", "process": "fdm", '
        '"free": {"radial": NaN, "axial": 0.1}, '
        '"slip": {"radial": 0.1, "axial": 0.1}, '
        '"press": {"radial": 0.1, "axial": 0.1}}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="finite"):
        load_profile_file(nan_file)

    with pytest.raises(ValueError, match="not found"):
        load_profile_file(tmp_path / "does_not_exist.json")


def test_ignore_user_profiles_skips_ambient_but_honors_explicit_env(tmp_path, monkeypatch):
    """ignore_user_profiles=True / VIBE_IGNORE_USER_PROFILES=1 skips local/ while honoring explicit path."""
    import vibe_cading.print_settings as ps

    local_dir = tmp_path / "local"
    local_dir.mkdir()
    ambient_user = local_dir / "print_profiles_user.json"
    ambient_user.write_text(
        json.dumps(
            {
                "ambient_only": {
                    "process": "fdm",
                    "free": {"radial": 0.99, "axial": 0.99},
                    "slip": {"radial": 0.99, "axial": 0.99},
                    "press": {"radial": 0.99, "axial": 0.99},
                }
            }
        ),
        encoding="utf-8",
    )
    explicit_user = tmp_path / "explicit_profiles.json"
    explicit_user.write_text(
        json.dumps(
            {
                "explicit_only": {
                    "process": "sla",
                    "free": {"radial": 0.42, "axial": 0.42},
                    "slip": {"radial": 0.42, "axial": 0.42},
                    "press": {"radial": 0.42, "axial": 0.42},
                }
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ps, "_REPO_ROOT", tmp_path)
    monkeypatch.delenv("VIBE_USER_CONFIG_DIR", raising=False)
    monkeypatch.delenv("VIBE_PRINT_PROFILES_USER_PATH", raising=False)
    monkeypatch.delenv("VIBE_IGNORE_USER_PROFILES", raising=False)

    # Positive control: ambient local/ profile loads normally.
    assert get_profile("ambient_only", strict=True).free.radial == pytest.approx(0.99)

    # ignore_user_profiles=True hides ambient profile.
    with pytest.raises(ValueError, match="Unknown print profile"):
        get_profile("ambient_only", strict=True, ignore_user_profiles=True)

    # VIBE_IGNORE_USER_PROFILES=1 hides ambient profile even through 0-arg _resolve_user_file().
    monkeypatch.setenv("VIBE_IGNORE_USER_PROFILES", "1")
    assert ps._resolve_user_file() is None
    with pytest.raises(ValueError, match="Unknown print profile"):
        get_profile("ambient_only", strict=True)

    # Explicit VIBE_PRINT_PROFILES_USER_PATH is still honored under both mechanisms.
    monkeypatch.setenv("VIBE_PRINT_PROFILES_USER_PATH", str(explicit_user))
    assert ps._resolve_user_file() == explicit_user
    exp_prof = get_profile("explicit_only", strict=True, ignore_user_profiles=True)
    assert exp_prof.free.radial == pytest.approx(0.42)
    assert exp_prof.process == "sla"


def test_track_profile_reads_propagates_default_and_avoids_double_recording():
    """track_profile_reads propagates default_profile to get_profile(None) without double-counting."""
    from vibe_cading.print_settings import track_profile_reads

    snap = ToleranceProfile(
        name="custom_snap",
        process="sls",
        free=FitGrade(0.21, 0.22, 0.0),
        slip=FitGrade(0.08, 0.20, 0.12),
        press=FitGrade(0.03, 0.20, 0.0),
    )

    with track_profile_reads(default_profile=snap) as reads:
        p1 = get_profile()
        p2 = resolve_profile(None)
        p3 = resolve_profile("petg")
        p4 = resolve_profile(snap)

    assert p1 == snap
    assert p2 == snap
    assert p3.name == "petg"
    assert p4 == snap
    # Exactly 4 calls -> 4 records (resolve_profile(None / "petg") did NOT double-record).
    assert len(reads) == 4
    assert [p.name for p in reads] == ["custom_snap", "custom_snap", "petg", "custom_snap"]

    # Outside context, override is cleanly reset.
    assert get_profile().name != "custom_snap"


# --------------------------------------------------------------------------
# Required `process` validation, inheritance, and vocabulary parity
# --------------------------------------------------------------------------

def test_process_types_parity_with_manufacturing_intent():
    """print_settings.PROCESS_TYPES must stay bit-identical to intent.PROCESS_TYPES."""
    from vibe_cading.design import intent as intent_mod

    assert print_settings_module.PROCESS_TYPES == intent_mod.PROCESS_TYPES
    assert print_settings_module.PROCESS_TYPES == frozenset(
        {"fdm", "sla", "sls", "cnc", "other"}
    )


def test_tolerance_profile_process_validation_and_required():
    """ToleranceProfile requires a valid process in PROCESS_TYPES."""
    for valid_proc in sorted(print_settings_module.PROCESS_TYPES):
        prof = ToleranceProfile(
            name=f"ok_{valid_proc}",
            process=valid_proc,  # type: ignore[arg-type]
            free=FitGrade(0.1),
            slip=FitGrade(0.05),
            press=FitGrade(0.02),
        )
        assert prof.process == valid_proc

    # Omitting required process raises TypeError.
    with pytest.raises(TypeError):
        ToleranceProfile(  # type: ignore[call-arg]
            name="missing_proc",
            free=FitGrade(0.1),
            slip=FitGrade(0.05),
            press=FitGrade(0.02),
        )

    # Invalid / non-str / None process raises ValueError.
    for bad_proc in ("laser", "", "FDM", None, 123, True):
        with pytest.raises(ValueError, match="Invalid profile process"):
            ToleranceProfile(
                name="bad_proc",
                process=bad_proc,  # type: ignore[arg-type]
                free=FitGrade(0.1),
                slip=FitGrade(0.05),
                press=FitGrade(0.02),
            )


def test_profile_from_nested_requires_and_validates_process():
    """_profile_from_nested rejects non-dict, missing process, and invalid process."""
    with pytest.raises(ValueError, match="must be a JSON object"):
        _profile_from_nested("comment_entry", "not a dict")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="missing required field 'process'"):
        _profile_from_nested(
            "custom_missing",
            {"free": {"radial": 0.15, "axial": 0.20}},
        )

    for bad_proc in ("laser", None, 42, ""):
        with pytest.raises(ValueError, match="invalid process"):
            _profile_from_nested(
                "custom_bad",
                {"process": bad_proc, "free": {"radial": 0.15, "axial": 0.20}},
            )


def test_deep_merge_inherits_process_for_shipped_override_but_rejects_custom_without_process(
    tmp_path, monkeypatch
):
    """Shipped overrides inherit 'process'; custom profiles without 'process' raise ValueError."""
    mod = _import_print_settings_against(tmp_path, monkeypatch)
    (tmp_path / "print_profiles.json").write_text(
        json.dumps(
            {
                "fdm_standard": {
                    "process": "fdm",
                    "free": {"radial": 0.15, "axial": 0.20, "slot": 0.00},
                    "slip": {"radial": 0.05, "axial": 0.20, "slot": 0.10},
                    "press": {"radial": 0.04, "axial": 0.20, "slot": 0.00},
                },
                "resin_precise": {
                    "process": "sla",
                    "free": {"radial": 0.05, "axial": 0.05},
                    "slip": {"radial": 0.03, "axial": 0.05},
                    "press": {"radial": 0.02, "axial": 0.05},
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "print_profiles_user.json").write_text(
        json.dumps(
            {
                # Single-leaf override of shipped key — inherits process="fdm"
                "fdm_standard": {"slip": {"radial": 0.11}},
                # Single-leaf override of shipped resin_precise — inherits process="sla"
                "resin_precise": {"free": {"radial": 0.06}},
                # Custom key with valid process loads cleanly
                "saturn4__abs_like": {
                    "process": "sla",
                    "free": {"radial": 0.04, "axial": 0.05},
                    "slip": {"radial": 0.02, "axial": 0.05},
                    "press": {"radial": 0.01, "axial": 0.05},
                },
                # Custom key omitting process must raise ValueError
                "custom_no_process": {
                    "free": {"radial": 0.15, "axial": 0.20},
                    "slip": {"radial": 0.05, "axial": 0.20},
                    "press": {"radial": 0.04, "axial": 0.20},
                },
            }
        ),
        encoding="utf-8",
    )

    fdm = mod.get_profile("fdm_standard", strict=True)
    assert fdm.process == "fdm"
    assert fdm.slip.radial == pytest.approx(0.11)
    assert fdm.slip.slot == pytest.approx(0.10)

    sla = mod.get_profile("resin_precise", strict=True)
    assert sla.process == "sla"
    assert sla.free.radial == pytest.approx(0.06)

    custom_sla = mod.get_profile("saturn4__abs_like", strict=True)
    assert custom_sla.process == "sla"

    with pytest.raises(ValueError, match="custom_no_process.*missing required field 'process'"):
        mod.get_profile("custom_no_process", strict=True)


def test_shipped_print_profiles_json_and_example_load_cleanly():
    """Tracked print_profiles.json and print_profiles.json.example carry valid required process."""
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[1]
    shipped = json.loads(
        (repo_root / "vibe_cading" / "print_profiles.json").read_text(encoding="utf-8")
    )
    assert shipped["fdm_standard"]["process"] == "fdm"
    assert shipped["resin_precise"]["process"] == "sla"
    assert shipped["cnc"]["process"] == "cnc"
    assert shipped["petg"]["process"] == "fdm"
    assert shipped["pla"]["process"] == "fdm"
    assert shipped["tpu_95a"]["process"] == "fdm"
    assert shipped["tpu_72d"]["process"] == "fdm"
    assert shipped["abs_asa"]["process"] == "fdm"
    for name, data in shipped.items():
        prof = _profile_from_nested(name, data)
        assert prof.process == data["process"]

    example = json.loads(
        (repo_root / "print_profiles.json.example").read_text(encoding="utf-8")
    )
    assert example["bambu_p1s__pla_overture"]["process"] == "fdm"
    assert example["saturn3_ultra__abs_like_resin"]["process"] == "sla"
    for name, data in example.items():
        if name.startswith("_"):
            continue
        prof = _profile_from_nested(name, data)
        assert prof.process == data["process"]
