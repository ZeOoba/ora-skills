# plugins/ — version-controlled Cowork plugin bundles

Some ORA skills reach the Cowork runtime as members of a **plugin bundle**, not as
standalone Save-skill installs. This directory version-controls those bundles.

**Currently empty by design.** The one bundle that lived here, `ora-operations-extensions`, was retired
on 2026-08-05. It was only a manifest, so retiring it removed no skill: its members were already
standalone top-level folders, and those still live install that way. `tools/test_build_plugin.py` lists them and checks that each is still live or
was deliberately retired. The archived manifest is in the owner's local archive, not in this repo; do not
restore it without a fresh decision from the owner.

With no bundles, `plugin_of(skill)` returns `None` for every skill, which `package-and-stage-skill` Step 0
reads as "not bundled". Today that only means "no bundles exist", not that a given skill was checked against
one. If a bundle is added here, the check starts to discriminate again with no code change.

## Why bundles are tracked here

A skill that Cowork loads from a plugin must be updated by rebuilding that plugin. A standalone Save-skill
import would install a second, shadow copy and leave the plugin's own copy stale. Keeping the manifest in
the repo lets the tools tell the two cases apart.

## The pattern

- Each bundle is a directory here: `plugins/<plugin-name>/`.
- `plugin-build.json` is the build manifest: plugin metadata plus a `skills` array
  naming the member skills. Member SKILL.md content is NOT duplicated here — it is
  pulled from each skill's canonical top-level repo dir at build time (same
  `is_bundled()` + `SHARED_ROOT_DEPS` fan-out the `.skill` packager uses, plus any
  private files a member needs, so never commit a built bundle).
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
