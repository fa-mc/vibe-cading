# Lens: Public Contracts & Architecture

**Trigger:** Apply when the diff touches shared library code, public APIs, protocols, tolerance profiles, exports/`ManufacturingIntent`, CLI tools, MCP, `engine_api.json`, or `pyproject.toml` (see [vibe/lenses/README.md](README.md)).

## What to Verify

- **Geometry & tolerance boundaries:** Public geometry returns `vibe_cading.geometry.Solid` (or `Assembly` / `AssemblyProtocol` for multi-part kits), never raw backend shapes. Anchor `(0, 0, 0)` cleanly, route clearances through `vibe_cading.print_settings.resolve_profile(profile)`, and flag magic-number hacks or duct-tape patches.
- **Shared abstractions & external contributors:** Evaluate protocol, base-class, and utility changes for both internal callers and external OSS contributors — prefer repairing contracts over removing extension seams. Verify internal helpers under `vibe_cading/` and `parts/` are `_`-prefixed so they do not leak into `engine_api.json`.
- **Versioning, API artifact & doc sync:** When public surfaces change, confirm all of the following stay aligned:
  - `vibe_cading/engine_api.json` regenerated (and `SCHEMA_VERSION` bumped if schema shape changed);
  - `[project].version` in `pyproject.toml` bumped at the right `0.x` SemVer tier (patch for additive/backward-compatible, minor for breaking per [docs/releasing.md](../../docs/releasing.md) — treat an absent or wrong-tier bump as blocking);
  - `CHANGELOG.md` `## [Unreleased]` updated;
  - MCP `tool_contract_snapshot.json` updated if MCP tool schemas changed;
  - citing reference docs refreshed when constants, CLIs, or APIs changed.
- **3MF & Manufacturing Intent contract:** When touching export paths or deliverable builders, verify `ManufacturingIntent` v1.0 ([docs/manufacturing-intent.md](../../docs/manufacturing-intent.md), [vibe/commands/export.md](../commands/export.md)) is synthesized and embedded (no silent `intent=None`) and that part- or body-specific slicing, orientation, or tolerance constraints live in metadata rather than prose alone.
