"""Core domain types: participants and teams."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

Gender = str  # 'male' | 'female'


@dataclass
class Participant:
    name: str
    room: str
    gender: Gender
    age: int
    is_problematic: bool = False
    # An optional short name to show instead of `name`. Empty means "none given",
    # not "no short name": `short_name` falls back to one derived from the full
    # name, so the roster reads well before anybody has typed a single alcunha.
    nickname: str = ""
    # Ids of the people this participant must not share a team with. Ids rather
    # than object references: `Participant` is a dataclass, so two people
    # pointing at each other would send the generated `__eq__` and `__repr__`
    # into infinite recursion. Ids also survive the database round trip as-is,
    # and let the generators honour conflicts without a second argument.
    #
    # The relation is symmetric and both halves are stored. Keeping them in
    # step is the job of the helpers below — nothing else should touch this set.
    conflicts: set[str] = field(default_factory=set)
    # Ids of the brothers and friends this participant is recorded as having.
    # Stored exactly like `conflicts`, but it constrains nothing: the generators
    # never read it. It exists so that when a pair does land together — by the
    # draw or by hand — the board says so, which is what the user is watching
    # for. Recording a friendship that pulls people together would quietly undo
    # the mixing the whole app is for, so it stays a note, not a rule.
    friends: set[str] = field(default_factory=set)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @property
    def label(self) -> str:
        return f"{self.age} anos, {self.room}"

    @property
    def default_short_name(self) -> str:
        """First + last word of the full name — how people are addressed anyway,
        and it drops the middle names that make a card unreadable."""
        parts = self.name.split()
        return f"{parts[0]} {parts[-1]}" if len(parts) > 1 else self.name

    @property
    def short_name(self) -> str:
        """The alcunha if one was given, otherwise the derived default. Never
        empty, so a roster with only a few alcunhas filled in still shows a
        name for everybody."""
        return self.nickname or self.default_short_name

    def display_name(self, nicknames: bool) -> str:
        """What to draw for this participant under the current view setting.
        Every rendering site goes through here rather than re-deciding."""
        return self.short_name if nicknames else self.name


# Conflicts and friendships are the same shape — a symmetric set of ids per
# participant, both halves stored — and differ only in what the rest of the app
# does with them. So the mechanics are written once, against the name of the
# field, and each relation gets its own thin pair of names on top: callers say
# what they mean, and there is one place where a pair can go half-recorded.
CONFLICTS = "conflicts"
FRIENDS = "friends"


def related(a: Participant, b: Participant, relation: str) -> bool:
    """Whether these two are paired under `relation`. Reads both halves, so a
    set that somehow lost one of them still behaves the same everywhere."""
    return b.id in getattr(a, relation) or a.id in getattr(b, relation)


def link(a: Participant, b: Participant, relation: str) -> None:
    if a is b:
        return
    getattr(a, relation).add(b.id)
    getattr(b, relation).add(a.id)


def unlink(a: Participant, b: Participant, relation: str) -> None:
    getattr(a, relation).discard(b.id)
    getattr(b, relation).discard(a.id)


def set_related(
    participant: Participant,
    partner_ids: set[str],
    roster: list[Participant],
    relation: str,
) -> bool:
    """Makes `participant`'s `relation` exactly `partner_ids`, updating the other
    side of every pair added or dropped. Ids that aren't on the roster are
    ignored. Returns whether anything actually changed."""
    current: set[str] = getattr(participant, relation)
    wanted = {other for other in partner_ids if other != participant.id}
    if wanted == current:
        return False

    by_id = {other.id: other for other in roster}
    for other_id in wanted - current:
        other = by_id.get(other_id)
        if other is not None:
            link(participant, other, relation)
    for other_id in current - wanted:
        other = by_id.get(other_id)
        if other is not None:
            unlink(participant, other, relation)
        else:
            current.discard(other_id)
    return True


def in_conflict(a: Participant, b: Participant) -> bool:
    """Whether these two must be kept apart."""
    return related(a, b, CONFLICTS)


def link_conflict(a: Participant, b: Participant) -> None:
    link(a, b, CONFLICTS)


def unlink_conflict(a: Participant, b: Participant) -> None:
    unlink(a, b, CONFLICTS)


def set_conflicts(
    participant: Participant, partner_ids: set[str], roster: list[Participant]
) -> bool:
    return set_related(participant, partner_ids, roster, CONFLICTS)


def are_friends(a: Participant, b: Participant) -> bool:
    """Whether these two are recorded as brothers or friends. Never consulted by
    the generators — see `Participant.friends`."""
    return related(a, b, FRIENDS)


def link_friend(a: Participant, b: Participant) -> None:
    link(a, b, FRIENDS)


def unlink_friend(a: Participant, b: Participant) -> None:
    unlink(a, b, FRIENDS)


def set_friends(
    participant: Participant, partner_ids: set[str], roster: list[Participant]
) -> bool:
    return set_related(participant, partner_ids, roster, FRIENDS)


@dataclass
class Team:
    id: str
    name: str
    participants: list[Participant] = field(default_factory=list)

    @property
    def average_age(self) -> int | None:
        if not self.participants:
            return None
        return round(sum(p.age or 0 for p in self.participants) / len(self.participants))


def empty_teams(num_teams: int) -> list[Team]:
    """`num_teams` teams with no members, named the way the UI labels them."""
    return [Team(id=f"team-{i + 1}", name=f"Equipa {i + 1}") for i in range(num_teams)]


def sample_participants() -> list[Participant]:
    """Demo roster so the app has something to show on first launch."""
    # Camaratas are single-gender, so the demo roster is too — otherwise the app
    # would open flagging a fault in its own sample data. Two camaratas per
    # gender, which is also the smallest roster that shows the shade ramp doing
    # anything.
    # A few alcunhas, so "Mostrar alcunhas" visibly does something on the demo
    # roster; the rest fall back to the name, which is what an unfilled roster
    # looks like.
    rows = [
        ("Ana", "Aninhas", "female", "B", 12),
        ("Bruno", "", "male", "A", 10),
        ("Carla", "", "female", "B", 13),
        ("Daniel", "Dani", "male", "C", 14),
        ("Eva", "", "female", "D", 15),
        ("Filipe", "Pipo", "male", "C", 14),
        ("Gabriela", "Gabi", "female", "B", 9),
        ("Hugo", "", "male", "A", 8),
        ("Inês", "", "female", "D", 11),
    ]
    return [
        Participant(name=name, nickname=nickname, gender=gender, room=room, age=age)
        for name, nickname, gender, room, age in rows
    ]
