# Reference: Git, PR, Remote-Write & Wrap-Up Policy

Read this reference before any remote write (`git push`, release tags, multi-worktree/multi-repo writes), GitHub issue/PR comment or issue creation, cross-branch code port, force-push, branch deletion, PR open/merge, or session wrap-up sweep.

---

## Commits, Staging & `TODO.md`

- **Git Commits:** Do not commit unless explicitly asked in the **current user prompt** (a commit request in a previous turn does not carry over). Always ask before committing unless the current turn authorizes it.
- **Scoped Staging:** NEVER use `git add .`, `git add -A`, or `git commit -a` unless explicitly instructed. Stage only specific paths modified for the current task (`git add <file>`) so `.env`, `print_profiles_user.json`, binaries, or parallel-stream files are never swept in.
- **`TODO.md` Direct-Push Carve-Out:** Commits touching *only* [TODO.md](../../TODO.md) (backlog/follow-up tracking entries) push directly to `origin/main` and skip the PR cycle. If direct commits to `main` are blocked, commit on a tiny chore branch and fast-forward `main` before pushing. Substantive code/doc changes use the standard branch + PR flow.

---

## Force-Push Policy (Three-Clause, Severity-Ordered)

The first clause that matches decides. Clause 3 is the only clause that proceeds autonomously; prior-turn approvals or general "go ahead" instructions NEVER upgrade clauses 1 or 2.

1. **NEVER force-push the stable base branch (`main`).** Hard restriction — no exception, no override.
2. **NEVER force-push a branch with an ongoing PR where review or discussion is happening.** Rewriting history invalidates inline review comments and diff state; requires explicit current-turn human confirmation. Use additive commits during active review (squash-on-merge cleans final history).
3. **OK to force-push (prefer `--force-with-lease`) a feature branch with NO ongoing PR** — no confirmation needed (e.g. rebasing onto `main` before opening a PR). Always verify with `gh pr list --head <branch>` first.

---

## Branch-Deletion Policy (Three-Clause, Severity-Ordered)

Gated by verified merge state (not by git verb); first matching clause decides.

1. **NEVER delete `main` or a shared long-lived branch.** Hard restriction regardless of merge state.
2. **Confirm-first (explicit current-turn ask) for any *unmerged* branch** — or any branch whose merge state cannot be verified.
3. **Auto-granted (no confirmation) for a feature branch *verified fully merged* into `main`:**
   - A `MERGED` PR (`gh pr view <branch> --json state`) is necessary but **NOT sufficient** (a post-merge local commit could exist).
   - **Mandatory tree-equality check before autonomous delete:** `git merge-tree --write-tree main <branch>` MUST equal `git rev-parse main^{tree}`. If they differ, fall back to clause 2 (confirm-first).
   - Do **NOT** rely on `git branch -d`, `git cherry main <branch>`, or plain `git diff main <branch>` — all three misfire under squash-merge or advancing `main`.
   - Applies to local and remote branches (for remote branches, also confirm no collaborator is still building on it). Once verified, delete with `git branch -D`.

---

## Cross-Branch Porting & Remote-Write Safety

- **Targeted Cross-Branch Code Porting:** Port individual functions/classes/elements at the symbol level. If using `git checkout <sha> -- <path>`, `git restore --source=<sha> <path>`, or `--theirs`, immediately revert unintended portions of the file — NEVER blindly accept a whole file from another branch.
- **Explicit Target on Multi-Target Write Commands:** Whenever a session touches more than one repo, clone, worktree, or submodule, pass explicit target flags on every write command (`gh pr comment <num> --repo <owner>/<name>`, `git -C <path> ...`). Do not rely on cwd inference.
- **As-Shipped Verification After Remote-Writes:** Before declaring any remote write (`git push`, PR/issue comment, opened PR, release tag) *ready for the next gate or consumer*, perform one targeted read against the canonical remote source to confirm the as-shipped state matches intent.

---

## Pull Requests: Opening, Comments, Follow-ups & Autonomous Merge

- **Drafted External Comments & PR Creation — One Step:** When addressing a user-directed task, drafting and posting a GitHub PR/issue comment — or opening a PR for already-authorized work — are single actions with no separate "approve to post/open" pause (the user retains revert authority on GitHub). Still require explicit approval for: opening a new issue, mentioning users not already in the thread, security-sensitive comments, or posting to a destination the user has not pointed at.
- **PR-Review Follow-ups — Address Inline in Same PR:** When a reviewer (fresh-context subagent, automated check, inline GitHub comment, or human) raises a follow-up on an open PR before merge, address it **inline as additive commits on the same PR branch** — do not defer to `TODO.md` or a follow-up PR unless one of these carve-outs applies:
  1. *Architectural / scope-creep follow-up* (implies a fresh design cycle or new public API surface).
  2. *Out-of-scope code* (touches files unrelated to the PR's subject).
  3. *Test-surface or doc-rewrite balloon* (disproportionately dominates the PR diff).
  4. *Explicit human deferral* in the same turn ("park it" / "TODO it").
- **PR Merge After Independent Review & Green CI (Autonomous Squash-Merge):** When an open, non-draft PR satisfies all five conditions below, complete the squash-merge autonomously without pausing for a manual GitHub click:
  1. **Authorized scope:** implements work the human directed or approved (or an in-scope bug/CI fix). **Policy-level changes (autonomy, review gates, licensing) and releases still require explicit human sign-off before merge.**
  2. **Fresh-context review passed:** an independent fresh-context [reviewer](../agents/reviewer.md) has reviewed the final PR diff (including any post-review or CI-fix commits) and issued `APPROVE` or `APPROVE WITH COMMENTS` with zero unresolved Blocking findings.
  3. **Review posted to the PR:** post the independent review summary (verdict, verified checks/tests, non-blocking notes) via `gh pr review <num> --comment --body "..."`.
  4. **All required CI checks green:** confirm every required check for `headRefOid` reports `SUCCESS` (`gh pr checks <num> --watch`), `isDraft == false`, `MERGEABLE`, and zero open human `CHANGES_REQUESTED` reviews or unresolved threads.
  5. **Squash-merge & verify as-shipped:** run `gh pr merge <num> --squash --admin` (using admin bypass *only* to clear single-maintainer `REVIEW_REQUIRED` once conditions 1–4 hold — **never** to bypass failing CI, merge conflicts, or human change requests), verify `state == "MERGED"` via `gh pr view <num> --json state,mergedAt,mergeCommit`, sync local `main` from `origin/main`, and clean up verified-merged branches under Branch-Deletion Policy clause 3.

---

## Session Wrap-Up Hygiene Sweep

At the end of a session or milestone:
1. Delete *this session's own* `tmp/` throwaway scratch routinely (no separate confirmation needed; do not leave it as an open item).
2. **Never auto-delete foreign `tmp/` files** you did not create (this may be a shared worktree with parallel sessions) — surface them to the user instead.
3. Run `find tmp -type f -mtime +30` and, if non-trivial, report count and rough size (`du -sh tmp`) so the user can decide on a bulk purge — never auto-purge aged files.
4. Clean up feature branches verified merged into `main` per Branch-Deletion Policy clause 3.
5. Report a scannable (<30 s) status summary: what shipped, own scratch deleted, foreign/aged `tmp/` surfaced, and any open items.
