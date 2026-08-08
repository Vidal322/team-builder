"""Left sidebar: every camp, its saved team arrangements, and the actions on them.

Replaces the old top camp bar. Left-click still means "open this" — a camp or one
of its saved arrangements — so switching stays a single click. Renaming and
deleting are one level down, in a menu opened by right-clicking a row or by
clicking the `⋯` that appears while the pointer is over it.

Camps and saved teams alike are renamed in place on their row (F2 works too). The
editor refuses to commit a blank or already-used name: the checks come from the
validators the window installs, so the sidebar and the prompts elsewhere always
agree on what a legal name is, and the row turns red rather than silently
reverting.

Like every other widget here it holds no state: it renders what `set_camps` is
given and reports intent through signals.
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..database import ArrangementSummary, CampSummary
from .inline_edit import NameEditor

ROLE_KIND = Qt.ItemDataRole.UserRole
ROLE_SUMMARY = Qt.ItemDataRole.UserRole + 1
ROLE_DIRTY = Qt.ItemDataRole.UserRole + 2

KIND_CAMP = "camp"
KIND_ARRANGEMENT = "arrangement"

EXPANDED_WIDTH = 240
COLLAPSED_WIDTH = 40

CAMP_ROW_HEIGHT = 46
ARRANGEMENT_ROW_HEIGHT = 38
MENU_SIZE = 22
MENU_GAP = 4
TEXT_PADDING = 8


def plural(count: int, singular: str, many: str) -> str:
    return f"{count} {singular if count == 1 else many}"


def format_timestamp(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return value


class CampDelegate(QStyledItemDelegate):
    """Paints a two-line row and, while hovered, the `⋯` that opens its menu."""

    renamed = Signal(str, int, str)  # kind, id, new name
    name_rejected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._name_errors = {KIND_CAMP: None, KIND_ARRANGEMENT: None}
        self._editing: set[tuple[str, int]] = set()

    def set_name_validator(self, kind: str, error) -> None:
        """`error(id, name)` returns a complaint, or None if the name is fine.
        Camps and saved teams get their own, since each is unique within its own
        scope: camps across the database, saved teams within their camp."""
        self._name_errors[kind] = error

    @staticmethod
    def menu_rect(rect: QRect) -> QRect:
        return QRect(
            rect.right() - MENU_SIZE - MENU_GAP,
            rect.center().y() - MENU_SIZE // 2,
            MENU_SIZE,
            MENU_SIZE,
        )

    def sizeHint(self, option, index) -> QSize:
        if index.data(ROLE_KIND) == KIND_CAMP:
            return QSize(0, CAMP_ROW_HEIGHT)
        return QSize(0, ARRANGEMENT_ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        body = option.rect.adjusted(2, 1, -2, -1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#dbeafe" if selected else "#f3f4f6"))
            painter.drawRoundedRect(body, 4, 4)

        is_camp = index.data(ROLE_KIND) == KIND_CAMP
        summary = index.data(ROLE_SUMMARY)
        right_limit = CampDelegate.menu_rect(body).left() - 4

        if (index.data(ROLE_KIND), summary.id) in self._editing:
            # The editor covers the name but not the line under it, and a stale
            # name showing beneath the box you are typing in reads as a glitch.
            painter.restore()
            return

        if is_camp:
            title = summary.name
            if index.data(ROLE_DIRTY):
                title = f"{title} •"
            detail = (
                f"{plural(summary.participants, 'participante', 'participantes')} · "
                f"{plural(summary.arrangements, 'equipa guardada', 'equipas guardadas')}"
            )
        else:
            title = summary.name
            detail = (
                f"{plural(summary.teams, 'equipa', 'equipas')} · "
                f"{plural(summary.members, 'participante', 'participantes')}"
            )

        self._paint_lines(painter, body, right_limit, title, detail, bold=is_camp)

        if hovered:
            painter.setPen(QColor("#6b7280"))
            icon_font = QFont(painter.font())
            icon_font.setPointSizeF(12)
            painter.setFont(icon_font)
            painter.drawText(CampDelegate.menu_rect(body), Qt.AlignmentFlag.AlignCenter, "⋯")

        painter.restore()

    # -- inline rename -----------------------------------------------------

    def createEditor(self, parent, option, index):
        error = self._name_errors.get(index.data(ROLE_KIND))
        if error is None:
            return None

        row_id = index.data(ROLE_SUMMARY).id
        editor = NameEditor(lambda name: error(row_id, name), parent)
        editor.setObjectName("campNameEditor")
        editor.rejected.connect(self.name_rejected)
        self._editing.add((index.data(ROLE_KIND), row_id))
        return editor

    def destroyEditor(self, editor, index) -> None:
        self._editing.discard((index.data(ROLE_KIND), index.data(ROLE_SUMMARY).id))
        super().destroyEditor(editor, index)

    def setEditorData(self, editor, index) -> None:
        editor.setText(index.data(ROLE_SUMMARY).name)
        editor.selectAll()

    def setModelData(self, editor, model, index) -> None:
        # Qt only gets here once the validator is happy.
        self.renamed.emit(index.data(ROLE_KIND), index.data(ROLE_SUMMARY).id, editor.text().strip())

    def updateEditorGeometry(self, editor, option, index) -> None:
        """Sits over the name line only, so the row below it stays readable."""
        body = option.rect.adjusted(2, 1, -2, -1)
        left = body.left() + TEXT_PADDING - 4
        width = max(CampDelegate.menu_rect(body).right() - left, 60)
        editor.setGeometry(QRect(left, body.top() + 2, width, 24))

    def _paint_lines(
        self,
        painter: QPainter,
        body: QRect,
        right_limit: int,
        title: str,
        detail: str,
        bold: bool,
    ) -> None:
        left = body.left() + TEXT_PADDING
        width = max(right_limit - left, 20)

        title_font = QFont(painter.font())
        title_font.setBold(bold)
        painter.setFont(title_font)
        painter.setPen(QColor("#111827"))
        metrics = painter.fontMetrics()
        painter.drawText(
            QRect(left, body.top() + 4, width, metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(title, Qt.TextElideMode.ElideRight, width),
        )

        detail_font = QFont(painter.font())
        detail_font.setBold(False)
        detail_font.setPointSizeF(max(detail_font.pointSizeF() - 2, 7))
        painter.setFont(detail_font)
        painter.setPen(QColor("#6b7280"))
        detail_metrics = painter.fontMetrics()
        painter.drawText(
            QRect(left, body.bottom() - detail_metrics.height() - 4, width, detail_metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            detail_metrics.elidedText(detail, Qt.TextElideMode.ElideRight, width),
        )


class CampTree(QTreeWidget):
    """The list itself. Splits a click between "open this row" and "open its menu"."""

    menu_requested = Signal(object, object)  # item, global position
    rename_requested = Signal(object)  # item

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setIndentation(12)
        self.setUniformRowHeights(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setItemDelegate(CampDelegate())
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)
        # Editing is only ever started deliberately — from F2 or the row menu —
        # so a stray click on the open camp can't put it into rename mode.
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_F2 and self.currentItem() is not None:
            self.rename_requested.emit(self.currentItem())
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        position = event.position().toPoint()
        item = self.itemAt(position)
        if item is not None:
            rect = self.visualRect(self.indexFromItem(item)).adjusted(2, 1, -2, -1)
            if CampDelegate.menu_rect(rect).contains(position):
                self.menu_requested.emit(item, self.viewport().mapToGlobal(position))
                return
        super().mousePressEvent(event)

    def _on_context_menu(self, position) -> None:
        item = self.itemAt(position)
        if item is not None:
            self.menu_requested.emit(item, self.viewport().mapToGlobal(position))


class CampSidebar(QWidget):
    camp_selected = Signal(int)
    new_camp_requested = Signal()
    camp_renamed = Signal(int, str)
    arrangement_renamed = Signal(int, str)
    name_rejected = Signal(str)
    delete_camp_requested = Signal(int)
    export_camp_requested = Signal(int)
    arrangement_selected = Signal(int)
    delete_arrangement_requested = Signal(int)
    collapsed_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("campSidebar")
        # A plain QWidget ignores stylesheet backgrounds and borders without this.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(EXPANDED_WIDTH)

        self._collapsed = False

        self._title = QLabel("Campos")
        self._title.setObjectName("panelTitle")

        self._toggle = QToolButton()
        self._toggle.setObjectName("sidebarToggle")
        self._toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle.setToolTip("Recolher o painel")
        self._toggle.clicked.connect(lambda: self.set_collapsed(not self._collapsed, notify=True))

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(4)
        header.addWidget(self._title, 1)
        header.addWidget(self._toggle)

        self._tree = CampTree()
        self._tree.itemClicked.connect(self._on_item_clicked)
        self._tree.menu_requested.connect(self._open_menu)
        self._tree.rename_requested.connect(self._start_rename_item)

        self._delegate = self._tree.itemDelegate()
        self._delegate.renamed.connect(self._on_renamed)
        self._delegate.name_rejected.connect(self.name_rejected)

        self._new_button = QPushButton("+ Novo campo")
        self._new_button.setProperty("kind", "indigo")
        self._new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_button.clicked.connect(self.new_camp_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 20, 12, 24)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self._tree, 1)
        layout.addWidget(self._new_button)
        # Collapsed, the header is all that's left — without this it would drift
        # to the middle of the strip.
        layout.setAlignment(header, Qt.AlignmentFlag.AlignTop)

        self._update_toggle()

    # -- collapsing --------------------------------------------------------

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool, notify: bool = False) -> None:
        self._collapsed = collapsed
        self.setFixedWidth(COLLAPSED_WIDTH if collapsed else EXPANDED_WIDTH)
        self._title.setVisible(not collapsed)
        self._tree.setVisible(not collapsed)
        self._new_button.setVisible(not collapsed)
        self._update_toggle()
        if notify:
            self.collapsed_changed.emit(collapsed)

    def _update_toggle(self) -> None:
        self._toggle.setText("»" if self._collapsed else "«")
        self._toggle.setToolTip("Mostrar campos" if self._collapsed else "Recolher o painel")

    # -- rendering ---------------------------------------------------------

    def set_camps(
        self,
        camps: list[CampSummary],
        current_id: int | None,
        arrangements: dict[int, list[ArrangementSummary]],
        dirty: bool = False,
    ) -> None:
        """Rebuilds the list, keeping which camps were expanded and where the
        list was scrolled to."""
        expanded = self._expanded_ids()
        scroll = self._tree.verticalScrollBar().value()

        self._tree.blockSignals(True)
        self._tree.clear()

        for camp in camps:
            item = QTreeWidgetItem(self._tree)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            item.setData(0, ROLE_KIND, KIND_CAMP)
            item.setData(0, ROLE_SUMMARY, camp)
            item.setData(0, ROLE_DIRTY, dirty and camp.id == current_id)

            for arrangement in arrangements.get(camp.id, []):
                child = QTreeWidgetItem(item)
                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsEditable)
                child.setData(0, ROLE_KIND, KIND_ARRANGEMENT)
                child.setData(0, ROLE_SUMMARY, arrangement)
                child.setToolTip(0, format_timestamp(arrangement.updated_at))

            # A camp opened for the first time shows its saved teams straight away.
            item.setExpanded(camp.id in expanded or camp.id == current_id)

        self.select_camp(current_id, notify=False)
        self._tree.blockSignals(False)
        self._tree.verticalScrollBar().setValue(scroll)

    def set_dirty(self, camp_id: int | None, dirty: bool) -> None:
        """Flips the `•` marker on one row. Cheap enough to call on every render,
        unlike `set_camps`, which re-queries the database."""
        item = self._camp_item(camp_id)
        if item is None or bool(item.data(0, ROLE_DIRTY)) == dirty:
            return
        item.setData(0, ROLE_DIRTY, dirty)

    def select_camp(self, camp_id: int | None, notify: bool = True) -> None:
        item = self._camp_item(camp_id)
        if item is None:
            return
        if notify:
            self._tree.setCurrentItem(item)
            self.camp_selected.emit(camp_id)
            return
        self._tree.blockSignals(True)
        self._tree.setCurrentItem(item)
        self._tree.blockSignals(False)

    def camp_ids(self) -> list[int]:
        """Every camp listed, top to bottom. Used by the tests."""
        return [summary.id for summary in self._camp_summaries()]

    def camp_names(self) -> list[str]:
        return [summary.name for summary in self._camp_summaries()]

    def arrangement_ids(self, camp_id: int) -> list[int]:
        return [summary.id for summary in self._arrangement_summaries(camp_id)]

    def arrangement_names(self, camp_id: int) -> list[str]:
        return [summary.name for summary in self._arrangement_summaries(camp_id)]

    def _arrangement_summaries(self, camp_id: int) -> list[ArrangementSummary]:
        item = self._camp_item(camp_id)
        if item is None:
            return []
        return [item.child(row).data(0, ROLE_SUMMARY) for row in range(item.childCount())]

    def _camp_summaries(self) -> list[CampSummary]:
        return [
            self._tree.topLevelItem(row).data(0, ROLE_SUMMARY)
            for row in range(self._tree.topLevelItemCount())
        ]

    def current_camp_id(self) -> int | None:
        item = self._tree.currentItem()
        while item is not None and item.data(0, ROLE_KIND) != KIND_CAMP:
            item = item.parent()
        return item.data(0, ROLE_SUMMARY).id if item is not None else None

    def _camp_item(self, camp_id: int | None) -> QTreeWidgetItem | None:
        for row in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(row)
            if item.data(0, ROLE_SUMMARY).id == camp_id:
                return item
        return None

    def _arrangement_item(self, arrangement_id: int) -> QTreeWidgetItem | None:
        for row in range(self._tree.topLevelItemCount()):
            camp = self._tree.topLevelItem(row)
            for child_row in range(camp.childCount()):
                child = camp.child(child_row)
                if child.data(0, ROLE_SUMMARY).id == arrangement_id:
                    return child
        return None

    def _expanded_ids(self) -> set[int]:
        return {
            self._tree.topLevelItem(row).data(0, ROLE_SUMMARY).id
            for row in range(self._tree.topLevelItemCount())
            if self._tree.topLevelItem(row).isExpanded()
        }

    # -- interaction -------------------------------------------------------

    def set_camp_name_validator(self, error) -> None:
        """`error(camp_id, name)` returns a complaint, or None if the name is fine.
        The same check the "new camp" prompt uses, so the two never disagree."""
        self._delegate.set_name_validator(KIND_CAMP, error)

    def set_arrangement_name_validator(self, error) -> None:
        """As above, for the saved teams nested under each camp."""
        self._delegate.set_name_validator(KIND_ARRANGEMENT, error)

    def start_rename(self, camp_id: int) -> None:
        item = self._camp_item(camp_id)
        if item is not None:
            self._start_rename_item(item)

    def start_arrangement_rename(self, arrangement_id: int) -> None:
        item = self._arrangement_item(arrangement_id)
        if item is not None:
            self._start_rename_item(item)

    def _start_rename_item(self, item: QTreeWidgetItem) -> None:
        self._tree.scrollToItem(item)
        self._tree.editItem(item, 0)

    def _on_renamed(self, kind: str, row_id: int, name: str) -> None:
        # Deferred: the handler rebuilds this tree, and doing that while Qt is
        # still closing the editor would pull the item out from under it.
        signal = self.camp_renamed if kind == KIND_CAMP else self.arrangement_renamed
        QTimer.singleShot(0, lambda: signal.emit(row_id, name))

    def _on_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        summary = item.data(0, ROLE_SUMMARY)
        if item.data(0, ROLE_KIND) == KIND_CAMP:
            self.camp_selected.emit(summary.id)
        else:
            self.arrangement_selected.emit(summary.id)

    def _open_menu(self, item: QTreeWidgetItem, position) -> None:
        """The chosen signal is emitted only after the menu has closed — handlers
        put dialogs on screen, and running those under a live menu is asking for
        trouble."""
        summary = item.data(0, ROLE_SUMMARY)
        is_camp = item.data(0, ROLE_KIND) == KIND_CAMP

        menu = QMenu(self)
        signals = {}
        if is_camp:
            signals[menu.addAction("Abrir")] = self.camp_selected
            rename_action = menu.addAction("Renomear")
            signals[menu.addAction("Exportar…")] = self.export_camp_requested
            menu.addSeparator()
            signals[menu.addAction("Eliminar")] = self.delete_camp_requested
        else:
            signals[menu.addAction("Carregar")] = self.arrangement_selected
            rename_action = menu.addAction("Renomear")
            menu.addSeparator()
            signals[menu.addAction("Eliminar")] = self.delete_arrangement_requested
        rename_action.setShortcut("F2")

        chosen = menu.exec(position)
        if chosen is not None and chosen is rename_action:
            self._start_rename_item(item)
        elif chosen in signals:
            signals[chosen].emit(summary.id)
