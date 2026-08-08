"""A segmented control: several options sharing one control, one of them picked.

Qt has no such widget. This is the usual construction — checkable buttons in an
exclusive QButtonGroup — with the segment look supplied by the stylesheet.

It exists so that picking *how* to generate teams costs no toolbar buttons. The
alternative the app used to have was one button per mode, which read as two
unrelated actions rather than one choice.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QWidget


class SegmentedControl(QWidget):
    """Options are `(value, label)` pairs; `changed` carries the chosen value."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)

        for index, (value, label) in enumerate(options):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setProperty("segment", "true")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setChecked(index == 0)

            self._group.addButton(button)
            layout.addWidget(button)
            self._buttons[value] = button

            # Only a real click emits. `set_value` stays silent so that syncing
            # this control from the menu can't bounce back and re-enter.
            button.clicked.connect(lambda _checked, v=value: self.changed.emit(v))

    def value(self) -> str:
        for value, button in self._buttons.items():
            if button.isChecked():
                return value
        return next(iter(self._buttons))

    def set_value(self, value: str) -> None:
        """Moves the selection without emitting `changed`."""
        button = self._buttons.get(value)
        if button is not None and not button.isChecked():
            button.setChecked(True)
