"""Doctrine hash + snapshot helper for the acquisition-underwriting eval harness.

Since v4.81 the operative doctrine is SKILL.md plus the OPERATIVE_REFERENCES files (see
doctrine_skip_gate.py), so a bare `git log` hash of SKILL.md no longer identifies a doctrine revision.

  python doctrine_hash.py --skill-dir <acquisition-underwriting dir>
      prints ONE sha256 hex over SKILL.md, then each OPERATIVE_REFERENCES file in tuple order. Per file
      the input is: file name, NUL, the bytes with CRLF normalized to LF (a missing file contributes its
      name, NUL and the marker <MISSING>), NUL. references/version-index.md and every other
      non-operative reference never enter the hash. Exit 0.

  python doctrine_hash.py --skill-dir <dir> --snapshot <out dir>
      additionally copies SKILL.md to <out dir>/SKILL.md and each existing operative file to
      <out dir>/references/<name>, replacing the old contents of <out dir>/references/. The snapshot
      is what `doctrine_skip_gate.py --prior <out dir>/SKILL.md --prior-refs <out dir>/references` reads.

  If --snapshot and --skill-dir are the same directory, or one contains the other: prints an error to
  stderr, prints nothing to stdout, deletes and writes nothing, exit 2 (the snapshot step deletes
  <out dir>/references/, which would destroy the source).

  If SKILL.md is missing in --skill-dir: prints an error to stderr, prints nothing to stdout, writes no
  snapshot, exit 2.
"""
import argparse
import hashlib
import os
import shutil
import sys

try:
    from doctrine_skip_gate import OPERATIVE_REFERENCES
except ImportError:  # imported as lib.doctrine_hash
    from lib.doctrine_skip_gate import OPERATIVE_REFERENCES

MISSING = b"<MISSING>"


def _files(skill_dir):
    yield "SKILL.md", os.path.join(skill_dir, "SKILL.md")
    for name in OPERATIVE_REFERENCES:
        yield name, os.path.join(skill_dir, "references", name)


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read().replace(b"\r\n", b"\n")
    except FileNotFoundError:
        return None


def doctrine_hash(skill_dir):
    digest = hashlib.sha256()
    for name, path in _files(skill_dir):
        data = _read(path)
        digest.update(name.encode("utf-8") + b"\0" + (MISSING if data is None else data) + b"\0")
    return digest.hexdigest()


def _overlap(skill_dir, out_dir):
    """Return a message when --snapshot and --skill-dir are the same directory or one contains the other."""
    a = os.path.normcase(os.path.realpath(skill_dir))
    b = os.path.normcase(os.path.realpath(out_dir))
    if a == b:
        return "--snapshot and --skill-dir are the same directory: " + a
    for outer, inner, what in ((a, b, "--snapshot is inside --skill-dir"), (b, a, "--skill-dir is inside --snapshot")):
        if inner.startswith(outer.rstrip(os.sep) + os.sep):  # commonpath raises across drives
            return what + ": nothing was changed"
    # Aliases that realpath does not unify (Windows extended-length prefixes, UNC admin shares): compare file identity too.
    for start, target, what in ((b, a, "--snapshot is or is inside --skill-dir"), (a, b, "--skill-dir is inside --snapshot")):
        path = start
        while True:
            if os.path.exists(path) and os.path.exists(target) and os.path.samefile(path, target):
                return what + " (path alias): nothing was changed"
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
    return None


def snapshot(skill_dir, out_dir):
    refs_out = os.path.join(out_dir, "references")
    os.makedirs(out_dir, exist_ok=True)
    if os.path.isdir(refs_out):
        shutil.rmtree(refs_out)
    os.makedirs(refs_out)
    for name, path in _files(skill_dir):
        if not os.path.isfile(path):
            continue
        dest = os.path.join(out_dir, "SKILL.md") if name == "SKILL.md" else os.path.join(refs_out, name)
        shutil.copyfile(path, dest)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skill-dir", required=True)
    parser.add_argument("--snapshot")
    args = parser.parse_args(argv)
    skill_md = os.path.join(args.skill_dir, "SKILL.md")
    if not os.path.isfile(skill_md):
        print("doctrine_hash: SKILL.md not found in --skill-dir: " + skill_md, file=sys.stderr)
        return 2
    if args.snapshot:
        problem = _overlap(args.skill_dir, args.snapshot)
        if problem:
            print("doctrine_hash: " + problem, file=sys.stderr)
            return 2
        snapshot(args.skill_dir, args.snapshot)
    print(doctrine_hash(args.skill_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
