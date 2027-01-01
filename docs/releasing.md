# Releasing vibe-cading

> **Canonical release process** — maintainer-confirmed 2026-06-15; the versioning
> policy and release-cut workflow below are in force. Packaging shipped in **PR #30**
> (commit `455ade0`): `pyproject.toml` on hatchling + `hatch_build.py` (current version
> tracked in `[project].version` inside [`pyproject.toml`](../pyproject.toml));
> `vibe_cading/__commit__.py` is build-generated (untracked).
> PyPI publication is **gated behind a required-reviewer approval** on the `pypi`
> environment — see Decision 1. Referenced from
> [`CONTRIBUTING.md`](../CONTRIBUTING.md) §12 and [`vibe/INSTRUCTIONS.md`](../vibe/INSTRUCTIONS.md).

vibe-cading is an Apache-2.0 open-source Python CAD library. Once it ships a `pip`-installable
wheel, the version number is a **consumer-facing contract**: external users pin against
it and SemVer signals tell them whether an upgrade can break their code. This document
defines how that number is chosen, when it is bumped, and how a release is cut.

## Two distinct identifiers — do not conflate them

| Identifier | Source of truth | Meaning | Who/what sets it |
|---|---|---|---|
| `vibe_cading.__commit__` | `vibe_cading/__commit__.py` (generated) | 40-char git SHA — strict **build provenance** / reproducibility | `hatch_build.py` at wheel-build time. **Never hand-edited.** |
| `vibe_cading.__version__` | `pyproject.toml` `[project].version` | Package **release number** (SemVer) | Maintainer, per this document. |

`__commit__` answers *"exactly which tree built this wheel?"*; `__version__` answers
*"what compatibility contract does this release promise?"*. They move independently —
every commit changes `__commit__`, but `__version__` changes only on a deliberate bump.

## Versioning scheme — SemVer, 0.x phase

The package follows [Semantic Versioning](https://semver.org/). While the project is
pre-1.0 (`0.y.z`), the public API is explicitly **not yet stable**, so the 0.x convention
applies:

- **Minor (`y`)** — any **breaking** change to the public surface (below).
- **Patch (`z`)** — additive or backward-compatible change (new model class, new
  optional parameter, bug fix, internal refactor with no surface change).

Graduation to **`1.0.0`** is a maintainer decision, made when the public API is
declared stable and the project is willing to honor full SemVer breakage rules.

### What counts as the "public surface"

A change is **breaking** if it alters any of these in a non-backward-compatible way:

- Public constructor signatures and `.solid` / `.to_cutter()` / joint `.male()`
  contracts of exported model classes.
- `vibe_cading/geometry/` (`Solid`, `BBox`, `glb.pack_glb_bytes`, `io`, `svg`),
  `vibe_cading/design/` (`DesignSpec`, `ParamSpec`, `AssetRef`, `AssetResolver`,
  `DesignProtocol`), and base-class / `Protocol` contracts (`vibe_cading/protocols.py`).
- `vibe_cading.print_settings` (`get_profile()`, `resolve_profile()`,
  `load_profile_file()`, `track_profile_reads()`, and `ToleranceProfile`).
- Public names in `vibe_cading/lego/constants.py` and `vibe_cading/mechanical/screws/constants.py`.
- `vibe_cading.tools.*` CLI flags and output formats (including `design_build.py` `manifest.json` v1.0) that consumers script against.
- The top-level `vibe_cading/__init__.py` re-export set.

> The `engine_api.json` wire contract carries its **own** `schema_version`
> ([CONTRIBUTING.md](../CONTRIBUTING.md) "Bumping `schema_version`") — that mechanism is
> unchanged and is independent of the package version. A schema bump is a public-surface
> change and therefore *also* drives a package version bump.

## When to bump — per-PR discipline

Mirrors the existing `schema_version` discipline: the bump rides in the **same PR** as
the change that necessitates it, so it is reviewed as part of the diff and can never
drift out of band.

1. A PR that changes the public surface **must** bump `[project].version` in the same diff.
2. A PR with no public-surface change leaves the version untouched.
3. `[project].version` is the **single source of truth**; `vibe_cading/__init__.py`
   re-exports it as `__version__` (no duplicated literal).
4. Pre-PR review ([contracts-and-architecture](../vibe/lenses/contracts-and-architecture.md)) treats an absent-but-required bump (or a bump in the wrong tier) as a
   blocking review finding.

## Changelog

`CHANGELOG.md` ([Keep a Changelog](https://keepachangelog.com/) format) is **started at the
first post-#30 release** — history is *not* retroactively seeded. From that release on it
carries an `## [Unreleased]` section at the top; every public-surface PR adds its entry
there, and cutting a release renames `Unreleased` to the new version + date.

## Cutting a release

A **GitHub Actions release workflow** (`.github/workflows/release.yml`, added with the
wiring step) automates build + publish; a human only bumps the version and pushes the tag.

**Before merging the release PR, run the reference-doc freshness sweep** (see
*Docs, API Artifact & Licensing* in [`vibe/INSTRUCTIONS.md`](../vibe/INSTRUCTIONS.md) §5): run
`python3 vibe_cading/tools/check_doc_links.py` (the link/path gate, also enforced in CI)
**and** review the reference docs (`docs/lego-technic.md`, `docs/print-tolerances.md`,
`docs/screws.md`, and the `README.md` dimension/path tables) against current code for
value / line-anchor / symbol drift. Fix any drift in the release PR — these docs are
user-facing, so a stale number ships for the whole release cycle otherwise.

1. Confirm `CHANGELOG.md` `Unreleased` is complete for everything since the last tag.
2. Bump `[project].version`; move `Unreleased` → a dated `[x.y.z]` section.
3. Merge that PR to `main`.
4. Tag the merge commit `vX.Y.Z` (annotated tag) and push the tag — this **triggers the
   release workflow**.
5. The workflow runs `pyproject-build`, asserts the embedded `vibe_cading.__commit__`
   matches the tagged commit and `vibe_cading.__version__` matches the tag, then attaches
   the wheel + sdist to a GitHub Release.
6. **PyPI upload** is a final workflow step using **trusted publishing** (OIDC — no stored
   API token), **gated behind a required-reviewer approval** on the `pypi` environment
   (see Decision&nbsp;1). The `publish-pypi` job enters a *waiting* state on every release;
   until a maintainer approves that specific run in the Actions UI the workflow stops at
   the GitHub-Release artifacts. Rejecting the approval ships nothing — no repo variable
   to set or unset.

## Decision log

| # | Decision | Resolution |
|---|---|---|
| 1 | PyPI publish gate | **Confirmed 2026-06-15; gate mechanism revised 2026-06-26.** The publish gate is a **required-reviewer approval on the `pypi` GitHub Environment** ([Settings → Environments → `pypi`](https://github.com/fa-mc/vibe-cading/settings/environments)): every release's `publish-pypi` job waits for a maintainer to approve that specific run in the Actions UI before the irreversible upload. Default-deny, captured **per-release** — no persistent `PYPI_PUBLISH` repo variable arming future tags (the original variable-gate was replaced because setting a variable is not a trigger and leaving it set silently auto-publishes every later tag). Name-squatting (the only *irreversible* name risk) was retired by reserving `vibe-cading` via a since-yanked `0.0.1` placeholder. **First real release `0.1.1` published to PyPI 2026-06-26** via this approval-gated path (`0.1.0` was an internal version waypoint, never released). |
| 2 | Tag-on-`main` vs `release/*` branch | **Confirmed 2026-06-15:** tag `vX.Y.Z` directly on `main`; no `release/*` branches. |
| 3 | Publish mechanism | **Confirmed: GitHub Actions release workflow** (`.github/workflows/release.yml`) using trusted publishing (OIDC) — no hand-managed PyPI token. |
| 4 | `CHANGELOG.md` adoption | **Confirmed: start at the first post-#30 release**, no retroactive seeding. |
| 5 | Canonical wiring | **Done 2026-06-15:** pointer added to `CONTRIBUTING.md` §12 and `vibe/INSTRUCTIONS.md` (Licensing & Open Source). |

## Outstanding setup

Status of the follow-up actions that implement the confirmed policy:

1. ✅ **Done — `.github/workflows/release.yml`** (PRs #35, #36): tag-triggered `pyproject-build` + version/SHA assertions + GitHub Release upload, with a trusted-publishing PyPI step gated behind Decision 1. *(#36 fixed a build-invocation bug where the former root `build.py` — since retired in `0.7.0` — shadowed PyPA `build` under `python -m build`; the workflow still invokes `pyproject-build` with `PYTHONPATH` cleared by convention.)*
2. ✅ **Done — `vibe-cading` PyPI name reserved** (2026-06-15): published a throwaway `0.0.1` via the workflow's reserve path, since yanked. The trusted-publisher config (environment `pypi`) is confirmed working end-to-end — and that environment now carries the required-reviewer approval gate (Decision 1).
3. ✅ **Done — `CHANGELOG.md` started**: created with the Keep a Changelog preamble and an `## [Unreleased]` section carrying the initial-public-release `Added` entries (no retroactive per-PR seeding, per Decision 4). The first real release shipped as `[0.1.1]`.
4. ✅ **Done — `__commit__` provenance fixed via env stamp.** *Root cause was twofold:* (a) the default `pyproject-build` builds the wheel from the unpacked **sdist** in an isolated dir with no `.git`, so `hatch_build.py`'s `git rev-parse HEAD` fell back to `unknown`; (b) the doc's originally-suggested `pyproject-build --wheel` (build in-tree) does **not** work either — `vibe_cading/__commit__.py` is **git-ignored**, so hatchling's in-tree git file-selection **omits it from the wheel entirely**. *Fix:* `hatch_build.py` now falls back to a host-neutral `VIBE_BUILD_SHA` env var when git is unavailable, and `release.yml`'s build step sets `VIBE_BUILD_SHA: ${{ github.sha }}`. The wheel-from-sdist path then stamps the tagged SHA and the step-5 assertion passes. Verified end-to-end locally (build → install → `import vibe_cading; __commit__ == sha`), and since confirmed in CI by the real `0.1.1` release.
