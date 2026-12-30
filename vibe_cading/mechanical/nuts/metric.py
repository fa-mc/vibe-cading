# SPDX-License-Identifier: Apache-2.0

"""
Standard metric nuts.
Includes Hex nuts (ISO 4032), Nyloc nuts (ISO 10511 / DIN 985), and Square nuts (DIN 562).
"""
from __future__ import annotations

import math
from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.mechanical.threads.spec import ThreadSpec
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

_VALID_THREAD_FITS: tuple[str, ...] = ("free", "slip")

_VALUE_DOC = {
    "MetricHexNut.thread_fit": {
        "free": (
            "Standard running/assembly thread clearance derived from "
            "profile.free.radial (default)"
        ),
        "slip": (
            "Snug low-backlash thread clearance derived from "
            "profile.slip.radial"
        ),
    },
    "MetricNylocNut.thread_fit": {
        "free": (
            "Standard running/assembly thread clearance derived from "
            "profile.free.radial (default)"
        ),
        "slip": (
            "Snug low-backlash thread clearance derived from "
            "profile.slip.radial"
        ),
    },
    "MetricSquareNut.thread_fit": {
        "free": (
            "Standard running/assembly thread clearance derived from "
            "profile.free.radial (default)"
        ),
        "slip": (
            "Snug low-backlash thread clearance derived from "
            "profile.slip.radial"
        ),
    },
}


def _validate_nut_thread_kwargs(
    *,
    thread_diameter: float,
    pitch: float | None,
    render_threads: bool,
    thread_fit: str,
) -> float | None:
    """Validate opt-in nut thread kwargs without importing CAD kernels."""
    if not isinstance(render_threads, bool):
        raise ValueError(
            f"render_threads must be a bool, got {render_threads!r}"
        )
    if thread_fit not in _VALID_THREAD_FITS:
        raise ValueError(
            f"thread_fit must be one of {_VALID_THREAD_FITS}, got {thread_fit!r}"
        )
    pitch_f: float | None = None
    if pitch is not None:
        if isinstance(pitch, bool) or not isinstance(pitch, (int, float)):
            raise ValueError(f"pitch must be a finite number, got {pitch!r}")
        pitch_f = float(pitch)
        if not math.isfinite(pitch_f) or pitch_f <= 0.0:
            raise ValueError(f"pitch must be > 0, got {pitch_f!r}")
    if render_threads:
        if thread_diameter <= 0.0:
            raise ValueError(
                f"thread_diameter must be > 0 when render_threads=True, got {thread_diameter!r}"
            )
        if pitch_f is None:
            raise ValueError("pitch must be specified when render_threads=True")
        ThreadSpec(major_diameter=thread_diameter, pitch=pitch_f)
    return pitch_f


class MetricHexNut:
    """Standard Metric Hex Nut generator (ISO 4032 / DIN 934).

    By default (``render_threads=False``), cuts a smooth cylindrical bore.
    Pass ``render_threads=True`` (with ``pitch`` — auto-filled by
    :meth:`from_size`) to cut internal 3D helical threads via
    :class:`~vibe_cading.mechanical.threads.ScrewThread`; ``thread_profile``
    and ``thread_fit`` (``"free"`` or ``"slip"``) take effect only when
    ``render_threads=True``.
    """
    DIMENSIONS = {
        "M2":   {"thread_diameter": 2.0,  "pitch": 0.4,  "width_flats": 4.0,  "thickness": 1.6},
        "M2.5": {"thread_diameter": 2.5,  "pitch": 0.45, "width_flats": 5.0,  "thickness": 2.0},
        "M3":   {"thread_diameter": 3.0,  "pitch": 0.5,  "width_flats": 5.5,  "thickness": 2.4},
        "M4":   {"thread_diameter": 4.0,  "pitch": 0.7,  "width_flats": 7.0,  "thickness": 3.2},
        "M5":   {"thread_diameter": 5.0,  "pitch": 0.8,  "width_flats": 8.0,  "thickness": 4.7},
        "M6":   {"thread_diameter": 6.0,  "pitch": 1.0,  "width_flats": 10.0, "thickness": 5.2},
        "M8":   {"thread_diameter": 8.0,  "pitch": 1.25, "width_flats": 13.0, "thickness": 6.8},
        "M10":  {"thread_diameter": 10.0, "pitch": 1.5,  "width_flats": 16.0, "thickness": 8.4},
        "M12":  {"thread_diameter": 12.0, "pitch": 1.75, "width_flats": 18.0, "thickness": 10.8},
    }

    def __init__(
        self,
        width_flats: float,
        thickness: float,
        thread_diameter: float = 0.0,
        pitch: float | None = None,
        render_threads: bool = False,
        thread_profile: ProfileSpec = None,
        thread_fit: Literal["free", "slip"] = "free",
    ):
        self.width_flats = float(width_flats)
        self.thickness = float(thickness)
        self.thread_diameter = float(thread_diameter)
        self.radius = self.width_flats / 1.7320508075688772
        self.pitch = _validate_nut_thread_kwargs(
            thread_diameter=self.thread_diameter,
            pitch=pitch,
            render_threads=render_threads,
            thread_fit=thread_fit,
        )
        self.render_threads = render_threads
        self._thread_profile: ProfileSpec = thread_profile
        self.thread_fit: Literal["free", "slip"] = thread_fit

    @classmethod
    def from_size(
        cls,
        size: Literal["M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12"],
        pitch: float | None = None,
        render_threads: bool = False,
        thread_profile: ProfileSpec = None,
        thread_fit: Literal["free", "slip"] = "free",
    ) -> "MetricHexNut":
        size = size.upper()
        if size not in cls.DIMENSIONS:
            raise ValueError(f"Unknown nut size {size}. Supported: {list(cls.DIMENSIONS.keys())}")
        dims = cls.DIMENSIONS[size]
        return cls(
            width_flats=dims["width_flats"],
            thickness=dims["thickness"],
            thread_diameter=dims.get("thread_diameter", float(size[1:])),
            pitch=dims["pitch"] if pitch is None else pitch,
            render_threads=render_threads,
            thread_profile=thread_profile,
            thread_fit=thread_fit,
        )

    @property
    def solid(self) -> Solid:
        bd = require_build123d("MetricHexNut")
        face = bd.Face(
            bd.RegularPolygon(radius=self.radius, side_count=6, rotation=0.0).wire()
        )
        base = Solid.from_native(bd.extrude(face, amount=self.thickness))
        if self.render_threads:
            from vibe_cading.mechanical.threads import ScrewThread

            thread = ScrewThread(
                ThreadSpec(major_diameter=self.thread_diameter, pitch=self.pitch),
                self.thickness,
                profile=self._thread_profile,
                fit=self.thread_fit,
            )
            return base.cut(thread.to_cutter(through=True))
        if self.thread_diameter > 0.0:
            align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
            hole_cutter = Solid.from_native(
                bd.Pos(0.0, 0.0, -1.0)
                * bd.Cylinder(
                    radius=self.thread_diameter / 2.0,
                    height=self.thickness + 2.0,
                    align=align,
                )
            )
            base = base.cut(hole_cutter)
        return base

    def to_cutter(self, profile: ProfileSpec = None, fit: str = "captive") -> Solid:
        """Generate a pocket cutter for this nut.

        Parameters
        ----------
        profile:
            Active :class:`~vibe_cading.print_settings.ToleranceProfile`,
            profile name string, or ``None`` to resolve via
            :func:`~vibe_cading.print_settings.resolve_profile`.
        fit:
            ``"captive"`` (default) sizes the pocket from
            ``profile.free.radial`` — loose enough for hand-insertion
            of the nut, suitable for a captive-nut slot or a hex
            recess where the screw passes through. Preserves bit-exact
            backwards-compatibility with every pre-``fit``-kwarg
            caller.

            ``"press"`` sizes the pocket from ``profile.press.radial``
            — an interference fit for hammer-/firm-press insertion of
            the nut, suitable for a self-retaining nut pocket with no
            mechanical capture.

        Notes
        -----
        First-call note: pre-calibration, ``fit="press"`` uses the
        shipped ``press.radial = 0.04`` (about 4× tighter per side
        than ``fit="captive"`` which uses the shipped
        ``free.radial = 0.15``). The first press print is likely to
        feel tight — run a quick test fit (or calibrate via
        ``python3 vibe_cading/tools/calibrate.py``) before relying on a
        press joint in a finished part.
        """
        prof = resolve_profile(profile)
        if fit == "captive":
            # Bit-exact backwards-compat: pass the resolved profile
            # straight through. ``CaptiveNutPocket`` reads
            # ``profile.free.radial`` / ``profile.free.axial``.
            effective = prof
        elif fit == "press":
            # Synthesise a per-call ``ToleranceProfile`` whose ``free``
            # slot carries the press allowances; ``CaptiveNutPocket``
            # is unchanged and continues to read ``free.radial``/
            # ``free.axial`` — but those now reflect ``prof.press``.
            # Option A from design brief §5: keeps the
            # ``CaptiveNutPocket`` wire contract byte-identical, only
            # this method's behaviour changes.
            effective = ToleranceProfile(
                name=f"{prof.name}__press_synth",
                process=prof.process,
                free=prof.press,
                slip=prof.slip,
                press=prof.press,
            )
        else:
            raise ValueError(
                f"unknown fit {fit!r}; expected 'captive' or 'press'"
            )
        # ``CaptiveNutPocket`` reads ``profile.free.radial`` for the
        # pocket inflation; the matching axial allowance lives on the
        # same grade. Under ``fit="press"`` the synthesised profile
        # routes the press allowance through this same path.
        depth_allowance = effective.free.axial
        from vibe_cading.mechanical.holes import CaptiveNutPocket
        pocket = CaptiveNutPocket(
            self.width_flats,
            self.thickness + depth_allowance,
            effective,
        )
        # The pocket translates down by `-thickness` internally, so to
        # match the captive-pocket UP-from-XY convention we translate
        # up by its thickness so it sits at Z=0 and goes to +h.
        # ``CaptiveNutPocket`` is blind-class (no terminal/entry
        # overcut) — this consumer owns any host-body overcut.
        return Solid.from_native(pocket.to_cutter()).translate(
            (0, 0, self.thickness + depth_allowance)
        )

    def to_captive_slot(self, slot_length: float, radial_allowance: float = 0.15, depth_allowance: float = 0.2) -> Solid:
        bd = require_build123d("MetricHexNut.to_captive_slot")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        r = self.radius + radial_allowance
        h = self.thickness + depth_allowance
        face = bd.Face(bd.RegularPolygon(radius=r, side_count=6, rotation=0.0).wire())
        base = Solid.from_native(bd.extrude(face, amount=h))
        chan_width = self.width_flats + (radial_allowance * 2)
        channel = Solid.from_native(
            bd.Pos(0.0, -slot_length / 2.0, 0.0)
            * bd.Box(chan_width, slot_length, h, align=align)
        )
        return base.union(channel)

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show M3 hex / nyloc / square nuts side-by-side."""
        hex_nut = cls.from_size("M3")
        nyloc_nut = MetricNylocNut.from_size("M3")
        square_nut = MetricSquareNut.from_size("M3")
        return [
            (hex_nut.solid.translate((-10, 0, 0)),    "M3 Hex Nut",    "royalblue"),
            (nyloc_nut.solid.translate((0, 0, 0)),    "M3 Nyloc Nut",  "gold"),
            (square_nut.solid.translate((10, 0, 0)),  "M3 Square Nut", "tomato"),
        ]


class MetricNylocNut(MetricHexNut):
    """Standard Metric Nyloc Nut generator (ISO 10511 / DIN 985).

    Uses ISO 4032 / ISO 10511 across-flats widths for M10 (16.0 mm) and
    M12 (18.0 mm) to stay consistent with :class:`MetricHexNut`.
    """
    DIMENSIONS = {
        "M2.5": {"thread_diameter": 2.5,  "pitch": 0.45, "width_flats": 5.0,  "thickness": 3.8},
        "M3":   {"thread_diameter": 3.0,  "pitch": 0.5,  "width_flats": 5.5,  "thickness": 4.0},
        "M4":   {"thread_diameter": 4.0,  "pitch": 0.7,  "width_flats": 7.0,  "thickness": 5.0},
        "M5":   {"thread_diameter": 5.0,  "pitch": 0.8,  "width_flats": 8.0,  "thickness": 5.0},
        "M6":   {"thread_diameter": 6.0,  "pitch": 1.0,  "width_flats": 10.0, "thickness": 6.0},
        "M8":   {"thread_diameter": 8.0,  "pitch": 1.25, "width_flats": 13.0, "thickness": 8.0},
        "M10":  {"thread_diameter": 10.0, "pitch": 1.5,  "width_flats": 16.0, "thickness": 10.0},
        "M12":  {"thread_diameter": 12.0, "pitch": 1.75, "width_flats": 18.0, "thickness": 12.0},
    }

    @classmethod
    def from_size(
        cls,
        size: Literal["M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12"],
        pitch: float | None = None,
        render_threads: bool = False,
        thread_profile: ProfileSpec = None,
        thread_fit: Literal["free", "slip"] = "free",
    ) -> "MetricNylocNut":
        # Own override (not inherited) so the engine_api enum advertises the
        # Nyloc-specific size set — DIN 985 Nyloc has no "M2", unlike the
        # parent hex-nut DIMENSIONS.  Geometry is unchanged: delegate to the
        # parent factory, which reads ``cls.DIMENSIONS`` (here MetricNyloc's).
        return super().from_size(
            size,
            pitch=pitch,
            render_threads=render_threads,
            thread_profile=thread_profile,
            thread_fit=thread_fit,
        )


class MetricSquareNut:
    """Standard Metric Square Nut generator (DIN 562).

    By default (``render_threads=False``), cuts a smooth cylindrical bore.
    Pass ``render_threads=True`` (with ``pitch`` — auto-filled by
    :meth:`from_size`) to cut internal 3D helical threads via
    :class:`~vibe_cading.mechanical.threads.ScrewThread`; ``thread_profile``
    and ``thread_fit`` (``"free"`` or ``"slip"``) take effect only when
    ``render_threads=True``.
    """
    DIMENSIONS = {
        "M2":   {"thread_diameter": 2.0,  "pitch": 0.4,  "width_flats": 4.0,  "thickness": 1.2},
        "M2.5": {"thread_diameter": 2.5,  "pitch": 0.45, "width_flats": 5.0,  "thickness": 1.6},
        "M3":   {"thread_diameter": 3.0,  "pitch": 0.5,  "width_flats": 5.5,  "thickness": 1.8},
        "M4":   {"thread_diameter": 4.0,  "pitch": 0.7,  "width_flats": 7.0,  "thickness": 2.2},
        "M5":   {"thread_diameter": 5.0,  "pitch": 0.8,  "width_flats": 8.0,  "thickness": 2.7},
        "M6":   {"thread_diameter": 6.0,  "pitch": 1.0,  "width_flats": 10.0, "thickness": 3.2},
        "M8":   {"thread_diameter": 8.0,  "pitch": 1.25, "width_flats": 13.0, "thickness": 4.0},
        "M10":  {"thread_diameter": 10.0, "pitch": 1.5,  "width_flats": 17.0, "thickness": 5.0},
    }

    def __init__(
        self,
        width_flats: float,
        thickness: float,
        thread_diameter: float = 0.0,
        pitch: float | None = None,
        render_threads: bool = False,
        thread_profile: ProfileSpec = None,
        thread_fit: Literal["free", "slip"] = "free",
    ):
        self.width_flats = float(width_flats)
        self.thickness = float(thickness)
        self.thread_diameter = float(thread_diameter)
        self.pitch = _validate_nut_thread_kwargs(
            thread_diameter=self.thread_diameter,
            pitch=pitch,
            render_threads=render_threads,
            thread_fit=thread_fit,
        )
        self.render_threads = render_threads
        self._thread_profile: ProfileSpec = thread_profile
        self.thread_fit: Literal["free", "slip"] = thread_fit

    @classmethod
    def from_size(
        cls,
        size: Literal["M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10"],
        pitch: float | None = None,
        render_threads: bool = False,
        thread_profile: ProfileSpec = None,
        thread_fit: Literal["free", "slip"] = "free",
    ) -> "MetricSquareNut":
        size = size.upper()
        if size not in cls.DIMENSIONS:
            raise ValueError(f"Unknown nut size {size}. Supported: {list(cls.DIMENSIONS.keys())}")
        dims = cls.DIMENSIONS[size]
        return cls(
            width_flats=dims["width_flats"],
            thickness=dims["thickness"],
            thread_diameter=dims.get("thread_diameter", float(size[1:])),
            pitch=dims["pitch"] if pitch is None else pitch,
            render_threads=render_threads,
            thread_profile=thread_profile,
            thread_fit=thread_fit,
        )

    @property
    def solid(self) -> Solid:
        bd = require_build123d("MetricSquareNut")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        base = Solid.from_native(
            bd.Box(self.width_flats, self.width_flats, self.thickness, align=align)
        )
        if self.render_threads:
            from vibe_cading.mechanical.threads import ScrewThread

            thread = ScrewThread(
                ThreadSpec(major_diameter=self.thread_diameter, pitch=self.pitch),
                self.thickness,
                profile=self._thread_profile,
                fit=self.thread_fit,
            )
            return base.cut(thread.to_cutter(through=True))
        if self.thread_diameter > 0.0:
            hole_cutter = Solid.from_native(
                bd.Pos(0.0, 0.0, -1.0)
                * bd.Cylinder(
                    radius=self.thread_diameter / 2.0,
                    height=self.thickness + 2.0,
                    align=align,
                )
            )
            base = base.cut(hole_cutter)
        return base

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        bd = require_build123d("MetricSquareNut.to_cutter")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        prof = resolve_profile(profile)
        radial_allowance = prof.free.radial
        depth_allowance = prof.free.axial
        w = self.width_flats + (radial_allowance * 2)
        h = self.thickness + depth_allowance
        return Solid.from_native(bd.Box(w, w, h, align=align))

    def to_captive_slot(self, slot_length: float, radial_allowance: float = 0.15, depth_allowance: float = 0.2) -> Solid:
        bd = require_build123d("MetricSquareNut.to_captive_slot")
        align = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        w = self.width_flats + (radial_allowance * 2)
        h = self.thickness + depth_allowance
        base = Solid.from_native(bd.Box(w, w, h, align=align))
        channel = Solid.from_native(
            bd.Pos(0.0, -slot_length / 2.0, 0.0)
            * bd.Box(w, slot_length, h, align=align)
        )
        return base.union(channel)
