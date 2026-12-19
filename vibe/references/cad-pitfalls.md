# Reference: CAD Modelling Pitfalls, Assemblies & Tolerances

Read this reference before writing or debugging OCCT (`CadQuery` / `build123d`) model geometry, boolean cutters, recesses, multi-part assemblies, parameter sweeps, or tolerance plumbing. Core project invariants live in [vibe/INSTRUCTIONS.md](../INSTRUCTIONS.md).

---

## Known Modelling Pitfalls

### Chord-vs-arc ring (polygonal boolean cutters on cylinders)

**Symptom:** A thin ring of uncut material is left around a cylindrical body after boolean-cutting with a series of polygonal wedge prisms (e.g. approximating an annular cam ramp with N flat wedges).

**Root cause:** The outer (or inner) edge of each wedge cutter is a straight line (chord) connecting two adjacent points on the cylinder's circle. Chords are always inscribed *inside* the arc, so the cutter never reaches the cylinder surface between corner points. The uncut material forms a thin ring whose cross-section equals the **sagitta**:

    sagitta = r × (1 − cos(Δθ / 2))

For r = 5 mm and 72 steps (Δθ = 5°), this is only 0.005 mm — but OCCT treats the cutter boundary as a new face, creating visible edges that the tessellator highlights as a seam or ring even though the geometric gap is sub-micron.

**Fix:** Extend the cutter radius by a small **overcut** (0.1 mm is sufficient) beyond the nominal body boundary. The excess is outside the body and has no effect on the cut, but guarantees the cutter fully overlaps the cylindrical surface. Apply the same logic to inner radii (shrink by overcut).

**General rule:** Whenever a boolean cutter's face is designed to be *coincident* with an existing face of the target body, add a small overcut (typically 0.05–0.1 mm) so the cutter extends *beyond* the target face. Coincident faces are a well-known source of unreliable results in the OCCT boolean kernel.

### Stair-step surface (flat-topped polygon approximation)

**Symptom:** A surface that should be smoothly curved (e.g. a sinusoidal ramp) shows visible stair-step transitions between adjacent facets.

**Root cause:** Each wedge prism's bottom (or top) face is assigned a single Z value evaluated at the wedge midpoint. Adjacent wedges have *different* midpoint Z values, creating discontinuous steps.

**Maximum step height:**

    Δz_max ≈ cam_lift × sin(2θ_steepest) × Δθ

For cam_lift = 2.5 mm and 72 steps (Δθ = 5°): Δz_max ≈ 0.22 mm — within typical FDM layer height (0.2 mm). Increase step count for smoother result: 144 steps → 0.11 mm, 360 steps → 0.044 mm.

**Why the "obvious" fix fails:** The natural impulse is to evaluate the surface function at each wedge *edge* angle (θ_lo, θ_hi) instead of the midpoint, creating sloped bottom faces that form a C0-continuous surface. **This breaks OCCT booleans.** Adjacent sloped wedges share boundary edges at identical (θ, Z) coordinates — effectively coincident faces. Sequential boolean cuts on such geometry produce split solids, negative volumes, or void results. Compound cuts (collecting all wedges and cutting once) also fail.

**Fix:** Keep the midpoint (flat-topped) evaluation and increase the step count if the stair-step height is unacceptable for the application. The flat-topped approach is safe because adjacent wedges have *different* bottom Z values at their shared boundary, preventing coincident faces.

### Incomplete boolean cuts (floating wings / artifacts)

**Symptom:** Thin artifacts, floating "wings", or tabs of material are left behind at the extreme bounds of a part after performing a subtractive boolean cut.

**Root cause:** The base geometric block was extruded to the *absolute maximum bounding box* of the part design (e.g. extending all the way up to an inner, taller feature's height). However, the subtractive cutter tool didn't reach high enough (or deep enough) to completely engulf that maximum bounding box perfectly. This leaves behind a tiny, un-cut wafer of original material.

**Fix (Two approaches):**
1. **Additive bounding:** Do not extrude the main base geometry to the absolute highest/lowest point if that point only belongs to a small localized feature (like a central boss or disk). Extrude the main body only to its true functional height, and use `union()` later to add localized taller features.
2. **Infinite Cutter Overcut:** When building a cutter that bounds a part from the top or bottom (like a surface profile or ramp cutter), *always* extend its orthogonal extrusion height arbitrarily far beyond the body limits (e.g. `needed_h + 10.0` or `100.0` mm) to guarantee it cleanly clears the topmost/bottom-most bounds of the material. Never use precise/tight bounds for the "waste" side of a cutter.

### Blind Holes and Internal Geometry Under-visibility

**Symptom:** Counterbores, internal cavities, or snap-rings fail to appear inside a boolean-cut body, or leave a zero-thickness planar wafer blocking the hole.

**Root cause:** Mismanagement of blind-hole cutters. If a cutter is designed to create a *blind* hole (stopping exactly inside a body), its terminal faces must *not* have an overcut (or it goes too deep). However, the entry face that sits flush with the solid's boundary must have an outward overcut (e.g. 0.01 mm). Furthermore, standard external views (e.g. `iso_ne`) physically cannot see inside a blind hole.

**Fix:**
1. **Cutter Overcuts:** Apply an outward overcut securely on the *entry* bounds. The *terminal* bounds (bottom of the blind hole) must end precisely at the target dimension.
2. **Mandatory Slicing:** Never rely on external previews to validate holes with internal structures (like snap rings or internal counterbores). Run `vibe_cading/tools/section_slicer.py` through the hole axis (`--axis X` or `Y`) and read the report to statically verify the internal Z-steps and widths.

### Overcuts on the non-waste side (a cutter reaching into occupied space)

**Symptom:** A cutter sized correctly for its intended face silently destroys an *unrelated* feature somewhere along its overcut direction. The part still passes the single-solid check, still seats with zero interference, and the damaged feature is usually buried inside the assembly where no external view shows it.

**Root cause:** The *Infinite Cutter Overcuts* convention and the "never use precise bounds for the **waste** side of a cutter" rule apply ONLY to the side of the cutter that opens into **waste or void**. An overcut aimed at an unchecked direction is an unbounded subtraction. "Inboard of the wall is interior void" is true when written and false two rounds later once something is built there.

**Fix:**
1. **Every overcut direction must be bounded by something you have verified**, not by an assumption about what is there. Bound the cutter by the mating feature's own extent (e.g. a cover plate spanning `[PLATE_Y_LO, PLATE_Y_HI]`) rather than by the part envelope.
2. **Name the overcut constant** when it is not obviously in free space, so the next reader sees a decision rather than a literal.
3. **Assert feature WIDTH, not just presence**, in whatever guards the feature the cutter passes near. A presence-only check passes a feature that has been reduced to a sliver.

*(Triggering incident: round 48's plate-edge relief used a 1.0 mm inboard overcut assuming interior void, reducing round 46's 1.850 mm tongue locating rib to a 0.050 mm sliver while staying single-solid and 0.000 mm³ seated interference.)*

### Implicit `extrude()` direction on a recess cutter

**Symptom:** A recess, counterbore, or pocket that should sink *into* a part sits on the wrong side of the entry face and removes almost nothing — the shoulder never forms, the bore stays at shaft diameter for the full wall, and the head gets no clearance. The part still builds, passes `assert result.solid_count == 1`, and looks right in every external view because the missing material is on the *inside*. Where the wrong side is open air the failure is pure under-removal; where it holds material, the same slip over-removes instead.

**Root cause:** `cq.Workplane.extrude(d)` extrudes along the workplane's **+normal** (+Z for `"XY"`) when `d` is positive, and that default is invisible at the call site: `cq.Workplane("XY", origin=(0, 0, z_entry)).circle(r).extrude(depth)` *reads* as "a recess of `depth` at `z_entry`" but spans `[z_entry, z_entry + depth]` — the wrong side whenever the material to remove lies *below* the entry face. An offset origin (e.g. `z_recess = -tolerance.free.axial`) hides it best, though the defect is identical even at `Z = 0` under `cnc`. The same sign trap applies in `build123d`: `bd.Plane.XZ` has normal **`-Y`** (local X = `+X`, local Y = `+Z`), so extruding along `+Y` requires negative `amount` (as in `CableClip`'s horizontal teardrop bores).

**Fix:**
1. **Anchor the sketch/workplane at the far end, or extrude a negative amount.** `cq.Workplane("XY", origin=(0, 0, z_entry - depth)).circle(r).extrude(depth)` puts the solid in `[z_entry - depth, z_entry]`. Confirm *which side of the entry face the solid lands on*.
2. **Cross-check the sibling branch.** Where one method builds the same recess two ways, the recess body must occupy the **same side of the entry face in both**, whatever primitive builds it (`extrude`, `loft`, revolve).
3. **Assert WHERE the recess is, not merely THAT it exists.** A recess on the wrong side still has the right radius and volume — only its position is wrong (*A Check That Cannot Fail Is Not A Check*, [vibe/INSTRUCTIONS.md](../INSTRUCTIONS.md) §4). Probe a location only correct geometry can occupy (e.g. bbox `zmax <= eps` on `.solid`; recess-annulus probe on `.to_cutter()` to avoid coupling to `_THROUGH_OVERCUT`).

*(Triggering incident: `CounterboreHole` in `vibe_cading/mechanical/holes.py` carried this twice independently — in `.solid` and `.to_cutter()` — shifting `ToleranceGauge` by 246.58 mm³; guarded now in `tests/test_cutter_overcut.py`.)*

### Topological Validation (Floating Bodies)

**Symptom:** Thin slivers, floating geometric islands, or unattached pieces appear in the final build, disconnected from the primary solid (often after boolean cuts or non-overlapping unions).

**Fix:**
1. **Programmatic Assertion:** Ensure every monolithic part produces a single contiguous solid after wrapping in `Solid.from_native(...)`: `assert result.solid_count == 1, "Expected single solid, got multiple pieces"` (or `assert len(wp.solids().vals()) == 1` if asserting on a raw CadQuery `Workplane` pre-wrap).
2. **Overlap:** Check that mating parts overlap completely before unions, and cut profiles fully sever material without leaving thin root remnants.

### Validating Internal Intersections and Mating Surfaces

**Symptom:** Unintended hooks, sharp lips, or attached slivers remain after complex boolean cuts; they pass floating-body topology checks because they remain attached, and standard orthographic SVGs (`top` / `front`) obscure them.

**Fix:**
1. **Visual Cross-Sectioning:** When writing or modifying boolean operations that form complex internal mating faces (gear teeth, ramps, spring pawls), generate a section slice via `vibe_cading/tools/section_slicer.py` or export an `iso_ne` preview with obstructing covers/plates temporarily disabled.
2. **Programmatic Intersect Validation:** Compute the boolean `a.intersect(b).volume` between mating `Solid`s. Where clearance is intended, seated intersection volume should be strictly `0.0` (paired with positive removal-path interference per kinematic-evidence rules).

### 2D Array Sequence Validation (Polar Monotonicity)

**Symptom:** Unbounded tangent vectors applied to structural corner fillets in 2D profile generation overshoot available chord distance and whip backwards, creating jagged retrograde "hooks" that form mathematically closed solids and escape extrusion/boolean topology checks.

**Fix:**
1. **Mandatory Monotonicity Check:** Run `vibe_cading/tools/check_polar_monotonicity.py <module.path.ClassName>._method_name` on any function returning a concatenated radial/polar 2D sequence (ramps, gears) to prove the point sequence advances without back-tracking.
2. **Bounded Fillets:** Never feed infinite rays or raw vectors blindly into `_fillet_corner` when the shared segment between adjacent bounds is physically limited. Supply literal adjacent target coordinates and cap tangent scaling (e.g. `< 0.49` length).

---

## Multi-Part Assemblies

When a reference (STL, STEP, drawing) contains **N physically distinct parts** (e.g. two plates and a ring, or a case top and bottom), implement each part as its own class with its own `.solid` property. A wrapper or assembly class may compose them, but individual parts must be independently buildable and exportable via `vibe_cading/tools/export.py` (or presets in `build.toml` / `local/presets.toml`).

Never merge distinct parts into one monolithic `_build()` method. Even if a reference arrives as a single pre-assembled mesh/STL, identify the logical part boundaries in the design brief and implement each part as a separate class.

---

## Parameter Sweeps and Test Fits

When generating gauge blocks, parameter sweeps, or test fits to dial in tolerances:
- **Minimize Material Waste:** Make parts as compact as physically possible. Pack holes tightly, use thin walls, and apply the minimum necessary extrusion depth.
- **Explicit Labeling:** Etch or extrude variant labels (e.g. `"4.60"`) directly onto the part (in CadQuery, via `cq_utils.engraved_labels(...)` / `cq.Workplane.text()`). Group all text into a single unioned string before `.cut()` / `.union()` to avoid stalling OCCT. Expose `labels: bool = True` and register visual contracts with `labels = false` (see [vibe/references/step-and-validation.md](step-and-validation.md)).

---

## Constants & Tolerances

- **Kernel-free nominal constants (`vibe_cading/lego/constants.py`, `vibe_cading/mechanical/screws/constants.py`):** Keep domain constants modules strictly free of CAD kernel imports (`cadquery`, `build123d`, `OCP`) and strictly as fixed **nominal** geometry — do **not** bake printer clearances into them or wrap fit constants in `os.getenv(...)`. Printed fits derive from the active `ToleranceProfile` via `vibe_cading.print_settings.resolve_profile` (calibrated in untracked `local/print_profiles_user.json`). Workspace `.env` loading uses the shared stdlib parser in `vibe_cading/_env.py` (`load_env_file()`); do not introduce third-party dependencies such as `python-dotenv`.
- **Material-Specific Screw Tolerances:** Models mounting generic screws should accept `profile: ProfileSpec = None` (or pinned material where appropriate), resolve a `ToleranceProfile` via `vibe_cading.print_settings.resolve_profile`, and pass `profile=...` to screw/hole `.to_cutter()` methods (call-time `profile` overrides constructor `self._profile` overrides `PRINT_PROFILE` / `"fdm_standard"`). Do not hardcode manual clearance floats or thread legacy `radial_allowance` / `head_recess_depth` parameters through call sites.
