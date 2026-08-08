"""Finding a participant by name.

Kept out of the widgets, and free of Qt, so what counts as a match is one small
thing that can be read and tested on its own.

Matching is deliberately forgiving in the two ways a Portuguese roster needs it
to be: case is ignored, and so are accents. Somebody hunting for Inês types
"ines", and a roster full of Filipé and Sofía would otherwise be findable only by
whoever typed it in the first place.

It is not forgiving in a third way on purpose: this is a plain substring test,
not a fuzzy one. A typo finding nobody is a result the user can read and correct;
a typo finding three near-misses reads as if the app has an opinion.
"""

from __future__ import annotations

import unicodedata

from .models import Participant


def normalize(text: str) -> str:
    """Casefolded and stripped of accents, for comparing one name to another.

    NFKD splits an accented letter into its base and a combining mark, and the
    marks are then dropped — so "Inês" and "ines" meet in the middle.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def matches(participant: Participant, query: str) -> bool:
    """Whether `participant` answers to `query`.

    Both the full name and the alcunha are searched, and the alcunha is the one
    that was typed rather than `short_name`. `short_name` falls back to a derived
    first + last, so matching it would let a name the card never shows count as a
    hit — and would make what is findable depend on whether "Mostrar alcunhas"
    happens to be on. Searching both fields means the same query works either way.
    """
    needle = normalize(query.strip())
    if not needle:
        return False
    return needle in normalize(participant.name) or needle in normalize(participant.nickname)


def matching_ids(roster: list[Participant], query: str) -> set[str]:
    """Everyone on `roster` answering to `query`.

    An empty query matches nobody rather than everybody: callers pair this with
    a separate "is a search running at all" test, and returning the whole roster
    here would make an empty box look like a search that found everyone.
    """
    return {participant.id for participant in roster if matches(participant, query)}
