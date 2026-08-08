"""The camaratas panel: what the roster's camaratas are, and what they mean.

Deliberately not a drop target and deliberately without a single control that
changes anything. The app never assigns a camarata — this panel only reports
what the user typed or imported. It is also the legend for the card colours:
the shade ramp encodes a camarata's place in its gender's age order, and a ramp
without a key is decoration.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..camaratas import MIXED, Camarata, count_by_gender
from ..shading import Shade, mixed_shade

SWATCH = 14


class CamarataRow(QWidget):
    """One camarata: its colour, its name, and what is in it."""

    def __init__(self, camarata: Camarata, shade: Shade, parent=None):
        super().__init__(parent)

        swatch = QFrame()
        swatch.setFixedSize(SWATCH, SWATCH)
        swatch.setStyleSheet(
            f"background: {shade.background}; border: 1px "
            f"{'dashed' if shade.dashed else 'solid'} {shade.border}; border-radius: 3px;"
        )

        name = QLabel(f"{camarata.glyph} {camarata.name}")
        name.setObjectName("camarataName")

        meta = QLabel(f"{camarata.size_label} · {camarata.age_label}")
        meta.setObjectName("camarataMeta")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(swatch)
        layout.addWidget(name)
        layout.addStretch(1)
        layout.addWidget(meta)

        if camarata.is_mixed:
            self.setToolTip(
                f'A camarata "{camarata.name}" tem rapazes e raparigas. '
                "Enquanto assim for, fica fora da ordem por idade e os seus "
                "cartões não são coloridos por camarata."
            )


class CamarataPanel(QFrame):
    """The list of camaratas, girls first, then boys, then any mixed ones."""

    collapsed_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("camaratasPanel")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self._collapsed = False
        self._camaratas: list[Camarata] = []

        self._title = QLabel("Camaratas")
        self._title.setObjectName("panelTitle")

        # A roster with a fault in it says so on the heading, so the fault is
        # visible even with the panel collapsed on a short window.
        self._warning = QLabel()
        self._warning.setObjectName("camarataWarning")
        self._warning.hide()

        self._toggle = QToolButton()
        self._toggle.setProperty("flat", "true")
        self._toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle.setText("▾")
        self._toggle.setToolTip("Recolher")
        self._toggle.clicked.connect(lambda: self.set_collapsed(not self._collapsed))

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        header.addWidget(self._title)
        header.addWidget(self._warning)
        header.addStretch(1)
        header.addWidget(self._toggle)

        self._body = QWidget()
        self._rows = QVBoxLayout(self._body)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(6)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(self._body)

    # -- collapsing -------------------------------------------------------

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool, notify: bool = True) -> None:
        self._collapsed = collapsed
        self._body.setVisible(not collapsed)
        self._toggle.setText("▸" if collapsed else "▾")
        self._toggle.setToolTip("Mostrar as camaratas" if collapsed else "Recolher")
        if notify:
            self.collapsed_changed.emit(collapsed)

    # -- contents ---------------------------------------------------------

    @property
    def camaratas(self) -> list[Camarata]:
        return self._camaratas

    def camarata_names(self) -> list[str]:
        return [camarata.name for camarata in self._camaratas]

    def set_camaratas(self, camaratas: list[Camarata], shades: dict[str, Shade]) -> None:
        self._camaratas = camaratas
        self._title.setText(f"Camaratas ({len(camaratas)})")

        counts = count_by_gender(camaratas)
        mixed = counts.get(MIXED, 0)
        self._warning.setVisible(bool(mixed))
        if mixed:
            self._warning.setText(f"⚠ {mixed}")
            self._warning.setToolTip(
                f"{mixed} camarata{'' if mixed == 1 else 's'} com rapazes e raparigas."
            )

        self._clear()
        if not camaratas:
            empty = QLabel("Sem camaratas — nenhum participante tem camarata indicada.")
            empty.setObjectName("camarataMeta")
            empty.setWordWrap(True)
            self._rows.addWidget(empty)
            return

        for camarata in camaratas:
            shade = shades.get(camarata.name)
            if shade is None or shade.dashed:
                # A mixed camarata has no colour of its own; its swatch borrows
                # the neutral one so the row still reads as an entry.
                shade = mixed_shade("")
            self._rows.addWidget(CamarataRow(camarata, shade))

    def _clear(self) -> None:
        while self._rows.count():
            item = self._rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
