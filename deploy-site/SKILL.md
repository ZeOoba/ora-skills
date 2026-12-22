---
name: deploy-site
description: Use when making changes to the oxfordra.net website or deploying updates — build, draft/preview deploy, or production deploy of the site to Netlify.
user-invocable: true
allowed-tools: Read Glob Grep Edit Write Bash WebFetch mcp__Claude_Browser__preview_start mcp__Claude_Browser__computer mcp__fcb92c38-3abc-4280-8574-ebaffc3ac03c__netlify-deploy-services-reader
---

# Deploy Site (v1.0.1)

## Instructions

Deploy the Oxford RA website (oxfordra.net) from its canonical git repo.
Hard Invariant 2 applies: never build/edit/deploy without explicit per-deploy
permission from Gabriel, given live and naming exactly what will change.

**Merging a PR to `main` IS the production deploy.** Netlify builds and
publishes oxfordra.net from every push to `main`, with no further step. Get
Gabriel's per-deploy confirmation BEFORE the merge, never after. The release
chain (gates, permission, merge, verification, rollback) is owned by `/ship`
(`~/.claude/commands/ship.md`, oxfordra.net target); if this file and `/ship`
differ, follow `/ship`, with one exception. **On how production is deployed,
this file wins:** the route is Gabriel merging the PR (step 7). The `/ship`
target line "deploy Netlify MCP → `npx netlify-cli` fallback" is not the
production route: never start a production deploy with the Netlify MCP, which
is for checking deploys only.

**Canonical source is the git repo; what ships is its built `dist/`.** The
source is `C:\Users\Owner\website-canonical` (git `ZeOoba/Website`,
`= OXFORDRA_REPO`). `netlify.toml` `[build]` runs `npm run build` and then the
confidential leak-gate test, and publishes only `dist/`, an allowlisted copy.
**Never deploy the repo root** (`--dir .` or `--dir <repo>`): that publishes
the internal tooling. Never pass `--no-build` either: it skips the build and
the leak gate.
There is no "oxford-site" staging copy to sync from; any
folder named `oxford-site` you find elsewhere (including
`Claude_Workspace/.../oxford-site/build-and-deploy.js`) is a pre-redesign
relic — it fetches the LIVE site and rewrites it with April-era regex
patches (hyphenated nav classes, PNG logo assumptions) that predate the
BEM/inline-SVG redesign now in `website-canonical`. Running it would
corrupt the current site. Do not use it; do not "sync" from it.

1. **Work in the PR branch's own worktree, never the shared checkout.**
   `C:/Users/Owner/website-canonical` is usually on `main` and often behind, so
   a draft built there is not what the merge ships. After `git fetch origin`,
   add a worktree on the PR branch (new branches start from `origin/main`).
   `<worktree>` below is its absolute path; steps 2-5a all run there.
2. Make/verify the edits on that feature branch, commit, push the branch and open
   a PR (pushing a feature branch doesn't reach prod; pushing or merging to
   `main` does).
3. Ensure Node.js is on PATH: `export PATH="/c/Program Files/nodejs:$PATH"`.
   Then run `npm ci` in `<worktree>`: without its own `node_modules`, `npx`
   does not use the CLI version pinned in `package.json`.

   **SHA check (before step 4, and again in step 7).** All of these must hold:
   - `git -C <worktree> rev-parse HEAD` equals the PR head,
     `gh pr view <n> --repo ZeOoba/Website --json headRefOid --jq .headRefOid`;
   - `git -C <worktree> status --porcelain` prints nothing;
   - after a fresh `git -C <worktree> fetch origin`,
     `git -C <worktree> merge-base --is-ancestor origin/main HEAD` exits 0.
     Otherwise the merge would ship a mix with `main` that nobody tested:
     bring the branch up to date and push it.

   If any fails, fix it and start again at step 4. Results from an earlier SHA
   do not carry over.
4. **Draft deploy (default, no gate trip).** First confirm that
   `<worktree>/netlify.toml` has `publish = "dist"`; if not, STOP and deploy
   nothing. Then run from `<worktree>`:
   `npx netlify-cli deploy --cwd "<worktree>" --site 95ac0a0f-a84d-4400-b919-b8d7a8526646 --message "<branch@sha>"`
   With no `--dir`, the CLI runs the `netlify.toml` build first and uploads its
   `publish` directory. A failed build or leak-gate hit stops the
   deploy: fix it, never route around it.
   The "Deploy path" it prints must end in `dist`. That line cannot stop an
   upload already under way, so if it shows anything else, treat the draft as
   exposed: internal files may be on a public URL. STOP, run no further step,
   and tell Gabriel at once, with the draft URL and the path printed.
   Returns a `*.netlify.app` preview URL. Verify the change there —
   Claude_Browser or a manual click-through — before going further.
5. **Chat-regression gate (mandatory, every draft — no exceptions for
   "just a CSS fix"):**
   `node scripts/eval-chat.mjs --base=<draft-url>` from
   `<worktree>`, where `<draft-url>` is the
   `*.netlify.app` URL from step 4. This runs every fixture in
   `evals/fixtures.json` against the draft's `/api/chat` endpoint and
   writes `evals/results-<timestamp>.json`. Acceptance is the script's own
   exit code (0 = pass: ≥95% overall AND 100% on every `Refusal*`
   category) — trust the exit code, don't eyeball the printed
   percentages. On a nonzero exit: STOP. Do not proceed to step 6. Report
   the failing case IDs/categories from the `[acceptance]` summary line,
   then either fix the regression on the branch and redeploy a fresh
   draft (back to step 4), or surface the failure to Gabriel and wait —
   never ask for prod confirmation on a draft that failed its own
   regression gate, even if the failure looks unrelated to what the
   branch changed.

   **5a. Independent site review (mandatory, before asking).** Run the
   `site-qc-reviewer` agent on the `dist/` that step 4 built, dispatched with
   `model: "opus"` explicitly (it is the confidential-leak gate; see `/ship`).
   Name the tree in the prompt, `<worktree>/dist/`: if you name none, the agent
   reviews the shared checkout's `dist/` instead.
   On BLOCK: STOP, fix, and go back to step 4.
6. **Ask Gabriel explicitly**, naming the PR and its head SHA, the eval-gate
   result (pass, with the pct), the site-qc-reviewer verdict, and exactly what
   will change on prod. Do not proceed without that confirmation,
   live, in this turn.
7. **Gabriel merges; you do not** (the site repo's `CLAUDE.md` leaves merging to
   him). Only after confirmation, and right before the merge, repeat the
   step 3 SHA check against the SHA that steps 4-5a tested. If anything
   differs, go back to step 4 and ask again. If it holds, give Gabriel
   `gh pr merge <n> --repo ZeOoba/Website --squash --match-head-commit <sha>`,
   which refuses if the PR head has moved (the PR page's own button does not). The merge is the deploy. Once he has
   merged, confirm through the Netlify MCP (read only) that the production
   deploy for the merge commit
   published. A direct CLI production deploy (the step 4 command with `--prod`
   appended) is a fallback only. It needs its own confirmation naming that route,
   and only if `main` has not moved past the merged PR, or it rolls back newer
   work. The autonomy gate blocks it until an override
   token exists: use the path, scope and lifetime the block message prints, and
   only on Gabriel's confirmation (never self-create a token in a
   scheduled/headless session — flag and stop instead).
8. Post-verify: `curl -s -o /dev/null -w "%{http_code}" https://oxfordra.net/`
   expect 200; spot-check the changed page(s) in Chrome. If the change
   touched chat behavior, also run
   `node scripts/eval-chat.mjs` (no `--base`, defaults to prod) once the
   deploy is live, as a second confirmation the regression gate result
   still holds against prod itself.
9. Append the release to `memory/event_log.md` (target, what shipped,
   eval-gate result, site-qc-reviewer verdict, verification result).

If the Netlify CLI reports 401/"could not retrieve project", the stored
token is stale — `npx netlify-cli login` (interactive OAuth; the user
approves in a browser tab) re-seeds it. Site ID `95ac0a0f-a84d-4400-b919-b8d7a8526646`
(prod name `snazzy-frangipane-de3841`) is fixed; never create a new site.

Gotchas and history: `memory/reference_oxfordra_deploy_canon.md` in the
ORA memory index. Its opening "Correct deploy path" command (`--dir <repo>`) is
superseded by its own later "Deploy-command change" section.

## Changelog

- v1.0.1 (2026-12-22): Corrected to the live setup: the build publishes `dist/`
  after the leak gate, the deploy command no longer passes the repo root,
  merging to `main` is the production deploy and needs confirmation first, and
  `site-qc-reviewer` runs before the ask. Replaced the outdated override
  sentinel. `/ship` is named as the owner of the release chain, except that the
  production route is the PR merge, which Gabriel does. Draft, chat gate and
  site review run in the PR branch's own worktree, and its HEAD must equal the
  PR head before the draft and before the merge. `publish = "dist"` is checked
  before deploying, and a wrong "Deploy path" is handled as an exposed draft.
