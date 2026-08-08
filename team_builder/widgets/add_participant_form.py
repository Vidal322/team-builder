"""Inline form for adding a participant by hand."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..models import Participant

DEFAULT_AGE = 10


class AddParticipantForm(QFrame):
    submitted = Signal(Participant)
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("addForm")

        self.name_input = QLineEdit()

        # Optional: left empty, the participant shows as first + last name.
        self.nickname_input = QLineEdit()
        self.nickname_input.setPlaceholderText("Opcional")

        self.room_input = QLineEdit()

        self.age_input = QSpinBox()
        self.age_input.setRange(0, 120)
        self.age_input.setValue(DEFAULT_AGE)

        self.gender_input = QComboBox()
        self.gender_input.addItem("Masculino", "male")
        self.gender_input.addItem("Feminino", "female")

        add_button = QPushButton("Adicionar")
        add_button.setProperty("kind", "indigo")
        add_button.setDefault(True)
        add_button.clicked.connect(self._submit)

        cancel_button = QPushButton("Cancelar")
        cancel_button.setProperty("kind", "light")
        cancel_button.clicked.connect(self._cancel)

        # Camarata and Idade are both short, so they share a row; everything else
        # stacks, because this form now lives in the unassigned sidebar.
        pair = QHBoxLayout()
        pair.setSpacing(8)
        pair.addLayout(self._field("Camarata", self.room_input))
        pair.addLayout(self._field("Idade", self.age_input))

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(add_button)
        buttons.addWidget(cancel_button)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        layout.addLayout(self._field("Nome", self.name_input))
        layout.addLayout(self._field("Alcunha", self.nickname_input))
        layout.addLayout(pair)
        layout.addLayout(self._field("Género", self.gender_input))
        layout.addLayout(buttons)

        self.name_input.returnPressed.connect(self._submit)
        self.nickname_input.returnPressed.connect(self._submit)
        self.room_input.returnPressed.connect(self._submit)

    @staticmethod
    def _field(label_text: str, widget) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(4)
        column.addWidget(QLabel(label_text))
        column.addWidget(widget)
        return column

    def reset(self) -> None:
        self.name_input.clear()
        self.nickname_input.clear()
        self.room_input.clear()
        self.age_input.setValue(DEFAULT_AGE)
        self.gender_input.setCurrentIndex(0)

    def focus_first_field(self) -> None:
        self.name_input.setFocus()

    def _submit(self) -> None:
        name = self.name_input.text().strip()
        room = self.room_input.text().strip()

        if not name or not room:
            QMessageBox.warning(self, "Dados incompletos", "Preencha o nome e a camarata.")
            return

        self.submitted.emit(
            Participant(
                name=name,
                nickname=self.nickname_input.text().strip(),
                room=room,
                gender=self.gender_input.currentData(),
                age=self.age_input.value(),
            )
        )
        self.reset()

    def _cancel(self) -> None:
        self.reset()
        self.cancelled.emit()
