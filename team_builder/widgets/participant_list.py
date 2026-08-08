"""The draggable participant card, and the lists that hold them.

A single `ParticipantListWidget` is used for every drop target: each team card
and the unassigned sidebar. It never mutates state itself — it reports drops and
clicks upwards, and the main window re-renders from its own state. That mirrors
the one-way data flow the React version had.
"""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSizePolicy,
    QStyledItemDelegate,
)

from ..models import Participant
from ..shading import Shade, resolve

PARTICIPANT_MIME = "application/x-team-builder-participant"

ROLE_PARTICIPANT = Qt.ItemDataRole.UserRole
ROLE_KIND = Qt.ItemDataRole.UserRole + 1

KIND_PARTICIPANT = "participant"
KIND_HEADER = "header"

ROW_HEIGHT = 34
HEADER_HEIGHT = 24
TEXT_PADDING = 10

# A participant's flags: bars down the card's left edge, stacked outwards in a
# fixed order so a card that carries both still reads at a glance.
#
# They can't reuse the fill or the border — both are already spoken for, the fill
# by the camarata's place in the age ramp and the border by gender (or red and
# dashed for a mixed camarata). The left edge is the one channel left, and it
# is the better one anyway: every card's stripe lands on the same x, so a column
# of thirty is one glance rather than thirty. The colours are fixed rather than
# derived from the card, so they read the same at both ends of the ramp.
#
# Wide enough to be a band rather than a hairline: at 3–4px it disappears next
# to the card's own border, and the flags have to carry across a full board.
#
# Amber is the standing "problematic" flag, and goes outermost because it is a
# property of the person and true wherever the card is. Red is the conflict
# warning and blue marks brothers and friends who have landed together; both
# only show while the pair are actually sharing a team — they are about the
# board, not the person, so they sit inside. Red is a step darker than the
# `shading.MIXED_BORDER` red: a mixed camarata already draws a dashed red border
# around the stripe, and the same red inside it reads as one smeared shape
# rather than two marks. Blue is nobody else's colour on a card, so the one mark
# that isn't a warning doesn't read as one.
STRIPE_WIDTH = 9
STRIPE_COLOUR = "#f59e0b"
CONFLICT_STRIPE_COLOUR = "#b91c1c"
FRIEND_STRIPE_COLOUR = "#2563eb"

# How strongly a card is painted when a search is running and it isn't one of
# the hits. Opacity rather than a colour, because the card has no colour left to
# give: the fill is the camarata ramp, the border is gender, and the left edge is
# all three flag stripes. Fading is also the only channel that composes with all
# of them at once — a faded card keeps every mark it had, just quietly.
#
# Low enough that a single hit on a board of thirty is the thing your eye lands
# on, high enough that the faded cards are still readable — the answer to "which
# team is she in?" is the cards around her.
FADED = 0.25


class ParticipantDelegate(QStyledItemDelegate):
    """Paints a participant card: name, age/room, and a stripe per flag.

    The stripe is an indicator, not a button — flagging and removing live on the
    card's right-click menu, so a roster of thirty doesn't read as thirty
    standing invitations to delete somebody.

    The card's colour comes from the camarata the participant sleeps in — the
    hue from its gender, the strength from its place in that gender's age order
    (`shading.py`). The delegate is handed the whole map rather than working it
    out per card, because a card's colour depends on the rest of the roster, not
    on the participant alone.

    The conflict and friend stripes work the same way: whether they show depends
    on who else is on the team, which the delegate can't see, so it is handed
    the sets of people currently together rather than working it out per card.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._shades: dict[str, Shade] = {}
        self._conflicting: set[str] = set()
        self._befriended: set[str] = set()
        self._matched: set[str] = set()
        self._searching = False
        self._show_nicknames = False

    def set_shades(self, shades: dict[str, Shade]) -> None:
        self._shades = shades

    def set_show_nicknames(self, show: bool) -> None:
        """Whether cards show alcunhas instead of full names."""
        self._show_nicknames = show

    def name_for(self, participant: Participant) -> str:
        return participant.display_name(self._show_nicknames)

    def set_conflicting(self, ids: set[str]) -> None:
        """Ids of participants sharing a team with someone they conflict with."""
        self._conflicting = ids

    def set_befriended(self, ids: set[str]) -> None:
        """Ids of participants sharing a team with a brother or a friend."""
        self._befriended = ids

    def set_search(self, matched: set[str], active: bool) -> None:
        """Who the running search found, and whether one is running at all.

        The two are separate because an empty match set means opposite things in
        the two cases: nothing typed yet, or nothing found.
        """
        self._matched = matched
        self._searching = active

    def fade_for(self, participant: Participant) -> float:
        """How strongly to paint this card: full, or faded out because a search
        is running and this is not who was asked for."""
        if self._searching and participant.id not in self._matched:
            return FADED
        return 1.0

    def shade_for(self, participant: Participant) -> Shade:
        return resolve(self._shades, participant.room, participant.gender)

    def stripes_for(self, participant: Participant) -> list[str]:
        """The flag colours for this card, outermost first."""
        stripes = []
        if participant.is_problematic:
            stripes.append(STRIPE_COLOUR)
        if participant.id in self._conflicting:
            stripes.append(CONFLICT_STRIPE_COLOUR)
        if participant.id in self._befriended:
            stripes.append(FRIEND_STRIPE_COLOUR)
        return stripes

    def is_conflicting(self, participant: Participant) -> bool:
        return participant.id in self._conflicting

    def is_befriended(self, participant: Participant) -> bool:
        return participant.id in self._befriended

    def sizeHint(self, option, index) -> QSize:
        if index.data(ROLE_KIND) == KIND_HEADER:
            return QSize(0, HEADER_HEIGHT)
        return QSize(0, ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if index.data(ROLE_KIND) == KIND_HEADER:
            self._paint_header(painter, option.rect, index.data(Qt.ItemDataRole.DisplayRole))
            painter.restore()
            return

        participant: Participant = index.data(ROLE_PARTICIPANT)
        body = option.rect.adjusted(0, 1, -1, -2)

        # Set once, before anything is drawn, so the fill, the border and every
        # stripe fade together rather than one mark surviving at full strength.
        fade = self.fade_for(participant)
        painter.setOpacity(fade)

        shade = self.shade_for(participant)
        pen = QPen(QColor(shade.border))
        if shade.dashed:
            pen.setStyle(Qt.PenStyle.DashLine)

        card = QPainterPath()
        card.addRoundedRect(QRectF(body), 4, 4)
        painter.setPen(pen)
        painter.setBrush(QColor(shade.background))
        painter.drawPath(card)

        stripes = self.stripes_for(participant)
        if stripes:
            # Clipped to the card so the outermost stripe picks up the two left
            # corner radii and the stack stops square against the text.
            painter.save()
            painter.setClipPath(card)
            for i, colour in enumerate(stripes):
                painter.fillRect(
                    QRect(
                        body.left() + i * STRIPE_WIDTH,
                        body.top(),
                        STRIPE_WIDTH,
                        body.height(),
                    ),
                    QColor(colour),
                )
            painter.restore()
            # The fill ran over the left of the border; stroke it back on so a
            # mixed camarata's dashed red edge still goes all the way round.
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(card)

        # The bars are wide enough that the text has to clear all of them.
        left = body.left() + TEXT_PADDING + STRIPE_WIDTH * len(stripes)
        self._paint_text(
            painter, body, left, body.right() - TEXT_PADDING, participant, shade, fade
        )

        painter.restore()

    def _paint_header(self, painter: QPainter, rect: QRect, text: str) -> None:
        font = QFont(painter.font())
        font.setBold(True)
        font.setPointSizeF(max(font.pointSizeF() - 1, 8))
        painter.setFont(font)
        painter.setPen(QColor("#4b5563"))
        painter.drawText(
            rect.adjusted(2, 0, 0, -2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
            text,
        )

    def _paint_text(
        self,
        painter: QPainter,
        body: QRect,
        left: int,
        right_limit: int,
        participant: Participant,
        shade: Shade,
        fade: float = 1.0,
    ) -> None:
        name_font = QFont(painter.font())
        detail_font = QFont(painter.font())
        detail_font.setPointSizeF(max(detail_font.pointSizeF() - 2, 7))

        detail = f"({participant.label})"
        painter.setFont(detail_font)
        detail_width = painter.fontMetrics().horizontalAdvance(detail) + 6

        painter.setFont(name_font)
        metrics = painter.fontMetrics()
        name_space = max(right_limit - detail_width - left, 20)
        name = metrics.elidedText(
            self.name_for(participant), Qt.TextElideMode.ElideRight, name_space
        )
        name_width = metrics.horizontalAdvance(name)

        painter.setPen(QColor(shade.text))
        painter.drawText(
            QRect(left, body.top(), name_width, body.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            name,
        )

        painter.setFont(detail_font)
        # Relative to the card's own opacity, not absolute: on a faded card a
        # flat 0.65 would leave the age and camarata darker than the name above
        # them. 0.65 holds up at both ends of the ramp; a fixed grey doesn't.
        painter.setOpacity(fade * 0.65)
        painter.drawText(
            QRect(left + name_width + 6, body.top(), right_limit - left - name_width - 6, body.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            detail,
        )
        painter.setOpacity(fade)


class ParticipantListWidget(QListWidget):
    """A drop target holding participant cards.

    `autosize=True` makes the list exactly as tall as its contents, so team cards
    grow and the surrounding board scrolls. `autosize=False` lets the list fill
    its parent and scroll internally (used by the sidebar).
    """

    participant_dropped = Signal(str)  # participant id dropped on this list
    toggle_problematic = Signal(str)
    edit_conflicts = Signal(str)
    edit_friends = Signal(str)
    edit_nickname = Signal(str)
    remove_participant = Signal(str)
    hover_changed = Signal(bool)

    def __init__(self, autosize: bool = True, minimum_height: int = 60, parent=None):
        super().__init__(parent)
        self._autosize = autosize
        self._minimum_height = minimum_height
        self._press_position: QPoint | None = None
        self._press_id: str | None = None

        self._delegate = ParticipantDelegate(self)
        self.setItemDelegate(self._delegate)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)  # drags are started by hand
        self.setDropIndicatorShown(False)
        self.setAcceptDrops(True)
        self.setFrameShape(QListWidget.Shape.NoFrame)
        self.setSpacing(1)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)

        if autosize:
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    # -- contents ---------------------------------------------------------

    def set_shades(self, shades: dict[str, Shade]) -> None:
        """The camarata colours to paint cards with. Set before the contents on
        a fresh list; setting it later just repaints."""
        self._delegate.set_shades(shades)
        self.viewport().update()

    def set_conflicting(self, ids: set[str]) -> None:
        """Who is currently sharing a team with someone they conflict with. Set
        before the contents on a fresh list; setting it later just repaints."""
        self._delegate.set_conflicting(ids)
        self.viewport().update()

    def set_befriended(self, ids: set[str]) -> None:
        """Who is currently sharing a team with a brother or friend. Set before
        the contents on a fresh list; setting it later just repaints."""
        self._delegate.set_befriended(ids)
        self.viewport().update()

    def set_search(self, matched: set[str], active: bool) -> None:
        """Who the running search found. Cards that aren't hits are painted
        faded; nothing is hidden, so the board keeps its shape."""
        self._delegate.set_search(matched, active)
        self.viewport().update()

    def set_show_nicknames(self, show: bool) -> None:
        """Alcunhas or full names. Set before the contents on a fresh list —
        `set_groups` reads it for the item text; setting it later only repaints
        the cards, so a filled list must be refilled to update its item text."""
        self._delegate.set_show_nicknames(show)
        self.viewport().update()

    def set_participants(self, participants: list[Participant]) -> None:
        self.set_groups({"": participants}, show_headers=False)

    def set_groups(self, groups: dict[str, list[Participant]], show_headers: bool = True) -> None:
        self.clear()
        for title, people in groups.items():
            if show_headers and title:
                header = QListWidgetItem(title)
                header.setData(ROLE_KIND, KIND_HEADER)
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                self.addItem(header)
            for participant in people:
                # Same text the delegate paints: the display role is what
                # accessibility tools and the tests read.
                item = QListWidgetItem(self._delegate.name_for(participant))
                item.setData(ROLE_KIND, KIND_PARTICIPANT)
                item.setData(ROLE_PARTICIPANT, participant)
                shade = self._delegate.shade_for(participant)
                if shade.dashed:
                    # The camarata fault is the older and more serious of the
                    # two, so it keeps the tooltip when a card carries both.
                    item.setToolTip(
                        f'A camarata "{participant.room}" tem rapazes e raparigas.'
                    )
                elif self._delegate.is_conflicting(participant):
                    item.setToolTip(
                        "Está na mesma equipa que um participante em conflito."
                    )
                elif self._delegate.is_befriended(participant):
                    item.setToolTip("Está na mesma equipa que um irmão ou amigo.")
                self.addItem(item)
        self._apply_autosize()

    def _apply_autosize(self) -> None:
        if not self._autosize:
            return
        height = sum(
            self.sizeHintForRow(row) + 2 * self.spacing() for row in range(self.count())
        )
        self.setFixedHeight(max(height + 4, self._minimum_height))

    # -- clicks and drags -------------------------------------------------

    def _participant_at(self, position: QPoint) -> tuple[Participant | None, QRect]:
        index = self.indexAt(position)
        if not index.isValid() or index.data(ROLE_KIND) != KIND_PARTICIPANT:
            return None, QRect()
        return index.data(ROLE_PARTICIPANT), self.visualRect(index).adjusted(0, 1, -1, -2)

    def mousePressEvent(self, event) -> None:
        position = event.position().toPoint()
        participant, _ = self._participant_at(position)

        if participant is not None and event.button() == Qt.MouseButton.LeftButton:
            self._press_position = position
            self._press_id = participant.id
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._press_id is None or self._press_position is None:
            return

        moved = (event.position().toPoint() - self._press_position).manhattanLength()
        if moved < QApplication.startDragDistance():
            return

        participant_id, position = self._press_id, self._press_position
        self._press_id = self._press_position = None
        self._start_drag(participant_id, position)

    def contextMenuEvent(self, event) -> None:
        """The card's actions. They live here rather than on the card itself so
        a roster full of cards stays readable, and so a mis-aimed click can't
        delete somebody."""
        position = event.pos()
        participant, _ = self._participant_at(position)
        if participant is None:
            return

        # A drag may have been armed by the press that opened this menu.
        self._press_id = self._press_position = None

        self.menu_for(participant).exec(event.globalPos())

    def menu_for(self, participant: Participant) -> QMenu:
        menu = QMenu(self)
        flag = menu.addAction(
            "Desmarcar como problemático"
            if participant.is_problematic
            else "Marcar como problemático"
        )
        flag.triggered.connect(lambda: self.toggle_problematic.emit(participant.id))
        conflicts = menu.addAction("Conflitos…")
        conflicts.triggered.connect(lambda: self.edit_conflicts.emit(participant.id))
        friends = menu.addAction("Irmãos e amigos…")
        friends.triggered.connect(lambda: self.edit_friends.emit(participant.id))
        nickname = menu.addAction("Alcunha…")
        nickname.triggered.connect(lambda: self.edit_nickname.emit(participant.id))
        menu.addSeparator()
        remove = menu.addAction("Remover")
        remove.triggered.connect(lambda: self.remove_participant.emit(participant.id))
        return menu

    def mouseReleaseEvent(self, event) -> None:
        self._press_id = self._press_position = None
        super().mouseReleaseEvent(event)

    def _start_drag(self, participant_id: str, position: QPoint) -> None:
        index = self.indexAt(position)
        if not index.isValid():
            return

        rect = self.visualRect(index)
        pixmap = self.viewport().grab(rect)

        mime = QMimeData()
        mime.setData(PARTICIPANT_MIME, participant_id.encode())

        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(pixmap)
        drag.setHotSpot(position - rect.topLeft())
        drag.exec(Qt.DropAction.MoveAction)

    # -- drop target ------------------------------------------------------

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(PARTICIPANT_MIME):
            event.acceptProposedAction()
            self.hover_changed.emit(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(PARTICIPANT_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.hover_changed.emit(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self.hover_changed.emit(False)
        if not event.mimeData().hasFormat(PARTICIPANT_MIME):
            event.ignore()
            return

        participant_id = bytes(event.mimeData().data(PARTICIPANT_MIME)).decode()
        event.acceptProposedAction()
        self.participant_dropped.emit(participant_id)
