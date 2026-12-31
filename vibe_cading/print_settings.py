# SPDX-License-Identifier: Apache-2.0

"""Manufacturing tolerance profiles for printed / machined parts.

The public surface is the two dataclasses ``FitGrade`` and
``ToleranceProfile``, the canonical process vocabulary (``PROCESS_TYPES`` /
``ProcessType``), plus the ``get_profile()`` / ``resolve_profile()`` /
``load_profile_file()`` resolvers.  A profile carries a required manufacturing
``process`` (one of ``"fdm"``, ``"sla"``, ``"sls"``, ``"cnc"``, ``"other"``)
and three fit grades — ``free``, ``slip``, ``press`` — each of which is a
``FitGrade(radial, axial, slot)`` triple.

* ``radial`` is the half-extra material added (or removed, when
  negative) on diameter — i.e. add ``radial`` mm to a hole radius for a
  through-hole clearance, or subtract ``radial`` mm for a press-fit
  shaft.  Applies to all features.
* ``axial`` is the extra material added along the cut axis (typical Z
  direction) — i.e. extend a counterbore floor by ``axial`` mm so the
  fastener head clears its recess.
* ``slot`` is an *additional* half-extra-material applied **only** to
  narrow-slot widths, on top of ``radial`` — a narrow ``+`` cross slot
  prints tighter on FDM than the round envelope, so it needs its own
  allowance.  Defaults to ``0.0``; read only by narrow-slot consumers
  such as ``TechnicAxleHole``.

The split is FDM-aware: print-direction asymmetry means radial and
axial tolerances can diverge — large axial clearance for layer-line
sag, small radial clearance for tight fits.  Resin / CNC profiles
typically use small or zero axial values.

Required ``process`` field
--------------------------

Every profile entry must specify a valid ``process`` in :data:`PROCESS_TYPES`
(``"fdm"``, ``"sla"``, ``"sls"``, ``"cnc"``, or ``"other"``) — in
``print_profiles.json``, ``print_profiles_user.json``, and ``@profile.json``
snapshots.  Single-leaf overrides of a **shipped** profile key in
``print_profiles_user.json`` automatically inherit ``"process"`` from the
shipped default via recursive deep-merge; custom user-defined profile keys
without a shipped parent must declare ``"process"`` explicitly (omitting it
raises ``ValueError``).

Resolution order at runtime
---------------------------

1. ``print_profiles.json``   — repository defaults (tracked).
2. ``print_profiles_user.json`` — user-local overrides (gitignored;
   resolved via ``VIBE_PRINT_PROFILES_USER_PATH``, ``VIBE_USER_CONFIG_DIR``
   (short-circuits for test/CI isolation), cwd/repo-root/primary-checkout
   ``local/print_profiles_user.json`` or legacy ``print_profiles_user.json``,
   and finally ``${XDG_CONFIG_HOME:-~/.config}/vibe-cading/`` for wheel-only
   installs outside a checkout; recursively field-level deep-merged onto
   the defaults — see *Field-level deep-merge* below).
3. ``PRINT_PROFILE`` env var picks which named profile resolves
   when ``get_profile()`` is called without an explicit name.
4. Hardcoded fallback inside :func:`get_profile` if both JSON files are
   missing or fail to parse.

User key convention
-------------------

User-defined profile keys are recommended (not enforced) to follow the
``<machine>__<material>[__<brand>]`` lexical convention, using
``__`` (double underscore) as the separator — shell-glob-safe and
collision-free against hyphenated machine names.  Examples::

    "bambu_p1s__pla_overture": { "process": "fdm", ... }
    "ender3__petg_polymaker":  { "process": "fdm", ... }
    "prusa_mk4__pla":          { "process": "fdm", ... }

The convention is purely documentary — the loader treats every
top-level key as an opaque profile name and does not decompose it.
The shipped fallback keys (``fdm_standard``, ``resin_precise``,
``cnc``, ``petg``, ``pla``, ``tpu_95a``, ``tpu_72d``, ``abs_asa``)
remain the process and material-class starting-point categories (never
using ``__``) and are exempt from the per-machine user convention.

Field-level deep-merge
----------------------

User overrides merge recursively onto the shipped defaults, leaf-wins.
This means a user can override exactly one numeric field on a shipped
profile without restating ``process`` or the rest of a fit grade::

    # print_profiles.json (shipped)
    {"fdm_standard": {"process": "fdm", "slip": {"radial": 0.05, "axial": 0.20, "slot": 0.10}}}

    # print_profiles_user.json (user override — calibrate one knob)
    {"fdm_standard": {"slip": {"radial": 0.11}}}

    # Resolved ToleranceProfile:
    #   process     = "fdm" ← inherited from shipped
    #   slip.radial = 0.11  ← user override
    #   slip.axial  = 0.20  ← inherited from shipped
    #   slip.slot   = 0.10  ← inherited from shipped

A ``null`` (JSON null / Python ``None``) at any leaf override raises
``ValueError`` — silent "reset to default" via ``null`` is too easy a
foot-gun, and ``null`` is not a tolerance-domain-valid value.  A
type-mismatch (e.g. user puts a primitive where the shipped profile
has a dict) likewise raises ``ValueError`` with the JSON-pointer-style
key path, preventing silent shape coercion downstream.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import math
import os
import sys
import warnings
from collections.abc import Iterator
from pathlib import Path
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from vibe_cading._env import load_env_file
from vibe_cading._user_config import (
    primary_checkout_root,
    xdg_user_config_dir,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    # ``importlib.resources.files()`` returns a ``Traversable`` (not a
    # ``pathlib.Path``); both expose ``.open()`` / ``.is_file()`` / ``.name``,
    # so the loader treats them uniformly.  Imported under TYPE_CHECKING to
    # avoid a runtime dependency on the resource-abc module location, which
    # moved between Python 3.10 and 3.11.
    from importlib.abc import Traversable

# Seed environment from REPO_ROOT/.env if present (shared parser; see vibe_cading._env).
load_env_file()

PROCESS_TYPES: frozenset[str] = frozenset({"fdm", "sla", "sls", "cnc", "other"})
ProcessType = Literal["fdm", "sla", "sls", "cnc", "other"]


# --------------------------------------------------------------------------
# Warning emitter (once-per-process)
# --------------------------------------------------------------------------

_emitted_warnings: set[str] = set()


def _emit_once(
    key: str,
    message: str,
    *,
    category: type[Warning] = UserWarning,
    prefix: str = "WARNING",
    stacklevel: int = 3,
) -> None:
    """Emit a warning of ``category`` exactly once per process per ``key``."""
    if key in _emitted_warnings:
        return
    _emitted_warnings.add(key)
    print(f"{prefix}: {message}", file=sys.stderr)
    warnings.warn(message, category, stacklevel=stacklevel)


# --------------------------------------------------------------------------
# Env-var resolution
# --------------------------------------------------------------------------

def get_default_profile_name() -> str:
    """Return the globally configured print-profile name.

    Resolution chain (first match wins):

    1. ``PRINT_PROFILE`` — canonical env var.
    2. ``"fdm_standard"`` — hardcoded generic FDM baseline
       (PLA-grade default).
    """
    name = (os.getenv("PRINT_PROFILE") or "").strip()
    if name:
        return name

    # No env var set — hardcoded coarse default.
    return "fdm_standard"


@dataclass
class FitGrade:
    """The three orthogonal manufacturing allowances for a single fit grade.

    All three are independent — a feature applies whichever ones its
    geometry calls for:

    * ``radial`` — half-extra-material on diameter (mm), applied to **all**
      features; positive widens a hole, negative shrinks a peg.
    * ``axial`` — the along-axis allowance (mm); positive deepens a
      counterbore floor or pocket.
    * ``slot`` — an *additional* half-extra-material (mm) applied **only**
      to narrow-slot widths, **on top of** ``radial``.  It exists because a
      narrow ``+`` cross slot prints tighter on FDM than the round envelope
      of the same nominal — the two need physically distinct clearances.
      Defaults to ``0.0`` (no narrow-slot widening); only narrow-slot
      consumers such as :class:`TechnicAxleHole` read it.
    """
    radial: float
    axial: float = 0.0
    slot: float = 0.0   # extra half-width for narrow-slot FDM tightening


@dataclass
class ToleranceProfile:
    """A named bundle of manufacturing process and three fit grades, one per fit kind.

    The five mandatory fields (``name``, ``process``, ``free``, ``slip``,
    ``press``) cover every call site in the library: cutters pick whichever
    grade their fit demands (``ClearanceHole`` consumes ``profile.free``;
    ``Bearing.outer_pocket`` consumes ``profile.press``;
    ``Bearing.shaft_cutter`` consumes ``profile.slip``; etc.), while
    ``process`` explicitly declares the manufacturing process
    (``"fdm"``, ``"sla"``, ``"sls"``, ``"cnc"``, or ``"other"``).
    """
    name: str
    process: ProcessType
    free: FitGrade
    slip: FitGrade
    press: FitGrade

    def __post_init__(self) -> None:
        if not isinstance(self.process, str) or self.process not in PROCESS_TYPES:
            raise ValueError(
                f"Invalid profile process {self.process!r}; "
                f"expected one of {sorted(PROCESS_TYPES)}"
            )


def _fitgrade_from_dict(
    data: dict,
    *,
    default_radial: float,
    default_axial: float = 0.0,
    default_slot: float = 0.0,
) -> FitGrade:
    """Build a ``FitGrade`` from a dict, falling back to defaults per field."""
    if not isinstance(data, dict):
        return FitGrade(radial=default_radial, axial=default_axial, slot=default_slot)
    return FitGrade(
        radial=float(data.get("radial", default_radial)),
        axial=float(data.get("axial", default_axial)),
        slot=float(data.get("slot", default_slot)),
    )


def _profile_from_nested(name: str, data: dict) -> ToleranceProfile:
    """Build a ``ToleranceProfile`` from a nested-schema dict."""
    if not isinstance(data, dict):
        raise ValueError(
            f"Profile {name!r} must be a JSON object, got {type(data).__name__}"
        )
    if "process" not in data:
        raise ValueError(
            f"Profile {name!r} is missing required field 'process'; "
            f"expected one of {sorted(PROCESS_TYPES)}"
        )
    raw_process = data["process"]
    if not isinstance(raw_process, str) or raw_process not in PROCESS_TYPES:
        raise ValueError(
            f"Profile {name!r} has invalid process {raw_process!r}; "
            f"expected one of {sorted(PROCESS_TYPES)}"
        )
    return ToleranceProfile(
        name=name,
        process=raw_process,  # type: ignore[arg-type]
        free=_fitgrade_from_dict(
            data.get("free", {}), default_radial=0.15, default_axial=0.20, default_slot=0.0,
        ),
        slip=_fitgrade_from_dict(
            data.get("slip", {}), default_radial=0.05, default_axial=0.0, default_slot=0.0,
        ),
        press=_fitgrade_from_dict(
            data.get("press", {}), default_radial=0.04, default_axial=0.0, default_slot=0.0,
        ),
    )


# --------------------------------------------------------------------------
# Field-level deep merge (recursive, leaf-wins)
# --------------------------------------------------------------------------

def _validate_no_null_leaves(d: dict, _path: tuple[str, ...]) -> None:
    """Recursively assert that no leaf in ``d`` is ``None``.

    Used by :func:`_deep_merge_profiles` Pass 2 (branch (b) — override-only
    sub-trees) to extend branch (f)'s null-rejection rule into nested
    override-only dicts.  Without this walk, a user override that introduces
    a brand-new top-level profile key whose nested leaf is ``None`` (e.g.
    ``{"new_profile": {"slip": {"radial": null}}}``) would bypass the
    top-level None check — Pass 2's existing guard only fires on the
    immediate override value, not on nested children.

    Raises ``ValueError`` using the same JSON-pointer-style key-path
    message format as branch (f) in :func:`_deep_merge_profiles`.
    """
    for k, v in d.items():
        path_k = _path + (k,)
        if v is None:
            raise ValueError(
                f"null tolerance at {'/'.join(path_k)} is not a valid override"
            )
        if isinstance(v, dict):
            _validate_no_null_leaves(v, path_k)


def _deep_merge_profiles(
    base: dict, override: dict, *, _path: tuple[str, ...] = ()
) -> dict:
    """Recursive leaf-wins merge of ``override`` onto ``base``.

    Invariants:
      - Both inputs are dicts; output is a NEW dict (base and override
        unmodified).
      - At each key, the recursion rule is:
          (a) key absent from override → ``base[k]`` copied through unchanged
          (b) key absent from base → ``override[k]`` copied through verbatim;
              if ``override[k]`` is a dict, its nested leaves are
              recursively validated against branch (f) (no ``None`` leaves
              anywhere in the override-only sub-tree) via
              :func:`_validate_no_null_leaves`
          (c) both present, both dict → recurse with ``_path + (k,)``
          (d) both present, both NON-dict → ``override[k]`` wins (leaf override)
          (e) both present, MIXED → ``ValueError`` naming the key path
              (this rules out the silent shape-coercion failure mode the
              domain-integrity gate guards against)
          (f) override leaf is ``None`` → ``ValueError`` naming the key path
              (silent "reset to default via null" is too easy a foot-gun;
              ``null`` is not a tolerance-domain-valid value)
      - Sequences (lists, tuples) are treated as LEAVES — override wins
        wholesale.  (No element-wise merge; tolerance JSON never carries
        lists, but defining the rule explicitly prevents future surprise.)
      - Unrecognized leaf keys silently pass through; ``_fitgrade_from_dict``
        reads only known field names (``radial``, ``axial``, ``slot``) so
        a typo'd override (``radail``) is loaded into the merged dict but
        never read by any consumer.  See design brief §1 for the trade-off
        rationale and Test T5 for the failure-mode-visibility check.
    """
    # unrecognized keys silently accepted; see design brief §1
    out: dict = {}

    # Pass 1: every key from base.
    for k, base_v in base.items():
        path_k = _path + (k,)
        if k not in override:
            # branch (a) — key absent from override
            out[k] = base_v
            continue

        override_v = override[k]

        # branch (f) — null leaf is a hard error regardless of base type
        if override_v is None:
            raise ValueError(
                f"null tolerance at {'/'.join(path_k)} is not a valid override"
            )

        base_is_dict = isinstance(base_v, dict)
        override_is_dict = isinstance(override_v, dict)

        if base_is_dict and override_is_dict:
            # branch (c) — recurse
            out[k] = _deep_merge_profiles(base_v, override_v, _path=path_k)
        elif not base_is_dict and not override_is_dict:
            # branch (d) — both leaves; override wins
            out[k] = override_v
        else:
            # branch (e) — type mismatch
            raise ValueError(
                f"type mismatch at {'/'.join(path_k)}: "
                f"base is {type(base_v).__name__}, override is {type(override_v).__name__}"
            )

    # Pass 2: keys only in override (branch (b)).
    for k, override_v in override.items():
        if k in base:
            continue
        path_k = _path + (k,)
        # branch (f) also applies to override-only leaves at the top of any
        # nested level; a user override that introduces a NEW leaf with
        # explicit null is still incoherent and should be rejected.
        if override_v is None:
            raise ValueError(
                f"null tolerance at {'/'.join(path_k)} is not a valid override"
            )
        # branch (f) extension: if the override-only value is itself a dict,
        # recursively reject any None leaf nested inside it.  Without this
        # walk, a brand-new top-level profile key with a nested null leaf
        # (e.g. {"new_profile": {"slip": {"radial": null}}}) would slip past
        # the top-level None check above — Pass 2 does NOT recurse into
        # override-only dict values for merging, so the validation must be
        # an explicit standalone walk.
        if isinstance(override_v, dict):
            _validate_no_null_leaves(override_v, path_k)
        out[k] = override_v

    return out


# --------------------------------------------------------------------------
# JSON loading
# --------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).parent.parent


def _resolve_shipped_file() -> Path | Traversable | None:
    """Resolve the shipped-defaults file path, or ``None`` if absent."""
    try:
        from importlib.resources import files
        resource = files("vibe_cading").joinpath("print_profiles.json")
        if resource.is_file():
            return resource
    except Exception:
        # Any failure resolving the packaged resource (package not importable,
        # importlib edge case) is non-fatal — fall through to the REPO_ROOT path.
        pass
    path = _REPO_ROOT / "vibe_cading" / "print_profiles.json"
    return path if path.exists() else None


def _xdg_user_profiles_path() -> Path | None:
    """Return the XDG user-config path for ``print_profiles_user.json``."""
    xdg_dir = xdg_user_config_dir()
    return xdg_dir / "print_profiles_user.json" if xdg_dir is not None else None


def _resolve_user_file() -> Path | Traversable | None:
    """Resolve the user-override file path, or ``None`` if absent.

    Precedence:
    1. Explicit ``VIBE_PRINT_PROFILES_USER_PATH`` (if set and exists).
    2. Explicit ``VIBE_USER_CONFIG_DIR`` — checks **only**
       ``<dir>/print_profiles_user.json`` and returns ``None`` if absent
       (short-circuits fallthrough for airtight test/CI isolation).
    3. CWD overrides: ``local/print_profiles_user.json``, then legacy
       ``print_profiles_user.json``.
    4. Active checkout root: ``_REPO_ROOT/local/print_profiles_user.json``,
       then legacy ``_REPO_ROOT/print_profiles_user.json``.
    5. Primary checkout root (when running inside a linked git worktree):
       ``<primary>/local/print_profiles_user.json``, then legacy
       ``<primary>/print_profiles_user.json``.
    6. XDG fallback: ``${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json``.
    """
    # 1. Explicit file override
    env_path = os.getenv("VIBE_PRINT_PROFILES_USER_PATH")
    if env_path:
        p = Path(env_path)
        if p.exists():
            return p
    # Sandbox isolation guard: skip ambient local/cwd/repo/XDG user profiles
    # while still honoring an explicitly mounted VIBE_PRINT_PROFILES_USER_PATH.
    if os.getenv("VIBE_IGNORE_USER_PROFILES") == "1":
        return None
    # 2. Airtight directory override (no fallthrough when set)
    env_dir = os.getenv("VIBE_USER_CONFIG_DIR")
    if env_dir:
        p = Path(env_dir) / "print_profiles_user.json"
        return p if p.exists() else None
    # 3. Current working directory
    for rel in (Path("local") / "print_profiles_user.json", Path("print_profiles_user.json")):
        cwd_path = Path.cwd() / rel
        if cwd_path.exists():
            return cwd_path
    # 4. Active checkout root
    for rel in (Path("local") / "print_profiles_user.json", Path("print_profiles_user.json")):
        repo_path = _REPO_ROOT / rel
        if repo_path.exists():
            return repo_path
    # 5. Primary checkout root (shared across linked git worktrees)
    primary = primary_checkout_root(_REPO_ROOT)
    if primary != _REPO_ROOT:
        for rel in (Path("local") / "print_profiles_user.json", Path("print_profiles_user.json")):
            primary_path = primary / rel
            if primary_path.exists():
                return primary_path
    # 6. XDG fallback (wheel-only installs outside a checkout)
    xdg_path = _xdg_user_profiles_path()
    return xdg_path if xdg_path is not None and xdg_path.exists() else None


def _load_json_profiles(ignore_user_profiles: bool = False) -> dict:
    """Load profiles from the shipped + user JSON files.

    Returns a dict keyed by profile name; each value is a nested-schema
    dict (``{"process": "...", "free": {...}, "slip": {...}, "press": {...}}``).
    User overrides are merged onto the shipped defaults via
    :func:`_deep_merge_profiles` (field-level recursive leaf-wins) — a user
    override of a single leaf on a shipped profile inherits ``"process"`` and
    its sibling grade fields from the shipped entry.

    When *ignore_user_profiles* is ``True``, skips ambient ``local/``, cwd,
    repo-root, and XDG user-profile files while still honoring an explicitly
    set ``VIBE_PRINT_PROFILES_USER_PATH``.
    """
    shipped_data: dict = {}
    user_data: dict = {}

    # 1. Load shipped defaults.
    shipped_file = _resolve_shipped_file()
    if shipped_file is not None:
        try:
            with shipped_file.open("r") as f:
                shipped_raw = json.load(f)
            if isinstance(shipped_raw, dict):
                shipped_data = shipped_raw
        except Exception as e:
            print(f"Warning: Could not parse {shipped_file.name} - {e}")

    # 2. Load user overrides (keep _resolve_user_file() 0-arg for test monkeypatches).
    if ignore_user_profiles:
        env_path = os.getenv("VIBE_PRINT_PROFILES_USER_PATH")
        user_file: Path | Traversable | None = None
        if env_path:
            p = Path(env_path)
            if p.exists():
                user_file = p
    else:
        user_file = _resolve_user_file()
    if user_file is not None:
        try:
            with user_file.open("r") as f:
                user_raw = json.load(f)
            if isinstance(user_raw, dict):
                user_data = user_raw
        except Exception as e:
            print(f"Warning: Could not parse {user_file.name} - {e}")

    # 3. Field-level deep merge — user overrides win at every leaf.
    return _deep_merge_profiles(shipped_data, user_data)


# --------------------------------------------------------------------------
# Hardcoded safety fallback (used only when both JSON files are unreadable)
# --------------------------------------------------------------------------

_FALLBACK_PROFILES: dict[str, dict] = {
    "fdm_standard": {
        "process": "fdm",
        "free":  {"radial": 0.15, "axial": 0.20},
        # ``slip.slot`` mirrors the shipped print_profiles.json — the
        # conservative narrow-slot floor for FDM cross axle holes.
        "slip":  {"radial": 0.05, "axial": 0.20, "slot": 0.10},
        "press": {"radial": 0.04, "axial": 0.20},
    },
    "resin_precise": {
        "process": "sla",
        "free":  {"radial": 0.05, "axial": 0.05},
        "slip":  {"radial": 0.03, "axial": 0.05},
        "press": {"radial": 0.02, "axial": 0.05},
    },
    "cnc": {
        "process": "cnc",
        "free":  {"radial": 0.02, "axial": 0.0},
        "slip":  {"radial": 0.01, "axial": 0.0},
        "press": {"radial": 0.0,  "axial": 0.0},
    },
    "petg": {
        # Looser than fdm_standard: PETG strings/oozes more than PLA on the
        # same nozzle/temp, so free/slip fits under-tolerance more readily
        # if given PLA-grade clearances. Press fits get a smaller radial
        # bump than free/slip since PETG's own flexibility already
        # tolerates a snugger fit without cracking (unlike brittle PLA).
        "process": "fdm",
        "free":  {"radial": 0.20, "axial": 0.25},
        "slip":  {"radial": 0.15, "axial": 0.25, "slot": 0.15},
        "press": {"radial": 0.06, "axial": 0.25},
    },
    "pla": {
        # Explicit PLA material-class starting point matching fdm_standard
        # (rigid, low-ooze baseline; calibrate per machine in
        # local/print_profiles_user.json).
        "process": "fdm",
        "free":  {"radial": 0.15, "axial": 0.20},
        "slip":  {"radial": 0.05, "axial": 0.20, "slot": 0.10},
        "press": {"radial": 0.04, "axial": 0.20},
    },
    "tpu_95a": {
        # Elastomeric flexible TPU (85A–95A, MAT5): ooze and elastic drag
        # close small bores and pockets, requiring generous free/slip and
        # axial margins, while press.radial=0.00 relies on elastomer
        # compliance rather than rigid hole widening.
        "process": "fdm",
        "free":  {"radial": 0.25, "axial": 0.30},
        "slip":  {"radial": 0.18, "axial": 0.30, "slot": 0.15},
        "press": {"radial": 0.00, "axial": 0.30},
    },
    "tpu_72d": {
        # Semi-rigid TPU (~72D, MAT5): seeded from a single-machine 72D
        # calibration on slip/press/axial, with free.radial=0.18 preserving
        # strict free >= slip >= press monotonicity across same-nominal
        # library consumers (TechnicPinHole, Bearing, PrintInPlaceHinge).
        "process": "fdm",
        "free":  {"radial": 0.18, "axial": 0.20},
        "slip":  {"radial": 0.125, "axial": 0.20, "slot": 0.075},
        "press": {"radial": 0.04, "axial": 0.20},
    },
    "abs_asa": {
        # Enclosed ABS / ASA starting point for small-to-medium bores:
        # slightly looser than PLA for reduced chamber cooling and local
        # bore shrink; bulk large-span shrinkage belongs in slicer XY
        # scaling rather than profile radial inflation.
        "process": "fdm",
        "free":  {"radial": 0.20, "axial": 0.25},
        "slip":  {"radial": 0.10, "axial": 0.25, "slot": 0.12},
        "press": {"radial": 0.05, "axial": 0.25},
    },
}


def _fallback_profile(name: str) -> ToleranceProfile:
    """Resolve a coarse-default fallback ``ToleranceProfile`` by name.

    Looks up ``name`` in :data:`_FALLBACK_PROFILES`; if unknown, returns
    the ``fdm_standard`` defaults (generic FDM baseline).  Substring-based
    heuristic classification (e.g. "anything containing 'resin' resolves
    to resin_precise") was dropped per Q2 — the new ``<machine>__<material>``
    user-key convention makes substring matching accidental.  Callers
    that hit the unknown path should rely on the warning emitted by
    :func:`get_profile`.
    """
    data = _FALLBACK_PROFILES.get(name, _FALLBACK_PROFILES["fdm_standard"])
    return _profile_from_nested(name, data)


# --------------------------------------------------------------------------
# Context-local profile read tracking & default override (class-free)
# --------------------------------------------------------------------------

_PROFILE_READ_LOG: contextvars.ContextVar[list[ToleranceProfile] | None] = (
    contextvars.ContextVar("_vibe_profile_read_log", default=None)
)
_DEFAULT_PROFILE_OVERRIDE: contextvars.ContextVar[ToleranceProfile | None] = (
    contextvars.ContextVar("_vibe_default_profile_override", default=None)
)


def _record_profile_read(profile: ToleranceProfile) -> ToleranceProfile:
    log = _PROFILE_READ_LOG.get()
    if log is not None:
        log.append(profile)
    return profile


@contextlib.contextmanager
def track_profile_reads(
    default_profile: ToleranceProfile | None = None,
) -> Iterator[list[ToleranceProfile]]:
    """Observe all :class:`ToleranceProfile` reads within a build scope.

    Yields a list populated in call order whenever :func:`get_profile` or
    :func:`resolve_profile` returns a profile (without double-recording when
    ``resolve_profile`` delegates to ``get_profile``).

    When *default_profile* is provided, ``get_profile(None)`` /
    ``resolve_profile(None)`` inside the context return *default_profile*,
    allowing named profiles and ``@/path/profile.json`` snapshots to propagate
    into legacy models that lack a ``profile`` constructor parameter.
    """
    reads: list[ToleranceProfile] = []
    log_token = _PROFILE_READ_LOG.set(reads)
    override_token = _DEFAULT_PROFILE_OVERRIDE.set(default_profile)
    try:
        yield reads
    finally:
        _DEFAULT_PROFILE_OVERRIDE.reset(override_token)
        _PROFILE_READ_LOG.reset(log_token)


def _parse_strict_grade(grade_name: str, raw: object) -> FitGrade:
    if not isinstance(raw, dict):
        raise ValueError(f"Profile grade {grade_name!r} must be a JSON object")
    allowed_keys = {"radial", "axial", "slot"}
    extra = set(raw.keys()) - allowed_keys
    if extra:
        raise ValueError(
            f"Profile grade {grade_name!r} contains unexpected key(s): {sorted(extra)}"
        )
    for req in ("radial", "axial"):
        if req not in raw:
            raise ValueError(f"Profile grade {grade_name!r} missing required key {req!r}")

    def _num(field_name: str, val: object) -> float:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(
                f"Profile grade {grade_name!r}.{field_name} must be a finite number, "
                f"got {type(val).__name__}"
            )
        fval = float(val)
        if not math.isfinite(fval):
            raise ValueError(
                f"Profile grade {grade_name!r}.{field_name} must be finite, got {val!r}"
            )
        return fval

    radial = _num("radial", raw["radial"])
    axial = _num("axial", raw["axial"])
    slot = _num("slot", raw["slot"]) if "slot" in raw else 0.0
    return FitGrade(radial=radial, axial=axial, slot=slot)


def load_profile_file(path: Path | str) -> ToleranceProfile:
    """Strictly parse a single resolved :class:`ToleranceProfile` JSON snapshot.

    Supports two explicit layouts for immutable replay (``--profile @file.json``):
    1. Unwrapped single-profile object:
       ``{"name": "...", "process": "...", "free": {...}, "slip": {...}, "press": {...}}``
    2. Single-key profile mapping:
       ``{"<name>": {"process": "...", "free": {...}, "slip": {...}, "press": {...}}}``

    ``process`` must be a valid string in :data:`PROCESS_TYPES`, and every grade
    must provide finite non-bool ``radial`` and ``axial`` values (optional
    ``slot`` defaults to ``0.0``). Raises :class:`ValueError` on missing or
    unreadable files, missing/invalid ``process``, extra keys, multi-key
    mappings, or invalid grade values.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise ValueError(f"Profile snapshot file not found: {file_path}")
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Failed to read profile snapshot {file_path}: {exc}") from exc

    if not isinstance(raw, dict) or not raw:
        raise ValueError("Profile snapshot JSON must be a non-empty object")

    grade_keys = {"free", "slip", "press"}
    required_entry_keys = {"process"} | grade_keys
    required_unwrapped_keys = {"name", "process"} | grade_keys
    if "name" in raw and grade_keys.issubset(raw.keys()):
        extra = set(raw.keys()) - required_unwrapped_keys
        if extra:
            raise ValueError(
                f"Profile snapshot contains unexpected top-level key(s): {sorted(extra)}"
            )
        if "process" not in raw:
            raise ValueError(
                "Profile snapshot missing required key 'process'; "
                f"expected one of {sorted(PROCESS_TYPES)}"
            )
        name = raw["name"]
        grades_obj: object = raw
    elif len(raw) == 1:
        name, grades_obj = next(iter(raw.items()))
        if not isinstance(grades_obj, dict):
            raise ValueError(
                f"Profile snapshot entry {name!r} must be a JSON object"
            )
        extra = set(grades_obj.keys()) - required_entry_keys
        if extra:
            raise ValueError(
                f"Profile snapshot {name!r} contains unexpected key(s): {sorted(extra)}"
            )
        if "process" not in grades_obj:
            raise ValueError(
                f"Profile snapshot {name!r} missing required key 'process'; "
                f"expected one of {sorted(PROCESS_TYPES)}"
            )
        missing = grade_keys - set(grades_obj.keys())
        if missing:
            raise ValueError(
                f"Profile snapshot {name!r} missing required grade(s): {sorted(missing)}"
            )
    else:
        raise ValueError(
            "Profile snapshot must be either an unwrapped single-profile object "
            "with {'name', 'process', 'free', 'slip', 'press'} or a single-key "
            "mapping {'<name>': {...}}"
        )

    if not isinstance(name, str) or not name.strip():
        raise ValueError("Profile snapshot name must be a non-empty string")

    assert isinstance(grades_obj, dict)
    raw_process = grades_obj["process"]
    if not isinstance(raw_process, str) or raw_process not in PROCESS_TYPES:
        raise ValueError(
            f"Profile snapshot {name!r} has invalid process {raw_process!r}; "
            f"expected one of {sorted(PROCESS_TYPES)}"
        )

    return ToleranceProfile(
        name=name,
        process=raw_process,  # type: ignore[arg-type]
        free=_parse_strict_grade("free", grades_obj["free"]),
        slip=_parse_strict_grade("slip", grades_obj["slip"]),
        press=_parse_strict_grade("press", grades_obj["press"]),
    )


def get_profile(
    name: str | None = None,
    *,
    strict: bool = False,
    ignore_user_profiles: bool = False,
) -> ToleranceProfile:
    """Load a specific manufacturing tolerance profile.

    Resolution: the JSON files first, then hardcoded fallback.  When
    ``strict=True``, an empty string ``""`` or unknown profile name raises
    :class:`ValueError` instead of falling back to ``fdm_standard``.  When
    ``ignore_user_profiles=True``, ambient user profile files (``local/``,
    cwd, repo root, XDG) are skipped while an explicit
    ``VIBE_PRINT_PROFILES_USER_PATH`` is still honored.
    """
    if strict and name == "":
        raise ValueError("Empty print profile name is not allowed in strict mode")

    if name is None:
        override = _DEFAULT_PROFILE_OVERRIDE.get()
        if override is not None:
            return _record_profile_read(override)

    name = name or get_default_profile_name()
    profiles = _load_json_profiles(ignore_user_profiles=ignore_user_profiles)

    if name in profiles:
        return _record_profile_read(_profile_from_nested(name, profiles[name]))

    if name in _FALLBACK_PROFILES:
        # Hardcoded safety fallback if JSON is entirely broken but the
        # name is one of the known coarse defaults.
        return _record_profile_read(_fallback_profile(name))

    if strict:
        known = sorted(set(profiles.keys()) | set(_FALLBACK_PROFILES.keys()))
        raise ValueError(
            f"Unknown print profile {name!r}; known profiles: {', '.join(known)}"
        )

    # Unknown name — emit a warning and resolve to fdm_standard.  The
    # returned profile is labelled "fdm_standard", NOT the unknown name,
    # so a calibration mistake (typo in PRINT_PROFILE, missing
    # profile entry, etc.) does not silently mask itself.  Routed through
    # ``_emit_once`` so a build loop that repeatedly resolves the same
    # unknown name (e.g. once per model class) does not spam stderr —
    # one warning per (process, unknown-name) is sufficient signal.
    shipped_names = ", ".join(_FALLBACK_PROFILES.keys())
    _emit_once(
        f"unknown_profile_{name}",
        f"unknown print profile '{name}'; falling back to 'fdm_standard'. "
        f"Add a '{name}' entry to local/print_profiles_user.json or pick a shipped "
        f"profile name ({shipped_names}).",
        category=UserWarning,
        prefix="WARNING",
        stacklevel=2,  # attribute to ``get_profile`` — the public surface
    )
    return _record_profile_read(_fallback_profile("fdm_standard"))


ProfileSpec = ToleranceProfile | str | None


def resolve_profile(
    profile: ProfileSpec = None,
    *,
    strict: bool = False,
    ignore_user_profiles: bool = False,
) -> ToleranceProfile:
    """Resolve ``None``, a profile name ``str``, or a :class:`ToleranceProfile`.

    Raises ``TypeError`` for any other value so mis-typed callers fail loudly.
    """
    if isinstance(profile, ToleranceProfile):
        return _record_profile_read(profile)
    if profile is None or isinstance(profile, str):
        return get_profile(
            profile,
            strict=strict,
            ignore_user_profiles=ignore_user_profiles,
        )
    raise TypeError(
        f"Expected ToleranceProfile, str, or None; got {type(profile).__name__}"
    )
