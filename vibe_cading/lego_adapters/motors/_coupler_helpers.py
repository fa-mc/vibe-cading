# SPDX-License-Identifier: Apache-2.0

"""Shared private build123d helpers for 540/550 D-shaft couplers.

Imports zero CAD kernels at module import time (loads ``build123d`` lazily
through :func:`~vibe_cading._b123d_utils.require_build123d`).
"""

from __future__ import annotations

from vibe_cading.geometry import Solid
from vibe_cading.lego_adapters.motors._constants import SHAFT_DIA, SHAFT_D_FLAT
from vibe_cading.mechanical.screws.constants import METRIC_SIZES
from vibe_cading.print_settings import ToleranceProfile


def validate_metric_screw_size(
    size: str | None,
    *,
    param_name: str,
) -> str | None:
    """Validate an optional metric screw size against ``METRIC_SIZES``."""
    if size is None:
        return None
    if not isinstance(size, str) or not size.strip():
        raise ValueError(f"{param_name} must be a metric size string or None, got {size!r}")
    key = size.strip().upper()
    if key not in METRIC_SIZES:
        raise ValueError(
            f"Unsupported {param_name} size {size!r}; expected one of {sorted(METRIC_SIZES)}"
        )
    return key


def build_stepped_d_shaft_cutter(
    bd,
    prof: ToleranceProfile,
    shaft_bore_top: float,
    round_root_top: float,
    *,
    shaft_dia: float = SHAFT_DIA,
    shaft_d_flat: float = SHAFT_D_FLAT,
    conical_roof: bool = False,
) -> Solid:
    """Build the stepped round -> 43-deg beveled D-cut 3.175 mm motor shaft bore cutter.

    Parameters
    ----------
    bd :
        Lazily-loaded ``build123d`` module.
    prof : ToleranceProfile
        Resolved profile supplying ``free.radial`` clearance on both the round
        bore radius and the D-flat chord.
    shaft_bore_top : float
        Top Z of the cylindrical shaft bore (mm, coupler-local Z).
    round_root_top : float
        Top Z of the uncut lower round-root zone (mm, coupler-local Z). Above
        this height, a <= 43-deg bevel introduces the D-flat key at ``+X``.
    shaft_dia : float
        Nominal steel motor shaft OD (mm). Default ``3.175`` (``1/8"``).
    shaft_d_flat : float
        Nominal thickness across the D-flat (mm). Default ``2.75``.
    conical_roof : bool
        When ``True``, cap the top of the bore with a 45-deg self-supporting
        cone of height ``shaft_r`` (zero OH5 ceiling); when ``False``, extend
        ``+0.10 mm`` above *shaft_bore_top* to avoid coplanar boolean faces
        into an upper coaxial socket.
    """
    shaft_r = shaft_dia / 2.0 + prof.free.radial
    flat_x = (shaft_d_flat - shaft_dia / 2.0) + prof.free.radial
    if flat_x >= shaft_r:
        raise ValueError(
            f"D-flat offset ({flat_x:.3f} mm) must be < shaft_r ({shaft_r:.3f} mm)"
        )
    bevel_h = (shaft_r - flat_x) + 0.05  # ~43 deg from vertical -> support-free

    with bd.BuildPart() as round_bp:
        with bd.BuildSketch(bd.Plane.XY.offset(-0.05)):
            bd.Circle(shaft_r)
        bd.extrude(amount=shaft_bore_top + (0.05 if conical_roof else 0.15))
        if conical_roof:
            with bd.Locations((0.0, 0.0, shaft_bore_top)):
                bd.Cone(
                    bottom_radius=shaft_r,
                    top_radius=0.0,
                    height=shaft_r,
                    align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                )
    shaft_cutter = Solid.from_native(round_bp.part)

    key_x_outer = shaft_r + 1.0
    key_z_top = shaft_bore_top + (shaft_r + 0.2 if conical_roof else 0.2)
    with bd.BuildPart() as key_bp:
        with bd.BuildSketch(bd.Plane.XZ):
            bd.Polygon(
                [
                    (shaft_r, round_root_top),
                    (flat_x, round_root_top + bevel_h),
                    (flat_x, key_z_top),
                    (key_x_outer, key_z_top),
                    (key_x_outer, round_root_top),
                ],
                align=None,
            )
        bd.extrude(amount=shaft_r * 3.0, both=True)
    return shaft_cutter.cut(Solid.from_native(key_bp.part))


def cut_radial_grub_screw(
    bd,
    prof: ToleranceProfile,
    solid: Solid,
    z_local: float,
    outer_dia: float,
    grub_screw: str | None,
) -> Solid:
    """Cut a round radial self-tapping grub screw pilot bore from ``+X`` onto the D-flat."""
    size_key = validate_metric_screw_size(grub_screw, param_name="grub_screw")
    if size_key is None:
        return solid
    grub_r = float(METRIC_SIZES[size_key]["tap"]) / 2.0 + prof.press.radial
    with bd.BuildPart() as grub_bp:
        with bd.BuildSketch(bd.Plane.YZ):
            with bd.Locations((0.0, z_local)):
                bd.Circle(grub_r)
        bd.extrude(amount=outer_dia / 2.0 + 0.5)
    return solid.cut(Solid.from_native(grub_bp.part))
