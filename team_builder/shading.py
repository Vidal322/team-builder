"""Card colours derived from a camarata's place in its gender's age order.

The hue still says gender — pink for a girl, blue for a boy, the same two
colours the cards have always used. What varies now is the strength: within a
gender, the youngest camarata is palest and the oldest is fullest, so the board
says at a glance which end of the roster a card came from without anyone having
to read the ages off it.

The ramp is interpolated rather than a fixed list of swatches, because how many
camaratas exist is whatever the roster happens to contain — two camaratas get
the two endpoints, six get six evenly-spaced steps. Its light end is exactly the
colour the cards were before, so a gender with a single camarata — nothing to
rank — looks unchanged.

Shade encodes order, not identity: with ten camaratas in one gender, neighbours
are nearly indistinguishable. The camaratas panel is the legend that makes the
ramp readable, which is most of why it exists.
"""

from __future__ import annotations

from dataclasses import dataclass

from .camaratas import Camarata

# Lightest (youngest camarata) to strongest (oldest), as (background, border).
# Tailwind pink-100/300 → pink-400/700 and blue-100/300 → blue-400/700.
#
# The strong end stops at the 400 weight rather than running on to a 600: past
# roughly there, a background is too dark for #1f2937 and still too light for
# white, so *neither* foreground clears 4.5:1 and the card's own text is the
# thing that suffers. The span lost at the dark end is bought back at the light
# end, which is free — contrast only improves as the card gets paler.
RAMPS = {
    "female": (("#fce7f3", "#f9a8d4"), ("#f472b6", "#be185d")),
    "male": (("#dbeafe", "#93c5fd"), ("#60a5fa", "#1d4ed8")),
}
NEUTRAL = ("#e5e7eb", "#9ca3af")  # a gender we don't have a ramp for
MIXED_BORDER = "#dc2626"

DARK_TEXT = "#1f2937"
LIGHT_TEXT = "#f9fafb"


@dataclass(frozen=True)
class Shade:
    background: str
    border: str
    text: str
    # A camarata holding both genders. Its cards keep their own gender's hue —
    # that is still true information — and take a dashed red edge, so the thing
    # that looks wrong is the thing that is wrong.
    dashed: bool = False


def _rgb(colour: str) -> tuple[int, int, int]:
    value = colour.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _mix(start: str, end: str, position: float) -> str:
    a, b = _rgb(start), _rgb(end)
    return "#" + "".join(f"{round(a[i] + (b[i] - a[i]) * position):02x}" for i in range(3))


def _luminance(colour: str) -> float:
    """WCAG relative luminance."""
    channels = []
    for raw in _rgb(colour):
        value = raw / 255
        channels.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    red, green, blue = channels
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    a, b = _luminance(one), _luminance(other)
    high, low = max(a, b), min(a, b)
    return (high + 0.05) / (low + 0.05)


def _text_on(background: str) -> str:
    """Whichever of the two foregrounds is actually readable on this card.

    A luminance threshold picks badly around the middle of the ramp, where
    neither foreground is obviously right; comparing the two contrast ratios
    never does.
    """
    if contrast(background, DARK_TEXT) >= contrast(background, LIGHT_TEXT):
        return DARK_TEXT
    return LIGHT_TEXT


def shade(gender: str, rank: int | None, rank_count: int) -> Shade:
    """The colour for a camarata at `rank` of `rank_count` within `gender`."""
    ramp = RAMPS.get(gender)
    if ramp is None or rank is None:
        background, border = NEUTRAL
    else:
        (light_bg, light_border), (strong_bg, strong_border) = ramp
        # One camarata is not an order, so it sits on the light endpoint —
        # the colour the cards had before any of this existed.
        position = rank / (rank_count - 1) if rank_count > 1 else 0.0
        background = _mix(light_bg, strong_bg, position)
        border = _mix(light_border, strong_border, position)

    return Shade(background=background, border=border, text=_text_on(background))


def base_shade(gender: str) -> Shade:
    """The unranked colour, for someone whose camarata isn't in the order:
    nobody typed one, or the camarata holds both genders."""
    return shade(gender, 0, 1)


def mixed_shade(gender: str) -> Shade:
    return Shade(**{**base_shade(gender).__dict__, "border": MIXED_BORDER, "dashed": True})


def shade_map(camaratas: list[Camarata]) -> dict[str, Shade]:
    """Camarata name → the colour its cards are painted with.

    A mixed camarata has no single gender, so its entry only carries the dashed
    flag; the caller resolves the hue from the participant standing in front of
    it.
    """
    return {
        c.name: (
            Shade(background="", border=MIXED_BORDER, text="", dashed=True)
            if c.is_mixed
            else shade(c.gender, c.rank, c.rank_count)
        )
        for c in camaratas
    }


def resolve(shades: dict[str, Shade], room: str, gender: str) -> Shade:
    """The shade to paint one participant's card with."""
    found = shades.get(room)
    if found is None:
        return base_shade(gender)
    if found.dashed:
        return mixed_shade(gender)
    return found
