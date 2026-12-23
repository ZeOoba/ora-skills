---
name: merge-ready
description: "Use to check or carry out a PR merge: is this mergeable, merge or land PR N, several PRs, post-merge cleanup. Fixed gate order from live git/gh state, a known-CI-failure allowlist, merge only on Gabriel's in-turn yes, then verification. Review: adversarial-merge-gate; committing: isolated-commit."
license: ORA Internal
---

# Merge-ready (readiness check, merge, post-merge verify, cleanup)

## BODY TRIGGERS

Full trigger and routing text moved from the frontmatter description to keep the skill listing within its size budget:

Use when Gabriel asks whether a PR is ready to merge, to merge, land or squash-merge one or several PRs, or to clean up after a merge ("merge PR 123", "land this PR", "is this mergeable", "land these PRs", "clean up the worktree after merge"). Same gate order every time from real git/gh state, a checked-in allowlist of known external CI failures, merge only on Gabriel's in-turn yes, then post-merge verification. NOT the review itself (adversarial-merge-gate), NOT syncing a stale branch (branch-catchup), NOT committing or opening the PR (isolated-commit).

Code surface only. Report from `gh`/`git` output, never from remembered or assumed state.

## Hard rules
- **Merge only on Gabriel's in-turn yes**, per PR. "Check" or "is it ready" is a readiness report, not a merge request.
- **`website-canonical` / oxfordra.net:** merging to `main` auto-deploys the live site. Treat the merge as a production deploy (CLAUDE.md invariant 2): explicit per-deploy confirmation, then verify the served asset.
- **Exit codes are evidence only when unpiped.** Run gates as `cmd > "<scratchpad>/out.txt" 2>&1; echo "EXIT: $?"`, then grep the file. Never cite a result from `| tail`/`| grep`/`| head` (memory `rules.md` section 26). Prefer a tool's last-line `RESULT_JSON` when it prints one.
- **Report a push or merge as done only after verifying it** (`git log origin/<branch> -1`, `gh pr view --json state,mergedAt`). A hook or gate that blocked it is reported as blocked.
- Never guess Notion page ids or other external ids; look them up.

## Gate order
Stop at the first hard failure and report it; do not skip ahead.

1. **State.** `gh pr view <n> --json state,isDraft,mergeable,mergeStateStatus,baseRefName,headRefName,headRefOid,statusCheckRollup,commits`. Not OPEN, draft, or CONFLICTING: stop.
2. **Stack / base.** If the base is another feature branch (stacked chain), the parent must merge first; after it lands, retarget or rebase before this one. Never merge a child into a dead parent branch.
   A `capture/runtime-cache-*` PR (title says DO NOT MERGE AS-IS) is never a merge candidate. List it as such and move on. `tools/sweep_capture_prs.py` closes it once its content lands on main.
3. **Overlap.**
   - **Open PRs.** `gh pr list --state open --json number,title,headRefName,files` and compare file sets. Flag any open PR touching the same files.
   - **Live claims.** Run `python C:/Users/Owner/ora-skills/tools/pr_claim_check.py --pr <n> --repo-dir <local checkout of the PR's repo>` unpiped and read its last-line `RESULT_JSON`. It joins live `claim_work.py` claims (same TTL as the broadcast) to the PR's files across every worktree of that checkout.
     - `OWNER`: another session claimed a path inside the worktree on this PR's head branch, so the PR is that session's. Do not merge it from here. Name the session and its `host_session_id` (a `local_…` id usable with SendMessage), and stop.
     - `OVERLAP`: another session is editing the same files elsewhere. Report it and resolve the order before merging.
     - `UNSCOPED`: a live claim with no declared paths, from any working folder. It cannot be proven disjoint, so check that session's work before merging.
     - Exit 2 means at least one hit. Exit 1 (`UNKNOWN`) means not cleared.
     - Your own session's claims are excluded automatically (`CLAUDE_CODE_SESSION_ID`).
     - A detached worktree at the PR's head SHA counts as the head worktree. Rename sources count as PR files.
   - **Sessions.** Cross-check `list_sessions` for a session whose PR already covers the change.
4. **Freshness.** `git rev-list --left-right --count origin/<base>...origin/<head>`. Behind and conflicting: hand off to `branch-catchup`. Do not resolve conflicts inline in a shared checkout.
5. **Checks.** Classify every non-green check:
   - REAL: reproduce locally, report; do not merge.
   - KNOWN-EXTERNAL: not caused by the diff. Record a recurring one, with evidence, in `known-external-failures.json`; `scripts/land_gate.py` applies that list on the single-PR path. Lighthouse CI has been red from a GitHub billing block (reported 2026-07 to 2026-10; **re-verify it is still the billing error in the job annotation before waiving**). Mention it in one line; do not try to fix it.
   - FLAKY: rerun at most twice, then treat as REAL.
   A bot status check is never a review verdict.
6. **Review.** Blast-radius paths (`hooks/**`, `settings.json`, `CLAUDE.md`, governance config, scheduled-task registries, CSP/headers, financial-constant or governor files), financial or security-gate code, or a commit message asserting verification: require a recorded `adversarial-merge-gate` pass on the current `headRefOid`. A pass on an older SHA does not count. Where the repo enforces a `Refute-Reviewed` commit trailer (oxford-command-center financial source), check every commit carries it; merge commits without the trailer fail the check, so propose a single squashed replacement PR rather than rewriting history in place.
   Any review pass you dispatch here, including a lighter one-agent check on a PR outside that list, pins `model: "opus"` (Opus 5.6): reviewer ≥ implementer, and never below Opus 5.6 for financial, governor, confidential or security-gate content, or for a private-data screen before a public-repo merge. Never `sonnet`/`haiku` for a review or REFUTE pass. The read-only cost downshift covers search and lookup only.
7. **Local verify.** Run the repo's own gate in an isolated worktree at the PR head (unpiped, per the rule above). Gates contend for the same resources: run one at a time, not concurrently with other sessions' gates.
8. **Prerequisites for the post-merge check.** Before asking for the go-ahead, list what the live check needs (preview-domain reCAPTCHA registration, env vars, deploy locks, Netlify permissions, logins) and say which need Gabriel. Clear the blockers that are his before merge, not after.

## Readiness report (end of the check, always)
One table per PR: gate, result, evidence (command or `gh` field). Then one line: READY / NOT READY and, if not, the single next action. Ask for the merge go-ahead as a recommended-first multiple-choice question.

## Merge
Only after the yes: `gh pr merge <n> --squash` (or the repo's convention; check `gh repo view --json squashMergeAllowed,mergeCommitAllowed`). Never enable auto-merge unless asked. Verify with `gh pr view <n> --json state,mergedAt,mergeCommit`.

## Single-PR land path (absorbed from `land`, 2026-12-14)
When Gabriel explicitly says "land this PR", "squash-merge it" or "push and open a PR then merge" for ONE named PR, that request is the in-turn yes for that PR only, never for the next one. The script covers gates 1, 5 and 6; gate 3 (overlap and live claims) still runs first, since `land` never had it.
```
gh pr view $PR -R $REPO --json state,mergeable,reviewDecision,files > pr.json
gh pr checks $PR -R $REPO --json name,bucket,state,link > checks.json
python <skill-dir>/scripts/land_gate.py --repo $REPO --pr-json pr.json --checks-json checks.json
```
- Exit 0 = GO, 1 = STOP, 2 = WAIT (checks pending: wait for the new head, never merge on the old one). `mergeable: UNKNOWN` stops once; re-query after a few seconds before reporting.
- Only checks listed for that repo in `known-external-failures.json` (this skill's folder) are informational; any other red check stops. Read the annotation first (`gh api repos/$REPO/check-runs/<job-id>/annotations`): a zero-step red job is a billing block, not code. An allowlist entry needs evidence of a non-code cause and a dated `cause`; remove it when fixed.
- `adversarial_review_required` (blast-radius path): gate 6 applies. `confirm_required` (deploy-on-merge repo, e.g. `ZeOoba/Website` = oxfordra.net, Invariant 2): name the repo, PR and what ships, and wait for a separate per-deploy yes even after "land this PR".
- Merge: `gh pr merge <number> -R <owner/repo> --squash --delete-branch`, the only mutating command on this path. Type the PR number and repo out, not `$PR`/`$REPO`, and run it as a command of its own: on `ZeOoba/Website` the autonomy gate wants the single-use `allow-website-deploy` approval and accepts it only for one merge that names its PR. A branch-protection rejection is a routing signal: report it, never `--admin` or retry. Never enable auto-merge.
- Confirm `state: MERGED` with a non-null `mergeCommit.oid`; anything else is reported as not landed. Then in the matching checkout (`git remote -v`; never guess): `git fetch origin`. On the default branch with a clean tree, `git pull --ff-only`. With a dirty tree, never stash, reset or checkout: show `git status --short` and `git diff --stat origin/<default>...HEAD`, and ask whether to pull, work in a worktree or leave it. On another branch, report it; the fetch already updated `origin/<default>`, which is enough to verify.
- Report landed only if `git merge-base --is-ancestor <oid> origin/<default>` holds: PR, merge oid, `origin/<default>` SHA, checkout state, informational checks that were red. Deploy-on-merge repos then get the `/ship` post-verify; a merge is not a live deploy.
- Dry run: stop after the script; `tests/` holds the 2026-10-28 rehearsal transcript.

## Post-merge verification (yours, not Gabriel's)
Run the documented live check yourself: hit the preview/production URL, submit the test form, run the probe, fetch the served asset and compare it to the built one. Do not hand manual testing back to Gabriel. If a blocker only he can clear remains, say exactly which and what you verified without it. State evidence; do not write "verified" for a step you did not run.

## Cleanup
Remove the PR's worktree and local branch only after the merge is confirmed and the worktree is clean (`git status --short` empty, nothing unpushed). Per CLAUDE.md invariant 6 nothing is deleted outright: unmerged or dirty worktrees are left in place and listed. For a stacked chain, repeat from gate 2 for the next PR.

## Batch (two or more PRs)
Order by dependency (parents first), run gates 1-6 for all up front, then one consolidated report, then merge one at a time with a re-check of gate 1 and 4 between merges. Final table: merged / blocked (reason) / needs Gabriel.

## Changelog

- 2026-12-22: Land path types the PR number and repo out. With variables, a website merge is refused even when approved (ora-claude-config #576).
- 2026-12-14: Absorbed the `land` skill (Automation Audit R37-4) as the single-PR land path, with its `scripts/land_gate.py`, `known-external-failures.json` and tests. One description replaces the two and their mutual tie-break. Behavior change: the single-PR path now also runs gate 3 (overlap and live claims). The batch path's KNOWN-EXTERNAL rule is unchanged; the allowlist file only records recurring cases. `land` archived to `_archive/land_retired-2026-12-14`.
