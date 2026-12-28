# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from vibe_cading._b123d_utils import require_build123d
from vibe_cading.geometry import Assembly, Solid
from vibe_cading.print_settings import ProfileSpec, ToleranceProfile, resolve_profile
from vibe_cading.protocols import AssemblyPiece

_API_RELATIONS = {
    "PrintInPlaceHinge": {
        "mating_plane": (
            "Pivot axis along Y through (0, 0, 0); Leaf A along +X, Leaf B "
            "along -X; flat print-bed bottom at Z=-knuckle_diameter/2"
        ),
    },
}


class PrintInPlaceHinge:
    """
    Parametric Print-in-Place Hinge.

    The origin (0,0,0) is located precisely at the center of the hinge axis.
    The hinge is split along the X-axis:
      - Leaf A extends towards +X.
      - Leaf B extends towards -X.

    The hinge pivots on the Y-axis. The mating mechanism relies on
    45-degree conical pins and sockets to allow FDM printing.

    When ``screw_holes=True`` (default), 2 countersunk M3 flat-head screw
    holes are cut into each leaf (4 total) using the ``MetricMachineScrew``
    cutter, tolerance-profile-driven.  Set ``screw_holes=False`` to suppress
    all holes (e.g. when embedding the hinge into an assembly that uses a
    different fastening method).

    Screw-hole positions are computed parametrically from ``leaf_length`` and
    ``width`` so they remain valid across different hinge sizes:
      - X: ``leaf_length * 0.65`` from the hinge axis (one column per leaf).
      - Y: ``± width * 0.25`` (symmetric about Y=0).
    For default 20 mm leaf and 30 mm width this gives X=13.0, Y=±7.5.

    The countersink opens on the **plate top face** (Z = plate top, the face
    facing the hinge knuckle side).  The screw is inserted from that side so
    its head recesses flush with the plate and the shank exits the bottom face
    to engage the mounting substrate.
    """

    def __init__(
        self,
        width: float = 30.0,
        leaf_a_length: float = 20.0,
        leaf_b_length: float = 20.0,
        leaf_a_width: float = None,
        leaf_b_width: float = None,
        thickness: float = 4.0,
        knuckle_diameter: float = 10.0,
        knuckle_count: int = 3,
        angle: float = 0.0,
        screw_holes: bool = True,
        profile: ProfileSpec = None,
    ):
        resolved_profile = resolve_profile(profile)

        self.width = width
        self.leaf_a_length = leaf_a_length
        self.leaf_b_length = leaf_b_length
        self.leaf_a_width = leaf_a_width if leaf_a_width is not None else width
        self.leaf_b_width = leaf_b_width if leaf_b_width is not None else width
        self.thickness = thickness
        self.knuckle_diameter = knuckle_diameter
        self.knuckle_count = max(2, knuckle_count)
        self.angle = angle
        self.screw_holes = screw_holes
        self._profile: ToleranceProfile = resolved_profile
        self.clearance = resolved_profile.free.radial
        self.face_gap = resolved_profile.free.radial
        
        # Calculate knuckle segments
        self.total_gaps = (self.knuckle_count - 1) * self.face_gap
        self.knuckle_width = (self.width - self.total_gaps) / self.knuckle_count
        
        # Conical pin parameters
        self.cone_height = min((self.knuckle_width / 2.0) - 0.5, (self.knuckle_diameter / 2.0) - 1.0)
        self.cone_height = max(1.0, self.cone_height)
        self.cone_base_radius = self.cone_height
        
        # Pre-compute alternating knuckle gap positions
        self._gaps_list = []
        start_y = -self.width / 2.0
        for i in range(self.knuckle_count):
            end_y = start_y + self.knuckle_width
            if i < self.knuckle_count - 1:
                y_gap = end_y + self.face_gap / 2.0
                self._gaps_list.append((i, i+1, y_gap))
            start_y = end_y + self.face_gap

        # Build the two leaves
        self.leaf_a: Solid = self._build_leaf_a()
        self.leaf_b: Solid = self._build_leaf_b()
        
        # Apply user rotation to Leaf B relative to Leaf A
        if self.angle != 0.0:
            self.leaf_b = self.leaf_b.rotate("Y", self.angle, origin=(0, 0, 0))

    def _compute_screw_hole_centers(
        self, leaf_length: float
    ) -> list[tuple[float, float]]:
        """Return 2 (X, Y) hole-center pairs for one leaf (leaf_a coords, +X).

        Positions are computed parametrically so they scale with leaf geometry:
          - X = leaf_length * 0.65  (single column, verified clear of knuckle zone)
          - Y = ± width * 0.25     (symmetric about Y=0)

        For the default 20 mm leaf and 30 mm width: X=13.0, Y=±7.5.

        Margins are asserted at construction time:
          - inner margin (hole edge to knuckle clearance zone) >= 0.5 mm
          - outer margin (hole edge to leaf tip)               >= 0.5 mm
          - Y-edge margin (hole edge to leaf side)             >= 0.5 mm

        Raises ``ValueError`` if any margin is violated (e.g. very short or
        narrow leaf combined with a large knuckle_diameter).
        """
        # Resolve the M3 flat-head cutter head radius (with profile tolerance).
        # M3 flat_head_dia = 5.5 mm nominal (METRIC_SIZES["M3"]["flat_head_dia"]).
        # CounterboreHole inflates the head by free.radial on each side, so:
        #   head_r_with_tol = (5.5 + free.radial * 2) / 2
        head_r = (5.5 + self._profile.free.radial * 2) / 2.0
        # The knuckle clearance zone half-width on X (same formula as _build_leaf_a):
        clearance_x_half = (self.knuckle_diameter + self.face_gap * 4) / 2.0

        hole_x = leaf_length * 0.65
        hole_y = self.width * 0.25

        # Margin validation
        inner_margin = hole_x - head_r - clearance_x_half
        if inner_margin < 0.5:
            raise ValueError(
                f"Screw hole inner margin {inner_margin:.2f} mm < 0.5 mm "
                f"(hole_x={hole_x:.2f}, head_r={head_r:.2f}, "
                f"clearance_zone_half={clearance_x_half:.2f}).  "
                f"Increase leaf_length or decrease knuckle_diameter."
            )
        outer_margin = leaf_length - hole_x - head_r
        if outer_margin < 0.5:
            raise ValueError(
                f"Screw hole outer margin {outer_margin:.2f} mm < 0.5 mm "
                f"(leaf_length={leaf_length:.2f}, hole_x={hole_x:.2f}, "
                f"head_r={head_r:.2f}).  Increase leaf_length."
            )
        y_edge_margin = self.width / 2.0 - hole_y - head_r
        if y_edge_margin < 0.5:
            raise ValueError(
                f"Screw hole Y-edge margin {y_edge_margin:.2f} mm < 0.5 mm "
                f"(width={self.width:.2f}, hole_y={hole_y:.2f}, "
                f"head_r={head_r:.2f}).  Increase width."
            )

        return [(hole_x, hole_y), (hole_x, -hole_y)]

    def _apply_screw_holes(
        self,
        leaf: Solid,
        centers: list[tuple[float, float]],
    ) -> Solid:
        """Cut countersunk M3 flat-head cutter holes into ``leaf`` at ``centers``.

        The cutter origin is placed at the plate top face:
          plate_top_z = thickness / 2 + (thickness - knuckle_diameter) / 2

        For defaults (thickness=4, knuckle_diameter=10):
          plate_top_z = 2 + (4-10)/2 = 2 - 3 = -1.0.
        This is derived from instance attributes — never hardcoded.

        ``centers`` contains (X, Y) pairs already in leaf coordinate space
        (positive X for leaf_a, negative X for leaf_b).
        """
        from vibe_cading.mechanical.screws.metric import MetricMachineScrew
        # Plate top face Z in hinge coordinate space.
        # The box is centered on the XY plane so it spans ±thickness/2 in Z.
        # It is then translated by (thickness - knuckle_diameter) / 2.
        # Plate top face Z = +thickness/2 + translate_z
        #                  = thickness/2 + (thickness - knuckle_diameter) / 2
        # For defaults: 2 + (4-10)/2 = 2 + (-3) = -1.
        plate_top_z = self.thickness / 2 + (self.thickness - self.knuckle_diameter) / 2
        # Sanity: plate_top_z should be <= 0 for typical params (knuckle > thickness).
        # The cutter opens upward from this face toward -Z (INTO the plate),
        # which aligns with CounterboreHole convention (cutter projects -Z).
        cutter = (
            MetricMachineScrew
            .from_size("M3", length=10.0, head_type="flat")
            .to_cutter(profile=self._profile)
        )
        for (hx, hy) in centers:
            leaf = leaf.cut(cutter.translate((hx, hy, plate_top_z)))
        return leaf

    def _get_knuckle_ranges(self, target_parity: int):
        ranges = []
        start_y = -self.width / 2.0
        for i in range(self.knuckle_count):
            end_y = start_y + self.knuckle_width
            if i % 2 == target_parity:
                ranges.append((start_y, end_y, i))
            start_y = end_y + self.face_gap
        return ranges

    def _build_pin(self, y_gap: float, dir_y: int) -> Solid:
        """Build a 45-degree conical pin pointing along ``+Y`` (``dir_y == 1``)
        or ``-Y`` (``dir_y == -1``).

        Note: ``bd.Plane.XZ`` has normal ``-Y``, so the unrotated cone points
        along ``-Y`` and ``dir_y == 1`` rotates 180° around X to point ``+Y``.
        """
        bd = require_build123d("PrintInPlaceHinge")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        pin_h = self.cone_height - self.clearance
        pin_r = self.cone_base_radius - self.clearance

        cone = Solid.from_native(
            bd.Plane.XZ
            * bd.Cone(bottom_radius=pin_r, top_radius=0.01, height=pin_h, align=align_min)
        )
        back = Solid.from_native(
            bd.Plane.XZ
            * bd.Pos(0.0, 0.0, -self.face_gap)
            * bd.Cylinder(radius=pin_r, height=self.face_gap, align=align_min)
        )
        pin = cone.union(back)
        if dir_y == 1:
            pin = pin.rotate("X", 180.0)
        return pin.translate((0.0, y_gap, 0.0))

    def _build_socket(self, y_gap: float, dir_y: int) -> Solid:
        """Build a 45-degree conical socket cavity pointing along ``+Y``
        (``dir_y == 1``) or ``-Y`` (``dir_y == -1``).

        Note: ``bd.Plane.XZ`` has normal ``-Y``, so ``dir_y == 1`` rotates
        180° around X to align with ``+Y``.
        """
        bd = require_build123d("PrintInPlaceHinge")
        align_min = (bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
        soc_h = self.cone_height
        soc_r = self.cone_base_radius

        cone = Solid.from_native(
            bd.Plane.XZ
            * bd.Cone(
                bottom_radius=soc_r,
                top_radius=0.01,
                height=soc_h + 0.1,  # tiny overcut at tip
                align=align_min,
            )
        )
        back = Solid.from_native(
            bd.Plane.XZ
            * bd.Pos(0.0, 0.0, -self.face_gap)
            * bd.Cylinder(radius=soc_r, height=self.face_gap, align=align_min)
        )
        soc = cone.union(back)
        if dir_y == 1:
            soc = soc.rotate("X", 180.0)
        return soc.translate((0.0, y_gap, 0.0))

    def _build_leaf_a(self) -> Solid:
        """Leaf A (+X). Knuckles with even indices (0, 2, 4...)"""
        bd = require_build123d("PrintInPlaceHinge")
        plate = Solid.from_native(
            bd.Pos(
                self.leaf_a_length / 2.0,
                0.0,
                (self.thickness - self.knuckle_diameter) / 2.0,
            )
            * bd.Box(self.leaf_a_length, self.leaf_a_width, self.thickness)
        )

        # Carve rectangular spaces where B's knuckles rotate
        b_ranges = self._get_knuckle_ranges(1)
        clearance_x = self.knuckle_diameter + self.face_gap * 4

        for (y_min, y_max, idx) in b_ranges:
            kw = y_max - y_min
            y_mid = (y_min + y_max) / 2.0
            clearance_box = Solid.from_native(
                bd.Pos(0.0, y_mid, 0.0)
                * bd.Box(clearance_x, kw + self.face_gap * 2, self.knuckle_diameter * 2)
            )
            plate = plate.cut(clearance_box)

        # Build knuckles
        knuckles_solid: Solid | None = None
        a_ranges = self._get_knuckle_ranges(0)
        for (y_min, y_max, idx) in a_ranges:
            y_mid = (y_min + y_max) / 2.0
            kw = y_max - y_min
            knuckle = Solid.from_native(
                bd.Plane.XZ * bd.Cylinder(radius=self.knuckle_diameter / 2.0, height=kw)
            ).translate((0.0, y_mid, 0.0))
            knuckles_solid = knuckle if knuckles_solid is None else knuckles_solid.union(knuckle)

        # Attach male pins (which only ever exist on A leaf knuckles)
        for (left_idx, right_idx, y_gap) in self._gaps_list:
            if left_idx % 2 == 0:
                pin = self._build_pin(y_gap, 1)
                knuckles_solid = pin if knuckles_solid is None else knuckles_solid.union(pin)
            elif right_idx % 2 == 0:
                pin = self._build_pin(y_gap, -1)
                knuckles_solid = pin if knuckles_solid is None else knuckles_solid.union(pin)

        leaf = plate if knuckles_solid is None else plate.union(knuckles_solid)

        if self.screw_holes:
            # Centers computed in leaf_a (+X) coordinate space.
            centers = self._compute_screw_hole_centers(self.leaf_a_length)
            leaf = self._apply_screw_holes(leaf, centers)
            assert leaf.solid_count == 1, (
                "leaf_a screw holes produced floating fragments"
            )

        return leaf

    def _build_leaf_b(self) -> Solid:
        """Leaf B (-X). Knuckles with odd indices (1, 3, 5...)"""
        bd = require_build123d("PrintInPlaceHinge")
        plate = Solid.from_native(
            bd.Pos(
                -self.leaf_b_length / 2.0,
                0.0,
                (self.thickness - self.knuckle_diameter) / 2.0,
            )
            * bd.Box(self.leaf_b_length, self.leaf_b_width, self.thickness)
        )

        # Carve rectangular spaces where A's knuckles rotate
        a_ranges = self._get_knuckle_ranges(0)
        clearance_x = self.knuckle_diameter + self.face_gap * 4

        for (y_min, y_max, idx) in a_ranges:
            kw = y_max - y_min
            y_mid = (y_min + y_max) / 2.0
            clearance_box = Solid.from_native(
                bd.Pos(0.0, y_mid, 0.0)
                * bd.Box(clearance_x, kw + self.face_gap * 2, self.knuckle_diameter * 2)
            )
            plate = plate.cut(clearance_box)

        # Build knuckles
        knuckles_solid: Solid | None = None
        b_ranges = self._get_knuckle_ranges(1)
        for (y_min, y_max, idx) in b_ranges:
            y_mid = (y_min + y_max) / 2.0
            kw = y_max - y_min
            knuckle = Solid.from_native(
                bd.Plane.XZ * bd.Cylinder(radius=self.knuckle_diameter / 2.0, height=kw)
            ).translate((0.0, y_mid, 0.0))
            knuckles_solid = knuckle if knuckles_solid is None else knuckles_solid.union(knuckle)

        leaf = plate if knuckles_solid is None else plate.union(knuckles_solid)

        # Cut female cavities AFTER unioning plate and knuckles so the leaf
        # plate does not refill the lower portion of the conical sockets.
        if knuckles_solid is not None:
            for (left_idx, right_idx, y_gap) in self._gaps_list:
                if left_idx % 2 == 0:
                    leaf = leaf.cut(self._build_socket(y_gap, 1))
                elif right_idx % 2 == 0:
                    leaf = leaf.cut(self._build_socket(y_gap, -1))

        if self.screw_holes:
            # Centers for leaf_b: same Y offsets, but X is negated (−X direction).
            centers_a = self._compute_screw_hole_centers(self.leaf_b_length)
            centers = [(-hx, hy) for (hx, hy) in centers_a]
            leaf = self._apply_screw_holes(leaf, centers)
            assert leaf.solid_count == 1, (
                "leaf_b screw holes produced floating fragments"
            )

        return leaf

    def to_assembly(self) -> Assembly:
        """Return a backend-neutral :class:`Assembly` of Leaf A (+X) and Leaf B (-X)."""
        asm = Assembly(name="PrintInPlaceHinge")
        asm.add(
            self.leaf_a,
            name="LeafA",
            color="steelblue",
            explosion_vector=(1.0, 0.0, 0.0),
            material_role="structural",
        )
        asm.add(
            self.leaf_b,
            name="LeafB",
            color="lightsteelblue",
            explosion_vector=(-1.0, 0.0, 0.0),
            material_role="structural",
        )
        return asm

    def assembly_pieces(self) -> list[AssemblyPiece]:
        """Return ``(solid, name, color)`` tuples for both print-in-place hinge leaves."""
        return self.to_assembly().assembly_pieces()

    @property
    def solid(self) -> Solid:
        """Returns the fully assembled static geometry of the hinge.

        The two leaves are composed into a multi-body ``TopoDS_Compound``
        via :meth:`Solid.compound`, preserving the two independent
        print-in-place bodies without boolean unioning them.
        """
        return self.to_assembly().solid

    @classmethod
    def demo(cls, **kwargs) -> list[AssemblyPiece]:
        """Show a 5-knuckle, 30°-open print-in-place hinge."""
        hinge = cls(
            width=40,
            knuckle_count=5,
            leaf_a_width=40,
            leaf_b_width=60,
            leaf_a_length=25,
            leaf_b_length=25,
            angle=30,
        )
        return [(hinge.solid, "PrintInPlaceHinge", "lightsteelblue")]
