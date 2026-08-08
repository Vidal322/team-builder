"""The in-place rename shared by the camps sidebar and the team cards.

Both renames work the same way, and deliberately so: type over the name, and a
name the app would refuse simply never commits. The editor turns red and says
why instead of accepting the text and reverting it a moment later, which reads
as the app losing your input.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QLineEdit


class NameValidator(QValidator):
    """Keeps a name the app would refuse out of the "acceptable" state.

    `Intermediate` rather than `Invalid`: a rejected name must still be typeable
    on the way to a good one — "Equipa 1" may be taken, but "Equipa 10" is not,
    and you have to type the first to reach the second. Qt refuses to commit an
    editor whose input is not acceptable, and that is what blocks the rename.
    """

    def __init__(self, error, parent=None):
        super().__init__(parent)
        self._error = error
        self.message: str | None = None

    def validate(self, text: str, position: int):
        self.message = self._error(text)
        state = (
            QValidator.State.Acceptable if self.message is None else QValidator.State.Intermediate
        )
        return state, text, position


class NameEditor(QLineEdit):
    """A line edit that shows, as you type, whether the name would be accepted.

    Committing is left to whoever created it: item views drive their editors
    through the delegate, while a card watches `returnPressed` — which Qt only
    emits once the input is acceptable.
    """

    cancelled = Signal()
    rejected = Signal(str)

    def __init__(self, error, parent=None):
        super().__init__(parent)
        self.setValidator(NameValidator(error, self))
        self.textChanged.connect(self._show_validity)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        # Still passed on: inside an item view it is Qt's eventFilter, not this
        # widget, that closes the editor.
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        # `editingFinished` is no use here: Qt withholds it while the input is
        # unacceptable, which is exactly when an abandoned editor must still close.
        super().focusOutEvent(event)
        self.cancelled.emit()

    def _show_validity(self) -> None:
        message = self.validator().message
        self.setProperty("invalid", "true" if message else "false")
        self.setToolTip(message or "")
        self.style().unpolish(self)
        self.style().polish(self)
        if message:
            self.rejected.emit(message)
