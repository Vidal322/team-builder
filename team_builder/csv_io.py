"""CSV import of participant rosters."""

from __future__ import annotations

import csv

from .models import Participant

REQUIRED_COLUMNS = ("name", "room", "gender", "age")

# Read when present, ignored when absent — adding one of these to REQUIRED_COLUMNS
# would reject every roster exported before alcunhas existed. Either spelling
# works, since the header is whatever the spreadsheet happened to be typed in.
NICKNAME_COLUMNS = ("nickname", "alcunha")

# Accept the English values the web version expected, plus the Portuguese
# spellings people actually type into spreadsheets.
GENDERS = {
    "male": "male",
    "m": "male",
    "masculino": "male",
    "rapaz": "male",
    "female": "female",
    "f": "female",
    "feminino": "female",
    "rapariga": "female",
}


class CSVFormatError(Exception):
    """Raised when a file can be read but isn't a usable roster."""


def read_participants(path: str) -> list[Participant]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)

        if not reader.fieldnames:
            raise CSVFormatError("O ficheiro está vazio.")

        # Map required column -> the header as actually spelled in the file.
        headers = {(h or "").strip().lower(): (h or "") for h in reader.fieldnames}
        missing = [c for c in REQUIRED_COLUMNS if c not in headers]
        if missing:
            raise CSVFormatError(
                "Colunas em falta: "
                + ", ".join(missing)
                + ".\nO ficheiro deve ter as colunas: name, room, gender, age."
            )

        participants: list[Participant] = []
        for line_number, row in enumerate(reader, start=2):
            def value(column: str) -> str:
                return (row.get(headers[column]) or "").strip()

            name = value("name")
            if not name:
                continue  # Skip blank lines rather than failing on them.

            age_text = value("age")
            try:
                age = int(float(age_text))
            except ValueError:
                raise CSVFormatError(
                    f'Linha {line_number}: idade inválida ("{age_text}").'
                ) from None

            gender_text = value("gender").lower()
            gender = GENDERS.get(gender_text)
            if gender is None:
                raise CSVFormatError(
                    f'Linha {line_number}: género inválido ("{gender_text}"). '
                    "Use male/female ou masculino/feminino."
                )

            nickname = next(
                (value(column) for column in NICKNAME_COLUMNS if column in headers), ""
            )

            participants.append(
                Participant(
                    name=name,
                    nickname=nickname,
                    room=value("room"),
                    gender=gender,
                    age=age,
                )
            )

        if not participants:
            raise CSVFormatError("Não foi encontrado nenhum participante no ficheiro.")

        return participants
