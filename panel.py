import ctypes as c
import os
import sys
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizeGrip,
    QVBoxLayout,
    QWidget,
)

from engine import HELPER, Reader, outputs


def windows():
    u = c.windll.user32
    result = {}

    @c.WINFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p)
    def enum(hwnd, _):
        h = c.c_void_p(hwnd)
        if u.IsWindowVisible(h) and u.GetWindowTextLengthW(h):
            pid = c.c_ulong()
            u.GetWindowThreadProcessId(h, c.byref(pid))
            title = c.create_unicode_buffer(240)
            u.GetWindowTextW(h, title, 240)
            if pid.value != os.getpid() and title.value not in ("", "Program Manager"):
                result.setdefault(pid.value, title.value)
        return 1

    u.EnumWindows(enum, 0)
    return sorted(result.items(), key=lambda p: p[1].lower())


class Panel(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.closing = False
        self.settings = QSettings("LocalTools", "WindowsLiveCaptionsFR")
        self.setWindowTitle("Live Translate   •   French → English")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setMinimumSize(530, 196)
        self.resize(790, 285)
        scr = self.screen().availableGeometry()
        self.move(scr.center().x() - 395, scr.bottom() - 380)
        if self.settings.contains("position"):
            self.restoreGeometry(self.settings.value("position"))
        self.fontsize = int(self.settings.value("size", 22))
        self.setStyleSheet("""
        QWidget {background:#101720;color:#e7eef6;font:10pt 'Segoe UI';}
        QPushButton,QComboBox {background:#1d2a39;border:1px solid #344355;border-radius:6px;padding:6px 10px;}
        QPushButton:hover,QComboBox:hover{background:#2a3b4e;}
        QPushButton:checked {color:#7ce9d1;border-color:#3c907f;}
        QPushButton#start{background:#7ce9d1;color:#0e2824;font-weight:700;border:none;padding:8px 19px;}
        QPushButton#start:hover{background:#a8f7e5;}
        QPushButton:disabled,QComboBox:disabled{color:#8697ab;}
        QPlainTextEdit{border:2px solid transparent;background:#101720;color:#f4f8ff;selection-background-color:#245c63;}
        QPushButton:focus,QComboBox:focus{border:2px solid #f4f8ff;padding:5px 9px;}
        QPushButton#start:focus{border:2px solid #f4f8ff;background:#245c63;color:#f4f8ff;padding:6px 17px;}
        QPlainTextEdit:focus{border-color:#f4f8ff;}
        QProgressBar{border:none;border-radius:3px;background:#334252;}
        QProgressBar::chunk{background:#7ce9d1;border-radius:3px;}
        QScrollBar:vertical{background:#101720;width:7px;margin:0;} QScrollBar::handle:vertical{background:#405367;border-radius:3px;min-height:20px;} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0px;} QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:none;} QLabel#status{color:#9fbbce;}
        """)
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 10, 12, 8)
        top = QHBoxLayout()
        box.addLayout(top)
        audio = QLabel("Audio")
        top.addWidget(audio)
        self.source = QComboBox()
        audio.setBuddy(self.source)
        self.source.setAccessibleName("Audio source")
        self.source.setToolTip("Choose the playback device or app to caption")
        self.source.setMinimumWidth(100)
        self.source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        top.addWidget(self.source, 1)

        def button(row, name, fn, tip):
            b = QPushButton(name)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
            return b

        self.refresh = button(
            top, "Refresh", self.list_apps, "Reload playback devices and apps"
        )
        self.backend = QComboBox()
        self.backend.setAccessibleName("Translation mode")
        self.backend.addItem("Local", "local")
        self.backend.addItem("API · Untested", "api")
        self.backend.setToolTip(
            "Translation mode. Local Whisper or OpenAI Realtime Translation (untested)"
        )
        top.addWidget(self.backend)
        self.start = button(top, "Start", self.toggle, "Start or stop live translation")
        self.start.setObjectName("start")
        self.list_apps()
        self.view = QPlainTextEdit()
        self.view.setAccessibleName("English captions")
        self.view.setTabChangesFocus(True)
        self.has_draft = False
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(60)
        self.view.setPlaceholderText("Choose an audio source and press Start.")
        box.addWidget(self.view, 1)
        self.resize_text(0)
        foot = QHBoxLayout()
        box.addLayout(foot)
        self.meter = QProgressBar()
        self.meter.setAccessibleName("Audio level")
        self.meter.setFixedSize(52, 6)
        self.meter.setTextVisible(False)
        self.meter.setValue(0)
        foot.addWidget(self.meter)
        self.state = QLabel("Ready  ·  Mic off")
        self.state.setObjectName("status")
        foot.addWidget(self.state, 1)
        smaller = button(foot, "A−", lambda: self.resize_text(-2), "Smaller captions")
        smaller.setAccessibleName(smaller.toolTip())
        larger = button(foot, "A+", lambda: self.resize_text(2), "Larger captions")
        larger.setAccessibleName(larger.toolTip())
        button(foot, "Clear", self.clear_history, "Clear caption history")
        self.pin = button(foot, "Pin", self.pinned, "Keep above other windows")
        self.pin.setCheckable(True)
        self.pin.setChecked(True)
        self.compact = button(foot, "Compact", self.collapse, "Hide source controls")
        self.compact.setCheckable(True)
        foot.addWidget(QSizeGrip(self))
        self.top = top
        self.failed = False

    def collapse(self, on):
        for i in range(self.top.count()):
            self.top.itemAt(i).widget().setVisible(not on)
        self.compact.setText("Controls" if on else "Compact")
        self.compact.setToolTip("Show source controls" if on else "Hide source controls")
        self.setMinimumHeight(124 if on else 196)
        if on:
            self.oldheight = self.height()
            self.resize(self.width(), 145)
        else:
            self.resize(self.width(), self.oldheight)

    def pinned(self, on):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()

    def resize_text(self, n):
        self.fontsize = max(12, min(44, self.fontsize + n))
        self.view.setStyleSheet(f"font: 600 {self.fontsize}pt 'Segoe UI';")

    def list_apps(self):
        pid = self.source.currentData()
        self.source.clear()
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                devices = pool.submit(outputs).result()
            for name, source in devices:
                self.source.addItem(name, source)
        except Exception as exc:  # noqa: BLE001 - surface backend failures in the panel
            QMessageBox.warning(self, "Audio outputs", str(exc))
        if HELPER.is_file():
            self.source.addItem("All desktop audio", ("app", 0))
            for p, name in windows():
                self.source.addItem("App · " + name, ("app", p))
        for i in range(self.source.count()):
            if self.source.itemData(i) == pid:
                self.source.setCurrentIndex(i)
        self.start.setEnabled(self.source.count() > 0)
        self.source.setPlaceholderText("No output found. Connect a device and refresh.")
        if self.source.count() and self.source.currentIndex() < 0:
            self.source.setCurrentIndex(0)

    def request_api_key(self):
        answer = QMessageBox.question(
            self,
            "OpenAI API · Untested",
            "Stream the selected playback audio to OpenAI for live translation?\n\n"
            "This may incur API charges. A playback device can include sounds from "
            "other apps. Only share audio you have permission to send.\n\n"
            "Source — " + self.source.currentText(),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return None
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            key, ok = QInputDialog.getText(
                self,
                "OpenAI API · Untested",
                "API key for this session (not saved)",
                QLineEdit.Password,
            )
            if not ok:
                return None
        return key.strip()

    def toggle(self):
        if self.worker:
            self.state.setText("Stopping…")
            self.start.setEnabled(False)
            self.worker.stop()
            return
        key = None
        if self.backend.currentData() == "api":
            key = self.request_api_key()
            if not key:
                return
        self.failed = False
        try:
            self.worker = Reader(self.source.currentData(), api_key=key)
        except (RuntimeError, TypeError) as e:
            self.failure(str(e))
            return
        self.source.setEnabled(False)
        self.backend.setEnabled(False)
        self.refresh.setEnabled(False)
        self.start.setText("Stop")
        self.clear_history()
        self.view.setPlaceholderText("English captions will appear here.")
        self.worker.preview_ready.connect(self.preview)
        self.worker.text_ready.connect(self.caption)
        self.worker.level.connect(self.meter.setValue)
        self.worker.status.connect(self.status)
        self.worker.error.connect(self.failure)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def clear_history(self):
        self.has_draft = False
        self.view.clear()

    def preview(self, text):
        self.caption(text.rstrip(" ,.…!?;:") + "…")
        self.has_draft = True

    def caption(self, text):
        # A partial translation owns just the last paragraph, even if it wraps.
        text = " ".join(text.splitlines()).strip()
        if self.has_draft:
            cursor = self.view.textCursor()
            cursor.movePosition(QTextCursor.End)
            cursor.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
            if text:
                cursor.insertText(text)
            else:
                cursor.removeSelectedText()
                cursor.deletePreviousChar()
            self.has_draft = False
        elif text:
            self.view.appendPlainText(text)
        self.view.moveCursor(QTextCursor.End)
        self.view.ensureCursorVisible()

    def status(self, msg):
        if msg.startswith(("Loading", "Connecting")):
            self.state.setText(msg)
        elif msg.startswith("Falling"):
            self.state.setText("Skipped a phrase")
        elif msg == "Listening" or msg.startswith("["):
            self.state.setText(
                "API · Untested · Mic off"
                if self.backend.currentData() == "api"
                else "Listening  ·  Mic off"
            )

    def failure(self, msg):
        if self.has_draft:
            self.caption("")
        self.failed = True
        self.state.setText("Audio stopped")
        self.view.appendPlainText(msg)

    def finished(self):
        if self.has_draft:
            self.caption("")
        self.worker.deleteLater()
        self.worker = None
        self.start.setText("Start")
        self.meter.setValue(0)
        if not self.failed:
            self.state.setText("Ready  ·  Mic off")
        for b in [self.source, self.refresh, self.start, self.backend]:
            b.setEnabled(True)
        if self.closing:
            self.close()

    def closeEvent(self, event):
        if self.worker:
            self.closing = True
            self.worker.stop()
            self.hide()
            event.ignore()
            return
        self.settings.setValue("position", self.saveGeometry())
        self.settings.setValue("size", self.fontsize)
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    panel = Panel()
    panel.show()
    sys.exit(app.exec())
