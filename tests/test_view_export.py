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

"""Tests for multi-body STEP preservation in :mod:`vibe_cading.tools.view` (Test #9)."""

from __future__ import annotations

import sys
import types

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

from vibe_cading.geometry import Solid, import_step
from vibe_cading.tools import model_loader, view


def _force_no_ocp_vscode(monkeypatch):
    """Simulate running ``view_* --export`` in an environment without ``ocp_vscode``."""
    monkeypatch.setitem(sys.modules, "ocp_vscode", None)


def test_compound_export_preserves_touching_bodies(tmp_path):
    a = Solid(BRepPrimAPI_MakeBox(10.0, 10.0, 5.0).Shape())
    b = Solid(BRepPrimAPI_MakeBox(10.0, 10.0, 5.0).Shape()).translate((10.0, 0.0, 0.0))
    out_step = tmp_path / "touching_compound.step"

    view._export_step(Solid.compound((a, b)), out_step)

    reimported = import_step(out_step)
    assert reimported.solid_count == 2
    assert reimported.volume == pytest.approx(a.volume + b.volume, rel=1e-4)


def test_view_multiple_and_assembly_export_preserve_bodies(tmp_path, monkeypatch):
    pytest.importorskip("cadquery")
    _force_no_ocp_vscode(monkeypatch)

    from vibe_cading.lego_adapters.servos.sg90.servo_mount import (
        ServoMountBase,
        ServoMountClamp,
    )
    from vibe_cading.rc.wheels import assembly as wheel_assembly

    base = ServoMountBase()
    clamp = ServoMountClamp(outer_x=base.outer_size / 2, arm_inner_x=base.arm_inner_x)
    assert isinstance(base.solid, Solid)
    assert isinstance(clamp.solid, Solid)
    expected_multi_vol = base.solid.volume + clamp.solid.volume
    multi_step = tmp_path / "servo_multi.step"
    view.view_multiple(
        [
            "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountBase",
            "vibe_cading.lego_adapters.servos.sg90.servo_mount.ServoMountClamp",
        ],
        params={},
        reset=False,
        export=multi_step,
    )
    imported_multi = import_step(multi_step)
    assert imported_multi.solid_count == 2
    assert imported_multi.volume == pytest.approx(expected_multi_vol, rel=1e-3)

    wheel_pieces = [p[0] for p in wheel_assembly.assemble()]
    assert all(isinstance(p, Solid) for p in wheel_pieces)
    wheel_step = tmp_path / "rc_wheel.step"
    view.view_assembly("vibe_cading.rc.wheels.assembly", reset=False, export=wheel_step)
    imported_wheel = import_step(wheel_step)
    assert imported_wheel.solid_count == sum(p.solid_count for p in wheel_pieces)
    assert imported_wheel.solid_count >= 2
    assert imported_wheel.volume == pytest.approx(
        sum(p.volume for p in wheel_pieces), rel=1e-3
    )


def test_view_demo_export_preserves_multi_solid(tmp_path, monkeypatch):
    pytest.importorskip("cadquery")
    _force_no_ocp_vscode(monkeypatch)

    from vibe_cading.mechanical.screws.metric import MetricMachineScrew

    demo_pieces = MetricMachineScrew.demo()
    assert len(demo_pieces) >= 2
    assert all(isinstance(p[0], Solid) for p in demo_pieces)

    demo_step = tmp_path / "demo.step"
    view.view_demo(
        "vibe_cading.mechanical.screws.metric.MetricMachineScrew",
        params={},
        reset=False,
        export=demo_step,
    )
    reimported = import_step(demo_step)
    assert reimported.solid_count >= 2
    assert reimported.solid_count == sum(p[0].solid_count for p in demo_pieces)
    assert reimported.volume > 0.0
    assert reimported.volume == pytest.approx(
        sum(p[0].volume for p in demo_pieces), rel=1e-3
    )


def _register_fake_bad_module(monkeypatch, module_name: str, bad_value: object) -> None:
    mod = types.ModuleType(module_name)

    class BadSolidModel:
        solid = bad_value

    class NoSolidModel:
        pass

    class BadDemoModel:
        @classmethod
        def demo(cls, **kwargs):
            return [(bad_value, "bad_part", "gold")]

    def assemble():
        return [(bad_value, "bad_part", "tomato")]

    mod.BadSolidModel = BadSolidModel
    mod.NoSolidModel = NoSolidModel
    mod.BadDemoModel = BadDemoModel
    mod.assemble = assemble
    monkeypatch.setitem(sys.modules, module_name, mod)


def test_strict_solid_enforcement_rejects_non_solid(tmp_path, monkeypatch):
    _force_no_ocp_vscode(monkeypatch)
    mod_name = "_fake_strict_solid_non_solid_mod"
    _register_fake_bad_module(monkeypatch, mod_name, "not-a-solid")
    mod = sys.modules[mod_name]

    # resolve_solid: non-Solid .solid -> TypeError; missing .solid -> ValueError.
    with pytest.raises(TypeError):
        model_loader.resolve_solid(mod.BadSolidModel())
    with pytest.raises(ValueError):
        model_loader.resolve_solid(mod.NoSolidModel(), missing="raise")

    # load_assembly, view_single, view_demo, view_assembly reject non-Solid with TypeError.
    with pytest.raises(TypeError):
        model_loader.load_assembly(mod_name)

    bad_single = tmp_path / "bad_single.step"
    with pytest.raises(TypeError):
        view.view_single(f"{mod_name}.BadSolidModel", {}, reset=False, export=bad_single)
    assert not bad_single.exists()

    no_solid_single = tmp_path / "no_solid_single.step"
    with pytest.raises(TypeError):
        view.view_single(f"{mod_name}.NoSolidModel", {}, reset=False, export=no_solid_single)
    assert not no_solid_single.exists()

    bad_demo = tmp_path / "bad_demo.step"
    with pytest.raises(TypeError):
        view.view_demo(f"{mod_name}.BadDemoModel", {}, reset=False, export=bad_demo)
    assert not bad_demo.exists()

    bad_asm = tmp_path / "bad_asm.step"
    with pytest.raises(TypeError):
        view.view_assembly(mod_name, reset=False, export=bad_asm)
    assert not bad_asm.exists()


def test_strict_solid_enforcement_rejects_raw_cadquery_workplane(tmp_path, monkeypatch):
    cq = pytest.importorskip("cadquery")
    _force_no_ocp_vscode(monkeypatch)
    mod_name = "_fake_strict_solid_cq_mod"
    raw_wp = cq.Workplane("XY").box(4.0, 4.0, 4.0)
    _register_fake_bad_module(monkeypatch, mod_name, raw_wp)
    mod = sys.modules[mod_name]

    with pytest.raises(TypeError):
        model_loader.resolve_solid(mod.BadSolidModel())
    with pytest.raises(TypeError):
        model_loader.load_assembly(mod_name)
    with pytest.raises(TypeError):
        view.view_single(
            f"{mod_name}.BadSolidModel", {}, reset=False, export=tmp_path / "cq_single.step"
        )
    with pytest.raises(TypeError):
        view.view_demo(
            f"{mod_name}.BadDemoModel", {}, reset=False, export=tmp_path / "cq_demo.step"
        )
    with pytest.raises(TypeError):
        view.view_assembly(mod_name, reset=False, export=tmp_path / "cq_asm.step")
