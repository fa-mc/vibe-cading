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

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

from vibe_cading.geometry import Solid, import_step
from vibe_cading.tools import view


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
    expected_multi_vol = (
        Solid.from_native(base.solid).volume + Solid.from_native(clamp.solid).volume
    )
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

    wheel_pieces = [Solid.from_native(p[0]) for p in wheel_assembly.assemble()]
    wheel_step = tmp_path / "rc_wheel.step"
    view.view_assembly("vibe_cading.rc.wheels.assembly", reset=False, export=wheel_step)
    imported_wheel = import_step(wheel_step)
    assert imported_wheel.solid_count == sum(p.solid_count for p in wheel_pieces)
    assert imported_wheel.solid_count >= 2
    assert imported_wheel.volume == pytest.approx(
        sum(p.volume for p in wheel_pieces), rel=1e-3
    )
