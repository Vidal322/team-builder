"""Headless tests for the desktop app.

Run with:  ./run-tests.sh      (or  .venv/bin/python tests/test_app.py )

Everything runs on Qt's "offscreen" platform, so no display is needed. The tests
drive the real widgets — including clicks on the custom-painted ⚠/✕ controls and
real drop events — rather than calling handlers directly, so the parts most
likely to break silently are covered. Dialogs (name prompts, confirmations) are
stubbed so the flows around them run end to end.
"""

from __future__ import annotations

import json
import os
import random
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QCloseEvent,
    QDragEnterEvent,
    QDropEvent,
    QKeySequence,
    QPixmap,
)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402

from team_builder import database as database_module  # noqa: E402
from team_builder import easter_egg  # noqa: E402
from team_builder.camaratas import MIXED, count_by_gender, describe_camaratas  # noqa: E402
from team_builder.csv_io import CSVFormatError, read_participants  # noqa: E402
from team_builder.database import Database, UnknownParticipantError  # noqa: E402
from team_builder.generator import (  # noqa: E402
    generate_age_grouped_teams,
    generate_balanced_teams,
)
from team_builder.search import matches, matching_ids, normalize  # noqa: E402
from team_builder.models import (  # noqa: E402
    Participant,
    are_friends,
    empty_teams,
    in_conflict,
    link_conflict,
    link_friend,
    sample_participants,
    unlink_friend,
)
from team_builder.pdf_export import export_teams_pdf  # noqa: E402
from team_builder.transfer import (  # noqa: E402
    FORMAT_VERSION,
    TransferFormatError,
    import_document,
    read_document,
    unique_camp_name,
    write_document,
)
from team_builder.main import ICON_NAME, install_icon  # noqa: E402
from team_builder.resources import asset_path  # noqa: E402
from team_builder.shading import (  # noqa: E402
    DARK_TEXT,
    RAMPS,
    contrast,
    resolve,
    shade,
    shade_map,
)
from team_builder.style import apply_theme  # noqa: E402
from team_builder.widgets.camp_sidebar import ROLE_SUMMARY, CampDelegate  # noqa: E402
from team_builder.widgets import main_window as main_window_module  # noqa: E402
from team_builder.widgets import prompts  # noqa: E402
from team_builder.widgets import toast as toast_module  # noqa: E402
from team_builder.widgets.main_window import MainWindow  # noqa: E402
from team_builder.widgets.participant_list import PARTICIPANT_MIME  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_CSV = os.path.join(os.path.dirname(HERE), "sample_participants.csv")

failures: list[str] = []


def check(label: str, condition: bool, extra: object = "") -> None:
    print(("PASS " if condition else "FAIL ") + label + (f" -> {extra}" if extra else ""))
    if not condition:
        failures.append(label)


# -- dialog stubs ---------------------------------------------------------


class FakePrompts:
    """Answers confirmations from a queue instead of showing them."""

    save_discard_cancel: list[str] = []
    yes_no: list[bool] = []
    seen: list[str] = []

    @classmethod
    def ask_save_discard_cancel(cls, parent, title, text):
        cls.seen.append(title)
        return cls.save_discard_cancel.pop(0)

    @classmethod
    def ask_yes_no(cls, parent, title, text, dangerous=False):
        cls.seen.append(title)
        return cls.yes_no.pop(0)


class FakeMessageBox:
    """Silences the informational boxes (warning/information/critical)."""

    @classmethod
    def warning(cls, parent, title, text, *args, **kwargs):
        return None

    information = warning
    critical = warning


class FakeTextPrompt:
    """Returns queued answers (None = cancelled) and records what was prefilled."""

    replies: list[str | None] = []
    prefilled: list[str] = []

    @classmethod
    def ask_text(cls, parent, title, label, text=""):
        cls.prefilled.append(text)
        return cls.replies.pop(0)


class FakePairPicker:
    """Stands in for one of the pair dialogs. `replies` is a queue of the sets
    it should hand back; None means the user cancelled. Each subclass keeps its
    own queue, so the two dialogs can't answer for each other."""

    replies: list[set[str] | None] = []
    seen: list[tuple[str, int, set[str]]] = []  # name, how many offered, preselected

    @classmethod
    def pick(cls, parent, participant, others, selected):
        cls.seen.append((participant.name, len(others), set(selected)))
        return cls.replies.pop(0)


class FakeConflictPicker(FakePairPicker):
    replies: list[set[str] | None] = []
    seen: list[tuple[str, int, set[str]]] = []

    @classmethod
    def pick_conflicts(cls, parent, participant, others, selected):
        return cls.pick(parent, participant, others, selected)


class FakeFriendPicker(FakePairPicker):
    replies: list[set[str] | None] = []
    seen: list[tuple[str, int, set[str]]] = []

    @classmethod
    def pick_friends(cls, parent, participant, others, selected):
        return cls.pick(parent, participant, others, selected)


class FakeFileDialog:
    """Answers the native file dialogs from a queue of paths ("" = cancelled),
    so the import/export flows can run end to end."""

    save_paths: list[str] = []
    open_paths: list[str] = []
    seen: list[str] = []  # the dialog titles asked for

    @classmethod
    def getSaveFileName(cls, parent, title, suggestion="", filters="", *args, **kwargs):
        cls.seen.append(title)
        return cls.save_paths.pop(0), filters

    @classmethod
    def getOpenFileName(cls, parent, title, directory="", filters="", *args, **kwargs):
        cls.seen.append(title)
        return cls.open_paths.pop(0), filters


def install_stubs() -> None:
    main_window_module.QMessageBox = FakeMessageBox
    main_window_module.QFileDialog = FakeFileDialog
    main_window_module.ask_text = FakeTextPrompt.ask_text
    main_window_module.ask_save_discard_cancel = FakePrompts.ask_save_discard_cancel
    main_window_module.ask_yes_no = FakePrompts.ask_yes_no
    main_window_module.pick_conflicts = FakeConflictPicker.pick_conflicts
    main_window_module.pick_friends = FakeFriendPicker.pick_friends
    # The easter egg rolls on every action; a stray toast mid-test would make
    # the GUI tests nondeterministic. `test_easter_egg` turns it back on.
    easter_egg.PROBABILITY = 0.0


# -- helpers ------------------------------------------------------------


def body_rect(list_widget, row: int):
    """The card rectangle the delegate painted, used to locate its icons."""
    return list_widget.visualRect(list_widget.model().index(row, 0)).adjusted(0, 1, -1, -2)


def drop_on(app, widget, participant_id: str) -> tuple[str, bool]:
    """Sends a real drag-enter + drop carrying a participant id."""
    mime = QMimeData()
    mime.setData(PARTICIPANT_MIME, participant_id.encode())
    position = QPointF(widget.rect().center())

    widget.dragEnterEvent(
        QDragEnterEvent(
            position.toPoint(),
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    hovering = widget.property("hover")

    drop = QDropEvent(
        position,
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.dropEvent(drop)
    app.processEvents()
    return hovering, drop.isAccepted()


def open_inline_editor(app, window, camp_id: int):
    """Starts the sidebar's rename editor on a camp and hands it back."""
    window.camp_sidebar.start_rename(camp_id)
    app.processEvents()
    return window.camp_sidebar._tree.viewport().findChild(QLineEdit, "campNameEditor")


def open_arrangement_editor(app, window, arrangement_id: int):
    """The same, on a saved-teams row nested under its camp."""
    window.camp_sidebar.start_arrangement_rename(arrangement_id)
    app.processEvents()
    return window.camp_sidebar._tree.viewport().findChild(QLineEdit, "campNameEditor")


def commit_inline_editor(app, editor) -> None:
    QTest.keyClick(editor, Qt.Key.Key_Return)
    # The rename is emitted a tick later, so the tree isn't rebuilt mid-close.
    for _ in range(3):
        app.processEvents()


def rename_inline(app, window, camp_id: int, name: str) -> None:
    editor = open_inline_editor(app, window, camp_id)
    editor.setText(name)
    commit_inline_editor(app, editor)


def rename_arrangement_inline(app, window, arrangement_id: int, name: str) -> None:
    editor = open_arrangement_editor(app, window, arrangement_id)
    editor.setText(name)
    commit_inline_editor(app, editor)


def membership(teams) -> list[list[str]]:
    return [[p.name for p in team.participants] for team in teams]


# -- tests --------------------------------------------------------------


def test_generators() -> None:
    roster = sample_participants()

    sizes = [len(t.participants) for t in generate_balanced_teams(roster, 4)]
    check("balanced: everyone placed", sum(sizes) == 9, sizes)
    check("balanced: sizes differ by at most one", max(sizes) - min(sizes) <= 1, sizes)

    teams = generate_age_grouped_teams(roster, 4)
    sizes = [len(t.participants) for t in teams]
    check("age grouped: 9 into 4", sorted(sizes) == [2, 2, 2, 3], sizes)
    ages = [[p.age for p in t.participants] for t in teams]
    check("age grouped: bands ascend", all(a[-1] <= b[0] for a, b in zip(ages, ages[1:])), ages)

    check(
        "empty roster is harmless",
        all(not t.participants for t in generate_balanced_teams([], 3)),
    )


def test_generator_conflicts() -> None:
    """Conflicting pairs are kept apart without bending the size rule."""
    roster = sample_participants()
    one, other = roster[0], roster[1]
    link_conflict(one, other)

    def together(teams) -> bool:
        return any(
            one in team.participants and other in team.participants for team in teams
        )

    runs = [generate_balanced_teams(roster, 3) for _ in range(20)]
    check("balanced: conflicting pair never share a team", not any(together(t) for t in runs))
    check(
        "balanced: conflicts don't cost the size rule",
        all(sorted(len(t.participants) for t in teams) == [3, 3, 3] for teams in runs),
    )
    check(
        "balanced: everyone still placed exactly once",
        all(
            sorted(p.id for t in teams for p in t.participants) == sorted(p.id for p in roster)
            for teams in runs
        ),
    )

    # Ana (12) and Carla (13) land in the same age band, so separating them
    # takes a swap across a boundary rather than falling out of the sort.
    banded = sample_participants()
    link_conflict(banded[0], banded[2])
    teams = generate_age_grouped_teams(banded, 3)
    check(
        "age grouped: conflicting pair separated",
        not any(
            banded[0] in t.participants and banded[2] in t.participants for t in teams
        ),
    )
    check(
        "age grouped: bands keep their sizes",
        sorted(len(t.participants) for t in teams) == [3, 3, 3],
    )
    check(
        "age grouped: everyone still placed exactly once",
        sorted(p.id for t in teams for p in t.participants) == sorted(p.id for p in banded),
    )

    # Three who all conflict cannot go into two teams. Best effort means giving
    # up on the separation, never on producing a usable board.
    crowded = sample_participants()[:4]
    link_conflict(crowded[0], crowded[1])
    link_conflict(crowded[1], crowded[2])
    link_conflict(crowded[0], crowded[2])
    for label, generate in (
        ("balanced", generate_balanced_teams),
        ("age grouped", generate_age_grouped_teams),
    ):
        teams = generate(crowded, 2)
        check(
            f"{label}: impossible conflicts still produce whole teams",
            sorted(len(t.participants) for t in teams) == [2, 2]
            and sorted(p.id for t in teams for p in t.participants)
            == sorted(p.id for p in crowded),
        )


def test_generator_ignores_friends() -> None:
    """A friendship is a note on the roster, not an instruction to the draw.

    Checked by generating from the same seed with and without the pair recorded:
    if either strategy read `friends` at all — to join the pair or, just as
    wrong, to spread them out — the two boards would differ somewhere.
    """
    roster = sample_participants()
    one, other = roster[0], roster[2]

    def membership(teams):
        return [sorted(p.id for p in team.participants) for team in teams]

    for label, generate in (
        ("balanced", generate_balanced_teams),
        ("age grouped", generate_age_grouped_teams),
    ):
        random.seed(20260808)
        without = membership(generate(roster, 3))
        link_friend(one, other)
        random.seed(20260808)
        with_friends = membership(generate(roster, 3))
        unlink_friend(one, other)

        check(f"{label}: a friendship does not change the draw", with_friends == without)

    # And it survives the round trip the generators put the roster through.
    link_friend(one, other)
    teams = generate_balanced_teams(roster, 3)
    check(
        "generator: friendships are left on the roster untouched",
        are_friends(one, other)
        and sorted(p.id for t in teams for p in t.participants)
        == sorted(p.id for p in roster),
    )
    unlink_friend(one, other)


def test_nicknames() -> None:
    """The short name shown when "Mostrar alcunhas" is on."""
    check(
        "nickname: derived from first and last name",
        _person("Ana Maria Silva Costa", "female", "B", 12).short_name == "Ana Costa",
    )
    check(
        "nickname: two-word name is already short",
        _person("Ana Costa", "female", "B", 12).short_name == "Ana Costa",
    )
    check(
        "nickname: single word left alone",
        _person("Ana", "female", "B", 12).short_name == "Ana",
    )

    given = Participant(name="Ana Maria Silva Costa", nickname="Aninhas",
                        room="B", gender="female", age=12)
    check("nickname: an alcunha wins over the derived name", given.short_name == "Aninhas")
    check("nickname: full name shown when the setting is off", given.display_name(False)
          == "Ana Maria Silva Costa")
    check("nickname: alcunha shown when it is on", given.display_name(True) == "Aninhas")


def test_csv() -> None:
    rows = read_participants(SAMPLE_CSV)
    check("csv: sample parses", len(rows) == 9, len(rows))
    check(
        "csv: fields and accents",
        rows[0].name == "Ana" and rows[0].gender == "female" and rows[0].age == 12
        and rows[-1].name == "Inês",
        rows[-1].name,
    )

    with tempfile.TemporaryDirectory() as directory:
        def write(name: str, text: str) -> str:
            path = os.path.join(directory, name)
            with open(path, "w", encoding="utf-8-sig") as handle:
                handle.write(text)
            return path

        rows = read_participants(
            write("pt.csv", "name,room,gender,age\nJoão,A,masculino,9\n\nMaria,B,F,11\n")
        )
        check(
            "csv: portuguese genders and blank lines",
            len(rows) == 2 and rows[0].gender == "male" and rows[1].gender == "female",
        )

        # The alcunha column is optional in both spellings, and a file without
        # it — every roster exported before the feature — must still import.
        check(
            "csv: nickname column read when present",
            rows[0].nickname == "" and read_participants(SAMPLE_CSV)[0].nickname == "Aninhas",
        )
        rows = read_participants(
            write("alcunha.csv", "name,alcunha,room,gender,age\nJoão Silva,Jó,A,m,9\n")
        )
        check("csv: portuguese header accepted", rows[0].nickname == "Jó", rows[0].nickname)

        for name, text, expected in [
            ("missing.csv", "nome,sala\nx,y\n", "name"),
            ("age.csv", "name,room,gender,age\nX,A,male,dez\n", "Linha 2"),
            ("gender.csv", "name,room,gender,age\nX,A,alien,9\n", "Linha 2"),
        ]:
            try:
                read_participants(write(name, text))
                check(f"csv: {name} rejected", False)
            except CSVFormatError as error:
                check(f"csv: {name} rejected", expected in str(error), str(error))


def _person(name: str, gender: str, room: str, age: int) -> Participant:
    return Participant(name=name, gender=gender, room=room, age=age)


def test_search() -> None:
    """What counts as a match, on its own — no widgets involved."""
    ines = Participant(name="Inês Sofia Ferrão", gender="female", room="D", age=11)
    ana = Participant(
        name="Ana Maria Silva Costa", nickname="Aninhas", gender="female", room="B", age=12
    )
    roster = [ines, ana]

    check("search: normalize folds case and accents", normalize("Inês") == normalize("INES"))
    check("search: an accented query finds the plain name", matches(ines, "ines"))
    check("search: a plain query finds the accented name", matches(ines, "Inês"))
    check("search: case is ignored", matches(ana, "ANA MARIA"))
    check("search: matches mid-name, not just the start", matches(ana, "silva"))
    check("search: surrounding spaces are trimmed", matches(ana, "  ana  "))
    check("search: a name that isn't there matches nobody", not matches(ana, "bruno"))

    # The alcunha is searchable whether or not the cards are currently showing
    # it — what is findable must not depend on a view setting.
    check("search: matches on the alcunha", matches(ana, "aninhas"))
    # Someone with no alcunha of their own is not findable by the first+last
    # name the app derives for display: "Inês Ferrão" is not text she owns.
    check(
        "search: the derived short name is not searchable",
        ines.short_name == "Inês Ferrão" and not matches(ines, "Inês Ferrão"),
        ines.short_name,
    )

    check("search: an empty query matches nobody", matching_ids(roster, "") == set())
    check("search: so does a blank one", matching_ids(roster, "   ") == set())
    check(
        "search: matching_ids returns everyone found",
        matching_ids(roster, "a") == {ines.id, ana.id},
    )
    check("search: and only them", matching_ids(roster, "aninhas") == {ana.id})


def test_camaratas() -> None:
    roster = [
        _person("Ana", "female", "B", 12),
        _person("Bruno", "male", "A", 10),
        _person("Carla", "female", "B", 13),
        _person("Daniel", "male", "C", 14),
        _person("Eva", "female", "D", 15),
        _person("Filipe", "male", "C", 14),
        _person("Gabriela", "female", "B", 9),
        _person("Hugo", "male", "A", 8),
        _person("Inês", "female", "D", 11),
    ]
    camaratas = describe_camaratas(roster)
    by_name = {c.name: c for c in camaratas}

    check("camaratas: one per room in use", sorted(by_name) == ["A", "B", "C", "D"])
    check(
        "camaratas: girls first, then boys, each youngest first",
        [c.name for c in camaratas] == ["B", "D", "A", "C"],
        [c.name for c in camaratas],
    )
    check(
        "camaratas: gender taken from the members",
        [by_name[n].gender for n in "ABCD"] == ["male", "female", "male", "female"],
    )
    check("camaratas: ranked within the gender", by_name["B"].rank == 0 and by_name["D"].rank == 1)
    check("camaratas: ranks restart per gender", by_name["A"].rank == 0 and by_name["C"].rank == 1)
    check("camaratas: rank_count is the gender's own", by_name["A"].rank_count == 2)
    check("camaratas: average age", round(by_name["B"].average_age, 2) == 11.33)
    check("camaratas: size and age range", by_name["D"].size == 2 and by_name["D"].age_range == (11, 15))
    check("camaratas: age label", by_name["C"].age_label == "14 anos", by_name["C"].age_label)
    check(
        "camaratas: counted per gender",
        count_by_gender(camaratas) == {"female": 2, "male": 2},
        count_by_gender(camaratas),
    )

    # A camarata holding both genders is a fault in the data: it is reported,
    # but it takes no place in either gender's age order.
    mixed_roster = roster + [_person("Rui", "male", "B", 12)]
    mixed = {c.name: c for c in describe_camaratas(mixed_roster)}
    check("camaratas: mixed detected", mixed["B"].gender == MIXED and mixed["B"].is_mixed)
    check("camaratas: mixed has no rank", mixed["B"].rank is None)
    check("camaratas: mixed listed last", describe_camaratas(mixed_roster)[-1].name == "B")
    check(
        "camaratas: mixed leaves the other gender's ranks alone",
        mixed["A"].rank == 0 and mixed["C"].rank == 1,
    )
    check(
        "camaratas: deriving never flags participants",
        not any(p.is_problematic for p in mixed_roster),
    )
    check(
        "camaratas: the one remaining girls' camarata is unranked-but-first",
        mixed["D"].rank == 0 and mixed["D"].rank_count == 1,
    )

    # Someone with no camarata typed is simply not in one — filing them under
    # "Sem camarata" would report a permanent mixed-gender fault.
    blank = describe_camaratas(roster + [_person("Zé", "male", "", 11)])
    check("camaratas: blank room excluded", [c.name for c in blank] == ["B", "D", "A", "C"])
    check("camaratas: empty roster", describe_camaratas([]) == [])

    # Equal averages must not let the order — and so the colours — wobble.
    tied = [
        _person("Um", "male", "Z", 10),
        _person("Dois", "male", "Y", 10),
    ]
    check(
        "camaratas: ties broken deterministically",
        [c.name for c in describe_camaratas(tied)] == ["Y", "Z"],
    )


def test_shades() -> None:
    for gender in ("female", "male"):
        light, strong = RAMPS[gender]
        alone = shade(gender, 0, 1)
        check(
            f"shade: a lone {gender} camarata sits on the light end",
            (alone.background, alone.border) == light,
            (alone.background, alone.border),
        )
        check(
            f"shade: {gender} youngest is the light end",
            shade(gender, 0, 4).background == light[0],
        )
        check(
            f"shade: {gender} oldest is the strong end",
            shade(gender, 3, 4).background == strong[0],
        )
        ramp = [shade(gender, rank, 5) for rank in range(5)]
        check(
            f"shade: {gender} darkens with every rank",
            all(
                contrast(step.background, "#ffffff") < contrast(later.background, "#ffffff")
                for step, later in zip(ramp, ramp[1:])
            ),
        )
        check(
            f"shade: {gender} text stays readable at every rank",
            all(
                contrast(s.background, s.text) >= 4.5
                for count in range(1, 9)
                for s in (shade(gender, rank, count) for rank in range(count))
            ),
        )
        # The ramp deliberately stays on the dark-text side of the contrast
        # dead zone, so the foreground never has to flip mid-list.
        check(
            f"shade: {gender} keeps one text colour across the ramp",
            {shade(gender, rank, 6).text for rank in range(6)} == {DARK_TEXT},
        )

    camaratas = describe_camaratas(
        [
            _person("Ana", "female", "B", 12),
            _person("Eva", "female", "D", 15),
            _person("Rui", "male", "B", 12),
        ]
    )
    shades = shade_map(camaratas)
    check("shade: every camarata is in the map", sorted(shades) == ["B", "D"])
    check(
        "shade: a mixed camarata keeps the member's own hue",
        resolve(shades, "B", "female").background == RAMPS["female"][0][0]
        and resolve(shades, "B", "male").background == RAMPS["male"][0][0],
    )
    check("shade: a mixed camarata is dashed", resolve(shades, "B", "male").dashed)
    check("shade: a sound camarata is not", not resolve(shades, "D", "female").dashed)
    check(
        "shade: no camarata falls back to the plain gender colour",
        resolve(shades, "", "male").background == RAMPS["male"][0][0]
        and not resolve(shades, "", "male").dashed,
    )


def test_migration() -> None:
    """A database written before the newest migration is brought forward on open
    rather than failing — checked against whatever the newest one currently is."""
    import sqlite3

    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "old.db")

        # A database one migration behind, with a participant already in it.
        connection = sqlite3.connect(path)
        for version, script in enumerate(database_module.MIGRATIONS[:-1], start=1):
            connection.executescript(script)
            connection.execute(f"PRAGMA user_version = {version}")
        connection.execute(
            "INSERT INTO camp (name, created_at, updated_at) VALUES ('Antigo', '', '')"
        )
        connection.execute(
            """
            INSERT INTO participant (camp_id, uid, name, room, gender, age, position)
            VALUES (1, 'u1', 'Ana Maria Silva Costa', 'B', 'female', 12, 0)
            """
        )
        connection.commit()
        connection.close()

        database = Database(path)
        roster = database.load_roster(1)
        check(
            "migration: an older roster still loads",
            len(roster) == 1 and roster[0].name == "Ana Maria Silva Costa",
            roster,
        )
        check("migration: existing rows get an empty alcunha", roster[0].nickname == "")
        check(
            "migration: and fall back to the derived short name",
            roster[0].short_name == "Ana Costa",
        )
        check(
            "migration: the roster is usable once brought forward",
            not roster[0].conflicts and not roster[0].friends,
        )
        # The pair tables the load queries must all exist afterwards, whichever
        # version the file started at.
        roster[0].nickname = "Aninhas"
        database.save_roster(1, roster)
        check(
            "migration: and can be saved back",
            database.load_roster(1)[0].nickname == "Aninhas",
        )
        database.close()


def _populated(database: Database, name: str = "Verão 2026") -> int:
    """A camp carrying everything an export has to preserve: alcunhas, a flag,
    a conflict, a friendship, and two arrangements with renamed teams."""
    camp_id = database.create_camp(name)
    roster = sample_participants()
    roster[2].is_problematic = True
    link_conflict(roster[0], roster[4])
    link_friend(roster[1], roster[3])
    database.save_roster(camp_id, roster)

    first = empty_teams(2)
    first[0].name = "Leões"
    first[0].participants = roster[:5]
    first[1].participants = roster[5:]
    database.save_arrangement(camp_id, "Equipas dia 1", first)

    second = empty_teams(3)
    for index, person in enumerate(roster):
        second[index % 3].participants.append(person)
    database.save_arrangement(camp_id, "Jogos da tarde", second)
    return camp_id


def test_transfer() -> None:
    """The .equipas round trip: everything survives it, importing only ever
    adds, and a bad file is rejected before anything is written."""
    with tempfile.TemporaryDirectory() as directory:
        source = Database(os.path.join(directory, "origem.db"))
        camp_id = _populated(source)
        original = source.load_roster(camp_id)
        path = os.path.join(directory, "tudo.equipas")
        write_document(source, [camp_id], path)

        check("transfer: file written", os.path.exists(path))
        document = read_document(path)
        check("transfer: one camp in the file", len(document["camps"]) == 1)
        check(
            "transfer: schema version recorded",
            document["schema_version"] == source.schema_version(),
        )

        target = Database(os.path.join(directory, "destino.db"))
        created = import_document(target, document)
        check("transfer: camp created on import", len(created) == 1)
        new_id, new_name = created[0]
        check("transfer: name kept", new_name == "Verão 2026", new_name)

        imported = target.load_roster(new_id)
        check(
            "transfer: roster round-trips in order",
            [p.name for p in imported] == [p.name for p in original],
        )
        check(
            "transfer: uids are preserved",
            [p.id for p in imported] == [p.id for p in original],
        )
        check(
            "transfer: every field round-trips",
            all(
                (a.room, a.gender, a.age, a.nickname, a.is_problematic)
                == (b.room, b.gender, b.age, b.nickname, b.is_problematic)
                for a, b in zip(imported, original)
            ),
        )
        check(
            "transfer: conflicts round-trip symmetrically",
            in_conflict(imported[0], imported[4])
            and imported[4].id in imported[0].conflicts
            and imported[0].id in imported[4].conflicts,
        )
        check(
            "transfer: friends round-trip symmetrically",
            are_friends(imported[1], imported[3]),
        )
        check(
            "transfer: the two relations stay apart",
            not imported[0].friends and not imported[1].conflicts,
        )

        arrangements = target.list_arrangements(new_id)
        check(
            "transfer: both arrangements round-trip",
            sorted(a.name for a in arrangements) == ["Equipas dia 1", "Jogos da tarde"],
            [a.name for a in arrangements],
        )
        saved = next(a for a in arrangements if a.name == "Equipas dia 1")
        teams = target.load_arrangement(saved.id, imported)
        check("transfer: team names round-trip", teams[0].name == "Leões", teams[0].name)
        check(
            "transfer: team keys round-trip",
            [team.id for team in teams] == ["team-1", "team-2"],
            [team.id for team in teams],
        )
        check(
            "transfer: membership round-trips",
            [p.name for p in teams[0].participants] == [p.name for p in original[:5]],
        )
        check(
            "transfer: members are the roster's own objects",
            all(person in imported for team in teams for person in team.participants),
        )

        # Importing into the database it came from must add, never overwrite.
        again = import_document(source, read_document(path))
        check("transfer: a taken name is renamed", again[0][1] == "Verão 2026 (2)", again)
        check("transfer: the original is untouched", len(source.list_camps()) == 2)
        check(
            "transfer: the original roster is untouched",
            [p.name for p in source.load_roster(camp_id)] == [p.name for p in original],
        )
        third = import_document(source, read_document(path))
        check("transfer: and again as (3)", third[0][1] == "Verão 2026 (3)", third)

        check(
            "transfer: unique_camp_name ignores case",
            unique_camp_name({"campo 1"}, "Campo 1") == "Campo 1 (2)",
        )

        # Several camps in one file, exported and imported together.
        _populated(source, "Inverno 2026")
        every = os.path.join(directory, "varios.equipas")
        write_document(source, [c.id for c in source.list_camps()], every)
        many = Database(os.path.join(directory, "muitos.db"))
        check(
            "transfer: every camp travels in one file",
            len(import_document(many, read_document(every))) == 4,
        )
        many.close()

        # -- rejected files, none of which may leave anything behind --------
        before = len(target.list_camps())

        def rejects(label: str, text: str) -> None:
            bad = os.path.join(directory, "mau.equipas")
            with open(bad, "w", encoding="utf-8") as handle:
                handle.write(text)
            try:
                import_document(target, read_document(bad))
            except TransferFormatError:
                check(f"transfer: rejects {label}", True)
            else:
                check(f"transfer: rejects {label}", False)
            check(f"transfer: {label} left nothing behind", len(target.list_camps()) == before)

        good = json.dumps(document, ensure_ascii=False)
        rejects("a file that isn't JSON", "isto não é json {{{")
        rejects("another app's JSON", '{"format": "outra-coisa", "camps": []}')
        rejects("a file with no camps", json.dumps({**document, "camps": []}))

        future = json.loads(good)
        future["format_version"] = FORMAT_VERSION + 1
        rejects("a newer format version", json.dumps(future))

        nameless = json.loads(good)
        del nameless["camps"][0]["participants"][0]["name"]
        rejects("a participant with no name", json.dumps(nameless))

        wrong_gender = json.loads(good)
        wrong_gender["camps"][0]["participants"][0]["gender"] = "x"
        rejects("an invalid gender", json.dumps(wrong_gender))

        wrong_age = json.loads(good)
        wrong_age["camps"][0]["participants"][0]["age"] = "dez"
        rejects("an age that isn't a number", json.dumps(wrong_age))

        stranger = json.loads(good)
        stranger["camps"][0]["arrangements"][0]["teams"][0]["members"].append("desconhecido")
        rejects("a team naming somebody off the roster", json.dumps(stranger))

        # A camp that fails halfway must take the camps before it with it: the
        # second one here is fine, the third names a stranger.
        partial = json.loads(good)
        partial["camps"] = [
            json.loads(good)["camps"][0],
            json.loads(json.dumps(stranger))["camps"][0],
        ]
        partial["camps"][0]["name"] = "Primeiro"
        partial["camps"][1]["name"] = "Segundo"
        broken = os.path.join(directory, "meio.equipas")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(partial))
        try:
            read_document(broken)
        except TransferFormatError:
            check("transfer: the bad camp is caught before any write", True)
        else:
            check("transfer: the bad camp is caught before any write", False)
        check("transfer: nothing was created", len(target.list_camps()) == before)

        # `read_document` catches all of the above, so `import_document`'s own
        # rollback is only reached if a write fails for some other reason. Drive
        # it with a document that skipped validation, or it stays untested.
        unchecked = json.loads(good)
        unchecked["camps"] = [json.loads(good)["camps"][0], json.loads(good)["camps"][0]]
        unchecked["camps"][0]["name"] = "Fica pelo caminho"
        unchecked["camps"][1]["arrangements"][0]["teams"][0]["members"].append("fantasma")
        try:
            import_document(target, unchecked)
        except TransferFormatError:
            check("transfer: a failed write is rolled back", True)
        else:
            check("transfer: a failed write is rolled back", False)
        check(
            "transfer: rollback takes the earlier camps too",
            len(target.list_camps()) == before,
            [c.name for c in target.list_camps()],
        )

        source.close()
        target.close()


def test_transfer_window(app: QApplication, directory: str) -> None:
    """Export and import driven through the window, dialogs and all."""
    path = os.path.join(directory, "janela.equipas")
    database = Database(os.path.join(directory, "transfer.db"))
    window = MainWindow(database)
    window.show()
    window.save_camp()
    app.processEvents()

    FakeFileDialog.save_paths = [path]
    window.export_data()
    check("window: export writes the file", os.path.exists(path))
    check(
        "window: export reports where it went",
        path in window.statusBar().currentMessage(),
        window.statusBar().currentMessage(),
    )

    # Cancelling must write nothing — and not raise on the way out.
    missing = os.path.join(directory, "cancelado.equipas")
    FakeFileDialog.save_paths = [""]
    window.export_data()
    check("window: a cancelled export writes nothing", not os.path.exists(missing))

    # The extension is added when the user doesn't type it, as the PDF export does.
    bare = os.path.join(directory, "sem-extensao")
    FakeFileDialog.save_paths = [bare]
    window.export_data()
    check("window: the extension is appended", os.path.exists(bare + ".equipas"))

    other = Database(os.path.join(directory, "recebe.db"))
    receiver = MainWindow(other)
    receiver.show()
    app.processEvents()
    before = receiver.camp_id

    FakeFileDialog.open_paths = [path]
    receiver.import_data()
    app.processEvents()
    check(
        "window: the imported camp is listed",
        "Campo 1 (2)" in receiver.camp_sidebar.camp_names(),
        receiver.camp_sidebar.camp_names(),
    )
    check("window: import stays on the open camp", receiver.camp_id == before)
    check(
        "window: import names the camp it added",
        "Campo 1 (2)" in receiver.statusBar().currentMessage(),
        receiver.statusBar().currentMessage(),
    )

    # An import must never bin unsaved work — no confirmation, no change on screen.
    receiver.all_participants[0].name = "Alterado"
    receiver._roster_dirty = True
    FakeTextPrompt.replies = []
    FakePrompts.save_discard_cancel = []
    FakeFileDialog.open_paths = [path]
    receiver.import_data()
    app.processEvents()
    check("window: import leaves the board alone", receiver.all_participants[0].name == "Alterado")
    check("window: import keeps the unsaved marker", receiver.is_dirty)

    # A file that isn't ours is refused, and adds nothing.
    count = len(other.list_camps())
    FakeFileDialog.open_paths = [os.path.join(os.path.dirname(HERE), "sample_participants.csv")]
    receiver.import_data()
    check("window: a CSV is refused as data", len(other.list_camps()) == count)

    # Exporting the open camp with unsaved work asks first; cancelling backs out.
    FakePrompts.save_discard_cancel = [prompts.CANCEL]
    FakeFileDialog.save_paths = []  # popping one would raise, which is the point
    receiver.export_data()
    check("window: a cancelled prompt aborts the export", True)

    database.close()
    other.close()


def test_database() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "nested", "camps.db")
        database = Database(path)
        check("db: file created with parent directories", os.path.exists(path))

        camp_id = database.create_camp("Verão 2026")
        check("db: camp created", database.camp_name(camp_id) == "Verão 2026")

        roster = sample_participants()
        roster[2].is_problematic = True
        link_conflict(roster[0], roster[4])
        link_friend(roster[1], roster[3])
        database.save_roster(camp_id, roster)

        loaded = database.load_roster(camp_id)
        check(
            "db: conflicts round-trip symmetrically",
            in_conflict(loaded[0], loaded[4])
            and loaded[4].id in loaded[0].conflicts
            and loaded[0].id in loaded[4].conflicts,
        )
        check("db: uninvolved participants have no conflicts", not loaded[1].conflicts)
        check(
            "db: friends round-trip symmetrically",
            are_friends(loaded[1], loaded[3])
            and loaded[3].id in loaded[1].friends
            and loaded[1].id in loaded[3].friends,
        )
        # The two relations share a shape but not a table: a conflict must not
        # come back as a friendship, or the board would mark the wrong pairs.
        check(
            "db: the two relations stay apart",
            not loaded[0].friends and not loaded[1].conflicts,
        )

        check(
            "db: alcunhas round-trip",
            loaded[0].nickname == "Aninhas" and loaded[1].nickname == "",
            loaded[0].nickname,
        )
        # Changing one has to survive an in-place update, not just the insert.
        loaded[1].nickname = "Bruninho"
        database.save_roster(camp_id, loaded)
        check(
            "db: an alcunha added later is updated in place",
            database.load_roster(camp_id)[1].nickname == "Bruninho",
        )

        # Deleting a participant has to take their pairs with them, or the
        # survivor keeps pointing at somebody who no longer exists.
        database.save_roster(camp_id, [p for p in loaded if p.id != loaded[4].id])
        survivor = next(p for p in database.load_roster(camp_id) if p.id == loaded[0].id)
        check("db: removing a participant clears their pairs", not survivor.conflicts)
        database.save_roster(camp_id, [p for p in loaded if p.id != loaded[3].id])
        friend = next(p for p in database.load_roster(camp_id) if p.id == loaded[1].id)
        check("db: and their friendships too", not friend.friends)

        database.save_roster(camp_id, roster)
        loaded = database.load_roster(camp_id)
        check("db: roster round-trips in order", [p.name for p in loaded] == [p.name for p in roster])
        check("db: uids preserved", [p.id for p in loaded] == [p.id for p in roster])
        check(
            "db: fields round-trip",
            loaded[2].is_problematic and loaded[0].gender == "female" and loaded[0].age == 12,
        )

        summary = database.list_camps()[0]
        check("db: camp summary counts", summary.participants == 9 and summary.arrangements == 0)

        teams = generate_age_grouped_teams(loaded, 3)
        expected = membership(teams)
        arrangement_id = database.save_arrangement(camp_id, "Equipas dia 1", teams)

        arrangements = database.list_arrangements(camp_id)
        check("db: arrangement listed", len(arrangements) == 1 and arrangements[0].name == "Equipas dia 1")
        check(
            "db: arrangement counts",
            arrangements[0].teams == 3 and arrangements[0].members == 9,
            arrangements[0],
        )

        restored = database.load_arrangement(arrangement_id, loaded)
        check("db: arrangement round-trips", membership(restored) == expected, membership(restored))
        check(
            "db: loaded teams reuse roster objects",
            all(p is next(x for x in loaded if x.id == p.id) for t in restored for p in t.participants),
        )
        check(
            "db: team names and keys kept",
            [t.name for t in restored] == [t.name for t in teams]
            and [t.id for t in restored] == [t.id for t in teams],
        )

        # Saving the roster again must not disturb saved arrangements.
        loaded[0].name = "Ana Maria"
        database.save_roster(camp_id, loaded)
        again = database.load_arrangement(arrangement_id, database.load_roster(camp_id))
        check(
            "db: re-saving roster keeps arrangements",
            [len(t.participants) for t in again] == [len(t.participants) for t in restored],
            [len(t.participants) for t in again],
        )
        check("db: roster edits visible in arrangements", "Ana Maria" in [p.name for t in again for p in t.participants])

        # Saving under the same name replaces, not duplicates.
        database.save_arrangement(camp_id, "Equipas dia 1", generate_balanced_teams(loaded, 2))
        arrangements = database.list_arrangements(camp_id)
        check("db: same name replaces", len(arrangements) == 1 and arrangements[0].teams == 2)

        database.save_arrangement(camp_id, "Jogos da tarde", generate_balanced_teams(loaded, 4))
        check("db: second arrangement added", len(database.list_arrangements(camp_id)) == 2)

        database.rename_arrangement(arrangement_id, "Equipas da manhã")
        check("db: arrangement renamed", database.arrangement_name(arrangement_id) == "Equipas da manhã")
        check("db: arrangement knows its camp", database.arrangement_camp(arrangement_id) == camp_id)

        # Saved-teams names only have to be unique inside their own camp.
        other_camp = database.create_camp("Inverno 2026")
        database.save_roster(other_camp, sample_participants())
        database.save_arrangement(
            other_camp, "Equipas da manhã", generate_balanced_teams(database.load_roster(other_camp), 2)
        )
        check(
            "db: same arrangement name allowed in another camp",
            [a.name for a in database.list_arrangements(other_camp)] == ["Equipas da manhã"]
            and len(database.list_arrangements(camp_id)) == 2,
        )
        database.delete_camp(other_camp)

        # Removing a participant from the roster deletes the row and, through the
        # cascade, removes them from saved teams. Checked against what the
        # database returns, not against the list passed in.
        remaining = [p for p in database.load_roster(camp_id) if p.name != "Bruno"]
        database.save_roster(camp_id, remaining)

        stored_roster = database.load_roster(camp_id)
        check(
            "db: removed participant deleted from roster",
            len(stored_roster) == 8 and "Bruno" not in [p.name for p in stored_roster],
            [p.name for p in stored_roster],
        )
        names = [
            p.name
            for t in database.load_arrangement(arrangements[0].id, stored_roster)
            for p in t.participants
        ]
        check("db: removed participant leaves saved teams", "Bruno" not in names and len(names) == 8, len(names))

        # An arrangement referencing an unsaved participant is refused.
        stranger = Participant(name="Estranho", room="Z", gender="male", age=10)
        teams = empty_teams(2)
        teams[0].participants.append(stranger)
        try:
            database.save_arrangement(camp_id, "Inválida", teams)
            check("db: unknown participant refused", False)
        except UnknownParticipantError as error:
            check("db: unknown participant refused", "Estranho" in str(error))

        database.delete_arrangement(arrangements[0].id)
        check("db: arrangement deleted", len(database.list_arrangements(camp_id)) == 1)

        database.set_state("last_camp_id", str(camp_id))
        check("db: app state stored", database.get_state("last_camp_id") == str(camp_id))
        database.set_state("last_camp_id", "7")
        check("db: app state overwritten", database.get_state("last_camp_id") == "7")
        check("db: missing state is None", database.get_state("nope") is None)

        other_id = database.create_camp("Inverno")
        check("db: camps sorted by name", [c.name for c in database.list_camps()] == ["Inverno", "Verão 2026"])
        database.rename_camp(other_id, "Páscoa")
        check("db: camp renamed", database.camp_name(other_id) == "Páscoa")

        database.delete_camp(camp_id)
        check("db: camp deleted", database.camp_name(camp_id) is None)
        check("db: cascade removed its roster", database.load_roster(camp_id) == [])
        check("db: cascade removed its arrangements", database.list_arrangements(camp_id) == [])
        check("db: other camp untouched", [c.name for c in database.list_camps()] == ["Páscoa"])

        database.close()

        # Reopening runs no migrations twice and sees the same data.
        reopened = Database(path)
        check("db: reopens with data intact", [c.name for c in reopened.list_camps()] == ["Páscoa"])
        check(
            "db: schema version recorded",
            reopened._connection.execute("PRAGMA user_version").fetchone()[0]
            == len(database_module.MIGRATIONS),
        )
        reopened.close()


def test_window(app: QApplication, directory: str) -> tuple[str, str]:
    """Drives the window through a full session. Returns the database path and
    the name of the arrangement it saved, for the reopen test."""
    path = os.path.join(directory, "session.db")
    database = Database(path)
    window = MainWindow(database)
    window.show()
    app.processEvents()

    check("start: first camp created", window.camp_id > 0 and window.camp_name == "Campo 1")
    check("start: sample roster loaded", len(window.all_participants) == 9)
    check("start: sample roster is unsaved", window._roster_dirty and window.is_dirty)
    check("start: unsaved marker in title", window.windowTitle().count("•") == 1, window.windowTitle())
    check("start: two empty teams", len(window.teams) == 2 and not any(t.participants for t in window.teams))
    check("start: nothing assigned", len(window.unassigned_participants) == 9)
    # The sort chip is hidden until there is something to sort; the actions that
    # need teams stay in their menus and grey out instead of disappearing.
    check("start: sort chip hidden", not window.sort_button.isVisible())
    check(
        "start: team actions disabled",
        not window.export_action.isEnabled()
        and not window.save_teams_action.isEnabled()
        and not window.clear_action.isEnabled(),
    )
    check(
        "start: sidebar shows 9 cards + 4 room headers",
        window.sidebar_panel.list.count() == 13,
        window.sidebar_panel.list.count(),
    )
    check("start: sidebar lists the camp", window.camp_sidebar.camp_ids() == [window.camp_id])
    check("start: nothing written yet", database.list_camps()[0].participants == 0)

    window.save_camp()
    app.processEvents()
    check("save camp: roster written", database.list_camps()[0].participants == 9)
    check("save camp: no longer dirty", not window.is_dirty)
    check("save camp: title marker cleared", "•" not in window.windowTitle(), window.windowTitle())

    window.generate_teams()
    app.processEvents()
    check("generate: teams dirty", window._teams_dirty and window.is_dirty)
    check("generate: sidebar empties", window.sidebar_panel.list.count() == 0)
    check("generate: sort chip shown", window.sort_button.isVisible())
    check(
        "generate: team actions enabled",
        window.export_action.isEnabled()
        and window.save_teams_action.isEnabled()
        and window.clear_action.isEnabled(),
    )

    # Mode is one value with two faces: the segmented control and the Modo menu.
    check("mode: starts balanced", window.generation_mode == "balanced")
    check("mode: control agrees", window.mode_input.value() == "balanced" and window.mode_balanced.isChecked())

    window.mode_age.trigger()
    app.processEvents()
    check("mode: menu sets age", window.generation_mode == "age")
    check("mode: menu moves the control", window.mode_input.value() == "age")

    window.mode_input.changed.emit("balanced")
    app.processEvents()
    check("mode: control sets balanced", window.generation_mode == "balanced")
    check("mode: control checks the menu", window.mode_balanced.isChecked() and not window.mode_age.isChecked())

    window.set_generation_mode("age")
    window.generate_teams()
    app.processEvents()
    check(
        "mode: age mode groups by age",
        all(
            max(p.age for p in t.participants) - min(p.age for p in t.participants) <= 4
            for t in window.teams
            if t.participants
        ),
    )
    window.set_generation_mode("balanced")
    window.generate_teams()
    app.processEvents()

    # Every menu action reaches a handler — a menu entry wired to nothing looks
    # identical to one that works.
    for name in (
        "new_camp_action", "save_action", "save_teams_action", "export_action",
        "generate_action", "clear_action", "add_participant_action", "import_action",
    ):
        check(f"menu: {name} exists", hasattr(window, name))
    check("menu: Guardar keeps Ctrl+S", window.save_action.shortcut() == QKeySequence.StandardKey.Save)

    # The split Guardar button: body saves the roster, arrow offers the teams.
    check(
        "split save: arrow offers Guardar equipas",
        window.save_teams_action in window.save_button.menu().actions(),
    )
    check(
        "split save: same action as the Ficheiro menu",
        window.save_button.menu().actions() == [window.save_teams_action],
    )
    window._roster_dirty = True
    window.save_button.click()
    app.processEvents()
    check("split save: body saves the roster", not window._roster_dirty)
    check("menu: four top-level menus", len(window.menuBar().actions()) == 4,
          [a.text() for a in window.menuBar().actions()])
    check(
        "generate: cards match state",
        [c.list.count() for c in window.board._cards] == [len(t.participants) for t in window.teams],
    )

    expected = membership(window.teams)
    FakeTextPrompt.replies = ["Equipas dia 1"]
    FakeTextPrompt.prefilled = []
    saved = window.save_teams()
    app.processEvents()
    check("save teams: reported success", saved)
    check("save teams: default name offered", FakeTextPrompt.prefilled == ["Equipas 1"], FakeTextPrompt.prefilled)
    check("save teams: nothing dirty", not window.is_dirty)
    check("save teams: arrangement recorded", window.arrangement_name == "Equipas dia 1" and window.arrangement_id)
    check("save teams: title shows arrangement", "Equipas dia 1" in window.windowTitle(), window.windowTitle())
    stored = database.list_arrangements(window.camp_id)
    check("save teams: one arrangement", len(stored) == 1 and stored[0].members == 9, stored)

    # Re-saving offers the loaded name and overwrites in place.
    window._assign_to_team("team-2", window.teams[0].participants[0].id)
    app.processEvents()
    check("edit teams: dirty again", window._teams_dirty)
    FakeTextPrompt.replies = ["Equipas dia 1"]
    FakeTextPrompt.prefilled = []
    window.save_teams()
    app.processEvents()
    check("save teams: loaded name prefilled", FakeTextPrompt.prefilled == ["Equipas dia 1"], FakeTextPrompt.prefilled)
    check("save teams: still one arrangement", len(database.list_arrangements(window.camp_id)) == 1)
    expected = membership(window.teams)

    # Cancelling the name prompt saves nothing.
    window.clear_teams()
    window.generate_teams()
    app.processEvents()
    FakeTextPrompt.replies = [None]
    check("save teams: cancel returns False", not window.save_teams())
    check("save teams: cancel leaves teams dirty", window._teams_dirty)

    # Saving with no assigned participants is refused.
    window.clear_teams()
    app.processEvents()
    check("save teams: nothing to save is refused", not window.save_teams())

    # Loading brings back the exact saved layout.
    check(
        "save teams: arrangement listed under its camp",
        window.camp_sidebar.arrangement_ids(window.camp_id) == [stored[0].id],
        window.camp_sidebar.arrangement_ids(window.camp_id),
    )
    FakePrompts.yes_no = [True]  # discard the cleared teams
    window.load_arrangement(stored[0].id)
    app.processEvents()
    check("load teams: membership restored", membership(window.teams) == expected, membership(window.teams))
    check("load teams: name and count restored", window.arrangement_name == "Equipas dia 1")
    check("load teams: picker synced", window.team_count_input.currentData() == len(window.teams))
    check("load teams: not dirty", not window.is_dirty)
    check(
        "load teams: roster objects reused",
        all(p in window.all_participants for t in window.teams for p in t.participants),
    )

    # A second camp is independent, and switching guards unsaved work.
    FakeTextPrompt.replies = ["Inverno 2026"]
    window.new_camp()
    app.processEvents()
    check("new camp: opened empty", window.camp_name == "Inverno 2026" and window.all_participants == [])
    check("new camp: teams reset", not any(t.participants for t in window.teams))
    check("new camp: two camps in sidebar", len(window.camp_sidebar.camp_ids()) == 2)
    check("new camp: no arrangements", database.list_arrangements(window.camp_id) == [])

    window.add_participant(Participant(name="Zé", room="D", gender="male", age=7))
    app.processEvents()
    check("add: participant present and dirty", len(window.all_participants) == 1 and window._roster_dirty)

    first_camp = next(c for c in database.list_camps() if c.name == "Campo 1")
    FakePrompts.save_discard_cancel = [prompts.CANCEL]
    window._change_camp(first_camp.id)
    app.processEvents()
    check("switch camp: cancel keeps current camp", window.camp_name == "Inverno 2026")
    check(
        "switch camp: cancel reverts the selection",
        window.camp_sidebar.current_camp_id() == window.camp_id,
    )

    FakePrompts.save_discard_cancel = [prompts.SAVE]
    window._change_camp(first_camp.id)
    app.processEvents()
    check("switch camp: save then switch", window.camp_name == "Campo 1")
    check(
        "switch camp: remembered as last opened",
        database.get_state("last_camp_id") == str(window.camp_id),
        database.get_state("last_camp_id"),
    )
    check("switch camp: roster reloaded from db", len(window.all_participants) == 9)
    check("switch camp: unsaved work was saved", database.list_camps()[0].participants >= 1)

    inverno = next(c for c in database.list_camps() if c.name == "Inverno 2026")
    check("switch camp: other camp kept its participant", inverno.participants == 1, inverno)

    FakePrompts.save_discard_cancel = [prompts.DISCARD]
    window.toggle_problematic(window.all_participants[0].id)
    app.processEvents()
    check("toggle: marks roster dirty", window._roster_dirty)
    window._change_camp(inverno.id)
    app.processEvents()
    check("switch camp: discard drops the change", window.camp_name == "Inverno 2026")
    check(
        "switch camp: discarded change absent from db",
        not database.load_roster(first_camp.id)[0].is_problematic,
    )

    # Deleting a camp takes its data with it.
    FakePrompts.yes_no = [True]
    window.delete_camp()
    app.processEvents()
    check("delete camp: removed", [c.name for c in database.list_camps()] == ["Campo 1"])
    check("delete camp: another camp opened", window.camp_name == "Campo 1")
    check("delete camp: not dirty after switch", not window.is_dirty)

    # Rename happens inline on the row, and is immediate once committed.
    rename_inline(app, window, window.camp_id, "Verão 2026")
    check("rename camp: applied", window.camp_name == "Verão 2026")
    check("rename camp: persisted", database.camp_name(window.camp_id) == "Verão 2026")
    check("rename camp: sidebar updated", window.camp_sidebar.camp_names() == ["Verão 2026"])

    # Renaming another camp: a name already taken never commits, and the open
    # camp is left alone throughout.
    other = database.create_camp("Outro")
    window._refresh_camps()
    editor = open_inline_editor(app, window, other)
    check("rename camp: editor prefilled and selected", editor.text() == "Outro" and editor.hasSelectedText())
    editor.setText("Verão 2026")
    check("rename camp: duplicate not acceptable", not editor.hasAcceptableInput())
    check("rename camp: duplicate marked invalid", editor.property("invalid") == "true")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    app.processEvents()
    check("rename camp: duplicate not written", database.camp_name(other) == "Outro")
    editor.setText("   ")
    check("rename camp: blank not acceptable", not editor.hasAcceptableInput())
    editor.setText("Outro 2")
    check("rename camp: free name acceptable", editor.hasAcceptableInput())
    commit_inline_editor(app, editor)
    check("rename camp: retried name written", database.camp_name(other) == "Outro 2")
    check("rename camp: open camp unaffected", window.camp_name == "Verão 2026")

    # F2 renames the selected camp too.
    window.camp_sidebar.select_camp(window.camp_id, notify=False)
    QTest.keyClick(window.camp_sidebar._tree, Qt.Key.Key_F2)
    app.processEvents()
    editor = window.camp_sidebar._tree.viewport().findChild(QLineEdit, "campNameEditor")
    check("rename camp: F2 opens the editor", editor is not None and editor.text() == "Verão 2026")
    QTest.keyClick(editor, Qt.Key.Key_Escape)
    app.processEvents()

    # Deleting a camp that is not the open one leaves unsaved work in place.
    window.toggle_problematic(window.all_participants[0].id)
    app.processEvents()
    FakePrompts.yes_no = [True]
    window.delete_camp(other)
    app.processEvents()
    check("delete other camp: removed", window.camp_sidebar.camp_names() == ["Verão 2026"])
    check(
        "delete other camp: open camp and its unsaved work untouched",
        window.camp_name == "Verão 2026" and window._roster_dirty and len(window.all_participants) == 9,
    )
    window.save_camp()
    app.processEvents()

    # Closing with unsaved work respects the answer.
    window.generate_teams()
    app.processEvents()
    FakePrompts.save_discard_cancel = [prompts.CANCEL]
    event = QCloseEvent()
    window.closeEvent(event)
    check("close: cancel keeps the window open", not event.isAccepted())

    FakePrompts.save_discard_cancel = [prompts.DISCARD]
    event = QCloseEvent()
    window.closeEvent(event)
    check("close: discard closes", event.isAccepted())

    arrangement_name = "Equipas dia 1"
    camp_name = window.camp_name
    database.close()
    return path, f"{camp_name}|{arrangement_name}"


def test_reopen(app: QApplication, path: str, marker: str) -> None:
    """A second window on the same database must come back where it left off."""
    camp_name, arrangement_name = marker.split("|")

    database = Database(path)
    window = MainWindow(database)
    window.show()
    app.processEvents()

    check("reopen: last camp restored", window.camp_name == camp_name, window.camp_name)
    check("reopen: roster restored", len(window.all_participants) == 9, len(window.all_participants))
    check("reopen: nothing dirty", not window.is_dirty)
    check("reopen: teams start empty", not any(t.participants for t in window.teams))

    stored = database.list_arrangements(window.camp_id)
    check("reopen: arrangement still there", [a.name for a in stored] == [arrangement_name], stored)

    window.load_arrangement(stored[0].id)
    app.processEvents()
    check(
        "reopen: saved teams load with all 9 participants",
        sum(len(t.participants) for t in window.teams) == 9,
        [len(t.participants) for t in window.teams],
    )
    check(
        "reopen: loaded participants are the roster objects",
        all(p in window.all_participants for t in window.teams for p in t.participants),
    )

    with tempfile.TemporaryDirectory() as directory:
        pdf = os.path.join(directory, "teams.pdf")
        export_teams_pdf(window._displayed_teams(), pdf)
        with open(pdf, "rb") as handle:
            header = handle.read(5)
        check(
            "reopen: pdf export of loaded teams",
            header == b"%PDF-" and os.path.getsize(pdf) > 1000,
            f"{os.path.getsize(pdf)} bytes",
        )

    # Saved teams rename in place too, and stay unique within their own camp.
    FakeTextPrompt.replies = ["Equipas dia 2"]
    window.save_teams()  # a second arrangement, to clash with
    app.processEvents()
    loaded_id = window.arrangement_id

    editor = open_arrangement_editor(app, window, stored[0].id)
    check("rename saved teams: editor prefilled", editor.text() == arrangement_name, editor.text())
    editor.setText("Equipas dia 2")
    check("rename saved teams: duplicate refused", not editor.hasAcceptableInput())
    editor.setText("  ")
    check("rename saved teams: blank refused", not editor.hasAcceptableInput())
    editor.setText("Equipas da manhã")
    commit_inline_editor(app, editor)
    check(
        "rename saved teams: written",
        database.arrangement_name(stored[0].id) == "Equipas da manhã",
        database.arrangement_name(stored[0].id),
    )
    check(
        "rename saved teams: sidebar updated",
        "Equipas da manhã" in window.camp_sidebar.arrangement_names(window.camp_id),
        window.camp_sidebar.arrangement_names(window.camp_id),
    )
    check(
        "rename saved teams: its own name is not a clash",
        window._arrangement_name_error(stored[0].id, "Equipas da manhã") is None,
    )

    # Renaming the arrangement currently on the board retitles the window.
    rename_arrangement_inline(app, window, loaded_id, "Equipas da tarde")
    check("rename saved teams: loaded name follows", window.arrangement_name == "Equipas da tarde")
    check("rename saved teams: title follows", "Equipas da tarde" in window.windowTitle(), window.windowTitle())

    # Deleting the loaded arrangement keeps the teams on the board, unsaved.
    FakePrompts.yes_no = [True]
    window.delete_arrangement(loaded_id)
    app.processEvents()
    check(
        "delete arrangement: only that one removed",
        window.camp_sidebar.arrangement_names(window.camp_id) == ["Equipas da manhã"],
        window.camp_sidebar.arrangement_names(window.camp_id),
    )
    check(
        "delete arrangement: teams kept, now unsaved",
        sum(len(t.participants) for t in window.teams) == 9
        and window.arrangement_name is None
        and window._teams_dirty,
    )

    FakePrompts.yes_no = [True]
    window.delete_arrangement(stored[0].id)
    app.processEvents()
    check("delete arrangement: removed", database.list_arrangements(window.camp_id) == [])
    check("delete arrangement: gone from the sidebar", window.camp_sidebar.arrangement_ids(window.camp_id) == [])

    database.close()


def test_camarata_panel(app: QApplication, directory: str) -> None:
    """The camaratas panel, and the shading it is the legend for."""
    path = os.path.join(directory, "camaratas.db")
    database = Database(path)
    window = MainWindow(database)
    window.show()
    app.processEvents()

    panel = window.camarata_panel
    check(
        "camaratas panel: lists the sample roster's camaratas",
        panel.camarata_names() == ["B", "D", "A", "C"],
        panel.camarata_names(),
    )
    check("camaratas panel: counted in the heading", "(4)" in panel._title.text(), panel._title.text())
    check("camaratas panel: no fault to report", not panel._warning.isVisible())

    # The shade follows the participant onto the board: it is derived from the
    # whole roster, so assigning someone must not recolour their camarata.
    sidebar = window.sidebar_panel.list
    row = next(
        i
        for i in range(sidebar.count())
        if sidebar.item(i).data(Qt.ItemDataRole.UserRole + 1) == "participant"
    )
    participant = sidebar.item(row).data(Qt.ItemDataRole.UserRole)
    before = sidebar._delegate.shade_for(participant)

    window._assign_to_team(window.teams[0].id, participant.id)
    app.processEvents()
    after = window.board._cards[0].list._delegate.shade_for(participant)
    check("camaratas panel: shade survives being assigned to a team", before == after, (before, after))
    check(
        "camaratas panel: camaratas unchanged by assigning",
        panel.camarata_names() == ["B", "D", "A", "C"],
    )

    # Two genders in one camarata is a fault: reported, and left out of the
    # age order rather than silently ranked.
    window.add_participant(Participant(name="Rui", gender="male", room="B", age=12))
    app.processEvents()
    check("camaratas panel: mixed camarata listed last", panel.camarata_names()[-1] == "B")
    check("camaratas panel: fault shown in the heading", panel._warning.isVisible())
    check(
        "camaratas panel: mixed camarata is dashed, keeps the member's hue",
        sidebar._delegate.shade_for(
            Participant(name="Rui", gender="male", room="B", age=12)
        ).dashed,
    )
    check(
        "camaratas panel: flagging a fault never touches the roster",
        not any(p.is_problematic for p in window.all_participants),
    )

    collapsed_before = panel.collapsed
    panel.set_collapsed(not collapsed_before)
    app.processEvents()
    FakePrompts.save_discard_cancel = [prompts.DISCARD]  # the roster above was never saved
    window.close()

    reopened = MainWindow(Database(path))
    app.processEvents()
    check(
        "camaratas panel: collapsed state remembered",
        reopened.camarata_panel.collapsed == (not collapsed_before),
    )
    reopened.database.close()
    database.close()


def test_widgets(app: QApplication, directory: str) -> None:
    """Painted controls, drag and drop, and the display-only age sort."""
    database = Database(os.path.join(directory, "widgets.db"))
    window = MainWindow(database)
    window.show()
    app.processEvents()

    sidebar = window.sidebar_panel.list
    kinds = [sidebar.item(i).data(Qt.ItemDataRole.UserRole + 1) for i in range(sidebar.count())]
    check("sidebar: first row is a room header", kinds[0] == "header", kinds[:2])

    row = kinds.index("participant")
    participant = sidebar.item(row).data(Qt.ItemDataRole.UserRole)
    def card_menu(index: int):
        return sidebar.menu_for(sidebar.item(index).data(Qt.ItemDataRole.UserRole)).actions()

    def card_action(index: int, prefix: str):
        """By label rather than by position, so the menu can grow again without
        every one of these tests having to be re-counted."""
        return next(a for a in card_menu(index) if a.text().startswith(prefix))

    check("card menu: has the expected actions", len(card_menu(row)) == 6, len(card_menu(row)))

    flag = card_action(row, "Marcar")
    check("card menu: offers to flag", flag.text() == "Marcar como problemático", flag.text())
    flag.trigger()
    app.processEvents()
    check("card menu ⚠: flags participant", participant.is_problematic, participant.name)

    flag = card_action(row, "Desmarcar")
    check("card menu: offers to unflag once flagged", flag.text().startswith("Desmarcar"))
    flag.trigger()
    app.processEvents()
    check("card menu ⚠ again: unflags", not participant.is_problematic)

    card_body = body_rect(sidebar, row)
    QTest.mouseClick(
        sidebar.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(card_body.left() + 20, card_body.center().y()),
    )
    app.processEvents()
    check(
        "click body: does nothing",
        not participant.is_problematic and participant in window.all_participants,
    )

    before = len(window.all_participants)
    remove = card_action(row, "Remover")
    remove.trigger()
    app.processEvents()
    check(
        "card menu ✕: removes participant",
        len(window.all_participants) == before - 1 and participant not in window.all_participants,
    )

    window.generate_teams()
    app.processEvents()
    card = window.board._cards[1]
    victim = window.teams[0].participants[0]

    hovering, accepted = drop_on(app, card, victim.id)
    check("drop on team: card highlighted while hovering", hovering == "true", hovering)
    check("drop on team: accepted", accepted)
    check(
        "drop on team: participant moved",
        victim in window.teams[1].participants and victim not in window.teams[0].participants,
    )
    check("drop on team: highlight cleared", card.property("hover") == "false")
    check("drop on team: no duplicates", sum(len(t.participants) for t in window.teams) == 8)

    hovering, _ = drop_on(app, window.sidebar_panel, victim.id)
    check("drop on sidebar: highlighted while hovering", hovering == "true")
    check(
        "drop on sidebar: unassigned",
        victim in window.unassigned_participants
        and all(victim not in t.participants for t in window.teams),
    )

    foreign = QMimeData()
    foreign.setText("hello")
    event = QDropEvent(
        QPointF(card.rect().center()),
        Qt.DropAction.MoveAction,
        foreign,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    event.setAccepted(True)
    card.dropEvent(event)
    check("drop of foreign data refused", not event.isAccepted())

    # Changing the team count asks before discarding unsaved teams.
    FakePrompts.yes_no = [False]
    window.team_count_input.setCurrentText("6")
    app.processEvents()
    check("team count: refusing keeps teams and picker", window.num_teams == 2
          and window.team_count_input.currentData() == 2, window.team_count_input.currentData())

    FakePrompts.yes_no = [True]
    window.team_count_input.setCurrentText("6")
    app.processEvents()
    check("team count: board resized", len(window.teams) == 6 and len(window.board._cards) == 6)
    check("team count: roster kept", len(window.all_participants) == 8)

    window.generate_teams()
    app.processEvents()
    layout = [sorted(p.id for p in t.participants) for t in window.teams]
    window.sort_by_age()
    app.processEvents()
    check(
        "sort: membership untouched",
        [sorted(p.id for p in t.participants) for t in window.teams] == layout,
    )
    check(
        "sort: ascending order shown",
        all(
            [p.age for p in t.participants] == sorted(p.age for p in t.participants)
            for t in window._displayed_teams()
        ),
    )
    window.sort_by_age()
    app.processEvents()
    check("sort: arrow flips to ↓", window.sort_button.text().endswith("↓"), window.sort_button.text())
    check(
        "sort: descending order shown",
        all(
            [p.age for p in t.participants] == sorted((p.age for p in t.participants), reverse=True)
            for t in window._displayed_teams()
        ),
    )

    # Third click completes the cycle: the order the teams were built in is
    # reachable again, which it never was when sorting only flipped asc/desc.
    window.sort_by_age()
    app.processEvents()
    check("sort: cycles back to unsorted", window.age_sort_direction is None)
    check("sort: unsorted shows build order", window._displayed_teams() is window.teams)
    check("sort: chip drops the arrow", window.sort_button.text() == "Idade ⇅", window.sort_button.text())
    check("sort: menu follows the chip", window.sort_none.isChecked() and not window.sort_desc.isChecked())

    window.set_age_sort("desc")
    app.processEvents()
    check("sort: menu drives the chip", window.sort_button.text().endswith("↓"))
    window.set_age_sort(None)
    app.processEvents()

    window.all_participants = []
    window.generate_teams()
    app.processEvents()
    check("empty roster renders", window.sidebar_panel.list.count() == 0)

    database.close()


def test_conflicts(app: QApplication, directory: str) -> None:
    """The picker, the symmetry it keeps, and when the red stripe shows."""
    database = Database(os.path.join(directory, "conflicts.db"))
    window = MainWindow(database)
    window.show()
    app.processEvents()

    one, other, third = window.all_participants[:3]

    FakeConflictPicker.replies = [{other.id}]
    FakeConflictPicker.seen = []
    window.edit_conflicts(one.id)
    app.processEvents()
    check(
        "conflicts: picker offers everyone but the participant",
        FakeConflictPicker.seen[-1][1] == len(window.all_participants) - 1,
        FakeConflictPicker.seen[-1],
    )
    check(
        "conflicts: recorded on both participants",
        other.id in one.conflicts and one.id in other.conflicts,
    )
    check("conflicts: count as a roster change", window._roster_dirty)

    # Nobody is on a team yet, so the pair being recorded must not light
    # anything up — that is the whole point of the rule.
    check("conflicts: unassigned pair is not a conflict", not window.conflicting_ids)

    window.teams = empty_teams(2)
    window._assign_to_team("team-1", one.id)
    window._assign_to_team("team-1", other.id)
    app.processEvents()
    check(
        "conflicts: sharing a team flags both",
        window.conflicting_ids == {one.id, other.id},
        window.conflicting_ids,
    )
    check(
        "conflicts: the flag reaches the delegate",
        window.board._cards[0].list._delegate._conflicting == {one.id, other.id},
    )
    check(
        "conflicts: the card paints two stripes when also problematic",
        len(window.board._cards[0].list._delegate.stripes_for(one)) == 1,
    )
    one.is_problematic = True
    check(
        "conflicts: stripes stack amber then red",
        window.board._cards[0].list._delegate.stripes_for(one) == ["#f59e0b", "#b91c1c"],
    )
    # Painting a stacked card must not fall over; the colours are checked above,
    # so this is only guarding the geometry.
    window.board._cards[0].list.viewport().grab()
    one.is_problematic = False

    window._assign_to_team("team-2", other.id)
    app.processEvents()
    check("conflicts: separating them clears the flag", not window.conflicting_ids)
    check(
        "conflicts: and clears it on the delegate too",
        not window.board._cards[0].list._delegate._conflicting,
    )

    # A third person joining someone they don't conflict with changes nothing.
    window._assign_to_team("team-1", third.id)
    app.processEvents()
    check("conflicts: unrelated team-mates are not flagged", not window.conflicting_ids)

    FakeConflictPicker.replies = [None]
    window.edit_conflicts(one.id)
    app.processEvents()
    check(
        "conflicts: cancelling changes nothing",
        other.id in one.conflicts and one.id in other.conflicts,
    )

    FakeConflictPicker.replies = [set()]
    window.edit_conflicts(one.id)
    app.processEvents()
    check(
        "conflicts: clearing removes both halves",
        not one.conflicts and not other.conflicts,
    )

    # Removing somebody must not leave the survivor pointing at a ghost.
    link_conflict(one, third)
    window.remove_participant(third.id)
    app.processEvents()
    check("conflicts: removing a participant cleans up the pair", not one.conflicts)

    FakePrompts.save_discard_cancel = [prompts.DISCARD]  # none of the above was saved
    window.close()
    database.close()


def test_search_window(app: QApplication, directory: str) -> None:
    """The toolbar box: what fades, what filters, and what it must not touch."""
    database = Database(os.path.join(directory, "search.db"))
    window = MainWindow(database)
    window.show()
    app.processEvents()

    roster = window.all_participants
    carla = next(p for p in roster if p.name == "Carla")
    ines = next(p for p in roster if p.name == "Inês")
    window.teams = empty_teams(2)
    for participant in roster[:4]:
        window._assign_to_team("team-1", participant.id)
    app.processEvents()

    delegate = window.board._cards[0].list._delegate
    before = [[p.id for p in team.participants] for team in window.teams]
    # Dealing people onto teams above is itself unsaved work; what matters is
    # that searching adds none of its own.
    dirty_before = (window._roster_dirty, window._teams_dirty)

    check("search: idle board fades nobody", not window.searching)
    check("search: and the count is hidden", not window.search_count.isVisible())

    window.search_input.setText("car")
    app.processEvents()
    check("search: the query is picked up", window.searching)
    check("search: it finds the right person", window.search_matches == {carla.id})
    check("search: the match is painted at full strength", delegate.fade_for(carla) == 1.0)
    check(
        "search: everyone else is faded",
        delegate.fade_for(roster[0]) < 1.0,
        delegate.fade_for(roster[0]),
    )
    check("search: the count reads N de M", window.search_count.text() == "1 de 9")
    check("search: and is shown", window.search_count.isVisible())

    # Nothing about the roster or the teams may have moved.
    check(
        "search: team membership is untouched",
        [[p.id for p in team.participants] for team in window.teams] == before,
    )
    check(
        "search: searching is not unsaved work",
        (window._roster_dirty, window._teams_dirty) == dirty_before,
    )
    # Every card is still on the board — the board fades, it does not hide.
    check(
        "search: no card is removed from the board",
        window.board._cards[0].list.count() == 4,
        window.board._cards[0].list.count(),
    )

    # The sidebar filters instead. Inês is unassigned and does not match "car".
    sidebar = window.sidebar_panel.list
    names = [
        sidebar.item(row).data(Qt.ItemDataRole.UserRole).name
        for row in range(sidebar.count())
        if sidebar.item(row).data(Qt.ItemDataRole.UserRole + 1) == "participant"
    ]
    check("search: the sidebar hides non-matches", names == [], names)
    check(
        "search: and its heading counts both",
        window.sidebar_panel._title.text() == "Não Atribuídos (0 de 5)",
        window.sidebar_panel._title.text(),
    )

    # An accented name found by an unaccented query, in the sidebar this time.
    window.search_input.setText("ines")
    app.processEvents()
    names = [
        sidebar.item(row).data(Qt.ItemDataRole.UserRole).name
        for row in range(sidebar.count())
        if sidebar.item(row).data(Qt.ItemDataRole.UserRole + 1) == "participant"
    ]
    check("search: an unaccented query finds Inês in the sidebar", names == ["Inês"], names)
    check("search: the sidebar keeps its camarata header", sidebar.count() == 2, sidebar.count())
    check("search: she is not faded", delegate.fade_for(ines) == 1.0)

    window.search_input.setText("zzz")
    app.processEvents()
    check("search: a query that finds nobody says so", window.search_count.text() == "0 de 9")
    check("search: and fades the whole board", delegate.fade_for(carla) < 1.0)

    # Escape gives the full-strength board back.
    QTest.keyClick(window.search_input, Qt.Key.Key_Escape)
    app.processEvents()
    check("search: escape clears the query", not window.searching and not window.search_query)
    check("search: nothing is faded again", delegate.fade_for(roster[0]) == 1.0)
    check("search: the count goes away", not window.search_count.isVisible())
    check(
        "search: the sidebar comes back in full",
        window.sidebar_panel._title.text() == "Não Atribuídos (5)",
        window.sidebar_panel._title.text(),
    )

    # Ctrl+F reaches the box wherever focus was.
    window.board.setFocus()
    window.search_action.trigger()
    app.processEvents()
    check("search: the menu action focuses the box", window.search_input.hasFocus())
    # Triggering the action proves the handler; this proves the key that reaches it.
    check(
        "search: bound to Ctrl+F",
        window.search_action.shortcut() == QKeySequence("Ctrl+F"),
        window.search_action.shortcut().toString(),
    )

    # A query means nothing in the next camp, so it does not survive the switch.
    window.search_input.setText("car")
    app.processEvents()
    FakePrompts.save_discard_cancel = [prompts.DISCARD]
    FakeTextPrompt.replies = ["Campo 2"]
    window.new_camp()
    app.processEvents()
    check("search: switching camps clears the query", not window.search_query)
    check("search: and the box with it", window.search_input.text() == "")

    FakePrompts.save_discard_cancel = [prompts.DISCARD]
    window.close()
    database.close()


def test_friends(app: QApplication, directory: str) -> None:
    """The picker, the symmetry it keeps, and when the blue mark shows."""
    database = Database(os.path.join(directory, "friends.db"))
    window = MainWindow(database)
    window.show()
    app.processEvents()

    one, other, third = window.all_participants[:3]

    FakeFriendPicker.replies = [{other.id}]
    FakeFriendPicker.seen = []
    window.edit_friends(one.id)
    app.processEvents()
    check(
        "friends: picker offers everyone but the participant",
        FakeFriendPicker.seen[-1][1] == len(window.all_participants) - 1,
        FakeFriendPicker.seen[-1],
    )
    check(
        "friends: recorded on both participants",
        other.id in one.friends and one.id in other.friends,
    )
    check("friends: count as a roster change", window._roster_dirty)
    # Recording one must not have moved anybody: the mark reports the board, it
    # does not arrange it.
    check("friends: recording one does not build teams", not window.befriended_ids)

    window.teams = empty_teams(2)
    window._assign_to_team("team-1", one.id)
    window._assign_to_team("team-1", other.id)
    app.processEvents()
    check(
        "friends: sharing a team marks both",
        window.befriended_ids == {one.id, other.id},
        window.befriended_ids,
    )
    check(
        "friends: the mark reaches the delegate",
        window.board._cards[0].list._delegate._befriended == {one.id, other.id},
    )
    check(
        "friends: the card paints a blue stripe",
        window.board._cards[0].list._delegate.stripes_for(one) == ["#2563eb"],
        window.board._cards[0].list._delegate.stripes_for(one),
    )

    # All three stripes at once: amber outermost, then the conflict red, then
    # blue. A pair can be both — brothers who still can't be left together.
    one.is_problematic = True
    link_conflict(one, other)
    window._schedule_render()
    app.processEvents()
    check(
        "friends: stripes stack amber, red, then blue",
        window.board._cards[0].list._delegate.stripes_for(one)
        == ["#f59e0b", "#b91c1c", "#2563eb"],
        window.board._cards[0].list._delegate.stripes_for(one),
    )
    window.board._cards[0].list.viewport().grab()  # geometry only; colours checked above
    one.is_problematic = False
    one.conflicts.clear()
    other.conflicts.clear()

    window._assign_to_team("team-2", other.id)
    app.processEvents()
    check("friends: separating them clears the mark", not window.befriended_ids)
    check(
        "friends: and clears it on the delegate too",
        not window.board._cards[0].list._delegate._befriended,
    )

    window._assign_to_team("team-1", third.id)
    app.processEvents()
    check("friends: unrelated team-mates are not marked", not window.befriended_ids)

    FakeFriendPicker.replies = [None]
    window.edit_friends(one.id)
    app.processEvents()
    check(
        "friends: cancelling changes nothing",
        other.id in one.friends and one.id in other.friends,
    )

    FakeFriendPicker.replies = [set()]
    window.edit_friends(one.id)
    app.processEvents()
    check("friends: clearing removes both halves", not one.friends and not other.friends)

    link_friend(one, third)
    window.remove_participant(third.id)
    app.processEvents()
    check("friends: removing a participant cleans up the pair", not one.friends)

    FakePrompts.save_discard_cancel = [prompts.DISCARD]  # none of the above was saved
    window.close()
    database.close()


def test_nickname_editing(app: QApplication, directory: str) -> None:
    """Setting an alcunha from the card menu, and the view setting that shows it."""
    database = Database(os.path.join(directory, "nicknames.db"))
    window = MainWindow(database)
    window.show()
    app.processEvents()

    sidebar = window.sidebar_panel.list
    row = next(
        index
        for index in range(sidebar.count())
        if sidebar.item(index).data(Qt.ItemDataRole.UserRole) is not None
    )
    participant = sidebar.item(row).data(Qt.ItemDataRole.UserRole)

    def shown_text(target: str) -> str | None:
        for index in range(sidebar.count()):
            person = sidebar.item(index).data(Qt.ItemDataRole.UserRole)
            if person is not None and person.id == target:
                return sidebar.item(index).text()
        return None

    check(
        "nickname: cards start on full names",
        shown_text(participant.id) == participant.name,
        shown_text(participant.id),
    )

    # The prompt comes up on the short name in force, so the automatic one can
    # be edited rather than retyped.
    was_shown_as = participant.short_name
    FakeTextPrompt.replies = ["Zé"]
    FakeTextPrompt.prefilled = []
    window.edit_nickname(participant.id)
    app.processEvents()
    check(
        "nickname: prompt prefilled with the short name in force",
        FakeTextPrompt.prefilled[-1] == was_shown_as,
        FakeTextPrompt.prefilled[-1],
    )
    check("nickname: stored on the participant", participant.nickname == "Zé")
    check("nickname: counts as a roster change", window._roster_dirty)
    check(
        "nickname: full names still shown while the setting is off",
        shown_text(participant.id) == participant.name,
    )

    # Driven from the toolbar control, which is the surface a user reaches for.
    window.nickname_input.changed.emit("short")
    app.processEvents()
    check("nickname: the card switches to the alcunha", shown_text(participant.id) == "Zé")
    check(
        "nickname: the toolbar and the menu stay in step",
        window.nickname_input.value() == "short" and window.show_nicknames_action.isChecked(),
    )

    # And the other way round: the menu moves the toolbar control too.
    window.set_show_nicknames(False)
    app.processEvents()
    check(
        "nickname: the menu moves the toolbar control back",
        window.nickname_input.value() == "full"
        and shown_text(participant.id) == participant.name,
    )
    window.set_show_nicknames(True)
    app.processEvents()
    check(
        "nickname: the setting reaches the delegate",
        sidebar._delegate._show_nicknames and window.board._cards[0].list._delegate._show_nicknames,
    )
    check(
        "nickname: someone without one falls back to their name",
        all(
            sidebar.item(i).text() == sidebar.item(i).data(Qt.ItemDataRole.UserRole).short_name
            for i in range(sidebar.count())
            if sidebar.item(i).data(Qt.ItemDataRole.UserRole) is not None
        ),
    )

    # Cancelling leaves the alcunha alone; typing the derived default clears it.
    FakeTextPrompt.replies = [None]
    window.edit_nickname(participant.id)
    app.processEvents()
    check("nickname: cancelling changes nothing", participant.nickname == "Zé")

    FakeTextPrompt.replies = [participant.default_short_name]
    window.edit_nickname(participant.id)
    app.processEvents()
    check(
        "nickname: the derived name is stored as no alcunha",
        participant.nickname == "" and shown_text(participant.id) == participant.default_short_name,
        participant.nickname,
    )

    # A view setting, so it belongs to the app rather than to the roster.
    check("nickname: the setting is remembered", database.get_state("show_nicknames") == "1")

    FakeTextPrompt.replies = ["Zé"]
    window.edit_nickname(participant.id)
    window.save_camp()
    app.processEvents()

    window.close()

    reopened = MainWindow(database)
    reopened.show()
    app.processEvents()
    check(
        "nickname: the setting is restored on reopening",
        reopened.show_nicknames
        and reopened.show_nicknames_action.isChecked()
        and reopened.nickname_input.value() == "short",
        reopened.nickname_input.value(),
    )
    check(
        "nickname: and the alcunha came back from the database",
        any(p.nickname == "Zé" for p in reopened.all_participants),
        [p.nickname for p in reopened.all_participants],
    )
    reopened.close()
    database.close()


def test_team_rename(app: QApplication, directory: str) -> None:
    """Renaming a team on its card, and the name outliving the teams in it."""
    database = Database(os.path.join(directory, "team_rename.db"))
    window = MainWindow(database)
    window.show()
    window.save_camp()
    window.generate_teams()
    app.processEvents()

    card = window.board._cards[0]
    check("team rename: starts as a label", not card.renaming and card.name_label.text() == "Equipa 1")

    card.name_label.edit_requested.emit()
    app.processEvents()
    check(
        "team rename: editor opens prefilled",
        card.renaming and card.name_editor.text() == "Equipa 1" and card.name_editor.hasSelectedText(),
    )

    card.name_editor.setText("Equipa 2")
    check("team rename: sibling's name refused", not card.name_editor.hasAcceptableInput())
    check("team rename: refusal shown", card.name_editor.property("invalid") == "true")
    QTest.keyClick(card.name_editor, Qt.Key.Key_Return)
    app.processEvents()
    check("team rename: refused name not applied", window.teams[0].name == "Equipa 1")
    check("team rename: editor stays open", card.renaming)

    card.name_editor.setText("  ")
    check("team rename: blank refused", not card.name_editor.hasAcceptableInput())

    card.name_editor.setText("Leões")
    QTest.keyClick(card.name_editor, Qt.Key.Key_Return)
    app.processEvents()
    check("team rename: applied", window.teams[0].name == "Leões")
    check("team rename: card back to a label", not card.renaming and card.name_label.text() == "Leões")
    check("team rename: counts as unsaved work", window._teams_dirty)

    # The name belongs to the slot, so shuffling or emptying it keeps it.
    window.generate_teams()
    app.processEvents()
    check("team rename: survives generating again", window.teams[0].name == "Leões")
    window.clear_teams()
    app.processEvents()
    check("team rename: survives clearing", window.teams[0].name == "Leões")

    # Saved with the arrangement, and restored with it.
    window.generate_teams()
    app.processEvents()
    FakeTextPrompt.replies = ["Equipas com nomes"]
    window.save_teams()
    app.processEvents()
    stored = database.list_arrangements(window.camp_id)
    window.clear_teams()
    window.rename_team(window.teams[0].id, "Equipa 1")
    app.processEvents()
    FakePrompts.yes_no = [True]
    window.load_arrangement(stored[0].id)
    app.processEvents()
    check("team rename: saved with the arrangement", window.teams[0].name == "Leões")

    # Escape backs out without touching the name.
    card = window.board._cards[0]
    card.start_rename()
    card.name_editor.setText("Tigres")
    QTest.keyClick(card.name_editor, Qt.Key.Key_Escape)
    app.processEvents()
    check("team rename: escape reverts", not card.renaming and window.teams[0].name == "Leões")

    # Switching camps starts from the default names again.
    FakeTextPrompt.replies = ["Outro campo"]
    window.new_camp()
    app.processEvents()
    check("team rename: names reset with the camp", window.teams[0].name == "Equipa 1")

    database.close()


def test_camp_sidebar(app: QApplication, directory: str) -> None:
    """The sidebar itself: clicking a row opens it, the ⋯ hitbox asks for a menu
    instead, and the collapsed state survives a restart."""
    path = os.path.join(directory, "sidebar.db")
    database = Database(path)
    window = MainWindow(database)
    window.show()
    window.save_camp()
    FakeTextPrompt.replies = ["Inverno 2026"]
    window.new_camp()
    app.processEvents()

    sidebar = window.camp_sidebar
    tree = sidebar._tree
    check(
        "sidebar: both camps listed",
        sorted(sidebar.camp_names()) == ["Campo 1", "Inverno 2026"],
        sidebar.camp_names(),
    )

    first = next(c for c in database.list_camps() if c.name == "Campo 1")
    item = sidebar._camp_item(first.id)
    tree.scrollToItem(item)
    app.processEvents()
    row = tree.visualRect(tree.indexFromItem(item)).adjusted(2, 1, -2, -1)

    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=row.center())
    app.processEvents()
    check("sidebar: click opens the camp", window.camp_id == first.id, window.camp_name)

    # The ⋯ hitbox asks for a menu and must not double as a row click. The menu
    # itself is modal, so the request is intercepted before it opens one.
    tree.menu_requested.disconnect(sidebar._open_menu)
    requested: list[int] = []
    tree.menu_requested.connect(lambda item, _pos: requested.append(item.data(0, ROLE_SUMMARY).id))

    inverno = next(c for c in database.list_camps() if c.name == "Inverno 2026")
    other = sidebar._camp_item(inverno.id)
    other_row = tree.visualRect(tree.indexFromItem(other)).adjusted(2, 1, -2, -1)
    QTest.mouseClick(
        tree.viewport(), Qt.MouseButton.LeftButton, pos=CampDelegate.menu_rect(other_row).center()
    )
    app.processEvents()
    check("sidebar: ⋯ asks for the menu", requested == [inverno.id], requested)
    check("sidebar: ⋯ does not switch camp", window.camp_id == first.id)

    sidebar.set_collapsed(True, notify=True)
    check("sidebar: collapse hides the list", not tree.isVisible() and sidebar.width() < 100)
    check("sidebar: collapsed state stored", database.get_state("camps_sidebar_collapsed") == "1")

    reopened = MainWindow(database)
    reopened.show()
    app.processEvents()
    check("sidebar: reopens collapsed", reopened.camp_sidebar.collapsed)

    database.close()


def test_icon(app: QApplication, directory: str) -> None:
    """The app icon: that it ships, that it loads, and that a window picks it
    up from the application rather than needing one set on it directly."""
    check("icon: ships with the package", asset_path(ICON_NAME).exists())

    install_icon(app)
    check("icon: loads", not app.windowIcon().isNull())

    database = Database(os.path.join(directory, "icon.db"))
    window = MainWindow(database)
    check("icon: a window inherits it", not window.windowIcon().isNull())
    database.close()


def test_easter_egg(app: QApplication, directory: str) -> None:
    """The rare Henrique toast: that it fires, that it fires through a signal
    connection, and that it stays away when the probability is zero."""
    check("egg: portrait ships with the package", asset_path(toast_module.IMAGE_NAME).exists())
    check("egg: portrait loads", not QPixmap(str(asset_path(toast_module.IMAGE_NAME))).isNull())

    database = Database(os.path.join(directory, "easter_egg.db"))
    window = MainWindow(database)
    window.show()
    app.processEvents()

    check("egg: no toast before anything happens", window._toast is None)

    easter_egg.PROBABILITY = 1.0
    try:
        # Through the signal, not the method: handlers are connected during
        # construction, so the wrapper has to be in place before that happens.
        window.board.sort_requested.emit()
        app.processEvents()
        toast = window._toast
        check("egg: a signal-driven action shows the toast", toast is not None and toast.isVisible())
        check(
            "egg: the toast cannot swallow a click",
            toast is not None
            and toast.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents),
        )
        check(
            "egg: the toast covers the whole screen",
            toast is not None and toast.geometry() == window.screen().geometry(),
            toast.geometry() if toast is not None else None,
        )
        check(
            "egg: the toast is its own window, off the taskbar",
            toast is not None
            and toast.isWindow()
            and bool(toast.windowFlags() & Qt.WindowType.Tool),
        )

        toast.hide()
        easter_egg.PROBABILITY = 0.0
        window.set_generation_mode("age")
        app.processEvents()
        check("egg: silent at probability zero", not window._toast.isVisible())
        check("egg: the action still ran", window.generation_mode == "age")
    finally:
        easter_egg.PROBABILITY = 0.0

    database.close()


def main() -> int:
    app = QApplication([])
    apply_theme(app)
    install_stubs()

    test_generators()
    test_generator_conflicts()
    test_generator_ignores_friends()
    test_csv()
    test_nicknames()
    test_search()
    test_camaratas()
    test_shades()
    test_migration()
    test_database()
    test_transfer()

    with tempfile.TemporaryDirectory() as directory:
        path, marker = test_window(app, directory)
        test_reopen(app, path, marker)
        test_widgets(app, directory)
        test_camarata_panel(app, directory)
        test_camp_sidebar(app, directory)
        test_conflicts(app, directory)
        test_friends(app, directory)
        test_search_window(app, directory)
        test_nickname_editing(app, directory)
        test_team_rename(app, directory)
        test_transfer_window(app, directory)
        test_icon(app, directory)
        test_easter_egg(app, directory)

    print("\nRESULT: " + ("FAILURES: " + ", ".join(failures) if failures else "ALL PASS"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
