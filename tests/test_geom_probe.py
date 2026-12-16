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

"""Unit tests (positive and negative controls) for ``tests._geom_probe``."""

from __future__ import annotations

import math

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from tests._geom_probe import SolidProbe
from vibe_cading.geometry import Solid


def _make_box(dx: float, dy: float, dz: float, *, centered: bool = True) -> Solid:
    if centered:
        p = gp_Pnt(-dx / 2.0, -dy / 2.0, -dz / 2.0)
    else:
        p = gp_Pnt(0.0, 0.0, 0.0)
    return Solid.from_native(BRepPrimAPI_MakeBox(p, dx, dy, dz).Shape())


def _make_cyl(radius: float, height: float) -> Solid:
    ax = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    return Solid.from_native(BRepPrimAPI_MakeCylinder(ax, radius, height).Shape())


def test_ray_intervals_on_box_and_miss():
    box = _make_box(10.0, 6.0, 4.0)  # X:[-5,5], Y:[-3,3], Z:[-2,2]
    probe = SolidProbe(box)

    # Positive control: axis-aligned hit through centre
    ivs = probe.ray_intervals((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), -10.0, 10.0)
    assert len(ivs) == 1
    assert ivs[0] == pytest.approx((-5.0, 5.0), abs=1e-5)

    # Clamped range starting inside the solid
    clamped = probe.ray_intervals((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 0.0, 10.0)
    assert len(clamped) == 1
    assert clamped[0] == pytest.approx((0.0, 5.0), abs=1e-5)

    # Negative control: ray outside solid returns empty
    miss = probe.ray_intervals((0.0, 10.0, 0.0), (1.0, 0.0, 0.0), -10.0, 10.0)
    assert miss == []


def test_ray_intervals_and_gaps_on_hollow_tube():
    # Outer cylinder R=10, inner bore R=4, Z in [0, 10]
    tube = _make_cyl(10.0, 10.0).cut(_make_cyl(4.0, 10.0))
    probe = SolidProbe(tube)

    ivs = probe.ray_intervals((0.0, 0.0, 5.0), (1.0, 0.0, 0.0), -15.0, 15.0)
    assert len(ivs) == 2
    assert ivs[0] == pytest.approx((-10.0, -4.0), abs=1e-5)
    assert ivs[1] == pytest.approx((4.0, 10.0), abs=1e-5)

    gaps = probe.ray_gaps((0.0, 0.0, 5.0), (1.0, 0.0, 0.0), -10.0, 10.0)
    assert len(gaps) == 1
    assert gaps[0] == pytest.approx((-4.0, 4.0), abs=1e-5)


def test_ray_intervals_diagonal_on_cylinder():
    cyl = _make_cyl(5.0, 4.0)
    probe = SolidProbe(cyl)
    ang = math.radians(35.0)
    ivs = probe.ray_intervals(
        (0.0, 0.0, 2.0), (math.sin(ang), math.cos(ang), 0.0), 0.0, 10.0
    )
    assert len(ivs) == 1
    assert ivs[0] == pytest.approx((0.0, 5.0), abs=1e-5)


def test_ray_intervals_stepped_wall_handles_shared_edges():
    # Two stacked slabs sharing a coplanar seam at Z=5:
    # bottom Z=[0,5] spans Y=[2,6]; top Z=[5,10] spans Y=[4,6]
    bottom = _make_box(10.0, 4.0, 5.0).translate((0.0, 4.0, 2.5))
    top = _make_box(10.0, 2.0, 5.0).translate((0.0, 5.0, 7.5))
    wall = bottom.union(top)
    probe = SolidProbe(wall)

    lo = probe.ray_intervals((0.0, 0.0, 2.0), (0.0, 1.0, 0.0), 0.0, 10.0)
    hi = probe.ray_intervals((0.0, 0.0, 8.0), (0.0, 1.0, 0.0), 0.0, 10.0)
    assert lo == [pytest.approx((2.0, 6.0), abs=1e-5)]
    assert hi == [pytest.approx((4.0, 6.0), abs=1e-5)]


def test_ray_intervals_disconnected_compound_sees_both_solids():
    # Two vertically separated slabs (positive control for floating-region checks)
    floor = _make_box(6.0, 6.0, 2.0).translate((0.0, 0.0, 1.0))
    floating = _make_box(6.0, 6.0, 2.0).translate((0.0, 0.0, 7.0))
    compound = Solid.compound((floor, floating))
    probe = SolidProbe(compound)

    runs = probe.ray_intervals((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 0.0, 12.0)
    assert len(runs) == 2
    assert runs[0] == pytest.approx((0.0, 2.0), abs=1e-5)
    assert runs[1] == pytest.approx((6.0, 8.0), abs=1e-5)


def test_ray_intervals_empty_compound_returns_empty():
    # Negative control: a solid-less compound must report empty intervals,
    # never TopAbs_IN everywhere.
    empty = Solid.empty()
    probe = SolidProbe(empty)
    assert probe.contains((0.0, 0.0, 0.0)) is False
    assert probe.ray_intervals((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), -5.0, 5.0) == []
