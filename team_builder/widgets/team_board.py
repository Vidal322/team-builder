"""The grid of team cards."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..models import Team
from ..shading import Shade
from .drop_frame import ParticipantDropFrame
from .inline_edit import NameEditor
from .participant_list import ParticipantListWidget

COLUMNS = 3


class TeamNameLabel(QLabel):
    """The team's name. Double-clicking it, or its menu, starts a rename."""

    edit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("teamName")
        self.setToolTip("Duplo-clique para renomear a equipa")

    def mouseDoubleClickEvent(self, event) -> None:
        self.edit_requested.emit()

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        rename = menu.addAction("Renomear")
        if menu.exec(event.globalPos()) is rename:
            self.edit_requested.emit()


class TeamCard(ParticipantDropFrame):
    """One team: name, member count, average age, and its members."""

    toggle_problematic = Signal(str)
    edit_conflicts = Signal(str)
    edit_friends = Signal(str)
    edit_nickname = Signal(str)
    remove_participant = Signal(str)
    renamed = Signal(str, str)  # team id, new name
    name_rejected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("teamCard")
        self.team_id: str = ""
        self._name_error = lambda team_id, name: None

        self.name_label = TeamNameLabel()
        self.name_label.edit_requested.connect(self.start_rename)

        self.name_editor = NameEditor(lambda name: self._name_error(self.team_id, name))
        self.name_editor.setObjectName("teamNameEditor")
        self.name_editor.hide()
        self.name_editor.rejected.connect(self.name_rejected)
        self.name_editor.cancelled.connect(self._end_rename)
        self.name_editor.returnPressed.connect(self._commit_rename)

        self.meta_label = QLabel()
        self.meta_label.setObjectName("teamMeta")

        self.list = ParticipantListWidget(autosize=True)
        self.list.hover_changed.connect(self.set_hover)
        self.list.participant_dropped.connect(self.participant_dropped)
        self.list.toggle_problematic.connect(self.toggle_problematic)
        self.list.edit_conflicts.connect(self.edit_conflicts)
        self.list.edit_friends.connect(self.edit_friends)
        self.list.edit_nickname.connect(self.edit_nickname)
        self.list.remove_participant.connect(self.remove_participant)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        layout.addWidget(self.name_label)
        layout.addWidget(self.name_editor)
        layout.addWidget(self.meta_label)
        layout.addWidget(self.list)
        layout.addStretch(1)  # keep the contents packed against the top of the card

    # -- renaming ---------------------------------------------------------

    def set_name_validator(self, error) -> None:
        """`error(team_id, name)` returns a complaint, or None if the name is fine."""
        self._name_error = error

    def start_rename(self) -> None:
        self.name_editor.setText(self.name_label.text())
        self.name_label.hide()
        self.name_editor.show()
        self.name_editor.setFocus()
        self.name_editor.selectAll()

    def _commit_rename(self) -> None:
        # Qt withholds returnPressed until the name is one the validator accepts.
        name = self.name_editor.text().strip()
        self._end_rename()
        self.renamed.emit(self.team_id, name)

    def _end_rename(self) -> None:
        if not self.name_editor.isVisible():
            return
        self.name_editor.hide()
        self.name_label.show()

    @property
    def renaming(self) -> bool:
        return self.name_editor.isVisible()

    def set_shades(self, shades: dict[str, Shade]) -> None:
        self.list.set_shades(shades)

    def set_conflicting(self, ids: set[str]) -> None:
        self.list.set_conflicting(ids)

    def set_befriended(self, ids: set[str]) -> None:
        self.list.set_befriended(ids)

    def set_search(self, matched: set[str], active: bool) -> None:
        self.list.set_search(matched, active)

    def set_show_nicknames(self, show: bool) -> None:
        self.list.set_show_nicknames(show)

    def set_team(self, team: Team) -> None:
        self.team_id = team.id
        count = len(team.participants)
        # A render mid-rename must not pull the name out from under the editor.
        if not self.renaming:
            self.name_label.setText(team.name)

        meta = f"{count} participante{'' if count == 1 else 's'}"
        if team.average_age is not None:
            meta += f"   ·   Idade Média: {team.average_age}"
        self.meta_label.setText(meta)

        self.list.set_participants(team.participants)


class TeamBoard(QWidget):
    """Lays the team cards out in a grid, three across like the web version."""

    participant_dropped = Signal(str, str)  # team id, participant id
    toggle_problematic = Signal(str)
    edit_conflicts = Signal(str)
    edit_friends = Signal(str)
    edit_nickname = Signal(str)
    remove_participant = Signal(str)
    team_renamed = Signal(str, str)  # team id, new name
    name_rejected = Signal(str)
    sort_requested = Signal()

    # Sort direction to the chip's label. The arrow is the whole affordance, so
    # it says which way the list currently runs, not which way clicking will turn it.
    SORT_LABELS = {None: "Idade ⇅", "asc": "Idade ↑", "desc": "Idade ↓"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("teamBoard")
        self._cards: list[TeamCard] = []
        self._shades: dict[str, Shade] = {}
        self._conflicting: set[str] = set()
        self._befriended: set[str] = set()
        self._search: tuple[set[str], bool] = (set(), False)
        self._show_nicknames = False
        self._name_error = lambda team_id, name: None

        title = QLabel("Equipas")
        title.setObjectName("panelTitle")

        # Sorting is a property of this view, so its control belongs on the view
        # rather than in the toolbar next to the actions that change the teams.
        self.sort_button = QToolButton()
        self.sort_button.setProperty("flat", "true")
        self.sort_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sort_button.setToolTip(
            "Ordenar os participantes por idade dentro de cada equipa"
        )
        self.sort_button.setText(self.SORT_LABELS[None])
        self.sort_button.clicked.connect(self.sort_requested)
        self.sort_button.hide()

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.sort_button)

        self._layout = QGridLayout()
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(16)
        for column in range(COLUMNS):
            self._layout.setColumnStretch(column, 1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        outer.addLayout(header)
        outer.addLayout(self._layout, 1)

    def set_sort_direction(self, direction: str | None, enabled: bool) -> None:
        """Shown only once there are teams to sort."""
        self.sort_button.setVisible(enabled)
        self.sort_button.setText(self.SORT_LABELS[direction])

    def set_name_validator(self, error) -> None:
        """Passed on to every card, including ones added later."""
        self._name_error = error
        for card in self._cards:
            card.set_name_validator(error)

    def set_shades(self, shades: dict[str, Shade]) -> None:
        """Passed on to every card, including ones added later."""
        self._shades = shades
        for card in self._cards:
            card.set_shades(shades)

    def set_conflicting(self, ids: set[str]) -> None:
        """Passed on to every card, including ones added later."""
        self._conflicting = ids
        for card in self._cards:
            card.set_conflicting(ids)

    def set_befriended(self, ids: set[str]) -> None:
        """Passed on to every card, including ones added later."""
        self._befriended = ids
        for card in self._cards:
            card.set_befriended(ids)

    def set_search(self, matched: set[str], active: bool) -> None:
        """Passed on to every card, including ones added later. The team cards
        themselves never fade — which team a hit landed in is the answer the
        search was asked for, so its name and count stay legible."""
        self._search = (matched, active)
        for card in self._cards:
            card.set_search(matched, active)

    def set_show_nicknames(self, show: bool) -> None:
        """Passed on to every card, including ones added later."""
        self._show_nicknames = show
        for card in self._cards:
            card.set_show_nicknames(show)

    def set_teams(self, teams: list[Team]) -> None:
        self._resize_to(len(teams))
        for card, team in zip(self._cards, teams):
            card.set_team(team)

    def _resize_to(self, count: int) -> None:
        """Adds or removes cards so there are exactly `count` of them. Cards are
        reused across renders — rebuilding them mid-drop would delete the widget
        currently handling the event."""
        while len(self._cards) > count:
            card = self._cards.pop()
            self._layout.removeWidget(card)
            card.setParent(None)
            card.deleteLater()

        while len(self._cards) < count:
            card = TeamCard(self)
            card.set_name_validator(self._name_error)
            card.set_shades(self._shades)
            card.set_conflicting(self._conflicting)
            card.set_befriended(self._befriended)
            card.set_search(*self._search)
            card.set_show_nicknames(self._show_nicknames)
            card.toggle_problematic.connect(self.toggle_problematic)
            card.edit_conflicts.connect(self.edit_conflicts)
            card.edit_friends.connect(self.edit_friends)
            card.edit_nickname.connect(self.edit_nickname)
            card.remove_participant.connect(self.remove_participant)
            card.renamed.connect(self.team_renamed)
            card.name_rejected.connect(self.name_rejected)
            # Reads the card's team id at drop time, so reused cards stay correct.
            card.participant_dropped.connect(
                lambda participant_id, card=card: self.participant_dropped.emit(
                    card.team_id, participant_id
                )
            )
            index = len(self._cards)
            self._layout.addWidget(card, index // COLUMNS, index % COLUMNS)
            self._cards.append(card)

        # A stretch row below the last card keeps cards at their natural height
        # instead of stretching them to fill the scroll area.
        used_rows = -(-count // COLUMNS)
        for row in range(used_rows + 2):
            self._layout.setRowStretch(row, 0)
        self._layout.setRowStretch(used_rows, 1)
