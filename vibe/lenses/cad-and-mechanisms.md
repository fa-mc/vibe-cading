# Lens: CAD Geometry & Mechanisms

**Trigger:** Apply when the diff touches 3D CAD models, cutters, assemblies, or mechanical joints/mechanisms (see [vibe/lenses/README.md](README.md)).

## What to Verify

- **Kinematic & fit evidence:** Retaining mechanisms (latches, snaps, hinges, dovetails, mechanical interlocks) must show **both** ≈ 0 seated interference *and* > 0 interference along the locked/removal path — static collision at rest alone is insufficient. For non-retaining slip, press, or threaded fits, verify clearance or deliberate calibrated `press`-grade interference directly against the resolved `ToleranceProfile` grade.
- **DfAM-FDM & structural craft:** Cross-check against [vibe/skills/dfam-fdm/SKILL.md](../skills/dfam-fdm/SKILL.md) and [vibe/skills/structural-integrity/SKILL.md](../skills/structural-integrity/SKILL.md): bed orientation (`Z = 0`), support-free overhangs/bridges, minimum wall/floor margins, stress concentrations (`r/t`), cantilever strain, fastener margins, and `dfam_check.py` / `structural_check.py` results (with explicit justification for any intentional deviation).
- **OCCT & cutter pitfalls:** Cross-check against [vibe/references/cad-pitfalls.md](../references/cad-pitfalls.md): cutters extending only into waste/void (never silently chewing unrelated features), explicit recess/workplane normal directions, single-solid assertions (`solid_count == 1`) on monolithic parts, and `section_slicer.py` slices where blind cavities or internal features exist.
- **Multi-profile robustness:** When clearances depend on `ToleranceProfile`, verify geometry stays valid (no collapsed walls, slivers, or inverted grades) across representative profiles rather than only one default.
- **On-demand visual probes:** Render PNG/SVG/3D previews ([vibe/references/viewer-and-demos.md](../references/viewer-and-demos.md)) only when geometry is genuinely ambiguous from code and programmatic checks.
