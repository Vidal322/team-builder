"""A panel that accepts participant drops anywhere on its surface."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame

from .participant_list import PARTICIPANT_MIME


class ParticipantDropFrame(QFrame):
    """Base for the team card and the unassigned panel.

    The inner list is a drop target on its own, but a card is mostly padding and
    headings — accepting drops on the whole frame means a drop never falls
    through a gap. The `hover` property drives the highlight in the stylesheet.
    """

    participant_dropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.set_hover(False)

    def set_hover(self, hovered: bool) -> None:
        if self.property("hover") == ("true" if hovered else "false"):
            return
        self.setProperty("hover", "true" if hovered else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(PARTICIPANT_MIME):
            event.acceptProposedAction()
            self.set_hover(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(PARTICIPANT_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.set_hover(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self.set_hover(False)
        if not event.mimeData().hasFormat(PARTICIPANT_MIME):
            event.ignore()
            return

        participant_id = bytes(event.mimeData().data(PARTICIPANT_MIME)).decode()
        event.acceptProposedAction()
        self.participant_dropped.emit(participant_id)
