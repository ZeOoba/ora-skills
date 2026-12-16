"""Shared real-git fixture for the inspect_dirty / commit_whole_file tests.

Not a test module (no test_ prefix): imported by the two suites. Builds a
throwaway repo on a non-default branch with ORA's global hooks kept out.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class RepoFixture(unittest.TestCase):
    BRANCH = "live/work"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dtt_fixture_")).resolve()
        self.nohooks = self.tmp / "nohooks"
        self.nohooks.mkdir()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "core.hooksPath", str(self.nohooks))
        self.write("README.md", "seed\n")
        self.write("tracked.md", "one\n")
        self.git("add", "README.md", "tracked.md")
        self.git("commit", "-q", "-m", "seed")
        if self.BRANCH != "main":
            self.git("checkout", "-q", "-b", self.BRANCH)

    def tearDown(self):
        def _onerror(func, path, _exc):
            os.chmod(path, 0o700)
            func(path)
        shutil.rmtree(self.tmp, onerror=_onerror)

    def git(self, *args, check=True):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        proc = subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=env)
        if check and proc.returncode != 0:
            raise AssertionError("git %s failed: %s" % (" ".join(args), proc.stderr))
        return proc

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="")
        return p

    def head(self):
        return self.git("rev-parse", "HEAD").stdout.strip()

    def commit_paths(self, rev="HEAD"):
        out = self.git("diff-tree", "--no-commit-id", "--name-only", "-r", rev).stdout
        return [x for x in out.splitlines() if x]

    def staged(self):
        return [x for x in self.git("diff", "--cached", "--name-only").stdout.splitlines() if x]
