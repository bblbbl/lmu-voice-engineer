"""Shows the log file as it grows."""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

REFRESH_MS = 1000
MAX_BYTES = 200_000  # Of what was there before the window was opened.
MAX_LINES = 5_000


class LogWindow(QWidget):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self._path = path
        self._offset: int | None = None  # None until something has been read.
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.resize(860, 520)

        self.hint = QLabel()
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setMaximumBlockCount(MAX_LINES)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.copy = QPushButton()
        self.copy.clicked.connect(self._copy)
        self.folder = QPushButton()
        self.folder.clicked.connect(self._open_folder)

        buttons = QHBoxLayout()
        buttons.addWidget(self.hint, 1)
        buttons.addWidget(self.copy)
        buttons.addWidget(self.folder)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        layout.addWidget(self.text, 1)
        layout.addLayout(buttons)

        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)

    def translate(self, ui: dict[str, str]) -> None:
        self.setWindowTitle(ui["log"])
        self.hint.setText(ui["log_hint"])
        self.copy.setText(ui["log_copy"])
        self.folder.setText(ui["log_folder"])

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()
        self._timer.start()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()

    def refresh(self) -> None:
        """Add what has been written since the last time."""
        try:
            # Not kept open, so that the log can be rotated on Windows.
            with self._path.open("rb") as file:
                size = file.seek(0, 2)
                if self._offset is None or size < self._offset:  # Rotated.
                    self._offset = max(0, size - MAX_BYTES)
                file.seek(self._offset)
                new = file.read(size - self._offset)
        except OSError:
            return  # Between the renaming of the old file and the new one.
        # The last line may be only half written.
        new = new[: new.rfind(b"\n") + 1]
        if new:
            self._offset += len(new)
            text = new.decode("utf-8", "replace").rstrip("\r\n")
            # Keeps the selection, and scrolls only if the end is in sight.
            self.text.appendPlainText(text.replace("\r\n", "\n"))

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.text.toPlainText())

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path.parent)))
