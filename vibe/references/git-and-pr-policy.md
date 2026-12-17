# Reference: Git, PR, Remote-Write & Wrap-Up Policy

Read this reference before creating/removing worktrees or performing any remote write (`git push`, release tags, multi-worktree/multi-repo writes), GitHub issue/PR comment or issue creation, cross-branch code port, force-push, branch deletion, PR open/merge, or session wrap-up sweep.

---

## Worktree Policy (In-Repo `.worktrees/<slug>`)

Never assume only one session is running against the checkout.

- **Clean `main` Anchor:** The primary checkout stays on `main` and is never edited directly for feature/fix work or builds — `main` advances only via fast-forward (`git pull --ff-only origin main`) after a merge. Read-only exploration and Q&A may run from the primary checkout without spinning up a worktree.
- **Canonical Path & Creation:** Create one worktree per write task at `.worktrees/<slug>` (exactly one path component after `.worktrees`; no nested worktrees; never symlink `.worktrees`):
  ```bash
  git worktree add .worktrees/<slug> -b <branch>
  ```
  Default `<branch>` to `<slug>` unless a conventional prefix (`feat/`, `fix/`, `chore/`, `docs/`) is used. Parallel independent workers each get their own `.worktrees/<slug>` tree.
- **Write-Target Verification:** Before writing any file inside a worktree, verify that `git -C .worktrees/<slug> rev-parse --show-toplevel` resolves to that exact `.worktrees/<slug>` path. A leftover plain directory under `.worktrees/` silently resolves to the primary checkout.
- **Git Clean & Prune Safety:**
  - NEVER run `git clean` with doubled force (`-ff`, `-f -f`, `--force --force`) or with `clean.requireForce=false` in the primary checkout — it deletes every in-repo worktree under `.worktrees/` including unpushed work. Single `-f` (`git clean -fd`, `-fdx`) skips nested git repositories.
  - NEVER run `git worktree prune` while worktrees are actively being created or moved.
- **Per-Worktree Isolation & Local Config:**
  - Keep `tmp/`, `output/`, `build/`, and `.env` per worktree — never symlink `.env` between worktrees (one accidental edit hits every tree). Because `.env.example` holds no `GH_TOKEN`, **prefer file-copying** the primary checkout's `.env` into a new worktree (`cp`, never printing values) so both `gh` and Python (`PRINT_PROFILE`) work automatically; if you instead source the primary checkout's `.env` by path for `gh`, also set `VIBE_ENV_PATH=<primary>/.env` (or `PRINT_PROFILE`) for Python/CLI runs so builds do not silently fall back to `fdm_standard`.
  - Share non-secret calibrated printer tolerances (`print_profiles_user.json`) across all worktrees on the host via `${XDG_CONFIG_HOME:-~/.config}/vibe-cading/print_profiles_user.json` (or `VIBE_PRINT_PROFILES_USER_PATH`), rather than symlinking into the repo. Note that a worktree-local `print_profiles_user.json` completely shadows (does not merge with) the shared XDG file; `vibe_cading/tools/calibrate.py` automatically targets `VIBE_PRINT_PROFILES_USER_PATH` if set, else the resolved existing file, else the XDG path inside linked worktrees.
  - Ensure `PYTHONPATH` (or container env) resolves imports from the active worktree, never from the primary checkout — otherwise Python silently imports `main`'s code. When using `docker/compose.yaml` (which mounts only `..`, not host `~/.config`, and sets `PYTHONPATH=${VIBE_WORKDIR}` plus `VIBE_PROJECT` / `VIBE_VIEWER_PORT`): mount the primary checkout root with `VIBE_WORKDIR` matching the primary checkout's absolute host path (so every worktree's `.git` gitfile resolves inside the container), override `PYTHONPATH` to the active worktree path, and set `VIBE_PRINT_PROFILES_USER_PATH` to a file on the bind mount if container builds or `calibrate.py` need persistent calibrated profiles. Do not mount a single `.worktrees/<slug>` subdir alone.
  - Worktrees isolate files and git state, not TCP ports: when multiple CAD sessions run concurrently, either use headless previews during parallel edits or set distinct `OCP_PORT` (and `VIBE_VIEWER_PORT`) values for live viewer sessions.
- **Teardown After Merge:** Once a PR is verified `MERGED`, fast-forward `main` in the primary checkout, remove the tree with `git worktree remove .worktrees/<slug>` (without `--force` unless verified clean/pushed), and delete the verified-merged branch per Branch-Deletion Policy clause 3. **Warning:** `git worktree remove` deletes git-ignored files inside the worktree (`.env`, `tmp/`, any local `print_profiles_user.json`) without `--force`, so preserve or move any needed local files first.

---

## Commits, Staging & `TODO.md`

- **Git Commits:** Do not commit unless explicitly asked in the **current user prompt** (a commit request in a previous turn does not carry over). Always ask before committing unless the current turn authorizes it.
- **Scoped Staging:** NEVER use `git add .`, `git add -A`, or `git commit -a` unless explicitly instructed. Stage only specific paths modified for the current task (`git add <file>`) so `.env`, `print_profiles_user.json`, binaries, or parallel-stream files are never swept in.
- **`TODO.md` Direct-Push Carve-Out:** Commits touching *only* [TODO.md](../../TODO.md) (backlog/follow-up tracking entries) push directly to `origin/main` and skip the PR cycle. To keep the primary checkout clean under the Worktree Policy, make the commit in a short-lived worktree (`git worktree add .worktrees/todo-update -b chore/todo-update`), fast-forward `main` (`git -C <primary> merge --ff-only chore/todo-update`), push `origin main`, and remove the worktree and branch. Substantive code/doc changes use the standard branch + PR flow.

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
  5. **Squash-merge & verify as-shipped:** run `gh pr merge <num> --squash --admin` (using admin bypass *only* to clear single-maintainer `REVIEW_REQUIRED` once conditions 1–4 hold — **never** to bypass failing CI, merge conflicts, or human change requests), verify `state == "MERGED"` via `gh pr view <num> --json state,mergedAt,mergeCommit`, sync local `main` from `origin/main` via fast-forward, remove the merged `.worktrees/<slug>` worktree (`git worktree remove .worktrees/<slug>`), and clean up verified-merged branches under Branch-Deletion Policy clause 3.

---

## Session Wrap-Up Hygiene Sweep

At the end of a session or milestone:
1. Delete *this session's own* `tmp/` throwaway scratch routinely (no separate confirmation needed; do not leave it as an open item).
2. **Never auto-delete foreign `tmp/` files** you did not create (this may be a shared checkout with parallel sessions) — surface them to the user instead.
3. Run `find tmp -type f -mtime +30` and, if non-trivial, report count and rough size (`du -sh tmp`) so the user can decide on a bulk purge — never auto-purge aged files.
4. Remove merged `.worktrees/<slug>` worktrees (`git worktree remove .worktrees/<slug>`) and clean up feature branches verified merged into `main` per Branch-Deletion Policy clause 3.
5. Report a scannable (<30 s) status summary: what shipped, own scratch deleted, foreign/aged `tmp/` surfaced, and any open items.
