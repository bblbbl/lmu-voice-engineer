"""The main window: the state, the settings and the list of commands."""

import logging
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, QUrl
from PySide6.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QPainter,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import OVERLAY_SIZES, Config
from ..input.bindings import Binding, KeyboardBinding
from ..input.devices import InputUnavailableError
from ..locales import LANGUAGES, Locale, load_locale
from ..speech.audio import UNKNOWN_WORD, AudioDeviceError, SpeechError
from ..speech.devices import AudioDevice, AudioDevices
from ..status import Problem, State, Status
from ..updates import is_due, is_newer, release_page
from ..version import VERSION
from .controller import Controller, Task
from .icons import StateIcon
from .log_window import LogWindow
from .overlay import Overlay
from .update_checker import UpdateChecker

_log = logging.getLogger(__name__)

LANGUAGE_NAMES = {"ru": "Русский", "en": "English"}

STYLE = """
* { font-size: 14px; color: #e8eaed; }
QWidget#window, QScrollArea, QWidget#page { background: #14171c; border: none; }
QFrame#card { background: #1d2129; border-radius: 12px; }
QLabel#title { font-size: 22px; font-weight: 600; }
QLabel#heading { font-weight: 600; }
QLabel#muted { color: #9aa3af; font-size: 13px; }
QLabel#error { color: #ff8a84; }
QPushButton {
    background: #2b313c; border: 1px solid #3a4250; border-radius: 8px;
    padding: 8px 16px;
}
QPushButton:hover { background: #353d4a; }
QPushButton:focus { border-color: #ffb000; }
QPushButton:checked { background: #ffb000; border-color: #ffb000; color: #14171c; }
QPushButton:disabled { color: #6b7480; }
QPushButton:checked:disabled { background: #8a6a1f; color: #14171c; }
QComboBox {
    background: #2b313c; border: 1px solid #3a4250; border-radius: 8px;
    padding: 7px 12px;
}
QComboBox:hover { background: #353d4a; }
QComboBox:focus { border-color: #ffb000; }
QComboBox:disabled { color: #6b7480; }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox QAbstractItemView {
    background: #2b313c; border: 1px solid #3a4250; outline: none;
    selection-background-color: #ffb000; selection-color: #14171c;
}
QTabWidget::pane { border: none; }
QTabBar { background: #14171c; }
QTabBar::tab {
    background: transparent; color: #9aa3af; padding: 10px 4px; margin-right: 20px;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected { color: #e8eaed; border-bottom-color: #ffb000; }
QProgressBar { background: #2b313c; border: none; border-radius: 3px; }
QProgressBar::chunk { background: #ffb000; border-radius: 3px; }
QPlainTextEdit {
    background: #1d2129; border: 1px solid #2b313c; border-radius: 8px;
    padding: 8px; font-size: 12px;
}
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #3a4250; border-radius: 4px; }
QScrollBar:horizontal { background: transparent; height: 8px; }
QScrollBar::handle:horizontal { background: #3a4250; border-radius: 4px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


class _DeviceList(QComboBox):
    """The default device is the first one, its data is None."""

    def __init__(self) -> None:
        super().__init__()
        # Long names must not widen the window.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        # The style sheet can only take an arrow from a file.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(self.palette().text().color(), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        x, y = self.width() - 18, self.height() / 2
        tip = QPointF(x, y + 2)
        painter.drawPolyline([QPointF(x - 4, y - 2), tip, QPointF(x + 4, y - 2)])

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()  # Scrolling the page must not change the device.

    def show_devices(
        self,
        devices: tuple[AudioDevice, ...],
        chosen: str | None,
        ui: dict[str, str],
    ) -> None:
        self.clear()
        self.addItem(ui["audio_default"], None)
        for device in devices:
            self.addItem(device.title, device.name)
        if chosen is not None and self.findData(chosen) < 0:
            self.addItem(ui["audio_missing"].format(name=chosen), chosen)
        self.setCurrentIndex(0 if chosen is None else self.findData(chosen))
        self.setToolTip(self.currentText())  # It may be cut.


class Window(QWidget):
    """Changes only the overlay and the updates in `config`, the assistant the rest."""

    def __init__(
        self,
        controller: Controller,
        updates: UpdateChecker,
        config: Config,
        save: Callable[[Config], None],
        log: Path,
        first_run: bool,
    ) -> None:
        super().__init__()
        self._controller = controller
        self._updates = updates
        self._config = config
        self._save = save
        self._locale: Locale = load_locale(config.language)
        self._status = Status(State.NOT_READY)
        self._task: Task | None = Task.LOADING
        self._running = False
        self._progress: tuple[int, int] | None = None
        self._error: Exception | None = None
        self._button_unchanged = False
        self._devices = AudioDevices()
        self.overlay = Overlay(config.overlay_position, config.overlay_size)
        self.overlay.moved.connect(self._on_overlay_moved)

        self.log_window = LogWindow(log)
        self.log_window.setStyleSheet(STYLE)

        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.setWindowTitle("LMU Voice Engineer")
        self.resize(480, 720)
        self.setMinimumSize(400, 480)

        self._pages = QStackedWidget()
        self._welcome = self._create_welcome()
        self._main = self._create_main()
        self._pages.addWidget(self._welcome)
        self._pages.addWidget(self._main)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addWidget(self._pages)

        controller.status_changed.connect(self._on_status)
        controller.progress.connect(self._on_progress)
        controller.started.connect(self._on_started)
        controller.failed.connect(self._on_failed)
        controller.devices_found.connect(self._on_devices_found)
        controller.button_unchanged.connect(self._on_button_unchanged)
        controller.finished.connect(self._on_finished)
        updates.checked.connect(self._on_updates_checked)

        self._translate()
        self.overlay.set_shown(config.overlay)
        if not first_run:
            self._pages.setCurrentWidget(self._main)
            controller.start()
            # Not in the first run, when it cannot have been turned off yet.
            self._look_for_updates()

    def closeEvent(self, event: QCloseEvent) -> None:
        # The program quits when the controller has finished.
        event.accept()
        self.overlay.close()
        self.log_window.close()
        self._controller.close()

    # Building

    def _create_welcome(self) -> QWidget:
        """Asks for the language first, as its models are a long download."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addStretch()
        title = _label("title")
        title.setText("LMU Voice Engineer")
        hint = _label("muted")
        hint.setText("Выбери язык · Choose a language")
        for label in (title, hint):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)
        self.welcome_buttons = {}
        for language in LANGUAGES:
            button = QPushButton(LANGUAGE_NAMES[language])
            button.clicked.connect(
                lambda checked=False, language=language: self._choose_first_language(
                    language
                )
            )
            layout.addWidget(button)
            self.welcome_buttons[language] = button
        layout.addStretch()
        return page

    def _create_main(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self._create_status())
        layout.addWidget(self._create_update())
        layout.addWidget(self._create_activity())
        self._tabs = QTabWidget()
        self._tabs.setDocumentMode(True)
        self._tabs.tabBar().setDrawBase(False)
        self._tabs.addTab(self._create_settings(), "")
        self._tabs.addTab(self._create_commands(), "")
        layout.addWidget(self._tabs, 1)
        self.log_button = QPushButton()
        self.log_button.clicked.connect(self._show_log)
        self.version = _label("muted")
        self.version.setText(VERSION)
        footer = QHBoxLayout()
        footer.addWidget(self.log_button)
        footer.addStretch()
        footer.addWidget(self.version)
        layout.addLayout(footer)
        return page

    def _create_status(self) -> QWidget:
        card = _card()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(18)
        self.icon = StateIcon(64)
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        self.title = _label("title")
        self.detail = _label("muted")
        self.heard = _label("muted")
        self.reply = _label("")
        for label in (self.title, self.detail, self.heard, self.reply):
            texts.addWidget(label)
        texts.addStretch()
        layout.addLayout(texts, 1)
        return card

    def _create_update(self) -> QWidget:
        """Tells about a new version."""
        self._update_title = _label("heading")
        self._update_hint = _label("muted")
        self.update_open = QPushButton()
        self.update_open.clicked.connect(self._open_update)
        self.update_card = _setting(
            self._update_title, self._update_hint, [self.update_open]
        )
        return self.update_card

    def _create_activity(self) -> QWidget:
        """What is going on behind the scenes, or what has gone wrong."""
        self.activity = _card()
        layout = QVBoxLayout(self.activity)
        layout.setContentsMargins(20, 14, 20, 14)
        self.activity_text = _label("")
        self.error_text = _label("error")
        self.error_detail = _label("muted")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.retry = QPushButton()
        self.retry.clicked.connect(self._controller.start)
        for widget in (
            self.activity_text,
            self.bar,
            self.error_text,
            self.error_detail,
        ):
            layout.addWidget(widget)
        layout.addWidget(self.retry, 0, Qt.AlignmentFlag.AlignLeft)
        return self.activity

    def _create_settings(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 12, 8, 0)
        layout.setSpacing(12)

        self._button_title = _label("heading")
        self.button_text = _label("muted")
        self.button_change = QPushButton()
        # Otherwise the key that is being chosen could press it.
        self.button_change.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.button_change.clicked.connect(self._change_button)
        layout.addWidget(
            _setting(self._button_title, self.button_text, [self.button_change])
        )

        layout.addWidget(self._create_audio())

        self._language_title = _label("heading")
        self._language_hint = _label("muted")
        self.languages = {}
        group = QButtonGroup(self)
        for language in LANGUAGES:
            button = QPushButton(LANGUAGE_NAMES[language])
            button.setCheckable(True)
            button.clicked.connect(
                lambda checked=False, language=language: self._change_language(language)
            )
            group.addButton(button)
            self.languages[language] = button
        layout.addWidget(
            _setting(
                self._language_title,
                self._language_hint,
                list(self.languages.values()),
            )
        )

        self._overlay_title = _label("heading")
        self.overlay_text = _label("muted")
        self.overlay_move = QPushButton()
        self.overlay_move.clicked.connect(self._move_overlay)
        self.overlay_switch = QPushButton()
        self.overlay_switch.clicked.connect(self._switch_overlay)
        layout.addWidget(
            _setting(
                self._overlay_title,
                self.overlay_text,
                [self.overlay_move, self.overlay_switch],
            )
        )

        self._size_title = _label("heading")
        self.sizes = {}
        group = QButtonGroup(self)
        for name, size in OVERLAY_SIZES.items():
            button = QPushButton(name)
            button.setCheckable(True)
            button.clicked.connect(
                lambda checked=False, size=size: self._resize_overlay(size)
            )
            group.addButton(button)
            self.sizes[size] = button
        self.size_card = _setting(self._size_title, None, list(self.sizes.values()))
        layout.addWidget(self.size_card)

        self._updates_title = _label("heading")
        self._updates_hint = _label("muted")
        self.updates_switch = QPushButton()
        self.updates_switch.clicked.connect(self._switch_updates)
        layout.addWidget(
            _setting(self._updates_title, self._updates_hint, [self.updates_switch])
        )
        layout.addStretch()
        area = _scroll_area()
        area.setWidget(page)
        return area

    def _create_audio(self) -> QWidget:
        card = _card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)
        self._microphone_title = _label("heading")
        self.microphones = _DeviceList()
        self._speaker_title = _label("heading")
        self.speakers = _DeviceList()
        for title, devices in (
            (self._microphone_title, self.microphones),
            (self._speaker_title, self.speakers),
        ):
            # Only what the user does, unlike `currentIndexChanged`.
            devices.activated.connect(self._change_audio)
            layout.addWidget(title)
            layout.addWidget(devices)
        self._audio_hint = _label("muted")
        self.audio_update = QPushButton()
        self.audio_update.clicked.connect(self._update_audio)
        row = QHBoxLayout()
        row.addWidget(self._audio_hint, 1)
        row.addWidget(self.audio_update)
        layout.addLayout(row)
        return card

    def _create_commands(self) -> QWidget:
        self._commands = _scroll_area()
        return self._commands

    # What the user does

    def _choose_first_language(self, language: str) -> None:
        self._locale = load_locale(language)
        self._translate()
        self._pages.setCurrentWidget(self._main)
        self._controller.set_language(language)

    def _change_language(self, language: str) -> None:
        if language != self._config.language:
            self._controller.set_language(language)

    def _change_button(self) -> None:
        if self._task is Task.CHOOSING_BUTTON:
            self._controller.cancel()
        else:
            self._controller.choose_button()

    def _change_audio(self) -> None:
        chosen = self.microphones.currentData(), self.speakers.currentData()
        if chosen != (self._config.microphone, self._config.speaker):
            self._controller.set_audio(*chosen)

    def _update_audio(self) -> None:
        self._controller.set_audio(self._config.microphone, self._config.speaker)

    def _show_log(self) -> None:
        self.log_window.show()
        self.log_window.raise_()
        self.log_window.activateWindow()

    def _switch_overlay(self) -> None:
        self._config.overlay = not self._config.overlay
        self.overlay.set_shown(self._config.overlay)
        self._save_settings()

    def _move_overlay(self) -> None:
        self.overlay.set_movable(not self.overlay.movable)
        self._show_settings()

    def _resize_overlay(self, size: int) -> None:
        self._config.overlay_size = size
        self.overlay.set_size(size)
        self._save_settings()

    def _on_overlay_moved(self, x: int, y: int) -> None:
        self._config.overlay_position = (x, y)
        self._save_settings()

    def _switch_updates(self) -> None:
        self._config.check_updates = not self._config.check_updates
        self._save_settings()
        self._look_for_updates()

    def _look_for_updates(self) -> None:
        config = self._config
        if config.check_updates and is_due(config.updates_checked, time.time()):
            self._updates.start()

    def _open_update(self) -> None:
        QDesktopServices.openUrl(QUrl(release_page(self._config.newest_version)))

    def _save_settings(self) -> None:
        try:
            self._save(self._config)
        except OSError as error:
            _log.exception("Saving the settings failed")
            self._error = error
        self._refresh()

    # What the controller tells

    def _on_status(self, status: Status) -> None:
        self._status = status
        self._show_status()

    def _on_progress(self, received: int, total: int) -> None:
        # Once everything has been received, the models are being loaded.
        self._progress = (received, total) if received < total else None
        self._show_activity()

    def _on_started(self, task: Task) -> None:
        self._task = task
        self._error = None
        self._progress = None
        self._button_unchanged = False
        self._refresh()

    def _on_failed(self, error: Exception) -> None:
        self._error = error

    def _on_devices_found(self, devices: AudioDevices) -> None:
        self._devices = devices

    def _on_button_unchanged(self) -> None:
        self._button_unchanged = True

    def _on_finished(self, running: bool) -> None:
        self._task = None
        self._progress = None
        self._running = running
        self._locale = load_locale(self._config.language)
        self._translate()

    def _on_updates_checked(self, version: str | None) -> None:
        self._config.updates_checked = int(time.time())
        self._config.newest_version = version
        self._save_settings()

    # Showing it

    def _translate(self) -> None:
        ui = self._locale.ui
        self._tabs.setTabText(0, ui["settings"])
        self._tabs.setTabText(1, ui["commands"])
        self._button_title.setText(ui["button"])
        self._microphone_title.setText(ui["microphone"])
        self._speaker_title.setText(ui["speaker"])
        self._audio_hint.setText(ui["audio_hint"])
        self.audio_update.setText(ui["audio_update"])
        self._language_title.setText(ui["language"])
        self._language_hint.setText(ui["language_hint"])
        self._overlay_title.setText(ui["overlay"])
        self._size_title.setText(ui["overlay_size"])
        self._updates_title.setText(ui["updates"])
        self._updates_hint.setText(ui["updates_hint"])
        self._update_hint.setText(ui["update_hint"].format(version=VERSION))
        self.update_open.setText(ui["update_open"])
        self.retry.setText(ui["retry"])
        self.log_button.setText(ui["log"])
        self.log_window.translate(ui)
        self._commands.setWidget(_commands_page(self._locale))
        self._refresh()

    def _refresh(self) -> None:
        self._show_status()
        self._show_update()
        self._show_activity()
        self._show_settings()

    def _show_status(self) -> None:
        ui = self._locale.ui
        status = self._status
        state = status.state
        if not self._running:
            state = State.NOT_READY
            key = "starting" if self._task is Task.LOADING else "stopped"
            title, detail = ui[key], ui[f"{key}_hint"]
        else:
            problems = [
                ui[f"problem_{problem.name.lower()}"]
                for problem in Problem
                if problem in status.problems
            ]
            if self._config.push_to_talk is None:
                problems.insert(0, ui["problem_button"])
                state = State.NOT_READY
            title = ui[state.name.lower()]
            detail = ""
            if state is State.NOT_READY:
                detail = "\n".join(problems)
            elif state is State.WAITING:
                detail = ui["waiting_hint"]
        self.icon.set_state(state)
        self.overlay.set_state(state)
        self.title.setText(title)
        _set_text(self.detail, detail)
        heard = (status.heard or "").replace(UNKNOWN_WORD, "…")
        _set_text(self.heard, ui["heard"].format(text=heard) if heard else "")
        _set_text(self.reply, status.reply or "")

    def _show_update(self) -> None:
        ui, newest = self._locale.ui, self._config.newest_version
        shown = self._config.check_updates and is_newer(newest, VERSION)
        self._update_title.setText(ui["update_found"].format(version=newest))
        self.update_card.setVisible(shown)
        self.updates_switch.setText(
            ui["updates_off" if self._config.check_updates else "updates_on"]
        )

    def _show_activity(self) -> None:
        ui = self._locale.ui
        text = ""
        if self._task is Task.LOADING:
            text = ui["loading"]
            if self._progress is not None:
                received, total = self._progress
                text = ui["downloading"].format(
                    received=received // 1_000_000, total=total // 1_000_000
                )
                self.bar.setRange(0, total)
                self.bar.setValue(received)
            else:
                self.bar.setRange(0, 0)  # Moves without showing how much is left.
        _set_text(self.activity_text, text)
        self.bar.setVisible(bool(text))
        error = "" if self._error is None else ui[_error_text(self._error)]
        _set_text(self.error_text, error)
        _set_text(self.error_detail, str(self._error) if error else "")
        self.retry.setVisible(bool(error) and not self._running)
        self.activity.setVisible(bool(text or error))

    def _show_settings(self) -> None:
        ui = self._locale.ui
        choosing = self._task is Task.CHOOSING_BUTTON
        binding = self._config.push_to_talk
        if choosing:
            text, action = ui["button_press"], ui["cancel"]
        else:
            text = _describe(binding, ui)
            action = ui["button_choose" if binding is None else "button_change"]
            if self._button_unchanged:
                text += "\n" + ui["button_nothing"]
        self.button_text.setText(text)
        self.button_change.setText(action)
        self.button_change.setEnabled(self._task is None or choosing)
        for language, button in self.languages.items():
            button.setChecked(language == self._config.language)
            button.setEnabled(self._task is None)
        idle = self._task is None
        if idle:  # Keep showing the choice while it is being carried out.
            self.microphones.show_devices(
                self._devices.microphones, self._config.microphone, ui
            )
            self.speakers.show_devices(self._devices.speakers, self._config.speaker, ui)
        for widget in (self.microphones, self.speakers, self.audio_update):
            widget.setEnabled(idle)
        moving = self.overlay.movable
        self.overlay_text.setText(ui["overlay_moving" if moving else "overlay_hint"])
        self.overlay_move.setText(ui["overlay_done" if moving else "overlay_move"])
        self.overlay_move.setVisible(self._config.overlay)
        self.size_card.setVisible(self._config.overlay)
        for size, button in self.sizes.items():
            button.setChecked(size == self._config.overlay_size)
        self.overlay_switch.setText(
            ui["overlay_hide" if self._config.overlay else "overlay_show"]
        )


def _describe(binding: Binding | None, ui: dict[str, str]) -> str:
    if binding is None:
        return ui["button_none"]
    if isinstance(binding, KeyboardBinding):
        key = binding.key.replace("_", " ").title()
        return ui["button_keyboard"].format(key=key)
    return ui["button_controller"].format(button=binding.button, name=binding.name)


def _error_text(error: Exception) -> str:
    if isinstance(error, AudioDeviceError):
        return "error_audio"
    if isinstance(error, SpeechError):
        return "error_models"
    if isinstance(error, InputUnavailableError):
        return "error_input"
    if isinstance(error, OSError):
        return "error_file"
    return "error_unexpected"


def _commands_page(locale: Locale) -> QWidget:
    page = QWidget()
    page.setObjectName("page")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 12, 8, 0)
    layout.setSpacing(8)
    hint = _label("muted")
    hint.setText(locale.ui["commands_hint"])
    layout.addWidget(hint)
    for example in locale.examples:
        card = _card()
        texts = QVBoxLayout(card)
        texts.setContentsMargins(16, 10, 16, 10)
        texts.setSpacing(2)
        phrase = _label("heading")
        phrase.setText(example.phrase[0].upper() + example.phrase[1:])
        meaning = _label("muted")
        meaning.setText(example.meaning)
        texts.addWidget(phrase)
        texts.addWidget(meaning)
        layout.addWidget(card)
    layout.addStretch()
    return page


def _setting(title: QLabel, text: QLabel | None, buttons: list[QPushButton]) -> QWidget:
    card = _card()
    layout = QHBoxLayout(card)
    layout.setContentsMargins(20, 16, 20, 16)
    texts = QVBoxLayout()
    texts.setSpacing(4)
    texts.addWidget(title)
    if text is not None:
        texts.addWidget(text)
    layout.addLayout(texts, 1)
    for button in buttons:
        layout.addWidget(button)
    return card


def _scroll_area() -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return area


def _card() -> QFrame:
    card = QFrame()
    card.setObjectName("card")
    return card


def _label(name: str) -> QLabel:
    label = QLabel()
    label.setObjectName(name)
    label.setWordWrap(True)
    # Names of controllers and errors come from outside.
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _set_text(label: QLabel, text: str) -> None:
    label.setText(text)
    label.setVisible(bool(text))
