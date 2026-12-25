# SPDX-License-Identifier: Apache-2.0

"""Parametric load-bearing RC wheel core (tire barrel + flat structural web).

Coordinate system
-----------------
* Rotation axis: ``Z`` (centred at ``X = 0, Y = 0``).
* ``Z = 0``: Core–Hub mating plane (bottom of the structural web).
* ``+Z``: outboard / faceplate side (faceplate seats flat at
  ``Z = +spec.web_thickness``, front bead flange at ``Z = +spec.front_projection``).
* ``-Z``: inboard / axle side (rear bead flange at ``Z = spec.z_back()``).

The core carries 100% of tire impact, cornering bending, and rotational drive
torque between :class:`~vibe_cading.rc.wheels.hub.WheelHub` and the tire bead
shell. It always keeps an open center wrench bore so the M4 wheel locknut
clamps directly onto the Hub, and exposes a clean flat front seating face at
``Z = +spec.web_thickness`` where interchangeable
:class:`~vibe_cading.rc.wheels.faces.protocol.WheelFaceplate` designs are
located radially by the 360° inner barrel wall rabbet and locked rotationally
and axially by the ``N`` central hub bolts (5 or 6).
"""

from __future__ import annotations

import math
from typing import Any, Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.rc.wheels._barrel_shell import (
    WEB_SHELL_OVERLAP,
    build_barrel_shell,
    build_rear_gusset,
    cut_radial_vents,
)
from vibe_cading.rc.wheels.hub_interfaces import (
    HubInterface,
    cut_bolt_clearance_circle,
    resolve_hub_interface,
)
from vibe_cading.rc.wheels.specs import (
    CORE_OUTER_RING_WIDTH,
    WheelSpec,
    resolve_wheel_spec,
    validate_spec_with_hub,
)

# Small overcut for robust OCCT boolean cuts (no coincident-face cuts)
_CUT_OVERCUT: float = 1.0
# Minimum radial window span (mm) required to cut spoked lightening windows
_MIN_SPOKED_WINDOW_SPAN: float = 3.5
_MIN_WINDOW_CHORD: float = 3.0

_API_RELATIONS = {
    "WheelCore": {
        "mating_plane": "Z=0 Core-Hub mating plane; Z=+spec.web_thickness Core-Faceplate seat",
    },
}


class WheelCore:
    """Load-bearing structural RC wheel core (barrel + clean flat structural web).

    Origin ``(0, 0, 0)`` lies on the wheel rotation axis at the Core–Hub mating
    plane. Functional and drivable standalone or paired with any swappable
    :class:`~vibe_cading.rc.wheels.faces.protocol.WheelFaceplate` clamped by
    the central ``N``-bolt hub circle (5-lug or 6-lug). Suited to modular scale
    RC builds; for bashers, see monolithic
    :class:`~vibe_cading.rc.wheels.rim.WheelRim`.

    Parameters
    ----------
    preset : str
        Named category preset from :data:`WHEEL_PRESETS` (default ``"2.2_mt"``).
    hub_interface : str | HubInterface
        Hub mounting standard (``"basher_6bolt"``, ``"basher_5bolt"``,
        ``"slw"``, or custom :class:`HubInterface` instance).
    web_style : str
        Structural web layout: ``"spoked"`` (default — ``N`` bolt-aligned
        radial spokes with filleted lightening windows) or ``"solid"``
        (unbroken basher disc).
    vented : bool
        Cut radial air-vent holes through the barrel drum (default ``False``).
        Pass ``True`` to build a vented barrel when not venting tires instead.
    spec : WheelSpec | None
        Optional explicit :class:`WheelSpec` (mutually exclusive with a
        non-default ``preset``).
    profile : ProfileSpec
        Tolerance profile name or instance (defaults to global ``PRINT_PROFILE``
        / ``fdm_standard``).
    **spec_overrides
        Optional individual :class:`WheelSpec` field overrides (e.g.
        ``outer_bead_diameter=56.0, width=50.0`` for caliper-measured tires).
    """

    def __init__(
        self,
        preset: Literal[
            "2.2_mt",
            "2.2_buggy_rear",
            "2.2_crawler",
            "1.9_crawler",
            "2.8_mt",
            "2.2_3.0_sct",
        ] = "2.2_mt",
        hub_interface: str | HubInterface = "basher_6bolt",
        web_style: Literal["spoked", "solid"] = "spoked",
        vented: bool = False,
        spec: WheelSpec | None = None,
        profile: ProfileSpec = None,
        **spec_overrides: Any,
    ) -> None:
        if web_style not in ("spoked", "solid"):
            raise ValueError(
                f"Unknown web_style {web_style!r}. Expected 'spoked' or 'solid'."
            )
        self._spec = resolve_wheel_spec(
            preset=preset, spec=spec, overrides=spec_overrides
        )
        if not vented and "vent_holes" in spec_overrides and self._spec.vent_holes > 0:
            raise ValueError(
                "Barrel venting defaults to vented=False; pass vented=True to "
                f"use vent_holes={self._spec.vent_holes} (or omit vent_holes)."
            )
        self._hub = resolve_hub_interface(hub_interface)
        validate_spec_with_hub(self._spec, self._hub)
        self._prof = resolve_profile(profile)
        self._web_style = web_style
        self.vented = bool(vented and self._spec.vent_holes > 0)
        self._solid = self._build()

    @property
    def spec(self) -> WheelSpec:
        """Resolved :class:`WheelSpec` governing core dimensions."""
        return self._spec

    @property
    def hub_interface(self) -> HubInterface:
        """Resolved :class:`HubInterface` mounted on the core rear."""
        return self._hub

    @property
    def web_style(self) -> str:
        """Structural web style (``'spoked'`` or ``'solid'``)."""
        return self._web_style

    def _build_window_cutter(
        self,
        bd,
        r_inner: float,
        r_outer: float,
        half_sector_rad: float,
        half_spoke_width: float,
        z_bottom: float,
        height: float,
    ) -> Solid | None:
        """Build one 2D-filleted sector lightening-window cutter centered on ``+X``."""
        a = half_sector_rad
        if r_inner <= half_spoke_width + 0.5 or r_outer <= r_inner + 1.0:
            return None

        def _arc_endpoint(r: float) -> tuple[float, float] | None:
            ratio = half_spoke_width / r
            if ratio >= 0.95:
                return None
            theta = a - math.asin(ratio)
            if theta <= 0.02:
                return None
            return (r * math.cos(theta), r * math.sin(theta))

        p_in = _arc_endpoint(r_inner)
        p_out = _arc_endpoint(r_outer)
        if p_in is None or p_out is None:
            return None
        inner_chord = 2.0 * p_in[1]
        radial_span = r_outer - r_inner
        if inner_chord < _MIN_WINDOW_CHORD or radial_span < _MIN_SPOKED_WINDOW_SPAN:
            return None

        r_fillet = min(1.5, 0.35 * radial_span, 0.35 * inner_chord)
        pts = [
            (p_in[0], -p_in[1], z_bottom),
            (p_out[0], -p_out[1], z_bottom),
            (p_out[0], p_out[1], z_bottom),
            (p_in[0], p_in[1], z_bottom),
        ]
        face = bd.Face(bd.Wire.make_polygon(pts, close=True))
        face = bd.fillet(face.vertices(), radius=r_fillet)
        return Solid.from_native(
            bd.extrude(face, amount=height, dir=(0.0, 0.0, 1.0))
        )

    def _build_web(self, bd) -> tuple[Solid, bool]:
        """Build the flat structural web spanning ``Z ∈ [0, web_thickness]``.

        Returns ``(web_solid, has_spoked_windows)``.
        """
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        s = self._spec
        tol = self._prof
        t = s.web_thickness
        r_in = s.outer_inner_radius()
        r_disc = r_in + WEB_SHELL_OVERLAP

        disc = Solid.from_native(
            bd.Cylinder(radius=r_disc, height=t, align=align_min)
        )
        if self._web_style == "solid":
            return disc, False

        r_outer_ring_in = r_in - CORE_OUTER_RING_WIDTH
        r_boss_max = self._hub.min_boss_radius + tol.slip.radial
        radial_span = r_outer_ring_in - r_boss_max
        if radial_span < _MIN_SPOKED_WINDOW_SPAN:
            return disc, False

        n = self._hub.bolt_count
        pitch_deg = 360.0 / n
        half_sector_rad = math.radians(pitch_deg / 2.0)
        # Keep total radial spoke cross-section consistent between 5-lug & 6-lug
        spoke_width = round(min(32.4 / n, max(3.6, r_outer_ring_in * 0.32)), 2)

        # Window starts outside the boss ring's peak/valley envelope; unioning
        # build_barrel_boss_ring afterward guarantees full boss wall thickness.
        r_valley = getattr(
            self._hub,
            "valley_radius",
            self._hub.min_boss_radius - getattr(self._hub, "barrel_boss_wall", 0.0),
        )
        r_boss_wall = getattr(self._hub, "barrel_boss_wall", 0.0)
        r_win_in = max(r_valley + r_boss_wall + tol.slip.radial + 0.6, r_boss_max - 1.2)
        # On circular (non-scalloped) boss rings such as SLW, keep the straight
        # trapezoid inner chord radially outside boss_r + slip.radial (sagitta guard).
        if not hasattr(self._hub, "valley_radius"):
            circular_boss_r = self._hub.min_boss_radius + tol.slip.radial
            r_win_in = max(r_win_in, circular_boss_r + 0.15)
        if r_outer_ring_in - r_win_in < _MIN_SPOKED_WINDOW_SPAN:
            return disc, False

        win_cutter = self._build_window_cutter(
            bd=bd,
            r_inner=r_win_in,
            r_outer=r_outer_ring_in,
            half_sector_rad=half_sector_rad,
            half_spoke_width=spoke_width / 2.0,
            z_bottom=-_CUT_OVERCUT,
            height=t + 2.0 * _CUT_OVERCUT,
        )
        if win_cutter is None:
            return disc, False

        # Center windows halfway between adjacent bolt-aligned spokes
        window_ang_offset = self._hub.bolt_angle_offset_deg - pitch_deg / 2.0
        web = disc
        for i in range(n):
            ang = window_ang_offset + i * pitch_deg
            web = web.cut(win_cutter.rotate("Z", ang))

        # Union the canonical HubInterface central boss ring so the torque-pocket
        # lobes always retain full barrel_boss_wall regardless of window curvature.
        boss_ring = self._hub.build_barrel_boss_ring(t, profile=tol)
        web = web.union(boss_ring)
        return web, True

    def _build(self) -> Solid:
        bd = require_build123d("WheelCore")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        s = self._spec
        tol = self._prof
        t = s.web_thickness

        web, has_windows = self._build_web(bd)
        solid = build_barrel_shell(s).union(web)

        gusset = build_rear_gusset(
            s,
            self._hub,
            max_radial_leg=CORE_OUTER_RING_WIDTH if has_windows else None,
        )
        if gusset is not None:
            solid = solid.union(gusset)

        # Always-open center wrench bore (M4 locknut clamps directly to Hub)
        r_center_bore = self._hub.center_bore_diameter / 2.0 + tol.free.radial
        center_cutter = Solid.from_native(
            bd.Pos(0.0, 0.0, -_CUT_OVERCUT)
            * bd.Cylinder(radius=r_center_bore, height=t + 2.0 * _CUT_OVERCUT, align=align_min)
        )
        solid = solid.cut(center_cutter)

        # Rear HubInterface mating pocket (N-lobe torque clutch or SLW pilot)
        solid = solid.cut(
            self._hub.build_barrel_pocket_cutter(profile=tol)
        )

        # Optional radial air vent holes through center drum (bounded inboard
        # so extreme custom positive-dish specs never drill the central hub boss)
        if self.vented:
            solid = cut_radial_vents(solid, s)

        # Through-bolt clearance bores on the N-bolt hub circle
        solid = cut_bolt_clearance_circle(
            solid, self._hub, depth=t, profile=tol
        )

        assert solid.solid_count == 1, (
            f"WheelCore: expected single contiguous solid, got "
            f"{solid.solid_count} pieces"
        )
        return solid

    @property
    def solid(self) -> Solid:
        """The single-solid load-bearing core. ``Z = 0`` is the Core–Hub mating plane."""
        return self._solid
