# SPDX-License-Identifier: Apache-2.0

"""Crack-resistant Open-X 20 mm wing-mount spacer for custom Arrma Granite builds.

Redesigned from scratch for TPU 72D (and rigid FDM engineering filaments)
to mate cleanly with dual ``33.0 × 14.0 mm`` Arrma wing-mount stand plates
spaced ``40.0 mm`` apart while bridging the empty center gap with an Open-X
truss: ``20.0 mm`` main spacer thickness, ``Ø 7.0 mm × 2.0 mm`` raised locating
bosses on ``+Z``, matching ``Ø 7.10 mm × 2.20 mm`` counterbores on ``-Z``,
and a recessed ``2.5 mm × 4.5 mm`` full-Y central indexing groove on ``+Z``.

Coordinate system
-----------------
Print frame equals model frame (DfAM O1/O2/B3/S1):
- ``Z = 0``: flat counterbore mating face resting directly on the print bed.
- ``+Z``: spacer thickness, screw-hole axis, and FDM build direction
  (main body spans ``Z ∈ [0, thickness]``; raised circular locating bosses
  occupy ``Z ∈ [thickness, thickness + boss_height]``; center Y-groove spans
  ``X ∈ [-center_groove_width/2, +center_groove_width/2]``,
  ``Z ∈ [thickness - center_groove_depth, thickness]``).
- ``X = 0``: lateral symmetry plane between the two mounting holes, which sit
  at ``(±hole_spacing / 2, 0)``.
- ``Y = 0``: fore-aft symmetry plane centered along each ``33.0 × 14.0 mm`` stand pad.
"""

from __future__ import annotations

import math
from typing import Literal

from vibe_cading._b123d_utils import require_build123d, rounded_box_b123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.screws.metric import METRIC_SIZES
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile

# ── DfAM process baseline constants (0.4 mm nozzle, 0.2 mm layers) ───────────
EXTRUSION_WIDTH: float = 0.45
LAYER_HEIGHT: float = 0.2

DEFAULT_THICKNESS: float = 100.0 * LAYER_HEIGHT  # 20.0 mm
DEFAULT_HOLE_SPACING: float = 40.0
DEFAULT_WIDTH: float = 54.0
DEFAULT_HEIGHT: float = 33.0
DEFAULT_END_CORNER_RADIUS: float = 3.0
DEFAULT_BOSS_DIAMETER: float = 7.0
DEFAULT_BOSS_HEIGHT: float = 10.0 * LAYER_HEIGHT  # 2.0 mm
DEFAULT_ARM_WIDTH: float = 10.0 * EXTRUSION_WIDTH  # 4.5 mm
DEFAULT_CENTER_SPINE_WIDTH: float = 7.0
DEFAULT_CENTER_SPINE_LENGTH: float = 22.0
DEFAULT_CENTER_GROOVE_WIDTH: float = 2.5
DEFAULT_CENTER_GROOVE_DEPTH: float = 4.5
DEFAULT_GROOVE_CHAMFER: float = 0.3
DEFAULT_ARM_FILLET: float = 2.0
DEFAULT_WINDOW_FILLET: float = 2.0
DEFAULT_HONEYCOMB_DECK: float = 15.0 * LAYER_HEIGHT  # 3.0 mm
DEFAULT_HONEYCOMB_WALL: float = 1.6
DEFAULT_HONEYCOMB_WEB_THICKNESS: float = 2.6
DEFAULT_BED_CHAMFER: float = 2.0 * LAYER_HEIGHT  # 0.4 mm
DEFAULT_TOP_CHAMFER: float = 2.0 * LAYER_HEIGHT  # 0.4 mm
DEFAULT_BOSS_CHAMFER: float = 0.3
DEFAULT_BORE_CHAMFER: float = 1.0 * LAYER_HEIGHT  # 0.2 mm

# Minimum 2-perimeter wall thickness and boolean robustness overlaps
_MIN_WALL: float = 2.0 * EXTRUSION_WIDTH  # 0.90 mm
_BOOLEAN_OVERLAP: float = 0.05
_BOSS_ROOT_EMBED: float = 0.1
_THROUGH_OVERCUT: float = 1.0
_ARM_EMBED_X: float = 0.8

_VALID_BRIDGE_MODES: frozenset[str] = frozenset({"stepped", "membrane", "none"})

_VALUE_DOC = {
    "ArrmaGraniteWingSpacer.screw_size": {
        "M2":   "M2 machine screw clearance bore (2.2 mm nominal + 2 * free.radial)",
        "M2.5": "M2.5 machine screw clearance bore (2.7 mm nominal + 2 * free.radial)",
        "M3":   "M3 machine screw clearance bore (3.2 mm nominal + 2 * free.radial; default)",
        "M4":   "M4 machine screw clearance bore (4.3 mm nominal + 2 * free.radial)",
        "M5":   "M5 machine screw clearance bore (5.3 mm nominal + 2 * free.radial)",
        "M6":   "M6 machine screw clearance bore (6.6 mm nominal + 2 * free.radial)",
        "M8":   "M8 machine screw clearance bore (9.0 mm nominal + 2 * free.radial)",
        "M10":  "M10 machine screw clearance bore (11.0 mm nominal + 2 * free.radial)",
        "M12":  "M12 machine screw clearance bore (13.5 mm nominal + 2 * free.radial)",
    },
    "ArrmaGraniteWingSpacer.counterbore_bridge": {
        "stepped":  "OH5(b) two-layer stepped bridge (slot then square, support-free, no post-processing; default)",
        "membrane": "OH5(a) single-layer sacrificial plug above the counterbore step (poke/drill out after printing)",
        "none":     "unbridged annular counterbore step (requires support or serves as a DfAM C2 baseline)",
    },
}


class ArrmaGraniteWingSpacer:
    """Crack-resistant Open-X wing-mount spacer for Arrma Granite stand plates.

    Combines two full-thickness ``Z ∈ [0, thickness]`` ``R3`` rounded-rectangle
    end columns matched to the ``33.0 × 14.0 mm`` Arrma stand plates centered at
    ``(±hole_spacing / 2, 0)``, intersecting diagonal X-arms across the open
    center gap, and a compact central spine carrying a ``+Z`` Y-direction
    keyway groove. Origin ``(0, 0, 0)`` lies at the geometric center of the flat
    counterbore mating face (the print bed plane ``Z = 0``).

    Parameters
    ----------
    thickness : float
        Primary spacer thickness between the two mating faces (mm). Default ``20.0``.
    hole_spacing : float
        Center-to-center spacing along X between the two mounting holes (mm). Default ``40.0``.
    width : float
        Overall outer width along X spanning both stand columns (mm). Default ``54.0``.
    height : float
        Overall outer length along Y matching each stand pad (mm). Default ``33.0``.
    end_corner_radius : float
        Plan-view corner fillet radius on each ``33 × 14 mm`` end column (mm). Default ``3.0``.
    screw_size : Literal["M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12"]
        Metric fastener size controlling clearance bore diameter via
        ``METRIC_SIZES`` and ``profile.free.radial``. Sizes larger than ``"M4"``
        require enlarging ``boss_diameter`` and end-column dimensions to keep
        minimum wall thickness.
        Allowed values: ``"M2"``, ``"M2.5"``, ``"M3"``, ``"M4"``, ``"M5"``,
        ``"M6"``, ``"M8"``, ``"M10"``, ``"M12"``.
    boss_diameter : float
        Nominal outer diameter of each raised ``+Z`` locating boss (mm). Default ``7.0``.
    boss_height : float
        Height of each ``+Z`` locating boss above ``Z = thickness`` (mm). Default ``2.0``.
    arm_width : float
        In-plane structural width of each diagonal X-brace arm (mm). Default ``4.5``.
    center_spine_width : float
        Center spine width along X at ``X = 0`` (mm). Default ``7.0``.
    center_spine_length : float
        Center spine span along Y carrying the ``+Z`` Y-groove over the empty
        underside (mm). Default ``22.0``.
    center_groove_width : float
        Width along X of the recessed ``+Z`` center Y-direction groove (mm). Default ``2.5``.
    center_groove_depth : float
        Depth along ``-Z`` from ``Z = thickness`` of the center Y-direction groove
        (mm; set ``0.0`` to omit). Default ``4.5``.
    groove_chamfer : float
        45-degree entry bevel along the ``+Z`` mouth of the center groove (mm). Default ``0.3``.
    arm_fillet : float
        Vertical ``|Z`` blend radius at outer X-arm intersections with the center spine
        and end columns (mm). Default ``2.0``.
    window_fillet : float
        Vertical ``|Z`` blend radius inside the left and right triangular side
        cutouts (mm). Default ``2.0``.
    bed_chamfer : float
        45-degree elephant's-foot chamfer at ``Z = 0`` outer, window, and
        counterbore mouths (mm). Default ``0.4``.
    top_chamfer : float
        45-degree edge chamfer on the ``Z = thickness`` outer and window rims (mm). Default ``0.4``.
    boss_chamfer : float
        45-degree outer lead-in chamfer at the top of each ``+Z`` locating boss (mm). Default ``0.3``.
    bore_chamfer : float
        45-degree chamfer at the ``+Z`` exit of each through-bore (mm). Default ``0.2``.
    layer_height : float
        Target FDM layer height ``h`` used to size OH5 bridging steps (mm). Default ``0.2``.
    enable_honeycomb : bool
        Open the vertical Z-walls with an FDM self-supporting regular flat-top
        hexagon honeycomb lattice (horizontal top/bottom edges parallel to ``Y``
        on end columns and parallel to the arm axis on diagonal X-arms; ``30°``
        angled side walls; 32 cells total at 20 mm thickness) when ``True``.
        Default ``True``.
    honeycomb_deck : float
        Solid top and bottom horizontal deck thickness above/below Z-wall
        honeycomb cells (mm). Default ``3.0``.
    honeycomb_wall : float
        Minimum solid wall thickness preserved between adjacent honeycomb
        cells (mm). Default ``1.6``.
    honeycomb_web_thickness : float
        Solid inner X-wall thickness retained at each end column behind the
        recessed end-lobe honeycomb cells (mm). Default ``2.6``.
    counterbore_bridge : Literal["stepped", "membrane", "none"]
        DfAM OH5 strategy for the downward-facing counterbore step at
        ``Z = counterbore_depth``: ``"stepped"`` (OH5(b) two-layer slot-then-square
        bridge), ``"membrane"`` (OH5(a) single-layer sacrificial plug), or
        ``"none"`` (plain annular step).
    profile : ProfileSpec
        Tolerance profile or profile name resolved via
        :func:`vibe_cading.print_settings.resolve_profile`. ``None`` uses the
        active project default (``PRINT_PROFILE`` env or ``"fdm_standard"``).
    """

    def __init__(
        self,
        thickness: float = DEFAULT_THICKNESS,
        hole_spacing: float = DEFAULT_HOLE_SPACING,
        width: float = DEFAULT_WIDTH,
        height: float = DEFAULT_HEIGHT,
        end_corner_radius: float = DEFAULT_END_CORNER_RADIUS,
        screw_size: Literal["M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12"] = "M3",
        boss_diameter: float = DEFAULT_BOSS_DIAMETER,
        boss_height: float = DEFAULT_BOSS_HEIGHT,
        arm_width: float = DEFAULT_ARM_WIDTH,
        center_spine_width: float = DEFAULT_CENTER_SPINE_WIDTH,
        center_spine_length: float = DEFAULT_CENTER_SPINE_LENGTH,
        center_groove_width: float = DEFAULT_CENTER_GROOVE_WIDTH,
        center_groove_depth: float = DEFAULT_CENTER_GROOVE_DEPTH,
        groove_chamfer: float = DEFAULT_GROOVE_CHAMFER,
        arm_fillet: float = DEFAULT_ARM_FILLET,
        window_fillet: float = DEFAULT_WINDOW_FILLET,
        bed_chamfer: float = DEFAULT_BED_CHAMFER,
        top_chamfer: float = DEFAULT_TOP_CHAMFER,
        boss_chamfer: float = DEFAULT_BOSS_CHAMFER,
        bore_chamfer: float = DEFAULT_BORE_CHAMFER,
        layer_height: float = LAYER_HEIGHT,
        enable_honeycomb: bool = True,
        honeycomb_deck: float = DEFAULT_HONEYCOMB_DECK,
        honeycomb_wall: float = DEFAULT_HONEYCOMB_WALL,
        honeycomb_web_thickness: float = DEFAULT_HONEYCOMB_WEB_THICKNESS,
        counterbore_bridge: Literal["stepped", "membrane", "none"] = "stepped",
        profile: ProfileSpec = None,
    ) -> None:
        self.thickness = float(thickness)
        self.hole_spacing = float(hole_spacing)
        self.width = float(width)
        self.height = float(height)
        self.end_corner_radius = float(end_corner_radius)
        self.screw_size = screw_size.upper() if isinstance(screw_size, str) else screw_size
        self.boss_diameter = float(boss_diameter)
        self.boss_height = float(boss_height)
        self.arm_width = float(arm_width)
        self.center_spine_width = float(center_spine_width)
        self.center_spine_length = float(center_spine_length)
        self.center_groove_width = float(center_groove_width)
        self.center_groove_depth = float(center_groove_depth)
        self.groove_chamfer = float(groove_chamfer)
        self.arm_fillet = float(arm_fillet)
        self.window_fillet = float(window_fillet)
        self.bed_chamfer = float(bed_chamfer)
        self.top_chamfer = float(top_chamfer)
        self.boss_chamfer = float(boss_chamfer)
        self.bore_chamfer = float(bore_chamfer)
        self.layer_height = float(layer_height)
        self.enable_honeycomb = bool(enable_honeycomb)
        self.honeycomb_deck = float(honeycomb_deck)
        self.honeycomb_wall = float(honeycomb_wall)
        self.honeycomb_web_thickness = float(honeycomb_web_thickness)
        self.counterbore_bridge = counterbore_bridge
        self._profile = profile

        self._validate()
        self._solid: Solid = self._build()

    @property
    def tolerance(self) -> ToleranceProfile:
        """Resolved :class:`~vibe_cading.print_settings.ToleranceProfile`."""
        return resolve_profile(self._profile)

    @property
    def end_column_width(self) -> float:
        """Derived X width of each stand-mounting end column (``width - hole_spacing``) (mm)."""
        return self.width - self.hole_spacing

    @property
    def bore_diameter(self) -> float:
        """Printed screw clearance bore diameter (mm)."""
        nominal = METRIC_SIZES[self.screw_size]["clearance"]
        return nominal + 2.0 * self.tolerance.free.radial

    @property
    def counterbore_diameter(self) -> float:
        """Printed counterbore diameter sized via ``slip.radial`` around ``boss_diameter`` (mm)."""
        return self.boss_diameter + 2.0 * self.tolerance.slip.radial

    @property
    def counterbore_depth(self) -> float:
        """Printed counterbore depth sized via ``slip.axial`` above ``boss_height`` (mm)."""
        return self.boss_height + self.tolerance.slip.axial

    @property
    def total_height_z(self) -> float:
        """Overall Z height including the raised locating bosses (mm)."""
        return self.thickness + self.boss_height

    @property
    def hole_centers(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """XY centers of the left and right mounting holes (mm)."""
        half = self.hole_spacing / 2.0
        return ((-half, 0.0), (half, 0.0))

    @property
    def arm_angle_deg(self) -> float:
        """In-plane angle of the diagonal X-brace arms relative to the X-axis (deg)."""
        theta_rad, _ = self._arm_geometry()
        return math.degrees(theta_rad)

    @property
    def groove_floor_z(self) -> float:
        """Z coordinate of the center groove floor (equals ``thickness`` when omitted) (mm)."""
        return self.thickness - self.center_groove_depth

    @property
    def solid(self) -> Solid:
        """Valid single-solid of the wing spacer."""
        return self._solid

    def _arm_geometry(self) -> tuple[float, float]:
        """Return ``(theta_rad, half_length_mm)`` for the intersecting diagonal X-arms."""
        x_end_inner = self.hole_spacing / 2.0 - self.end_column_width / 2.0
        y_end_straight = self.height / 2.0 - self.end_corner_radius
        y_top_target = y_end_straight - max(self.arm_fillet, 2.0)
        r_target = math.hypot(x_end_inner, y_top_target)
        theta = math.atan2(y_top_target, x_end_inner) - math.asin((self.arm_width / 2.0) / r_target)
        half_length = (
            x_end_inner + _ARM_EMBED_X + (self.arm_width / 2.0) * math.sin(theta)
        ) / math.cos(theta)
        return theta, half_length

    @staticmethod
    def _flat_hex_pts(cu: float, cz: float, flat_h: float) -> list[tuple[float, float]]:
        """Return 6 CCW vertices of a regular flat-top hexagon centered at ``(cu, cz)``."""
        b = 0.5 * flat_h
        s = flat_h / math.sqrt(3.0)
        return [
            (cu - 0.5 * s, cz - b),
            (cu + 0.5 * s, cz - b),
            (cu + s, cz),
            (cu + 0.5 * s, cz + b),
            (cu - 0.5 * s, cz + b),
            (cu - s, cz),
        ]

    def _honeycomb_bay(
        self,
    ) -> tuple[float, float, float, float, list[float], list[float]]:
        """Return ``(y_lo, y_hi, h_cell, py, z_outer, z_inner)`` for end-lobe flat-top hexes."""
        y_lo = max(self.bore_diameter / 2.0 + 2.40, self.counterbore_diameter / 2.0 + 0.60)
        y_hi = self.height / 2.0 - self.end_corner_radius - 1.40
        z_lo = self.honeycomb_deck
        z_hi = self.thickness - self.honeycomb_deck
        bay_w = y_hi - y_lo
        bay_h = z_hi - z_lo

        h = self.layer_height
        step_2h = 2.0 * h
        w_grid = math.ceil((self.honeycomb_wall - 1e-9) / step_2h) * step_2h
        h_max_w = (bay_w - (math.sqrt(3.0) / 2.0) * w_grid) / (7.0 / (2.0 * math.sqrt(3.0)))
        h_cell = math.floor((min(h_max_w, bay_h) + 1e-9) / step_2h) * step_2h
        if h_cell <= 0.0:
            return y_lo, y_hi, h_cell, 0.0, [], []

        pz = h_cell + w_grid
        py = (math.sqrt(3.0) / 2.0) * pz
        n_outer = max(1, int((bay_h + w_grid + 1e-9) // pz))
        span_outer = n_outer * h_cell + (n_outer - 1) * w_grid
        z_bot_lo = math.ceil((z_lo - 1e-9) / h) * h
        z_bot_hi = math.floor((z_hi - span_outer + 1e-9) / h) * h
        z_bot_outer = min(
            z_bot_hi,
            max(z_bot_lo, round((z_lo + 0.5 * (bay_h - span_outer)) / h) * h),
        )
        z_outer = [z_bot_outer + 0.5 * h_cell + i * pz for i in range(n_outer)]
        z_inner = [z_bot_outer + 0.5 * h_cell + (i + 0.5) * pz for i in range(n_outer - 1)]
        return y_lo, y_hi, h_cell, py, z_outer, z_inner

    def _arm_honeycomb_geometry(self) -> tuple[float, float, float, list[float]]:
        """Return ``(u_c, u_hw_avail, h_arm, z_centers)`` for diagonal-arm flat-top hexes."""
        theta_rad, _ = self._arm_geometry()
        half_spine = self.center_spine_width / 2.0
        x_end_inner = self.hole_spacing / 2.0 - self.end_column_width / 2.0
        u_t_spine = (
            half_spine
            + self.arm_fillet * (1.0 + math.sin(theta_rad))
            + (self.arm_width / 2.0) * math.sin(theta_rad)
        ) / math.cos(theta_rad)
        u_t_win_outer = (
            x_end_inner
            - self.window_fillet * (1.0 + math.sin(theta_rad))
            - (self.arm_width / 2.0) * math.sin(theta_rad)
        ) / math.cos(theta_rad)
        u_lo_safe = max(
            u_t_spine - 0.55 * self.arm_fillet,
            (half_spine + 2.00 + (self.arm_width / 2.0 + 0.35) * math.sin(theta_rad))
            / math.cos(theta_rad),
        )
        u_hi_safe = min(
            u_t_win_outer + 0.50 * self.window_fillet,
            (x_end_inner - 2.00 - (self.arm_width / 2.0 + 0.35) * math.sin(theta_rad))
            / math.cos(theta_rad),
        )
        u_hw_avail = 0.5 * (u_hi_safe - u_lo_safe)

        z_lo = self.honeycomb_deck
        z_hi = self.thickness - self.honeycomb_deck
        bay_h = z_hi - z_lo

        h = self.layer_height
        step_2h = 2.0 * h
        w_grid = math.ceil((self.honeycomb_wall - 1e-9) / step_2h) * step_2h
        w_max_arm = min(3.40, 2.0 * u_hw_avail)
        h_max_arm = (math.sqrt(3.0) / 2.0) * w_max_arm
        h_arm = math.floor((min(h_max_arm, bay_h) + 1e-9) / step_2h) * step_2h
        if h_arm <= 0.0:
            return 0.5 * (u_lo_safe + u_hi_safe), u_hw_avail, h_arm, []

        w_arm = 2.0 * h_arm / math.sqrt(3.0)
        u_c = min(
            u_hi_safe - 0.5 * w_arm,
            max(u_lo_safe + 0.5 * w_arm, 0.5 * (u_t_spine + u_t_win_outer)),
        )

        pz_arm = h_arm + w_grid
        n_arm = max(1, int((bay_h + w_grid + 1e-9) // pz_arm))
        span_arm = n_arm * h_arm + (n_arm - 1) * w_grid
        z_bot_lo = math.ceil((z_lo - 1e-9) / h) * h
        z_bot_hi = math.floor((z_hi - span_arm + 1e-9) / h) * h
        z_bot_arm = min(
            z_bot_hi,
            max(z_bot_lo, round((z_lo + 0.5 * (bay_h - span_arm)) / h) * h),
        )
        z_centers = [z_bot_arm + 0.5 * h_arm + i * pz_arm for i in range(n_arm)]
        return u_c, u_hw_avail, h_arm, z_centers

    def _validate(self) -> None:
        """Validate parameter ranges and derived geometric feasibility."""
        positive_fields = (
            ("thickness", self.thickness),
            ("hole_spacing", self.hole_spacing),
            ("width", self.width),
            ("height", self.height),
            ("boss_diameter", self.boss_diameter),
            ("boss_height", self.boss_height),
            ("arm_width", self.arm_width),
            ("center_spine_width", self.center_spine_width),
            ("center_spine_length", self.center_spine_length),
            ("layer_height", self.layer_height),
        )
        for name, val in positive_fields:
            if val <= 0.0:
                raise ValueError(f"{name} ({val}) must be positive")

        non_negative_fields = (
            ("end_corner_radius", self.end_corner_radius),
            ("center_groove_width", self.center_groove_width),
            ("center_groove_depth", self.center_groove_depth),
            ("groove_chamfer", self.groove_chamfer),
            ("arm_fillet", self.arm_fillet),
            ("window_fillet", self.window_fillet),
            ("bed_chamfer", self.bed_chamfer),
            ("top_chamfer", self.top_chamfer),
            ("boss_chamfer", self.boss_chamfer),
            ("bore_chamfer", self.bore_chamfer),
        )
        for name, val in non_negative_fields:
            if val < 0.0:
                raise ValueError(f"{name} ({val}) must be non-negative")

        if self.screw_size not in METRIC_SIZES:
            raise ValueError(
                f"Unsupported screw_size {self.screw_size!r}; "
                f"expected one of {sorted(METRIC_SIZES.keys())}"
            )
        if self.counterbore_bridge not in _VALID_BRIDGE_MODES:
            raise ValueError(
                f"Unsupported counterbore_bridge {self.counterbore_bridge!r}; "
                f"expected one of {sorted(_VALID_BRIDGE_MODES)}"
            )

        end_w = self.end_column_width
        if end_w <= 0.0:
            raise ValueError(
                f"width ({self.width:.3f} mm) must exceed hole_spacing ({self.hole_spacing:.3f} mm)"
            )
        max_body_chamfer = max(self.bed_chamfer, self.top_chamfer)
        if self.end_corner_radius > 0.0 and self.end_corner_radius <= max_body_chamfer:
            raise ValueError(
                f"end_corner_radius ({self.end_corner_radius:.3f} mm) must be 0 or exceed "
                f"max(bed_chamfer, top_chamfer) ({max_body_chamfer:.3f} mm)"
            )
        max_end_r = min(end_w, self.height) / 2.0 - 1e-3
        if self.end_corner_radius >= max_end_r:
            raise ValueError(
                f"end_corner_radius ({self.end_corner_radius:.3f} mm) must be < "
                f"min(end_column_width, height)/2 ({max_end_r:.3f} mm)"
            )
        if self.center_spine_length > self.height + 1e-6:
            raise ValueError(
                f"center_spine_length ({self.center_spine_length:.3f} mm) must not exceed "
                f"height ({self.height:.3f} mm)"
            )

        r_cb = self.counterbore_diameter / 2.0
        if self.boss_diameter <= self.bore_diameter + 2.0 * _MIN_WALL:
            raise ValueError(
                f"boss_diameter ({self.boss_diameter:.3f} mm) leaves insufficient wall "
                f"around bore_diameter ({self.bore_diameter:.3f} mm); need >= {2.0 * _MIN_WALL:.2f} mm total"
            )
        if self.boss_chamfer >= self.boss_height:
            raise ValueError(
                f"boss_chamfer ({self.boss_chamfer:.3f} mm) must be < boss_height ({self.boss_height:.3f} mm)"
            )
        if self.boss_chamfer + self.bore_chamfer >= (self.boss_diameter - self.bore_diameter) / 2.0:
            raise ValueError(
                "boss_chamfer + bore_chamfer consumes the entire boss top land"
            )
        if self.bore_chamfer >= self.boss_height:
            raise ValueError(
                f"bore_chamfer ({self.bore_chamfer:.3f} mm) must be < boss_height ({self.boss_height:.3f} mm)"
            )

        if end_w / 2.0 - r_cb < _MIN_WALL:
            raise ValueError(
                f"Outer radial wall around counterbore ({end_w / 2.0 - r_cb:.3f} mm) is below "
                f"minimum {_MIN_WALL:.2f} mm"
            )
        if self.height / 2.0 - r_cb < _MIN_WALL:
            raise ValueError(
                f"Fore-aft outer wall around counterbore ({self.height / 2.0 - r_cb:.3f} mm) "
                f"is below minimum {_MIN_WALL:.2f} mm"
            )
        if self.bed_chamfer >= self.counterbore_depth:
            raise ValueError(
                f"bed_chamfer ({self.bed_chamfer:.3f} mm) must be < counterbore_depth "
                f"({self.counterbore_depth:.3f} mm)"
            )

        min_thickness = self.counterbore_depth + 2.0 * self.layer_height + self.top_chamfer
        if self.thickness <= min_thickness:
            raise ValueError(
                f"thickness ({self.thickness:.3f} mm) must exceed "
                f"counterbore_depth + 2*layer_height + top_chamfer ({min_thickness:.3f} mm)"
            )

        # Diagonal X-arm and Open-X side-window feasibility
        if self.arm_width < _MIN_WALL + 2.0 * max_body_chamfer:
            raise ValueError(
                f"arm_width ({self.arm_width:.3f} mm) too narrow after edge chamfers"
            )
        x_end_inner = self.hole_spacing / 2.0 - end_w / 2.0
        y_end_straight = self.height / 2.0 - self.end_corner_radius
        y_top_target = y_end_straight - max(self.arm_fillet, 2.0)
        if y_top_target <= self.arm_width / 2.0 + 1.0:
            raise ValueError(
                f"End column straight span ({y_end_straight:.3f} mm) leaves insufficient height "
                f"to anchor {self.arm_width:.3f} mm X-arms cleanly"
            )
        r_target = math.hypot(x_end_inner, y_top_target)
        if (self.arm_width / 2.0) >= r_target:
            raise ValueError(
                f"arm_width ({self.arm_width:.3f} mm) exceeds radial reach ({r_target:.3f} mm)"
            )
        theta_rad, _ = self._arm_geometry()
        if theta_rad <= 0.05:
            raise ValueError(
                f"Derived X-arm angle ({math.degrees(theta_rad):.2f} deg) too shallow for Open-X truss"
            )
        y_win_outer = x_end_inner * math.tan(theta_rad) - (self.arm_width / 2.0) / math.cos(theta_rad)
        if y_win_outer <= 1.0:
            raise ValueError(
                f"Side window opening at end column ({y_win_outer:.3f} mm) collapsed"
            )
        half_spine = self.center_spine_width / 2.0
        x_window_apex = (self.arm_width / 2.0) / math.sin(theta_rad)
        if x_window_apex <= half_spine + 0.3:
            raise ValueError(
                f"center_spine_width ({self.center_spine_width:.3f} mm) overlaps the "
                f"X-arm junction at X = {x_window_apex:.3f} mm"
            )
        if x_end_inner <= x_window_apex + 1.5:
            raise ValueError(
                f"Open-X side window collapses between X = {x_window_apex:.3f} mm and "
                f"end column X = {x_end_inner:.3f} mm"
            )

        y_spine_arm = half_spine * math.tan(theta_rad) + (self.arm_width / 2.0) / math.cos(theta_rad)
        arm_tangent = self.arm_fillet * math.tan((math.pi / 2.0 - theta_rad) / 2.0)
        if y_spine_arm + arm_tangent >= self.center_spine_length / 2.0 - 0.5:
            raise ValueError(
                f"center_spine_length ({self.center_spine_length:.3f} mm) too short to clear "
                f"X-arm junction + fillet (requires > {2.0 * (y_spine_arm + arm_tangent + 0.5):.2f} mm)"
            )
        if self.window_fillet > 0.0:
            win_apex_tan = self.window_fillet / math.tan(theta_rad)
            win_outer_tan = self.window_fillet / math.tan((math.pi / 2.0 - theta_rad) / 2.0)
            sloped_len = math.hypot(x_end_inner - x_window_apex, y_win_outer)
            if win_apex_tan + win_outer_tan >= sloped_len - 0.5 or 2.0 * win_outer_tan >= 2.0 * y_win_outer - 0.5:
                raise ValueError(
                    f"window_fillet ({self.window_fillet:.3f} mm) too large for side window span"
                )

        # Center spine and recessed Y-direction groove feasibility
        if self.center_groove_depth > 0.0:
            if self.center_groove_width <= 0.0:
                raise ValueError(
                    "center_groove_width must be positive when center_groove_depth > 0"
                )
            if self.groove_chamfer >= self.center_groove_depth:
                raise ValueError(
                    f"groove_chamfer ({self.groove_chamfer:.3f} mm) must be < "
                    f"center_groove_depth ({self.center_groove_depth:.3f} mm)"
                )
            groove_wall = (
                (self.center_spine_width - self.center_groove_width) / 2.0
                - self.groove_chamfer
                - max_body_chamfer
            )
            if groove_wall < _MIN_WALL:
                raise ValueError(
                    f"Remaining spine wall beside groove ({groove_wall:.3f} mm) "
                    f"is below minimum {_MIN_WALL:.2f} mm"
                )
            floor_remaining = self.thickness - self.center_groove_depth
            if floor_remaining <= max(self.bed_chamfer, _MIN_WALL):
                raise ValueError(
                    f"center_groove_depth ({self.center_groove_depth:.3f} mm) leaves "
                    f"insufficient thickness ({floor_remaining:.3f} mm)"
                )
        elif self.center_spine_width < _MIN_WALL + 2.0 * max_body_chamfer:
            raise ValueError(
                f"center_spine_width ({self.center_spine_width:.3f} mm) too narrow after edge chamfers"
            )

        # Z-wall regular flat-top hexagon honeycomb lattice validation
        if self.enable_honeycomb:
            for name, val in (
                ("honeycomb_deck", self.honeycomb_deck),
                ("honeycomb_wall", self.honeycomb_wall),
                ("honeycomb_web_thickness", self.honeycomb_web_thickness),
            ):
                if val <= 0.0:
                    raise ValueError(f"{name} ({val}) must be positive when enable_honeycomb is True")
            min_deck = self.counterbore_depth + 2.0 * self.layer_height
            if self.honeycomb_deck < min_deck - 1e-6:
                raise ValueError(
                    f"honeycomb_deck ({self.honeycomb_deck:.3f} mm) must be >= "
                    f"counterbore_depth + 2*layer_height ({min_deck:.3f} mm)"
                )
            if self.honeycomb_wall < _MIN_WALL:
                raise ValueError(
                    f"honeycomb_wall ({self.honeycomb_wall:.3f} mm) is below minimum {_MIN_WALL:.2f} mm"
                )
            if self.honeycomb_web_thickness < _MIN_WALL:
                raise ValueError(
                    f"honeycomb_web_thickness ({self.honeycomb_web_thickness:.3f} mm) is below minimum {_MIN_WALL:.2f} mm"
                )
            if self.honeycomb_web_thickness > end_w - _MIN_WALL:
                raise ValueError(
                    f"honeycomb_web_thickness ({self.honeycomb_web_thickness:.3f} mm) leaves insufficient "
                    f"pocket depth in end_column_width ({end_w:.3f} mm)"
                )

            y_lo, y_hi, h_cell, _, z_outer, _ = self._honeycomb_bay()
            z_lo = self.honeycomb_deck
            z_hi = self.thickness - self.honeycomb_deck
            bay_w = y_hi - y_lo
            bay_h = z_hi - z_lo
            if (
                h_cell < 1.2
                or bay_w < 2.0 * h_cell / math.sqrt(3.0) + 1e-6
                or not z_outer
                or z_outer[0] - 0.5 * h_cell < z_lo - 1e-6
                or z_outer[-1] + 0.5 * h_cell > z_hi + 1e-6
            ):
                raise ValueError(
                    f"End-lobe flat-top honeycomb cell height ({h_cell:.3f} mm across flats) "
                    f"does not fit bay ({bay_w:.3f} x {bay_h:.3f} mm)"
                )

            _, u_hw_avail, h_arm, z_centers = self._arm_honeycomb_geometry()
            if (
                u_hw_avail < 0.8
                or h_arm < 1.2
                or not z_centers
                or z_centers[0] - 0.5 * h_arm < z_lo - 1e-6
                or z_centers[-1] + 0.5 * h_arm > z_hi + 1e-6
            ):
                raise ValueError(
                    f"Diagonal arm flat-top honeycomb cell height ({h_arm:.3f} mm) "
                    f"does not fit arm bay (u_hw_avail={u_hw_avail:.3f}, bay_h={bay_h:.3f} mm)"
                )

    def _build_end_column(self, center_x: float) -> Solid:
        """Build one full-thickness rounded-rectangle mounting column at ``center_x``."""
        return rounded_box_b123d(
            self.end_column_width,
            self.height,
            self.thickness,
            self.end_corner_radius,
            center=(center_x, 0.0, 0.0),
        )

    def _build_center_groove_cutter(self, bd) -> Solid:
        """Build the XZ-extruded full-Y cutter for the ``+Z`` center indexing groove."""
        hgw = self.center_groove_width / 2.0
        z_floor = self.thickness - self.center_groove_depth
        z_top = self.thickness
        z_over = self.thickness + _THROUGH_OVERCUT
        y_span = self.height + 2.0 * _THROUGH_OVERCUT
        gc = self.groove_chamfer

        pts_xz: list[tuple[float, float]] = [(-hgw, z_floor), (hgw, z_floor)]
        if gc > 0.0:
            pts_xz.extend([
                (hgw, z_top - gc),
                (hgw + gc, z_top),
                (hgw + gc, z_over),
                (-hgw - gc, z_over),
                (-hgw - gc, z_top),
                (-hgw, z_top - gc),
            ])
        else:
            pts_xz.extend([(hgw, z_over), (-hgw, z_over)])

        wire = bd.Wire.make_polygon([(px, 0.0, pz) for px, pz in pts_xz], close=True)
        return Solid.from_native(
            bd.extrude(bd.Face(wire), amount=y_span / 2.0, dir=(0.0, 1.0, 0.0), both=True)
        )

    def _build_end_column_honeycomb_cutter(self, bd) -> Solid:
        """Build the recessed regular flat-top hexagon cutter for all 4 end-column lobes."""
        y_lo, y_hi, h_cell, py, z_outer, z_inner = self._honeycomb_bay()
        yc = 0.5 * (y_lo + y_hi)

        if z_inner:
            y_inner = yc - 0.5 * py
            y_outer = yc + 0.5 * py
            cell_coords = [(y_outer, zc) for zc in z_outer] + [(y_inner, zc) for zc in z_inner]
        else:
            cell_coords = [(yc, zc) for zc in z_outer]

        x_end_inner = self.hole_spacing / 2.0 - self.end_column_width / 2.0
        x_inner_web = x_end_inner + self.honeycomb_web_thickness
        pocket_depth = self.end_column_width - self.honeycomb_web_thickness + _THROUGH_OVERCUT

        parts = []
        for sx in (-1.0, 1.0):
            x0 = sx * x_inner_web
            for sy in (-1.0, 1.0):
                for cy_off, cz in cell_coords:
                    pts = self._flat_hex_pts(sy * cy_off, cz, h_cell)
                    wire = bd.Wire.make_polygon([(x0, px, pz_pt) for px, pz_pt in pts], close=True)
                    parts.append(
                        bd.extrude(bd.Face(wire), amount=pocket_depth, dir=(sx, 0.0, 0.0))
                    )

        return Solid.from_native(bd.Compound(children=parts))

    def _build_arm_honeycomb_cutter(self, bd) -> Solid:
        """Build the stacked regular flat-top hexagon cutter across all 4 diagonal arm spans."""
        theta_rad, _ = self._arm_geometry()
        u_c, _, h_arm, z_centers = self._arm_honeycomb_geometry()
        half_extrude = self.arm_width / 2.0 + 0.35 * max(self.arm_fillet, self.window_fillet) + 0.40

        parts = []
        for arm_sign in (-1.0, 1.0):
            alpha = arm_sign * theta_rad
            ca = math.cos(alpha)
            sa = math.sin(alpha)
            nx = sa
            ny = -ca
            for end_sign in (-1.0, 1.0):
                uc = end_sign * u_c
                for zc_h in z_centers:
                    pts = self._flat_hex_pts(uc, zc_h, h_arm)
                    wire = bd.Wire.make_polygon(
                        [(pu * ca, pu * sa, pz_pt) for pu, pz_pt in pts],
                        close=True,
                    )
                    parts.append(
                        bd.extrude(
                            bd.Face(wire),
                            amount=half_extrude,
                            dir=(nx, ny, 0.0),
                            both=True,
                        )
                    )

        return Solid.from_native(bd.Compound(children=parts))

    def _build_hole_cutter(self, bd, hx: float, hy: float) -> Solid:
        """Build the composite cutter for one counterbored, OH5-bridged through-hole."""
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        r_bore = self.bore_diameter / 2.0
        r_cb = self.counterbore_diameter / 2.0
        z_cb = self.counterbore_depth
        h = self.layer_height
        eps = _BOOLEAN_OVERLAP

        # 1. Counterbore cylinder: extends past Z = 0 to clear the bed face cleanly.
        cb_height = z_cb + _THROUGH_OVERCUT
        parts: list[Solid] = [
            Solid.from_native(
                bd.Pos(hx, hy, -_THROUGH_OVERCUT)
                * bd.Cylinder(radius=r_cb, height=cb_height, align=align_min)
            )
        ]

        # 2. 45-degree elephant's-foot / entry chamfer around the counterbore mouth.
        if self.bed_chamfer > 0.0:
            z_top_cone = min(z_cb - 0.01, self.bed_chamfer + eps)
            r_top_cone = r_cb + self.bed_chamfer - z_top_cone
            r_bot_cone = r_cb + self.bed_chamfer + _THROUGH_OVERCUT
            if r_top_cone > 0.01:
                parts.append(
                    Solid.from_native(
                        bd.Pos(hx, hy, -_THROUGH_OVERCUT)
                        * bd.Cone(
                            bottom_radius=r_bot_cone,
                            top_radius=r_top_cone,
                            height=z_top_cone + _THROUGH_OVERCUT,
                            align=align_min,
                        )
                    )
                )

        # 3. OH5 counterbore roof strategy and through-bore extrusion.
        if self.counterbore_bridge == "stepped":
            # Layer 1 (Z ∈ [z_cb, z_cb + h]): narrow to Y-strip slot inside Ø counterbore.
            # Two symmetric D-segments bridge cleanly along X with span 2*sqrt(r_cb^2 - r_bore^2).
            dx = math.sqrt(r_cb * r_cb - r_bore * r_bore)
            z_s = z_cb - eps
            slot_wire = bd.Wire([
                bd.Line((hx - dx, hy - r_bore, z_s), (hx + dx, hy - r_bore, z_s)),
                bd.ThreePointArc(
                    (hx + dx, hy - r_bore, z_s),
                    (hx + r_cb, hy, z_s),
                    (hx + dx, hy + r_bore, z_s),
                ),
                bd.Line((hx + dx, hy + r_bore, z_s), (hx - dx, hy + r_bore, z_s)),
                bd.ThreePointArc(
                    (hx - dx, hy + r_bore, z_s),
                    (hx - r_cb, hy, z_s),
                    (hx - dx, hy - r_bore, z_s),
                ),
            ])
            parts.append(
                Solid.from_native(
                    bd.extrude(bd.Face(slot_wire), amount=h + eps, dir=(0.0, 0.0, 1.0))
                )
            )

            # Layer 2 (Z ∈ [z_cb + h, z_cb + 2h]): narrow to D_bore x D_bore square.
            # Left/right end caps bridge cleanly along Y across span D_bore.
            parts.append(
                Solid.from_native(
                    bd.Pos(hx, hy, z_cb + h - eps)
                    * bd.Box(self.bore_diameter, self.bore_diameter, h + eps, align=align_min)
                )
            )
            z_bore_start = z_cb + 2.0 * h - eps
        elif self.counterbore_bridge == "membrane":
            # OH5(a): skip 1 layer (h) above z_cb to leave a solid sacrificial plug.
            z_bore_start = z_cb + h
        else:
            z_bore_start = z_cb - eps

        z_bore_top = self.total_height_z + _THROUGH_OVERCUT
        parts.append(
            Solid.from_native(
                bd.Pos(hx, hy, z_bore_start)
                * bd.Cylinder(radius=r_bore, height=z_bore_top - z_bore_start, align=align_min)
            )
        )

        # 4. 45-degree top chamfer at the +Z bore mouth on top of the locating boss.
        if self.bore_chamfer > 0.0:
            z_cone_bot = self.total_height_z - self.bore_chamfer - eps
            r_cone_bot = max(0.01, r_bore - eps)
            r_cone_top = r_bore + self.bore_chamfer + _THROUGH_OVERCUT
            parts.append(
                Solid.from_native(
                    bd.Pos(hx, hy, z_cone_bot)
                    * bd.Cone(
                        bottom_radius=r_cone_bot,
                        top_radius=r_cone_top,
                        height=self.total_height_z + _THROUGH_OVERCUT - z_cone_bot,
                        align=align_min,
                    )
                )
            )

        cutter = parts[0]
        for extra in parts[1:]:
            cutter = cutter.union(extra)
        return cutter

    def _select_vertical_junctions(
        self, bd, body_bd
    ) -> tuple[list, list, list]:
        """Partition Open-X vertical ``|Z`` junction edges into window, spine, and cap groups."""
        x_end_inner = self.hole_spacing / 2.0 - self.end_column_width / 2.0
        y_end_straight = self.height / 2.0 - self.end_corner_radius
        half_spine = self.center_spine_width / 2.0
        theta_rad, _ = self._arm_geometry()
        y_win_outer = x_end_inner * math.tan(theta_rad) - (self.arm_width / 2.0) / math.cos(theta_rad)

        window_edges: list = []
        spine_arm_edges: list = []
        arm_cap_edges: list = []

        for edge in body_bd.edges().filter_by(bd.Axis.Z):
            c = edge.center()
            ax = abs(c.X)
            ay = abs(c.Y)
            if half_spine + 0.2 < ax < x_end_inner + 0.3 and ay < y_win_outer + 0.5:
                window_edges.append(edge)
            elif abs(ax - half_spine) < 0.3 and 1.0 < ay < self.center_spine_length / 2.0 - 1.0:
                spine_arm_edges.append(edge)
            elif abs(ax - x_end_inner) < 0.3 and y_win_outer + 1.0 < ay < y_end_straight - 0.3:
                arm_cap_edges.append(edge)

        return window_edges, spine_arm_edges, arm_cap_edges

    def _build(self) -> Solid:
        """Construct the Open-X spacer solid with compact center spine and ``+Z`` Y-groove."""
        bd = require_build123d("ArrmaGraniteWingSpacer")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        theta_rad, half_len = self._arm_geometry()
        theta_deg = math.degrees(theta_rad)

        # 1. Build compact center spine and both diagonal X-brace arms extruded 0 -> thickness.
        body = Solid.from_native(
            bd.Box(
                self.center_spine_width,
                self.center_spine_length,
                self.thickness,
                align=align_min,
            )
        )
        for arm_sign in (1.0, -1.0):
            arm = Solid.from_native(
                bd.Rot(0.0, 0.0, arm_sign * theta_deg)
                * bd.Box(2.0 * half_len, self.arm_width, self.thickness, align=align_min)
            )
            body = body.union(arm)

        # 2. Union left and right 33 x 14 mm R3 vertical mounting end columns.
        for hx, _ in self.hole_centers:
            body = body.union(self._build_end_column(hx))

        # 3. Blend vertical |Z junction corners inside the side windows and at outer arm roots
        #    before chamfering <Z and >Z horizontal rims.
        b_body = bd.Solid(body.to_ocp())
        window_edges, spine_arm_edges, arm_cap_edges = self._select_vertical_junctions(bd, b_body)
        assert len(window_edges) == 6, f"Expected 6 side-window vertical edges, got {len(window_edges)}"
        assert len(spine_arm_edges) == 4, (
            f"Expected 4 spine-to-arm vertical edges, got {len(spine_arm_edges)}"
        )
        assert len(arm_cap_edges) == 4, (
            f"Expected 4 arm-to-cap vertical edges, got {len(arm_cap_edges)}"
        )

        if self.window_fillet > 0.0:
            b_body = b_body.fillet(self.window_fillet, window_edges)
        if self.arm_fillet > 0.0:
            # Re-query after window fillet because OCCT rebuilds underlying B-rep edge identity.
            _, spine_arm_edges, arm_cap_edges = self._select_vertical_junctions(bd, b_body)
            assert len(spine_arm_edges) == 4, (
                f"Expected 4 spine-to-arm edges post-window fillet, got {len(spine_arm_edges)}"
            )
            assert len(arm_cap_edges) == 4, (
                f"Expected 4 arm-to-cap edges post-window fillet, got {len(arm_cap_edges)}"
            )
            b_body = b_body.fillet(self.arm_fillet, spine_arm_edges + arm_cap_edges)

        # 4. Chamfer bottom (elephant's foot) and top body rims before boss union and groove cut
        #    so raised boss roots remain square and groove walls stay straight up to their bevel.
        if self.bed_chamfer > 0.0:
            bot_edges = [
                e
                for e in b_body.edges()
                if abs(e.bounding_box().min.Z) < 1e-5
                and abs(e.bounding_box().max.Z) < 1e-5
            ]
            b_body = b_body.chamfer(self.bed_chamfer, None, bot_edges)
        if self.top_chamfer > 0.0:
            top_edges = [
                e
                for e in b_body.edges()
                if e.bounding_box().min.Z > self.thickness - 1e-5
                and e.bounding_box().max.Z > self.thickness - 1e-5
            ]
            b_body = b_body.chamfer(self.top_chamfer, None, top_edges)

        body = Solid.from_native(b_body)

        # 5. Union pre-chamfered circular locating bosses on +Z.
        r_boss = self.boss_diameter / 2.0
        for hx, hy in self.hole_centers:
            boss = (
                bd.Pos(hx, hy, self.thickness - _BOSS_ROOT_EMBED)
                * bd.Cylinder(
                    radius=r_boss,
                    height=self.boss_height + _BOSS_ROOT_EMBED,
                    align=align_min,
                )
            )
            if self.boss_chamfer > 0.0:
                boss = boss.chamfer(
                    self.boss_chamfer,
                    None,
                    boss.faces().sort_by(bd.Axis.Z)[-1].edges(),
                )
            body = body.union(Solid.from_native(boss))

        # 6. Cut the full-Y +Z center indexing groove (2.5 x 4.5 mm with 0.3 mm entry bevel).
        if self.center_groove_depth > 0.0:
            body = body.cut(self._build_center_groove_cutter(bd))

        # 7. Cut counterbored, chamfered, OH5-bridged mounting holes.
        for hx, hy in self.hole_centers:
            body = body.cut(self._build_hole_cutter(bd, hx, hy))

        # 8. Open vertical Z-walls with regular flat-top hexagon honeycomb lattice.
        if self.enable_honeycomb:
            body = body.cut(self._build_end_column_honeycomb_cutter(bd))
            body = body.cut(self._build_arm_honeycomb_cutter(bd))

        assert body.solid_count == 1, f"Expected single solid, got {body.solid_count}"
        assert bd.Solid(body.to_ocp()).is_valid, "Constructed ArrmaGraniteWingSpacer solid is invalid"
        return body
