# plugins/ — version-controlled Cowork plugin bundles

Some ORA skills reach the Cowork runtime as members of a **plugin bundle**, not as
standalone Save-skill installs. This directory version-controls those bundles.

**Currently empty by design (2026-08-05), not by default.** The one bundle that
ever lived here, `ora-operations-extensions` (`deal-retirement` +
`submarket-spatial-analysis`), was retired by Gabriel in commit `2f4f831` — a
manifest-only overlay with a lifetime invocation count of 1, against 128 for the
anthropic-skills catalog and 1240 for superpowers. Retiring the manifest removed
no skill: both members already lived (and still live) as standalone top-level
repo dirs, so `plugin_of()` now correctly returns `None` for every skill and they
install via standalone Save-skill. The archived manifest is at
`_archive/plugins/ora-operations-extensions/` in Gabriel's local archive, not in this repo, for reference only — do not restore
it without a fresh Gabriel decision. **`package-and-stage-skill` Step 0 reads
`plugin_of(skill)` returning `None` as "not bundled" — today that answer is
correct for every skill, but it is currently a vacuous truth from an empty
`plugins/` dir, not a per-skill confirmed-standalone check.** If a new plugin
bundle is ever added here, Step 0 will start discriminating again automatically
(no code change needed); until then, treat "not bundled" as "no bundles exist
right now," not as evidence a specific skill was ever evaluated against one.

## History (2026-07-16 — the bundle that used to live here)

`deal-retirement` and `submarket-spatial-analysis` were bundled in the
`ora-operations-extensions` plugin. When their SKILL.md was committed, the
post-commit ledger routed them through the standalone Save-skill remedy — the
WRONG target: a Save-skill `.skill` installs a shadow standalone copy and leaves
the plugin's loaded copies stale. The bundle also had no source in the repo; the
only bundle structure was the installed copy, so it wasn't version-controlled.
This is why the pattern below exists — it is no longer demonstrated by a live
example in this directory (see the retirement note above).

## The pattern

- Each bundle is a directory here: `plugins/<plugin-name>/`.
- `plugin-build.json` is the build manifest: plugin metadata plus a `skills` array
  naming the member skills. Member SKILL.md content is NOT duplicated here — it is
  pulled from each skill's canonical top-level repo dir at build time (same
  `is_bundled()` + `SHARED_ROOT_DEPS` fan-out the `.skill` packager uses).
- `README.md` (optional) ships as the bundle's README.
- `tools/build_plugin.py` reads the manifest and produces the `.plugin`.
- `tools/package_skills.py` reads every `plugin-build.json` at import to expose
  `PLUGIN_MEMBERS` / `plugin_of(skill)` — the single source of truth for "is this
  skill plugin-bundled?". The post-commit ledger (`tools/pending_reimport.py`)
  consults it so plugin members are tagged with a plugin-rebuild remedy instead of
  the standalone Save-skill remedy.

## Build

```
python tools/build_plugin.py <plugin-name> <outputs-dir> [--bump patch|minor|major]
```

The builder writes the `.plugin` zip entirely in memory with forward-slash entries
(never PowerShell `Compress-Archive`, which writes backslash entries the importer
rejects). In-memory assembly is also deliberate: a nested on-disk copy under the
deep Cowork session outputs path blows past the Windows MAX_PATH (260-char) limit
(`WinError 206`), so the builder never materializes the tree on disk.
