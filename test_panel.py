import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from panel import Panel


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        with patch.object(Panel, "list_apps", return_value=None):
            self.panel = Panel()
        self.addCleanup(self.panel.deleteLater)

    def test_drafts_replace_only_the_last_line(self):
        p = self.panel
        p.caption("Previous")
        p.preview("First,")
        self.assertEqual(p.view.toPlainText(), "Previous\nFirst…")
        p.preview("First, let's\nstart.")
        self.assertEqual(p.view.toPlainText(), "Previous\nFirst, let's start…")
        p.caption("First, let's begin.")
        self.assertEqual(p.view.toPlainText(), "Previous\nFirst, let's begin.")

    def test_clear_and_empty_final(self):
        p = self.panel
        p.preview("Maybe")
        p.clear_history()
        p.caption("Keep")
        p.preview("Noise")
        p.caption("")
        self.assertEqual(p.view.toPlainText(), "Keep")

    def test_history_limit(self):
        p = self.panel
        for i in range(60):
            p.caption(str(i))
        for i in range(10):
            p.preview(str(i))
        p.caption("Final")
        self.assertEqual(
            p.view.toPlainText().splitlines(),
            [str(i) for i in range(1, 60)] + ["Final"],
        )
