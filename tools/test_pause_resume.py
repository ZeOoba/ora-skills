#!/usr/bin/env python3
"""Tests for tools/pause_resume.py: the resume task it generates follows the email send contract."""
import contextlib
import io
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pause_resume  # noqa: E402


def generated_task():
    args = types.SimpleNamespace(fleet="cc", id="ora-resume-test", fire_at="2026-08-21 17:05", exclude="",
                                 pause_date="2026-08-14", gen_date="2026-08-14", out=None)
    out = io.StringIO()
    with mock.patch.object(pause_resume, "load_tasks", return_value=([], None)), \
            mock.patch.object(pause_resume, "disabled_recurring", return_value=[{"id": "ora-sample"}]), \
            contextlib.redirect_stdout(out):
        pause_resume.cmd_gen_resume(args)
    return " ".join(out.getvalue().split())


class EmailStep(unittest.TestCase):
    def setUp(self):
        text = generated_task()
        self.assertIn("ora-sample", text)
        self.step = text[text.index("7. Send ONE summary email"):text.index("8. Do not fabricate")]

    def test_never_resends(self):
        self.assertNotIn("retry once", self.step)
        self.assertIn("never run the send again", self.step)

    def test_exit_7_leaves_one_unsent_draft(self):
        self.assertIn("exit 7", self.step)
        self.assertIn("ONE unsent Outlook draft", self.step)
        self.assertIn("EMAIL_DELIVERY.md Step 4", self.step)


if __name__ == "__main__":
    unittest.main()
