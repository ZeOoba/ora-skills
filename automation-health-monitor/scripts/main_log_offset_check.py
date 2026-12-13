#!/usr/bin/env python3
"""Report the desktop app's main.log clock offset, read-only (automation-health-monitor Step 1.85).

    python main_log_offset_check.py [--log PATH ...]

Prints one JSON object: {"verdict": OK|OFFSET|UNCALIBRATED|UNREADABLE, "logs": [...]}.
Exit 0 for OK, 1 for OFFSET, 3 for UNCALIBRATED, 2 for UNREADABLE. Judge by the JSON.

WHY (2026-12-11): main.log was written one hour behind local time, so three real Save-skill
installs read MOVED-ONLY by exactly 3600s until tools/reimport_correlate.py learned to
calibrate the offset from the file's mtime. That calibration hides the offset from every
later run; this check surfaces it, so a clock change is noticed rather than absorbed.

The rule is the same as tools/reimport_correlate.py _log_offset() (kept identical by a
repo-only test): offset = file mtime minus the newest timestamped line in the last 64 KB,
applied only when it is a whole quarter-hour within 14 h, residual within 30 s. Any other
gap (a log idle for hours) cannot be calibrated: UNCALIBRATED, not OK.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

LOGS = (Path(r'C:\Users\Owner\AppData\Local\Claude\Logs\main.log'),
        Path(r'C:\Users\Owner\AppData\Roaming\Claude\logs\main.log'))
OFFSET_STEP = timedelta(minutes=15)
OFFSET_MAX = timedelta(hours=14)
OFFSET_SLACK = timedelta(seconds=30)
_ANY_TS = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ')
_TAIL_BYTES = 65536


def read_log(path: Path) -> dict:
    """{path, status, offset_hours, mtime, newest_line_ts, gap_seconds}. status is
    OK (offset 0), OFFSET (calibrated, non-zero), UNCALIBRATED or UNREADABLE."""
    row = {'path': str(path), 'status': 'UNREADABLE', 'offset_hours': None,
           'mtime': None, 'newest_line_ts': None, 'gap_seconds': None}
    try:
        st = path.stat()
        with open(path, 'rb') as fh:
            fh.seek(max(0, st.st_size - _TAIL_BYTES))
            tail = fh.read().decode('utf-8', errors='replace').splitlines()
    except OSError as exc:
        row['error'] = f'{type(exc).__name__}: {exc}'
        return row
    mtime = datetime.fromtimestamp(st.st_mtime)
    row['mtime'] = mtime.isoformat(timespec='seconds')
    newest = None
    for line in reversed(tail):
        m = _ANY_TS.match(line)
        if not m:
            continue
        try:
            newest = datetime.strptime(m.group(1), '%Y-%m-%d %H:%M:%S')
        except ValueError:
            continue
        break
    if newest is None:
        row['status'] = 'UNCALIBRATED'
        row['error'] = 'no timestamped line in the last 64 KB'
        return row
    gap = mtime - newest
    row['newest_line_ts'] = newest.isoformat(timespec='seconds')
    row['gap_seconds'] = round(gap.total_seconds())
    offset = round(gap / OFFSET_STEP) * OFFSET_STEP
    if abs(gap) > OFFSET_MAX + OFFSET_SLACK or abs(gap - offset) > OFFSET_SLACK:
        row['status'] = 'UNCALIBRATED'
        return row
    row['offset_hours'] = offset.total_seconds() / 3600
    row['status'] = 'OK' if offset == timedelta(0) else 'OFFSET'
    return row


def verdict(rows: list[dict]) -> str:
    """Worst readable result wins; UNREADABLE only when no log could be read at all."""
    readable = [r for r in rows if r['status'] != 'UNREADABLE']
    if not readable:
        return 'UNREADABLE'
    for v in ('OFFSET', 'UNCALIBRATED'):
        if any(r['status'] == v for r in readable):
            return v
    return 'OK'


EXIT = {'OK': 0, 'OFFSET': 1, 'UNREADABLE': 2, 'UNCALIBRATED': 3}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--log', action='append', type=Path, help='log path (default: both main.logs)')
    a = ap.parse_args(argv)
    rows = [read_log(p) for p in (a.log or LOGS)]
    v = verdict(rows)
    print(json.dumps({'verdict': v, 'logs': rows}, indent=2))
    return EXIT[v]


if __name__ == '__main__':
    sys.exit(main())
