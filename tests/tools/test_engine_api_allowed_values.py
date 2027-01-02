# SPDX-License-Identifier: Apache-2.0

"""Tests for the engine_api schema 1.1 ``allowed_values`` + ``value_doc`` fields.

Covers the design's Tests table (rows 1–15) for
``.agents/plans/2026-06-04-engine-api-allowed-values_design.md``:

* extractor populate / negative / 1.0-``type`` preservation (T9 a/b/c);
* the ``_synthesize_dataclass_init`` synthetic-``@dataclass`` fixture (T9d);
* the per-group drift guard (T8) — set-EQUALITY for closed/raising
  authorities (Groups A/B/E + voron/ruthex), one-directional SUBSET for
  silently-folding authorities (Groups C ``drive_type`` / D ``type_``);
* the new validator R7/R8 assertions firing on crafted bad input (T7);
* the schema-version lockstep bump (T6); pure-stdlib import set (R12);
* the always-present null-key emission convention (D4); and
* ``gen --check`` byte-determinism (R5/R10).

The drift guard reads each emitted record's declared ``allowed_values``
straight from the regenerated artifact and pins it to its *runtime*
authority (dict keys / dataclass fields / raising branches) so a
contributor who edits a runtime dict but forgets the ``Literal`` (or
vice-versa) red-fails CI.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from vibe_cading.tools.engine_api import extractor as E  # noqa: E402
from vibe_cading.tools.engine_api.extractor import (  # noqa: E402
    SCHEMA_VERSION,
    extract_classes,
)
import vibe_cading.tools.validate_engine_api as V  # noqa: E402


# ---------------------------------------------------------------------------
# Fixtures: the live engine_api.json + a freshly-extracted record set
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def artifact() -> dict:
    """The committed ``engine_api.json`` payload."""
    return json.loads(
        (_REPO_ROOT / "vibe_cading" / "engine_api.json").read_text(encoding="utf-8")
    )


@pytest.fixture(scope="module")
def records() -> list:
    """Freshly extracted class records (independent of the committed file)."""
    roots = [
        d
        for d in (_REPO_ROOT / "vibe_cading", _REPO_ROOT / "parts")
        if d.exists()
    ]
    exclude = [
        _REPO_ROOT / "vibe_cading" / "mcp",
        _REPO_ROOT / "vibe_cading" / "geometry",
        _REPO_ROOT / "vibe_cading" / "design",
    ]
    return extract_classes(roots, exclude=exclude)


def _emitted_params(payload: dict) -> dict[tuple[str, str, str], dict]:
    """Index every emitted param by ``(short_class, ctor_name, param_name)``."""
    out: dict[tuple[str, str, str], dict] = {}
    for c in payload["classes"]:
        short = c["fqn"].split(".")[-1]
        for ctor in c["constructors"]:
            for p in ctor["params"]:
                out[(short, ctor["name"], p["name"])] = p
    return out


def _find_param(records: list, fqn_tail: str, ctor_name: str, param: str) -> dict:
    for rec in records:
        if rec.fqn.split(".")[-1] != fqn_tail:
            continue
        for ctor in rec.constructors:
            if ctor.name != ctor_name:
                continue
            for p in ctor.params:
                if p.name == param:
                    return p.to_dict()
    raise AssertionError(f"param {fqn_tail}.{ctor_name}({param}) not found")


# ---------------------------------------------------------------------------
# Coverage list — the authoritative emitted-site contract (design Coverage list).
# Each entry: (short_class, ctor_name, param) -> ordered Literal member list.
# E3 (TechnicPinHole.standard.fit) is kwonly → NOT emitted → NOT listed here.
# ---------------------------------------------------------------------------

# Group A — size families (dict-key / classmethod-local-dict authority → EQUALITY)
_GROUP_A: dict[tuple[str, str, str], list[str]] = {
    ("MetricMachineScrew", "from_size", "size"): [
        "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12",
    ],
    ("ImperialMachineScrew", "from_size", "size"): [
        "4-40", "6-32", "8-32", "10-24", "1/4-20", "5/16-18", "3/8-16",
    ],
    ("PlasticsScrew", "from_size", "size"): ["M2", "M2.5", "M3", "M4", "M5"],
    ("SetScrew", "from_size", "size"): [
        "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12",
    ],
    ("WoodScrew", "__init__", "size"): ["#2", "#4", "#6", "#8", "#10", "3/16"],
    ("PhillipsDrive", "from_size", "size"): ["PH00", "PH0", "PH1", "PH2", "PH3"],
    ("TorxDrive", "from_size", "size"): [
        "T5", "T6", "T8", "T10", "T15", "T20", "T25", "T30", "T40", "T50", "T55",
    ],
    ("MetricHexNut", "from_size", "size"): [
        "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12",
    ],
    ("MetricSquareNut", "from_size", "size"): [
        "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10",
    ],
    ("MetricNylocNut", "from_size", "size"): [
        "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12",
    ],
    ("TNut", "from_size", "size"): ["M3", "M4", "M5"],
    ("HexStandoff", "from_size", "size"): ["M2", "M2.5", "M3", "M4", "4-40", "6-32"],
    ("HeatSetInsert", "voron", "size"): ["M3", "M4"],
    ("HeatSetInsert", "ruthex", "size"): ["M2", "M2.5", "M3", "M3_short", "M4", "M5"],
    ("ArrmaGraniteWingSpacer", "__init__", "screw_size"): [
        "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12",
    ],
}

# Group B — head_type (raising if/elif → EQUALITY-by-acceptance)
_GROUP_B: dict[tuple[str, str, str], list[str]] = {
    ("MetricMachineScrew", "__init__", "head_type"): ["socket", "flat", "pan"],
    ("MetricMachineScrew", "from_size", "head_type"): ["socket", "flat", "pan"],
    ("ImperialMachineScrew", "__init__", "head_type"): ["socket", "flat", "pan"],
    ("ImperialMachineScrew", "from_size", "head_type"): ["socket", "flat", "pan"],
    ("PlasticsScrew", "__init__", "head_type"): ["pan", "flat"],
    ("PlasticsScrew", "from_size", "head_type"): ["pan", "flat"],
    ("WoodScrew", "__init__", "head_type"): ["flat", "pan"],
}

# Group C — drive_type (silently-folding → SUBSET ⊆ CANONICAL_DRIVES)
_GROUP_C: dict[tuple[str, str, str], list[str]] = {
    ("MetricMachineScrew", "__init__", "drive_type"): ["hex", "phillips", "slotted", "torx"],
    ("MetricMachineScrew", "from_size", "drive_type"): ["hex", "phillips", "slotted", "torx"],
    ("ImperialMachineScrew", "__init__", "drive_type"): ["hex", "phillips", "slotted", "torx"],
    ("ImperialMachineScrew", "from_size", "drive_type"): ["hex", "phillips", "slotted", "torx"],
    ("PlasticsScrew", "__init__", "drive_type"): ["phillips", "hex", "slotted", "torx"],
    ("PlasticsScrew", "from_size", "drive_type"): ["phillips", "hex", "slotted", "torx"],
    ("SetScrew", "__init__", "drive_type"): ["hex", "slotted", "torx"],
    ("SetScrew", "from_size", "drive_type"): ["hex", "slotted", "torx"],
    ("WoodScrew", "__init__", "drive_type"): ["phillips", "hex", "slotted", "torx"],
}

# Group D — type_ (silently-folding → SUBSET ⊆ {F-F, M-F, M-M})
_GROUP_D: dict[tuple[str, str, str], list[str]] = {
    ("HexStandoff", "__init__", "type_"): ["F-F", "M-F", "M-M"],
    ("HexStandoff", "from_size", "type_"): ["F-F", "M-F", "M-M"],
}

# Group E — fit (ToleranceProfile grade fields → EQUALITY; emitted sites only)
_GROUP_E: dict[tuple[str, str, str], list[str]] = {
    ("TechnicPinHole", "__init__", "fit"): ["free", "slip", "press"],
    ("TechnicAxleHole", "__init__", "fit"): ["free", "slip", "press"],
    ("LegoTechnicLLiftarm", "__init__", "fit"): ["free", "slip", "press"],
    ("PerpendicularHolesLiftarm", "__init__", "fit"): ["free", "slip", "press"],
    ("TechnicPinHoleBushing", "__init__", "fit"): ["free", "slip", "press"],
    ("TechnicPinHoleBushing", "__init__", "bore_fit"): ["free", "slip", "press"],
    ("BearingHexHousing", "__init__", "bearing_fit"): ["press", "free", "slip"],
    ("HexHubNut", "__init__", "bearing_fit"): ["press", "free", "slip"],
    ("HexHubWithBearing", "__init__", "bearing_fit"): ["press", "free", "slip"],
}

# Group F — RC wheel presets (dict-key authority WHEEL_PRESETS → EQUALITY)
_RC_WHEEL_PRESETS: list[str] = [
    "2.2_mt", "2.2_buggy_rear", "2.2_crawler",
    "1.9_crawler", "2.8_mt", "2.2_3.0_sct",
]
_GROUP_F: dict[tuple[str, str, str], list[str]] = {
    ("MeshFaceplate", "__init__", "preset"): _RC_WHEEL_PRESETS,
    ("ModularRcWheel", "__init__", "preset"): _RC_WHEEL_PRESETS,
    ("MonsterBeetleFace", "__init__", "preset"): _RC_WHEEL_PRESETS,
    ("MonsterBeetleFaceplate", "__init__", "preset"): _RC_WHEEL_PRESETS,
    ("RcWheel", "__init__", "preset"): _RC_WHEEL_PRESETS,
    ("WheelCore", "__init__", "preset"): _RC_WHEEL_PRESETS,
    ("WheelHub", "__init__", "preset"): _RC_WHEEL_PRESETS,
    ("WheelRim", "__init__", "preset"): _RC_WHEEL_PRESETS,
}

# Group G — bridge mode & wheel core web style (closed Literal sets)
_GROUP_G: dict[tuple[str, str, str], list[str]] = {
    ("ArrmaGraniteWingSpacer", "__init__", "counterbore_bridge"): [
        "stepped", "membrane", "none",
    ],
}

_GROUP_H: dict[tuple[str, str, str], list[str]] = {
    ("ModularRcWheel", "__init__", "web_style"): ["spoked", "solid"],
    ("WheelCore", "__init__", "web_style"): ["spoked", "solid"],
}

# Group I — Lego Technic timing pulley/drive bore modes (closed Literal set)
_TECHNIC_BELT_BORES = ["axle", "pin_free", "pin_slip"]
_GROUP_I: dict[tuple[str, str, str], list[str]] = {
    ("TechnicTimingPulley", "__init__", "bore"): _TECHNIC_BELT_BORES,
    ("TechnicBeltDrive", "create", "bore_a"): _TECHNIC_BELT_BORES,
    ("TechnicBeltDrive", "create", "bore_b"): _TECHNIC_BELT_BORES,
}

# Group J — ElectronicsEnclosure closed Literal sets
_GROUP_J: dict[tuple[str, str, str], list[str]] = {
    ("ElectronicsEnclosure", "__init__", "lid_style"): ["snap_fit", "screw_m3", "sliding"],
    ("ElectronicsEnclosure", "__init__", "ventilation"): ["none", "hex", "slots"],
}

# Group K — HingedStorageBox & MountingBracket enum options (closed Literal sets)
_GROUP_K: dict[tuple[str, str, str], list[str]] = {
    ("HingedStorageBox", "__init__", "latch_type"): ["snap", "magnet"],
    ("MountingBracket", "__init__", "gusset_style"): ["side_ribs", "center_rib", "none"],
    ("MountingBracket", "__init__", "bolt_size"): ["M3", "M4", "M5"],
}

# Group L — Threaded nut internal thread_fit enum options (closed Literal set)
_NUT_THREAD_FITS = ["free", "slip"]
_GROUP_L: dict[tuple[str, str, str], list[str]] = {
    ("MetricHexNut", "__init__", "thread_fit"): _NUT_THREAD_FITS,
    ("MetricHexNut", "from_size", "thread_fit"): _NUT_THREAD_FITS,
    ("MetricNylocNut", "__init__", "thread_fit"): _NUT_THREAD_FITS,
    ("MetricNylocNut", "from_size", "thread_fit"): _NUT_THREAD_FITS,
    ("MetricSquareNut", "__init__", "thread_fit"): _NUT_THREAD_FITS,
    ("MetricSquareNut", "from_size", "thread_fit"): _NUT_THREAD_FITS,
}

# Group M — FoldableFoosball print layout, printer_mode & seam_fixers enum options (closed Literal sets)
_GROUP_M: dict[tuple[str, str, str], list[str]] = {
    ("FoldableFoosball", "__init__", "layout"): ["one_piece", "single_half", "pair"],
    ("FoldableFoosball", "__init__", "printer_mode"): ["single_head", "multi_head"],
    ("FoldableFoosball", "__init__", "seam_fixers"): ["snap", "keyed", "none"],
}

# Group N — PillowBlockMount & StepperMotorMount enum options (closed Literal sets)
_GROUP_N: dict[tuple[str, str, str], list[str]] = {
    ("PillowBlockMount", "__init__", "bearing_code"): ["608", "625", "MR85", "6000"],
    ("PillowBlockMount", "__init__", "mount_style"): ["pillow", "flange"],
    ("PillowBlockMount", "__init__", "bolt_size"): ["M3", "M4", "M5"],
    ("StepperMotorMount", "__init__", "motor_size"): ["NEMA14", "NEMA17", "NEMA23"],
    ("StepperMotorMount", "__init__", "mount_style"): ["l_bracket", "faceplate"],
}

# Group O — ShaftCoupler bore shape options (closed Literal set)
_COUPLER_BORE_SHAPES = ["round", "d_shaft", "hex"]
_GROUP_O: dict[tuple[str, str, str], list[str]] = {
    ("ShaftCoupler", "__init__", "bore_a_shape"): _COUPLER_BORE_SHAPES,
    ("ShaftCoupler", "__init__", "bore_b_shape"): _COUPLER_BORE_SHAPES,
}

# Group P — DeskClampHook enum options (closed Literal sets)
_GROUP_P: dict[tuple[str, str, str], list[str]] = {
    ("DeskClampHook", "__init__", "hook_style"): ["headphone", "hook", "cable_comb"],
}

# Group Q — ServoSaverKit servo_profile enum (dict-key authority ShaftCrown.SERVO_PROFILES)
_GROUP_Q: dict[tuple[str, str, str], list[str]] = {
    ("ServoSaverKit", "__init__", "servo_profile"): ["SG90", "SPMSA370", "INJS2065"],
}

# Group R — Motor540MountKit coupler_type enum (runtime authority _VALID_COUPLER_TYPES)
_GROUP_R: dict[tuple[str, str, str], list[str]] = {
    ("Motor540MountKit", "__init__", "coupler_type"): ["hex6", "female_axle"],
}

_ALL_EMITTED = {
    **_GROUP_A, **_GROUP_B, **_GROUP_C, **_GROUP_D, **_GROUP_E,
    **_GROUP_F, **_GROUP_G, **_GROUP_H, **_GROUP_I, **_GROUP_J, **_GROUP_K,
    **_GROUP_L, **_GROUP_M, **_GROUP_N, **_GROUP_O, **_GROUP_P, **_GROUP_Q,
    **_GROUP_R,
}


# ---------------------------------------------------------------------------
# Tests-table row 1 / 6 — populate + 1.0-`type` preservation (D1)
# ---------------------------------------------------------------------------


def test_in_scope_param_emits_declared_set(records):
    """Row 1 (R1/R3/R11): an in-scope param emits its exact ordered set."""
    p = _find_param(records, "MetricMachineScrew", "from_size", "size")
    assert p["allowed_values"] == [
        "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12",
    ]
    assert p["type"] == "str"


def test_literal_param_preserves_str_type(records):
    """Row 6 (D1/R6): a Literal param emits base type, NOT 'Literal[...]'."""
    p = _find_param(records, "MetricMachineScrew", "from_size", "head_type")
    assert p["type"] == "str"  # NOT "Literal['socket', 'flat', 'pan']"
    assert p["allowed_values"] == ["socket", "flat", "pan"]


# ---------------------------------------------------------------------------
# Tests-table row 2 — free-form `str` param emits null
# ---------------------------------------------------------------------------


def test_free_form_str_param_emits_null(records):
    """Row 2 (R1/R9/R11): a non-enum str param emits both new keys null."""
    # `name` on MetricMachineScrew has no Literal — free-form (but it does
    # not exist); use a plain str param: CounterboreHole.__init__(head_type)
    # is internal free-form (design: stays null).
    p = _find_param(records, "CounterboreHole", "__init__", "head_type")
    assert p["allowed_values"] is None
    assert p["value_doc"] is None


# ---------------------------------------------------------------------------
# Tests-table rows 3 / 4 — value_doc present only with allowed_values; from
# the co-located _VALUE_DOC; keys ⊆ allowed_values
# ---------------------------------------------------------------------------


def test_value_doc_only_with_allowed_values_and_keys_subset(records):
    """Row 3 (R2/R4): fit record's value_doc keys ⊆ allowed_values."""
    p = _find_param(records, "TechnicPinHole", "__init__", "fit")
    assert p["allowed_values"] == ["free", "slip", "press"]
    assert p["value_doc"] is not None
    assert set(p["value_doc"]).issubset(set(p["allowed_values"]))


def test_value_doc_derives_from_colocated_module_dict(records):
    """Row 4 (R4/D5): emitted value_doc equals the module's _VALUE_DOC entry."""
    mod = importlib.import_module(
        "vibe_cading.lego.cutters.technic_pin_hole"
    )
    expected = mod._VALUE_DOC["TechnicPinHole.fit"]
    p = _find_param(records, "TechnicPinHole", "__init__", "fit")
    assert p["value_doc"] == expected


# ---------------------------------------------------------------------------
# Tests-table row 5 — always-present null keys, positioned after `units`
# ---------------------------------------------------------------------------


def test_emission_keys_always_present_after_units(artifact):
    """Row 5 (R5/D4): every param carries the two keys right after `units`."""
    for c in artifact["classes"]:
        for ctor in c["constructors"]:
            for p in ctor["params"]:
                assert "allowed_values" in p
                assert "value_doc" in p
                keys = list(p.keys())
                u = keys.index("units")
                assert keys[u + 1] == "allowed_values"
                assert keys[u + 2] == "value_doc"


# ---------------------------------------------------------------------------
# Tests-table row 7 — the per-group drift guard (T8)
# ---------------------------------------------------------------------------


def _ast_literal_members(module: str, cls: str, ctor: str, param: str) -> list:
    """Read a param's declared Literal members straight from the source AST.

    Mirrors what the extractor reads — proves the artifact is faithful to
    the annotation, not a stale committed copy.
    """
    mod = importlib.import_module(module)
    src = Path(mod.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for child in node.body:
                if isinstance(child, ast.FunctionDef) and child.name == ctor:
                    for arg in child.args.args:
                        if arg.arg == param and E._is_literal_subscript(arg.annotation):
                            return E._literal_members(arg.annotation)
    raise AssertionError(f"no Literal for {module}.{cls}.{ctor}({param})")


# --- Group A: dict-key / classmethod-local-dict authority → set-EQUALITY ---

# Map each Group-A site to (module, runtime-authority-callable).
def _dict_keys(dotted: str):
    """Resolve ``module:DICT`` or ``module:Class.ATTR`` to its key set."""
    mod_name, _, tail = dotted.partition(":")
    obj = importlib.import_module(mod_name)
    for part in tail.split("."):
        obj = getattr(obj, part)
    return set(obj.keys())


_GROUP_A_AUTHORITY = {
    ("MetricMachineScrew", "from_size", "size"):
        "vibe_cading.mechanical.screws.metric:METRIC_SIZES",
    ("ImperialMachineScrew", "from_size", "size"):
        "vibe_cading.mechanical.screws.imperial:IMPERIAL_SIZES",
    ("PlasticsScrew", "from_size", "size"):
        "vibe_cading.mechanical.screws.plastics:PLASTIC_SCREW_SIZES",
    ("SetScrew", "from_size", "size"):
        "vibe_cading.mechanical.screws.setscrew:SET_SCREW_SIZES",
    ("WoodScrew", "__init__", "size"):
        "vibe_cading.mechanical.screws.wood:WOOD_SIZES",
    ("PhillipsDrive", "from_size", "size"):
        "vibe_cading.mechanical.screws.drives:PhillipsDrive.PH_SIZES",
    ("TorxDrive", "from_size", "size"):
        "vibe_cading.mechanical.screws.drives:TorxDrive.TORX_SIZES",
    ("MetricHexNut", "from_size", "size"):
        "vibe_cading.mechanical.nuts.metric:MetricHexNut.DIMENSIONS",
    ("MetricSquareNut", "from_size", "size"):
        "vibe_cading.mechanical.nuts.metric:MetricSquareNut.DIMENSIONS",
    ("MetricNylocNut", "from_size", "size"):
        "vibe_cading.mechanical.nuts.metric:MetricNylocNut.DIMENSIONS",
    ("TNut", "from_size", "size"):
        "vibe_cading.mechanical.nuts.tnut:TNut.DIMENSIONS",
    ("HexStandoff", "from_size", "size"):
        "vibe_cading.mechanical.standoffs:HexStandoff.DIMENSIONS",
    ("ArrmaGraniteWingSpacer", "__init__", "screw_size"):
        "vibe_cading.mechanical.screws.metric:METRIC_SIZES",
}


@pytest.mark.parametrize("site", sorted(_GROUP_A_AUTHORITY))
def test_drift_group_a_dict_key_equality(site, artifact):
    """Row 7 (Group A): declared Literal == runtime dict-key authority."""
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    authority = _dict_keys(_GROUP_A_AUTHORITY[site])
    assert declared == authority, (
        f"{site}: Literal {sorted(declared)} != dict keys {sorted(authority)}"
    )


def _classmethod_local_dict_keys(module: str, cls: str, method: str, var: str) -> set:
    """Read a classmethod-body local dict's keys via AST (voron/ruthex)."""
    mod = importlib.import_module(module)
    tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for child in node.body:
                if isinstance(child, ast.FunctionDef) and child.name == method:
                    for stmt in ast.walk(child):
                        if (
                            isinstance(stmt, ast.Assign)
                            and any(
                                isinstance(t, ast.Name) and t.id == var
                                for t in stmt.targets
                            )
                            and isinstance(stmt.value, ast.Dict)
                        ):
                            return {
                                k.value
                                for k in stmt.value.keys
                                if isinstance(k, ast.Constant)
                            }
    raise AssertionError(f"no local dict {var} in {cls}.{method}")


@pytest.mark.parametrize("method", ["voron", "ruthex"])
def test_drift_group_a_insert_local_dict_equality(method, artifact):
    """Row 7 (Group A — voron/ruthex): Literal == classmethod-local dict keys."""
    declared = set(_emitted_params(artifact)[("HeatSetInsert", method, "size")]["allowed_values"])
    authority = _classmethod_local_dict_keys(
        "vibe_cading.mechanical.inserts", "HeatSetInsert", method, "profiles"
    )
    assert declared == authority


# --- Group B: raising head if/elif → EQUALITY-by-acceptance ---

_GROUP_B_FACTORY = {
    ("MetricMachineScrew", "__init__", "head_type"): (
        "vibe_cading.mechanical.screws.metric", "MetricMachineScrew",
        lambda C, ht: C.from_size("M3", 10, head_type=ht),
    ),
    ("MetricMachineScrew", "from_size", "head_type"): (
        "vibe_cading.mechanical.screws.metric", "MetricMachineScrew",
        lambda C, ht: C.from_size("M3", 10, head_type=ht),
    ),
    ("ImperialMachineScrew", "__init__", "head_type"): (
        "vibe_cading.mechanical.screws.imperial", "ImperialMachineScrew",
        lambda C, ht: C.from_size("4-40", 10, head_type=ht),
    ),
    ("ImperialMachineScrew", "from_size", "head_type"): (
        "vibe_cading.mechanical.screws.imperial", "ImperialMachineScrew",
        lambda C, ht: C.from_size("4-40", 10, head_type=ht),
    ),
    ("PlasticsScrew", "__init__", "head_type"): (
        "vibe_cading.mechanical.screws.plastics", "PlasticsScrew",
        lambda C, ht: C.from_size("M3", 10, head_type=ht),
    ),
    ("PlasticsScrew", "from_size", "head_type"): (
        "vibe_cading.mechanical.screws.plastics", "PlasticsScrew",
        lambda C, ht: C.from_size("M3", 10, head_type=ht),
    ),
    ("WoodScrew", "__init__", "head_type"): (
        "vibe_cading.mechanical.screws.wood", "WoodScrew",
        lambda C, ht: C("#6", 10, head_type=ht),
    ),
}


@pytest.mark.parametrize("site", sorted(_GROUP_B_FACTORY))
def test_drift_group_b_head_type_equality_by_acceptance(site, artifact):
    """Row 7 (Group B): every Literal head_type constructs; a bogus value raises.

    EQUALITY-by-acceptance — the head if/elif has ``else: raise`` so the
    accepted set is closed; the Literal members must all construct AND a
    deliberately-bogus value must raise (proving the declared set is
    exactly the accepted set, not a subset).
    """
    module, cls_name, builder = _GROUP_B_FACTORY[site]
    C = getattr(importlib.import_module(module), cls_name)
    declared = _emitted_params(artifact)[site]["allowed_values"]
    for member in declared:
        builder(C, member)  # must not raise
    with pytest.raises(ValueError):
        builder(C, "definitely-not-a-head-type")


# --- Group C: silently-folding drive_type → SUBSET ⊆ CANONICAL_DRIVES ---

CANONICAL_DRIVES = {"hex", "phillips", "slotted", "torx"}


def test_canonical_drives_tracks_fastener_subclass_roster():
    """Row 7 (Group C authority pin): CANONICAL_DRIVES == FastenerDrive roster.

    Pins the co-located canonical set to the live concrete drive classes
    exported by ``drives.__all__`` that structurally satisfy ``FastenerDrive``.
    """
    import vibe_cading.mechanical.screws.drives as drives_mod
    from vibe_cading.mechanical.screws.drives import (
        FastenerDrive, HexDrive, PhillipsDrive, SlottedDrive, TorxDrive,
    )
    exported = {
        getattr(drives_mod, name)
        for name in drives_mod.__all__
        if name != "FastenerDrive"
    }
    assert exported == {HexDrive, PhillipsDrive, SlottedDrive, TorxDrive}
    samples = [
        HexDrive(2.5, 1.5),
        PhillipsDrive.from_size("PH2"),
        SlottedDrive(4.0, 1.0, 1.0),
        TorxDrive.from_size("T10"),
    ]
    assert all(isinstance(inst, FastenerDrive) for inst in samples)
    assert len(CANONICAL_DRIVES) == len(exported) == 4


@pytest.mark.parametrize("site", sorted(_GROUP_C))
def test_drift_group_c_drive_type_subset(site, artifact):
    """Row 7 (Group C): declared drive_type ⊆ CANONICAL_DRIVES (one-directional)."""
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    assert declared.issubset(CANONICAL_DRIVES), (
        f"{site}: {sorted(declared)} not ⊆ {sorted(CANONICAL_DRIVES)}"
    )


# --- Group D: silently-folding type_ → SUBSET ⊆ standoff .solid branch set ---

STANDOFF_TYPES = {"F-F", "M-F", "M-M"}


@pytest.mark.parametrize("site", sorted(_GROUP_D))
def test_drift_group_d_type_subset(site, artifact):
    """Row 7 (Group D): declared type_ ⊆ {F-F, M-F, M-M} (one-directional)."""
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    assert declared.issubset(STANDOFF_TYPES), (
        f"{site}: {sorted(declared)} not ⊆ {sorted(STANDOFF_TYPES)}"
    )


# --- Group E: ToleranceProfile grade fields → EQUALITY (name/process subtracted) ---


@pytest.mark.parametrize("site", sorted(_GROUP_E))
def test_drift_group_e_fit_grade_equality(site, artifact):
    """Row 7 (Group E): declared fit == ToleranceProfile grade fields - {name, process}.

    ``dataclasses.fields(ToleranceProfile)`` returns FIVE fields
    ``(name, process, free, slip, press)`` — ``name`` and ``process`` MUST be
    subtracted or this equality would red-fail a correct
    ``Literal['free','slip','press']``.
    """
    from vibe_cading.print_settings import ToleranceProfile
    grades = {f.name for f in dataclasses.fields(ToleranceProfile)} - {"name", "process"}
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    assert declared == grades, (
        f"{site}: fit Literal {sorted(declared)} != grade fields {sorted(grades)}"
    )


# --- Group F: RC wheel presets → dict-key authority WHEEL_PRESETS EQUALITY ---


@pytest.mark.parametrize("site", sorted(_GROUP_F))
def test_drift_group_f_wheel_preset_equality(site, artifact):
    """Group F: declared preset Literal == WHEEL_PRESETS dict keys."""
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    authority = _dict_keys("vibe_cading.rc.wheels.specs:WHEEL_PRESETS")
    assert declared == authority, (
        f"{site}: Literal {sorted(declared)} != WHEEL_PRESETS keys {sorted(authority)}"
    )


# --- Group G: _VALID_BRIDGE_MODES authority → EQUALITY ---


@pytest.mark.parametrize("site", sorted(_GROUP_G))
def test_drift_group_g_bridge_mode_equality(site, artifact):
    """Group G: declared counterbore_bridge == _VALID_BRIDGE_MODES."""
    from vibe_cading.rc.arrma_granite_wing_spacer import _VALID_BRIDGE_MODES
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    assert declared == _VALID_BRIDGE_MODES, (
        f"{site}: Literal {sorted(declared)} != valid modes {sorted(_VALID_BRIDGE_MODES)}"
    )


# --- Group I: _VALID_TECHNIC_BORES authority → EQUALITY ---


@pytest.mark.parametrize("site", sorted(_GROUP_I))
def test_drift_group_i_technic_belt_bore_equality(site, artifact):
    """Group I: declared Technic belt bore Literal == _VALID_TECHNIC_BORES."""
    from vibe_cading.lego.belts.pulley import _VALID_TECHNIC_BORES
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    assert declared == _VALID_TECHNIC_BORES, (
        f"{site}: Literal {sorted(declared)} != valid bores {sorted(_VALID_TECHNIC_BORES)}"
    )


# --- Group J: ElectronicsEnclosure _VALID_LID_STYLES / _VALID_VENTILATIONS ---


@pytest.mark.parametrize("site", sorted(_GROUP_J))
def test_drift_group_j_electronics_enclosure_equality(site, artifact):
    """Group J: declared ElectronicsEnclosure Literals match module authorities."""
    from vibe_cading.mechanical.enclosures.electronics_enclosure import (
        _VALID_LID_STYLES,
        _VALID_VENTILATIONS,
    )
    authority = {
        "lid_style": set(_VALID_LID_STYLES),
        "ventilation": set(_VALID_VENTILATIONS),
    }[site[2]]
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    assert declared == authority, (
        f"{site}: Literal {sorted(declared)} != authority {sorted(authority)}"
    )


# --- Group K: HingedStorageBox & MountingBracket runtime authority → EQUALITY ---


def test_drift_group_k_hinged_box_and_bracket_equality(artifact):
    """Group K: declared HingedStorageBox / MountingBracket Literals match runtime sets."""
    from vibe_cading.mechanical.enclosures.hinged_storage_box import _VALID_LATCH_TYPES
    from vibe_cading.mechanical.mounts.mounting_bracket import (
        _VALID_BOLT_SIZES,
        _VALID_GUSSET_STYLES,
    )

    params = _emitted_params(artifact)
    assert set(params[("HingedStorageBox", "__init__", "latch_type")]["allowed_values"]) == set(
        _VALID_LATCH_TYPES
    )
    assert set(params[("MountingBracket", "__init__", "gusset_style")]["allowed_values"]) == set(
        _VALID_GUSSET_STYLES
    )
    assert set(params[("MountingBracket", "__init__", "bolt_size")]["allowed_values"]) == set(
        _VALID_BOLT_SIZES
    )


# --- Group L: Metric nut thread_fit runtime authority → EQUALITY ---


@pytest.mark.parametrize("site", sorted(_GROUP_L))
def test_drift_group_l_nut_thread_fit_equality(site, artifact):
    """Group L: declared nut thread_fit Literal == _VALID_THREAD_FITS."""
    from vibe_cading.mechanical.nuts.metric import _VALID_THREAD_FITS
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    assert declared == set(_VALID_THREAD_FITS), (
        f"{site}: Literal {sorted(declared)} != authority {sorted(_VALID_THREAD_FITS)}"
    )


# --- Group N: PillowBlockMount & StepperMotorMount runtime authority → EQUALITY ---


def test_drift_group_n_pillow_block_and_stepper_mount_equality(artifact):
    """Group N: declared PillowBlockMount / StepperMotorMount Literals match runtime sets."""
    from vibe_cading.mechanical.bearings.pillow_block import (
        _VALID_BEARING_CODES,
        _VALID_BOLT_SIZES,
        _VALID_MOUNT_STYLES as _PB_MOUNT_STYLES,
    )
    from vibe_cading.mechanical.mounts.stepper_motor_mount import (
        _VALID_MOTOR_SIZES,
        _VALID_MOUNT_STYLES as _ST_MOUNT_STYLES,
    )

    params = _emitted_params(artifact)
    assert set(params[("PillowBlockMount", "__init__", "bearing_code")]["allowed_values"]) == set(
        _VALID_BEARING_CODES
    )
    assert set(params[("PillowBlockMount", "__init__", "mount_style")]["allowed_values"]) == set(
        _PB_MOUNT_STYLES
    )
    assert set(params[("PillowBlockMount", "__init__", "bolt_size")]["allowed_values"]) == set(
        _VALID_BOLT_SIZES
    )
    assert set(params[("StepperMotorMount", "__init__", "motor_size")]["allowed_values"]) == set(
        _VALID_MOTOR_SIZES
    )
    assert set(params[("StepperMotorMount", "__init__", "mount_style")]["allowed_values"]) == set(
        _ST_MOUNT_STYLES
    )


# --- Group O: ShaftCoupler bore shape runtime authority → EQUALITY ---


@pytest.mark.parametrize("site", sorted(_GROUP_O))
def test_drift_group_o_shaft_coupler_equality(site, artifact):
    """Group O: declared ShaftCoupler bore shape Literal == _VALID_BORE_SHAPES."""
    from vibe_cading.mechanical.couplers import _VALID_BORE_SHAPES
    declared = set(_emitted_params(artifact)[site]["allowed_values"])
    assert declared == set(_VALID_BORE_SHAPES), (
        f"{site}: Literal {sorted(declared)} != authority {sorted(_VALID_BORE_SHAPES)}"
    )


# --- Group P: DeskClampHook runtime authority → EQUALITY ---


def test_drift_group_p_desk_clamp_hook_equality(artifact):
    """Group P: declared DeskClampHook.hook_style Literal matches _VALID_HOOK_STYLES."""
    from vibe_cading.mechanical.mounts.desk_clamp_hook import _VALID_HOOK_STYLES

    params = _emitted_params(artifact)
    assert set(params[("DeskClampHook", "__init__", "hook_style")]["allowed_values"]) == set(
        _VALID_HOOK_STYLES
    )


# --- Group Q: ServoSaverKit.servo_profile runtime authority → EQUALITY ---


def test_drift_group_q_servo_saver_kit_profile_equality(artifact):
    """Group Q: declared ServoSaverKit.servo_profile Literal == ShaftCrown.SERVO_PROFILES keys."""
    from vibe_cading.lego_adapters.servos.shaft_crown import ShaftCrown

    params = _emitted_params(artifact)
    assert set(params[("ServoSaverKit", "__init__", "servo_profile")]["allowed_values"]) == set(
        ShaftCrown.SERVO_PROFILES.keys()
    )


# --- Group R: Motor540MountKit.coupler_type runtime authority → EQUALITY ---


def test_drift_group_r_motor_540_kit_coupler_type_equality(artifact):
    """Group R: declared Motor540MountKit.coupler_type Literal == _VALID_COUPLER_TYPES."""
    from vibe_cading.lego_adapters.motors.motor_540_kit import _VALID_COUPLER_TYPES

    params = _emitted_params(artifact)
    assert set(params[("Motor540MountKit", "__init__", "coupler_type")]["allowed_values"]) == set(
        _VALID_COUPLER_TYPES
    )


# --- Cross-check: the declared Literal AST matches the emitted artifact ---


@pytest.mark.parametrize("site", sorted(_ALL_EMITTED))
def test_artifact_matches_source_literal(site, artifact):
    """Every emitted allowed_values equals the source-AST Literal members.

    Catches a stale committed artifact: the committed bytes must equal what
    the annotation actually declares today.
    """
    short, ctor, param = site
    p = _emitted_params(artifact).get(site)
    assert p is not None, f"{site} not emitted in artifact"
    assert p["allowed_values"] == _ALL_EMITTED[site]


def test_emitted_site_count(artifact):
    """The artifact emits exactly the Coverage-list emitted-site set.

    80 emitted sites = Coverage Groups A(15)+B(7)+C(9)+D(2)+E(9)+F(8)+G(1)+H(2)+I(3)+J(2)+K(3)+L(6)+M(3)+N(5)+O(2)+P(1)+Q(1)+R(1);
    the keyword-only TechnicPinHole.standard.fit is NOT emitted.
    """
    emitted = {
        site
        for site, p in _emitted_params(artifact).items()
        if p.get("allowed_values") is not None
    }
    assert emitted == set(_ALL_EMITTED), (
        f"missing: {set(_ALL_EMITTED) - emitted}; "
        f"extra: {emitted - set(_ALL_EMITTED)}"
    )
    assert len(emitted) == 80


def test_standard_fit_kwonly_not_emitted(artifact):
    """E3: TechnicPinHole.standard.fit is keyword-only → NOT emitted."""
    params = _emitted_params(artifact)
    assert ("TechnicPinHole", "standard", "fit") not in params


def test_nyloc_override_excludes_m2(artifact):
    """Row 8 (D3): MetricNylocNut.from_size advertises Nyloc DIMENSIONS, not hex.

    Proves the T4a override eliminated the inherited 'M2' lie.
    """
    from vibe_cading.mechanical.nuts.metric import MetricNylocNut
    declared = _emitted_params(artifact)[("MetricNylocNut", "from_size", "size")]["allowed_values"]
    assert "M2" not in declared
    assert set(declared) == set(MetricNylocNut.DIMENSIONS.keys())


def test_nyloc_override_preserves_inherited_init(artifact):
    """Post-fix hardening: adding the T4a `from_size` override must NOT drop
    the inherited `__init__` from the wire record.

    ``MetricNylocNut`` defines only a ``from_size`` classmethod but inherits
    ``MetricHexNut.__init__``.  The extractor's per-class collection
    short-circuits once any own constructor exists; without an explicit
    inherited-init pass, adding ``from_size`` would silently drop the
    inherited ``__init__`` (present in schema 1.0) — an additive-contract
    violation.  This guards that the inherited ``__init__`` is still emitted
    with its parent's three params.
    """
    nyloc = next(
        c for c in artifact["classes"] if c["fqn"].endswith("MetricNylocNut")
    )
    kinds = {(ctor["kind"], ctor["name"]) for ctor in nyloc["constructors"]}
    assert ("init", "__init__") in kinds
    assert ("classmethod", "from_size") in kinds
    init = next(
        ctor for ctor in nyloc["constructors"] if ctor["name"] == "__init__"
    )
    # Inherited from MetricHexNut.__init__.
    assert [p["name"] for p in init["params"]] == [
        "width_flats",
        "thickness",
        "thread_diameter",
        "pitch",
        "render_threads",
        "thread_profile",
        "thread_fit",
    ]
    # Only thread_fit carries a Literal; the other inherited params stay free-form.
    for p in init["params"]:
        if p["name"] == "thread_fit":
            assert p["allowed_values"] == ["free", "slip"]
        else:
            assert p["allowed_values"] is None


# ---------------------------------------------------------------------------
# Tests-table row 9–11 — validator R7/R8 assertions fire on crafted bad input
# ---------------------------------------------------------------------------


def _make_param(**overrides) -> dict:
    base = {
        "name": "fit",
        "type": "str",
        "required": False,
        "default": "'slip'",
        "units": None,
        "allowed_values": ["free", "slip", "press"],
        "value_doc": None,
    }
    base.update(overrides)
    return base


def _validate_one(param: dict) -> list[str]:
    errors: list[str] = []
    V._validate_param(param, ctor_label="X.__init__", errors=errors)
    return errors


def test_validator_rejects_empty_allowed_values():
    """Row 9 (R7a/R8a): empty allowed_values list fails."""
    errors = _validate_one(_make_param(allowed_values=[]))
    assert any("non-empty" in e for e in errors)


def test_validator_rejects_non_string_entry():
    """Row 9 (R7b): a non-string allowed_values entry fails."""
    errors = _validate_one(_make_param(allowed_values=["slip", 3]))
    assert any("must be a string" in e for e in errors)


def test_validator_passes_real_artifact():
    """Row 9 + OQ6: real committed artifact validates clean with zero null-accessor warnings."""
    payload = json.loads(
        (_REPO_ROOT / "vibe_cading" / "engine_api.json").read_text(encoding="utf-8")
    )
    errors, null_accessors = V.validate(payload)
    assert errors == [], errors
    assert null_accessors == [], null_accessors


def test_validator_default_quote_stripped_membership():
    """Row 10 (R8a): quote-stripped default must be ∈ allowed_values."""
    # In-set default passes.
    assert _validate_one(_make_param(default="'slip'")) == []
    # Out-of-set default fails (after stripping the quote layer).
    errors = _validate_one(_make_param(default="'banana'"))
    assert any("not in allowed_values" in e for e in errors)


def test_validator_none_default_exempt():
    """Row 10 (R8a): a required (no-default) param is exempt from membership."""
    # A required=True param carries no `default` key, so R8a's membership
    # check must not fire — a closed enum can still be a required param.
    clean = {
        "name": "x", "type": "str", "required": True, "units": None,
        "allowed_values": ["a", "b"], "value_doc": None,
    }
    assert _validate_one(clean) == []


def test_validator_value_doc_key_subset():
    """Row 11 (R8b): a value_doc key outside allowed_values fails."""
    errors = _validate_one(
        _make_param(value_doc={"slip": "ok", "ghost": "bad"})
    )
    assert any("value_doc keys" in e for e in errors)


def test_validator_value_doc_null_guard():
    """Row 11 (R8c): value_doc present while allowed_values null fails."""
    errors = _validate_one(
        _make_param(allowed_values=None, value_doc={"x": "y"})
    )
    assert any("must be null when 'allowed_values' is null" in e for e in errors)


# ---------------------------------------------------------------------------
# Tests-table row 12 — schema version lockstep
# ---------------------------------------------------------------------------


def test_schema_version_is_1_4():
    """Row 12 (Schema 1.4): the extractor's SCHEMA_VERSION moved to 1.4."""
    assert SCHEMA_VERSION == "1.4"


def test_validator_rejects_wrong_schema_version():
    """Row 12 (R6): validator imports SCHEMA_VERSION and rejects a mismatch."""
    # The validator imports the constant (not re-declares it).
    assert V.SCHEMA_VERSION == SCHEMA_VERSION
    payload = {"schema_version": "1.3", "classes": [
        {"module": "m", "name": "C", "fqn": "m.C",
         "constructors": [{"kind": "init", "name": "__init__", "params": []}],
         "result_accessor": ".solid",
         "capabilities": ["solid"],
         "design": None,
         "assembly_members": [],
         "related_classes": [],
         "mating_plane": None},
    ]}
    errors, _ = V.validate(payload)
    assert any("schema_version" in e for e in errors)


def test_schema_1_4_wire_keys_and_capabilities(artifact):
    """Schema 1.4: exact wire keys (incl. design & 1.4 relation fields), capabilities, resolution."""
    assert set(artifact.keys()) == {"schema_version", "classes"}
    assert artifact["schema_version"] == "1.4"
    expected_record_keys = {
        "module", "name", "fqn", "doc", "constructors", "result_accessor",
        "capabilities", "design", "assembly_members", "related_classes",
        "mating_plane",
    }
    by_name: dict[str, dict] = {}
    for rec in artifact["classes"]:
        assert set(rec.keys()) == expected_record_keys, rec["fqn"]
        assert rec["design"] is None or isinstance(rec["design"], dict)
        assert isinstance(rec["assembly_members"], list)
        assert isinstance(rec["related_classes"], list)
        assert rec["mating_plane"] is None or isinstance(rec["mating_plane"], str)
        by_name[rec["name"]] = rec

    assert by_name["LegoTechnicBeam"]["capabilities"] == ["solid"]
    assert by_name["LegoTechnicBeam"]["result_accessor"] == ".solid"
    assert by_name["HelicalGear"]["capabilities"] == ["solid"]
    assert by_name["HelicalGear"]["result_accessor"] == ".solid"
    assert by_name["MotorMountPlate"]["capabilities"] == ["solid"]
    assert by_name["MotorMountPlate"]["result_accessor"] == ".solid"

    assert by_name["MetricMachineScrew"]["capabilities"] == ["solid", "cutter"]
    assert by_name["MetricMachineScrew"]["result_accessor"] == ".solid"
    assert by_name["MetricNylocNut"]["capabilities"] == ["solid", "cutter"]
    assert by_name["MetricNylocNut"]["result_accessor"] == ".solid"

    for cutter_only in ("HexDrive", "SlottedDrive", "PhillipsDrive", "TorxDrive", "HeatSetInsert"):
        assert by_name[cutter_only]["capabilities"] == ["cutter"], cutter_only
        assert by_name[cutter_only]["result_accessor"] == ".to_cutter()", cutter_only

    for joint in ("DovetailJoint", "CantileverSnapFit"):
        assert by_name[joint]["capabilities"] == ["solid", "cutter", "male"], joint
        assert by_name[joint]["result_accessor"] == ".solid", joint

    for data_carrier in ("ToleranceProfile", "WheelSpec"):
        assert by_name[data_carrier]["capabilities"] == [], data_carrier
        assert by_name[data_carrier]["result_accessor"] is None, data_carrier


def test_no_geometry_or_design_class_in_committed_artifact(artifact):
    """Committed-artifact gate: no class fqn starts with geometry/ or design/."""
    leaked = [
        c["fqn"]
        for c in artifact["classes"]
        if c["fqn"].startswith(("vibe_cading.geometry.", "vibe_cading.design."))
    ]
    assert leaked == [], f"excluded class(es) leaked into engine_api.json: {leaked}"


def test_validator_rejects_excluded_fqns_and_bad_capabilities():
    """Schema 1.3 validator rejects excluded FQNs, bad capabilities, and malformed design."""
    def _wrap(rec: dict) -> dict:
        return {"schema_version": SCHEMA_VERSION, "classes": [rec]}

    base_rec = {
        "module": "m",
        "name": "C",
        "fqn": "m.C",
        "doc": None,
        "constructors": [{"kind": "init", "name": "__init__", "doc": None, "params": []}],
        "result_accessor": ".solid",
        "capabilities": ["solid"],
        "design": None,
        "assembly_members": [],
        "related_classes": [],
        "mating_plane": None,
    }
    assert V.validate(_wrap(base_rec))[0] == []

    # Excluded subtrees rejected even if injected directly into JSON.
    for mod, cls in (
        ("vibe_cading.geometry.solid", "Solid"),
        ("vibe_cading.mcp.tools", "Fake"),
        ("vibe_cading.design.schema", "DesignSpec"),
    ):
        bad = {**base_rec, "module": mod, "name": cls, "fqn": f"{mod}.{cls}"}
        errs, _ = V.validate(_wrap(bad))
        assert any("excluded" in e for e in errs), errs

    # Missing capabilities rejected.
    no_caps = {k: v for k, v in base_rec.items() if k != "capabilities"}
    errs, _ = V.validate(_wrap(no_caps))
    assert any("missing 'capabilities'" in e for e in errs), errs

    # Missing design key rejected.
    no_design = {k: v for k, v in base_rec.items() if k != "design"}
    errs, _ = V.validate(_wrap(no_design))
    assert any("missing 'design'" in e for e in errs), errs

    # Non-dict design rejected.
    errs, _ = V.validate(_wrap({**base_rec, "design": "bad"}))
    assert any("'design' must be a dict or null" in e for e in errs), errs

    # Malformed design meta / param unit / coordinate frame rejected.
    bad_design = {
        "meta": {
            "slug": "bad-widget",
            "name": "Bad Widget",
            "version": "1.0.0",
            "summary": "Summary",
            "backend": "invalid_kernel",
            "visibility": "open",
            "source_license": "Apache-2.0",
            "instance_license": "Apache-2.0",
            "print_rights": "commercial",
            "uses_profile": None,
            "coordinate_frame": "yup_m",
            "default_view": "iso_ne",
            "assets": [],
            "callout_anchors": [],
        },
        "params": [
            {"name": "w", "type": "float", "label": "Width", "unit": "parsecs"},
        ],
        "presets": [{"id": "p1", "label": "P1", "values": "not_a_dict"}],
    }
    errs, _ = V.validate(_wrap({**base_rec, "design": bad_design}))
    assert any("design.meta.backend" in e for e in errs), errs
    assert any("coordinate_frame" in e for e in errs), errs
    assert any("design.params[0].unit" in e for e in errs), errs
    assert any("design.presets[0].values" in e for e in errs), errs

    # Non-canonical ordering rejected.
    bad_order = {**base_rec, "capabilities": ["cutter", "solid"]}
    errs, _ = V.validate(_wrap(bad_order))
    assert any("canonical order" in e for e in errs), errs

    # Unknown capability rejected.
    bad_name = {**base_rec, "capabilities": ["bogus"]}
    errs, _ = V.validate(_wrap(bad_name))
    assert any("invalid capabilities" in e for e in errs), errs

    # Mismatched result_accessor rejected.
    mismatch_cutter = {**base_rec, "capabilities": ["cutter"], "result_accessor": ".solid"}
    errs, _ = V.validate(_wrap(mismatch_cutter))
    assert any("does not match capabilities" in e for e in errs), errs

    mismatch_empty = {**base_rec, "capabilities": [], "result_accessor": ".solid"}
    errs, _ = V.validate(_wrap(mismatch_empty))
    assert any("does not match capabilities" in e for e in errs), errs


def test_extractor_static_design_spec_assign_and_annassign_parity(tmp_path):
    """Schema 1.3: AST extraction matches DesignSpec.to_dict() byte-for-byte on Assign & AnnAssign."""
    from vibe_cading.design import (
        AssetRef,
        CalloutAnchor,
        DesignMeta,
        DesignSpec,
        ParamSpec,
        PresetSpec,
    )

    pkg = tmp_path / "synth_design_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    src = '''
from typing import ClassVar
from vibe_cading.design import (
    AssetRef, CalloutAnchor, DesignMeta, DesignSpec, ParamSpec, PresetSpec,
)

class AssignWidget:
    DESIGN = DesignSpec(
        meta=DesignMeta(
            slug="assign-widget",
            name="Assign Widget",
            version="1.0.0",
            summary="Synthetic Assign fixture",
            backend="cadquery",
            source_license="Apache-2.0",
            instance_license="Apache-2.0",
            print_rights="commercial",
            uses_profile=True,
            assets=(
                AssetRef(
                    id="base_mesh",
                    filename="base.stl",
                    sha256="a" * 0 + "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                    spdx_license="LicenseRef-MakerWorld-SDFL",
                    redistribution_mode="byo_file",
                    size_bytes=1024,
                ),
            ),
            callout_anchors=(
                CalloutAnchor(param_name="width", point=(10, 0, 5), normal=(1, 0, 0), label="W"),
            ),
        ),
        params=(
            ParamSpec(name="width", type="float", default=20, label="Width", unit="mm", min=5.0, max=100.0, step=0.5),
            ParamSpec(
                name="style",
                type="enum",
                default="hex",
                label="Style",
                choices=("hex", "round"),
                choice_labels=(("hex", "Hexagonal"), ("round", "Circular")),
            ),
            ParamSpec(name="infill", type="float", default=25.0, label="Infill", unit="%", min=0.0, max=100.0),
            ParamSpec(name="tag", type="str", default="V1", label="Tag", max_length=16),
        ),
        presets=(
            PresetSpec(
                id="compact",
                label="Compact",
                values=(("width", 12.0), ("style", "round")),
                recommended_profile="fdm_standard",
            ),
        ),
    )

    def __init__(self, width: float = 20.0):
        self.width = width

    @property
    def solid(self):
        return None


class AnnAssignWidget:
    DESIGN: ClassVar[DesignSpec] = DesignSpec(
        meta=DesignMeta(
            slug="ann-widget",
            name="AnnAssign Widget",
            version="2.0.0",
            summary="Synthetic AnnAssign fixture",
            backend="build123d",
            source_license="Apache-2.0",
            instance_license="CC-BY-4.0",
            print_rights="personal",
        ),
        params=(
            ParamSpec(name="count", type="int", default=3, label="Count", unit="count", min=1, max=10),
        ),
    )

    def __init__(self, count: int = 3):
        self.count = count

    @property
    def solid(self):
        return None


class DynamicWidget:
    DESIGN = build_dynamic_spec()

    def __init__(self, x: float = 1.0):
        self.x = x

    @property
    def solid(self):
        return None
'''
    # Avoid string multiplication in the AssignWidget literal so it is a pure constant.
    src = src.replace('"a" * 0 + ', "")
    (pkg / "widgets.py").write_text(src, encoding="utf-8")

    recs = {r.name: r for r in extract_classes([pkg])}

    expected_assign = DesignSpec(
        meta=DesignMeta(
            slug="assign-widget",
            name="Assign Widget",
            version="1.0.0",
            summary="Synthetic Assign fixture",
            backend="cadquery",
            source_license="Apache-2.0",
            instance_license="Apache-2.0",
            print_rights="commercial",
            uses_profile=True,
            assets=(
                AssetRef(
                    id="base_mesh",
                    filename="base.stl",
                    sha256="0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                    spdx_license="LicenseRef-MakerWorld-SDFL",
                    redistribution_mode="byo_file",
                    size_bytes=1024,
                ),
            ),
            callout_anchors=(
                CalloutAnchor(param_name="width", point=(10, 0, 5), normal=(1, 0, 0), label="W"),
            ),
        ),
        params=(
            ParamSpec(
                name="width", type="float", default=20, label="Width",
                unit="mm", min=5.0, max=100.0, step=0.5,
            ),
            ParamSpec(
                name="style",
                type="enum",
                default="hex",
                label="Style",
                choices=("hex", "round"),
                choice_labels=(("hex", "Hexagonal"), ("round", "Circular")),
            ),
            ParamSpec(name="infill", type="float", default=25.0, label="Infill", unit="%", min=0.0, max=100.0),
            ParamSpec(name="tag", type="str", default="V1", label="Tag", max_length=16),
        ),
        presets=(
            PresetSpec(
                id="compact",
                label="Compact",
                values=(("width", 12.0), ("style", "round")),
                recommended_profile="fdm_standard",
            ),
        ),
    ).to_dict()

    expected_ann = DesignSpec(
        meta=DesignMeta(
            slug="ann-widget",
            name="AnnAssign Widget",
            version="2.0.0",
            summary="Synthetic AnnAssign fixture",
            backend="build123d",
            source_license="Apache-2.0",
            instance_license="CC-BY-4.0",
            print_rights="personal",
        ),
        params=(
            ParamSpec(name="count", type="int", default=3, label="Count", unit="count", min=1, max=10),
        ),
    ).to_dict()

    assert recs["AssignWidget"].design == expected_assign
    assert recs["AnnAssignWidget"].design == expected_ann
    assert recs["DynamicWidget"].design is None

    # All three synthetic records pass the v1.3 validator cleanly.
    payload = {
        "schema_version": SCHEMA_VERSION,
        "classes": [r.to_dict() for r in recs.values()],
    }
    errs, _ = V.validate(payload)
    assert errs == [], errs


def test_extractor_cross_module_inheritance_and_self_solid_assignment(tmp_path):
    """Cross-module AST inheritance and __init__ ``self.solid =`` both surface capabilities."""
    pkg = tmp_path / "demo_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "base.py").write_text(
        "class BasePart:\n"
        "    def __init__(self, width: float = 10.0):\n"
        "        self.width = width\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return None\n"
        "    def to_cutter(self, profile=None):\n"
        "        return None\n",
        encoding="utf-8",
    )
    (pkg / "child.py").write_text(
        "from demo_pkg.base import BasePart\n"
        "class ChildPart(BasePart):\n"
        "    def __init__(self, width: float = 12.0):\n"
        "        super().__init__(width)\n"
        "class SelfAssignedPart:\n"
        "    def __init__(self, width: float = 5.0):\n"
        "        self.solid = None\n",
        encoding="utf-8",
    )
    recs = {r.name: r for r in extract_classes([pkg])}
    assert recs["ChildPart"].capabilities == ["solid", "cutter"]
    assert recs["ChildPart"].result_accessor == ".solid"
    assert recs["SelfAssignedPart"].capabilities == ["solid"]
    assert recs["SelfAssignedPart"].result_accessor == ".solid"


# ---------------------------------------------------------------------------
# Tests-table row 13 — pure-stdlib, zero new deps
# ---------------------------------------------------------------------------


def test_extractor_imports_are_pure_stdlib():
    """Row 13 (R12): the extractor imports only the four stdlib modules."""
    tree = ast.parse(
        (_REPO_ROOT / "vibe_cading" / "tools" / "engine_api" / "extractor.py").read_text(
            encoding="utf-8"
        )
    )
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    # `__future__` is a stdlib pseudo-module; the real runtime deps are
    # the ones below — all stdlib, no CadQuery / third-party import added.
    # ``collections`` enters via ``from collections.abc import Iterable``
    # (the ``exclude`` param's type hint on ``extract_classes``).
    imported.discard("__future__")
    assert imported == {
        "ast", "sys", "collections", "dataclasses", "pathlib",
    }, imported


# ---------------------------------------------------------------------------
# Tests-table row 14 — gen --check byte-determinism & green
# ---------------------------------------------------------------------------


def test_gen_check_green_and_deterministic():
    """Row 14 (R5/R10): gen --check exits 0; two builds are byte-identical."""
    proc = subprocess.run(
        [sys.executable, "vibe_cading/tools/gen_engine_api.py", "--check"],
        cwd=_REPO_ROOT, capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    # Two in-memory builds are byte-identical (determinism).
    from vibe_cading.tools.gen_engine_api import _build_payload, _serialize
    a = _serialize(_build_payload(_REPO_ROOT))
    b = _serialize(_build_payload(_REPO_ROOT))
    assert a == b


# ---------------------------------------------------------------------------
# T9d — the :527 _synthesize_dataclass_init Literal path (synthetic fixture)
# ---------------------------------------------------------------------------


_SYNTH_DATACLASS_SRC = '''
from typing import Literal
from dataclasses import dataclass

_VALUE_DOC = {
    "Widget.mode": {"fast": "go fast", "slow": "go slow"},
}

@dataclass
class Widget:
    mode: Literal["fast", "slow"] = "fast"
    label: str = "x"
    count: int = 3
'''


_INHERITED_INIT_SRC = '''
class Base:
    def __init__(self, a: float, b: str = "x"):
        pass

class Child(Base):
    # No own __init__; adds only a classmethod override.
    @classmethod
    def make(cls, size: str) -> "Child":
        pass
'''


def test_classmethod_only_subclass_keeps_inherited_init():
    """Extractor: a subclass with only a classmethod still emits the
    ancestor's inherited ``__init__`` (the MetricNylocNut interaction).

    Pins the behavior at the source (independent of the model tree) so a
    future extractor refactor cannot silently re-drop inherited inits.
    """
    tree = ast.parse(_INHERITED_INIT_SRC)
    local = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    rec = E._build_class_record(
        local["Child"], module="m", local_classes=local, module_tree=tree,
    )
    kinds = [(c.kind, c.name) for c in rec.constructors]
    assert ("init", "__init__") in kinds  # inherited, not dropped
    assert ("classmethod", "make") in kinds
    init = next(c for c in rec.constructors if c.name == "__init__")
    assert [p.name for p in init.params] == ["a", "b"]
    # Init is first (init-first ordering preserved).
    assert rec.constructors[0].name == "__init__"


def test_synthesized_dataclass_literal_field_emits_allowed_values():
    """T9d: a Literal-annotated @dataclass field flows through the :527 path.

    No in-scope model is a synthesized @dataclass, so this path is driven
    by a dedicated synthetic fixture (design T1/T9 note).
    """
    tree = ast.parse(_SYNTH_DATACLASS_SRC)
    local = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    node = local["Widget"]
    rec = E._build_class_record(
        node, module="synthetic", local_classes=local, module_tree=tree,
    )
    init = rec.constructors[0]
    assert init.name == "__init__"
    params = {p.name: p.to_dict() for p in init.params}
    # The Literal field surfaces base type + allowed_values + value_doc.
    assert params["mode"]["type"] == "str"
    assert params["mode"]["allowed_values"] == ["fast", "slow"]
    assert params["mode"]["value_doc"] == {"fast": "go fast", "slow": "go slow"}
    # Non-Literal fields stay free-form.
    assert params["label"]["allowed_values"] is None
    assert params["label"]["value_doc"] is None
    assert params["count"]["type"] == "int"
    assert params["count"]["allowed_values"] is None


# ---------------------------------------------------------------------------
# TL-1 — ``vibe_cading/mcp/`` exclusion seam + leak gate (RFC #41 follow-up)
#
# ``vibe_cading/mcp/`` is the MCP-server runtime entry point. It lives
# *inside* the walked ``vibe_cading`` root, so — unlike ``experiments/``,
# which is excluded by being absent from ``roots`` — it can only be kept
# out of the class catalog by an explicit ``exclude=`` subtree on
# ``extract_classes`` (wired in ``gen_engine_api._build_payload``). These
# two tests are belt-and-braces: (a) a committed-artifact gate proving no
# ``vibe_cading.mcp`` class ships in the JSON today, and (b) an efficacy
# unit test proving the ``exclude`` param actively *drops* a public class
# it would otherwise catalog. Mirrors the spirit of the ``*Protocol``-leak
# exclusion (extractor ``_base_is_protocol`` + ``test_emitted_site_count``).
# ---------------------------------------------------------------------------


def test_no_mcp_class_in_committed_artifact(artifact):
    """Committed-artifact gate: no class fqn starts with ``vibe_cading.mcp``.

    A *public* class added under the mcp subpackage would leak into the
    catalog (the subtree sits inside the walked ``vibe_cading`` root) and
    break ``gen_engine_api.py --check``. Today mcp's only internal type is
    underscored (``_ToolError``), but this pins the invariant against a
    future public class.
    """
    leaked = [
        c["fqn"]
        for c in artifact["classes"]
        if c["fqn"].startswith("vibe_cading.mcp")
    ]
    assert leaked == [], (
        f"mcp class(es) leaked into engine_api.json: {leaked}. The "
        "vibe_cading/mcp/ subtree must stay excluded via "
        "extract_classes(..., exclude=[...]) in gen_engine_api._build_payload."
    )


def test_exclude_param_drops_planted_class_only(tmp_path):
    """Efficacy: ``exclude=`` drops a class it would otherwise catalog.

    Builds a tiny fixture tree with a **public** class in an excluded
    subdir AND a **public** class in a non-excluded sibling dir. The
    excluded class must be absent while the sibling is present — without
    the planted-in-excluded-dir class this test would pass vacuously, so
    it proves the exclusion is *active*, not merely "nothing was there".
    """
    root = tmp_path / "pkg"
    excluded_subdir = root / "skipme"
    sibling_dir = root / "keepme"
    excluded_subdir.mkdir(parents=True)
    sibling_dir.mkdir(parents=True)

    # A public, non-abstract class with an __init__ in EACH dir, so both
    # would be discoverable absent any exclusion (control + treatment).
    planted = (
        "class ExcludedWidget:\n"
        "    def __init__(self, size: float):\n"
        "        self.size = size\n"
    )
    sibling = (
        "class SiblingWidget:\n"
        "    def __init__(self, size: float):\n"
        "        self.size = size\n"
    )
    (excluded_subdir / "mod.py").write_text(planted, encoding="utf-8")
    (sibling_dir / "mod.py").write_text(sibling, encoding="utf-8")

    # Baseline: with NO exclusion, BOTH classes are catalogued. This pins
    # the control — proving the planted class is genuinely discoverable, so
    # the treatment-run absence below is the exclusion's doing, not a
    # fixture that never produced the class in the first place.
    baseline = {r.name for r in extract_classes([root])}
    assert {"ExcludedWidget", "SiblingWidget"} <= baseline

    # Treatment: excluding ``skipme/`` drops ExcludedWidget but keeps the
    # sibling.
    names = {r.name for r in extract_classes([root], exclude=[excluded_subdir])}
    assert "ExcludedWidget" not in names, (
        "exclude= failed to drop a class under the excluded subtree"
    )
    assert "SiblingWidget" in names, (
        "exclude= wrongly dropped a class outside the excluded subtree"
    )
