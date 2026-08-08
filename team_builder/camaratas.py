"""Camaratas read back out of the roster.

The app never assigns a camarata. It is typed on the add-participant form or
imported from the CSV's `room` column, and it stays exactly as the user wrote
it. What this module does is read the structure back out: which camaratas are in
use, who sleeps in each, and how they line up by age within each gender.

That ordering is not decoration — it is what the participant cards are shaded
by (see `shading.py`), so a camarata's place in it has to come from the data
rather than from anything the user has to keep in sync by hand.

A camarata belongs to one gender. Two genders in the same camarata is a mistake
in the data, not a configuration: such a camarata sits in neither gender's age
order and is flagged instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Participant

MIXED = "mixed"  # the "gender" of a camarata whose members do not agree on one

# Girls first, then boys — the order the camaratas panel lists them in.
GENDER_ORDER = ("female", "male")

GENDER_LABELS = {
    "female": "Feminina",
    "male": "Masculina",
    MIXED: "Géneros misturados",
}
GENDER_GLYPHS = {"female": "♀", "male": "♂", MIXED: "⚠"}


@dataclass
class Camarata:
    """One camarata and its place in its gender's age order."""

    name: str
    gender: str  # 'female' | 'male', or MIXED
    members: list[Participant] = field(default_factory=list)
    # Youngest camarata of the gender is rank 0. A mixed camarata is in no
    # order at all, so it has no rank.
    rank: int | None = None
    rank_count: int = 0

    @property
    def size(self) -> int:
        return len(self.members)

    @property
    def is_mixed(self) -> bool:
        return self.gender == MIXED

    @property
    def average_age(self) -> float:
        """What the camarata is ordered by. 0 for an empty one, which cannot
        happen while camaratas are derived from the people in them."""
        if not self.members:
            return 0.0
        return sum(member.age or 0 for member in self.members) / len(self.members)

    @property
    def age_range(self) -> tuple[int, int]:
        ages = [member.age or 0 for member in self.members] or [0]
        return min(ages), max(ages)

    @property
    def age_label(self) -> str:
        low, high = self.age_range
        return f"{low} anos" if low == high else f"{low}–{high} anos"

    @property
    def size_label(self) -> str:
        return f"{self.size} pessoa" + ("" if self.size == 1 else "s")

    @property
    def gender_label(self) -> str:
        return GENDER_LABELS.get(self.gender, self.gender)

    @property
    def glyph(self) -> str:
        return GENDER_GLYPHS.get(self.gender, "")


def _gender_of(members: list[Participant]) -> str:
    genders = {member.gender for member in members}
    return genders.pop() if len(genders) == 1 else MIXED


def describe_camaratas(participants: list[Participant]) -> list[Camarata]:
    """Every camarata in the roster, ranked by average age within its gender.

    Returned girls first, then boys, each youngest camarata first, with any
    mixed ones last.

    Someone with no camarata typed is left out entirely rather than filed under
    a "Sem camarata" bucket: that bucket is the *absence* of a camarata, it will
    almost always hold both genders, and counting it would mean the app reported
    a mixed-gender fault for as long as one person's camarata was blank.
    """
    buckets: dict[str, list[Participant]] = {}
    for participant in participants:
        if participant.room:
            buckets.setdefault(participant.room, []).append(participant)

    camaratas = [
        Camarata(name=name, gender=_gender_of(members), members=members)
        for name, members in buckets.items()
    ]

    ordered: list[Camarata] = []
    for gender in GENDER_ORDER:
        # Ties are broken on the youngest member and then the name, so equal
        # averages can't reshuffle the ranks — and the colours with them —
        # between one render and the next.
        of_gender = sorted(
            (c for c in camaratas if c.gender == gender),
            key=lambda c: (c.average_age, c.age_range[0], c.name.lower()),
        )
        for rank, camarata in enumerate(of_gender):
            camarata.rank = rank
            camarata.rank_count = len(of_gender)
        ordered.extend(of_gender)

    ordered.extend(c for c in camaratas if c.is_mixed)
    return ordered


def count_by_gender(camaratas: list[Camarata]) -> dict[str, int]:
    """How the camaratas are distributed, keyed by gender (MIXED included)."""
    counts: dict[str, int] = {}
    for camarata in camaratas:
        counts[camarata.gender] = counts.get(camarata.gender, 0) + 1
    return counts
