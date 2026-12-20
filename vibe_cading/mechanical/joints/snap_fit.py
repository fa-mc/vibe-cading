# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import math

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Solid
from vibe_cading.print_settings import ProfileSpec, resolve_profile
from vibe_cading.protocols import AssemblyPiece


class CantileverSnapFit:
    """Parametric Cantilever Snap-Fit joint.

    The base of the hook is at (X=0, Y=0, Z=0), extending fully in +Z.

    The hook head faces the +X direction. The flexible beam bends in the
    -X direction upon insertion, then snaps back into the catch lip,
    which also faces +X.

    Through-vs-blind: the snap-fit cutter is fundamentally **blind**
    along the insertion axis (the catch cavity has a defined ceiling),
    but the entry face below Z=0 is overcut via the baked
    ``_CUTTER_ENTRY_OVERLAP`` so the cavity opens cleanly into the host
    body's external face.  1 mm matches the historical
    ``female(overlap=1.0)`` default.
    """

    # Class-level entry overcut baked into ``to_cutter``.  Matches the
    # historical ``female(overlap=1.0)`` default to preserve byte-perfect
    # parity with callers that previously relied on the default.
    _CUTTER_ENTRY_OVERLAP: float = 1.0

    def __init__(
        self,
        length: float = 10.0,
        width: float = 5.0,
        thickness: float = 2.0,
        hook_depth: float = 1.5,
        insertion_angle: float = 30.0,
        retention_angle: float = 90.0,
        clearance: float = 0.2
    ):
        """
        Args:
            length: Z-height of the flexible beam up to the hook's ledge.
            width: Y-width of the cantilever hook.
            thickness: X-thickness of the main beam shaft.
            hook_depth: How far the hook protrudes beyond the beam in +X.
            insertion_angle: The ramp angle (from vertical Z) for easy sliding.
            retention_angle: The return angle (90 for permanent locking, <90 for release).
            clearance: Extra dimensional space around the female catch for printing tolerances.
        """
        self.length = length
        self.width = width
        self.thickness = thickness
        self.hook_depth = hook_depth
        self.insertion_angle = insertion_angle
        self.retention_angle = retention_angle
        self.clearance = clearance

    def male(self, overlap: float = 1.0) -> Solid:
        """Returns the cantilever hook body intended to be unioned onto a base."""
        h_insertion = self.hook_depth / math.tan(math.radians(self.insertion_angle))

        if self.retention_angle == 90.0:
            h_retention = 0.0
        else:
            h_retention = self.hook_depth / math.tan(math.radians(self.retention_angle))

        pts = [
            (0, -overlap),                                   # Back heel
            (self.thickness, -overlap),                      # Front heel
            (self.thickness, self.length - h_retention),     # Beam inner edge (starts ledge drop if any)
            (self.thickness + self.hook_depth, self.length), # Hook ledge tip
            (self.thickness, self.length + h_insertion),     # Hook top tip
            (0, self.length + h_insertion),                  # Back top (straight column)
        ]

        bd = require_build123d("CantileverSnapFit")
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts, align=None)
            bd.extrude(amount=self.width / 2.0, both=True)
        return Solid.from_native(bp)

    def to_cutter(self, profile: ProfileSpec = None) -> Solid:
        """Returns the cutting cavity to receive the cantilever hook.

        The cavity includes the insertion void, the deflection space
        behind the beam, and the engage lip.  Entry overlap baked at
        ``_CUTTER_ENTRY_OVERLAP`` (1 mm).

        :param profile: Validated via :func:`resolve_profile` for
            ``CutterProtocol`` conformance; snap-fit clearance is owned
            by the ``clearance`` constructor argument since the joint
            tolerance is a geometric (not manufacturing) concern.
        """
        resolve_profile(profile)
        overlap = self._CUTTER_ENTRY_OVERLAP
        h_insertion = self.hook_depth / math.tan(math.radians(self.insertion_angle))
        top_z = self.length + h_insertion + overlap

        # Deflection space: the beam bends backward by `hook_depth`
        back_x = -(self.hook_depth + self.clearance)

        # The main shaft where beam sits
        front_shaft_x = self.thickness + self.clearance

        # The catch recess where the hook expands into
        front_catch_x = self.thickness + self.hook_depth + self.clearance

        if self.retention_angle == 90.0:
            h_retention = 0.0
        else:
            h_retention = self.hook_depth / math.tan(math.radians(self.retention_angle))

        # Add Z-clearance to the catch altitude so the ledge has room to click
        catch_z = self.length + self.clearance

        pts = [
            (back_x, -overlap),
            (front_shaft_x, -overlap),
            (front_shaft_x, catch_z - h_retention),
            (front_catch_x, catch_z),
            (front_catch_x, top_z),
            (back_x, top_z),
        ]

        bd = require_build123d("CantileverSnapFit.to_cutter")
        with bd.BuildPart() as bp:
            with bd.BuildSketch(bd.Plane.XZ):
                bd.Polygon(*pts, align=None)
            bd.extrude(amount=(self.width / 2.0) + self.clearance, both=True)
        return Solid.from_native(bp)

    @property
    def solid(self) -> Solid:
        """Single-instance solid view — returns the male hook with the joint's
        default attachment overlap (1 mm).
        """
        return self.male()

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a male hook beside a block with the female cavity cut into it."""
        joint = cls(length=12, hook_depth=1.5)

        # Show the hook
        male_hook = joint.male()

        # Create a base block and cut the female cavity into it
        bd = require_build123d("CantileverSnapFit.demo")
        female_base = Solid.from_native(
            bd.Pos(-4.0, 0.0, 0.0)
            * bd.Box(
                10.0,
                10.0,
                20.0,
                align=(bd.Align.MIN, bd.Align.CENTER, bd.Align.MIN),
            )
        )
        female_cut = female_base.cut(joint.to_cutter())

        return [
            (male_hook, "Male Hook", "lightblue"),
            (female_cut.translate((15, 0, 0)), "Female Cavity", "lightgreen"),
        ]
