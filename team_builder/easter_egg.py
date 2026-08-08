"""A rare, harmless interruption.

Every user action gets a `PROBABILITY` roll; winning one shows the toast in
`widgets/toast.py`. There is no controller or command object to hook — the main
window's handlers *are* the actions — so this wraps the handler methods on the
instance. It has to run before those methods are connected to any signal, since
a `connect` captures the bound method as it is at that moment.

Set `PROBABILITY = 0.0` to turn the whole thing off; the tests do exactly that.
"""

from __future__ import annotations

import functools
import inspect
import random

PROBABILITY = 1 / 100

# The mutating, deliberate actions. Search is deliberately absent: it fires per
# keystroke, which would make a rare event feel like a reaction to typing.
ACTION_METHODS = (
    "new_camp",
    "rename_camp",
    "delete_camp",
    "save_camp",
    "save_teams",
    "load_arrangement",
    "rename_arrangement",
    "delete_arrangement",
    "export_pdf",
    "import_csv",
    "generate_teams",
    "clear_teams",
    "sort_by_age",
    "set_age_sort",
    "set_generation_mode",
    "set_show_nicknames",
    "add_participant",
    "remove_participant",
    "toggle_problematic",
    "edit_conflicts",
    "edit_friends",
    "edit_nickname",
    "rename_team",
    "_assign_to_team",
    "unassign",
    "_change_team_count",
    "_change_camp",
    "_toggle_add_form",
)


def install(window) -> None:
    """Wraps `window`'s action handlers so each one may trigger the egg."""
    for name in ACTION_METHODS:
        handler = getattr(window, name)
        setattr(window, name, _wrapped(handler, window))


def _wrapped(handler, window):
    # Qt sizes what it sends a slot from the slot's signature. A variadic
    # wrapper looks like it accepts everything, so a signal that carries an
    # argument (`currentIndexChanged(int)`) would start feeding it to handlers
    # that take none. Drop the extras here instead.
    limit = _positional_limit(handler)

    @functools.wraps(handler)
    def action(*args, **kwargs):
        if limit is not None:
            args = args[:limit]
        result = handler(*args, **kwargs)
        # After the handler, not before: a handler that raises leaves no stray
        # toast, and the toast lands on top of the result the user just got.
        if random.random() < PROBABILITY:
            window.show_henrique()
        return result

    return action


def _positional_limit(handler) -> int | None:
    """How many positional arguments `handler` accepts, or None if it takes any
    number of them."""
    try:
        params = inspect.signature(handler).parameters.values()
    except (TypeError, ValueError):  # pragma: no cover - not a Python callable
        return None
    if any(p.kind is p.VAR_POSITIONAL for p in params):
        return None
    positional = (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    )
    return sum(1 for p in params if p.kind in positional)
