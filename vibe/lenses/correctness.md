# Lens: Correctness & Empirical Evidence

**Trigger:** Always — apply to every reviewed diff under [vibe/lenses/README.md](README.md).

## What to Verify

- **Code paths & edge cases:** Trace changed execution paths, boundary values, error handling, and default/optional arguments directly against live call sites. Look for silent fallbacks, off-by-one/unit bugs, and regressions in existing callers.
- **Falsifiable tests:** Verify every new or modified test can actually **fail** for the defect it claims to guard against. Flag vacuous assertions, tautological mocks, or checks that pass regardless of broken geometry/logic.
- **Positive controls for absence claims:** Before accepting any *"zero interference"*, *"nothing found"*, or *"no leak"* claim, verify a positive control exists (e.g., an intentionally interfering pose or leaky input that trips the same check).
- **Data-driven sampling:** When behavior varies across a continuum (angles, stations, parameter ranges, profiles), check that verification sweeps the continuum and ranks worst cases rather than cherry-picking a single flattering slice or default parameter set.
- **Grounded claims:** Cross-check material measurements, constants, doc snippets, and stated command results against live files and fresh probes; flag any discrepancy or unverified claim.
