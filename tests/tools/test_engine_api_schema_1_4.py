# SPDX-License-Identifier: Apache-2.0

"""Dedicated tests for ``engine_api.json`` Schema 1.4.

Covers:
* ``assembly`` capability detection and ``".assembly_pieces()"`` accessor fallback;
* pure-AST ``assembly_members`` extraction (ignoring specs/cutters, ``demo()``,
  and base-class non-overridden calls);
* declarative module-level ``_API_RELATIONS`` parsing, FQN normalization,
  package re-export resolution, and strict ``ValueError`` error handling;
* Pass-3 automatic graph inversion (assembly -> member & co-members),
  symmetric ``related_classes`` closure, self/member disjointness, and sorting;
* strict ``validate_engine_api.py`` enforcement on all Schema 1.4 invariants;
* committed artifact verification across all 6 assemblies and seeded kits; and
* MCP ``query_engine_class`` returning full Schema 1.4 records verbatim.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from vibe_cading.tools.engine_api.extractor import (  # noqa: E402
    SCHEMA_VERSION,
    extract_classes,
)
import vibe_cading.tools.validate_engine_api as V  # noqa: E402


@pytest.fixture(scope="module")
def artifact() -> dict:
    """The committed ``vibe_cading/engine_api.json`` payload."""
    return json.loads(
        (_REPO_ROOT / "vibe_cading" / "engine_api.json").read_text(encoding="utf-8")
    )


@pytest.fixture(scope="module")
def by_name(artifact: dict) -> dict[str, dict]:
    """Index committed class records by short name."""
    return {rec["name"]: rec for rec in artifact["classes"]}


# ---------------------------------------------------------------------------
# Committed artifact verification (all 6 assemblies + seeded kits)
# ---------------------------------------------------------------------------


def test_all_six_assemblies_detected_with_solid_accessor(artifact):
    """All shipped multi-part assemblies carry ``'assembly'`` and ``'.solid'`` accessor."""
    expected_assemblies = {
        "TimingBeltDrive",
        "TechnicBeltDrive",
        "RcWheel",
        "ModularRcWheel",
        "ServoMountAssembly",
        "Injs2065ServoMountAssembly",
        "ServoSaverKit",
        "Motor540MountAssembly",
        "Motor540MountKit",
        "PrintInPlaceHinge",
        "HingedStorageBox",
        "ElectronicsEnclosure",
        "PlanetaryGearbox",
        "FoldableFoosball",
        "PillowBlockMount",
        "DeviceStand",
        "ThreadedContainer",
        "DeskClampHook",
    }
    actual_assemblies = {
        rec["name"]
        for rec in artifact["classes"]
        if "assembly" in rec["capabilities"]
    }
    assert actual_assemblies == expected_assemblies

    for rec in artifact["classes"]:
        if rec["name"] in expected_assemblies:
            assert rec["capabilities"] == ["solid", "assembly"], rec["fqn"]
            assert rec["result_accessor"] == ".solid", rec["fqn"]


def test_non_assemblies_do_not_carry_assembly_capability(by_name):
    """Fused deliverables, gauges, standalone pulleys, and monolithic bins stay non-assemblies."""
    for cls_name in (
        "HexHubWithBearing",
        "AxleHexHubAdapter",
        "ProfileCalibrationGauge",
        "TimingPulley",
        "TechnicDiffTimingPulley",
        "GridfinityBin",
        "ShaftCoupler",
    ):
        rec = by_name[cls_name]
        assert "assembly" not in rec["capabilities"], cls_name
        assert rec["assembly_members"] == [], cls_name


def test_assembly_members_for_all_six_assemblies(by_name):
    """Verify exact ordered ``assembly_members`` FQNs on every shipped assembly."""
    assert by_name["RcWheel"]["assembly_members"] == [
        "vibe_cading.rc.wheels.rim.WheelRim",
        "vibe_cading.rc.wheels.hub.WheelHub",
    ]
    assert by_name["ModularRcWheel"]["assembly_members"] == [
        "vibe_cading.rc.wheels.core.WheelCore",
        "vibe_cading.rc.wheels.hub.WheelHub",
        "vibe_cading.rc.wheels.faces.mesh.MeshFaceplate",
        "vibe_cading.rc.wheels.faces.monster_beetle.MonsterBeetleFaceplate",
    ]
    assert by_name["TimingBeltDrive"]["assembly_members"] == [
        "vibe_cading.mechanical.belts.pulley.TimingPulley",
        "vibe_cading.mechanical.belts.belt.TimingBelt",
    ]
    assert by_name["TechnicBeltDrive"]["assembly_members"] == [
        "vibe_cading.lego.belts.pulley.TechnicTimingPulley",
        "vibe_cading.lego.belts.belt.TechnicTimingBelt",
    ]
    # Must NOT pull base non-Technic members into TechnicBeltDrive.
    assert "vibe_cading.mechanical.belts.pulley.TimingPulley" not in (
        by_name["TechnicBeltDrive"]["assembly_members"]
    )
    assert "vibe_cading.mechanical.belts.belt.TimingBelt" not in (
        by_name["TechnicBeltDrive"]["assembly_members"]
    )
    assert by_name["ServoMountAssembly"]["assembly_members"] == [
        "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountBase",
        "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountClamp",
    ]
    assert by_name["Injs2065ServoMountAssembly"]["assembly_members"] == [
        "vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountBase",
        "vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountClamp",
    ]
    assert by_name["ServoSaverKit"]["assembly_members"] == [
        "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountBase",
        "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountClamp",
        "vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountBase",
        "vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountClamp",
        "vibe_cading.lego_adapters.servos.shaft_crown.ShaftCrown",
        "vibe_cading.lego_adapters.servos.shaft_body.ShaftBody",
        "vibe_cading.lego_adapters.servos.spring_seat_washer.SpringSeatWasher",
    ]
    assert by_name["Motor540MountAssembly"]["assembly_members"] == [
        "vibe_cading.lego_adapters.motors.motor_540_mount.Motor540RearPlate",
        "vibe_cading.lego_adapters.motors.motor_540_mount.Motor540FrontNose",
    ]
    assert by_name["Motor540MountKit"]["assembly_members"] == [
        "vibe_cading.lego_adapters.motors.motor_540_mount.Motor540RearPlate",
        "vibe_cading.lego_adapters.motors.motor_540_mount.Motor540FrontNose",
        "vibe_cading.lego_adapters.motors.motor_540_couplers.Motor540HexCoupler",
        "vibe_cading.lego_adapters.motors.motor_540_couplers.Motor540AxleCoupler",
        "vibe_cading.lego_adapters.motors.mod1_hex_gear.Mod1HexGear",
    ]
    assert by_name["PrintInPlaceHinge"]["assembly_members"] == []
    assert by_name["HingedStorageBox"]["assembly_members"] == []
    assert by_name["DeviceStand"]["assembly_members"] == []
    assert by_name["PlanetaryGearbox"]["assembly_members"] == [
        "vibe_cading.mechanical.gears.ring.InternalRingGear",
    ]
    assert by_name["PillowBlockMount"]["assembly_members"] == [
        "vibe_cading.mechanical.bearings.bearing.Bearing",
    ]


def test_schema_1_4_key_order_immediately_after_design(artifact):
    """Always-present Schema 1.4 keys appear immediately after ``design``."""
    for rec in artifact["classes"]:
        keys = list(rec.keys())
        idx = keys.index("design")
        assert keys[idx + 1:idx + 4] == [
            "assembly_members",
            "related_classes",
            "mating_plane",
        ], rec["fqn"]


def test_committed_graph_symmetry_and_disjointness(artifact):
    """Every ``related_classes`` edge is backed by a reverse relation or membership."""
    by_fqn = {rec["fqn"]: rec for rec in artifact["classes"]}
    for fqn, rec in by_fqn.items():
        members = set(rec["assembly_members"])
        related = set(rec["related_classes"])
        assert fqn not in members
        assert fqn not in related
        assert members.isdisjoint(related)
        assert rec["related_classes"] == sorted(rec["related_classes"])

        for m in members:
            assert fqn in by_fqn[m]["related_classes"], f"missing inverse {m} -> {fqn}"
            for co in members:
                if co != m:
                    assert co in by_fqn[m]["related_classes"], f"missing co-member {m} -> {co}"

        for rel in related:
            peer = by_fqn[rel]
            assert (
                fqn in peer["related_classes"] or fqn in peer["assembly_members"]
            ), f"asymmetric edge {fqn} -> {rel}"


def test_seeded_kits_relations_and_mating_planes(by_name):
    """Spot-check seeded kits: RC wheels, belts/diff, servo mount/saver, PoweredUp, hinge, fused hubs."""
    # RC wheels
    assert "vibe_cading.rc.wheels.hub.WheelHub" in by_name["WheelRim"]["related_classes"]
    assert "vibe_cading.rc.wheels.assembly.RcWheel" in by_name["WheelRim"]["related_classes"]
    assert "vibe_cading.rc.wheels.core.WheelCore" in by_name["WheelRim"]["related_classes"]
    assert by_name["WheelRim"]["mating_plane"] is not None
    assert "Z=0" in by_name["WheelRim"]["mating_plane"]
    assert "vibe_cading.rc.wheels.modular_assembly.ModularRcWheel" in (
        by_name["RcWheel"]["related_classes"]
    )
    assert "vibe_cading.rc.wheels.faces.mesh.MeshFaceplate" in (
        by_name["WheelCore"]["related_classes"]
    )

    # Belts & 65414 diff coupler
    assert "vibe_cading.lego.cutters.technic_diff_65414_coupler.TechnicDiff65414Coupler" in (
        by_name["TechnicDiffTimingPulley"]["related_classes"]
    )
    assert "vibe_cading.lego.belts.diff_pulley.TechnicDiffTimingPulley" in (
        by_name["TechnicDiff65414Coupler"]["related_classes"]
    )
    assert by_name["TimingPulley"]["mating_plane"] is not None
    assert by_name["TimingBelt"]["mating_plane"] is not None

    # Servo mounts & 3-lobe servo saver
    assert "vibe_cading.rc.servo.sg90.Sg90Servo" in (
        by_name["ServoMountAssembly"]["related_classes"]
    )
    assert "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountClamp" in (
        by_name["ServoMountBase"]["related_classes"]
    )
    assert "vibe_cading.rc.servo.injs2065.Injs2065Servo" in (
        by_name["Injs2065ServoMountAssembly"]["related_classes"]
    )
    assert "vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountClamp" in (
        by_name["Injs2065ServoMountBase"]["related_classes"]
    )
    for saver_cls in ("ShaftCrown", "ShaftBody", "SpringSeatWasher"):
        assert by_name[saver_cls]["mating_plane"] is not None
        assert "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountBase" in (
            by_name[saver_cls]["related_classes"]
        )
        assert "vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountBase" in (
            by_name[saver_cls]["related_classes"]
        )
    assert "vibe_cading.lego_adapters.servos.shaft_body.ShaftBody" in (
        by_name["ShaftCrown"]["related_classes"]
    )
    assert "vibe_cading.lego_adapters.servos.spring_seat_washer.SpringSeatWasher" in (
        by_name["ShaftCrown"]["related_classes"]
    )
    assert by_name["ServoSaverKit"]["mating_plane"] is not None
    assert "Z=0" in by_name["ServoSaverKit"]["mating_plane"]
    assert "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountAssembly" in (
        by_name["ServoSaverKit"]["related_classes"]
    )
    assert "vibe_cading.lego_adapters.servos.injs2065.servo_mount.Injs2065ServoMountAssembly" in (
        by_name["ServoSaverKit"]["related_classes"]
    )
    assert "vibe_cading.lego_adapters.servos.shaft_with_saver.ServoSaverKit" in (
        by_name["ShaftCrown"]["related_classes"]
    )

    # PoweredUp hub 4-way clique
    pu_names = [
        "PoweredUpHubHousing",
        "PoweredUpHubCover",
        "PoweredUpHubBatteryTray",
        "PoweredUpHubBatteryTrayCap",
    ]
    for a in pu_names:
        assert by_name[a]["mating_plane"] is not None
        for b in pu_names:
            if a != b:
                assert by_name[b]["fqn"] in by_name[a]["related_classes"]

    # PrintInPlaceHinge & HingedStorageBox & MountingBracket
    assert by_name["PrintInPlaceHinge"]["mating_plane"] is not None
    assert "knuckle_diameter" in by_name["PrintInPlaceHinge"]["mating_plane"]
    assert by_name["HingedStorageBox"]["mating_plane"] is not None
    assert "open_angle=180" in by_name["HingedStorageBox"]["mating_plane"]
    assert "vibe_cading.mechanical.hinge.PrintInPlaceHinge" in (
        by_name["HingedStorageBox"]["related_classes"]
    )
    assert by_name["MountingBracket"]["mating_plane"] is not None
    assert "Z=0" in by_name["MountingBracket"]["mating_plane"]

    # PillowBlockMount & Bearing & StepperMotorMount
    assert by_name["PillowBlockMount"]["mating_plane"] is not None
    assert "Z=0" in by_name["PillowBlockMount"]["mating_plane"]
    assert "vibe_cading.mechanical.bearings.pillow_block.PillowBlockMount" in (
        by_name["Bearing"]["related_classes"]
    )
    assert by_name["StepperMotorMount"]["mating_plane"] is not None
    assert "Z=0" in by_name["StepperMotorMount"]["mating_plane"]
    assert "vibe_cading.mechanical.mounts.mounting_bracket.MountingBracket" in (
        by_name["StepperMotorMount"]["related_classes"]
    )

    # ShaftCoupler & DeviceStand
    assert by_name["ShaftCoupler"]["mating_plane"] is not None
    assert "Z=0" in by_name["ShaftCoupler"]["mating_plane"]
    assert "vibe_cading.mechanical.holes.CaptiveNutPocket" in (
        by_name["ShaftCoupler"]["related_classes"]
    )
    assert "vibe_cading.mechanical.holes.ClearanceHole" in (
        by_name["ShaftCoupler"]["related_classes"]
    )
    assert by_name["DeviceStand"]["mating_plane"] is not None
    assert "Z=0" in by_name["DeviceStand"]["mating_plane"]
    assert "vibe_cading.mechanical.hinge.PrintInPlaceHinge" in (
        by_name["DeviceStand"]["related_classes"]
    )

    # ThreadedContainer & DeskClampHook
    assert by_name["ThreadedContainer"]["mating_plane"] is not None
    assert "Z=0" in by_name["ThreadedContainer"]["mating_plane"]
    assert "vibe_cading.mechanical.threads.thread.ScrewThread" in (
        by_name["ThreadedContainer"]["related_classes"]
    )
    assert by_name["DeskClampHook"]["mating_plane"] is not None
    assert "Z=0" in by_name["DeskClampHook"]["mating_plane"]
    assert "vibe_cading.mechanical.enclosures.cable_clip.CableClip" in (
        by_name["DeskClampHook"]["related_classes"]
    )

    # PlanetaryGearbox & InternalRingGear
    assert by_name["PlanetaryGearbox"]["mating_plane"] is not None
    assert "Z=0" in by_name["PlanetaryGearbox"]["mating_plane"]
    assert "vibe_cading.mechanical.gears.spur.SpurGear" in (
        by_name["PlanetaryGearbox"]["related_classes"]
    )
    assert by_name["InternalRingGear"]["mating_plane"] is not None
    assert "vibe_cading.mechanical.gears.planetary.PlanetaryGearbox" in (
        by_name["InternalRingGear"]["related_classes"]
    )

    # Fused RC/Lego adapters
    assert "vibe_cading.rc.hex_hub_bearing.hex_hub_nut.HexHubNut" in (
        by_name["HexHubWithBearing"]["related_classes"]
    )
    assert "vibe_cading.rc.hex_hub_bearing.bearing_hex_housing.BearingHexHousing" in (
        by_name["HexHubWithBearing"]["related_classes"]
    )
    assert "vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing.HexHubWithBearing" in (
        by_name["HexHubNut"]["related_classes"]
    )
    assert "vibe_cading.lego_adapters.axle_hex_hub.compression_collet.AxleCompressionCollet" in (
        by_name["AxleHexHubAdapter"]["related_classes"]
    )
    assert "vibe_cading.lego_adapters.axle_hex_hub.hex_insert_hub.HexInsertHub" in (
        by_name["AxleHexHubAdapter"]["related_classes"]
    )
    assert "vibe_cading.lego_adapters.axle_hex_hub.axle_hex_hub_adapter.AxleHexHubAdapter" in (
        by_name["HexInsertHub"]["related_classes"]
    )


# ---------------------------------------------------------------------------
# MCP query_engine_class integration
# ---------------------------------------------------------------------------


def test_mcp_query_engine_class_wheel_rim_returns_schema_1_4_fields():
    """``query_engine_class('WheelRim')`` returns Schema 1.4 fields verbatim."""
    from vibe_cading.mcp.tools import query_engine_class

    res = query_engine_class({"class_key": "WheelRim"})
    assert res["engine_api_schema_version"] == "1.4"
    cls = res["class"]
    assert cls["assembly_members"] == []
    assert "vibe_cading.rc.wheels.hub.WheelHub" in cls["related_classes"]
    assert "vibe_cading.rc.wheels.assembly.RcWheel" in cls["related_classes"]
    assert isinstance(cls["mating_plane"], str)
    assert "Z=0" in cls["mating_plane"]


def test_mcp_query_engine_class_assembly_returns_members():
    """``query_engine_class('RcWheel')`` exposes ``assembly`` capability & members."""
    from vibe_cading.mcp.tools import query_engine_class

    res = query_engine_class({"class_key": "RcWheel"})
    cls = res["class"]
    assert cls["capabilities"] == ["solid", "assembly"]
    assert cls["result_accessor"] == ".solid"
    assert cls["assembly_members"] == [
        "vibe_cading.rc.wheels.rim.WheelRim",
        "vibe_cading.rc.wheels.hub.WheelHub",
    ]
    assert "vibe_cading.rc.wheels.modular_assembly.ModularRcWheel" in cls["related_classes"]
    assert set(cls["assembly_members"]).isdisjoint(set(cls["related_classes"]))


# ---------------------------------------------------------------------------
# Extractor AST detection, graph inversion, symmetry, and _API_RELATIONS errors
# ---------------------------------------------------------------------------


def test_extractor_assembly_only_accessor_inheritance_and_ast_filters(tmp_path):
    """AST detection: assembly-only accessor, subclass isolation, non-geometry & demo filtering."""
    pkg = tmp_path / "synth_asm"
    sub = pkg / "parts"
    sub.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (sub / "__init__.py").write_text(
        "from synth_asm.parts.pieces import PartA, PartB, SubPartC\n",
        encoding="utf-8",
    )
    (sub / "pieces.py").write_text(
        "class SpecCarrier:\n"
        "    def __init__(self, x: float = 1.0):\n"
        "        self.x = x\n"
        "\n"
        "class HoleCutter:\n"
        "    def __init__(self, d: float = 3.0):\n"
        "        self.d = d\n"
        "    def to_cutter(self, profile=None):\n"
        "        return None\n"
        "\n"
        "class PartA:\n"
        "    def __init__(self, w: float = 10.0):\n"
        "        self.w = w\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return None\n"
        "\n"
        "class PartB:\n"
        "    def __init__(self, w: float = 10.0):\n"
        "        self.w = w\n"
        "    @classmethod\n"
        "    def create(cls, w: float = 10.0):\n"
        "        return cls(w)\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return None\n"
        "\n"
        "class SubPartC:\n"
        "    def __init__(self, w: float = 10.0):\n"
        "        self.w = w\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return None\n"
        "\n"
        "class DemoOnlyPart:\n"
        "    def __init__(self):\n"
        "        pass\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return None\n",
        encoding="utf-8",
    )
    (pkg / "assemblies.py").write_text(
        "from abc import ABC, abstractmethod\n"
        "from synth_asm.parts import PartA, PartB, SubPartC\n"
        "from synth_asm.parts.pieces import SpecCarrier, HoleCutter, DemoOnlyPart\n"
        "\n"
        "class AbstractAsm(ABC):\n"
        "    @abstractmethod\n"
        "    def assembly_pieces(self):\n"
        "        ...\n"
        "\n"
        "class AssemblyOnly:\n"
        "    def __init__(self):\n"
        "        self.spec = SpecCarrier()\n"
        "        self.cutter = HoleCutter()\n"
        "        self.a = PartA()\n"
        "        self.b = PartB.create()\n"
        "    def assembly_pieces(self):\n"
        "        return []\n"
        "    @classmethod\n"
        "    def demo(cls):\n"
        "        return DemoOnlyPart()\n"
        "\n"
        "class DerivedAsm(AssemblyOnly):\n"
        "    @classmethod\n"
        "    def make(cls):\n"
        "        self_part = SubPartC()\n"
        "        return self_part\n"
        "\n"
        "class PlainChildOfAbstract(AbstractAsm):\n"
        "    def __init__(self, x: float = 1.0):\n"
        "        self.x = x\n"
        "    @property\n"
        "    def solid(self):\n"
        "        return None\n",
        encoding="utf-8",
    )

    recs = {r.name: r for r in extract_classes([pkg])}

    # Assembly-only gets capabilities=["assembly"] and accessor=".assembly_pieces()".
    asm = recs["AssemblyOnly"]
    assert asm.capabilities == ["assembly"]
    assert asm.result_accessor == ".assembly_pieces()"
    # Resolves package re-export & classmethod factory, excludes SpecCarrier, HoleCutter, DemoOnlyPart.
    assert asm.assembly_members == [
        "synth_asm.parts.pieces.PartA",
        "synth_asm.parts.pieces.PartB",
    ]

    # DerivedAsm inherits assembly capability across bases, but ONLY inspects own methods.
    derived = recs["DerivedAsm"]
    assert derived.capabilities == ["assembly"]
    assert derived.result_accessor == ".assembly_pieces()"
    assert derived.assembly_members == ["synth_asm.parts.pieces.SubPartC"]

    # Abstract @abstractmethod assembly_pieces does not mark PlainChildOfAbstract as assembly.
    plain = recs["PlainChildOfAbstract"]
    assert plain.capabilities == ["solid"]
    assert plain.result_accessor == ".solid"
    assert plain.assembly_members == []

    # Auto-inverted edges on PartA and PartB.
    assert recs["PartA"].related_classes == [
        "synth_asm.assemblies.AssemblyOnly",
        "synth_asm.parts.pieces.PartB",
    ]
    assert recs["PartB"].related_classes == [
        "synth_asm.assemblies.AssemblyOnly",
        "synth_asm.parts.pieces.PartA",
    ]
    assert recs["DemoOnlyPart"].related_classes == []

    # Resulting payload validates clean against Schema 1.4.
    payload = {
        "schema_version": SCHEMA_VERSION,
        "classes": [r.to_dict() for r in recs.values()],
    }
    errs, _ = V.validate(payload)
    assert errs == [], errs


def test_extractor_graph_inversion_symmetry_override_and_disjointness(tmp_path):
    """Declarative override, symmetry, self-filtering, and member/related disjointness."""
    pkg = tmp_path / "synth_rel"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "kit.py").write_text(
        "_API_RELATIONS = {\n"
        "    'Asm': {\n"
        "        'assembly_members': ['MemberB', 'MemberA'],\n"
        "        'related_classes': ['Asm', 'MemberA', 'Sibling'],\n"
        "        'mating_plane': 'Z=0 datum',\n"
        "    },\n"
        "    'EmptyAsm': {\n"
        "        'assembly_members': [],\n"
        "    },\n"
        "    'MemberA': {\n"
        "        'related_classes': ['Companion'],\n"
        "    },\n"
        "}\n"
        "\n"
        "class MemberA:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "\n"
        "class MemberB:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "\n"
        "class Sibling:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "\n"
        "class Companion:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "\n"
        "class Asm:\n"
        "    def __init__(self):\n"
        "        self.a = MemberA()\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "    def assembly_pieces(self): return []\n"
        "\n"
        "class EmptyAsm:\n"
        "    def __init__(self):\n"
        "        self.a = MemberA()\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "    def assembly_pieces(self): return []\n",
        encoding="utf-8",
    )

    recs = {r.name: r for r in extract_classes([pkg])}
    # Declaration order preserved for assembly_members.
    assert recs["Asm"].assembly_members == [
        "synth_rel.kit.MemberB",
        "synth_rel.kit.MemberA",
    ]
    # Self and own assembly_members stripped from Asm.related_classes.
    assert recs["Asm"].related_classes == ["synth_rel.kit.Sibling"]
    assert recs["Asm"].mating_plane == "Z=0 datum"

    # Explicit empty assembly_members overrides AST auto-detection.
    assert recs["EmptyAsm"].assembly_members == []

    # Symmetry from Asm -> Sibling and MemberA -> Companion.
    assert recs["Sibling"].related_classes == ["synth_rel.kit.Asm"]
    assert recs["Companion"].related_classes == ["synth_rel.kit.MemberA"]
    assert recs["MemberA"].related_classes == [
        "synth_rel.kit.Asm",
        "synth_rel.kit.Companion",
        "synth_rel.kit.MemberB",
    ]


@pytest.mark.parametrize(
    ("relations_src", "expected_substr"),
    [
        ("_API_RELATIONS = []", "must be assigned a dict literal"),
        (
            "_API_RELATIONS = {'PartA': {'mating_plane': 'Z=0'}}\n"
            "_API_RELATIONS = {'PartB': {'mating_plane': 'Z=0'}}",
            "multiple _API_RELATIONS",
        ),
        ("_API_RELATIONS = {123: {'mating_plane': 'Z=0'}}", "non-empty constant strings"),
        ("_API_RELATIONS = {'PartA': 'not_a_dict'}", "must be a dict literal"),
        ("_API_RELATIONS = {'PartA': {'unknown_key': []}}", "unknown _API_RELATIONS"),
        ("_API_RELATIONS = {'PartA': {'related_classes': 'PartB'}}", "list or tuple literal"),
        ("_API_RELATIONS = {'PartA': {'related_classes': [123]}}", "non-empty constant strings"),
        ("_API_RELATIONS = {'PartA': {'mating_plane': '   '}}", "non-empty constant string"),
        ("_API_RELATIONS = {'PartA': {'mating_plane': None}}", "non-empty constant string"),
        ("_API_RELATIONS = {'Ghost': {'mating_plane': 'Z=0'}}", "does not match any discovered class"),
        ("_API_RELATIONS = {'PartA': {'related_classes': ['NoSuchClass']}}", "unresolved"),
        (
            "_API_RELATIONS = {'PartA': {'assembly_members': ['PartB']}}",
            "non-assembly class",
        ),
        (
            "_API_RELATIONS = {'Asm': {'assembly_members': ['Asm']}}",
            "must not reference itself",
        ),
    ],
)
def test_extractor_api_relations_rejects_malformed_declarations(
    tmp_path, relations_src, expected_substr
):
    """Malformed ``_API_RELATIONS`` entries fail loudly with ``ValueError``."""
    pkg = tmp_path / "bad_rel"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod.py").write_text(
        f"{relations_src}\n"
        "class PartA:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "class PartB:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "class Asm:\n"
        "    def __init__(self): pass\n"
        "    def assembly_pieces(self): return []\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=expected_substr):
        extract_classes([pkg])


def test_extractor_api_relations_rejects_ambiguous_short_name(tmp_path):
    """Ambiguous short class name in ``_API_RELATIONS`` raises ``ValueError``."""
    pkg = tmp_path / "ambig_pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "a.py").write_text(
        "class Dup:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n",
        encoding="utf-8",
    )
    (pkg / "b.py").write_text(
        "class Dup:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n",
        encoding="utf-8",
    )
    (pkg / "c.py").write_text(
        "_API_RELATIONS = {'Owner': {'related_classes': ['Dup']}}\n"
        "class Owner:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ambiguous"):
        extract_classes([pkg])


# ---------------------------------------------------------------------------
# Strict validator enforcement for Schema 1.4
# ---------------------------------------------------------------------------


def _make_record(name: str, **overrides) -> dict:
    rec = {
        "module": "m",
        "name": name,
        "fqn": f"m.{name}",
        "doc": None,
        "constructors": [{"kind": "init", "name": "__init__", "doc": None, "params": []}],
        "result_accessor": ".solid",
        "capabilities": ["solid"],
        "design": None,
        "assembly_members": [],
        "related_classes": [],
        "mating_plane": None,
    }
    rec.update(overrides)
    return rec


def _wrap(*records: dict) -> dict:
    return {"schema_version": SCHEMA_VERSION, "classes": list(records)}


def test_validator_accepts_assembly_only_and_rejects_accessor_mismatch():
    """Assembly-only class validates with ``.assembly_pieces()`` and rejects mismatches."""
    asm_only = _make_record(
        "AsmOnly",
        capabilities=["assembly"],
        result_accessor=".assembly_pieces()",
        assembly_members=["m.Part"],
    )
    part = _make_record("Part", related_classes=["m.AsmOnly"])
    errs, null_acc = V.validate(_wrap(asm_only, part))
    assert errs == [], errs
    assert null_acc == []

    bad_accessor = _make_record(
        "AsmOnly",
        capabilities=["assembly"],
        result_accessor=".solid",
    )
    errs, _ = V.validate(_wrap(bad_accessor))
    assert any("does not match capabilities" in e for e in errs), errs

    bad_solid_asm = _make_record(
        "SolidAsm",
        capabilities=["solid", "assembly"],
        result_accessor=".assembly_pieces()",
    )
    errs, _ = V.validate(_wrap(bad_solid_asm))
    assert any("does not match capabilities" in e for e in errs), errs


def test_validator_rejects_missing_schema_1_4_keys():
    """Missing any of the 3 Schema 1.4 fields fails validation."""
    for key in ("assembly_members", "related_classes", "mating_plane"):
        rec = _make_record("C")
        del rec[key]
        errs, _ = V.validate(_wrap(rec))
        assert any(f"missing '{key}'" in e for e in errs), (key, errs)


def test_validator_rejects_bad_assembly_members():
    """Validator enforces non-assembly empty rule, FQN existence, dedup, no self."""
    part = _make_record("Part")

    # Non-empty assembly_members on a non-assembly class.
    non_asm = _make_record("NonAsm", assembly_members=["m.Part"])
    errs, _ = V.validate(_wrap(non_asm, part))
    assert any("must be empty when 'assembly' is not in capabilities" in e for e in errs), errs

    # Unknown FQN in assembly_members.
    unknown_mem = _make_record(
        "Asm",
        capabilities=["solid", "assembly"],
        assembly_members=["m.Ghost"],
    )
    errs, _ = V.validate(_wrap(unknown_mem))
    assert any("unknown FQN(s) in 'assembly_members'" in e for e in errs), errs

    # Duplicate entries in assembly_members.
    dup_mem = _make_record(
        "Asm",
        capabilities=["solid", "assembly"],
        assembly_members=["m.Part", "m.Part"],
    )
    errs, _ = V.validate(_wrap(dup_mem, part))
    assert any("duplicate entries in 'assembly_members'" in e for e in errs), errs

    # Self-reference in assembly_members.
    self_mem = _make_record(
        "Asm",
        capabilities=["solid", "assembly"],
        assembly_members=["m.Asm"],
    )
    errs, _ = V.validate(_wrap(self_mem))
    assert any("'assembly_members' must not contain self-reference" in e for e in errs), errs


def test_validator_rejects_bad_related_classes_and_overlap():
    """Validator enforces sortedness, dedup, FQN existence, no self, and disjointness."""
    a = _make_record("A")
    b = _make_record("B")

    # Unsorted related_classes.
    unsorted = _make_record("C", related_classes=["m.B", "m.A"])
    errs, _ = V.validate(_wrap(a, b, unsorted))
    assert any("must be sorted ascending" in e for e in errs), errs

    # Duplicate related_classes.
    dup = _make_record("C", related_classes=["m.A", "m.A"])
    errs, _ = V.validate(_wrap(a, dup))
    assert any("duplicate entries in 'related_classes'" in e for e in errs), errs

    # Unknown FQN in related_classes.
    unknown = _make_record("C", related_classes=["m.Missing"])
    errs, _ = V.validate(_wrap(unknown))
    assert any("unknown FQN(s) in 'related_classes'" in e for e in errs), errs

    # Self-reference in related_classes.
    self_rel = _make_record("C", related_classes=["m.C"])
    errs, _ = V.validate(_wrap(self_rel))
    assert any("'related_classes' must not contain self-reference" in e for e in errs), errs

    # Overlap between related_classes and assembly_members.
    overlap = _make_record(
        "Asm",
        capabilities=["solid", "assembly"],
        assembly_members=["m.A"],
        related_classes=["m.A", "m.B"],
    )
    errs, _ = V.validate(_wrap(a, b, overlap))
    assert any("disjoint from 'assembly_members'" in e for e in errs), errs


@pytest.mark.parametrize("bad_plane", ["", "   ", " Z=0", "Z=0 ", 42])
def test_validator_rejects_bad_mating_plane(bad_plane):
    """``mating_plane`` must be ``None`` or a non-empty stripped string."""
    rec = _make_record("C", mating_plane=bad_plane)
    errs, _ = V.validate(_wrap(rec))
    assert any("'mating_plane' must be null or a non-empty stripped string" in e for e in errs), errs


def test_validator_rejects_asymmetry_and_missing_member_inversions():
    """Validator enforces symmetric ``related_classes`` and member/co-member inversions."""
    # Asymmetric related_classes edge (A -> B without B -> A).
    a = _make_record("A", related_classes=["m.B"])
    b = _make_record("B")
    errs, _ = V.validate(_wrap(a, b))
    assert any("asymmetric 'related_classes' edge" in e for e in errs), errs

    # Missing member -> assembly inverse link.
    asm = _make_record(
        "Asm",
        capabilities=["solid", "assembly"],
        assembly_members=["m.A", "m.B"],
    )
    a_no_asm = _make_record("A", related_classes=["m.B"])
    b_ok = _make_record("B", related_classes=["m.A", "m.Asm"])
    errs, _ = V.validate(_wrap(asm, a_no_asm, b_ok))
    assert any("missing inverse assembly link" in e for e in errs), errs

    # Missing co-member link (A has Asm, missing B).
    a_no_co = _make_record("A", related_classes=["m.Asm"])
    errs, _ = V.validate(_wrap(asm, a_no_co, b_ok))
    assert any("missing co-member link" in e for e in errs), errs


def test_extractor_api_relations_dotted_fqn_and_import_alias(tmp_path):
    """``_API_RELATIONS`` resolves both canonical FQNs and import-aliased dotted refs."""
    pkg = tmp_path / "dot_pkg"
    sub = pkg / "sub"
    sub.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (sub / "__init__.py").write_text("", encoding="utf-8")
    (sub / "parts.py").write_text(
        "class PartA:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "class PartB:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n",
        encoding="utf-8",
    )
    (pkg / "owner.py").write_text(
        "import dot_pkg.sub.parts as parts_mod\n"
        "_API_RELATIONS = {\n"
        "    'Owner': {\n"
        "        'related_classes': [\n"
        "            'dot_pkg.sub.parts.PartA',\n"
        "            'parts_mod.PartB',\n"
        "        ],\n"
        "    },\n"
        "}\n"
        "class Owner:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n",
        encoding="utf-8",
    )
    recs = {r.name: r for r in extract_classes([pkg])}
    assert recs["Owner"].related_classes == [
        "dot_pkg.sub.parts.PartA",
        "dot_pkg.sub.parts.PartB",
    ]
    assert recs["PartA"].related_classes == ["dot_pkg.owner.Owner"]
    assert recs["PartB"].related_classes == ["dot_pkg.owner.Owner"]


def test_seeded_mating_planes_match_live_constants(by_name):
    """Pin high-risk numeric datums in ``mating_plane`` against live class constants."""
    from vibe_cading.lego_adapters.poweredup_hub.housing import PoweredUpHubHousing
    from vibe_cading.rc.servo.injs2065 import Injs2065Servo
    from vibe_cading.rc.servo.sg90 import Sg90Servo

    tab_top_z = Sg90Servo.TAB_Z_BOTTOM + Sg90Servo.TAB_THICKNESS
    assert f"Z={tab_top_z:.1f}" in by_name["Sg90Servo"]["mating_plane"]
    assert f"-{tab_top_z:.1f}" in by_name["Sg90Servo"]["mating_plane"]

    injs_tab_top_z = Injs2065Servo.TAB_Z_BOTTOM + Injs2065Servo.TAB_THICKNESS
    assert f"Z={injs_tab_top_z:.1f}" in by_name["Injs2065Servo"]["mating_plane"]
    assert f"-{injs_tab_top_z:.1f}" in by_name["Injs2065Servo"]["mating_plane"]

    assert f"DECK_Z={PoweredUpHubHousing.DECK_Z:.1f}" in (
        by_name["PoweredUpHubHousing"]["mating_plane"]
    )


def test_extractor_skips_to_cutter_chain_and_rejects_non_geometry_declared_members(tmp_path):
    """Auto-extraction skips ``<SolidCutter>().to_cutter()``; declared members reject data specs."""
    pkg = tmp_path / "cutter_chain"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod.py").write_text(
        "class SpecOnly:\n"
        "    def __init__(self, x: float = 1.0): self.x = x\n"
        "class Plate:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "class Screw:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "    def to_cutter(self, profile=None): return None\n"
        "class Asm:\n"
        "    def __init__(self):\n"
        "        self.plate = Plate()\n"
        "        self.hole = Screw().to_cutter()\n"
        "    @property\n"
        "    def solid(self): return None\n"
        "    def assembly_pieces(self): return []\n",
        encoding="utf-8",
    )
    recs = {r.name: r for r in extract_classes([pkg])}
    assert recs["Asm"].assembly_members == ["cutter_chain.mod.Plate"]
    assert recs["Screw"].related_classes == []

    # Annotated assignment + mating_plane stripping also work.
    (pkg / "ann.py").write_text(
        "_API_RELATIONS: dict[str, dict[str, object]] = {\n"
        "    'Widget': {'mating_plane': '  Z=0 padded  '},\n"
        "}\n"
        "class Widget:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n",
        encoding="utf-8",
    )
    recs_ann = {r.name: r for r in extract_classes([pkg])}
    assert recs_ann["Widget"].mating_plane == "Z=0 padded"

    # Declared assembly_members pointing to SpecOnly raises ValueError.
    (pkg / "bad_decl.py").write_text(
        "from cutter_chain.mod import SpecOnly\n"
        "_API_RELATIONS = {'BadAsm': {'assembly_members': ['SpecOnly']}}\n"
        "class BadAsm:\n"
        "    def __init__(self): pass\n"
        "    def assembly_pieces(self): return []\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="non-geometry/cutter-only class"):
        extract_classes([pkg])

    # Duplicate keys in _API_RELATIONS raise ValueError.
    (pkg / "bad_decl.py").unlink()
    (pkg / "dup_key.py").write_text(
        "_API_RELATIONS = {\n"
        "    'Item': {'mating_plane': 'Z=0'},\n"
        "    'Item': {'mating_plane': 'Z=1'},\n"
        "}\n"
        "class Item:\n"
        "    def __init__(self): pass\n"
        "    @property\n"
        "    def solid(self): return None\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate _API_RELATIONS key"):
        extract_classes([pkg])


