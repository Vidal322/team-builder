"""Application-wide theme.

Colours are the Tailwind values the web version used, so the desktop app reads
as the same product.

The app pins the Fusion style and an explicit light palette. Without that, the
platform theme decides how popups, dialogs and menus are drawn — under a dark
desktop theme the combo box popups and message boxes come out dark (and, against
this light stylesheet, unreadable).
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

# Buttons carry a `kind` property naming their colour. Qt's stylesheet syntax has
# no "has this property" selector, so the shared rules list every kind.
#
# Three kinds, deliberately. A filled button is a claim on the reader's attention,
# so the app makes exactly three: `indigo` for the one action that matters on a
# given screen, `red` for the one that destroys something, `light` for the way
# out. Everything else carries no `kind` at all and falls through to the plain
# white QPushButton rule below.
BUTTON_KINDS = {
    "indigo": ("#4f46e5", "#4338ca"),
    "red": ("#dc2626", "#b91c1c"),
    "light": ("#9ca3af", "#6b7280"),
}


def _coloured_button_rules() -> str:
    selectors = ", ".join(f'QPushButton[kind="{kind}"]' for kind in BUTTON_KINDS)
    rules = [
        f"""
{selectors} {{
    color: #ffffff;
    border: none;
    border-radius: 4px;
    padding: 8px 16px;
    font-weight: 500;
}}"""
    ]
    for kind, (base, hover) in BUTTON_KINDS.items():
        rules.append(
            f'QPushButton[kind="{kind}"] {{ background: {base}; }}\n'
            f'QPushButton[kind="{kind}"]:hover {{ background: {hover}; }}\n'
            f'QPushButton[kind="{kind}"]:disabled {{ background: #d1d5db; color: #f9fafb; }}'
        )
    return "\n".join(rules)


STYLESHEET = f"""
QWidget#root {{ background: #f9fafb; }}
QWidget {{ color: #111827; font-size: 13px; }}

QLabel#toolbarLabel {{ font-weight: 600; }}

QComboBox, QLineEdit, QSpinBox {{
    background: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    border-radius: 4px;
    padding: 4px 8px;
}}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{ border-color: #4f46e5; }}
QComboBox::drop-down {{ border: none; width: 20px; }}

/* Left to Fusion on purpose: styling any QSpinBox sub-control hands the whole
   widget to the stylesheet engine, and the arrows then need image assets we
   don't have — the spinner ends up with no arrows at all. */

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{
    background: #d1d5db;
    border-radius: 5px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{ background: #9ca3af; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}

/* The popup is a separate top-level window and needs styling of its own. */
QComboBox QAbstractItemView {{
    background: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    border-radius: 4px;
    padding: 2px;
    outline: none;
    selection-background-color: #dbeafe;
    selection-color: #111827;
}}

/* Plain buttons (dialog boxes, message boxes) stay light; the app's own action
   buttons opt into a colour with the `kind` property. */
QPushButton {{
    background: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    border-radius: 4px;
    padding: 6px 14px;
}}
QPushButton:hover {{ background: #f3f4f6; }}
QPushButton:disabled {{ color: #9ca3af; border-color: #e5e7eb; }}
{_coloured_button_rules()}

/* Menu bar. Without an explicit rule this is drawn by Fusion, which under a dark
   desktop theme comes out dark against the rest of the pinned light theme. */
QMenuBar {{
    background: #ffffff;
    border-bottom: 1px solid #e5e7eb;
    padding: 2px 6px;
}}
QMenuBar::item {{ background: transparent; padding: 6px 10px; border-radius: 4px; }}
QMenuBar::item:selected {{ background: #f3f4f6; }}
QMenuBar::item:pressed {{ background: #e5e7eb; }}
QMenu::item:disabled {{ color: #9ca3af; }}

/* Segmented control: two checkable buttons reading as one control, so picking a
   generation mode doesn't cost a button of its own. */
QWidget#segmented {{
    background: #f3f4f6;
    border: 1px solid #d1d5db;
    border-radius: 4px;
}}
QPushButton[segment="true"] {{
    background: transparent;
    border: none;
    border-radius: 3px;
    padding: 5px 12px;
    color: #4b5563;
    font-weight: 500;
}}
QPushButton[segment="true"]:hover {{ color: #111827; }}
QPushButton[segment="true"]:checked {{ background: #ffffff; color: #111827; }}

/* Split button: reads as one plain QPushButton with a divided-off arrow. The
   ::menu-arrow is left to Fusion — overriding it needs an image asset. */
QToolButton[split="true"] {{
    background: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    border-radius: 4px;
    padding: 6px 24px 6px 14px;
}}
QToolButton[split="true"]:hover {{ background: #f3f4f6; }}
QToolButton[split="true"]::menu-button {{
    background: transparent;
    border-left: 1px solid #d1d5db;
    width: 18px;
}}
QToolButton[split="true"]::menu-button:hover {{ background: #e5e7eb; }}

/* Flat icon button — the board's sort chip and the unassigned panel's "+". Same
   recipe as #sidebarToggle, which predates both. */
QToolButton[flat="true"] {{
    background: transparent;
    border: none;
    border-radius: 4px;
    color: #4b5563;
    padding: 3px 8px;
    font-size: 14px;
}}
QToolButton[flat="true"]:hover {{ background: #e5e7eb; color: #111827; }}
QToolButton[flat="true"]:checked {{ color: #111827; font-weight: 600; }}

QFrame#addForm {{
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 4px;
}}
QFrame#addForm QLabel {{ font-size: 12px; font-weight: 500; color: #374151; }}

/* Camps sidebar: the list of camps and their saved teams. Rows are painted by
   CampDelegate, so only the frame, the toggle and the scrollbar are styled here. */
QWidget#campSidebar {{ background: #ffffff; border-right: 1px solid #e5e7eb; }}
QWidget#campSidebar QTreeWidget {{ background: transparent; border: none; outline: none; }}
QWidget#campSidebar QTreeWidget::item {{ border: none; }}
QToolButton#sidebarToggle {{
    background: transparent;
    border: none;
    border-radius: 4px;
    color: #6b7280;
    padding: 2px 6px;
    font-size: 15px;
}}
QToolButton#sidebarToggle:hover {{ background: #f3f4f6; color: #111827; }}

QMenu {{
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 4px;
    padding: 4px;
}}
QMenu::item {{ padding: 6px 20px 6px 12px; border-radius: 4px; color: #111827; }}
QMenu::item:selected {{ background: #dbeafe; }}
QMenu::separator {{ height: 1px; background: #e5e7eb; margin: 4px 6px; }}

QStatusBar {{ background: #ffffff; border-top: 1px solid #e5e7eb; color: #4b5563; }}
QStatusBar::item {{ border: none; }}

QDialog {{ background: #f9fafb; }}
QDialog QLabel, QMessageBox QLabel {{ color: #111827; }}
QDialog QListWidget {{
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 4px;
    padding: 4px;
}}
QDialog QListWidget::item {{ padding: 6px 8px; border-radius: 4px; }}
QDialog QListWidget::item:selected {{ background: #dbeafe; color: #111827; }}

/* Team card: border turns blue while a participant hovers over it. */
QFrame#teamCard {{
    background: #f3f4f6;
    border: 1px solid transparent;
    border-radius: 6px;
}}
QFrame#teamCard[hover="true"] {{ background: #dbeafe; border-color: #3b82f6; }}
QLabel#teamName {{ font-size: 15px; font-weight: 700; }}
QLabel#teamMeta {{ color: #4b5563; font-size: 12px; }}

/* Unassigned panel: border turns green while a participant hovers over it. */
QFrame#unassignedPanel {{
    background: #f3f4f6;
    border: 2px solid transparent;
    border-radius: 6px;
}}
QFrame#unassignedPanel[hover="true"] {{ background: #dcfce7; border-color: #22c55e; }}
QLabel#panelTitle {{ font-size: 15px; font-weight: 600; color: #1f2937; }}

/* Camaratas panel: a report on the roster, not a place to drop anything, so it
   has none of the unassigned panel's hover states. */
QFrame#camaratasPanel {{
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 6px;
}}
QLabel#camarataName {{ font-size: 13px; font-weight: 600; color: #1f2937; }}
QLabel#camarataMeta {{ font-size: 12px; color: #6b7280; }}
QLabel#camarataWarning {{ font-size: 12px; font-weight: 700; color: #dc2626; }}

/* In-place rename, on a camp row and on a team card. Red while the name is
   blank or already taken — the editor refuses to commit in that state rather
   than reverting without a word. */
QLineEdit#campNameEditor, QLineEdit#teamNameEditor {{
    background: #ffffff;
    border: 1px solid #4f46e5;
    border-radius: 4px;
    padding: 2px 6px;
    font-weight: 600;
}}
QLineEdit#campNameEditor[invalid="true"], QLineEdit#teamNameEditor[invalid="true"] {{
    border-color: #dc2626;
    background: #fef2f2;
}}
QLineEdit#teamNameEditor {{ font-size: 15px; font-weight: 700; }}

QListWidget {{ background: transparent; border: none; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QWidget#teamBoard {{ background: transparent; }}
QWidget#sidebar {{ background: #ffffff; }}
"""


def set_button_kind(button, kind: str) -> None:
    """Colours a button that already exists.

    Widgets created by Qt itself (QMessageBox, QDialogButtonBox) are polished
    the moment they are added, so a `kind` set afterwards is ignored until the
    style is re-applied.
    """
    button.setProperty("kind", kind)
    button.style().unpolish(button)
    button.style().polish(button)


def light_palette() -> QPalette:
    palette = QPalette()
    colours = {
        QPalette.ColorRole.Window: "#f9fafb",
        QPalette.ColorRole.WindowText: "#111827",
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#f3f4f6",
        QPalette.ColorRole.Text: "#111827",
        QPalette.ColorRole.Button: "#ffffff",
        QPalette.ColorRole.ButtonText: "#111827",
        QPalette.ColorRole.BrightText: "#dc2626",
        QPalette.ColorRole.Highlight: "#2563eb",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#ffffff",
        QPalette.ColorRole.ToolTipText: "#111827",
        QPalette.ColorRole.PlaceholderText: "#9ca3af",
        QPalette.ColorRole.Link: "#2563eb",
    }
    for role, value in colours.items():
        palette.setColor(role, QColor(value))

    disabled = QPalette.ColorGroup.Disabled
    for role in (
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.WindowText,
    ):
        palette.setColor(disabled, role, QColor("#9ca3af"))

    return palette


def apply_theme(app) -> None:
    """Style, palette and stylesheet — applied together so the app looks the same
    on every desktop, light or dark."""
    app.setStyle("Fusion")
    app.setPalette(light_palette())
    app.setStyleSheet(STYLESHEET)
