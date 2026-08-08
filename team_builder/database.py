"""SQLite persistence for camps, rosters and saved team arrangements.

A single database file holds every camp. Camp records themselves are created,
renamed and deleted immediately — those are explicit actions in their own right.
A camp's roster and its team arrangements are only written when the user saves.

Participants are matched across saves by their in-memory uuid (`uid`), never by
delete-and-reinsert, so saving a roster does not disturb the arrangements that
reference those participants.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QStandardPaths

from .models import Participant, Team, link

DATABASE_FILENAME = "camps.db"


@dataclass(frozen=True)
class CampSummary:
    id: int
    name: str
    participants: int
    arrangements: int
    updated_at: str


@dataclass(frozen=True)
class ArrangementSummary:
    id: int
    name: str
    teams: int
    members: int
    updated_at: str


class UnknownParticipantError(Exception):
    """An arrangement referenced a participant that isn't in the saved roster."""


# Each entry moves the schema forward one version (tracked in PRAGMA user_version),
# so future changes are additive migrations rather than edits to this one.
MIGRATIONS: list[str] = [
    """
    CREATE TABLE camp (
        id          INTEGER PRIMARY KEY,
        name        TEXT NOT NULL UNIQUE,
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
    );

    CREATE TABLE participant (
        id              INTEGER PRIMARY KEY,
        camp_id         INTEGER NOT NULL REFERENCES camp(id) ON DELETE CASCADE,
        uid             TEXT NOT NULL,
        name            TEXT NOT NULL,
        room            TEXT NOT NULL,
        gender          TEXT NOT NULL CHECK (gender IN ('male', 'female')),
        age             INTEGER NOT NULL,
        is_problematic  INTEGER NOT NULL DEFAULT 0,
        position        INTEGER NOT NULL,
        UNIQUE (camp_id, uid)
    );

    CREATE TABLE arrangement (
        id          INTEGER PRIMARY KEY,
        camp_id     INTEGER NOT NULL REFERENCES camp(id) ON DELETE CASCADE,
        name        TEXT NOT NULL,
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL,
        UNIQUE (camp_id, name)
    );

    CREATE TABLE arrangement_team (
        id              INTEGER PRIMARY KEY,
        arrangement_id  INTEGER NOT NULL REFERENCES arrangement(id) ON DELETE CASCADE,
        team_key        TEXT NOT NULL,
        name            TEXT NOT NULL,
        position        INTEGER NOT NULL
    );

    CREATE TABLE arrangement_member (
        team_id         INTEGER NOT NULL REFERENCES arrangement_team(id) ON DELETE CASCADE,
        participant_id  INTEGER NOT NULL REFERENCES participant(id) ON DELETE CASCADE,
        position        INTEGER NOT NULL,
        PRIMARY KEY (team_id, participant_id)
    );

    CREATE TABLE app_state (
        key    TEXT PRIMARY KEY,
        value  TEXT
    );

    CREATE INDEX participant_camp ON participant(camp_id);
    CREATE INDEX arrangement_camp ON arrangement(camp_id);
    """,
    # Pairs who must not share a team. One row per pair, not two: the relation
    # is symmetric, and storing both directions is an invitation for the halves
    # to drift apart. `a_id < b_id` is what makes the row canonical, and the
    # load expands it back to both sides.
    #
    # Keyed on participant.id rather than (camp_id, uid) so foreign keys clean
    # the pairs up on their own whenever a participant goes — whether that is a
    # removal, a camp being deleted, or save_roster dropping a stale row. No
    # camp_id column: either endpoint already implies it.
    """
    CREATE TABLE participant_conflict (
        a_id  INTEGER NOT NULL REFERENCES participant(id) ON DELETE CASCADE,
        b_id  INTEGER NOT NULL REFERENCES participant(id) ON DELETE CASCADE,
        PRIMARY KEY (a_id, b_id),
        CHECK (a_id < b_id)
    );

    CREATE INDEX participant_conflict_b ON participant_conflict(b_id);
    """,
    # The short name to show instead of the full one. Empty rather than NULL:
    # "no alcunha given" is the ordinary case, not a missing value, and the
    # model derives a short name of its own when this is blank. Existing rows
    # take the default, so an older database needs no backfill.
    """
    ALTER TABLE participant ADD COLUMN nickname TEXT NOT NULL DEFAULT '';
    """,
    # Brothers and friends. Same shape as `participant_conflict` — canonical
    # `a_id < b_id`, cascading off either endpoint — and a separate table rather
    # than a `kind` column on that one: nothing ever queries the two together,
    # and a shared table would let a pair be recorded as both at once.
    """
    CREATE TABLE participant_friend (
        a_id  INTEGER NOT NULL REFERENCES participant(id) ON DELETE CASCADE,
        b_id  INTEGER NOT NULL REFERENCES participant(id) ON DELETE CASCADE,
        PRIMARY KEY (a_id, b_id),
        CHECK (a_id < b_id)
    );

    CREATE INDEX participant_friend_b ON participant_friend(b_id);
    """,
]

# The pair tables, by the `Participant` field they hold. Load and save walk this
# rather than naming either table twice.
PAIR_TABLES = {"conflicts": "participant_conflict", "friends": "participant_friend"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def default_database_path() -> str:
    """Per-user application data directory, e.g.
    ~/.local/share/APCC Gerador de Equipas/camps.db on Linux."""
    directory = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppDataLocation
    )
    return os.path.join(directory or os.path.expanduser("~/.team-builder"), DATABASE_FILENAME)


class Database:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

        self._connection = sqlite3.connect(path)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def close(self) -> None:
        self._connection.close()

    def schema_version(self) -> int:
        """How far the migrations have been applied. Recorded in exports for
        diagnostics; nothing reads it back."""
        return int(self._connection.execute("PRAGMA user_version").fetchone()[0])

    def _migrate(self) -> None:
        version = self._connection.execute("PRAGMA user_version").fetchone()[0]
        for target, script in enumerate(MIGRATIONS[version:], start=version + 1):
            self._connection.executescript(script)
            self._connection.execute(f"PRAGMA user_version = {target}")
            self._connection.commit()

    def _touch_camp(self, camp_id: int) -> None:
        self._connection.execute(
            "UPDATE camp SET updated_at = ? WHERE id = ?", (_now(), camp_id)
        )

    # -- camps ------------------------------------------------------------

    def list_camps(self) -> list[CampSummary]:
        rows = self._connection.execute(
            """
            SELECT camp.id, camp.name, camp.updated_at,
                   (SELECT COUNT(*) FROM participant WHERE participant.camp_id = camp.id)
                       AS participants,
                   (SELECT COUNT(*) FROM arrangement WHERE arrangement.camp_id = camp.id)
                       AS arrangements
              FROM camp
             ORDER BY camp.name COLLATE NOCASE
            """
        ).fetchall()
        return [
            CampSummary(
                id=row["id"],
                name=row["name"],
                participants=row["participants"],
                arrangements=row["arrangements"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def create_camp(self, name: str) -> int:
        timestamp = _now()
        with self._connection:
            cursor = self._connection.execute(
                "INSERT INTO camp (name, created_at, updated_at) VALUES (?, ?, ?)",
                (name, timestamp, timestamp),
            )
        return int(cursor.lastrowid)

    def rename_camp(self, camp_id: int, name: str) -> None:
        with self._connection:
            self._connection.execute(
                "UPDATE camp SET name = ?, updated_at = ? WHERE id = ?",
                (name, _now(), camp_id),
            )

    def delete_camp(self, camp_id: int) -> None:
        with self._connection:
            self._connection.execute("DELETE FROM camp WHERE id = ?", (camp_id,))

    def camp_name(self, camp_id: int) -> str | None:
        row = self._connection.execute(
            "SELECT name FROM camp WHERE id = ?", (camp_id,)
        ).fetchone()
        return row["name"] if row else None

    # -- roster -----------------------------------------------------------

    def load_roster(self, camp_id: int) -> list[Participant]:
        rows = self._connection.execute(
            """
            SELECT uid, name, nickname, room, gender, age, is_problematic
              FROM participant
             WHERE camp_id = ?
             ORDER BY position, id
            """,
            (camp_id,),
        ).fetchall()
        participants = [
            Participant(
                id=row["uid"],
                name=row["name"],
                nickname=row["nickname"],
                room=row["room"],
                gender=row["gender"],
                age=row["age"],
                is_problematic=bool(row["is_problematic"]),
            )
            for row in rows
        ]

        by_uid = {participant.id: participant for participant in participants}
        for relation, table in PAIR_TABLES.items():
            for pair in self._connection.execute(
                f"""
                SELECT a.uid AS a_uid, b.uid AS b_uid
                  FROM {table}
                  JOIN participant a ON a.id = {table}.a_id
                  JOIN participant b ON b.id = {table}.b_id
                 WHERE a.camp_id = ?
                """,
                (camp_id,),
            ):
                one, other = by_uid.get(pair["a_uid"]), by_uid.get(pair["b_uid"])
                if one is not None and other is not None:
                    link(one, other, relation)

        return participants

    def save_roster(self, camp_id: int, participants: list[Participant]) -> None:
        """Updates rows in place, inserts new ones, and deletes the ones no longer
        on the roster. Deleting cascades into saved arrangements, which is the
        intent: a participant removed from the camp is gone from its teams too."""
        with self._connection:
            existing = {
                row["uid"]: row["id"]
                for row in self._connection.execute(
                    "SELECT uid, id FROM participant WHERE camp_id = ?", (camp_id,)
                )
            }

            for position, participant in enumerate(participants):
                values = (
                    participant.name,
                    participant.nickname,
                    participant.room,
                    participant.gender,
                    participant.age,
                    int(participant.is_problematic),
                    position,
                )
                if participant.id in existing:
                    self._connection.execute(
                        """
                        UPDATE participant
                           SET name = ?, nickname = ?, room = ?, gender = ?,
                               age = ?, is_problematic = ?, position = ?
                         WHERE id = ?
                        """,
                        values + (existing[participant.id],),
                    )
                else:
                    self._connection.execute(
                        """
                        INSERT INTO participant
                            (camp_id, uid, name, nickname, room, gender, age,
                             is_problematic, position)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (camp_id, participant.id) + values,
                    )

            stale = set(existing) - {p.id for p in participants}
            if stale:
                self._connection.executemany(
                    "DELETE FROM participant WHERE camp_id = ? AND uid = ?",
                    [(camp_id, uid) for uid in stale],
                )

            for relation, table in PAIR_TABLES.items():
                self._save_pairs(camp_id, participants, relation, table)
            self._touch_camp(camp_id)

    def _save_pairs(
        self, camp_id: int, participants: list[Participant], relation: str, table: str
    ) -> None:
        """Rewrites the camp's pairs of one kind from scratch.

        Pairs have no identity of their own and there are only ever a handful,
        so replacing the lot is simpler than diffing — and canonicalising into a
        set on the way in means a duplicate or a half-recorded pair can't reach
        the table. Deleting by `a_id` alone is enough: both ends of a pair are
        always in the same camp.
        """
        # Re-read the ids: the map built before the insert loop predates any row
        # inserted for a participant added since the last save.
        ids = {
            row["uid"]: row["id"]
            for row in self._connection.execute(
                "SELECT uid, id FROM participant WHERE camp_id = ?", (camp_id,)
            )
        }
        self._connection.execute(
            f"DELETE FROM {table} WHERE a_id IN"
            " (SELECT id FROM participant WHERE camp_id = ?)",
            (camp_id,),
        )
        pairs = {
            tuple(sorted((ids[participant.id], ids[other])))
            for participant in participants
            if participant.id in ids
            for other in getattr(participant, relation)
            if other in ids and other != participant.id
        }
        if pairs:
            self._connection.executemany(
                f"INSERT INTO {table} (a_id, b_id) VALUES (?, ?)",
                sorted(pairs),
            )

    # -- arrangements -----------------------------------------------------

    def list_arrangements(self, camp_id: int) -> list[ArrangementSummary]:
        rows = self._connection.execute(
            """
            SELECT arrangement.id, arrangement.name, arrangement.updated_at,
                   (SELECT COUNT(*) FROM arrangement_team
                     WHERE arrangement_team.arrangement_id = arrangement.id) AS teams,
                   (SELECT COUNT(*) FROM arrangement_member
                      JOIN arrangement_team ON arrangement_team.id = arrangement_member.team_id
                     WHERE arrangement_team.arrangement_id = arrangement.id) AS members
              FROM arrangement
             WHERE arrangement.camp_id = ?
             ORDER BY arrangement.updated_at DESC
            """,
            (camp_id,),
        ).fetchall()
        return [
            ArrangementSummary(
                id=row["id"],
                name=row["name"],
                teams=row["teams"],
                members=row["members"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def save_arrangement(self, camp_id: int, name: str, teams: list[Team]) -> int:
        """Writes `teams` under `name`, replacing an arrangement of the same name.
        The roster must already be saved — arrangements reference participant rows."""
        timestamp = _now()
        with self._connection:
            participant_ids = {
                row["uid"]: row["id"]
                for row in self._connection.execute(
                    "SELECT uid, id FROM participant WHERE camp_id = ?", (camp_id,)
                )
            }

            unknown = [
                participant.name
                for team in teams
                for participant in team.participants
                if participant.id not in participant_ids
            ]
            if unknown:
                raise UnknownParticipantError(", ".join(unknown))

            row = self._connection.execute(
                "SELECT id FROM arrangement WHERE camp_id = ? AND name = ?", (camp_id, name)
            ).fetchone()

            if row:
                arrangement_id = int(row["id"])
                self._connection.execute(
                    "UPDATE arrangement SET updated_at = ? WHERE id = ?",
                    (timestamp, arrangement_id),
                )
                self._connection.execute(
                    "DELETE FROM arrangement_team WHERE arrangement_id = ?", (arrangement_id,)
                )
            else:
                cursor = self._connection.execute(
                    """
                    INSERT INTO arrangement (camp_id, name, created_at, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (camp_id, name, timestamp, timestamp),
                )
                arrangement_id = int(cursor.lastrowid)

            for position, team in enumerate(teams):
                cursor = self._connection.execute(
                    """
                    INSERT INTO arrangement_team (arrangement_id, team_key, name, position)
                    VALUES (?, ?, ?, ?)
                    """,
                    (arrangement_id, team.id, team.name, position),
                )
                team_row_id = int(cursor.lastrowid)
                self._connection.executemany(
                    """
                    INSERT INTO arrangement_member (team_id, participant_id, position)
                    VALUES (?, ?, ?)
                    """,
                    [
                        (team_row_id, participant_ids[participant.id], member_position)
                        for member_position, participant in enumerate(team.participants)
                    ],
                )

            self._touch_camp(camp_id)

        return arrangement_id

    def load_arrangement(self, arrangement_id: int, roster: list[Participant]) -> list[Team]:
        """Rebuilds teams from a saved arrangement, reusing the roster's own
        `Participant` objects so a flag toggled in one place shows up everywhere."""
        by_uid = {participant.id: participant for participant in roster}

        teams: list[Team] = []
        for team_row in self._connection.execute(
            """
            SELECT id, team_key, name FROM arrangement_team
             WHERE arrangement_id = ? ORDER BY position, id
            """,
            (arrangement_id,),
        ).fetchall():
            members = self._connection.execute(
                """
                SELECT participant.uid AS uid
                  FROM arrangement_member
                  JOIN participant ON participant.id = arrangement_member.participant_id
                 WHERE arrangement_member.team_id = ?
                 ORDER BY arrangement_member.position
                """,
                (team_row["id"],),
            ).fetchall()

            teams.append(
                Team(
                    id=team_row["team_key"],
                    name=team_row["name"],
                    participants=[
                        by_uid[row["uid"]] for row in members if row["uid"] in by_uid
                    ],
                )
            )
        return teams

    def arrangement_name(self, arrangement_id: int) -> str | None:
        row = self._connection.execute(
            "SELECT name FROM arrangement WHERE id = ?", (arrangement_id,)
        ).fetchone()
        return row["name"] if row else None

    def arrangement_camp(self, arrangement_id: int) -> int | None:
        row = self._connection.execute(
            "SELECT camp_id FROM arrangement WHERE id = ?", (arrangement_id,)
        ).fetchone()
        return int(row["camp_id"]) if row else None

    def rename_arrangement(self, arrangement_id: int, name: str) -> None:
        with self._connection:
            self._connection.execute(
                "UPDATE arrangement SET name = ?, updated_at = ? WHERE id = ?",
                (name, _now(), arrangement_id),
            )

    def delete_arrangement(self, arrangement_id: int) -> None:
        with self._connection:
            self._connection.execute("DELETE FROM arrangement WHERE id = ?", (arrangement_id,))

    # -- app state --------------------------------------------------------

    def get_state(self, key: str) -> str | None:
        row = self._connection.execute(
            "SELECT value FROM app_state WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO app_state (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )
