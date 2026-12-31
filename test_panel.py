import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from panel import Panel


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        with patch.object(Panel, "list_apps", return_value=None):
            self.panel = Panel()
        self.addCleanup(self.panel.deleteLater)

    def test_control_names(self):
        p = self.panel
        buttons = {b.text(): b for b in p.findChildren(QPushButton)}
        self.assertEqual(p.source.accessibleName(), "Audio source")
        self.assertEqual(p.backend.accessibleName(), "Translation mode")
        self.assertEqual(p.view.accessibleName(), "English captions")
        self.assertEqual(p.meter.accessibleName(), "Audio level")
        self.assertEqual(buttons["A−"].accessibleName(), "Smaller captions")
        self.assertEqual(buttons["A+"].accessibleName(), "Larger captions")

    def test_keyboard_in_full_and_compact_layouts(self):
        p = self.panel
        buttons = {b.text(): b for b in p.findChildren(QPushButton)}
        p.source.addItem("Speakers", "speakers")
        p.source.addItem("Headphones", "headphones")
        p.resize_text(22 - p.fontsize)
        p.show()
        self.app.processEvents()
        p.source.setFocus()

        def tab_to(control):
            QTest.keyClick(p.focusWidget(), Qt.Key_Tab)
            self.assertIs(p.focusWidget(), control)

        QTest.keyClick(p.source, Qt.Key_Down)
        tab_to(p.refresh)
        tab_to(p.backend)
        tab_to(p.start)
        with patch("panel.Reader") as reader:
            QTest.keyClick(p.start, Qt.Key_Space)
            reader.assert_called_once_with("headphones", api_key=None)
            reader.return_value.start.assert_called_once()
            self.assertEqual(p.start.text(), "Stop")
            QTest.keyClick(p.focusWidget(), Qt.Key_Space)
            reader.return_value.stop.assert_called_once()
            p.finished()

        p.start.setFocus()
        tab_to(p.view)
        tab_to(buttons["A−"])
        QTest.keyClick(p.focusWidget(), Qt.Key_Space)
        self.assertEqual(p.fontsize, 20)
        tab_to(buttons["A+"])
        QTest.keyClick(p.focusWidget(), Qt.Key_Space)
        self.assertEqual(p.fontsize, 22)
        tab_to(buttons["Clear"])
        tab_to(p.pin)
        tab_to(p.compact)
        QTest.keyClick(p.compact, Qt.Key_Space)
        self.assertEqual(p.compact.toolTip(), "Show source controls")
        tab_to(p.view)
        QTest.keyClick(p.view, Qt.Key_Tab, Qt.ShiftModifier)
        self.assertIs(p.focusWidget(), p.compact)
        QTest.keyClick(p.compact, Qt.Key_Space)
        self.assertEqual(p.compact.toolTip(), "Hide source controls")
        tab_to(p.source)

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

    def test_api_needs_explicit_opt_in_even_with_key(self):
        p = self.panel
        self.assertEqual(p.backend.currentData(), "local")
        p.backend.setCurrentIndex(p.backend.findData("api"))
        self.assertIn("Untested", p.backend.currentText())
        with (
            patch.dict(os.environ, OPENAI_API_KEY="fake"),
            patch.object(QMessageBox, "question", return_value=QMessageBox.No),
            patch("panel.Reader") as reader,
        ):
            p.toggle()
            reader.assert_not_called()
            self.assertIsNone(p.worker)
