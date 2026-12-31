"""Messages shown when the main window cannot be."""

from pathlib import Path

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QMessageBox

from ..locales import load_locale
from .application import NAME, get_application


def ask_to_reset_settings(error: Exception) -> bool:
    ui = _texts()
    box = _message(QMessageBox.Icon.Warning, ui["settings_broken"], str(error))
    reset = box.addButton(ui["settings_reset"], QMessageBox.ButtonRole.AcceptRole)
    close = box.addButton(ui["close"], QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(close)
    box.setEscapeButton(close)
    box.exec()
    return box.clickedButton() is reset


def show_failure(error: Exception, log: Path) -> None:
    ui = _texts()
    details = f"{type(error).__name__}: {error}\n\n{ui['log']}: {log}"
    box = _message(QMessageBox.Icon.Critical, ui["start_failed"], details)
    box.addButton(ui["close"], QMessageBox.ButtonRole.RejectRole)
    box.exec()


def show_already_running(language: str) -> None:
    text = load_locale(language).ui["already_running"]
    QMessageBox.information(None, NAME, text)


def _message(icon: QMessageBox.Icon, text: str, details: str) -> QMessageBox:
    get_application()
    box = QMessageBox(icon, NAME, text)
    box.setInformativeText(details)
    return box


def _texts() -> dict[str, str]:
    # The chosen language may be unknown: it is in the settings.
    russian = QLocale.system().language() == QLocale.Language.Russian
    return load_locale("ru" if russian else "en").ui
