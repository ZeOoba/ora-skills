---
name: "directory-plugin-comparison"
description: "Use when Gabriel links or names a plugin from the Claude plugin directory and asks how it compares with his ORA skills, whether to install it, or what it has that ORA lacks."
---

# Directory Plugin Comparison (v1.0.1)

A component-by-component comparison of a directory plugin against the ORA skill stack, with an install verdict. Honest both ways: say where the plugin is better and where ORA's own stack is the problem.

This is the Claude-directory specialisation of `external-artifact-intake`: it owns plugins listed in the Claude plugin directory; every other outside prompt, repo, skill or plugin goes to `external-artifact-intake`. Finish with that skill's step 6 (event_log entry and a SUPERSEDED / FILED / REJECTED disposition).

## Steps

1. **Identify the plugin.** A `claude.ai/customize/plugins/id/<uuid>@<marketplace>` link cannot be read: WebFetch returns the app shell and Claude in Chrome is refused on Customize pages. Call `SearchPlugins` with the UUID plus two or three topic words; the result whose `name` equals the UUID is the plugin. Record display name, author, publisher tier, version, created date, `reach`, and its components (skills, commands, agents, MCP servers, hooks).
2. **State what cannot be seen.** The directory lists component names, not skill text. Everything about the plugin's depth is inferred from names and its description; say so. The only way to read the text is to install it temporarily, which is Gabriel's action (offer it, never do it).
3. **Inventory ORA.** `ListPlugins`, `ListSkills` and the session skill listing. Note which ORA skills appear without descriptions in this session (the ora-setup-audit Automation Audit, Revision 37): those are already losing routing.
4. **Map every component.** Table: plugin component → ORA equivalent(s) → who is stronger, and why in one line. Use ORA doctrine facts (scorecard, governors, state tax layers, data sources), not general impressions. Components that do not apply to ORA's model (fund/LP waterfalls on proprietary capital, AI-readiness assessments) are marked "not applicable", not "gap".
5. **Collision check.** For each plugin skill or command, check whether its trigger words would compete with an ORA sole path: acquisition-underwriting (single funnel for deal evaluation), verified-deal-recon (single-target pre-screen), loi-generation (sole LOI path), lease-generation, register-scheduled-task, and the CLAUDE.md tie-breaks. Any collision is a reason not to install, or to install only temporarily.
6. **Listing cost.** Count the skills and commands it would add, and note that the ORA listing already drops descriptions at its current size.
7. **Verdict.** One of: install; don't install; harvest (build the idea as an ORA skill, citing which ORA data it would draw on). Then the real gaps on the ORA side, ranked by money at stake, and the ORA-side problems the comparison exposed (overlap, unscoped skills, missing descriptions).

## Output

- One-line verdict first.
- What the plugin is (name, tier, version, date, component count, what was not visible).
- The mapping table.
- "Where it's actually ahead" and "Where ORA is the problem", each with at most four items.
- Recommendation, then the session-hygiene bullets.

Do not install, enable or suggest-install a plugin unless Gabriel asks. A harvested idea becomes a skill proposal, not a copy of the plugin's text.

## Changelog

- v1.0.1 (2026-12-14): Tie-break with `external-artifact-intake` and its step 6 disposition; the audit reference names its source. Review nits only.
- v1.0 (2026-12-14): Initial version, from the Real Estate Private Equity (CH Consulting) comparison.
