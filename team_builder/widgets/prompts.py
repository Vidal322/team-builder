"""Confirmation dialogs with explicit Portuguese labels.

Qt's standard buttons take their text from the `qtbase` translation catalogue,
which ships no European Portuguese variant — using them leaves "Save" / "Cancel"
in English inside a Portuguese UI, and whether they are translated at all
depends on what a packaged build happens to bundle. Spelling the labels out
here keeps the wording fixed everywhere.
"""

from __future__ import annotations

from PySide6.QtWidgets import QInputDialog, QMessageBox

from ..style import set_button_kind

SAVE = "save"
DISCARD = "discard"
CANCEL = "cancel"


def _box(parent, title: str, text: str) -> QMessageBox:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    return box


def ask_save_discard_cancel(parent, title: str, text: str) -> str:
    """Returns SAVE, DISCARD or CANCEL. Dismissing the dialog counts as CANCEL."""
    box = _box(parent, title, text)

    save = box.addButton("Guardar", QMessageBox.ButtonRole.AcceptRole)
    discard = box.addButton("Descartar", QMessageBox.ButtonRole.DestructiveRole)
    cancel = box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
    set_button_kind(save, "indigo")
    set_button_kind(discard, "red")
    set_button_kind(cancel, "light")

    box.setDefaultButton(save)
    box.setEscapeButton(cancel)
    box.exec()

    clicked = box.clickedButton()
    if clicked is save:
        return SAVE
    if clicked is discard:
        return DISCARD
    return CANCEL


def ask_text(parent, title: str, label: str, text: str = "") -> str | None:
    """Asks for a single line of text. Returns None if the user cancels."""
    dialog = QInputDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setTextValue(text)
    dialog.setOkButtonText("Confirmar")
    dialog.setCancelButtonText("Cancelar")

    if not dialog.exec():
        return None
    return dialog.textValue()


def ask_yes_no(parent, title: str, text: str, dangerous: bool = False) -> bool:
    """Confirms an action. `dangerous` colours the confirm button red and keeps
    the safe answer as the default."""
    box = _box(parent, title, text)

    yes = box.addButton("Sim", QMessageBox.ButtonRole.YesRole)
    no = box.addButton("Não", QMessageBox.ButtonRole.NoRole)
    set_button_kind(yes, "red" if dangerous else "indigo")
    set_button_kind(no, "light")

    box.setDefaultButton(no)
    box.setEscapeButton(no)
    box.exec()

    return box.clickedButton() is yes
