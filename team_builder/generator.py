"""Team generation strategies.

Both strategies try to keep conflicting participants apart, and both treat that
as best effort rather than a guarantee: separating everybody is graph colouring,
and a roster can simply make it impossible (three people who all conflict cannot
be split across two teams). What neither strategy will do is bend its own rule to
manage it — team sizes stay within one of each other, and the age bands stay in
place. When a pair can't be separated they are left together and the card's red
stripe says so, which is what the flag is for.

`Participant.friends` is deliberately not read here. Brothers and friends are a
note on the roster, not a constraint: joining them up would quietly undo the
mixing these strategies exist to produce, and the blue mark on a card only ever
reports that a pair happened to land together.
"""

from __future__ import annotations

import random

from .models import Participant, Team, empty_teams, in_conflict


def _target_sizes(total: int, num_teams: int) -> list[int]:
    """How many people each team should end up with, differing by at most one."""
    base, remainder = divmod(total, num_teams)
    return [base + (1 if i < remainder else 0) for i in range(num_teams)]


def _conflicts_with_any(participant: Participant, members: list[Participant]) -> bool:
    return any(in_conflict(participant, member) for member in members)


def _troubled(team: Team) -> list[Participant]:
    """Members of `team` who conflict with a team-mate."""
    return [
        member
        for member in team.participants
        if _conflicts_with_any(member, [p for p in team.participants if p is not member])
    ]


def _separate(teams: list[Team], neighbours_only: bool = False, passes: int = 2) -> None:
    """Swaps people between teams to break up conflicts, in place.

    Only ever swaps — never moves one person on their own — so every team keeps
    the size it was built with and neither strategy's size guarantee can be
    damaged by the repair. `neighbours_only` restricts a swap to the teams either
    side, which is what keeps the age-grouped bands roughly intact.

    Two passes and then it gives up: this is a nudge, not a solver.
    """
    for _ in range(passes):
        moved = False
        for i, team in enumerate(teams):
            for participant in _troubled(team):
                if _swap_out(teams, i, participant, neighbours_only):
                    moved = True
        if not moved:
            return


def _swap_out(
    teams: list[Team], index: int, participant: Participant, neighbours_only: bool
) -> bool:
    """Trades `participant` for someone from another team, if a trade helps both
    sides. Returns whether it happened."""
    team = teams[index]
    if neighbours_only:
        candidates = [j for j in (index - 1, index + 1) if 0 <= j < len(teams)]
    else:
        candidates = [j for j in range(len(teams)) if j != index]

    stayers = [p for p in team.participants if p is not participant]
    for j in candidates:
        other_team = teams[j]
        # Closest in age first: in the age-grouped case that is the swap that
        # disturbs the bands least, and in the balanced case it is harmless.
        for partner in sorted(
            other_team.participants,
            key=lambda p: abs((p.age or 0) - (participant.age or 0)),
        ):
            theirs = [p for p in other_team.participants if p is not partner]
            if _conflicts_with_any(participant, theirs):
                continue
            if _conflicts_with_any(partner, stayers):
                continue
            team.participants[team.participants.index(participant)] = partner
            other_team.participants[other_team.participants.index(partner)] = participant
            return True
    return False


def generate_balanced_teams(participants: list[Participant], num_teams: int) -> list[Team]:
    """Deals everyone out at random, so team sizes differ by at most one and the
    mix is random, while avoiding putting conflicting participants together."""
    teams = empty_teams(num_teams)

    # Each team is given its final size up front and never allowed past it, so
    # the sizes are the same multiset a plain round-robin would produce. The
    # shuffle is what keeps "who gets the extra person" random.
    sizes = _target_sizes(len(participants), num_teams)
    random.shuffle(sizes)

    shuffled = list(participants)
    random.shuffle(shuffled)
    # Most constrained first, so the people with conflicts choose while there is
    # still somewhere to put them. The sort is stable and the list was shuffled,
    # so this reorders who picks first without biasing where anyone lands.
    shuffled.sort(key=lambda p: -len(p.conflicts))

    for participant in shuffled:
        open_teams = [i for i in range(num_teams) if len(teams[i].participants) < sizes[i]]
        clean = [
            i for i in open_teams if not _conflicts_with_any(participant, teams[i].participants)
        ]
        # No clean team left means the roster can't be satisfied here; take any
        # open one rather than breaking the size rule to dodge it.
        teams[random.choice(clean or open_teams)].participants.append(participant)

    _separate(teams)

    # Placement order leaked the constraint sort — everyone with conflicts would
    # otherwise sit at the top of every team.
    for team in teams:
        random.shuffle(team.participants)

    return teams


def generate_age_grouped_teams(participants: list[Participant], num_teams: int) -> list[Team]:
    """Groups participants of similar age together: sorts everyone by age and
    splits them into `num_teams` contiguous, evenly-sized bands. The youngest
    participants land in the first team, the oldest in the last. Team sizes
    differ by at most one when the count doesn't divide evenly.

    Conflicts are then broken up by trading people between adjacent teams. That
    costs the bands their strict ordering — a resolved conflict means one pair
    crossed a boundary — but only ever between neighbours, and preferring the
    closest match in age, so a swapped pair are usually near-neighbours anyway.
    Sizes are untouched. Reshuffling whole bands to do better would cost more
    than the property is worth."""
    teams = empty_teams(num_teams)

    ordered = sorted(participants, key=lambda p: p.age or 0)
    start = 0
    for i, size in enumerate(_target_sizes(len(ordered), num_teams)):
        # The first teams get the extra member to absorb the leftover.
        teams[i].participants = ordered[start : start + size]
        start += size

    _separate(teams, neighbours_only=True)

    return teams
