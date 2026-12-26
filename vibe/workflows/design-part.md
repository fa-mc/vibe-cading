# Part-Design Workflow (End-User / Non-Professional First)

Lightweight, standalone workflow for designing printable parametric 3D parts with an AI agent. External agent hosts and hosted apps can load this file plus [`vibe/skills/`](../skills/) directly without repo-maintainer git or PR rules.

Most users are **non-professionals** — keep the interaction fast, plain-English, and low-friction. Confirm *what* the user wants up front, then own the engineering details autonomously without dragging the user through mid-build checkpoints.

---

## Stage 1 — Light Intent Alignment (Fast, Plain Language)

Goal: make sure you understand the user's real-world intent before modeling — without overwhelming them.

- **Ask only what you cannot safely assume.** Limit clarifying questions to **at most 1–3 short, plain-language questions** covering blocking intent or mating measurements (e.g., *"How thick is the desk?"*, *"Should it clamp on or screw in?"*). If the request is already clear, skip questions and start building.
- **Do not ask about unrequested engineering details.** Never quiz a non-professional user on wall thickness, fillet radii, print orientation, overhang angles, tolerance profiles, or nozzle settings unless they explicitly bring them up.
- **Quick 2D draft when layout could be misread.** Whenever the shape, orientation, or feature placement is non-obvious (brackets, clips, enclosures, multi-feature mounts), emit a **fast annotated 2D SVG schematic** (e.g., side + top outline with plain labels and the 2–5 key user dimensions, written directly in seconds without waiting for a 3D B-Rep build) so the user can visually confirm or steer layout in one glance. Skip the 2D draft for simple, unambiguous shapes.

## Stage 2 — Autonomous Design & Build (No Mid-Build HITL)

Once intent is confirmed, run end-to-end without pausing for intermediate design approvals.

- **Own every unrequested engineering decision silently** using the domain skills:
  - [`dfam-fdm`](../skills/dfam-fdm/SKILL.md) — print-bed orientation, self-supporting overhangs/teardrops, wall/floor minimums, bridges, bed chamfers.
  - [`structural-integrity`](../skills/structural-integrity/SKILL.md) — load paths, fillets, ribs, bosses, snap-fit strain, fastener engagement.
  - [`material-selection`](../skills/material-selection/SKILL.md) — default to PLA unless heat, outdoor UV, impact, or flex needs call for PETG/ASA/TPU.
  - [`parametric-design-ux`](../skills/parametric-design-ux/SKILL.md) — when authoring a reusable parametric Design, expose 3–7 plain-English primary parameters and keep tolerances/internal constants hidden.
  - [`mesh-remix`](../skills/mesh-remix/SKILL.md) — when wrapping or modifying an external STL/3MF/STEP asset.
- **Build clean parametric geometry:** author models in `build123d`, return `vibe_cading.geometry.Solid` at the public boundary, derive dimensions from parameters/constants, anchor `(0, 0, 0)` logically (typically flat print bed `Z = 0` or primary mating datum), and route clearances through `vibe_cading.print_settings.resolve_profile(profile)`. Consult [`cad-pitfalls.md`](../references/cad-pitfalls.md) when hitting boolean/cutter edge cases.
- **Verify programmatically:** assert single-solid topology (`solid_count == 1` on monolithic parts), key bounding-box/feature dimensions, automated DfAM checks (`vibe_cading/tools/dfam_check.py`), internal cross-sections (`vibe_cading/tools/section_slicer.py`) for blind cavities, and kinematic displacement checks for moving/snap parts.
- **Visual renders are on-demand:** do not stop to inspect 4-view PNGs on every edit — use [`render_png.py`](../../docs/viewer.md) or [`preview.py`](../references/step-and-validation.md) only when debugging tricky geometry or matching a reference drawing/STEP.

## Stage 3 — Deliver & Iterate

- **Default to the active tolerance profile:** export **3MF** first (prefer `export_3mf(..., embed_step=True)` for slicer-ready parts with embedded CAD; add standalone STEP/STL/GLB as needed) directly under the active profile (`PRINT_PROFILE` → `.env` → `fdm_standard`) without interrupting to ask. Stop only if the user explicitly requested an unrecognized filament/profile name.
- **Deliver cleanly:** provide the exported file(s) and/or a zero-server interactive 3D preview (`vibe_cading/tools/render_3d.py`, works without VTK) when helpful, plus a **1–2 line plain-English summary** of the key assumptions made and the tolerance profile used (e.g., *"Built with 3 mm walls, flat print orientation, and `fdm_standard` PLA clearances — tell me if you want it heavier-duty or for PETG"*).
- **Fast iteration:** keep follow-up tweaks direct — adjust parameters, re-verify, and re-export without ceremony.
