"""Export and import of camps as a portable `.equipas` file.

A JSON document rather than a copy of the database file, for two reasons. A
`.db` can only be swapped in wholesale, never merged into camps you already
have — and an older app opening a newer one misreads it in silence, since
`Database._migrate` only ever walks *forward* from `PRAGMA user_version`.
Reading a foreign `.db` would also mean opening a second `Database` on it,
which migrates the user's own source file as a side effect of looking at it.

The format is deliberately not the schema. Participants are keyed by their uid
and teams reference those uids, so a future migration changes nothing here and
files exported today keep opening.
"""

from __future__ import annotations

import json
from datetime import datetime

from .database import Database, UnknownParticipantError
from .models import Participant, Team, link

FORMAT = "apcc-gerador-de-equipas"
FORMAT_VERSION = 1
FILE_EXTENSION = ".equipas"

GENDERS = ("male", "female")


class TransferFormatError(Exception):
    """Raised when a file can be read but isn't a usable export."""


# -- export ---------------------------------------------------------------


def build_document(database: Database, camp_ids: list[int]) -> dict:
    """The whole document for `camp_ids`, in the order given."""
    return {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        # Written for diagnostics only, never read back: the format is decoupled
        # from the schema on purpose.
        "schema_version": database.schema_version(),
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "camps": [_camp_document(database, camp_id) for camp_id in camp_ids],
    }


def _camp_document(database: Database, camp_id: int) -> dict:
    roster = database.load_roster(camp_id)
    return {
        "name": database.camp_name(camp_id) or "",
        # Roster order is the list order — `position` needs no field of its own.
        "participants": [_participant_document(person) for person in roster],
        "arrangements": [
            {
                "name": summary.name,
                "teams": [
                    {
                        "key": team.id,
                        "name": team.name,
                        "members": [member.id for member in team.participants],
                    }
                    for team in database.load_arrangement(summary.id, roster)
                ],
            }
            for summary in database.list_arrangements(camp_id)
        ],
    }


def _participant_document(person: Participant) -> dict:
    return {
        "uid": person.id,
        "name": person.name,
        "nickname": person.nickname,
        "room": person.room,
        "gender": person.gender,
        "age": person.age,
        "is_problematic": person.is_problematic,
        # Written on both members. Redundant on purpose: the file stays readable
        # one participant at a time, and the import replays them through `link`,
        # which is symmetric and idempotent. Sorted so two exports of the same
        # camp are byte-identical.
        "conflicts": sorted(person.conflicts),
        "friends": sorted(person.friends),
    }


def write_document(database: Database, camp_ids: list[int], path: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(build_document(database, camp_ids), handle, ensure_ascii=False, indent=2)
        handle.write("\n")


# -- reading and validation -----------------------------------------------

NOT_OURS = "O ficheiro não é um ficheiro de dados do Gerador de Equipas."


def read_document(path: str) -> dict:
    """Parses and fully validates the file. Every check happens here, before the
    import writes anything, so a bad file fails having changed nothing."""
    with open(path, encoding="utf-8") as handle:
        try:
            document = json.load(handle)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise TransferFormatError(NOT_OURS) from None

    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise TransferFormatError(NOT_OURS)

    version = document.get("format_version")
    if not isinstance(version, int):
        raise TransferFormatError(NOT_OURS)
    if version > FORMAT_VERSION:
        raise TransferFormatError(
            "Este ficheiro foi criado por uma versão mais recente da aplicação."
        )

    camps = document.get("camps")
    if not isinstance(camps, list) or not camps:
        raise TransferFormatError("O ficheiro não contém nenhum campo.")
    for camp in camps:
        _validate_camp(camp)

    return document


def _validate_camp(camp: object) -> None:
    if not isinstance(camp, dict):
        raise TransferFormatError(NOT_OURS)

    name = camp.get("name")
    if not isinstance(name, str) or not name.strip():
        raise TransferFormatError("O ficheiro tem um campo sem nome.")
    where = f"Campo «{name}»"

    participants = camp.get("participants")
    if not isinstance(participants, list):
        raise TransferFormatError(f"{where}: lista de participantes em falta.")

    uids: set[str] = set()
    for person in participants:
        _validate_participant(person, where, uids)

    arrangements = camp.get("arrangements", [])
    if not isinstance(arrangements, list):
        raise TransferFormatError(f"{where}: lista de equipas guardadas em falta.")
    for arrangement in arrangements:
        _validate_arrangement(arrangement, where, uids)


def _validate_participant(person: object, where: str, uids: set[str]) -> None:
    if not isinstance(person, dict):
        raise TransferFormatError(f"{where}: participante inválido.")

    uid = person.get("uid")
    if not isinstance(uid, str) or not uid:
        raise TransferFormatError(f"{where}: participante sem identificador.")
    if uid in uids:
        raise TransferFormatError(f"{where}: identificador repetido ({uid}).")
    uids.add(uid)

    name = person.get("name")
    if not isinstance(name, str) or not name.strip():
        raise TransferFormatError(f"{where}: participante sem nome.")

    age = person.get("age")
    # `bool` is an `int` in Python, and `True` is not an age.
    if not isinstance(age, int) or isinstance(age, bool):
        raise TransferFormatError(f'{where}: idade inválida ("{age}") em {name}.')

    gender = person.get("gender")
    if gender not in GENDERS:
        raise TransferFormatError(f'{where}: género inválido ("{gender}") em {name}.')


def _validate_arrangement(arrangement: object, where: str, uids: set[str]) -> None:
    if not isinstance(arrangement, dict):
        raise TransferFormatError(f"{where}: equipas guardadas inválidas.")

    name = arrangement.get("name")
    if not isinstance(name, str) or not name.strip():
        raise TransferFormatError(f"{where}: equipas guardadas sem nome.")
    where = f"{where}, equipas «{name}»"

    teams = arrangement.get("teams")
    if not isinstance(teams, list):
        raise TransferFormatError(f"{where}: lista de equipas em falta.")

    for team in teams:
        if not isinstance(team, dict):
            raise TransferFormatError(f"{where}: equipa inválida.")
        if not isinstance(team.get("key"), str) or not isinstance(team.get("name"), str):
            raise TransferFormatError(f"{where}: equipa sem nome.")
        members = team.get("members")
        if not isinstance(members, list):
            raise TransferFormatError(f"{where}: lista de participantes em falta.")
        for uid in members:
            if uid not in uids:
                raise TransferFormatError(f"{where}: participante desconhecido ({uid}).")


# -- import ---------------------------------------------------------------


def unique_camp_name(taken: set[str], name: str) -> str:
    """`name`, or the first free `name (2)`, `name (3)`… `camp.name` is UNIQUE
    across the whole database, so this is the one collision that actually bites.
    Compared case-insensitively, like the sidebar's own ordering."""
    lowered = {other.casefold() for other in taken}
    if name.casefold() not in lowered:
        return name
    suffix = 2
    while f"{name} ({suffix})".casefold() in lowered:
        suffix += 1
    return f"{name} ({suffix})"


def import_document(database: Database, document: dict) -> list[tuple[int, str]]:
    """Adds every camp in `document` to `database`, never touching one already
    there. Returns the (id, name) of each camp created, in file order."""
    taken = {summary.name for summary in database.list_camps()}
    created: list[tuple[int, str]] = []
    try:
        for camp in document["camps"]:
            name = unique_camp_name(taken, camp["name"].strip())
            taken.add(name)
            camp_id = database.create_camp(name)
            created.append((camp_id, name))
            _import_camp(database, camp_id, camp)
    except Exception:
        # Everything created in this run is brand new, so dropping it is safe —
        # and the cascades clean up the rosters and arrangements underneath.
        for camp_id, _ in created:
            database.delete_camp(camp_id)
        raise
    return created


def _import_camp(database: Database, camp_id: int, camp: dict) -> None:
    roster = [_participant(person) for person in camp["participants"]]
    by_uid = {person.id: person for person in roster}

    # Replayed after the whole roster exists, so a pair naming someone further
    # down the file still lands on both halves.
    for person, source in zip(roster, camp["participants"]):
        for relation in ("conflicts", "friends"):
            for uid in source.get(relation, []):
                other = by_uid.get(uid)
                if other is not None:
                    link(person, other, relation)

    database.save_roster(camp_id, roster)

    for arrangement in camp.get("arrangements", []):
        where = f'Campo «{camp["name"]}», equipas «{arrangement["name"]}»'

        def member(uid: str) -> Participant:
            person = by_uid.get(uid)
            if person is None:
                raise TransferFormatError(f"{where}: participante desconhecido ({uid}).")
            return person

        teams = [
            Team(
                id=team["key"],
                name=team["name"],
                participants=[member(uid) for uid in team["members"]],
            )
            for team in arrangement["teams"]
        ]
        try:
            database.save_arrangement(camp_id, arrangement["name"].strip(), teams)
        except UnknownParticipantError as error:
            # `read_document` rules this out; kept so an unvalidated document
            # still fails cleanly rather than leaving half a camp behind.
            raise TransferFormatError(f"{where}: participante desconhecido ({error}).") from None


def _participant(person: dict) -> Participant:
    # The uid is kept, not regenerated: it is what a saved arrangement's members
    # resolve through. Collision with an existing row can't happen — uids are
    # uuid4 and `UNIQUE (camp_id, uid)` is scoped to a camp just created empty.
    return Participant(
        id=person["uid"],
        name=person["name"].strip(),
        nickname=str(person.get("nickname", "")),
        room=str(person.get("room", "")),
        gender=person["gender"],
        age=person["age"],
        is_problematic=bool(person.get("is_problematic", False)),
    )
