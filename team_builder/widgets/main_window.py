"""The main window: owns all application state and renders it.

State lives here and nowhere else. Child widgets report user intent through
signals; every handler mutates this state and then re-renders. Re-renders are
deferred by a tick because handlers can fire from inside a child's own
drop/mouse event, and refilling a list mid-event would pull the rug out from
under it.

Persistence is explicit: camp records are created, renamed and deleted straight
away, but a camp's roster and its team arrangements are only written when the
user saves. `_roster_dirty` / `_teams_dirty` track what is unsaved, and every
action that would discard unsaved work asks first.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..csv_io import CSVFormatError, read_participants
from ..database import Database
from ..easter_egg import install as install_easter_egg
from ..generator import generate_age_grouped_teams, generate_balanced_teams
from ..models import (
    Participant,
    Team,
    are_friends,
    empty_teams,
    in_conflict,
    sample_participants,
    set_conflicts,
    set_friends,
)
from ..camaratas import describe_camaratas
from ..search import matching_ids
from ..shading import shade_map
from ..transfer import (
    FILE_EXTENSION,
    TransferFormatError,
    import_document,
    read_document,
    write_document,
)
from .add_participant_form import AddParticipantForm
from .camarata_panel import CamarataPanel
from .camp_sidebar import CampSidebar
from .conflict_dialog import pick_conflicts, pick_friends
from .flow_layout import FlowWidget
from .prompts import CANCEL, DISCARD, ask_save_discard_cancel, ask_text, ask_yes_no
from .segmented import SegmentedControl
from .team_board import TeamBoard
from .toast import HenriqueToast
from .unassigned_panel import UnassignedPanel

TEAM_COUNT_CHOICES = range(2, 13)
SIDEBAR_WIDTH = 340
SEARCH_WIDTH = 200
TOOLBAR_HEIGHT = 36
WINDOW_TITLE = "APCC Gerador de Equipas"
FIRST_CAMP_NAME = "Campo 1"
LAST_CAMP_KEY = "last_camp_id"
CAMPS_COLLAPSED_KEY = "camps_sidebar_collapsed"
CAMARATAS_COLLAPSED_KEY = "camaratas_panel_collapsed"
SHOW_NICKNAMES_KEY = "show_nicknames"


class SearchEdit(QLineEdit):
    """The toolbar's search box. Escape abandons the search from the keyboard,
    the way it abandons an inline rename in `inline_edit.py` — otherwise the only
    way back to a full-strength board is to select the text and delete it."""

    cancelled = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, database: Database):
        super().__init__()
        self.resize(1360, 820)
        self.setMinimumSize(900, 600)

        self.database = database

        # -- state --------------------------------------------------------
        self.num_teams = 2
        self.all_participants: list[Participant] = []
        self.teams: list[Team] = empty_teams(self.num_teams)
        self.age_sort_direction: str | None = None  # None | 'asc' | 'desc'
        # View state like the sort above, and deliberately not in `app_state`
        # with the panel-collapse keys: a query restored from last week would
        # open the app onto a board faded down for a name nobody remembers typing.
        self.search_query = ""
        self.generation_mode = "balanced"  # 'balanced' | 'age'
        # How names are shown, not what they are: a view setting, kept in
        # app_state alongside the panel states rather than with the roster.
        self.show_nicknames = database.get_state(SHOW_NICKNAMES_KEY) == "1"
        # Names belong to the slot, not to whoever happens to be in it, so
        # "Leões" survives generating, clearing and reopening the board.
        self.team_names: dict[str, str] = {}

        self.camp_id: int = 0
        self.camp_name: str = ""
        self.arrangement_id: int | None = None
        self.arrangement_name: str | None = None

        self._roster_dirty = False
        self._teams_dirty = False
        self._render_pending = False

        self._toast: HenriqueToast | None = None
        # Before `_build_ui`: connecting a signal captures the bound method as it
        # is right then, so anything wired up first would bypass the wrapper.
        install_easter_egg(self)

        self._build_ui()
        self._open_initial_camp()

    # -- construction -----------------------------------------------------

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)

        self._build_menu_bar()

        self.board = TeamBoard()
        self.board.sort_requested.connect(self.sort_by_age)
        # The sort chip lives on the board it sorts; this is just a shorthand.
        self.sort_button = self.board.sort_button
        self.board.participant_dropped.connect(self._assign_to_team)
        self.board.toggle_problematic.connect(self.toggle_problematic)
        self.board.edit_conflicts.connect(self.edit_conflicts)
        self.board.edit_friends.connect(self.edit_friends)
        self.board.edit_nickname.connect(self.edit_nickname)
        self.board.remove_participant.connect(self.remove_participant)
        self.board.team_renamed.connect(self.rename_team)
        self.board.name_rejected.connect(
            lambda message: self.statusBar().showMessage(message, 4000)
        )
        self.board.set_name_validator(self._team_name_error)

        board_scroll = QScrollArea()
        board_scroll.setWidgetResizable(True)
        board_scroll.setWidget(self.board)
        board_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        left = QVBoxLayout()
        left.setContentsMargins(24, 20, 24, 24)
        left.setSpacing(16)
        left.addWidget(self._build_toolbar())
        left.addWidget(board_scroll, 1)

        left_container = QWidget()
        left_container.setLayout(left)

        # The add form lives in the unassigned panel, where the new participant
        # will appear — and where opening it can't shove the board down the page.
        self.add_form = AddParticipantForm()
        self.add_form.hide()
        self.add_form.submitted.connect(self.add_participant)
        self.add_form.cancelled.connect(self._hide_add_form)

        self.sidebar_panel = UnassignedPanel(add_form=self.add_form)
        self.sidebar_panel.participant_dropped.connect(self.unassign)
        self.sidebar_panel.toggle_problematic.connect(self.toggle_problematic)
        self.sidebar_panel.edit_conflicts.connect(self.edit_conflicts)
        self.sidebar_panel.edit_friends.connect(self.edit_friends)
        self.sidebar_panel.edit_nickname.connect(self.edit_nickname)
        self.sidebar_panel.remove_participant.connect(self.remove_participant)
        self.sidebar_panel.add_requested.connect(self._toggle_add_form)

        # Above the unassigned list, because it describes the whole roster
        # rather than what is left of it — and it stays truthful once everyone
        # has been dealt into a team and the list below is empty. It collapses,
        # since on a short window the list underneath needs the room.
        self.camarata_panel = CamarataPanel()
        self.camarata_panel.collapsed_changed.connect(
            lambda collapsed: self.database.set_state(
                CAMARATAS_COLLAPSED_KEY, "1" if collapsed else "0"
            )
        )
        self.camarata_panel.set_collapsed(
            self.database.get_state(CAMARATAS_COLLAPSED_KEY) == "1", notify=False
        )

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(16, 20, 16, 24)
        sidebar_layout.setSpacing(12)
        sidebar_layout.addWidget(self.camarata_panel)
        sidebar_layout.addWidget(self.sidebar_panel, 1)

        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_camp_sidebar())
        layout.addWidget(left_container, 1)
        layout.addWidget(sidebar)

        self.statusBar().setSizeGripEnabled(False)

    def _build_menu_bar(self) -> None:
        """Secondary actions live here rather than on the toolbar.

        The camps sidebar already established this: renaming and deleting a camp
        are one level down, in a per-row menu, so the things you reach for all
        day aren't buried among the things you reach for twice. The toolbar keeps
        generating and saving; everything else is a menu away.
        """
        bar = self.menuBar()

        # -- Ficheiro ------------------------------------------------------
        file_menu = bar.addMenu("&Ficheiro")

        self.new_camp_action = self._action("Novo campo", self.new_camp)
        file_menu.addAction(self.new_camp_action)
        file_menu.addSeparator()

        self.save_action = self._action(
            "Guardar", self.save_camp, QKeySequence.StandardKey.Save
        )
        self.save_action.setToolTip("Guardar o campo e os participantes")
        file_menu.addAction(self.save_action)

        self.save_teams_action = self._action("Guardar equipas…", self.save_teams)
        file_menu.addAction(self.save_teams_action)
        file_menu.addSeparator()

        self.export_action = self._action("Exportar PDF…", self.export_pdf, "Ctrl+P")
        file_menu.addAction(self.export_action)

        # Never greyed out, unlike Exportar PDF: these are about the database,
        # not about there being teams on the board.
        file_menu.addAction(self._action("Exportar dados…", self.export_data))
        file_menu.addAction(self._action("Importar dados…", self.import_data))
        file_menu.addSeparator()

        # Explicit Ctrl+Q: StandardKey.Quit resolves to the bare "Exit" key here,
        # which most keyboards don't have.
        file_menu.addAction(self._action("Sair", self.close, "Ctrl+Q"))

        # -- Equipas -------------------------------------------------------
        teams_menu = bar.addMenu("&Equipas")

        self.generate_action = self._action("Gerar", self.generate_teams, "Ctrl+G")
        teams_menu.addAction(self.generate_action)

        mode_menu = teams_menu.addMenu("Modo")
        self.mode_group = QActionGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_balanced = self._mode_action(mode_menu, "Equilibrado", "balanced")
        self.mode_age = self._mode_action(mode_menu, "Por idade", "age")
        self.mode_balanced.setChecked(True)

        teams_menu.addSeparator()

        sort_menu = teams_menu.addMenu("Ordenar por idade")
        self.sort_group = QActionGroup(self)
        self.sort_group.setExclusive(True)
        self.sort_none = self._sort_action(sort_menu, "Não ordenar", None)
        self.sort_asc = self._sort_action(sort_menu, "Crescente", "asc")
        self.sort_desc = self._sort_action(sort_menu, "Decrescente", "desc")
        self.sort_none.setChecked(True)

        teams_menu.addSeparator()
        self.clear_action = self._action("Limpar equipas", self.clear_teams)
        teams_menu.addAction(self.clear_action)

        # -- Participantes -------------------------------------------------
        people_menu = bar.addMenu("&Participantes")
        self.add_participant_action = self._action(
            "Adicionar participante…", self._toggle_add_form, "Ctrl+Shift+N"
        )
        people_menu.addAction(self.add_participant_action)
        self.import_action = self._action("Importar CSV…", self.import_csv)
        people_menu.addAction(self.import_action)
        people_menu.addSeparator()
        # The box is always on the toolbar; this is the shortcut and the place
        # somebody looks for the feature by name.
        self.search_action = self._action(
            "Procurar participante…", self.focus_search, "Ctrl+F"
        )
        people_menu.addAction(self.search_action)
        people_menu.addSeparator()
        # A plain checkbox rather than a QActionGroup: this one is a boolean,
        # unlike the mode and sort choices above.
        self.show_nicknames_action = QAction("Mostrar alcunhas", self)
        self.show_nicknames_action.setCheckable(True)
        self.show_nicknames_action.setChecked(self.show_nicknames)
        self.show_nicknames_action.triggered.connect(self.set_show_nicknames)
        people_menu.addAction(self.show_nicknames_action)

        # -- Ajuda ---------------------------------------------------------
        help_menu = bar.addMenu("A&juda")
        help_menu.addAction(self._action("Sobre", self._show_about))

    def _action(self, text: str, handler, shortcut=None) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(handler)
        if shortcut is not None:
            action.setShortcut(shortcut)
        return action

    def _mode_action(self, menu, text: str, mode: str) -> QAction:
        action = QAction(text, self)
        action.setCheckable(True)
        action.triggered.connect(lambda _checked, m=mode: self.set_generation_mode(m))
        self.mode_group.addAction(action)
        menu.addAction(action)
        return action

    def _sort_action(self, menu, text: str, direction: str | None) -> QAction:
        action = QAction(text, self)
        action.setCheckable(True)
        action.triggered.connect(lambda _checked, d=direction: self.set_age_sort(d))
        self.sort_group.addAction(action)
        menu.addAction(action)
        return action

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            f"Sobre {WINDOW_TITLE}",
            f"<b>{WINDOW_TITLE}</b><br><br>"
            "Gerador de equipas para campos.<br>"
            "Os campos e as equipas guardadas ficam numa base de dados local.",
        )

    def show_henrique(self) -> None:
        """Called by `easter_egg` when a roll comes up. Builds the toast the
        first time it is needed and reuses it afterwards."""
        if self._toast is None:
            self._toast = HenriqueToast(self)
        self._toast.show_for()

    def _build_camp_sidebar(self) -> QWidget:
        self.camp_sidebar = CampSidebar()
        self.camp_sidebar.camp_selected.connect(self._change_camp)
        self.camp_sidebar.new_camp_requested.connect(self.new_camp)
        self.camp_sidebar.camp_renamed.connect(self.rename_camp)
        self.camp_sidebar.export_camp_requested.connect(self.export_camp)
        self.camp_sidebar.arrangement_renamed.connect(self.rename_arrangement)
        self.camp_sidebar.name_rejected.connect(
            lambda message: self.statusBar().showMessage(message, 4000)
        )
        self.camp_sidebar.set_camp_name_validator(self._camp_name_error)
        self.camp_sidebar.set_arrangement_name_validator(self._arrangement_name_error)
        self.camp_sidebar.delete_camp_requested.connect(self.delete_camp)
        self.camp_sidebar.arrangement_selected.connect(self.load_arrangement)
        self.camp_sidebar.delete_arrangement_requested.connect(self.delete_arrangement)
        self.camp_sidebar.collapsed_changed.connect(
            lambda collapsed: self.database.set_state(
                CAMPS_COLLAPSED_KEY, "1" if collapsed else "0"
            )
        )
        self.camp_sidebar.set_collapsed(self.database.get_state(CAMPS_COLLAPSED_KEY) == "1")
        return self.camp_sidebar

    def _build_toolbar(self) -> QWidget:
        """What's left after the menu bar takes the rest: pick a size, pick a
        mode, generate, save. One filled button — the one you came here for."""
        label = QLabel("Equipas:")
        label.setObjectName("toolbarLabel")

        self.team_count_input = QComboBox()
        for count in TEAM_COUNT_CHOICES:
            self.team_count_input.addItem(str(count), count)
        self.team_count_input.setCurrentText(str(self.num_teams))
        self.team_count_input.currentIndexChanged.connect(self._change_team_count)

        self.mode_input = SegmentedControl(
            [("balanced", "Equilibrado"), ("age", "Por idade")]
        )
        self.mode_input.changed.connect(self.set_generation_mode)

        # Which name the cards carry. A view setting rather than a generation
        # choice, but it earns a place beside the mode control: both are "how
        # the board reads", and both are mirrored by an entry in the menus.
        self.nickname_input = SegmentedControl([("full", "Nomes"), ("short", "Alcunhas")])
        self.nickname_input.set_value("short" if self.show_nicknames else "full")
        self.nickname_input.changed.connect(
            lambda value: self.set_show_nicknames(value == "short")
        )

        # Last in the row, and permanent rather than revealed by a shortcut: the
        # people who most need to find one name on a full board are the least
        # likely to know a shortcut exists. Ctrl+F focuses it for the ones who do.
        self.search_input = SearchEdit()
        self.search_input.setObjectName("searchInput")
        self.search_input.setPlaceholderText("Procurar…")
        self.search_input.setToolTip("Procurar um participante por nome ou alcunha (Ctrl+F)")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(SEARCH_WIDTH)
        self.search_input.textChanged.connect(self.set_search_query)
        self.search_input.cancelled.connect(self.clear_search)

        # How many were found, next to the box that found them. It carries the
        # empty result too — "0 de 12" is the difference between a search that
        # found nobody and a board that has quietly gone grey for no reason.
        self.search_count = QLabel()
        self.search_count.setObjectName("teamMeta")
        self.search_count.hide()

        # Split button: the body saves the roster, the arrow offers the named
        # team arrangement. Two saves, one toolbar slot — and both of them where
        # you'd look for saving, rather than one here and one in a menu.
        self.save_button = QToolButton()
        self.save_button.setProperty("split", "true")
        self.save_button.setText("Guardar")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setToolTip("Guardar o campo e os participantes (Ctrl+S)")
        self.save_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.save_button.clicked.connect(self.save_camp)

        save_menu = QMenu(self.save_button)
        save_menu.addAction(self.save_teams_action)
        self.save_button.setMenu(save_menu)

        # A combo, a push button and a tool button each pick their own height
        # from their own metrics; on one line that reads as a wobble, so they are
        # pinned to a shared one.
        controls = [
            self.team_count_input,
            self.mode_input,
            self.nickname_input,
            self._button("Gerar", "indigo", self.generate_teams),
            self.save_button,
            self.search_input,
        ]
        for control in controls:
            control.setFixedHeight(TOOLBAR_HEIGHT)

        # Wraps onto extra rows instead of clipping the labels on narrow windows.
        toolbar = FlowWidget(spacing=12)
        toolbar.setObjectName("toolbar")
        toolbar.add(label)
        for control in controls:
            toolbar.add(control)
        toolbar.add(self.search_count)
        return toolbar

    def _button(self, text: str, kind: str | None, handler) -> QPushButton:
        """`kind=None` leaves the button plain — white with a grey border, the
        stylesheet's default. Only the one action worth a colour asks for one."""
        button = QPushButton(text)
        if kind is not None:
            button.setProperty("kind", kind)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(handler)
        return button

    # -- rendering --------------------------------------------------------

    @property
    def assigned_ids(self) -> set[str]:
        return {p.id for team in self.teams for p in team.participants}

    @property
    def unassigned_participants(self) -> list[Participant]:
        assigned = self.assigned_ids
        return [p for p in self.all_participants if p.id not in assigned]

    @property
    def conflicting_ids(self) -> set[str]:
        """Everyone currently sharing a team with someone they conflict with.

        Read off `self.teams` alone: a conflict is only a problem once the two
        are actually together, and the unassigned list is not a team — flagging
        people sitting in the pool would light up the sidebar the moment a pair
        was recorded, which is exactly the noise the flag is meant to avoid.
        """
        flagged: set[str] = set()
        for team in self.teams:
            for i, one in enumerate(team.participants):
                for other in team.participants[i + 1 :]:
                    if in_conflict(one, other):
                        flagged.add(one.id)
                        flagged.add(other.id)
        return flagged

    @property
    def befriended_ids(self) -> set[str]:
        """Everyone currently sharing a team with a brother or a friend.

        Read off `self.teams` for the same reason as `conflicting_ids`: the mark
        is about a pair having landed together, and the unassigned pool is not a
        team. Unlike a conflict this is not a warning — the generators never try
        to arrange it either way — so it only ever reports what the board shows.
        """
        flagged: set[str] = set()
        for team in self.teams:
            for i, one in enumerate(team.participants):
                for other in team.participants[i + 1 :]:
                    if are_friends(one, other):
                        flagged.add(one.id)
                        flagged.add(other.id)
        return flagged

    @property
    def searching(self) -> bool:
        """Whether a search is running at all. Separate from the match set,
        because "nothing typed" and "nothing found" are different boards."""
        return bool(self.search_query.strip())

    @property
    def search_matches(self) -> set[str]:
        """Everyone the query names, across the whole roster — teams and the
        unassigned pool alike. Unlike the conflict and friend marks this is not
        read off `self.teams`: the point of a search is to find somebody whose
        whereabouts you don't yet know."""
        return matching_ids(self.all_participants, self.search_query)

    @property
    def is_dirty(self) -> bool:
        return self._roster_dirty or self._teams_dirty

    def _schedule_render(self) -> None:
        if self._render_pending:
            return
        self._render_pending = True
        QTimer.singleShot(0, self._render)

    def _render(self) -> None:
        self._render_pending = False

        # Derived from the whole roster, never from what is still unassigned:
        # otherwise dragging one person onto a team would recolour everybody
        # left in their camarata. Recomputed rather than cached, so it cannot
        # go stale against `all_participants`.
        camaratas = describe_camaratas(self.all_participants)
        shades = shade_map(camaratas)
        self.camarata_panel.set_camaratas(camaratas, shades)
        self.board.set_shades(shades)
        self.sidebar_panel.set_shades(shades)

        # Like the shades, this depends on more than the participant, so it is
        # worked out here and handed down before the lists are refilled.
        conflicting = self.conflicting_ids
        self.board.set_conflicting(conflicting)
        self.sidebar_panel.set_conflicting(conflicting)

        befriended = self.befriended_ids
        self.board.set_befriended(befriended)
        self.sidebar_panel.set_befriended(befriended)

        # Like the shades, set before the lists are refilled below: the item
        # text is decided as each card is built.
        self.board.set_show_nicknames(self.show_nicknames)
        self.sidebar_panel.set_show_nicknames(self.show_nicknames)

        # The board fades to the hits; the sidebar keeps only the hits. Two
        # treatments because the two lists answer different questions — the
        # board's answer is "in which team", which needs the teams left standing,
        # and the sidebar is a flat lookup list where the rest is just noise.
        matched = self.search_matches
        self.board.set_search(matched, self.searching)
        self.board.set_teams(self._displayed_teams())

        unassigned = self.unassigned_participants
        shown = [p for p in unassigned if p.id in matched] if self.searching else unassigned
        self.sidebar_panel.set_participants(shown, total=len(unassigned))
        self._update_search_count(len(matched))

        # Actions that need teams stay put and grey out, rather than appearing
        # and disappearing — a menu that changes shape is a menu you re-read.
        has_teams = any(team.participants for team in self.teams)
        self.export_action.setEnabled(has_teams)
        self.save_teams_action.setEnabled(has_teams)
        self.clear_action.setEnabled(has_teams)
        self.board.set_sort_direction(self.age_sort_direction, enabled=has_teams)

        self.camp_sidebar.set_dirty(self.camp_id, self.is_dirty)
        self._update_title()

    def _update_title(self) -> None:
        loaded = f" — {self.arrangement_name}" if self.arrangement_name else ""
        marker = " •" if self.is_dirty else ""
        self.setWindowTitle(f"{self.camp_name}{loaded}{marker} — {WINDOW_TITLE}")

    def _displayed_teams(self) -> list[Team]:
        """Sorting by age is display-only: team membership never changes, just
        the order members are listed in."""
        if self.age_sort_direction is None:
            return self.teams

        descending = self.age_sort_direction == "desc"
        return [
            replace(
                team,
                participants=sorted(
                    team.participants, key=lambda p: p.age or 0, reverse=descending
                ),
            )
            for team in self.teams
        ]

    # -- camps ------------------------------------------------------------

    def _open_initial_camp(self) -> None:
        """Opens the camp last worked on. On a fresh database, creates the first
        camp and fills it with the sample roster — left unsaved, so it costs
        nothing to discard."""
        camps = self.database.list_camps()

        if not camps:
            camp_id = self.database.create_camp(FIRST_CAMP_NAME)
            self._load_camp(camp_id)
            self.all_participants = sample_participants()
            self._roster_dirty = True
            self._schedule_render()
            return

        remembered = self.database.get_state(LAST_CAMP_KEY)
        known = {camp.id for camp in camps}
        try:
            camp_id = int(remembered) if remembered is not None else 0
        except ValueError:
            camp_id = 0
        self._load_camp(camp_id if camp_id in known else camps[0].id)

    def _load_camp(self, camp_id: int) -> None:
        self.camp_id = camp_id
        self.camp_name = self.database.camp_name(camp_id) or FIRST_CAMP_NAME
        self.all_participants = self.database.load_roster(camp_id)
        self.team_names = {}  # another camp's team names mean nothing here
        self.teams = empty_teams(self.num_teams)
        self.arrangement_id = None
        self.arrangement_name = None
        self.age_sort_direction = None
        # A name from the last camp means nothing in this one, and leaving it
        # would open the new camp faded down with nothing found.
        self.search_input.clear()
        self._roster_dirty = False
        self._teams_dirty = False

        self.database.set_state(LAST_CAMP_KEY, str(camp_id))
        self._refresh_camps()
        self._schedule_render()

    def _refresh_camps(self) -> None:
        camps = self.database.list_camps()
        arrangements = {camp.id: self.database.list_arrangements(camp.id) for camp in camps}
        self.camp_sidebar.set_camps(camps, self.camp_id, arrangements, self.is_dirty)

    def _change_camp(self, camp_id: int) -> None:
        if camp_id == self.camp_id:
            return
        if not self._confirm_discard("mudar de campo"):
            self.camp_sidebar.select_camp(self.camp_id, notify=False)
            return
        self._load_camp(camp_id)

    def new_camp(self) -> None:
        name = self._ask_camp_name("Novo campo", "")
        if name is None:
            return
        if not self._confirm_discard("criar um novo campo"):
            return

        camp_id = self.database.create_camp(name)
        self._load_camp(camp_id)
        self.statusBar().showMessage(f'Campo "{name}" criado.', 4000)

    def rename_camp(self, camp_id: int, name: str) -> None:
        """Applies a rename typed into the sidebar row. `camp_id` is any camp in
        the list, not necessarily the open one."""
        name = name.strip()
        if self._camp_name_error(camp_id, name) is not None:
            return  # the editor's validator should have caught this already

        self.database.rename_camp(camp_id, name)
        if camp_id == self.camp_id:
            self.camp_name = name
        self._refresh_camps()
        self._schedule_render()
        self.statusBar().showMessage(f'Campo renomeado para "{name}".', 4000)

    def delete_camp(self, camp_id: int | None = None) -> None:
        camp_id = self.camp_id if camp_id is None else camp_id
        name = self.database.camp_name(camp_id) or ""

        confirmed = ask_yes_no(
            self,
            "Eliminar campo",
            f'Eliminar "{name}", os seus participantes e todas as equipas '
            "guardadas? Esta ação não pode ser desfeita.",
            dangerous=True,
        )
        if not confirmed:
            return

        self.database.delete_camp(camp_id)

        # Deleting some other camp leaves the open one — and its unsaved work —
        # exactly as it was.
        if camp_id != self.camp_id:
            self._refresh_camps()
            self._schedule_render()
            return

        self._roster_dirty = False
        self._teams_dirty = False

        remaining = self.database.list_camps()
        next_id = remaining[0].id if remaining else self.database.create_camp(FIRST_CAMP_NAME)
        self._load_camp(next_id)

    def _camp_name_error(self, camp_id: int | None, name: str) -> str | None:
        """The one definition of a legal camp name. The sidebar's inline editor
        validates against this too, so both routes refuse the same things."""
        name = name.strip()
        if not name:
            return "Indique um nome para o campo."

        taken = any(
            camp.name.lower() == name.lower() and camp.id != camp_id
            for camp in self.database.list_camps()
        )
        return f'Já existe um campo "{name}".' if taken else None

    def _ask_camp_name(self, title: str, initial: str, camp_id: int | None = None) -> str | None:
        """Returns a valid, unused camp name, or None if the user backed out.
        `camp_id` is the camp being named, which is excluded from the clash check."""
        while True:
            answer = ask_text(self, title, "Nome:", initial)
            if answer is None:
                return None

            error = self._camp_name_error(camp_id, answer)
            if error is not None:
                QMessageBox.warning(self, title, error)
                continue

            return answer.strip()

    # -- saving and loading ------------------------------------------------

    def save_camp(self) -> bool:
        self.database.save_roster(self.camp_id, self.all_participants)
        self._roster_dirty = False
        self._refresh_camps()
        self._schedule_render()
        self.statusBar().showMessage(
            f"Campo guardado — {len(self.all_participants)} participantes.", 4000
        )
        return True

    def save_teams(self) -> bool:
        """Saves the current teams as a named arrangement. The roster is written
        first, since arrangements reference the participants in them."""
        if not any(team.participants for team in self.teams):
            QMessageBox.information(
                self,
                "Sem equipas",
                "Não há equipas para guardar. Gere ou monte as equipas primeiro.",
            )
            return False

        existing = {a.name.lower(): a for a in self.database.list_arrangements(self.camp_id)}
        default = self.arrangement_name or f"Equipas {len(existing) + 1}"

        while True:
            answer = ask_text(self, "Guardar equipas", "Nome:", default)
            if answer is None:
                return False

            name = answer.strip()
            if not name:
                QMessageBox.warning(self, "Guardar equipas", "Indique um nome.")
                continue

            clash = existing.get(name.lower())
            if clash is not None and clash.id != self.arrangement_id:
                replace_it = ask_yes_no(
                    self,
                    "Substituir",
                    f'Já existem equipas guardadas com o nome "{clash.name}". Substituir?',
                )
                if not replace_it:
                    default = name
                    continue
            break

        self.database.save_roster(self.camp_id, self.all_participants)
        self.arrangement_id = self.database.save_arrangement(self.camp_id, name, self.teams)
        self.arrangement_name = name
        self._roster_dirty = False
        self._teams_dirty = False

        self._refresh_camps()
        self._schedule_render()
        self.statusBar().showMessage(f'Equipas guardadas como "{name}".', 4000)
        return True

    def load_arrangement(self, arrangement_id: int) -> None:
        """Loads saved teams picked from the sidebar."""
        if arrangement_id == self.arrangement_id and not self._teams_dirty:
            return
        if self._teams_dirty and not self._confirm_discard_teams():
            return

        teams = self.database.load_arrangement(arrangement_id, self.all_participants)
        if not teams:
            QMessageBox.warning(
                self, "Equipas guardadas", "Estas equipas guardadas já não têm participantes."
            )
            return

        self.teams = teams
        self.num_teams = len(teams)
        # Saved teams carry their own names; those become the ones to keep.
        self.team_names = {team.id: team.name for team in teams}
        self._set_team_count_input(self.num_teams)
        self.arrangement_id = arrangement_id
        self.arrangement_name = self.database.arrangement_name(arrangement_id)
        self.age_sort_direction = None
        self._teams_dirty = False

        self._schedule_render()
        self.statusBar().showMessage(f'Equipas "{self.arrangement_name}" carregadas.', 4000)

    def rename_arrangement(self, arrangement_id: int, name: str) -> None:
        """Applies a name typed into a saved-teams row. Written straight away,
        like a camp rename — the arrangement itself is already on disk."""
        name = name.strip()
        if self._arrangement_name_error(arrangement_id, name) is not None:
            return  # the editor's validator should have caught this already

        self.database.rename_arrangement(arrangement_id, name)
        if arrangement_id == self.arrangement_id:
            self.arrangement_name = name

        self._refresh_camps()
        self._schedule_render()
        self.statusBar().showMessage(f'Equipas guardadas renomeadas para "{name}".', 4000)

    def _arrangement_name_error(self, arrangement_id: int, name: str) -> str | None:
        """Saved teams only have to be unique within their own camp."""
        name = name.strip()
        if not name:
            return "Indique um nome para as equipas guardadas."

        camp_id = self.database.arrangement_camp(arrangement_id)
        if camp_id is None:
            return None

        taken = any(
            arrangement.name.lower() == name.lower() and arrangement.id != arrangement_id
            for arrangement in self.database.list_arrangements(camp_id)
        )
        return f'Já existem equipas guardadas com o nome "{name}".' if taken else None

    def delete_arrangement(self, arrangement_id: int) -> None:
        name = self.database.arrangement_name(arrangement_id) or ""
        confirmed = ask_yes_no(
            self,
            "Eliminar equipas guardadas",
            f'Eliminar "{name}"? Esta ação não pode ser desfeita.',
            dangerous=True,
        )
        if not confirmed:
            return

        self.database.delete_arrangement(arrangement_id)
        if arrangement_id == self.arrangement_id:
            # The teams stay on the board; they are just no longer a saved set.
            self.arrangement_id = None
            self.arrangement_name = None
            self._teams_dirty = True

        self._refresh_camps()
        self._schedule_render()

    def _set_team_count_input(self, count: int) -> None:
        """Syncs the picker without triggering a reset of the teams just loaded."""
        self.team_count_input.blockSignals(True)
        index = self.team_count_input.findData(count)
        if index >= 0:
            self.team_count_input.setCurrentIndex(index)
        self.team_count_input.blockSignals(False)

    def _confirm_discard(self, action: str) -> bool:
        """Asks what to do about unsaved work. Returns False to abort `action`."""
        if not self.is_dirty:
            return True

        answer = ask_save_discard_cancel(
            self,
            "Alterações não guardadas",
            f'"{self.camp_name}" tem alterações não guardadas.\nGuardar antes de {action}?',
        )

        if answer == CANCEL:
            return False
        if answer == DISCARD:
            return True

        if not self.save_camp():
            return False
        if self._teams_dirty and any(team.participants for team in self.teams):
            return self.save_teams()
        return True

    def _confirm_discard_teams(self) -> bool:
        return ask_yes_no(
            self,
            "Equipas não guardadas",
            "As equipas atuais não foram guardadas e serão substituídas. Continuar?",
        )

    def closeEvent(self, event) -> None:
        if not self._confirm_discard("sair"):
            event.ignore()
            return
        self.database.set_state(LAST_CAMP_KEY, str(self.camp_id))
        event.accept()

    # -- team actions -----------------------------------------------------

    def _change_team_count(self) -> None:
        if self._teams_dirty and any(team.participants for team in self.teams):
            if not self._confirm_discard_teams():
                self._set_team_count_input(self.num_teams)
                return

        self.num_teams = self.team_count_input.currentData()
        self.teams = empty_teams(self.num_teams)
        self._apply_team_names()
        self.arrangement_id = None
        self.arrangement_name = None
        self._teams_dirty = False
        self._schedule_render()

    def set_generation_mode(self, mode: str) -> None:
        """Grouping by age is a *mode* of generating, not a separate verb — so it
        is a choice next to the button, not a second button."""
        if mode not in ("balanced", "age"):
            return
        self.generation_mode = mode
        self._sync_mode()

    def set_show_nicknames(self, show: bool) -> None:
        """Alcunhas or full names, across the board and the sidebar. A view
        setting, so it is written straight to app_state and never marks the
        roster dirty."""
        self.show_nicknames = bool(show)
        # Both surfaces, whichever was used: `set_value` stays silent, so the
        # toolbar control being synced from the menu can't bounce back.
        self.show_nicknames_action.setChecked(self.show_nicknames)
        self.nickname_input.set_value("short" if self.show_nicknames else "full")
        self.database.set_state(SHOW_NICKNAMES_KEY, "1" if self.show_nicknames else "0")
        self._schedule_render()

    def _sync_mode(self) -> None:
        """The segmented control and the Modo menu are two views of one value."""
        self.mode_input.set_value(self.generation_mode)
        self.mode_balanced.setChecked(self.generation_mode == "balanced")
        self.mode_age.setChecked(self.generation_mode == "age")

    def generate_teams(self) -> None:
        if self.generation_mode == "age":
            self.teams = generate_age_grouped_teams(self.all_participants, self.num_teams)
        else:
            self.teams = generate_balanced_teams(self.all_participants, self.num_teams)
        self._on_teams_replaced()
        self._report_unseparated()

    def group_by_age(self) -> None:
        """Generates age-grouped teams regardless of the current mode."""
        self.teams = generate_age_grouped_teams(self.all_participants, self.num_teams)
        self._on_teams_replaced()
        self._report_unseparated()

    def _report_unseparated(self) -> None:
        """Separating conflicts is best effort, so say when it didn't come off —
        otherwise the red stripes look like the generator ignored them."""
        # Counted in people rather than pairs: three who all conflict with each
        # other are three people but three pairs, and the cards are what the
        # user is about to look at.
        count = len(self.conflicting_ids)
        if count:
            self.statusBar().showMessage(
                f"Não foi possível separar {count} participante"
                f"{'' if count == 1 else 's'} em conflito.",
                6000,
            )

    def clear_teams(self) -> None:
        self.teams = empty_teams(self.num_teams)
        self._on_teams_replaced()

    def _on_teams_replaced(self) -> None:
        """A fresh layout is no longer the arrangement that was loaded."""
        self._apply_team_names()
        self.arrangement_id = None
        self.arrangement_name = None
        self._teams_dirty = True
        self._schedule_render()

    def rename_team(self, team_id: str, name: str) -> None:
        """Applies a name typed into a team card. Renaming is unsaved work like
        any other change to the teams — `Guardar Equipas` writes it."""
        name = name.strip()
        if self._team_name_error(team_id, name) is not None:
            return  # the editor's validator should have caught this already

        for team in self.teams:
            if team.id == team_id:
                team.name = name
        self.team_names[team_id] = name
        self._teams_dirty = True
        self._schedule_render()

    def _team_name_error(self, team_id: str, name: str) -> str | None:
        """One definition of a legal team name, shared by every card's editor."""
        name = name.strip()
        if not name:
            return "Indique um nome para a equipa."

        taken = any(
            team.name.lower() == name.lower() and team.id != team_id for team in self.teams
        )
        return f'Já existe uma equipa "{name}".' if taken else None

    def _apply_team_names(self) -> None:
        """Puts the custom names back on freshly built teams."""
        for team in self.teams:
            custom = self.team_names.get(team.id)
            if custom:
                team.name = custom

    def sort_by_age(self) -> None:
        """Cycles none → ascending → descending → none, so the order the teams
        were built in is always reachable again."""
        nxt = {None: "asc", "asc": "desc", "desc": None}
        self.set_age_sort(nxt[self.age_sort_direction])

    def set_age_sort(self, direction: str | None) -> None:
        self.age_sort_direction = direction
        self.sort_none.setChecked(direction is None)
        self.sort_asc.setChecked(direction == "asc")
        self.sort_desc.setChecked(direction == "desc")
        self._schedule_render()

    # -- search -----------------------------------------------------------

    def set_search_query(self, query: str) -> None:
        """Nothing here marks anything dirty. A search reads the roster and
        changes how it is drawn; it never edits a participant and never moves
        one between teams."""
        if query == self.search_query:
            return
        self.search_query = query
        self._schedule_render()

    def clear_search(self) -> None:
        """Back to a full-strength board. Focus goes to the board rather than
        staying in an empty box, so Escape ends the search outright."""
        self.search_input.clear()
        self.board.setFocus()

    def focus_search(self) -> None:
        """Ctrl+F. Selects what is already there, so a second search is typed
        over the first rather than appended to it."""
        self.search_input.setFocus()
        self.search_input.selectAll()

    def _update_search_count(self, found: int) -> None:
        self.search_count.setVisible(self.searching)
        if self.searching:
            self.search_count.setText(f"{found} de {len(self.all_participants)}")

    # -- participant actions ----------------------------------------------

    def _find(self, participant_id: str) -> Participant | None:
        for participant in self.all_participants:
            if participant.id == participant_id:
                return participant
        return None

    def _assign_to_team(self, team_id: str, participant_id: str) -> None:
        participant = self._find(participant_id)
        if participant is None:
            return

        self._detach(participant_id)
        for team in self.teams:
            if team.id == team_id:
                team.participants.append(participant)
                break

        self._teams_dirty = True
        self._schedule_render()

    def unassign(self, participant_id: str) -> None:
        self._detach(participant_id)
        self._teams_dirty = True
        self._schedule_render()

    def _detach(self, participant_id: str) -> None:
        for team in self.teams:
            team.participants = [p for p in team.participants if p.id != participant_id]

    def add_participant(self, participant: Participant) -> None:
        self.all_participants.append(participant)
        self._roster_dirty = True
        self._hide_add_form()
        self._schedule_render()

    def remove_participant(self, participant_id: str) -> None:
        if participant_id in self.assigned_ids:
            self._teams_dirty = True
        # Nobody is left paired with someone who isn't on the roster.
        for participant in self.all_participants:
            participant.conflicts.discard(participant_id)
            participant.friends.discard(participant_id)
        self.all_participants = [p for p in self.all_participants if p.id != participant_id]
        self._detach(participant_id)
        self._roster_dirty = True
        self._schedule_render()

    def toggle_problematic(self, participant_id: str) -> None:
        participant = self._find(participant_id)
        if participant is None:
            return
        # Teams hold the same objects, so one flip shows up everywhere.
        participant.is_problematic = not participant.is_problematic
        self._roster_dirty = True
        self._schedule_render()

    def edit_nickname(self, participant_id: str) -> None:
        participant = self._find(participant_id)
        if participant is None:
            return

        # Prefilled with the short name in force, so the derived first + last
        # default is visible and can be edited rather than retyped.
        text = ask_text(
            self, "Alcunha", f"Alcunha de {participant.name}:", participant.short_name
        )
        if text is None:
            return

        # Emptying the box — or typing exactly what the app would have derived —
        # stores nothing, which is the way back to the automatic short name.
        nickname = text.strip()
        if nickname == participant.default_short_name:
            nickname = ""
        if nickname == participant.nickname:
            return

        # An alcunha describes the person, not the layout, so it is a roster
        # change — like a conflict, it outlives the teams on screen.
        participant.nickname = nickname
        self._roster_dirty = True
        self._schedule_render()

    def edit_conflicts(self, participant_id: str) -> None:
        participant = self._find(participant_id)
        if participant is None:
            return

        others = [p for p in self.all_participants if p.id != participant_id]
        chosen = pick_conflicts(self, participant, others, set(participant.conflicts))
        if chosen is None:
            return

        # A conflict describes the people, not the layout, so it is a roster
        # change — it outlives the teams it was recorded to keep apart.
        if set_conflicts(participant, chosen, self.all_participants):
            self._roster_dirty = True
            self._schedule_render()

    def edit_friends(self, participant_id: str) -> None:
        participant = self._find(participant_id)
        if participant is None:
            return

        others = [p for p in self.all_participants if p.id != participant_id]
        chosen = pick_friends(self, participant, others, set(participant.friends))
        if chosen is None:
            return

        # Like a conflict, this describes the people rather than the layout, so
        # it is a roster change and outlives the teams currently on screen. The
        # teams themselves are untouched: the draw does not act on friendships,
        # so recording one never moves anybody.
        if set_friends(participant, chosen, self.all_participants):
            self._roster_dirty = True
            self._schedule_render()

    def _toggle_add_form(self) -> None:
        if self.add_form.isVisible():
            self._hide_add_form()
            return
        self.add_form.show()
        self.add_form.focus_first_field()

    def _hide_add_form(self) -> None:
        self.add_form.hide()

    # -- import / export --------------------------------------------------

    def import_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Importar participantes", "", "Ficheiros CSV (*.csv);;Todos os ficheiros (*)"
        )
        if not path:
            return

        try:
            participants = read_participants(path)
        except CSVFormatError as error:
            QMessageBox.warning(self, "CSV inválido", str(error))
            return
        except OSError as error:
            QMessageBox.critical(self, "Erro ao ler o ficheiro", str(error))
            return

        if self.all_participants:
            replace_roster = ask_yes_no(
                self,
                "Importar CSV",
                f"Substituir os {len(self.all_participants)} participantes atuais "
                f"pelos {len(participants)} do ficheiro?",
            )
            if not replace_roster:
                return

        self.all_participants = participants
        self.teams = empty_teams(self.num_teams)
        self._apply_team_names()
        self.arrangement_id = None
        self.arrangement_name = None
        self._roster_dirty = True
        self._teams_dirty = False
        self._schedule_render()
        self.statusBar().showMessage(
            f"{len(participants)} participantes importados — ainda não guardados.", 6000
        )

    def export_pdf(self) -> None:
        if not any(team.participants for team in self.teams):
            QMessageBox.information(
                self,
                "Sem equipas",
                "Não há equipas para exportar. Gere as equipas primeiro.",
            )
            return

        suggestion = f"{self.arrangement_name or self.camp_name}.pdf"
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar equipas", suggestion, "Ficheiros PDF (*.pdf)"
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"

        from ..pdf_export import export_teams_pdf

        try:
            export_teams_pdf(self._displayed_teams(), path, self.show_nicknames)
        except OSError as error:
            QMessageBox.critical(self, "Erro ao exportar", str(error))
            return

        self.statusBar().showMessage(f"PDF guardado em {path}", 6000)

    def export_data(self) -> None:
        """Every camp in the database, as one portable file."""
        camps = self.database.list_camps()
        if not camps:
            QMessageBox.information(
                self, "Sem campos", "Não há campos para exportar."
            )
            return
        self._export([camp.id for camp in camps], "campos")

    def export_camp(self, camp_id: int) -> None:
        """One camp, from the sidebar's row menu."""
        self._export([camp_id], self.database.camp_name(camp_id) or "campo")

    def _export(self, camp_ids: list[int], suggestion: str) -> None:
        # An export writes what is *stored*, so unsaved work on the open camp
        # would silently not travel. Same three-way question as switching camps:
        # save first, export without it, or back out.
        if self.camp_id in camp_ids and not self._confirm_discard("exportar"):
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar dados",
            f"{suggestion}{FILE_EXTENSION}",
            f"Ficheiros do Gerador de Equipas (*{FILE_EXTENSION})",
        )
        if not path:
            return
        if not path.lower().endswith(FILE_EXTENSION):
            path += FILE_EXTENSION

        try:
            write_document(self.database, camp_ids, path)
        except OSError as error:
            QMessageBox.critical(self, "Erro ao exportar", str(error))
            return

        self.statusBar().showMessage(f"Dados guardados em {path}", 6000)

    def import_data(self) -> None:
        """Folds another database's camps into this one.

        Purely additive — a name already taken comes in as `… (2)`, nothing
        existing is touched, and the open camp is left exactly as it is. So
        there is no `_confirm_discard` here: an import cannot discard anything.
        The new camps land in the sidebar, and opening one goes through
        `_change_camp`, which asks about unsaved work on its own.
        """
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Importar dados",
            "",
            f"Ficheiros do Gerador de Equipas (*{FILE_EXTENSION});;Todos os ficheiros (*)",
        )
        if not path:
            return

        try:
            document = read_document(path)
            created = import_document(self.database, document)
        except TransferFormatError as error:
            QMessageBox.warning(self, "Ficheiro inválido", str(error))
            return
        except OSError as error:
            QMessageBox.critical(self, "Erro ao ler o ficheiro", str(error))
            return

        self._refresh_camps()
        if len(created) == 1:
            message = f'Campo "{created[0][1]}" importado.'
        else:
            message = f"{len(created)} campos importados."
        self.statusBar().showMessage(message, 6000)
