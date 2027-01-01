# SPDX-License-Identifier: Apache-2.0

"""Pure-math thread specifications and nominal standard size tables.

Strictly kernel-free (zero ``cadquery``, ``build123d``, ``OCP``, ``trimesh``,
or ``manifold3d`` imports). Defines nominal coarse ISO 68-1 metric and UTS
(UNC) lookup tables alongside the immutable :class:`ThreadSpec` profile
descriptor supporting symmetric (ISO 60°, FDM 95°, ISO 2904 / Acme trapezoidal)
and asymmetric (buttress) multi-start, right- or left-hand threads.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from vibe_cading.print_settings import ProfileSpec

# Default FDM trapezoidal flank half-angle measured from horizontal
# (48.0 deg -> 42.0 deg overhang from vertical, strictly <= 45 deg).
FDM_TRAPEZOIDAL_FLANK_DEG: float = 48.0
# Minimum blunt crest & root flat axial width (mm; >= 1 extrusion width).
MIN_TRAPEZOIDAL_FLAT_WIDTH: float = 0.45

_VALID_FITS: tuple[str, ...] = ("free", "slip")

_API_RELATIONS = {
    "ThreadSpec": {
        "related_classes": ["ThreadClearance"],
    },
}

# Coarse ISO 68-1 metric threads: designation -> (major_diameter_mm, pitch_mm).
ISO_METRIC_THREADS: dict[str, tuple[float, float]] = {
    "M2": (2.0, 0.4),
    "M2.5": (2.5, 0.45),
    "M3": (3.0, 0.5),
    "M4": (4.0, 0.7),
    "M5": (5.0, 0.8),
    "M6": (6.0, 1.0),
    "M8": (8.0, 1.25),
    "M10": (10.0, 1.5),
    "M12": (12.0, 1.75),
    "M14": (14.0, 2.0),
    "M16": (16.0, 2.0),
    "M20": (20.0, 2.5),
    "M24": (24.0, 3.0),
}

# Coarse Unified National Coarse (UNC) threads:
# designation -> (major_diameter_mm, pitch_mm = 25.4 / TPI).
UTS_THREADS: dict[str, tuple[float, float]] = {
    "4-40": (2.8448, 25.4 / 40.0),
    "6-32": (3.5052, 25.4 / 32.0),
    "8-32": (4.1656, 25.4 / 32.0),
    "10-24": (4.8260, 25.4 / 24.0),
    "1/4-20": (6.3500, 25.4 / 20.0),
    "5/16-18": (7.9375, 25.4 / 18.0),
    "3/8-16": (9.5250, 25.4 / 16.0),
    "1/2-13": (12.7000, 25.4 / 13.0),
}

_ISO_METRIC_RE = re.compile(
    r"^[Mm](\d+(?:\.\d+)?)(?:\s*[xX\u00d7]\s*(\d+(?:\.\d+)?))?$"
)


def _require_finite_float(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return fval


@dataclass(frozen=True)
class ThreadSpec:
    """Pure-data geometric specification of a helical screw thread profile.

    All linear dimensions are in millimetres and flank angles are in degrees
    measured from the **horizontal radial line** perpendicular to the thread
    axis:

    * ``lower_flank_deg = 30.0`` and ``upper_flank_deg = 30.0`` give a
      standard 60° ISO included angle (downward-facing overhang from vertical
      is ``90° - lower_flank_deg = 60°``).
    * ``lower_flank_deg = 47.5`` gives a ``42.5°`` overhang from vertical —
      safely inside the 45° support-free FDM limit even after helical lead tilt
      and tessellation.

    Parameters
    ----------
    major_diameter:
        Nominal outer crest diameter (mm).
    pitch:
        Axial distance between adjacent thread ridges (mm).
    lower_flank_deg:
        Lower (downward-facing in +Z) flank half-angle measured from the
        horizontal radial plane (deg, strictly in ``(0, 89)``). Default 30.0.
    upper_flank_deg:
        Upper (upward-facing in +Z) flank half-angle measured from the
        horizontal radial plane (deg, strictly in ``(0, 89)``). Default 30.0.
    crest_flat_ratio:
        Crest flat axial width as a fraction of ``pitch`` (ISO 68-1 ``1/8 = 0.125``).
    root_flat_ratio:
        Inter-ridge root gap axial width as a fraction of ``pitch``
        (ISO 68-1 ``1/4 = 0.25``).
    starts:
        Number of helical starts (``>= 1``). ``lead = pitch * starts``.
    lefthand:
        When ``True``, generate a left-hand helix instead of standard right-hand.
    """

    major_diameter: float
    pitch: float
    lower_flank_deg: float = 30.0
    upper_flank_deg: float = 30.0
    crest_flat_ratio: float = 0.125
    root_flat_ratio: float = 0.25
    starts: int = 1
    lefthand: bool = False

    def __post_init__(self) -> None:
        major = _require_finite_float("major_diameter", self.major_diameter)
        pitch = _require_finite_float("pitch", self.pitch)
        lo_deg = _require_finite_float("lower_flank_deg", self.lower_flank_deg)
        hi_deg = _require_finite_float("upper_flank_deg", self.upper_flank_deg)
        crest = _require_finite_float("crest_flat_ratio", self.crest_flat_ratio)
        root = _require_finite_float("root_flat_ratio", self.root_flat_ratio)

        if major <= 0.0:
            raise ValueError(f"major_diameter must be > 0, got {major!r}")
        if pitch <= 0.0:
            raise ValueError(f"pitch must be > 0, got {pitch!r}")
        if isinstance(self.starts, bool) or not isinstance(self.starts, int) or self.starts < 1:
            raise ValueError(f"starts must be an int >= 1, got {self.starts!r}")
        if not isinstance(self.lefthand, bool):
            raise ValueError(f"lefthand must be a bool, got {self.lefthand!r}")
        if not (0.0 < lo_deg < 89.0):
            raise ValueError(
                f"lower_flank_deg must be in (0, 89), got {lo_deg!r}"
            )
        if not (0.0 < hi_deg < 89.0):
            raise ValueError(
                f"upper_flank_deg must be in (0, 89), got {hi_deg!r}"
            )
        if crest <= 0.0:
            raise ValueError(f"crest_flat_ratio must be > 0, got {crest!r}")
        if root <= 0.0:
            raise ValueError(f"root_flat_ratio must be > 0, got {root!r}")
        if crest + root >= 0.99:
            raise ValueError(
                f"crest_flat_ratio + root_flat_ratio must be < 0.99, "
                f"got {crest + root:.4f}"
            )

        object.__setattr__(self, "major_diameter", major)
        object.__setattr__(self, "pitch", pitch)
        object.__setattr__(self, "lower_flank_deg", lo_deg)
        object.__setattr__(self, "upper_flank_deg", hi_deg)
        object.__setattr__(self, "crest_flat_ratio", crest)
        object.__setattr__(self, "root_flat_ratio", root)

        if self.minor_diameter <= 0.2:
            raise ValueError(
                f"Derived minor_diameter ({self.minor_diameter:.4f} mm) must be > 0.2 mm "
                f"for major_diameter={major}, pitch={pitch}"
            )

    @property
    def lead(self) -> float:
        """Axial advance per full 360° revolution (``pitch * starts``, mm)."""
        return self.pitch * self.starts

    @property
    def included_angle_deg(self) -> float:
        """Total included angle between lower and upper flanks (deg)."""
        return self.lower_flank_deg + self.upper_flank_deg

    @property
    def thread_depth(self) -> float:
        """Radial height of the truncated trapezoidal thread ridge (mm).

        For ISO 68-1 defaults (30°/30°, crest ``P/8``, root ``P/4``), this
        equals ``(5/8) * (sqrt(3)/2) * P = (5/8) * H`` exactly.
        """
        flank_z_sum = self.pitch * (1.0 - self.crest_flat_ratio - self.root_flat_ratio)
        tan_sum = (
            math.tan(math.radians(self.lower_flank_deg))
            + math.tan(math.radians(self.upper_flank_deg))
        )
        return flank_z_sum / tan_sum

    @property
    def minor_diameter(self) -> float:
        """Nominal root (core cylinder) diameter (mm)."""
        return self.major_diameter - 2.0 * self.thread_depth

    @property
    def pitch_diameter(self) -> float:
        """Mean pitch diameter ``0.5 * (major_diameter + minor_diameter)`` (mm)."""
        return 0.5 * (self.major_diameter + self.minor_diameter)

    @property
    def crest_width(self) -> float:
        """Crest flat axial width ``crest_flat_ratio * pitch`` (mm)."""
        return self.crest_flat_ratio * self.pitch

    @property
    def root_width(self) -> float:
        """Inter-ridge root flat axial width ``root_flat_ratio * pitch`` (mm)."""
        return self.root_flat_ratio * self.pitch

    @property
    def lead_angle_deg(self) -> float:
        """Helix lead angle at the pitch cylinder (deg)."""
        return math.degrees(math.atan(self.lead / (math.pi * self.pitch_diameter)))

    def axial_profile_offsets(self) -> tuple[float, float, float, float]:
        """Return ``(dz_lower_flank, dz_crest, dz_upper_flank, dz_root_gap)`` summing to ``pitch``."""
        depth = self.thread_depth
        dz_lower = depth * math.tan(math.radians(self.lower_flank_deg))
        dz_crest = self.crest_flat_ratio * self.pitch
        dz_upper = depth * math.tan(math.radians(self.upper_flank_deg))
        dz_root_gap = self.root_flat_ratio * self.pitch
        return (dz_lower, dz_crest, dz_upper, dz_root_gap)

    def radial_shift_for_normal_clearance(self, normal_clearance: float) -> float:
        """Convert flank-normal clearance ``c`` (mm) into a pure radial shift (mm).

        Uses ``c / sin(min(lower_flank_deg, upper_flank_deg))`` so that both
        flanks clear by at least ``c`` perpendicularly.
        """
        c = _require_finite_float("normal_clearance", normal_clearance)
        if c < 0.0:
            raise ValueError(f"normal_clearance must be >= 0, got {c!r}")
        min_flank_rad = math.radians(min(self.lower_flank_deg, self.upper_flank_deg))
        return c / math.sin(min_flank_rad)

    def radial_shift_for_clearance(
        self,
        radial_clearance: float,
        axial_clearance: float = 0.0,
    ) -> float:
        """Convert flank-normal radial clearance and optional axial play into a radial shift (mm).

        Guarantees simultaneously:
        * radial crest/root clearance ``>= radial_clearance``
        * perpendicular flank-normal clearance ``>= radial_clearance`` on both flanks
        * total axial flank play ``delta_r * (tan(lower) + tan(upper)) >= axial_clearance``
        """
        r_shift = self.radial_shift_for_normal_clearance(radial_clearance)
        c_ax = _require_finite_float("axial_clearance", axial_clearance)
        if c_ax < 0.0:
            raise ValueError(f"axial_clearance must be >= 0, got {c_ax!r}")
        if c_ax == 0.0:
            return r_shift
        tan_sum = (
            math.tan(math.radians(self.lower_flank_deg))
            + math.tan(math.radians(self.upper_flank_deg))
        )
        return max(r_shift, c_ax / tan_sum)

    def clearance(
        self,
        profile: ProfileSpec = None,
        *,
        fit: Literal["free", "slip"] = "free",
        include_axial: bool = False,
    ) -> ThreadClearance:
        """Resolve mating internal-thread clearance summary for *profile* and *fit*.

        Resolves *profile* via :func:`~vibe_cading.print_settings.resolve_profile`
        and validates the printability guard (``delta_r < 0.75 * thread_depth``).
        When ``include_axial=True``, enforces both ``grade.radial`` (normal and
        radial flank clearance) and ``grade.axial`` (total axial play).
        """
        if fit not in _VALID_FITS:
            raise ValueError(f"fit must be one of {_VALID_FITS}, got {fit!r}")
        if not isinstance(include_axial, bool):
            raise ValueError(
                f"include_axial must be a bool, got {include_axial!r}"
            )

        from vibe_cading.print_settings import resolve_profile

        prof = resolve_profile(profile)
        grade = prof.free if fit == "free" else prof.slip
        c_rad = float(grade.radial)
        c_ax = float(grade.axial) if include_axial else 0.0
        if c_rad < 0.0:
            raise ValueError(
                f"Profile {prof.name!r} {fit}.radial must be >= 0 for "
                f"internal thread cutters, got {grade.radial!r}"
            )
        if include_axial and c_ax < 0.0:
            raise ValueError(
                f"Profile {prof.name!r} {fit}.axial must be >= 0 for "
                f"internal thread cutters, got {grade.axial!r}"
            )

        delta_r = self.radial_shift_for_clearance(c_rad, c_ax)
        max_delta_r = 0.75 * self.thread_depth
        if delta_r >= max_delta_r:
            axial_msg = f", axial={c_ax:.3f} mm" if include_axial else ""
            raise ValueError(
                f"Profile {prof.name!r} ({fit} radial={c_rad:.3f} mm{axial_msg}) "
                f"yields radial shift delta_r={delta_r:.3f} mm >= 75% of thread depth "
                f"({self.thread_depth:.3f} mm) for pitch={self.pitch:.3f} mm. "
                f"Use a coarser pitch, fit='slip', or a finer profile such as "
                f"'resin_precise' or 'cnc'."
            )

        min_flank_rad = math.radians(min(self.lower_flank_deg, self.upper_flank_deg))
        tan_sum = (
            math.tan(math.radians(self.lower_flank_deg))
            + math.tan(math.radians(self.upper_flank_deg))
        )
        return ThreadClearance(
            spec=self,
            profile_name=prof.name,
            fit=fit,
            radial_clearance=delta_r,
            flank_normal_clearance=delta_r * math.sin(min_flank_rad),
            axial_clearance=delta_r * tan_sum,
            radial_engagement=self.thread_depth - delta_r,
            internal_major_diameter=self.major_diameter + 2.0 * delta_r,
            internal_minor_diameter=self.minor_diameter + 2.0 * delta_r,
        )

    @classmethod
    def iso_metric(
        cls,
        size: str,
        *,
        pitch: float | None = None,
        starts: int = 1,
        lefthand: bool = False,
    ) -> ThreadSpec:
        """Create an ISO 68-1 60° metric thread spec from a designation string.

        Accepts coarse designations such as ``"M10"`` (looked up in
        :data:`ISO_METRIC_THREADS`), fine/custom inline pitches such as
        ``"M10x1.25"`` / ``"M10×1.5"`` (case-insensitive), or an explicit
        ``pitch=`` override.
        """
        if not isinstance(size, str) or not size.strip():
            raise ValueError(f"size must be a non-empty string, got {size!r}")
        raw = size.strip()
        m = _ISO_METRIC_RE.match(raw)
        if not m:
            raise ValueError(
                f"Invalid ISO metric thread size {size!r}; expected e.g. 'M10' or "
                f"'M10x1.25'. Coarse sizes: {', '.join(ISO_METRIC_THREADS)}"
            )
        major = float(m.group(1))
        inline_pitch = float(m.group(2)) if m.group(2) is not None else None

        if pitch is not None:
            explicit_pitch = _require_finite_float("pitch", pitch)
            if inline_pitch is not None and abs(inline_pitch - explicit_pitch) > 1e-9:
                raise ValueError(
                    f"Conflicting pitches for {size!r}: inline pitch {inline_pitch} "
                    f"!= explicit pitch={explicit_pitch}"
                )
            resolved_pitch = explicit_pitch
        elif inline_pitch is not None:
            resolved_pitch = inline_pitch
        else:
            canonical = f"M{m.group(1)}"
            if canonical in ISO_METRIC_THREADS:
                major, resolved_pitch = ISO_METRIC_THREADS[canonical]
            else:
                matched = next(
                    (v for v in ISO_METRIC_THREADS.values() if abs(v[0] - major) <= 1e-9),
                    None,
                )
                if matched is None:
                    raise ValueError(
                        f"Unknown coarse ISO metric size {size!r}; available coarse sizes: "
                        f"{', '.join(ISO_METRIC_THREADS)} (or specify pitch e.g. 'M18x1.5')."
                    )
                major, resolved_pitch = matched

        return cls(
            major_diameter=major,
            pitch=resolved_pitch,
            lower_flank_deg=30.0,
            upper_flank_deg=30.0,
            crest_flat_ratio=0.125,
            root_flat_ratio=0.25,
            starts=starts,
            lefthand=lefthand,
        )

    @classmethod
    def uts(
        cls,
        size: str,
        *,
        starts: int = 1,
        lefthand: bool = False,
    ) -> ThreadSpec:
        """Create a 60° Unified National Coarse (UNC) thread spec from :data:`UTS_THREADS`.

        Accepts designations such as ``"3/8-16"``, ``'3/8"-16'``, ``"1/4-20"``,
        ``"#4-40"``, or ``"4-40"``.
        """
        if not isinstance(size, str) or not size.strip():
            raise ValueError(f"size must be a non-empty string, got {size!r}")
        norm = size.strip().lstrip("#").replace('"', "")
        norm = re.sub(r"\s+UNC$", "", norm, flags=re.IGNORECASE)
        norm = re.sub(r"\s*-\s*", "-", norm)
        if norm not in UTS_THREADS:
            raise ValueError(
                f"Unknown UTS thread size {size!r}; available sizes: "
                f"{', '.join(UTS_THREADS)}"
            )
        major, pitch = UTS_THREADS[norm]
        return cls(
            major_diameter=major,
            pitch=pitch,
            lower_flank_deg=30.0,
            upper_flank_deg=30.0,
            crest_flat_ratio=0.125,
            root_flat_ratio=0.25,
            starts=starts,
            lefthand=lefthand,
        )

    @classmethod
    def fdm(
        cls,
        major_diameter: float,
        pitch: float = 3.0,
        *,
        flank_angle_deg: float = 95.0,
        starts: int = 1,
        lefthand: bool = False,
    ) -> ThreadSpec:
        """Create a support-free FDM-optimized symmetric thread spec.

        Default ``flank_angle_deg=95.0`` sets both flanks to ``47.5°`` from
        horizontal (``42.5°`` overhang from vertical), keeping downward-facing
        helical flanks safely within the 45° support-free FDM overhang limit.
        """
        angle = _require_finite_float("flank_angle_deg", flank_angle_deg)
        half = 0.5 * angle
        return cls(
            major_diameter=major_diameter,
            pitch=pitch,
            lower_flank_deg=half,
            upper_flank_deg=half,
            crest_flat_ratio=0.125,
            root_flat_ratio=0.25,
            starts=starts,
            lefthand=lefthand,
        )

    @classmethod
    def fdm_trapezoidal(
        cls,
        major_diameter: float,
        pitch: float = 3.0,
        *,
        flank_deg: float = FDM_TRAPEZOIDAL_FLANK_DEG,
        min_flat_width: float = MIN_TRAPEZOIDAL_FLAT_WIDTH,
        starts: int = 1,
        lefthand: bool = False,
    ) -> ThreadSpec:
        """Create a support-free FDM blunt-crest symmetric trapezoidal thread spec.

        Default ``flank_deg=48.0`` sets both flanks to ``48.0°`` from horizontal
        (``42.0°`` overhang from vertical — strictly ``<= 45°`` even after
        helical lead tilt and tessellation) with symmetric blunt crest and root
        flats of width ``max(min_flat_width, 0.18 * pitch)`` (``>= 0.45 mm`` by
        default, never knife-edge slivers). Ideal for printed jars, caps, and
        clamp thumb screws.
        """
        maj = _require_finite_float("major_diameter", major_diameter)
        p = _require_finite_float("pitch", pitch)
        ang = _require_finite_float("flank_deg", flank_deg)
        min_flat = _require_finite_float("min_flat_width", min_flat_width)

        if maj <= 0.0:
            raise ValueError(f"major_diameter must be > 0, got {maj!r}")
        if p <= 0.0:
            raise ValueError(f"pitch must be > 0, got {p!r}")
        if not (45.0 <= ang <= 60.0):
            raise ValueError(
                f"flank_deg must be in [45.0, 60.0] for support-free <=45 deg FDM "
                f"overhang, got {ang!r}"
            )
        if min_flat <= 0.0:
            raise ValueError(f"min_flat_width must be > 0, got {min_flat!r}")

        flat_w = max(min_flat, 0.18 * p)
        flank_z_sum = p - 2.0 * flat_w
        if flank_z_sum <= 0.35:
            raise ValueError(
                f"pitch={p:.3f} mm is too fine for blunt >= {min_flat:.2f} mm "
                f"crest/root flats (need pitch > {2.0 * min_flat + 0.35:.2f} mm; "
                "coarser pitches >= 2.0 mm are required for standard FDM clearances)"
            )

        flat_ratio = flat_w / p
        spec = cls(
            major_diameter=maj,
            pitch=p,
            lower_flank_deg=ang,
            upper_flank_deg=ang,
            crest_flat_ratio=flat_ratio,
            root_flat_ratio=flat_ratio,
            starts=starts,
            lefthand=lefthand,
        )
        if spec.minor_diameter <= 2.0:
            raise ValueError(
                f"major_diameter={maj:.2f} mm is too small for pitch={p:.2f} mm "
                f"(derived minor_diameter={spec.minor_diameter:.2f} mm <= 2.0 mm)"
            )
        return spec

    @classmethod
    def trapezoidal(
        cls,
        major_diameter: float,
        pitch: float,
        *,
        flank_angle_deg: float = 30.0,
        starts: int = 1,
        lefthand: bool = False,
    ) -> ThreadSpec:
        """Create an ISO 2904 (30°) or ASME B1.5 Acme (29°) trapezoidal thread spec.

        Sets symmetric crest and root flat ratios to
        ``0.5 * (1 - tan(flank_angle_deg / 2))`` so the basic thread depth is
        identically ``0.5 * pitch`` (for 30° ISO 2904: ``flat_ratio ≈ 0.3660``;
        for 29° Acme: ``flat_ratio ≈ 0.3707``).
        """
        angle = _require_finite_float("flank_angle_deg", flank_angle_deg)
        if not (0.0 < angle < 90.0):
            raise ValueError(
                f"flank_angle_deg must be in (0, 90) for trapezoidal threads, got {angle!r}"
            )
        half = 0.5 * angle
        flat_ratio = 0.5 * (1.0 - math.tan(math.radians(half)))
        return cls(
            major_diameter=major_diameter,
            pitch=pitch,
            lower_flank_deg=half,
            upper_flank_deg=half,
            crest_flat_ratio=flat_ratio,
            root_flat_ratio=flat_ratio,
            starts=starts,
            lefthand=lefthand,
        )

    @classmethod
    def buttress(
        cls,
        major_diameter: float,
        pitch: float,
        *,
        lower_flank_deg: float = 47.5,
        upper_flank_deg: float = 7.0,
        starts: int = 1,
        lefthand: bool = False,
    ) -> ThreadSpec:
        """Create an asymmetric buttress thread spec.

        Defaults combine an FDM-safe ``47.5°`` lower flank (``42.5°`` overhang
        from vertical when printing the external thread upright in ``+Z``) with
        a steep ``7.0°`` high-axial-load upper flank facing ``+Z``.

        Notes
        -----
        * **Load direction:** the steep ``7.0°`` load-bearing flank faces
          ``+Z`` (resisting axial load pushing a mating nut toward ``-Z`` /
          compressing the stud). For a tension bolt with its head at ``Z = 0``
          via :meth:`ScrewThread.male`, swap the flanks
          (``lower_flank_deg=7.0, upper_flank_deg=47.5``) and print tip-down.
        * **Internal nut orientation:** an internal buttress nut cut by
          :meth:`ScrewThread.to_cutter` inverts the flank slopes and should be
          flipped 180° about X/Y to print support-free (unlike symmetric
          :meth:`fdm` 95° nuts, which print support-free either way).
        * **Clearance:** because pure-radial clearance scales as
          ``1 / sin(min(lower, upper))``, prefer ``fit="slip"`` (or a coarser
          pitch) for FDM buttress threads to limit axial backlash.
        """
        return cls(
            major_diameter=major_diameter,
            pitch=pitch,
            lower_flank_deg=lower_flank_deg,
            upper_flank_deg=upper_flank_deg,
            crest_flat_ratio=0.125,
            root_flat_ratio=0.25,
            starts=starts,
            lefthand=lefthand,
        )


@dataclass(frozen=True)
class ThreadClearance:
    """Pure-math resolved internal mating clearance summary for a :class:`ThreadSpec`."""

    spec: ThreadSpec
    profile_name: str
    fit: str
    radial_clearance: float
    flank_normal_clearance: float
    axial_clearance: float
    radial_engagement: float
    internal_major_diameter: float
    internal_minor_diameter: float

    @property
    def major_diameter(self) -> float:
        """Nominal external crest diameter (mm)."""
        return self.spec.major_diameter

    @property
    def minor_diameter(self) -> float:
        """Nominal external root diameter (mm)."""
        return self.spec.minor_diameter

    @property
    def pitch_diameter(self) -> float:
        """Nominal pitch diameter (mm)."""
        return self.spec.pitch_diameter

    @property
    def pitch(self) -> float:
        """Axial pitch (mm)."""
        return self.spec.pitch

    @property
    def thread_depth(self) -> float:
        """Nominal radial thread height (mm)."""
        return self.spec.thread_depth

    @property
    def crest_width(self) -> float:
        """Crest flat axial width (mm)."""
        return self.spec.crest_width

    @property
    def root_width(self) -> float:
        """Root flat axial width (mm)."""
        return self.spec.root_width


__all__ = [
    "FDM_TRAPEZOIDAL_FLANK_DEG",
    "ISO_METRIC_THREADS",
    "MIN_TRAPEZOIDAL_FLAT_WIDTH",
    "ThreadClearance",
    "ThreadSpec",
    "UTS_THREADS",
]
