# Parametric Design UX verification

Tool-neutral checks to run before publishing, sharing, or releasing a
parametric Design. Pair with
[`dfam-fdm` verification](../../dfam-fdm/references/verification.md) for FDM
printability checks (`C1`–`C6`).

Every check below follows two rules:

- **State the falsifier.** Each check names the concrete result that means the
  Design fails. A check with no achievable failing result is not evidence.
- **Positive control first.** Before trusting a check's "nothing found" or
  "all pass" result, run it on a fixture known to contain the defect and
  confirm it fails. A broken probe and a clean Design look identical otherwise.

## UC1 — Parameter-budget, naming, and sign audit (rules UX1, UX2, UX4, UX6, UX8)

Inspect the public constructor signature(s), class docstring, presets, and
tolerance call sites for the declared `target_audience`:

1. Count primary knobs exposed to `layman` users (`exposed_knobs_budget`,
   default `3–7`). Confirm `profile` and secondary tuning sit in `maker` /
   `engineer` tiers or remain internal.
2. Audit every exposed name, type, and docstring for:
   - positive, intuitive sign semantics (larger number = more of the named
     thing; no negative-to-loosen allowances),
   - double negatives, inverted boolean flags, or ambiguous bare nouns (`size`,
     `val`, `param1`),
   - raw clearance float parameters exposed to `layman` users,
   - hardcoded numeric fit-clearance literals inside model or cutter geometry
     instead of `resolve_profile()` / `profile.<grade>.{radial,axial,slot}`,
   - an explicit `(0, 0, 0)` origin statement in the top-level docstring.
3. Confirm every curated preset declares a recognizable real-world intent,
   uses valid parameter names/values, and cites source specs for standard
   dimensions.
4. When modifying an existing Design, compare parameter names, enum members,
   signs, units, and default behavior against the shipped baseline for URL
   compatibility (UX8).

- **Falsifier:** primary `layman` knob count outside `3–7` without documented
  justification; any double-negative, inverted flag, or ambiguous bare name;
  any raw clearance float exposed to `layman` users; any hardcoded clearance
  literal in geometry/cutters; missing `(0, 0, 0)` docstring declaration; a
  preset lacking valid real-world grounding; or any breaking rename, removal,
  sign flip, or unit change vs. baseline without a major-version alias plan.
- **Positive controls:**
  - A synthetic class with 10 required `layman` parameters, a boolean flag
    `disable_no_chamfer`, and a raw clearance float parameter added directly
    to a bore radius (bypassing `ToleranceProfile`) triggers the budget,
    naming/sign, and tolerance-delegation checks.
  - A candidate schema that renames or deletes a baseline parameter triggers
    the URL-compatibility diff check.

## UC2 — Extreme-corner sweep (rules UX3, UX7)

Build the Design across the legal slider domain — never only at flattering
defaults. Sample `(min, default, max)` for every bounded continuous parameter
and every member of every closed `Literal[...]` enum, plus all curated presets.
If the full Cartesian cube exceeds practical build budget, sweep all pairwise
min/max extremes, every coupled-constraint boundary (exact minimum legal wall,
maximum legal count × pitch, maximum legal fillet), and all presets — record
the exact sampling plan and worst-case margins observed. Skip combinations that
violate documented coupled constraints *only after* UC3 confirms those exact
combinations raise `ValueError`.

For every sampled legal configuration, assert:
- `solid.is_empty` is `False`,
- `solid.solid_count == 1` for monolithic parts (or the explicitly declared
  expected solid count for multi-part kits; CLI check:
  `python3 vibe_cading/tools/check_topology.py <target> --params key=value ...`,
  using `--ignore N` only when `N` extra bodies are explicitly declared),
- `solid.bounding_box()` returns a [`BBox`](../../../../vibe_cading/geometry/bbox.py)
  with all six bounds finite (`math.isfinite`) and strictly positive spans
  (`xlen > 0`, `ylen > 0`, `zlen > 0`), and `solid.volume` is finite and `> 0`,
- default print-frame orientation seats `bbox.zmin` at `Z = 0` (within
  floating-point tolerance) unless another datum is documented,
- B-rep shell validity / watertightness passes (closed `TopoDS_Solid` with valid
  OCCT shell check via `OCP.BRepCheck.BRepCheck_Analyzer` / closed-shell
  verification, or watertight manifold check for mesh models),
- solid-count topology and DfAM checks pass via
  [`vibe_cading/tools/dfam_check.py`](../../../../vibe_cading/tools/dfam_check.py)
  (`topology`, `c1`, `c2`, `c3`, `c3b`, `c4`, `c5`) with zero unrecorded
  violations at the sampled corners (worst-case station ranked per
  [`vibe/INSTRUCTIONS.md`](../../../INSTRUCTIONS.md) §4).

- **Falsifier:** any legal corner or preset raises an unhandled kernel/OCCT
  exception, returns an empty shape, yields `solid_count != 1` (without a
  declared multi-part count), yields a non-finite or zero-span `BBox`, yields
  non-positive or non-finite `volume`, places the default bed face off `Z = 0`
  without documented datum, fails shell validity / watertightness, or triggers
  an unrecorded `dfam_check.py` failure.
- **Positive controls:**
  - Two separated boxes on `Z = 0` wrapped via `Solid.compound()` fail
    `solid_count == 1`, `check_topology.py`, and `dfam_check.py` (`topology`);
    elevating the second box above the bed (`Z > 0`) additionally fails
    `dfam_check.py` (`c5`, floating islands).
  - A degenerate corner where an inner cutout equals outer width fails with
    empty/multi-solid output or triggers `dfam_check.py` minimum-wall (`c3`).
  - A solid shifted off `Z = 0` triggers the default print-frame bed check.

## UC3 — Invalid-input negative tests (rules UX3, UX5)

Exercise a dedicated negative-input matrix covering every validation path:
- below-`min` and above-`max` values for every bounded numeric parameter,
- non-finite values (`float("nan")`, `float("inf")`, `float("-inf")`) and
  wrong types (including `bool` passed to numeric parameters),
- unknown strings / out-of-set values for every closed enum (`Literal[...]`),
- at least one violating input for every coupled constraint (e.g., cavity
  breaching minimum wall, fillet exceeding edge room, pattern overflowing host
  span).

For every case, assert:
1. construction raises `ValueError` (never silently clamps, never succeeds with
   degenerate geometry, and never leaks a raw kernel/OCCT exception), and
2. the exception message names the offending parameter(s), the rejected value,
   and the violated bound or coupled constraint (an actionable recovery hint).

- **Falsifier:** any invalid input succeeds without raising, raises a
  non-`ValueError` kernel failure, or raises a generic `ValueError` lacking the
  parameter name and violated bound/constraint.
- **Positive controls:**
  - A stub constructor that silently clamps an out-of-range value back into
    `[min, max]` fails the `ValueError`-raised assertion.
  - A stub constructor that raises `ValueError("invalid")` fails the
    actionable-message assertion.

## UC4 — Schema / `engine_api` completeness and unit-annotation check (rules UX2, UX4, UX6, UX8)

Validate the machine-readable parameter schema that powers UIs, catalogs, and
URL serializers against the live AST extractor and validator:
- [`vibe_cading/tools/engine_api/extractor.py`](../../../../vibe_cading/tools/engine_api/extractor.py)
  (`SCHEMA_VERSION = "1.2"`, `Param`, `Constructor`, `ClassRecord`,
  `_MM_BARE_NAMES`, `_MM_SUFFIXES`, `_units_for_param`, `_VALUE_DOC`,
  `capabilities`, `result_accessor`)
- [`vibe_cading/tools/gen_engine_api.py`](../../../../vibe_cading/tools/gen_engine_api.py)
  (`--out <path>`, `--check`)
- [`vibe_cading/tools/validate_engine_api.py`](../../../../vibe_cading/tools/validate_engine_api.py)
  (`--path <path>`, `_VALID_UNIT_STRINGS = {"mm", "deg"}`)
- [`vibe_cading/protocols.py`](../../../../vibe_cading/protocols.py)

Steps:
1. Run `python3 vibe_cading/tools/gen_engine_api.py --out tmp/engine_api.json`
   (or `--check` against the committed artifact) and
   `python3 vibe_cading/tools/validate_engine_api.py --path tmp/engine_api.json`.
   Remove `tmp/engine_api.json` during wrap-up.
2. Locate the target class record(s) and verify:
   - the class is discovered (top-level, non-private, non-abstract, with at least one constructor) with a
     non-null `doc` declaring `(0, 0, 0)` origin semantics,
   - `capabilities` and `result_accessor` match its contract in
     [`protocols.py`](../../../../vibe_cading/protocols.py) (`"solid"` present
     → `".solid"`; else `"cutter"` → `".to_cutter()"`; else `"male"` →
     `".male()"`; never `null` for a geometry generator),
   - every parameter has an explicit type annotation (never `"Any"`) and
     carries `default` iff `required` is `false`,
   - every length parameter resolves `units == "mm"` (named in `_MM_BARE_NAMES`
     or ending in `_MM_SUFFIXES`) and every angle parameter resolves
     `units == "deg"` (named `angle` or ending in `_angle`); parameters with
     `units == null` are intentionally counts, ratios, enums, booleans, or
     `profile: ProfileSpec` and are documented as such,
   - every closed-set enum parameter uses `Literal[...]` (so `allowed_values`
     is non-null) and has a co-located `_VALUE_DOC` dict whose keys match
     `allowed_values` 1-to-1 (checked via `extract_classes` / `engine_api.json`
     inspection; `validate_engine_api.py` checks subset only, not equality),
   - when evolving an existing class, diff the record against the baseline
     schema to confirm additive-only UX8 evolution (no dropped/renamed params,
     no changed `units`, `type`, or removed `allowed_values`).

- **Falsifier:** `gen_engine_api.py --check` reports drift;
  `validate_engine_api.py` exits non-zero; the target class is missing, lacks a
  `doc`, or has mismatched `capabilities` / `result_accessor`; any parameter
  has `type == "Any"`; any length or angle parameter emits `units == null`;
  any `Literal[...]` parameter lacks matching `_VALUE_DOC` glosses; or an
  evolved class breaks baseline parameter compatibility.
- **Positive controls:**
  - A synthetic fixture class with an unannotated parameter (`type: "Any"`), a
    length named `flange_len` (missing `_length` suffix → `units: null`), and a
    `Literal["a", "b"]` parameter missing `"b"` in `_VALUE_DOC` triggers each
    corresponding check when run through `gen_engine_api.py` /
    `extract_classes`.
  - A payload whose `units` field contains an unrecognized string (e.g.,
    `"mmm"`) causes `validate_engine_api.py` to exit non-zero.

## Reporting

For each check (`UC1`–`UC4`), report:
- inputs used (`target_audience`, `exposed_knobs_budget`, `backend`,
  `profile_policy`, corner-sweep sampling plan, and baseline schema version if
  diffed),
- positive-control result (confirming each check fired on its defective
  fixture),
- result on the target Design (including worst-case corner margins and
  `engine_api` output summary),
- disposition of every finding (fixed by rule `UXn` / accepted deviation with
  reason and predicted worst-case cost).
