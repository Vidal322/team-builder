"""Sidebar listing participants that belong to no team, grouped by room."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout

from ..grouping import group_by_room
from ..models import Participant
from ..shading import Shade
from .drop_frame import ParticipantDropFrame
from .participant_list import ParticipantListWidget


class UnassignedPanel(ParticipantDropFrame):
    """Dropping a participant here takes them out of whatever team they're in."""

    toggle_problematic = Signal(str)
    edit_conflicts = Signal(str)
    edit_friends = Signal(str)
    edit_nickname = Signal(str)
    remove_participant = Signal(str)
    add_requested = Signal()

    def __init__(self, add_form=None, parent=None):
        super().__init__(parent)
        self.setObjectName("unassignedPanel")

        self._title = QLabel("Não Atribuídos")
        self._title.setObjectName("panelTitle")

        # Adding someone puts them in this list, so the control that does it
        # lives on this list — not in the toolbar across the window.
        self.add_button = QToolButton()
        self.add_button.setProperty("flat", "true")
        self.add_button.setText("＋")  # fullwidth: the ASCII "+" reads as a typo at this size
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.setToolTip("Adicionar participante (Ctrl+Shift+N)")
        self.add_button.clicked.connect(self.add_requested)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self._title)
        header.addStretch(1)
        header.addWidget(self.add_button)

        self.list = ParticipantListWidget(autosize=False)
        self.list.hover_changed.connect(self.set_hover)
        self.list.participant_dropped.connect(self.participant_dropped)
        self.list.toggle_problematic.connect(self.toggle_problematic)
        self.list.edit_conflicts.connect(self.edit_conflicts)
        self.list.edit_friends.connect(self.edit_friends)
        self.list.edit_nickname.connect(self.edit_nickname)
        self.list.remove_participant.connect(self.remove_participant)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        layout.addLayout(header)
        if add_form is not None:
            layout.addWidget(add_form)
        layout.addWidget(self.list)

    def set_shades(self, shades: dict[str, Shade]) -> None:
        self.list.set_shades(shades)

    def set_conflicting(self, ids: set[str]) -> None:
        # Always empty in practice — nobody here is on a team — but the panel
        # takes it anyway so it stays interchangeable with the board.
        self.list.set_conflicting(ids)

    def set_befriended(self, ids: set[str]) -> None:
        # Empty for the same reason as the conflicts above: a mark is about
        # sharing a team, and nobody in this list is on one.
        self.list.set_befriended(ids)

    def set_show_nicknames(self, show: bool) -> None:
        self.list.set_show_nicknames(show)

    def set_participants(
        self, participants: list[Participant], total: int | None = None
    ) -> None:
        """`participants` is what to show. `total` is how many there would be
        without a search running — given, the heading counts both, so a list cut
        down to two of twelve says so rather than looking like the pool emptied.

        This panel filters where the board fades: it is a flat lookup list, so
        the people who don't match are noise, not context. The window hands the
        filtered list down, which means a camarata with no hits loses its header
        too instead of leaving an empty heading behind.
        """
        count = len(participants)
        shown = f"{count} de {total}" if total is not None and total != count else f"{count}"
        self._title.setText(f"Não Atribuídos ({shown})")
        self.list.set_groups(group_by_room(participants))
