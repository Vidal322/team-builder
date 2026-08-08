"""The overlay the easter egg shows.

It covers the whole screen, not just the app window — the joke is that Henrique
turns up everywhere, so being clipped to the window would undersell it. Despite
that it interrupts nothing: it never takes focus, it is transparent to the
mouse, and it fades itself out after a couple of seconds.

Being a top-level window costs two things. It is a `Tool`, so it stays off the
taskbar and out of the window list. And the fade animates `windowOpacity`
rather than a `QGraphicsOpacityEffect`, because Qt does not apply graphics
effects to top-level widgets.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication, QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..resources import asset_path

# JPEG, not PNG: it is a photograph, and at the size a full screen needs it a
# PNG is seven times the bytes for no visible difference.
IMAGE_NAME = "henrique.jpg"
FADE_MS = 220
HOLD_MS = 1500
MARGIN = 48

# Everything is sized off the screen rather than fixed in pixels, so the thing
# lands the same way on a laptop panel and on a 4K monitor.
PORTRAIT_HEIGHT = 0.52  # of the screen height
PORTRAIT_WIDTH = 0.55  # of the screen width, whichever bound bites first
HEADING_HEIGHT = 0.13
VERDICT_HEIGHT = 0.045

# Fonts sized purely off the height overflow a wide-but-short screen: the
# verdict is a long line, and a label that cannot fit its text drags the whole
# window wider than the screen it is supposed to cover.
HEADING_SPACING = 0.2  # of the font's pixel size
VERDICT_SPACING = 0.08

def _stylesheet(heading: tuple[int, int], verdict: tuple[int, int]) -> str:
    """Sizes go through the stylesheet, not `setFont`: `style.py` sets
    `QWidget { font-size: 13px }` app-wide, and a stylesheet rule beats a font
    set on the widget."""
    return f"""
QWidget#toast {{ background: rgba(17, 24, 39, 0.94); }}
QLabel {{ color: #f9fafb; background: transparent; }}
QLabel#toastHeading {{
    font-size: {heading[0]}px;
    font-weight: 800;
    letter-spacing: {heading[1]}px;
}}
QLabel#toastVerdict {{
    font-size: {verdict[0]}px;
    font-weight: 600;
    letter-spacing: {verdict[1]}px;
}}
"""


def _fit(label: QLabel, pixels: int, spacing: float, available: int) -> tuple[int, int]:
    """The font size and letter spacing to draw `label` at, shrunk if the text
    would not otherwise fit in `available` width."""
    font = QFont(label.font())
    font.setBold(True)

    def advance(size: int) -> int:
        font.setPixelSize(size)
        font.setLetterSpacing(
            QFont.SpacingType.AbsoluteSpacing, max(1.0, size * spacing)
        )
        return QFontMetrics(font).horizontalAdvance(label.text())

    pixels = max(8, pixels)
    width = advance(pixels)
    if width > available:
        # Advance is near enough linear in the pixel size; one correction and a
        # little slack land inside the bound.
        pixels = max(8, int(pixels * available / width) - 1)
    return pixels, max(1, int(pixels * spacing))


class HenriqueToast(QWidget):
    """Fills the screen with "PARA", a portrait, and a verdict, then fades out."""

    def __init__(self, parent: QWidget) -> None:
        # Parented for lifetime only: the flags make it its own window.
        super().__init__(parent)
        self.setObjectName("toast")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
        )
        # A plain QWidget draws no background from a stylesheet without this, so
        # the scrim would come out as white text over an empty window.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # Three separate promises that it stays out of the way: no mouse events,
        # no focus when it appears, and no input region at the window-system
        # level (the flag above) so clicks land on whatever is behind it.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        layout.setSpacing(28)
        layout.addStretch(1)

        self.heading = QLabel("PARA")
        self.heading.setObjectName("toastHeading")
        self.heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.heading)

        # A packaged build that dropped the asset should still show the words.
        self._portrait_source = QPixmap(str(asset_path(IMAGE_NAME)))
        self.portrait: QLabel | None = None
        if not self._portrait_source.isNull():
            self.portrait = QLabel()
            self.portrait.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(self.portrait)

        self.verdict = QLabel("O HENRIQUE NÃO APROVA O QUE ESTÁS A FAZER")
        self.verdict.setObjectName("toastVerdict")
        self.verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.verdict)

        layout.addStretch(1)

        self.setWindowOpacity(0.0)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.InOutQuad)

        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.timeout.connect(self._fade_out)

    def show_for(self, msec: int = HOLD_MS) -> None:
        """Fades in, waits, fades out. Firing again while visible just restarts
        the wait rather than stacking animations."""
        self._fill_screen()
        self.show()
        self.raise_()

        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(1.0)
        self._fade.start()

        self._hold.start(msec)

    def _fade_out(self) -> None:
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        # One-shot: the next show_for reconnects its own ending.
        self._fade.finished.connect(self._finish_hide)
        self._fade.start()

    def _finish_hide(self) -> None:
        self._fade.finished.disconnect(self._finish_hide)
        self.hide()

    def _fill_screen(self) -> None:
        """Resized every time: the app may have been dragged to another monitor
        since the last appearance, and the two can be different sizes."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        parent = self.parentWidget()
        if parent is not None and parent.screen() is not None:
            screen = parent.screen()
        if screen is None:  # pragma: no cover - no screen at all
            return

        geometry = screen.geometry()
        available = geometry.width() - 2 * MARGIN
        self.setStyleSheet(
            _stylesheet(
                _fit(
                    self.heading,
                    int(geometry.height() * HEADING_HEIGHT),
                    HEADING_SPACING,
                    available,
                ),
                _fit(
                    self.verdict,
                    int(geometry.height() * VERDICT_HEIGHT),
                    VERDICT_SPACING,
                    available,
                ),
            )
        )
        if self.portrait is not None:
            self.portrait.setPixmap(
                self._portrait_source.scaled(
                    int(geometry.width() * PORTRAIT_WIDTH),
                    int(geometry.height() * PORTRAIT_HEIGHT),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        self.setGeometry(geometry)
