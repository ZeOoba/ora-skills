"""Line-preservation check for a verbatim SKILL.md body split (acquisition-underwriting v4.81).

Asserts that every non-blank line of the OLD SKILL.md appears exactly once, byte-identical
(after CRLF normalization and trailing-whitespace strip), across the NEW SKILL.md plus the
references/ files that the split CREATED. Multiset comparison, so a line the old file held
twice must appear twice.

Allowed differences, and nothing else:
  * the H1 line of SKILL.md may change by its version token only (3-part regex); it is reported;
  * EVERY other added line (new corpus non-blank multiset minus old) must be declared in the
    REQUIRED --allow-line-file with at least that multiplicity. There is no pattern-based
    exemption: headings, pointers and index rows are declared like any other added line, so
    new doctrine cannot ride in on a heading or a pointer. A declared line that is not
    actually added is also a FAIL. Added lines that duplicate a base line (a reused table
    separator, a repeated heading) are added lines and must be declared too.
  * ORDER: within each output file, lines matching base lines keep base order. A decrease, or a
    jump past base lines whose text appears LATER in that same file (a reorder; lines moved to
    other files are not a jump), is allowed only when the current line
    starts with '#' or the previous non-blank line was an added line (pointer, heading,
    provenance or note); otherwise FAIL 'ORDER BREAK at <file>:<n>'.
Every added line is printed so a reviewer reads all new text.
Every order break that the rule above PERMITTED (previous line added, or the line is a heading)
is printed as 'PERMITTED MOVE at <file>:<n>'. That list is a REPORT for the reviewer, not a gate:
it never changes the exit code.
A non-.md file created under references/ FAILS ('new non-.md reference: <name>').
Optional, repeatable --preamble-only NAME: every line of created file NAME that matches a base line
must come from above the first "## " heading of the base SKILL.md (an added line that is declared in
--allow-line-file is exempt); otherwise FAIL.
Pre-existing references/ files must be byte-identical to their base copies.
The frontmatter block must be byte-identical.

Usage:
  python split_preservation_check.py --base-skill OLD/SKILL.md --base-refs OLD/references \
      --new-skill NEW/SKILL.md --new-refs NEW/references --new-version 4.81 \
      --allow-line-file scripts/fixtures/v4.81-split-added-lines.txt
Exit 0 = pass, 1 = fail.
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path


def lines(path):
    text = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    return [ln.rstrip() for ln in text.split("\n")]


def nonblank(seq):
    return [ln for ln in seq if ln.strip()]


def frontmatter(seq):
    if not seq or seq[0] != "---":
        return None
    for i in range(1, len(seq)):
        if seq[i] == "---":
            return seq[: i + 1]
    return None


def order_breaks(base_nb, outputs, declared=None, permitted=None):
    """outputs: list of (label, [(lineno, text), ...]) non-blank lines. Returns break messages.

    If `permitted` is a list, each break the heading / after-added-line rule allowed is appended to
    it as 'PERMITTED MOVE at <file>:<n>: <text>' (a report, not a failure)."""
    positions = {}
    for i, ln in enumerate(base_nb):
        positions.setdefault(ln, []).append(i)
    used = set()
    msgs = []
    pending = Counter(declared or {})
    for label, seq in outputs:
        prev = None
        prev_added = True
        placed = set()
        later = Counter(ln for _, ln in seq)
        for lineno, ln in seq:
            later[ln] -= 1
            cands = [i for i in positions.get(ln, []) if i not in used]
            if prev_added and cands and pending[ln] > 0:
                # a declared line that duplicates a base line, directly after an added line
                # (e.g. the separator of an added table): it is the added copy, not the base one.
                pending[ln] -= 1
                cands = []
            if not cands:
                prev_added = True
                continue
            if prev is None:
                pick = cands[0]
            else:
                after = [i for i in cands if i > prev]
                pick = after[0] if after else cands[0]
            used.add(pick)
            if prev is not None:
                decrease = pick < prev
                skipped = [j for j in range(prev + 1, pick) if j not in used and later[base_nb[j]] > 0]
                if decrease or skipped:
                    if ln.startswith("#") or prev_added:
                        if permitted is not None:
                            permitted.append(f"PERMITTED MOVE at {label}:{lineno}: {ln[:100]}")
                    else:
                        msgs.append(f"ORDER BREAK at {label}:{lineno}: {ln[:100]}")
            placed.add(pick)
            prev = pick
            prev_added = False
    return msgs


def numbered_nonblank(path):
    return [(n, ln) for n, ln in enumerate(lines(path), 1) if ln.strip()]


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        try:  # a FAIL line holding a non-cp1252 character must not crash the report
            sys.stdout.reconfigure(errors="replace")
        except (ValueError, OSError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-skill", required=True)
    ap.add_argument("--base-refs", required=True)
    ap.add_argument("--new-skill", required=True)
    ap.add_argument("--new-refs", required=True)
    ap.add_argument("--new-version", required=True)
    ap.add_argument("--allow-line-file", required=True,
                    help="REQUIRED: every added line (exact text, one per line, multiplicity counted)")
    ap.add_argument("--preamble-only", action="append", default=[], metavar="NAME",
                    help="created file whose base lines must all come from above the first '## ' "
                         "heading of the base SKILL.md (repeatable)")
    a = ap.parse_args(argv)
    declared = Counter(nonblank(lines(a.allow_line_file)))

    problems = []
    base = lines(a.base_skill)
    new = lines(a.new_skill)

    if frontmatter(base) != frontmatter(new):
        problems.append("frontmatter changed")

    def ref_files(root):
        root = Path(root)
        return {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}

    base_refs = ref_files(a.base_refs)
    new_refs = ref_files(a.new_refs)
    for name, p in base_refs.items():
        if name not in new_refs:
            problems.append(f"pre-existing reference removed: {name}")
        elif p.read_bytes() != new_refs[name].read_bytes():
            problems.append(f"pre-existing reference changed: {name}")
    created = sorted(n for n in new_refs if n not in base_refs and n.endswith(".md"))
    for n in sorted(n for n in new_refs if n not in base_refs and not n.endswith(".md")):
        problems.append(f"new non-.md reference: {n}")

    corpus = list(new)
    for name in created:
        corpus += lines(new_refs[name])

    old_c = Counter(nonblank(base))
    new_c = Counter(nonblank(corpus))
    missing = old_c - new_c
    extra = new_c - old_c

    old_h1 = [ln for ln in base if ln.startswith("# ")][:1]
    new_h1 = [ln for ln in new if ln.startswith("# ")][:1]
    if old_h1 and new_h1 and old_h1 != new_h1:
        missing.subtract({old_h1[0]: 1})
        extra.subtract({new_h1[0]: 1})
        missing += Counter()
        extra += Counter()
        tok = re.search(r"\(v\d+(?:\.\d+)+", old_h1[0])
        exp = old_h1[0].replace(tok.group(0), f"(v{a.new_version}", 1) if tok else None
        if new_h1[0] != exp:
            problems.append(f"H1 changed beyond the version token: {new_h1[0]!r}")

    for ln, k in missing.items():
        problems.append(f"LOST ({k}x): {ln[:140]}")

    print(f"created references: {', '.join(created) or '(none)'}")
    print(f"old non-blank lines: {sum(old_c.values())}; new corpus non-blank lines: {sum(new_c.values())}")
    print(f"added lines ({sum(extra.values())}):")
    for ln in sorted(extra):
        k = extra[ln]
        d = declared.get(ln, 0)
        tag = "declared" if d >= k else "UNDECLARED"
        print(f"  [{tag}{' x%d' % k if k > 1 else ''}] {ln[:200]}")
        if d < k:
            if ln in old_c:
                problems.append(f"DUPLICATED ({new_c[ln]}x new vs {old_c[ln]}x old), undeclared: {ln[:140]}")
            else:
                problems.append(f"UNDECLARED ADDED LINE ({k - d}x): {ln[:160]}")
    for ln, d in declared.items():
        if d > extra.get(ln, 0):
            problems.append(f"declared but not added ({d - extra.get(ln, 0)}x): {ln[:140]}")

    base_nb = nonblank(base)
    for name in a.preamble_only:
        if name not in created:
            problems.append(f"--preamble-only {name}: not a created .md reference")
            continue
        head = next((i for i, ln in enumerate(base) if ln.startswith("## ")), len(base))
        pre = Counter(nonblank(base[:head]))
        base_set = set(base_nb)
        exempt = Counter(declared)
        for lineno, ln in numbered_nonblank(new_refs[name]):
            if ln not in base_set:
                continue  # an added line; the declared-lines gate covers it
            if pre[ln] > 0:
                pre[ln] -= 1
            elif exempt[ln] > 0:
                exempt[ln] -= 1
            else:
                problems.append(f"PREAMBLE-ONLY {name}:{lineno} is a base line from below the first "
                                f"'## ' heading: {ln[:120]}")
    outputs = [(Path(a.new_skill).name, numbered_nonblank(a.new_skill))]
    for name in created:
        outputs.append((name, numbered_nonblank(new_refs[name])))
    permitted = []
    problems.extend(order_breaks(base_nb, outputs, declared, permitted))
    print(f"permitted order moves ({len(permitted)}; report only, not a gate):")
    for msg in permitted:
        print("  " + msg)

    if problems:
        print(f"FAIL: {len(problems)} problem(s)")
        for p in problems:
            print("  - " + p)
        return 1
    print("PASS: every non-blank old line appears exactly once; only declared lines added; order preserved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
