# SPDX-License-Identifier: Apache-2.0

"""Protocol structural-typing, signature, and strict-Solid regression tests.

Design references:
- PR 2 Contract 3 & Tests #11 (`T11`) in
  ``docs/design_plans/2026-12-15-backend-agnostic-api_design.md``.
- Original Phase-5 protocol tests in
  ``.agents/plans/2026-05-13-pre-oss-models-structure_design.md``.

Asserts:
1. **Canonical protocol re-export identity** — legacy family paths re-export
   the exact protocol classes from ``vibe_cading.protocols``.
2. **Structural typing** — ``isinstance(instance, <Protocol>)`` across every
   concrete cutter, screw, nut, joint, drive, magnet, bearing, hub
   interface, and wheel face.
3. **Uniform ``profile=None`` signature** — ``inspect.signature(inst.to_cutter)``
   declares parameter ``profile`` defaulting to ``None`` on every cutter class.
4. **Strict ``Solid`` returns + ``ToleranceProfile`` / ``str`` acceptance** —
   every ``.to_cutter()``, ``.solid``, ``.male()``, ``to_captive_slot()``,
   hub-interface builder, and wheel-face builder returns a strict
   :class:`vibe_cading.geometry.Solid` (zero unwrapped ``cq.Workplane``).
5. **OQ3 drift guards** — ``DiscMagnet`` and ``BarMagnet`` expose
   ``.to_cutter()`` and have no ``.pocket`` method; ``Bearing`` implements
   ``PartProtocol`` and documents its multi-cutter API (``outer_pocket``,
   ``shaft_cutter``, ``blind_pocket_dims``) outside single-cutter
   ``CutterProtocol``.
"""

from __future__ import annotations

import importlib
import inspect

import pytest

from vibe_cading.geometry import Assembly, Solid
from vibe_cading.print_settings import get_profile
from vibe_cading.protocols import (
    AssemblyProtocol,
    CutterProtocol,
    FastenerDrive,
    JointProtocol,
    NutProtocol,
    PartProtocol,
    ScrewProtocol,
)


def _instantiate(module_path: str, class_name: str, ctor):
    """Resolve ``module.Class`` and instantiate it via direct kwargs or factory."""
    cls = getattr(importlib.import_module(module_path), class_name)
    if isinstance(ctor, tuple) and ctor and ctor[0] == "from_size":
        return cls.from_size(**ctor[1])
    return cls(**ctor)


# Case spec: (module, name, ctor_kwargs_or_factory_spec, family, xfail_reason)
# ``family`` is one of {"cutter", "drive", "magnet", "screw", "nut", "joint"}
# and selects which family protocol to additionally check on top of CutterProtocol.
# ``xfail_reason`` is None when the class is healthy, or a string when a
# known pre-existing bug prevents ``.to_cutter()`` from succeeding with
# defaults.
_CUTTER_CASES: list[tuple[str, str, object, str, str | None]] = [
    # Holes — CutterProtocol
    ("vibe_cading.mechanical.holes", "ClearanceHole",
     {"diameter": 3.2, "depth": 5.0}, "cutter", None),
    ("vibe_cading.mechanical.holes", "CounterboreHole",
     {"shaft_diameter": 3.2, "shaft_depth": 5.0,
      "head_diameter": 5.5, "head_depth": 3.0}, "cutter", None),
    ("vibe_cading.mechanical.holes", "TeardropHole",
     {"diameter": 3.2, "depth": 5.0}, "cutter", None),
    ("vibe_cading.mechanical.holes", "SlottedHole",
     {"diameter": 3.2, "length": 10.0, "depth": 5.0}, "cutter", None),
    ("vibe_cading.mechanical.holes", "TaperedHole",
     {"top_diameter": 5.5, "bottom_diameter": 3.2, "depth": 5.0},
     "cutter", None),
    ("vibe_cading.mechanical.holes", "Keyhole",
     {"head_diameter": 5.5, "shaft_diameter": 3.2,
      "length": 4.0, "depth": 5.0}, "cutter", None),
    ("vibe_cading.mechanical.holes", "CaptiveNutPocket",
     {"width_across_flats": 5.5, "thickness": 2.4}, "cutter", None),
    # Drives — FastenerDrive + CutterProtocol
    ("vibe_cading.mechanical.screws.drives", "HexDrive",
     {"across_flats": 2.5, "depth": 1.5}, "drive", None),
    ("vibe_cading.mechanical.screws.drives", "SlottedDrive",
     {"length": 4.0, "width": 1.0, "depth": 1.0}, "drive", None),
    ("vibe_cading.mechanical.screws.drives", "PhillipsDrive",
     {"diameter": 4.5, "width": 1.0, "depth": 1.0}, "drive", None),
    ("vibe_cading.mechanical.screws.drives", "TorxDrive",
     {"point_to_point_diameter": 2.8, "depth": 1.5}, "drive", None),
    # Ventilation — CutterProtocol (dataclasses, all defaults work)
    ("vibe_cading.mechanical.enclosures.ventilation",
     "HexVentilationGrille", {}, "cutter", None),
    ("vibe_cading.mechanical.enclosures.ventilation",
     "SlottedVentilationGrille", {}, "cutter", None),
    # Lego cutters — CutterProtocol
    ("vibe_cading.lego.cutters.technic_pin_hole", "TechnicPinHole",
     {"depth": 7.2}, "cutter", None),
    ("vibe_cading.lego.cutters.technic_axle_hole", "TechnicAxleHole",
     {"depth": 7.2}, "cutter", None),
    ("vibe_cading.lego.cutters.technic_diff_65414_coupler", "TechnicDiff65414Coupler",
     {}, "cutter", None),
    # Inserts — CutterProtocol
    ("vibe_cading.mechanical.inserts", "HeatSetInsert",
     {"top_diameter": 4.4, "bot_diameter": 4.0, "depth": 5.5},
     "cutter", None),
    # Standoffs — CutterProtocol
    ("vibe_cading.mechanical.standoffs", "HexStandoff",
     {"width_flats": 5.5, "length": 10.0, "nominal_diameter": 3.0},
     "cutter", None),
    # Magnets — PartProtocol + CutterProtocol (.pocket() removed in 0.5.0)
    ("vibe_cading.mechanical.magnets", "DiscMagnet",
     {"diameter": 6.0, "thickness": 2.0}, "magnet", None),
    ("vibe_cading.mechanical.magnets", "BarMagnet",
     {"length": 10.0, "width": 5.0, "thickness": 2.0}, "magnet", None),
    # RC servo wrappers — CutterProtocol
    ("vibe_cading.rc.servo.sg90", "Sg90Servo", {}, "cutter", None),
    ("vibe_cading.rc.servo.injs2065", "Injs2065Servo", {}, "cutter", None),
    # Screws — ScrewProtocol + PartProtocol + CutterProtocol
    ("vibe_cading.mechanical.screws.metric", "MetricMachineScrew",
     ("from_size", {"size": "M3", "length": 10}), "screw", None),
    ("vibe_cading.mechanical.screws.wood", "WoodScrew",
     {"size": "#6", "length": 16.0}, "screw", None),
    ("vibe_cading.mechanical.screws.plastics", "PlasticsScrew",
     ("from_size", {"size": "M3", "length": 10}), "screw", None),
    ("vibe_cading.mechanical.screws.setscrew", "SetScrew",
     ("from_size", {"size": "M3", "length": 6}), "screw", None),
    ("vibe_cading.mechanical.screws.imperial", "ImperialMachineScrew",
     ("from_size", {"size": "4-40", "length": 0.5}), "screw", None),
    # Nuts — NutProtocol + PartProtocol + CutterProtocol
    ("vibe_cading.mechanical.nuts.metric", "MetricHexNut",
     {"width_flats": 5.5, "thickness": 2.4}, "nut", None),
    ("vibe_cading.mechanical.nuts.metric", "MetricNylocNut",
     {"width_flats": 5.5, "thickness": 2.4}, "nut", None),
    ("vibe_cading.mechanical.nuts.metric", "MetricSquareNut",
     {"width_flats": 5.5, "thickness": 2.4}, "nut", None),
    ("vibe_cading.mechanical.nuts.tnut", "TNut",
     {"length": 16.0, "width": 11.0, "thickness": 3.0,
      "step_width": 7.5, "step_height": 1.5}, "nut", None),
    # Joints — JointProtocol + CutterProtocol
    ("vibe_cading.mechanical.joints.dovetail", "DovetailJoint",
     {"neck_width": 4.0, "tail_width": 6.0,
      "depth": 4.0, "length": 10.0}, "joint", None),
    ("vibe_cading.mechanical.joints.snap_fit", "CantileverSnapFit",
     {}, "joint", None),
]

_HEALTHY_CUTTER_CASES = [c for c in _CUTTER_CASES if c[4] is None]
_DRIVE_CASES = [c for c in _CUTTER_CASES if c[3] == "drive"]
_MAGNET_CASES = [c for c in _CUTTER_CASES if c[3] == "magnet"]
_SCREW_CASES = [c for c in _CUTTER_CASES if c[3] == "screw"]
_NUT_CASES = [c for c in _CUTTER_CASES if c[3] == "nut"]
_JOINT_CASES = [c for c in _CUTTER_CASES if c[3] == "joint"]


def _case_id(case):
    """pytest test-id helper — show just the class name."""
    return case[1]


# --------------------------------------------------------------------------
# Canonical protocol re-export identity
# --------------------------------------------------------------------------

def test_protocol_reexport_identity():
    """Backwards-compatible family re-exports reference the canonical objects."""
    from vibe_cading.mechanical.joints.protocol import (
        JointProtocol as ReexportedJointProtocol,
    )
    from vibe_cading.mechanical.nuts.protocol import (
        NutProtocol as ReexportedNutProtocol,
    )
    from vibe_cading.mechanical.protocols import (
        CutterProtocol as ReexportedCutterProtocol,
        PartProtocol as ReexportedPartProtocol,
    )
    from vibe_cading.mechanical.screws.drives import (
        FastenerDrive as ReexportedFastenerDrive,
    )
    from vibe_cading.mechanical.screws.protocol import (
        ScrewProtocol as ReexportedScrewProtocol,
    )

    assert ReexportedPartProtocol is PartProtocol
    assert ReexportedCutterProtocol is CutterProtocol
    assert ReexportedScrewProtocol is ScrewProtocol
    assert ReexportedNutProtocol is NutProtocol
    assert ReexportedJointProtocol is JointProtocol
    assert ReexportedFastenerDrive is FastenerDrive


# --------------------------------------------------------------------------
# CutterProtocol structural typing, signature, and Solid return checks
# --------------------------------------------------------------------------

@pytest.mark.parametrize("case", _CUTTER_CASES, ids=_case_id)
def test_isinstance_cutter_protocol(case):
    """Every concrete cutter-producing class satisfies ``CutterProtocol``."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    assert isinstance(inst, CutterProtocol), (
        f"{class_name} does not satisfy CutterProtocol — "
        "missing or wrongly-named ``to_cutter`` method?"
    )


@pytest.mark.parametrize("case", _CUTTER_CASES, ids=_case_id)
def test_to_cutter_signature_has_profile_default_none(case):
    """Every ``to_cutter`` declares parameter ``profile`` defaulting to ``None``."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    sig = inspect.signature(inst.to_cutter)
    assert "profile" in sig.parameters, (
        f"{class_name}.to_cutter() missing 'profile' parameter "
        f"(signature: {sig})"
    )
    assert sig.parameters["profile"].default is None, (
        f"{class_name}.to_cutter() 'profile' default is "
        f"{sig.parameters['profile'].default!r}, expected None"
    )


@pytest.mark.parametrize("case", _CUTTER_CASES, ids=_case_id)
def test_to_cutter_default_args(case, request):
    """``to_cutter()`` with NO arguments returns a strict ``Solid``."""
    module_path, class_name, ctor, _family, xfail_reason = case
    if xfail_reason is not None:
        request.node.add_marker(
            pytest.mark.xfail(strict=True, reason=xfail_reason)
        )
    inst = _instantiate(module_path, class_name, ctor)
    cutter = inst.to_cutter()
    assert isinstance(cutter, Solid), (
        f"{class_name}.to_cutter() returned "
        f"{type(cutter).__name__}, expected Solid"
    )


@pytest.mark.parametrize("case", _HEALTHY_CUTTER_CASES, ids=_case_id)
def test_to_cutter_accepts_tolerance_profile_and_str(case):
    """Every healthy cutter accepts both a ``ToleranceProfile`` and a ``str`` name."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    prof = get_profile("fdm_standard")

    cutter_prof = inst.to_cutter(profile=prof)
    assert isinstance(cutter_prof, Solid), (
        f"{class_name}.to_cutter(profile=ToleranceProfile) returned "
        f"{type(cutter_prof).__name__}, expected Solid"
    )

    cutter_str = inst.to_cutter(profile="cnc")
    assert isinstance(cutter_str, Solid), (
        f"{class_name}.to_cutter(profile='cnc') returned "
        f"{type(cutter_str).__name__}, expected Solid"
    )


# --------------------------------------------------------------------------
# Family-specific protocol checks
# --------------------------------------------------------------------------

@pytest.mark.parametrize("case", _DRIVE_CASES, ids=_case_id)
def test_isinstance_fastener_drive_protocol(case):
    """All 4 concrete drive classes satisfy ``FastenerDrive``."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    assert isinstance(inst, FastenerDrive), (
        f"{class_name} does not satisfy FastenerDrive"
    )


@pytest.mark.parametrize("case", _SCREW_CASES, ids=_case_id)
def test_isinstance_screw_protocol(case):
    """Every concrete screw class satisfies ``ScrewProtocol`` and ``PartProtocol``."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    assert isinstance(inst, ScrewProtocol), (
        f"{class_name} does not satisfy ScrewProtocol — "
        "missing ``.solid`` property or ``.to_cutter(profile, fit)`` method?"
    )
    assert isinstance(inst, PartProtocol)


@pytest.mark.parametrize("case", _NUT_CASES, ids=_case_id)
def test_isinstance_nut_protocol(case):
    """Every concrete nut class satisfies ``NutProtocol`` and ``PartProtocol``."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    assert isinstance(inst, NutProtocol), (
        f"{class_name} does not satisfy NutProtocol — "
        "missing ``.solid`` property or ``.to_cutter(profile)`` method?"
    )
    assert isinstance(inst, PartProtocol)


@pytest.mark.parametrize("case", _JOINT_CASES, ids=_case_id)
def test_isinstance_joint_protocol(case):
    """Every concrete joint class satisfies ``JointProtocol``."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    assert isinstance(inst, JointProtocol), (
        f"{class_name} does not satisfy JointProtocol — "
        "missing ``.male(overlap)`` or ``.to_cutter(profile)`` method?"
    )


# --------------------------------------------------------------------------
# Positive-side ``.solid`` / ``.male()`` / ``.to_captive_slot()`` Solid checks
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "case", _SCREW_CASES + _NUT_CASES + _MAGNET_CASES, ids=_case_id
)
def test_family_solid_accessor(case):
    """Every screw, nut, and magnet satisfies ``PartProtocol`` and returns ``Solid``."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    assert isinstance(inst, PartProtocol)
    solid = inst.solid
    assert isinstance(solid, Solid), (
        f"{class_name}.solid returned {type(solid).__name__}, expected Solid"
    )


@pytest.mark.parametrize("case", _JOINT_CASES, ids=_case_id)
def test_joint_male_and_solid_accessors(case):
    """Every joint exposes strict ``Solid`` from both ``.male()`` and ``.solid``."""
    module_path, class_name, ctor, _family, _xfail = case
    inst = _instantiate(module_path, class_name, ctor)
    male = inst.male()
    assert isinstance(male, Solid), (
        f"{class_name}.male() returned {type(male).__name__}, expected Solid"
    )
    solid = inst.solid
    assert isinstance(solid, Solid), (
        f"{class_name}.solid returned {type(solid).__name__}, expected Solid"
    )


def test_nut_to_captive_slot_returns_solid():
    """``to_captive_slot()`` returns ``Solid`` on hex, square, and T-nuts."""
    from vibe_cading.mechanical.nuts.metric import MetricHexNut, MetricSquareNut
    from vibe_cading.mechanical.nuts.tnut import TNut

    hex_slot = MetricHexNut.from_size("M3").to_captive_slot(10.0)
    assert isinstance(hex_slot, Solid)

    sq_slot = MetricSquareNut.from_size("M3").to_captive_slot(10.0)
    assert isinstance(sq_slot, Solid)

    tnut = TNut.from_size("M4")
    sig = inspect.signature(tnut.to_captive_slot)
    assert "profile" in sig.parameters
    assert sig.parameters["profile"].default is None

    prof = get_profile("fdm_standard")
    tnut_default = tnut.to_captive_slot(10.0)
    tnut_prof = tnut.to_captive_slot(10.0, profile=prof)
    tnut_str = tnut.to_captive_slot(10.0, profile="cnc")
    assert isinstance(tnut_default, Solid)
    assert isinstance(tnut_prof, Solid)
    assert isinstance(tnut_str, Solid)
    assert tnut_prof.bounding_box().xlen > tnut_str.bounding_box().xlen


# --------------------------------------------------------------------------
# OQ3 drift guards: Magnets, Bearing, HubInterface, WheelFace, WheelFaceplate
# --------------------------------------------------------------------------

def test_magnets_have_no_pocket_method():
    """OQ3: ``DiscMagnet`` and ``BarMagnet`` dropped ``.pocket()`` for ``.to_cutter()``."""
    from vibe_cading.mechanical.magnets import BarMagnet, DiscMagnet

    disc = DiscMagnet(6.0, 2.0)
    bar = BarMagnet(10.0, 5.0, 2.0)
    assert not hasattr(disc, "pocket")
    assert not hasattr(bar, "pocket")
    assert isinstance(disc, PartProtocol) and isinstance(disc, CutterProtocol)
    assert isinstance(bar, PartProtocol) and isinstance(bar, CutterProtocol)
    assert isinstance(disc.solid, Solid) and isinstance(disc.to_cutter(), Solid)
    assert isinstance(bar.solid, Solid) and isinstance(bar.to_cutter(), Solid)


def test_bearing_part_protocol_and_multi_cutter_api():
    """OQ3: ``Bearing`` is a documented multi-cutter component outside ``CutterProtocol``."""
    from vibe_cading.mechanical.bearings import Bearing

    brg = Bearing.b608()
    prof = get_profile("fdm_standard")

    assert isinstance(brg, PartProtocol)
    assert not isinstance(brg, CutterProtocol)
    assert isinstance(brg.solid, Solid)

    assert isinstance(brg.outer_pocket(), Solid)
    assert isinstance(brg.outer_pocket(profile=prof), Solid)
    assert isinstance(brg.outer_pocket(profile="cnc"), Solid)

    assert isinstance(brg.shaft_cutter(), Solid)
    assert isinstance(brg.shaft_cutter(profile=prof), Solid)
    assert isinstance(brg.shaft_cutter(profile="cnc"), Solid)

    dims_prof = Bearing.blind_pocket_dims(22.0, 7.0, profile=prof)
    dims_str = Bearing.blind_pocket_dims(22.0, 7.0, profile="cnc")
    assert len(dims_prof) == 2 and all(isinstance(v, float) for v in dims_prof)
    assert len(dims_str) == 2 and all(isinstance(v, float) for v in dims_str)
    assert dims_prof[0] > dims_str[0]


@pytest.mark.parametrize(
    "iface_name",
    ["basher_6bolt", "basher_5bolt", "slw"],
)
def test_hub_interface_protocols(iface_name):
    """Every shipped hub interface satisfies ``HubInterfaceSpec`` and ``HubInterface``."""
    from vibe_cading.rc.wheels.hub_interfaces import (
        HUB_INTERFACES,
        HubInterface,
        HubInterfaceSpec,
    )

    assert iface_name in HUB_INTERFACES
    iface = HUB_INTERFACES[iface_name]()
    prof = get_profile("fdm_standard")

    assert isinstance(iface, HubInterfaceSpec)
    assert isinstance(iface, HubInterface)

    assert isinstance(iface.build_hub_body(6.0), Solid)
    assert isinstance(iface.build_hub_interlock(), Solid)
    assert isinstance(iface.build_barrel_pocket_cutter(), Solid)
    assert isinstance(iface.build_barrel_pocket_cutter(profile=prof), Solid)
    assert isinstance(iface.build_barrel_pocket_cutter(profile="cnc"), Solid)
    assert isinstance(iface.build_barrel_boss_ring(6.0), Solid)
    assert isinstance(iface.build_barrel_boss_ring(6.0, profile=prof), Solid)
    assert isinstance(iface.build_barrel_boss_ring(6.0, profile="cnc"), Solid)


def test_all_registered_hub_interfaces_covered():
    """Guard against adding a new hub interface without protocol test coverage."""
    from vibe_cading.rc.wheels.hub_interfaces import (
        HUB_INTERFACES,
        HubInterface,
        HubInterfaceSpec,
    )

    for name, cls in HUB_INTERFACES.items():
        iface = cls()
        assert isinstance(iface, HubInterfaceSpec), f"{name} fails HubInterfaceSpec"
        assert isinstance(iface, HubInterface), f"{name} fails HubInterface"


def test_wheel_face_protocol():
    """``MonsterBeetleFace`` satisfies ``WheelFace`` and ``PartProtocol``."""
    from vibe_cading.rc.wheels.faces.monster_beetle import MonsterBeetleFace
    from vibe_cading.rc.wheels.faces.protocol import WheelFace

    face = MonsterBeetleFace()
    assert isinstance(face, WheelFace)
    assert isinstance(face, PartProtocol)
    assert isinstance(face.solid, Solid)
    assert isinstance(face.build_web_solid(), Solid)


def test_wheel_faceplate_protocol():
    """Shipped decorative faceplates satisfy ``WheelFaceplate`` and ``PartProtocol``."""
    from vibe_cading.rc.wheels.faces.mesh import MeshFaceplate
    from vibe_cading.rc.wheels.faces.monster_beetle import MonsterBeetleFaceplate
    from vibe_cading.rc.wheels.faces.protocol import WheelFaceplate

    for cls in (MeshFaceplate, MonsterBeetleFaceplate):
        face = cls()
        assert isinstance(face, WheelFaceplate)
        assert isinstance(face, PartProtocol)
        assert isinstance(face.solid, Solid)
        assert isinstance(face.faceplate_thickness, float)
        assert isinstance(face.center_hole, bool)


# --------------------------------------------------------------------------
# AssemblyProtocol structural typing, metadata & negative boundary guards
# --------------------------------------------------------------------------


def test_all_six_composites_and_assembly_satisfy_assembly_protocol():
    """All 6 true multi-part composites + Assembly implement AssemblyProtocol & PartProtocol."""
    from vibe_cading.lego.belts.drive import TechnicBeltDrive
    from vibe_cading.lego_adapters.motors.motor_540_kit import Motor540MountKit
    from vibe_cading.lego_adapters.motors.motor_540_mount import Motor540MountAssembly
    from vibe_cading.lego_adapters.servos.injs2065.servo_mount import (
        Injs2065ServoMountAssembly,
    )
    from vibe_cading.lego_adapters.servos.sg90.servo_mount import ServoMountAssembly
    from vibe_cading.lego_adapters.servos.shaft_with_saver import ServoSaverKit
    from vibe_cading.mechanical.bearings.pillow_block import PillowBlockMount
    from vibe_cading.mechanical.belts.drive import TimingBeltDrive
    from vibe_cading.mechanical.enclosures.hinged_storage_box import HingedStorageBox
    from vibe_cading.mechanical.enclosures.threaded_container import ThreadedContainer
    from vibe_cading.mechanical.gears.planetary import PlanetaryGearbox
    from vibe_cading.mechanical.hinge import PrintInPlaceHinge
    from vibe_cading.mechanical.mounts.desk_clamp_hook import DeskClampHook
    from vibe_cading.mechanical.mounts.device_stand import DeviceStand
    from vibe_cading.rc.wheels.assembly import RcWheel
    from vibe_cading.rc.wheels.modular_assembly import ModularRcWheel

    drive_2p = TimingBeltDrive.create(16, 24, center_distance_mm=48.0, profile="fdm_standard")
    drive_1p = TimingBeltDrive.create(
        16, 24, center_distance_mm=48.0, one_piece=True, profile="fdm_standard"
    )
    technic_drive = TechnicBeltDrive.create(16, 24, stud_distance=6.0, profile="fdm_standard")
    rc_wheel = RcWheel(preset="2.2_mt", profile="fdm_standard")
    mod_wheel = ModularRcWheel(preset="2.2_mt", profile="fdm_standard")
    mod_wheel_bare = ModularRcWheel(preset="2.2_mt", faceplate=None, profile="fdm_standard")
    servo_asm = ServoMountAssembly()
    injs2065_asm = Injs2065ServoMountAssembly()
    saver_kit = ServoSaverKit(servo_profile="SG90", profile="fdm_standard")
    saver_kit_injs = ServoSaverKit(
        servo_profile="INJS2065", profile="fdm_standard", include_servo=True
    )
    motor_540_asm = Motor540MountAssembly(profile="fdm_standard")
    motor_540_kit_hex = Motor540MountKit(coupler_type="hex6", profile="fdm_standard")
    motor_540_kit_axle = Motor540MountKit(coupler_type="female_axle", profile="fdm_standard")
    hinge = PrintInPlaceHinge(profile="fdm_standard")
    storage_box = HingedStorageBox(profile="fdm_standard")
    gearbox = PlanetaryGearbox(profile="fdm_standard")
    pillow_block = PillowBlockMount(profile="fdm_standard")
    threaded_container = ThreadedContainer(profile="fdm_standard")
    desk_clamp = DeskClampHook(profile="fdm_standard")
    stand_mono = DeviceStand(foldable=False, profile="fdm_standard")
    stand_fold = DeviceStand(foldable=True, profile="fdm_standard")
    manual_asm = Assembly("Manual").add(hinge.leaf_a, name="A").add(hinge.leaf_b, name="B")

    composites = [
        ("TimingBeltDrive(2p)", drive_2p, 5),
        ("TimingBeltDrive(1p)", drive_1p, 3),
        ("TechnicBeltDrive", technic_drive, 5),
        ("RcWheel", rc_wheel, 2),
        ("ModularRcWheel", mod_wheel, 3),
        ("ModularRcWheel(bare)", mod_wheel_bare, 2),
        ("ServoMountAssembly", servo_asm, 2),
        ("Injs2065ServoMountAssembly", injs2065_asm, 2),
        ("ServoSaverKit(SG90)", saver_kit, 5),
        ("ServoSaverKit(INJS2065+servo)", saver_kit_injs, 6),
        ("Motor540MountAssembly", motor_540_asm, 2),
        ("Motor540MountKit(hex6)", motor_540_kit_hex, 4),
        ("Motor540MountKit(female_axle)", motor_540_kit_axle, 3),
        ("PrintInPlaceHinge", hinge, 2),
        ("HingedStorageBox", storage_box, 2),
        ("PlanetaryGearbox", gearbox, 6),
        ("PillowBlockMount", pillow_block, 2),
        ("ThreadedContainer", threaded_container, 2),
        ("DeskClampHook", desk_clamp, 2),
        ("DeviceStand(mono)", stand_mono, 1),
        ("DeviceStand(foldable)", stand_fold, 2),
        ("Assembly", manual_asm, 2),
    ]
    for label, inst, expected_count in composites:
        assert isinstance(inst, AssemblyProtocol), f"{label} missing AssemblyProtocol"
        assert isinstance(inst, PartProtocol), f"{label} missing PartProtocol"
        assert isinstance(inst.solid, Solid) and not inst.solid.is_empty, label
        pieces = inst.assembly_pieces()
        assert len(pieces) == expected_count, (label, len(pieces))
        for p_solid, p_name, p_color in pieces:
            assert isinstance(p_solid, Solid) and not p_solid.is_empty, (label, p_name)
            assert isinstance(p_name, str) and p_name.strip(), label
            assert isinstance(p_color, (str, tuple)), (label, p_name)

    # Verify key metadata contracts on composites
    drive_asm = drive_2p.to_assembly()
    assert drive_asm.parts[-1].material_role == "flexible"
    assert drive_asm.parts[-1].material_hint == "TPU"
    assert drive_asm.parts[-1].explosion_vector == (0.0, 0.0, 0.0)
    assert drive_1p.to_assembly().parts[0].explosion_vector == (-1.0, 0.0, 0.0)
    assert drive_1p.to_assembly().parts[1].explosion_vector == (1.0, 0.0, 0.0)

    mod_asm = mod_wheel.to_assembly()
    assert [p.name for p in mod_asm.parts] == ["WheelHub", "WheelCore", "WheelFaceplate"]
    assert [p.explosion_vector for p in mod_asm.parts] == [
        (0.0, 0.0, -1.0),
        (0.0, 0.0, 0.0),
        (0.0, 0.0, 1.0),
    ]
    assert mod_asm.parts[2].material_role == "cosmetic"

    hinge_asm = hinge.to_assembly()
    assert [p.name for p in hinge_asm.parts] == ["LeafA", "LeafB"]
    assert hinge_asm.parts[0].explosion_vector == (1.0, 0.0, 0.0)
    assert hinge_asm.parts[1].explosion_vector == (-1.0, 0.0, 0.0)
    # LeafA sits in +X, LeafB sits in -X -> explosion pulls outward!
    assert hinge_asm.parts[0].solid.bounding_box().xmax > 0.0
    assert hinge_asm.parts[1].solid.bounding_box().xmin < 0.0


def test_single_parts_and_subassemblies_do_not_satisfy_assembly_protocol():
    """Negative boundary guards: monolithic parts & single-part wrappers stay non-AssemblyProtocol."""
    from vibe_cading.lego.belts.diff_pulley import TechnicDiffTimingPulley
    from vibe_cading.lego_adapters.axle_hex_hub.axle_hex_hub_adapter import AxleHexHubAdapter
    from vibe_cading.lego_adapters.motors import (
        Mod1HexGear,
        Motor540AxleCoupler,
        Motor540FrontNose,
        Motor540HexCoupler,
        Motor540RearPlate,
    )
    from vibe_cading.mechanical.belts.pulley import TimingPulley
    from vibe_cading.mechanical.calibration.profile_calibration_gauge import ProfileCalibrationGauge
    from vibe_cading.mechanical.couplers import ShaftCoupler
    from vibe_cading.mechanical.gears.ring import InternalRingGear
    from vibe_cading.mechanical.mounts.mounting_bracket import MountingBracket
    from vibe_cading.mechanical.mounts.stepper_motor_mount import StepperMotorMount
    from vibe_cading.rc.hex_hub_bearing.hex_hub_with_bearing import HexHubWithBearing

    for inst in (
        HexHubWithBearing(profile="fdm_standard"),
        AxleHexHubAdapter(profile="fdm_standard"),
        Motor540RearPlate(profile="fdm_standard"),
        Motor540FrontNose(profile="fdm_standard"),
        Motor540AxleCoupler(profile="fdm_standard"),
        Motor540HexCoupler(profile="fdm_standard"),
        Mod1HexGear(teeth=12, profile="fdm_standard"),
        ProfileCalibrationGauge(gauges=("m3",)),
        TimingPulley(teeth=16, profile="fdm_standard"),
        TechnicDiffTimingPulley(teeth=24, profile="fdm_standard"),
        MountingBracket(profile="fdm_standard"),
        StepperMotorMount(profile="fdm_standard"),
        ShaftCoupler(profile="fdm_standard"),
        InternalRingGear(profile="fdm_standard"),
    ):
        assert not isinstance(inst, AssemblyProtocol), type(inst).__name__
