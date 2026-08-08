"""Picking who a participant is paired with — conflicts, or brothers and friends.

A checkbox list rather than a pair of "add" and "remove" actions: either relation
is a set, and the honest way to edit a set is to show all of it at once. The user
sees who is already ticked, changes what they want, and confirms — there is no
intermediate state where half an edit has been applied.

One dialog for both relations: they differ in nothing but their wording, and two
copies of a filtered checkbox list would only drift apart. The wording is passed
in rather than switched on inside, so the caller reads as what it does.

Labels are spelled out for the same reason as in `prompts.py`: Qt ships no
European Portuguese catalogue, so standard buttons would come out in English.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..models import Participant
from ..style import set_button_kind

ROLE_ID = Qt.ItemDataRole.UserRole


class PairDialog(QDialog):
    """Ticks the people `participant` is paired with under one relation."""

    def __init__(
        self,
        parent,
        participant: Participant,
        others: list[Participant],
        selected: set[str],
        title: str,
        heading: str,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(360)

        heading_label = QLabel(heading)
        heading_label.setWordWrap(True)

        # A camp roster runs to a few dozen people, which is more than a
        # checkbox list can be scanned at. Filtering costs one line each way.
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filtrar…")
        self.filter.textChanged.connect(self._apply_filter)

        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        # Alphabetical, not roster order: the name is what the user is looking
        # for, and roster order is an accident of how people were added.
        for other in sorted(others, key=lambda p: p.name.lower()):
            item = QListWidgetItem(f"{other.name} ({other.label})")
            item.setData(ROLE_ID, other.id)
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(
                Qt.CheckState.Checked
                if other.id in selected
                else Qt.CheckState.Unchecked
            )
            self.list.addItem(item)

        confirm = QPushButton("Confirmar")
        confirm.setDefault(True)
        confirm.clicked.connect(self.accept)
        set_button_kind(confirm, "indigo")

        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        set_button_kind(cancel, "light")

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(confirm)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(heading_label)
        layout.addWidget(self.filter)
        layout.addWidget(self.list)
        layout.addLayout(buttons)

    def _apply_filter(self, text: str) -> None:
        """Hides rows rather than rebuilding the list, so a tick survives typing."""
        needle = text.strip().lower()
        for row in range(self.list.count()):
            item = self.list.item(row)
            self.list.setRowHidden(row, bool(needle) and needle not in item.text().lower())

    def selected_ids(self) -> set[str]:
        """Every ticked id, including ones currently hidden by the filter."""
        return {
            self.list.item(row).data(ROLE_ID)
            for row in range(self.list.count())
            if self.list.item(row).checkState() == Qt.CheckState.Checked
        }


def _pick(
    parent,
    participant: Participant,
    others: list[Participant],
    selected: set[str],
    title: str,
    heading: str,
) -> set[str] | None:
    dialog = PairDialog(parent, participant, others, selected, title, heading)
    if not dialog.exec():
        return None
    return dialog.selected_ids()


def pick_conflicts(
    parent,
    participant: Participant,
    others: list[Participant],
    selected: set[str],
) -> set[str] | None:
    """The chosen partner ids, or None if the user cancelled.

    A module-level function like the helpers in `prompts.py`, so callers never
    hold a dialog and tests can replace the whole interaction with one stub.
    """
    return _pick(
        parent,
        participant,
        others,
        selected,
        "Conflitos",
        "Participantes que não devem ficar na mesma equipa que "
        f"{participant.name}:",
    )


def pick_friends(
    parent,
    participant: Participant,
    others: list[Participant],
    selected: set[str],
) -> set[str] | None:
    """The chosen partner ids, or None if the user cancelled.

    The heading says what the mark does and does not do: the draw ignores these
    pairs, so someone expecting it to keep brothers together learns otherwise
    here rather than from a board that didn't.
    """
    return _pick(
        parent,
        participant,
        others,
        selected,
        "Irmãos e amigos",
        f"Irmãos e amigos de {participant.name}. O sorteio não os junta — "
        "a marca azul só assinala quando ficam na mesma equipa:",
    )
