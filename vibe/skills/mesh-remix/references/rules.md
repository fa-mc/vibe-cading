# Mesh Remix rules

Tool-neutral. Input fields (`source_format`, `upstream_license`,
`redistribution_mode`, `allows_derivatives`, `sha256`, `modification_kind`,
`target_profile`, `print_frame`) are defined in
[`../SKILL.md`](../SKILL.md) § Inputs.

Any mesh-CSG engine, local asset resolver, or remix operation signature
(`split_and_stretch`, `cut`, `graft`, `trim`) referenced below is a
**tool-neutral concept or future optional backend feature** — `vibe-cading` does
not currently install or ship a mesh-remix library. Existing STEP/STL analysis
utilities are documented in
[`vibe/references/step-and-validation.md`](../../../references/step-and-validation.md).

Conventions: **millimeters (mm)** only; **build direction** is `+Z`; the **bed
face** sits at `Z = 0` in the part's print frame (matching
[`dfam-fdm`](../../dfam-fdm/references/rules.md)).

## Decision gate

**MR1 — Apply the 4-tier external-geometry gate before modeling.**
Choose the lowest tier that satisfies the functional requirement; never jump to
hand-coding a multi-thousand-line reverse-engineered rebuild of an organic mesh:

1. **Tier 1 — Pure parametric generator** for standards-driven geometry
   (fasteners, nuts, bearings, gears, grid brackets, analytical enclosures).
   Nominal specs are compact, exact, and maintainable.
2. **Tier 2 — Interface-only envelope** for purchased or vendor hardware you
   mate *to* without printing or modifying. Model mounting planes, hole
   patterns, and keep-out volumes only.
3. **Tier 3 — Wrapped external asset with named datums/joints** for organic or
   complex shells reused intact. Pin the source, normalize to `print_frame`, and
   expose logical datum frames/interfaces.
4. **Tier 4 — Hybrid remix** for external shells requiring parametric additions,
   length changes, or calibrated mating cuts.

*Why:* sculpted forms, photogrammetry scans, and injection-molded shells encode
freeform surfaces, draft angles, and cosmetic blends that do not map to compact
analytical sketches. Reverse-engineering dense triangle soups into thousands of
lines of brittle B-rep code yields slow rebuilds, poor editability, and silent
drift. Conversely, wrapping an STL for a standard bracket throws away exact
parameterization and tolerance-profile adaptability.

*Scope boundary:* quick one-off STL tweaks (single throwaway trim, patch, or
plate cut) belong in a slicer or interactive mesh GUI tool rather than a
maintained repository class. Promote a remix to repo code only when it needs
reproducibility, parameterized reuse, calibrated mating cuts, or automated
checks.

## Licensing, redistribution, and integrity

**MR2 — Enforce upstream license, redistribution mode, and `sha256` pinning.**
Every external geometry dependency passes three mandatory gates before any
modeling or publication:

- **Derivatives check:** verify `allows_derivatives` is explicitly `true`. If
  `allows_derivatives` is `false` (e.g., NoDerivatives terms) or `unknown`,
  stop — do not remix or wrap the asset for distribution.
- **No hidden-source copyleft/ShareAlike publication:** when an upstream asset
  carries copyleft or ShareAlike obligations, never publish a derived opaque
  mesh/binary artifact without compliant source/remix recipe, license notice,
  and attribution under compatible terms. Where license compatibility between
  the upstream asset and repository license is uncertain, escalate to the human
  contributor before committing or publishing.
- **Explicit redistribution mode:**
  - `platform_blob`: upstream asset bytes are stored or redistributed alongside
    the project. Permitted **only** when `upstream_license` allows both
    redistribution and derivatives, with full attribution and license notice.
  - `byo_file` (bring-your-own-file): the repository commits **only** the remix
    recipe, metadata manifest, attribution reference, and parametric additions —
    never the upstream asset bytes. Users obtain the upstream file separately
    under its original license and place it in their local asset map. Required
    whenever redistribution is prohibited, restricted, or unverified.
- **Mandatory `sha256` integrity pinning:** record the full 64-character hex
  SHA-256 digest of every external input file in the manifest. Recompute and
  verify the digest before normalization or CSG; fail loudly on any mismatch
  rather than silently building against a modified or corrupted file.

## Coordinate normalization

**MR3 — Normalize to `print_frame` with explicit transform provenance.**
Transform every external asset into the repository print frame before exposing
datums or executing remix operations:

- Units are **millimeters (mm)** only. Because STL carries no unit metadata,
  declare the unit conversion factor explicitly (e.g., `1.0` for mm, `25.4` for
  inch-authored exports) and confirm it against a known physical span.
- Orient the primary bed/mating face at `Z = 0` with build direction `+Z`.
- Persist the full transform provenance — unit scale factor, axis permutation /
  rotation, translation, and the physical cue or reference measurement that
  justified the mapping. Never rely on an undocumented interactive drag.
- Expose named datums and joint frames relative to the normalized origin so
  downstream parametric cutters stay decoupled from arbitrary upstream origin
  offsets.

## Mesh hygiene before booleans

**MR4 — Audit and repair watertightness, manifoldness, and winding before
boolean operations.**
Never pass an uninspected external mesh directly into a boolean CSG kernel. Run
a pre-boolean audit first:

- **Watertightness:** zero open/boundary edges (every shell closed).
- **2-manifoldness:** every edge shared by exactly two triangles; no pinched
  non-manifold edges or bowtie vertices.
- **Consistent outward winding:** every face oriented outward; positive signed
  volume on closed shells (no inverted normals or inside-out sub-shells).
- **Triangle cleanliness:** no zero-area/degenerate triangles, duplicate faces,
  or self-intersections.

If repair is required (hole filling, winding orientation, degenerate-face
removal, stray-shell pruning), log each repair step with before/after counts
(vertices, triangles, components, volume delta). If repair materially changes
volume or silhouette, stop and inspect rather than masking a corrupt upstream
file. Passing open or inverted meshes into booleans silently produces empty
results, inside-out cavities, or corrupted downstream exports (just as B-rep
volume comparison fails against open meshes).

## Remix operations

**MR5 — Prefer composable non-destructive remix operations over raw triangle
editing.**
Treat the pinned upstream file as immutable input. Express modifications as an
ordered, declarative pipeline of composable operations (conceptual vocabulary;
not currently shipped APIs in `vibe-cading`):

- **`split_and_stretch`:** split on a clean plane crossing a uniform section,
  translate one side along the slice normal, and bridge the cross-section.
  *Why:* preserves holes, bosses, and wall thicknesses at the ends, unlike
  non-uniform scaling (which turns round holes into ellipses and breaks fits).
- **`cut`:** subtract a calibrated solid/mesh cutter to create bores, pockets,
  reliefs, or mating recesses.
- **`graft`:** union a parametric feature (boss, tab, bracket, flange) with
  intentional positive overlap into solid material so no coplanar zero-thickness
  interface forms.
- **`trim`:** clip away unwanted geometry with a plane or bounding volume and
  cap the resulting boundary cleanly so the output stays watertight.

*Anti-patterns:*
- Direct hand-editing of individual vertices or triangles (unreviewable diffs,
  lost when upstream changes, non-parametric).
- Non-uniform bounding-box scaling to adjust length or fit (distorts mating
  features and wall thicknesses).

## Calibrated mating interfaces

**MR6 — Derive all mated cuts from `ToleranceProfile` + `CutterProtocol`.**
Never hardcode raw clearance or offset literals inside a remix definition.

- Take every fit allowance from the project's tolerance model (in vibe-cading:
  [`docs/print-tolerances.md`](../../../../docs/print-tolerances.md), fit grades
  `free` / `slip` / `press` with orthogonal `radial` / `axial` / `slot`
  allowances), resolved through `ToleranceProfile` (`resolve_profile(profile)`).
- Produce subtractive mating features through `CutterProtocol`
  (`.to_cutter(profile=...)`) so the same remix adapts across printers and
  materials without modifying the remix pipeline (matching
  [`dfam-fdm` rule F1](../../dfam-fdm/references/rules.md)).
- Extend subtractive cutters past the **waste/void** boundary only — never
  overshoot unchecked into occupied structural regions of the upstream shell.

## Determinism and offline execution

**MR7 — Keep remix execution strictly offline and deterministic.**
Separate asset acquisition (an explicit out-of-band step verified against
`sha256`) from remix execution (a pure local computation):

- **Zero network fetches during build, test, or CI.** Resolve every external
  asset solely from a **local resolved asset map** (concept: logical asset ID
  → local path + pinned `sha256` + license metadata; not currently shipped in
  `vibe-cading`). Missing local `byo_file` assets must fail loudly at build time
  (or emit an explicit `SKIP WITH NOTICE` in contributor-local CI checks that
  mirror reference conformance, never silently passing).
- **Deterministic pipeline:** execute operations in a fixed order with explicit
  tessellation/deflection and tolerance settings. Avoid host-dependent viewer
  defaults, wall-clock timestamps, or unseeded randomness in generated geometry
  or canonical hashes.

## Engine selection

**MR8 — Choose the right geometry engine for the source representation.**
Match the boolean engine to the geometry representation; do not force dense
triangle meshes through a B-rep kernel:

- **Mesh CSG kernel** for high-triangle `STL`/`3MF` assets (scans, sculpted
  shells, densely tessellated exports). Polygonal CSG kernels operate directly
  on triangle topology with predictable runtime and manifold guarantees.
  *(Tool-neutral note: `vibe-cading` does not currently ship a mesh CSG
  dependency; any future integration belongs behind an optional, isolated
  backend boundary.)*
- **B-rep kernel** for `STEP` files and analytical parametric features
  (preserving exact cylinders, planes, NURBS, and compact face topology; in
  `vibe-cading`: pure-OCP `import_step` + `Solid`).
- **One-way Tier 4 hybrid boundary:** construct parametric additions and
  `CutterProtocol` volumes in the B-rep kernel, then tessellate them at
  explicit deflection once at the boundary to combine with a dense `STL`/`3MF`
  in the mesh CSG kernel. Do not convert dense triangle meshes (tens or hundreds
  of thousands of facets) into B-rep faces for B-rep boolean operations — face
  count explosion stalls sewing/booleans and destroys geometric robustness.
