# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from typing import Literal

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.lego.constants import PIN_HOLE_DIAMETER
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


# Standard Technic counterbore spec (measured from STP loose-fit file)
TECHNIC_PIN_CB_DIAMETER: float = 6.2          # outer flange / counterbore diameter
TECHNIC_PIN_CB_DEPTH: float = 1.0             # depth of each counterbore end

_VALID_COUNTERBORE_ENDS = ("both", "entry", "none")
_VALID_COUNTERBORE_CHAMFERS = ("none", "entry", "far", "both")


# Per-value glosses for the engine_api `value_doc` field (schema 1.1).
# Co-located with the Literal annotations so the drift-guard test reads the
# same source the annotation declares (design §D5).  The validator
# (R8b) enforces these keys stay a subset of the allowed_values.
_VALUE_DOC = {
    "TechnicPinHole.fit": {
        "free":  "loosest grade — generous clearance for easy hand assembly",
        "slip":  "default sliding fit — pin slides/rotates without play (pin-in-socket)",
        "press": "tightest grade — interference fit, firm push-in, self-retaining",
    },
    "TechnicPinHole.counterbore_chamfer": {
        "none":  "90-deg square counterbore step on both ends (standard LEGO)",
        "entry": "45-deg internal conical transition inboard of the entry (Z=0) counterbore",
        "far":   "45-deg internal conical transition inboard of the far (Z=depth) counterbore",
        "both":  "45-deg internal conical transition inboard of both counterbores",
    },
}


class TechnicPinHole:
    """Lego Technic pin hole profile.

    Builds a cylindrical cutter sized to the Technic pin *hole* dimensions,
    with optional counterbores on both ends (matching the flanged recess on
    the real part).

    Use the :pymeth:`to_cutter` method as a boolean cutter::

        from vibe_cading.lego.cutters.technic_pin_hole import TechnicPinHole

        hole = TechnicPinHole(depth=8.0)
        part = part.cut(hole.to_cutter())

    The legacy ``.solid`` accessor remains as an alias for backwards
    compatibility and is read-only.

    Through-vs-blind: this cutter is **blind** by design — the bore
    terminates exactly at the requested ``depth`` so the upper
    counterbore forms a defined-floor cavity.  A 0.01 mm entry overcut
    is baked at Z=0 so the cutter clears the host face cleanly.

    Profile awareness
    -----------------

    ``PIN_HOLE_DIAMETER`` (4.8 mm) is the **real-Lego nominal** envelope —
    no printer clearance is baked into the constant.  Printer / material
    clearance is supplied by the active
    :class:`~vibe_cading.print_settings.ToleranceProfile`:

    * The **bore** diameter is sized ``PIN_HOLE_DIAMETER + 2 *
      grade.radial`` (the round envelope), matching ``TechnicAxleHole`` /
      ``Bearing`` / ``ClearanceHole`` patterns.  ``fit`` selects the
      :class:`~vibe_cading.print_settings.FitGrade` ("slip" / "free" /
      "press"); default ``fit="slip"`` per ``docs/print-tolerances.md``
      §1 (pin-in-printed-socket = slip semantics).
    * The **counterbore** diameter is **NOT** profile-widened.  It is a
      seating surface for the real LEGO pin's flanged head (Cailliau
      6.0–6.2 mm range) — a one-time press-down-and-seat interface, not
      a sliding interface.  The default ``6.2 mm`` is already the
      loose-FDM edge of the Cailliau range; adding ``2 * slip.radial``
      on top would exceed the range and risk loss of seat.  The
      counterbore stays printer-independent at this scale.

    To tune the printed pin fit, calibrate ``slip.radial`` in
    ``local/print_profiles_user.json`` via ``python3 vibe_cading/tools/calibrate.py``
    — not the constants.  See ``docs/print-tolerances.md`` §4.

    Parameters
    ----------
    depth:
        Total axial depth of the hole (mm).
    diameter:
        Explicit bore-diameter override (mm).  When ``None`` (the
        default) the bore is computed as ``PIN_HOLE_DIAMETER + 2 *
        profile.<fit>.radial``.  When non-``None`` the value wins
        as-is — **no profile widening is applied on top**, allowing callers
        such as custom fit gauges to request an exact bore directly.
    counterbore_depth:
        Depth of each counterbore end cap (mm). Pass 0 to omit. Default 1.0.
    counterbore_diameter:
        Diameter of the counterbore flanges (mm). Default 6.2 mm.
        Stays at nominal — see the *Profile awareness* note above.
    counterbore_ends:
        Which rims carry a counterbore flange. Keyword-only.

        * ``"both"`` (default) — entry and far rim, the **through-hole**
          shape. Matches LDraw's ``connhole`` primitive and preserves every
          pre-existing caller's geometry byte-for-byte.
        * ``"entry"`` — entry rim only, the **blind-hole** shape. Matches
          LDraw's ``connhol3``, which real LEGO parts use where a pin hole
          stops inside the part: there is no far face for a flange to sit
          on, and cutting one anyway hollows out the material behind the
          bore floor — exactly where a blind hole has least to spare.
        * ``"none"`` — plain bore, no flanges at either end.

        Independent of ``counterbore_depth``: setting that to ``0`` also
        yields a plain bore, but ``counterbore_ends`` says *where* rather
        than *how deep*, so the two compose without either being a magic
        sentinel for the other.
    fit:
        Tolerance fit grade selector — ``"slip"`` / ``"free"`` /
        ``"press"``.  Default ``"slip"`` (pin-in-socket semantics).
        Ignored when ``diameter`` is passed explicitly.
    profile:
        Manufacturing tolerance profile.  Accepts a
        :class:`~vibe_cading.print_settings.ToleranceProfile` instance,
        a string profile name (resolved via
        :func:`~vibe_cading.print_settings.get_profile`), or ``None`` to
        resolve the process-global profile lazily at construction time.
        Ignored when ``diameter`` is passed explicitly.
    counterbore_chamfer:
        Opt-in 45 deg internal conical transition inboard of the selected
        cylindrical counterbore(s) to eliminate bed-opening 90 deg annular
        overhangs (DfAM OH5) while preserving the full ``counterbore_depth``
        collar seat. Keyword-only, default ``"none"`` (standard square step).

        * ``"none"`` (default) — square 90 deg step on both ends.
        * ``"entry"`` — 45 deg cone from ``Z = counterbore_depth`` to
          ``Z = counterbore_depth + (counterbore_diameter - bore_diameter) / 2``.
        * ``"far"`` — 45 deg cone from ``Z = depth - counterbore_depth`` down to
          ``Z = depth - counterbore_depth - (counterbore_diameter - bore_diameter) / 2``
          (requires ``counterbore_ends="both"``).
        * ``"both"`` — 45 deg cones inboard of both counterbores (requires
          ``counterbore_ends="both"``).
    """

    DEFAULT_DIAMETER: float = PIN_HOLE_DIAMETER
    DEFAULT_CB_DEPTH: float = TECHNIC_PIN_CB_DEPTH
    DEFAULT_CB_DIAMETER: float = TECHNIC_PIN_CB_DIAMETER

    # Blind cutter — terminal face exactly at ``depth``; small entry overcut.
    _THROUGH: bool = False
    _ENTRY_OVERCUT: float = 0.01

    @classmethod
    def standard(
        cls,
        depth: float,
        *,
        fit: Literal["free", "slip", "press"] = "slip",
        profile: ProfileSpec = None,
        counterbore_ends: Literal["both", "entry", "none"] = "both",
        counterbore_chamfer: Literal["none", "entry", "far", "both"] = "none",
    ) -> TechnicPinHole:
        """Factory: standard Technic pin hole with default counterbore spec.

        Forwards ``fit``, ``profile``, ``counterbore_ends``, and
        ``counterbore_chamfer`` through to the constructor so the printed bore
        tracks the active :class:`~vibe_cading.print_settings.ToleranceProfile`
        and optional FDM printability relief. Counterbore defaults remain at
        the real-liftarm Cailliau spec.
        """
        return cls(
            depth=depth,
            diameter=None,                                # route through profile
            counterbore_depth=cls.DEFAULT_CB_DEPTH,
            counterbore_diameter=cls.DEFAULT_CB_DIAMETER,
            fit=fit,
            profile=profile,
            counterbore_ends=counterbore_ends,
            counterbore_chamfer=counterbore_chamfer,
        )

    def __init__(
        self,
        depth: float,
        diameter: float | None = None,
        counterbore_depth: float = DEFAULT_CB_DEPTH,
        counterbore_diameter: float = DEFAULT_CB_DIAMETER,
        fit: Literal["free", "slip", "press"] = "slip",
        profile: ProfileSpec = None,
        *,
        counterbore_ends: Literal["both", "entry", "none"] = "both",
        counterbore_chamfer: Literal["none", "entry", "far", "both"] = "none",
    ):
        if counterbore_ends not in _VALID_COUNTERBORE_ENDS:
            raise ValueError(
                f"counterbore_ends must be 'both', 'entry' or 'none', "
                f"got {counterbore_ends!r}"
            )
        if counterbore_chamfer not in _VALID_COUNTERBORE_CHAMFERS:
            raise ValueError(
                f"counterbore_chamfer must be 'none', 'entry', 'far' or 'both', "
                f"got {counterbore_chamfer!r}"
            )
        # Bore-diameter resolution — the single load-bearing formula.
        # An explicit ``diameter=`` kwarg wins as-is; the profile path is
        # only taken when the caller leaves the override at its ``None``
        # default, letting custom gauges or sweeps request exact bores directly.
        if diameter is not None:
            bore_diameter = diameter
        else:
            # ``profile`` may be a ToleranceProfile instance, a string
            # profile name, or None (lazy process-global lookup).
            resolved_profile = resolve_profile(profile)
            # ``fit`` maps to one of FitGrade("free"|"slip"|"press") on
            # the resolved ToleranceProfile.  ``grade.radial`` is
            # half-extra-material on diameter — the bore widens by
            # ``2 * grade.radial``.  Mirrors TechnicAxleHole.TIP_TO_TIP.
            grade = getattr(resolved_profile, fit)
            bore_diameter = PIN_HOLE_DIAMETER + 2 * grade.radial

        has_cb = counterbore_depth > 0 and counterbore_ends != "none"
        if counterbore_chamfer != "none":
            if not has_cb:
                raise ValueError(
                    "counterbore_chamfer requires an active counterbore "
                    f"(counterbore_depth={counterbore_depth!r}, "
                    f"counterbore_ends={counterbore_ends!r})"
                )
            if counterbore_chamfer in ("far", "both") and counterbore_ends != "both":
                raise ValueError(
                    f"counterbore_chamfer={counterbore_chamfer!r} requires a far "
                    f"counterbore (counterbore_ends='both'), got {counterbore_ends!r}"
                )
            if counterbore_diameter <= bore_diameter:
                raise ValueError(
                    f"counterbore_chamfer requires counterbore_diameter "
                    f"({counterbore_diameter}) > bore diameter ({bore_diameter})"
                )
            cone_h = (counterbore_diameter - bore_diameter) / 2.0
            z_bore_hi = (
                depth - counterbore_depth
                if counterbore_ends == "both"
                else depth
            )
            avail_span = z_bore_hi - counterbore_depth
            needed_span = 2.0 * cone_h if counterbore_chamfer == "both" else cone_h
            if needed_span >= avail_span - 1e-9:
                raise ValueError(
                    f"counterbore_chamfer={counterbore_chamfer!r} needs {needed_span:.3f} mm "
                    f"of axial bore span (cone_h={cone_h:.3f} mm), exceeding available "
                    f"bore span ({avail_span:.3f} mm)"
                )

        self.depth = depth
        self.diameter = bore_diameter
        # Counterbore stays at nominal — printer-independent seating
        # surface; see the *Profile awareness* note in the class docstring.
        self.counterbore_depth = counterbore_depth
        self.counterbore_diameter = counterbore_diameter
        self.counterbore_ends = counterbore_ends
        self.counterbore_chamfer = counterbore_chamfer
        self._solid: Solid = self._build()

    def _build_revolved_chamfered(self, bd) -> Solid:
        """Build an axially symmetric pin hole with 45 deg internal counterbore cone(s)."""
        r_b = self.diameter / 2.0
        r_c = self.counterbore_diameter / 2.0
        cb = self.counterbore_depth
        d = self.depth
        ov = self._ENTRY_OVERCUT
        cone_h = r_c - r_b

        # Explicit 3D meridian in the XZ plane (X >= 0) revolved around Axis.Z so
        # cylinders and 45 deg cones are exact analytic OCCT surfaces with zero
        # coincident-face boolean seams.
        meridian: list[tuple[float, float]] = [
            (0.0, -ov),
            (r_c, -ov),
            (r_c, cb),
        ]
        if self.counterbore_chamfer in ("entry", "both"):
            meridian.append((r_b, cb + cone_h))
        else:
            meridian.append((r_b, cb))

        if self.counterbore_ends == "both":
            if self.counterbore_chamfer in ("far", "both"):
                meridian.append((r_b, d - cb - cone_h))
                meridian.append((r_c, d - cb))
            else:
                meridian.append((r_b, d - cb))
                meridian.append((r_c, d - cb))
            meridian.append((r_c, d))
        else:
            meridian.append((r_b, d))
        meridian.append((0.0, d))

        pts_3d = [(x, 0.0, z) for x, z in meridian]
        face = bd.Face(bd.Wire.make_polygon(pts_3d, close=True))
        return Solid.from_native(
            bd.revolve(face, axis=bd.Axis.Z, revolution_arc=360.0)
        )

    def _build(self) -> Solid:
        # Standard bore strictly bounded to the requested depth.
        # We use a small overcut at the bottom (Z=0) so it cuts cleanly
        # when placed flush against a face, but it ends exactly at self.depth.
        bd = require_build123d("TechnicPinHole")
        if self.counterbore_chamfer != "none":
            return self._build_revolved_chamfered(bd)

        overcut = self._ENTRY_OVERCUT

        # Default path (counterbore_chamfer="none"): preserved verbatim so all
        # pre-existing callers stay byte-for-byte identical.
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        bore = Solid.from_native(
            bd.Pos(0.0, 0.0, -overcut)
            * bd.Cylinder(
                radius=self.diameter / 2.0,
                height=self.depth + overcut,
                align=align_min,
            )
        )

        if self.counterbore_depth > 0 and self.counterbore_ends != "none":
            cb_bottom = Solid.from_native(
                bd.Pos(0.0, 0.0, -overcut)
                * bd.Cylinder(
                    radius=self.counterbore_diameter / 2.0,
                    height=self.counterbore_depth + overcut,
                    align=align_min,
                )
            )
            bore = bore.union(cb_bottom)
            if self.counterbore_ends == "both":
                # Top counterbore stops exactly at self.depth, forming the blind cavity
                cb_top = Solid.from_native(
                    bd.Pos(0.0, 0.0, self.depth - self.counterbore_depth)
                    * bd.Cylinder(
                        radius=self.counterbore_diameter / 2.0,
                        height=self.counterbore_depth,
                        align=align_min,
                    )
                )
                bore = bore.union(cb_top)

        return bore

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Return the cutter solid for boolean subtraction.

        The Technic pin hole's geometry is fully defined by its
        constructor parameters; the ``profile`` argument is accepted to
        satisfy :class:`vibe_cading.protocols.CutterProtocol` (validated
        via :func:`resolve_profile` when supplied) but does not affect
        output.  (Tolerance bake-in happens at construction time.)
        """
        if profile is not None:
            resolve_profile(profile)
        return self._solid

    @property
    def solid(self) -> Solid:
        """Legacy alias for :pymeth:`to_cutter` — returns the cutter solid."""
        return self._solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a depth-8 standard pin hole cut into a small Ø8 cylinder."""
        bd = require_build123d("TechnicPinHole.demo")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        depth = 8.0
        hole_cutter = cls.standard(depth=depth).to_cutter()
        main_body = Solid.from_native(
            bd.Cylinder(radius=8.0 / 2.0, height=depth, align=align_min)
        )
        part = main_body.cut(hole_cutter)
        return [(part, "TechnicPinHole demo", "tan")]
