"""Changelog/description-only skip gate for the scheduled eval-harness poll.

acquisition-underwriting/SKILL.md opens with frontmatter, an H1 intro and the inline changelog,
and states in that intro that "the body sections below are authoritative". Everything from the
FIRST `## ` heading onward (BODY TRIGGERS, ROUTING, STAGE -1 ... RCT) is treated as operative
doctrine. A doctrine-file change may skip the 18-agent replay ONLY when that operative region is
byte-identical (after line-ending normalization) between the last-checked snapshot and the
current file. Any doubt resolves to RUN.

Named residual risk: an operative rule pasted into the changelog prose above the first heading
would be skipped. That is accepted in exchange for not replaying on version-bump edits.

Since v4.76 five operative blocks live in acquisition-underwriting/references/ (OPERATIVE_REFERENCES);
v4.81 moved the rest of the operative body there too (seven more files), and v4.82 added
single-two-tenant-path.md, and v4.90 added walk-validity.md (fourteen in all). They are
doctrine, not reporting text, so a change to any of them also returns RUN. references/version-index.md
(the version index, changelog rule and Rule Evidence, moved in v4.81) is deliberately NOT operative: it
was above the first `## ` heading, so it was already skip-eligible. The check needs
--prior-refs / --current-refs (directories holding those files); when only --current-refs is given
there is nothing to diff and the answer is RUN. Other references/ files stay reporting-only.

CLI: python doctrine_skip_gate.py --prior <snapshot> --current <SKILL.md>
         [--prior-refs <dir> --current-refs <dir>]
     prints JSON {decision, reason}; exit 0 = SKIP, 10 = RUN (including every error path).
"""

import argparse
import json
import os
import re
import sys
from collections import namedtuple

SKIP = "SKIP"
RUN = "RUN"

Verdict = namedtuple("Verdict", ["decision", "reason"])

OPERATIVE_REFERENCES = (
    "intake-rules-17-19.md",
    "multifamily-conventions.md",
    "cook-county-rules.md",
    "agency-price-case-live-walk.md",
    "after-tax-step.md",
    "intake-rules.md",
    "floors-and-scorecard.md",
    "screen-stages.md",
    "underwriting-conventions.md",
    "replacement-cost-and-submarkets.md",
    "modes-detail.md",
    "pipeline-logging-and-outputs.md",
    "single-two-tenant-path.md",  # v4.82: scorecard row 6/7 + add-on (b) path detail
    "walk-validity.md",  # v4.90: which versions make an older walk price stale
)

_FIRST_SECTION = re.compile(r"^## ", re.MULTILINE)


def _normalize(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _operative_region(text):
    """Text from the first `## ` heading to end of file, or None if there is no such heading."""
    match = _FIRST_SECTION.search(text)
    return None if match is None else text[match.start():]


def classify(prior_text, current_text):
    prior = _normalize(prior_text or "")
    current = _normalize(current_text or "")
    if not prior.strip():
        return Verdict(RUN, "no prior snapshot to diff against")
    if prior == current:
        return Verdict(SKIP, "no content change after line-ending normalization")
    prior_ops = _operative_region(prior)
    current_ops = _operative_region(current)
    if prior_ops is None or current_ops is None:
        return Verdict(RUN, "no '## ' section heading found in one version -- cannot bound the preamble")
    if prior_ops != current_ops:
        return Verdict(RUN, "operative region (first '## ' heading onward) changed")
    return Verdict(SKIP, "all changes confined to frontmatter/intro/changelog above the first '## ' heading")


def _read_refs(directory):
    out = {}
    for name in OPERATIVE_REFERENCES:
        try:
            with open(os.path.join(directory, name), encoding="utf-8") as f:
                out[name] = _normalize(f.read())
        except FileNotFoundError:
            out[name] = None
    return out


def classify_refs(prior_dir, current_dir):
    """RUN if any operative reference differs, is missing, or cannot be compared; else SKIP."""
    if not prior_dir or not current_dir:
        return Verdict(RUN, "operative references present but no prior/current directory pair to diff")
    prior = _read_refs(prior_dir)
    current = _read_refs(current_dir)
    for name in OPERATIVE_REFERENCES:
        if current[name] is None:
            return Verdict(RUN, f"operative reference missing in current: {name}")
        if prior[name] is None:
            return Verdict(RUN, f"operative reference missing in prior snapshot: {name}")
        if prior[name] != current[name]:
            return Verdict(RUN, f"operative reference changed: {name}")
    return Verdict(SKIP, "operative references unchanged")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--prior", required=True)
    parser.add_argument("--current", required=True)
    parser.add_argument("--prior-refs")
    parser.add_argument("--current-refs")
    args = parser.parse_args(argv)
    try:
        try:
            with open(args.prior, encoding="utf-8") as f:
                prior = f.read()
        except FileNotFoundError:
            prior = ""
        with open(args.current, encoding="utf-8") as f:
            current = f.read()
        verdict = classify(prior, current)
        if verdict.decision == SKIP and (args.prior_refs or args.current_refs):
            verdict = classify_refs(args.prior_refs, args.current_refs)
    except Exception as e:  # any failure must fall to a full run, never a skip
        verdict = Verdict(RUN, f"gate error: {type(e).__name__}: {e}")
    print(json.dumps(verdict._asdict()))
    return 0 if verdict.decision == SKIP else 10


if __name__ == "__main__":
    sys.exit(main())
