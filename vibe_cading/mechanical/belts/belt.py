# SPDX-License-Identifier: Apache-2.0

"""Generic parametric closed-loop FDM TPU timing belt (native build123d).

Prints flat on the build plate (``Z in [0, belt_width]``) as a circular closed
loop sized to ``printed_pitch_length = geometric_pitch_length / (1 + pretension)``
so TPU 95A installs taut around the mating pulleys without slipping.
"""

from __future__ import annotations

import math
from typing import Protocol, runtime_checkable

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.protocols import AssemblyPiece

from .spec import (
    BeltProfileSpec,
    DriveLayout,
    _tooth_arc_params,
    belt_tooth_height_at,
    sample_installed_pitch_path,
    solve_two_pulley_drive,
    specs_are_belt_compatible,
)


@runtime_checkable
class _PulleyLike(Protocol):
    """Minimal pulley contract accepted by :func:`belt_for_pulleys`."""

    teeth: int
    spec: BeltProfileSpec


_API_RELATIONS = {
    "TimingBelt": {
        "related_classes": ["TechnicTimingBelt"],
        "mating_plane": (
            "Z=0 flat print-bed side face, extruded to Z=belt_width; "
            "installed belt centers axially in pulley channel"
        ),
    },
}


class TimingBelt:
    """Printable closed-loop TPU timing belt (circular print geometry).

    Geometry is built lazily on first access to ``.solid`` so instantiation
    imports zero CAD kernels.

    Parameters
    ----------
    teeth:
        Integer number of belt teeth around the closed loop (``>= 12``).
    pitch:
        Nominal belt pitch in mm (default 4.0 mm HTD-4M).
    total_width:
        Host pulley assembled width in mm (sets ``belt_width`` via
        :class:`BeltProfileSpec`). Default 7.60 mm -> 5.60 mm wide belt.
    belt_backing_thickness:
        Continuous outer backing band thickness in mm (default 1.35 mm for
        3 x 0.45 mm TPU 95A perimeters; use ~1.0 mm for stiffer TPU 72D).
    pretension:
        Fractional belt stretch when installed (``0.0`` to ``0.05``; default
        ``0.01`` = 1.0%).
    printed_pitch_length:
        Optional explicit printed pitch-line circumference in mm. When
        ``None``, computed as ``teeth * pitch / (1 + pretension)``.
    spec:
        Optional explicit :class:`BeltProfileSpec`. When provided, overrides
        ``pitch``, ``total_width``, and ``belt_backing_thickness``.
    layout:
        Optional solved :class:`DriveLayout` (populated automatically by
        :meth:`for_drive` and :meth:`for_pulleys`).
    """

    def __init__(
        self,
        teeth: int = 42,
        pitch: float = 4.0,
        total_width: float = 7.60,
        belt_backing_thickness: float = 1.35,
        pretension: float = 0.01,
        printed_pitch_length: float | None = None,
        spec: BeltProfileSpec | None = None,
        layout: DriveLayout | None = None,
    ) -> None:
        if teeth < 12:
            raise ValueError(f"Belt must have >= 12 teeth, got {teeth}")
        if not (0.0 <= pretension <= 0.05):
            raise ValueError(f"pretension must be in [0.0, 0.05], got {pretension}")

        self.teeth = int(teeth)
        self.pretension = float(pretension)
        self.layout = layout
        self.spec = (
            spec
            if spec is not None
            else BeltProfileSpec(
                pitch=float(pitch),
                total_width=float(total_width),
                belt_backing_thickness=float(belt_backing_thickness),
            )
        )
        if printed_pitch_length is not None:
            if printed_pitch_length <= 0.0:
                raise ValueError("printed_pitch_length must be > 0")
            self.printed_pitch_length = float(printed_pitch_length)
        else:
            self.printed_pitch_length = (self.teeth * self.spec.pitch) / (
                1.0 + self.pretension
            )

        self.pitch_radius = self.printed_pitch_length / (2.0 * math.pi)
        self.outer_radius = self.pitch_radius + self.spec.pitch_line_offset
        self.root_radius = self.pitch_radius - self.spec.pitch_line_offset
        self.tip_radius = self.root_radius - self.spec.belt_tooth_height

        if self.tip_radius <= 2.0:
            raise ValueError(
                f"Belt too small ({self.teeth}T): inner tip radius {self.tip_radius:.2f} mm"
            )

        self._solid: Solid | None = None

    @classmethod
    def for_drive(
        cls,
        teeth_a: int = 16,
        teeth_b: int = 24,
        center_distance_mm: float = 48.0,
        pitch: float = 4.0,
        total_width: float = 7.60,
        belt_backing_thickness: float = 1.35,
        pretension: float = 0.01,
        spec: BeltProfileSpec | None = None,
    ) -> TimingBelt:
        """Factory: build the exact closed-loop belt for a two-pulley drive (mm)."""
        resolved_spec = (
            spec
            if spec is not None
            else BeltProfileSpec(
                pitch=float(pitch),
                total_width=float(total_width),
                belt_backing_thickness=float(belt_backing_thickness),
            )
        )
        layout = solve_two_pulley_drive(
            teeth_a=teeth_a,
            teeth_b=teeth_b,
            center_distance_mm=center_distance_mm,
            spec=resolved_spec,
            pretension=pretension,
        )
        return cls(
            teeth=layout.belt_teeth,
            pretension=pretension,
            printed_pitch_length=layout.printed_pitch_length_mm,
            spec=resolved_spec,
            layout=layout,
        )

    @classmethod
    def for_pulleys(
        cls,
        pulley_a: _PulleyLike,
        pulley_b: _PulleyLike,
        center_distance_mm: float,
        pretension: float = 0.01,
    ) -> TimingBelt:
        """Factory: generate the exact matching belt for two pulley objects.

        Accepts any two pulleys exposing ``.teeth`` and ``.spec`` (such as
        :class:`TimingPulley`, ``TechnicTimingPulley``, or custom pulleys).
        Validates tooth-profile compatibility and sizes the belt width to
        clear both pulleys' channels.
        """
        if not isinstance(pulley_a, _PulleyLike) or not isinstance(pulley_b, _PulleyLike):
            raise TypeError(
                "pulley_a and pulley_b must expose '.teeth' and '.spec' attributes"
            )
        compat_spec = specs_are_belt_compatible(pulley_a.spec, pulley_b.spec)
        fl_a = getattr(pulley_a, "flange_radius", pulley_a.spec.pulley_flange_radius(pulley_a.teeth))
        fl_b = getattr(pulley_b, "flange_radius", pulley_b.spec.pulley_flange_radius(pulley_b.teeth))
        layout = solve_two_pulley_drive(
            teeth_a=pulley_a.teeth,
            teeth_b=pulley_b.teeth,
            center_distance_mm=center_distance_mm,
            spec=compat_spec,
            pretension=pretension,
            flange_radius_a=fl_a,
            flange_radius_b=fl_b,
        )
        return cls(
            teeth=layout.belt_teeth,
            pretension=pretension,
            printed_pitch_length=layout.printed_pitch_length_mm,
            spec=compat_spec,
            layout=layout,
        )

    @staticmethod
    def _one_tooth_s_samples(spec: BeltProfileSpec) -> list[float]:
        """Normalized s-offsets in ``[-0.5, 0.5)`` clustered around tooth arcs."""
        p = spec.pitch
        x1, x2, x3, _, _, _ = _tooth_arc_params(
            height=spec.belt_tooth_height,
            tip_radius=spec.belt_tip_radius,
            root_fillet=spec.belt_root_fillet,
            flank_angle_deg=spec.belt_flank_angle_deg,
        )
        half_p = 0.5 * p

        def _ls(a: float, b: float, n: int) -> list[float]:
            return [a + (b - a) * i / n for i in range(n)]

        raw = (
            _ls(-half_p, -x3, 2)
            + _ls(-x3, -x2, 3)
            + _ls(-x2, -x1, 2)
            + _ls(-x1, x1, 6)
            + _ls(x1, x2, 2)
            + _ls(x2, x3, 3)
            + _ls(x3, half_p, 2)
        )
        return [s / p for s in raw]

    def _inner_profile_points(self) -> list[tuple[float, float]]:
        """Polar-monotonic 2D ``(x, y)`` outline of the belt inner toothed profile."""
        spec = self.spec
        p = spec.pitch
        u_samples = self._one_tooth_s_samples(spec)
        d_theta = 2.0 * math.pi / self.teeth

        pts: list[tuple[float, float]] = []
        for idx in range(self.teeth):
            theta_center = idx * d_theta
            for u in u_samples:
                theta = theta_center + u * d_theta
                h = belt_tooth_height_at(u * p, spec)
                r = self.root_radius - h
                pts.append((r * math.cos(theta), r * math.sin(theta)))
        return pts

    def _build_circular(self) -> Solid:
        """Build printable flat circular belt solid (``Z in [0, belt_width]``)."""
        bd = require_build123d(type(self).__name__)
        spec = self.spec
        h = spec.belt_width

        n_outer = max(96, self.teeth * 4)
        outer_pts = [
            bd.Vector(
                self.outer_radius * math.cos(2.0 * math.pi * i / n_outer),
                self.outer_radius * math.sin(2.0 * math.pi * i / n_outer),
                0.0,
            )
            for i in range(n_outer)
        ]
        outer_wire = bd.Wire.make_polygon(outer_pts + [outer_pts[0]])

        inner_pts = self._inner_profile_points()
        inner_vecs = [bd.Vector(x, y, 0.0) for x, y in inner_pts]
        inner_wire = bd.Wire.make_polygon(inner_vecs + [inner_vecs[0]])

        ring_face = bd.Face(outer_wire, [inner_wire])
        belt = Solid.from_native(bd.extrude(ring_face, amount=h, dir=(0, 0, 1)))
        assert belt.solid_count == 1, f"Expected single solid belt, got {belt.solid_count}"
        return belt

    @classmethod
    def build_installed_solid(cls, layout: DriveLayout) -> Solid:
        """Build the deformed installed belt wrapped around both pulleys.

        Intended for visual assemblies and 3D interference verification:
        Pulley A is at ``(0, 0)``, Pulley B at ``(center_distance_mm, 0)``,
        and the belt sits vertically centered inside the pulley channel
        (``Z in [belt_z_offset, belt_z_offset + belt_width]``).
        """
        bd = require_build123d(cls.__name__)
        spec = layout.spec
        z0 = spec.belt_z_offset
        h = spec.belt_width
        pitch_loaded = layout.loaded_pitch_mm
        pitch_nom = spec.pitch
        u_samples = cls._one_tooth_s_samples(spec)

        s_vals: list[float] = []
        h_vals: list[float] = []
        for idx in range(layout.belt_teeth):
            s_center = idx * pitch_loaded
            for u in u_samples:
                s_vals.append(s_center + u * pitch_loaded)
                h_vals.append(belt_tooth_height_at(u * pitch_nom, spec))

        path_pts = sample_installed_pitch_path(layout, s_vals)
        half_back = spec.pitch_line_offset

        outer_vecs: list = []
        inner_vecs: list = []
        for (px, py, nx, ny), tooth_h in zip(path_pts, h_vals):
            outer_vecs.append(
                bd.Vector(px - half_back * nx, py - half_back * ny, z0)
            )
            inner_offset = half_back + tooth_h
            inner_vecs.append(
                bd.Vector(px + inner_offset * nx, py + inner_offset * ny, z0)
            )

        outer_wire = bd.Wire.make_polygon(outer_vecs + [outer_vecs[0]])
        inner_wire = bd.Wire.make_polygon(inner_vecs + [inner_vecs[0]])
        face = bd.Face(outer_wire, [inner_wire])
        belt = Solid.from_native(bd.extrude(face, amount=h, dir=(0, 0, 1)))
        assert belt.solid_count == 1, f"Expected single installed belt solid, got {belt.solid_count}"
        return belt

    @property
    def solid(self) -> Solid:
        """Printable circular closed-loop TPU belt solid."""
        if self._solid is None:
            self._solid = self._build_circular()
        return self._solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a printable 44T belt (for a 16T:24T @ 48 mm drive)."""
        belt = cls.for_drive(teeth_a=16, teeth_b=24, center_distance_mm=48.0)
        return [(belt.solid, f"TimingBelt_{belt.teeth}T_TPU95A", "dimgray")]


def belt_for_pulleys(
    pulley_a: _PulleyLike,
    pulley_b: _PulleyLike,
    center_distance_mm: float,
    pretension: float = 0.01,
) -> TimingBelt:
    """Generate the matching printable :class:`TimingBelt` for two pulleys.

    Parameters
    ----------
    pulley_a, pulley_b:
        Any two pulley objects exposing ``.teeth`` and ``.spec`` (e.g.
        :class:`TimingPulley`, ``TechnicTimingPulley``, or custom pulleys).
    center_distance_mm:
        Center-to-center shaft distance in mm.
    pretension:
        Fractional belt stretch when installed (default ``0.01`` = 1.0%).
    """
    return TimingBelt.for_pulleys(
        pulley_a=pulley_a,
        pulley_b=pulley_b,
        center_distance_mm=center_distance_mm,
        pretension=pretension,
    )
