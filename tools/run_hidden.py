"""Run a Python tool from Task Scheduler with no window AND a truthful exit code.

    pythonw.exe tools/run_hidden.py <script.py> [args ...]

Why: `conhost.exe --headless python.exe tool.py` hides the window but always reports exit 0,
so Task Scheduler's LastTaskResult reads success on every failure (measured 2026-12-12: a
script exiting 7 read 0). pythonw.exe has no console and its exit code reaches Task Scheduler.

The tool runs IN this process, not as a child, so stopping the task or hitting its time limit
stops the tool. Every subprocess it starts gets CREATE_NO_WINDOW, so git and gh get a hidden
console instead of flashing one. Output that has no console to go to is discarded; a crash
before the tool's own logging starts is written to `<log dir>/launcher-error.log`, where the
log dir is ORA_HIDDEN_LOG_DIR or the repo's `_staging/`.
"""
from __future__ import annotations

import os
import runpy
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000
# Flags that already choose a console; CREATE_NO_WINDOW is ignored or wrong beside them.
CONSOLE_FLAGS = 0x00000010 | 0x00000008  # CREATE_NEW_CONSOLE | DETACHED_PROCESS


def hide_child_consoles() -> None:
    """Make CREATE_NO_WINDOW the default for every subprocess this process starts."""
    if os.name != 'nt':
        return
    original = subprocess.Popen.__init__

    def init(self, *args, **kwargs):
        flags = kwargs.get('creationflags', 0)
        if not flags & CONSOLE_FLAGS:
            kwargs['creationflags'] = flags | CREATE_NO_WINDOW
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = init


def use_console_python() -> None:
    """Tools start other tools with sys.executable; that must be python.exe, not pythonw."""
    exe = Path(sys.executable)
    if exe.name.lower() == 'pythonw.exe' and exe.with_name('python.exe').exists():
        sys.executable = str(exe.with_name('python.exe'))


def log_crash(script: str) -> None:
    folder = Path(os.environ.get('ORA_HIDDEN_LOG_DIR')
                  or Path(__file__).resolve().parent.parent / '_staging')
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        with open(folder / 'launcher-error.log', 'a', encoding='utf-8') as f:
            f.write(f'{stamp} {script}\n{traceback.format_exc()}\n')
    except OSError:
        pass  # the non-zero exit code still reports the failure


def main(argv: list[str]) -> int:
    if not argv:
        return 2
    script = str(Path(argv[0]).resolve())
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w', encoding='utf-8')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w', encoding='utf-8')
    use_console_python()
    hide_child_consoles()
    sys.argv = [script, *argv[1:]]
    sys.path[0] = str(Path(script).parent)
    try:
        runpy.run_path(script, run_name='__main__')
    except SystemExit as e:
        if e.code is None:
            return 0
        return e.code if isinstance(e.code, int) else 1
    except BaseException:  # noqa: BLE001 -- unattended: record it, then report failure
        log_crash(script)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
