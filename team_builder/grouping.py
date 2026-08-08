"""Grouping helpers for the participant sidebar."""

from __future__ import annotations

from .models import Participant

# What an unnamed camarata is filed under. Everything that keys off a camarata
# name — the sidebar headers, the camaratas panel, the card shades — has to
# agree on it, so it lives here rather than being spelled out in each of them.
NO_ROOM = "Sem camarata"


def room_key(participant: Participant) -> str:
    return participant.room or NO_ROOM


def group_by_room(participants: list[Participant]) -> dict[str, list[Participant]]:
    """Buckets participants by room, keeping the order rooms first appear in."""
    grouped: dict[str, list[Participant]] = {}
    for participant in participants:
        grouped.setdefault(room_key(participant), []).append(participant)
    return grouped
