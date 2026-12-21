# SPDX-License-Identifier: Apache-2.0

"""Pure-math specification for FDM-printable high-torque timing belts and pulleys.

Strictly kernel-free (no ``build123d`` / ``cadquery`` / ``OCP`` imports).
Defines the curvilinear HTD-style tooth profile, symmetric two-half pulley
axial stackup, exact two-pulley belt-loop solver in millimetres, and installed
belt pitch-path sampling.
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass


@dataclass(frozen=True)
class BeltProfileSpec:
    """Geometric parameters for an FDM timing belt and symmetric 2-half pulley.

    Defaults target a 4.0 mm curvilinear (HTD-4M) high-torque tooth profile:
    - Deep 1.25 mm rounded teeth with 22 deg belt flanks and 32 deg
      involute-relieved pulley mouths resist ratcheting while eliminating
      entry/exit clipping down to small pulleys (12T+).
    - Symmetric 2-half pulley (two identical 3.80 mm halves = 7.60 mm
      assembled, exact 19 x 0.20 mm layers per half) gives crisp 90 deg
      flanges on both sides, zero overhangs, zero bridges, and a wide 5.60 mm
      TPU 95A belt.
    """

    pitch: float = 4.0
    total_width: float = 7.60  # 2 x 3.80 mm exact 0.20 mm layers
    flange_height: float = 0.80  # 4 layers (>= 4h floor min) on each outer face
    flange_radial_overhang: float = 1.00  # extends 1.00 mm past R_tip
    axial_clearance: float = 0.40  # 0.20 mm per side -> 5.60 mm belt in 6.00 mm channel
    belt_backing_thickness: float = 1.35  # 3x 0.45 mm TPU 95A perimeters (use ~1.0 mm for 72D)
    belt_flank_angle_deg: float = 22.0  # steep curvilinear belt tooth flanks (anti-skip)
    pulley_flank_angle_deg: float = 32.0  # involute-relieved pulley mouth (zero 12T+ entry clip)
    tip_radial_clearance: float = 0.12  # pulley tooth crest -> belt root
    root_radial_clearance: float = 0.25  # belt tooth tip -> pulley groove root
    flank_clearance: float = 0.26  # tangential clearance per flank (PETG + TPU 95A + stretch)

    # Ratios relative to pitch (P = 4.0 mm -> h_b=1.25, r_tip=0.52, r_root=0.28, r_mouth=0.44)
    tooth_height_ratio: float = 0.3125
    belt_tip_radius_ratio: float = 0.13
    belt_root_fillet_ratio: float = 0.07
    pulley_mouth_fillet_ratio: float = 0.11

    def __post_init__(self) -> None:
        if self.pitch < 2.5:
            raise ValueError(f"pitch must be >= 2.5 mm for FDM printing, got {self.pitch}")
        if self.flange_height < 0.0:
            raise ValueError(f"flange_height must be >= 0, got {self.flange_height}")
        if self.flange_radial_overhang < 0.0:
            raise ValueError(
                f"flange_radial_overhang must be >= 0, got {self.flange_radial_overhang}"
            )
        if self.axial_clearance < 0.0:
            raise ValueError(f"axial_clearance must be >= 0, got {self.axial_clearance}")
        if self.tip_radial_clearance < 0.0:
            raise ValueError(
                f"tip_radial_clearance must be >= 0, got {self.tip_radial_clearance}"
            )
        if self.root_radial_clearance < 0.0:
            raise ValueError(
                f"root_radial_clearance must be >= 0, got {self.root_radial_clearance}"
            )
        if self.flank_clearance < 0.0:
            raise ValueError(f"flank_clearance must be >= 0, got {self.flank_clearance}")
        if self.channel_height <= 1.0:
            raise ValueError(
                f"Flanges consume too much of total_width ({self.total_width} mm); "
                f"channel_height={self.channel_height:.2f} mm"
            )
        if self.belt_width <= 0.5:
            raise ValueError(f"belt_width must be > 0.5 mm, got {self.belt_width:.2f}")
        if self.belt_backing_thickness < 0.8:
            raise ValueError(
                f"belt_backing_thickness must be >= 0.8 mm, got {self.belt_backing_thickness}"
            )
        # Validate tooth profile fits cleanly within half-pitch
        _, _, x3_p, _, _, _ = _tooth_arc_params(
            height=self.pulley_groove_depth,
            tip_radius=self.pulley_groove_bottom_radius,
            root_fillet=self.pulley_mouth_fillet,
            flank_angle_deg=self.pulley_flank_angle_deg,
        )
        if x3_p >= 0.48 * self.pitch:
            raise ValueError(
                f"Pulley groove half-width ({x3_p:.3f} mm) exceeds half-pitch "
                f"({0.5 * self.pitch:.3f} mm); reduce flank_clearance or radii."
            )

    @property
    def half_width(self) -> float:
        """Axial height of one printable symmetric pulley half (mm)."""
        return 0.5 * self.total_width

    @property
    def channel_height(self) -> float:
        """Clear axial channel width between the two inner flange faces (mm)."""
        return self.total_width - 2.0 * self.flange_height

    @property
    def belt_width(self) -> float:
        """Belt axial width (Z print height, mm)."""
        return self.channel_height - self.axial_clearance

    @property
    def belt_z_offset(self) -> float:
        """Z coordinate of belt bottom face when centered inside the pulley channel."""
        return self.flange_height + 0.5 * self.axial_clearance

    @property
    def pitch_line_offset(self) -> float:
        """Distance from belt inner root to neutral bending pitch line (mid-backing)."""
        return 0.5 * self.belt_backing_thickness

    @property
    def belt_tooth_height(self) -> float:
        return self.tooth_height_ratio * self.pitch

    @property
    def belt_tip_radius(self) -> float:
        return self.belt_tip_radius_ratio * self.pitch

    @property
    def belt_root_fillet(self) -> float:
        return self.belt_root_fillet_ratio * self.pitch

    @property
    def pulley_groove_depth(self) -> float:
        return (
            self.belt_tooth_height
            + self.root_radial_clearance
            - self.tip_radial_clearance
        )

    @property
    def pulley_groove_bottom_radius(self) -> float:
        return self.belt_tip_radius + self.flank_clearance

    @property
    def pulley_mouth_fillet(self) -> float:
        return self.pulley_mouth_fillet_ratio * self.pitch

    def pulley_pitch_radius(self, teeth: int) -> float:
        """Pitch circle radius ``R_p = N * P / (2 * pi)`` (mm)."""
        return (teeth * self.pitch) / (2.0 * math.pi)

    def pulley_tip_radius(self, teeth: int) -> float:
        """Outer tooth crest radius of the pulley (mm)."""
        return (
            self.pulley_pitch_radius(teeth)
            - self.pitch_line_offset
            - self.tip_radial_clearance
        )

    def pulley_root_radius(self, teeth: int) -> float:
        """Minimum radius at the bottom of each pulley tooth groove (mm)."""
        return self.pulley_tip_radius(teeth) - self.pulley_groove_depth

    def pulley_flange_radius(self, teeth: int) -> float:
        """Outer radius of the belt-retention flange (or tip radius if flangeless, mm)."""
        if self.flange_height <= 0.0:
            return self.pulley_tip_radius(teeth)
        return self.pulley_tip_radius(teeth) + self.flange_radial_overhang


def _tooth_arc_params(
    height: float,
    tip_radius: float,
    root_fillet: float,
    flank_angle_deg: float,
) -> tuple[float, float, float, float, float, float]:
    """Compute C1-tangent arc-line-arc transition coordinates for a curvilinear tooth.

    Returns ``(x1, x2, x3, y1, y2, yc_tip)`` where:
    - ``|s| <= x1``: circular tip arc of radius ``tip_radius`` centered at ``(0, yc_tip)``
    - ``x1 < |s| < x2``: straight flank tangent at angle ``flank_angle_deg`` from vertical
    - ``x2 <= |s| <= x3``: circular root fillet of radius ``root_fillet`` centered at
      ``(x3, root_fillet)`` tangent to ``y = 0`` at ``|s| = x3``.
    """
    alpha = math.radians(flank_angle_deg)
    ca = math.cos(alpha)
    sa = math.sin(alpha)
    yc_tip = height - tip_radius
    x1 = tip_radius * ca
    y1 = yc_tip + tip_radius * sa
    y2 = root_fillet * (1.0 - sa)
    if y1 < y2:
        raise ValueError(
            f"Tooth radii too large for height={height:.3f} mm: y1={y1:.3f} < y2={y2:.3f}"
        )
    x2 = x1 + (y1 - y2) * math.tan(alpha)
    x3 = x2 + root_fillet * ca
    return x1, x2, x3, y1, y2, yc_tip


def _eval_curvilinear_profile(
    s: float,
    height: float,
    tip_radius: float,
    root_fillet: float,
    flank_angle_deg: float,
) -> float:
    """Evaluate C1-continuous curvilinear tooth height y(s) in [0, height]."""
    x1, x2, x3, y1, y2, yc_tip = _tooth_arc_params(
        height, tip_radius, root_fillet, flank_angle_deg
    )
    a = abs(s)
    if a <= x1:
        disc = max(0.0, tip_radius * tip_radius - a * a)
        return yc_tip + math.sqrt(disc)
    if a < x2:
        t = (a - x1) / max(1e-12, x2 - x1)
        return y1 + t * (y2 - y1)
    if a < x3:
        dx = x3 - a
        disc = max(0.0, root_fillet * root_fillet - dx * dx)
        return root_fillet - math.sqrt(disc)
    return 0.0


def belt_tooth_height_at(s: float, spec: BeltProfileSpec) -> float:
    """Belt tooth height inward from belt inner root at arc-offset s in [-P/2, P/2]."""
    return _eval_curvilinear_profile(
        s=s,
        height=spec.belt_tooth_height,
        tip_radius=spec.belt_tip_radius,
        root_fillet=spec.belt_root_fillet,
        flank_angle_deg=spec.belt_flank_angle_deg,
    )


def pulley_groove_depth_at(s: float, spec: BeltProfileSpec) -> float:
    """Pulley groove depth inward from R_tip at arc-offset s in [-P/2, P/2]."""
    return _eval_curvilinear_profile(
        s=s,
        height=spec.pulley_groove_depth,
        tip_radius=spec.pulley_groove_bottom_radius,
        root_fillet=spec.pulley_mouth_fillet,
        flank_angle_deg=spec.pulley_flank_angle_deg,
    )


def pulley_tooth_profile_2d(
    teeth: int,
    spec: BeltProfileSpec,
) -> list[tuple[float, float]]:
    """Return polar-monotonic 2D ``(x, y)`` outline of a toothed pulley cross-section.

    Groove 0 is centered at ``theta = 0`` (+X), symmetric across ``Y = 0`` so
    flipping an identical second half 180 deg around X aligns every tooth in
    exact rotational phase for any integer tooth count.
    """
    p = spec.pitch
    r_p = spec.pulley_pitch_radius(teeth)
    r_tip = spec.pulley_tip_radius(teeth)

    x1, x2, x3, _, _, _ = _tooth_arc_params(
        height=spec.pulley_groove_depth,
        tip_radius=spec.pulley_groove_bottom_radius,
        root_fillet=spec.pulley_mouth_fillet,
        flank_angle_deg=spec.pulley_flank_angle_deg,
    )

    def _linspace_open(a: float, b: float, n: int) -> list[float]:
        return [a + (b - a) * i / n for i in range(n)]

    half_p = 0.5 * p
    s_one_tooth: list[float] = (
        _linspace_open(-half_p, -x3, 2)
        + _linspace_open(-x3, -x2, 4)
        + _linspace_open(-x2, -x1, 2)
        + _linspace_open(-x1, x1, 8)
        + _linspace_open(x1, x2, 2)
        + _linspace_open(x2, x3, 4)
        + _linspace_open(x3, half_p, 2)
    )

    pts: list[tuple[float, float]] = []
    d_theta = 2.0 * math.pi / teeth
    for idx in range(teeth):
        theta_center = idx * d_theta
        for s in s_one_tooth:
            theta = theta_center + s / r_p
            r = r_tip - pulley_groove_depth_at(s, spec)
            pts.append((r * math.cos(theta), r * math.sin(theta)))
    return pts


def specs_are_belt_compatible(
    spec_a: BeltProfileSpec,
    spec_b: BeltProfileSpec,
) -> BeltProfileSpec:
    """Validate that two pulleys share a compatible belt tooth profile.

    Allows pulleys with slightly different ``total_width`` / ``channel_height``
    (e.g. a 7.60 mm pinion paired with a 7.80 mm differential pulley) as long
    as their pitch, backing thickness, and tooth profile geometry match.
    Returns the spec whose belt width fits cleanly inside *both* pulleys'
    channels.
    """
    tooth_fields = (
        "pitch",
        "belt_backing_thickness",
        "belt_flank_angle_deg",
        "pulley_flank_angle_deg",
        "tip_radial_clearance",
        "root_radial_clearance",
        "flank_clearance",
        "tooth_height_ratio",
        "belt_tip_radius_ratio",
        "belt_root_fillet_ratio",
        "pulley_mouth_fillet_ratio",
    )
    for field_name in tooth_fields:
        va = getattr(spec_a, field_name)
        vb = getattr(spec_b, field_name)
        if not math.isclose(va, vb, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(
                f"Incompatible pulley belt specs: {field_name} differs "
                f"({va!r} vs {vb!r})."
            )
    # Pick the spec with the narrower belt so it clears both pulley channels.
    chosen = spec_a if spec_a.belt_width <= spec_b.belt_width else spec_b
    belt_z_lo = chosen.belt_z_offset
    belt_z_hi = belt_z_lo + chosen.belt_width
    chan_z_lo = max(spec_a.flange_height, spec_b.flange_height)
    chan_z_hi = min(
        spec_a.total_width - spec_a.flange_height,
        spec_b.total_width - spec_b.flange_height,
    )
    if belt_z_lo < chan_z_lo - 1e-9 or belt_z_hi > chan_z_hi + 1e-9:
        raise ValueError(
            f"Incompatible pulley flange channels: belt Z span "
            f"[{belt_z_lo:.2f}, {belt_z_hi:.2f}] mm does not fit inside shared "
            f"channel [{chan_z_lo:.2f}, {chan_z_hi:.2f}] mm."
        )
    return chosen


@dataclass(frozen=True)
class DriveLayout:
    """Solved geometry for a two-pulley timed belt drive (all lengths in mm)."""

    teeth_a: int
    teeth_b: int
    center_distance_mm: float
    spec: BeltProfileSpec
    pretension: float
    radius_a: float
    radius_b: float
    wrap_angle_a_rad: float
    wrap_angle_b_rad: float
    engaged_teeth_a: float
    engaged_teeth_b: float
    span_length_mm: float
    geometric_pitch_length_mm: float
    belt_teeth: int
    printed_pitch_length_mm: float
    loaded_pitch_mm: float
    pitch_error_per_tooth_mm: float
    max_wrap_pitch_error_mm: float
    estimated_tpu95a_tension_n: float

    @property
    def gear_ratio(self) -> float:
        """Speed reduction ratio ``teeth_b / teeth_a``."""
        return self.teeth_b / self.teeth_a

    @property
    def pulley_b_phase_offset_rad(self) -> float:
        """Rotational offset for Pulley B so its grooves phase-align with the belt.

        Pulley A is oriented with groove 0 at theta = pi (-X, wrap midpoint).
        Belt tooth 0 starts at theta_A = pi. Halfway around the loop
        (theta_B = 0), an even belt tooth count places a belt tooth center at
        theta_B = 0 (offset 0); an odd belt tooth count places a valley
        midpoint at theta_B = 0 (rotate Pulley B by half a tooth).
        """
        if self.belt_teeth % 2 == 0:
            return 0.0
        return math.pi / self.teeth_b


def solve_two_pulley_drive(
    teeth_a: int,
    teeth_b: int,
    center_distance_mm: float,
    spec: BeltProfileSpec | None = None,
    pretension: float = 0.01,
    flange_radius_a: float | None = None,
    flange_radius_b: float | None = None,
) -> DriveLayout:
    """Solve exact belt loop length, integer tooth count, wrap, and tension.

    Parameters
    ----------
    teeth_a, teeth_b:
        Pulley tooth counts (each ``>= 8``).
    center_distance_mm:
        Center-to-center shaft distance in mm.
    spec:
        Belt/pulley tooth profile specification (defaults to HTD-4M FDM spec).
    pretension:
        Fractional belt stretch when installed (``0.0`` to ``0.05``; default
        ``0.01`` = 1.0% pretension for TPU 95A).
    flange_radius_a, flange_radius_b:
        Optional explicit outer flange radii (mm) for pulleys A and B when
        mating two pulleys whose flange overhangs differ. Defaults to
        ``spec.pulley_flange_radius(teeth_*)``.
    """
    spec = spec or BeltProfileSpec()
    teeth_a = int(teeth_a)
    teeth_b = int(teeth_b)
    center_distance = float(center_distance_mm)
    pretension = float(pretension)

    if teeth_a < 8 or teeth_b < 8:
        raise ValueError(
            f"Pulley tooth counts must be >= 8; got ({teeth_a}, {teeth_b})"
        )
    if center_distance <= 0.0:
        raise ValueError(f"center_distance_mm must be > 0, got {center_distance}")
    if not (0.0 <= pretension <= 0.05):
        raise ValueError(f"pretension must be in [0.0, 0.05], got {pretension}")

    r_a = spec.pulley_pitch_radius(teeth_a)
    r_b = spec.pulley_pitch_radius(teeth_b)
    fl_a = (
        float(flange_radius_a)
        if flange_radius_a is not None
        else spec.pulley_flange_radius(teeth_a)
    )
    fl_b = (
        float(flange_radius_b)
        if flange_radius_b is not None
        else spec.pulley_flange_radius(teeth_b)
    )
    flange_sum = fl_a + fl_b
    min_cd = flange_sum + 0.5
    if center_distance <= min_cd:
        raise ValueError(
            f"center_distance_mm ({center_distance:.2f} mm) is too short for "
            f"{teeth_a}T + {teeth_b}T flanges (sum={flange_sum:.2f} mm). "
            f"Use > {min_cd:.2f} mm."
        )

    delta_r = r_b - r_a
    # Angle beta: inclination of tangent spans from horizontal (+ when R_b > R_a)
    beta = math.asin(delta_r / center_distance)
    span_len = math.sqrt(center_distance * center_distance - delta_r * delta_r)

    wrap_a = math.pi - 2.0 * beta
    wrap_b = math.pi + 2.0 * beta
    l_geo = 2.0 * span_len + r_a * wrap_a + r_b * wrap_b

    belt_teeth = max(1, int(round(l_geo / spec.pitch)))
    l_print = l_geo / (1.0 + pretension)
    loaded_pitch = l_geo / belt_teeth
    pitch_err = loaded_pitch - spec.pitch

    engaged_a = teeth_a * (wrap_a / (2.0 * math.pi))
    engaged_b = teeth_b * (wrap_b / (2.0 * math.pi))
    max_wrap_err = abs(pitch_err) * max(engaged_a, engaged_b)

    # Belt teeth are centered at the wrap midpoint, so peak entry/exit drift is
    # half of max_wrap_err; warn once it consumes > 65% of tangential flank clearance.
    half_wrap_err = 0.5 * max_wrap_err
    if half_wrap_err > 0.65 * spec.flank_clearance:
        warnings.warn(
            f"Rounded {belt_teeth}T belt for {teeth_a}T:{teeth_b}T @ "
            f"{center_distance:.2f} mm has entry/exit wrap pitch drift "
            f"{half_wrap_err:.3f} mm (cumulative {max_wrap_err:.3f} mm, "
            f"flank_clearance {spec.flank_clearance:.3f} mm); belt teeth may "
            "lightly clip entry/exit pulley teeth. Adjust center_distance_mm "
            "or tooth counts for zero-interference meshing.",
            UserWarning,
            stacklevel=2,
        )

    # Approximate single-span tension in TPU 95A (E ~ 30 MPa)
    backing_area = spec.belt_width * spec.belt_backing_thickness
    est_tension_n = 30.0 * backing_area * pretension

    return DriveLayout(
        teeth_a=teeth_a,
        teeth_b=teeth_b,
        center_distance_mm=center_distance,
        spec=spec,
        pretension=pretension,
        radius_a=r_a,
        radius_b=r_b,
        wrap_angle_a_rad=wrap_a,
        wrap_angle_b_rad=wrap_b,
        engaged_teeth_a=engaged_a,
        engaged_teeth_b=engaged_b,
        span_length_mm=span_len,
        geometric_pitch_length_mm=l_geo,
        belt_teeth=belt_teeth,
        printed_pitch_length_mm=l_print,
        loaded_pitch_mm=loaded_pitch,
        pitch_error_per_tooth_mm=pitch_err,
        max_wrap_pitch_error_mm=max_wrap_err,
        estimated_tpu95a_tension_n=est_tension_n,
    )


def sample_installed_pitch_path(
    layout: DriveLayout,
    s_values: list[float],
) -> list[tuple[float, float, float, float]]:
    """Sample ``(x, y, nx_inward, ny_inward)`` along the installed belt pitch loop.

    Pulley A is centered at ``(0, 0)`` and Pulley B at ``(C, 0)``. Arc length
    ``s = 0`` starts at ``(-R_a, 0)`` on Pulley A and advances clockwise
    (top wrap of A -> top tangent span -> Pulley B wrap -> bottom tangent span
    -> bottom wrap of A back to ``(-R_a, 0)``), keeping the inward normal
    pointing toward the belt interior.
    """
    c = layout.center_distance_mm
    r_a = layout.radius_a
    r_b = layout.radius_b
    beta = math.asin((r_b - r_a) / c)
    span = layout.span_length_mm

    theta_top = 0.5 * math.pi + beta
    theta_bot = -0.5 * math.pi - beta

    len_a_top = r_a * (math.pi - theta_top)
    len_span_top = span
    len_b = r_b * (theta_top - theta_bot)
    len_span_bot = span
    len_a_bot = r_a * (theta_bot - (-math.pi))
    total_len = len_a_top + len_span_top + len_b + len_span_bot + len_a_bot

    ax_top, ay_top = r_a * math.cos(theta_top), r_a * math.sin(theta_top)
    bx_top, by_top = c + r_b * math.cos(theta_top), r_b * math.sin(theta_top)
    nx_top, ny_top = -math.cos(theta_top), -math.sin(theta_top)

    bx_bot, by_bot = c + r_b * math.cos(theta_bot), r_b * math.sin(theta_bot)
    ax_bot, ay_bot = r_a * math.cos(theta_bot), r_a * math.sin(theta_bot)
    nx_bot, ny_bot = -math.cos(theta_bot), -math.sin(theta_bot)

    c1 = len_a_top
    c2 = c1 + len_span_top
    c3 = c2 + len_b
    c4 = c3 + len_span_bot

    pts: list[tuple[float, float, float, float]] = []
    for s_raw in s_values:
        s = s_raw % total_len
        if s < c1:
            theta = math.pi - s / r_a
            pts.append(
                (
                    r_a * math.cos(theta),
                    r_a * math.sin(theta),
                    -math.cos(theta),
                    -math.sin(theta),
                )
            )
        elif s < c2:
            t = (s - c1) / len_span_top
            pts.append(
                (
                    ax_top + t * (bx_top - ax_top),
                    ay_top + t * (by_top - ay_top),
                    nx_top,
                    ny_top,
                )
            )
        elif s < c3:
            theta = theta_top - (s - c2) / r_b
            pts.append(
                (
                    c + r_b * math.cos(theta),
                    r_b * math.sin(theta),
                    -math.cos(theta),
                    -math.sin(theta),
                )
            )
        elif s < c4:
            t = (s - c3) / len_span_bot
            pts.append(
                (
                    bx_bot + t * (ax_bot - bx_bot),
                    by_bot + t * (ay_bot - by_bot),
                    nx_bot,
                    ny_bot,
                )
            )
        else:
            theta = theta_bot - (s - c4) / r_a
            pts.append(
                (
                    r_a * math.cos(theta),
                    r_a * math.sin(theta),
                    -math.cos(theta),
                    -math.sin(theta),
                )
            )
    return pts
