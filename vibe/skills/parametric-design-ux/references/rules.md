# Parametric Design UX rules

Tool-neutral. Inputs (`target_audience`, `exposed_knobs_budget`, `backend`,
`coupled_constraints`, `presets`, `profile_policy`) are defined in
[`../SKILL.md`](../SKILL.md) § Inputs. Process-parameter symbols (`n`, `e`, `h`,
`θ_max`, `L_bridge`) come from [`dfam-fdm`](../../dfam-fdm/SKILL.md) § Inputs;
fit clearances come strictly from the project's tolerance model
([`docs/print-tolerances.md`](../../../../docs/print-tolerances.md)).

## Tiering and naming

**UX1 — Respect the layman knob budget (3–7 primary knobs).** Expose 3 to 7
high-impact, outcome-oriented primary knobs for `layman` audiences. Move
secondary tuning knobs (cosmetic chamfers, rib counts, solver controls,
`profile`) into a collapsible `maker` or `engineer` tier, and keep derived
geometry helpers private. Too few knobs (< 3) forces a separate generator for
routine variants unless the part is genuinely single-purpose; too many (> 7)
overwhelms non-specialists and explodes the slider-cube test surface. If a
domain truly requires more than 7 primary knobs, split the part into focused
Designs or collapse correlated dimensions into curated presets (UX4), and record
any justified exception in the output report.

**UX2 — Positive, intuitive signs and unambiguous names.** Parameter semantics
must match physical intuition: increasing a value produces *more* of what its
name describes (a larger `wall_thickness` thickens walls; a positive
`clearance` widens fit rather than shrinking it; a positive `taper_angle`
matches the direction stated in the docstring). Forbid:
- double negatives (`disable_no_chamfer`, `exclude_cut=False`),
- inverted boolean flags (`no_holes=False` instead of `include_holes=True`),
- negative-to-loosen or sign-flipped offsets forcing mental arithmetic,
- vague bare nouns (`size`, `val`, `param1`, `factor`) where a physical name
  (`outer_width`, `bore_diameter`, `slot_count`) exists.

Use consistent `snake_case` names aligned with unit-inference suffixes (for
example, in vibe-cading: `_length`, `_width`, `_height`, `_depth`, `_diameter`,
`_radius`, `_thickness`, `_pitch`, `_offset`, `_overlap`, `_lift` for `mm`, and
`angle` or `*_angle` for `deg` — see
[`extractor.py`](../../../../vibe_cading/tools/engine_api/extractor.py)).

## Bounds, invariants, and ergonomics

**UX3 — Explicit bounds and coupled geometric invariants across the full slider
cube.** Every exposed parameter declares an explicit numeric domain (`min`,
`max`, `step`) or closed `enum` (`Literal[...]`). Isolated per-parameter bounds
are insufficient because combinations of legal extremes still fail (e.g., thin
wall + large bore + oversized fillet). Express and enforce every coupled
invariant across the full domain:
- **Enclosure & wall survival:** cavity extents plus required walls fit inside
  outer bounds (`inner_width + 2 * min_wall <= outer_width`), respecting DfAM
  minimums (`2e` wall, `3e` pin/post, `4h` floor, `3n` printed hole from
  [`dfam-fdm`](../../dfam-fdm/references/rules.md)).
- **Ligament & edge margins:** holes, slots, and fasteners keep non-zero web
  thickness to outer edges and neighboring voids.
- **Fillet / chamfer room:** radii and chamfers remain strictly smaller than the
  limiting adjacent span or wall so OCCT/kernel blends never invert or vanish.
- **Pattern fit:** `count * pitch` plus end margins fits cleanly within the host
  span without clipping or producing detached islands.

Prefer re-parameterizing dependent dimensions (e.g., expose `inner_width` +
`wall_thickness` and derive `outer_width`) to make invalid combinations
unrepresentable; enforce remaining couplings directly via UX5.

**UX4 — Plain-English labels, explicit units, and curated real-world presets.**
Every exposed knob carries:
- a plain-English label and concise description stating the physical effect (no
  unexplained CAD jargon such as "boolean draft" or "B-rep offset"),
- an explicit unit (`mm`, `deg`, `count`, or documented dimensionless ratio),
- a plain-English gloss for every member of a closed enum (in vibe-cading: a
  module-level `_VALUE_DOC` dict literal keyed by `"<Class>.<param>"` paired
  with `Literal[...]`, extracted into `value_doc` by
  [`extractor.py`](../../../../vibe_cading/tools/engine_api/extractor.py)).

Anchor every Design with curated `presets` named after recognizable real-world
items or tasks so `layman` users start from a known-good configuration and
adjust only one or two knobs. Never invent fake reference dimensions for
real-world standards; cite the domain spec or measure from source data. Keep
the top-level class docstring explicit about what `(0, 0, 0)` represents.

## Validation and tolerance delegation

**UX5 — Fail-fast `ValueError` with actionable messages (never silently
clamp).** Validate every parameter at construction time *before* executing
expensive CAD operations: type correctness (reject `bool` where `int`/`float` is
expected), finiteness (reject `NaN`, `+inf`, `-inf`), scalar bounds, enum
membership, and every coupled invariant (UX3). On violation, raise `ValueError`
naming:
1. the offending parameter (or coupled pair),
2. the received value,
3. the legal bound or coupled constraint expression, and
4. a concrete fix (how to adjust the value to satisfy the rule).

Never silently clamp, truncate, wrap, or substitute a default for invalid user
input without explicit notice — silent clamping lies to callers, corrupts
shareable URLs, and hides bugs behind plausible-looking output. If a physical
process legitimately quantizes a value (such as snapping a step height to layer
height `h`), document the rule explicitly and either reject off-grid values or
surface the effective quantized value rather than mutating inputs silently.

**UX6 — Delegate printer fit strictly to `ToleranceProfile` (never raw
clearance floats for laymen).** Never expose raw radial, axial, or slot
clearance floats to `layman` users, and never hardcode numeric clearance
literals inside model or cutter geometry. Accept `profile: ProfileSpec = None`
(`ToleranceProfile | str | None`) in the `maker`/`engineer` tier and resolve
tolerances through the project's tolerance lookup (in vibe-cading:
`vibe_cading.print_settings.resolve_profile(profile)`, with grades
`free` / `slip` / `press` and allowances `radial` / `axial` / `slot` defined in
[`docs/print-tolerances.md`](../../../../docs/print-tolerances.md)). When a
Design lets non-specialists choose tightness, expose a qualitative fit-grade
enum (backed by plain-English glosses) mapped to those grades — never raw
millimeter offsets. Leave active printer defaults to the environment or
configured preset (`PRINT_PROFILE`) so laymen never guess nozzle-shrink math.

## Geometry contract and URL evolution

**UX7 — Safe print-frame default orientation and single-solid / watertight
contract.** Default output sits in a safe, printable orientation in the print
frame: build direction `+Z`, primary flat bed face at `Z = 0`, support-free per
[`dfam-fdm`](../../dfam-fdm/references/rules.md) (`O1`–`O3`, `B1`–`B3`) unless
an explicit multi-part split or documented deviation applies. Public geometry
uses backend-neutral contracts from
[`vibe_cading/protocols.py`](../../../../vibe_cading/protocols.py):
- positive parts expose read-only `.solid -> Solid` (`PartProtocol`),
- subtractive cutters expose `.to_cutter(profile: ProfileSpec = None) -> Solid`
  (`CutterProtocol`),
- joints expose `.male(overlap: float = 1.0) -> Solid` and
  `.to_cutter(profile: ProfileSpec = None) -> Solid` (`JointProtocol`) — never
  `.female()`.

Across every legal parameter combination, a monolithic part must produce a
closed, watertight solid with `solid_count == 1`, finite positive `volume`, and
finite `BBox` bounds (multi-part kits declare their exact expected solid count
or split each piece into its own class).

**UX8 — Stable parameter names and additive evolution for shareable URLs.**
Treat every public parameter name, enum member string, unit, sign convention,
and default semantic as a persisted wire contract (shareable parameterized URLs,
saved presets, CLI `--params`, JSON configs). Never rename, delete, repurpose,
invert the sign of, or change the unit of a shipped parameter without a
major-version break and an explicit migration/alias plan. Evolve Designs
additively:
- new parameters must be optional with defaults that preserve exact prior
  geometry and topology for existing URLs and callers,
- new enum members may be appended without altering existing members' meanings,
- deprecated parameters keep functioning with an explicit deprecation notice
  until a scheduled major release removes them.
