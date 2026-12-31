# Lens: Instruction-Graph Coherence

**Trigger:** Apply when the diff touches `AGENTS.md`, `vibe/`, or `docs/agentic-workflow.md` (see [vibe/lenses/README.md](README.md)).

## What to Verify

- **Cold-start coherence:** Read the changed files as a fresh session with no prior history. Flag contradictions between files, ambiguous handoffs, stale terminology, dead pointers, or accidental drops of existing invariants.
- **Provider-neutrality:** Confirm `AGENTS.md`, `vibe/`, and `docs/agentic-workflow.md` remain free of provider-specific filenames, concrete model names, host glue, or IDE assumptions (end-user MCP client examples in [docs/mcp.md](../../docs/mcp.md) excepted). Capability references must use only generic tiers (`strong` / `mid` / `cheap`).
- **Cold-start conciseness & provenance:** Confirm [vibe/INSTRUCTIONS.md](../INSTRUCTIONS.md) stays lean (≤ 1 line of *why* inline per rule) and that new rules, removals, or structural reshapes log full rationale and superseded history in [vibe/INSTRUCTIONS-lineage.md](../INSTRUCTIONS-lineage.md).
- **Human sign-off on policy changes:** Confirm changes affecting autonomy, review gates, or licensing ([vibe/references/git-and-pr-policy.md](../references/git-and-pr-policy.md)) are explicitly flagged for human sign-off before merge rather than auto-merged.
