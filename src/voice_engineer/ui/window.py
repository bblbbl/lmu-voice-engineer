"""The main window: the state, the settings and the list of commands."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..input.bindings import Binding, KeyboardBinding
from ..input.devices import InputUnavailableError
from ..locales import LANGUAGES, Locale, load_locale
from ..speech.audio import UNKNOWN_WORD, SpeechError
from ..status import Problem, State, Status
from .controller import Controller, Task
from .icons import StateIcon, state_icon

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
QTabWidget::pane { border: none; }
QTabBar { background: #14171c; }
QTabBar::tab {
    background: transparent; color: #9aa3af; padding: 10px 4px; margin-right: 20px;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected { color: #e8eaed; border-bottom-color: #ffb000; }
QProgressBar { background: #2b313c; border: none; border-radius: 3px; }
QProgressBar::chunk { background: #ffb000; border-radius: 3px; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #3a4250; border-radius: 4px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


class Window(QWidget):
    """`config` is changed by the assistant; the window only reads it."""

    def __init__(self, controller: Controller, config: Config, first_run: bool) -> None:
        super().__init__()
        self._controller = controller
        self._config = config
        self._locale: Locale = load_locale(config.language)
        self._status = Status(State.NOT_READY)
        self._task: Task | None = Task.LOADING
        self._running = False
        self._progress: tuple[int, int] | None = None
        self._error: Exception | None = None
        self._button_unchanged = False

        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.setWindowTitle("Voice Engineer")
        self.setWindowIcon(state_icon(State.LISTENING))
        self.resize(480, 640)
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
        controller.button_unchanged.connect(self._on_button_unchanged)
        controller.finished.connect(self._on_finished)

        self._translate()
        if not first_run:
            self._pages.setCurrentWidget(self._main)
            controller.start()

    def closeEvent(self, event: QCloseEvent) -> None:
        # The program quits when the controller has finished.
        event.accept()
        self._controller.close()

    # Building

    def _create_welcome(self) -> QWidget:
        """Asks for the language first, as its models are a long download."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addStretch()
        title = _label("title")
        title.setText("Voice Engineer")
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
        layout.addWidget(self._create_activity())
        self._tabs = QTabWidget()
        self._tabs.setDocumentMode(True)
        self._tabs.tabBar().setDrawBase(False)
        self._tabs.addTab(self._create_settings(), "")
        self._tabs.addTab(self._create_commands(), "")
        layout.addWidget(self._tabs, 1)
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
        layout.setContentsMargins(0, 12, 0, 0)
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
        layout.addStretch()
        return page

    def _create_commands(self) -> QWidget:
        self._commands = QScrollArea()
        self._commands.setWidgetResizable(True)
        self._commands.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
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

    def _on_button_unchanged(self) -> None:
        self._button_unchanged = True

    def _on_finished(self, running: bool) -> None:
        self._task = None
        self._progress = None
        self._running = running
        self._locale = load_locale(self._config.language)
        self._translate()

    # Showing it

    def _translate(self) -> None:
        ui = self._locale.ui
        self._tabs.setTabText(0, ui["settings"])
        self._tabs.setTabText(1, ui["commands"])
        self._button_title.setText(ui["button"])
        self._language_title.setText(ui["language"])
        self._language_hint.setText(ui["language_hint"])
        self.retry.setText(ui["retry"])
        self._commands.setWidget(_commands_page(self._locale))
        self._refresh()

    def _refresh(self) -> None:
        self._show_status()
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
        self.title.setText(title)
        _set_text(self.detail, detail)
        heard = (status.heard or "").replace(UNKNOWN_WORD, "…")
        _set_text(self.heard, ui["heard"].format(text=heard) if heard else "")
        _set_text(self.reply, status.reply or "")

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


def _describe(binding: Binding | None, ui: dict[str, str]) -> str:
    if binding is None:
        return ui["button_none"]
    if isinstance(binding, KeyboardBinding):
        key = binding.key.replace("_", " ").title()
        return ui["button_keyboard"].format(key=key)
    return ui["button_controller"].format(button=binding.button, name=binding.name)


def _error_text(error: Exception) -> str:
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


def _setting(title: QLabel, text: QLabel, buttons: list[QPushButton]) -> QWidget:
    card = _card()
    layout = QHBoxLayout(card)
    layout.setContentsMargins(20, 16, 20, 16)
    texts = QVBoxLayout()
    texts.setSpacing(4)
    texts.addWidget(title)
    texts.addWidget(text)
    layout.addLayout(texts, 1)
    for button in buttons:
        layout.addWidget(button)
    return card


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
