"""Entry point for the desktop app."""

from __future__ import annotations

import argparse
import sys

from PySide6.QtCore import QLibraryInfo, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .database import Database, default_database_path
from .resources import asset_path
from .style import apply_theme
from .widgets.main_window import MainWindow

ICON_NAME = "icon.png"

# Must match the basename of the installed desktop entry (see install-desktop.sh):
# it is what a Wayland compositor reads as the window's app id, and how the shell
# finds the entry — and therefore the icon — for the running window.
DESKTOP_FILE_NAME = "apcc-gerador-equipas"

# European Portuguese first, Brazilian as a fallback: without one of these, Qt's
# own dialog buttons ("Save", "Cancel", …) stay in English inside a Portuguese UI.
TRANSLATIONS = ("qtbase_pt_PT", "qt_pt_PT", "qtbase_pt_BR", "qt_pt_BR")


def install_translations(app: QApplication) -> str | None:
    """Loads Qt's own Portuguese strings. Returns the catalogue used, or None
    when none is available (the app still works, with English dialog buttons)."""
    directory = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    for name in TRANSLATIONS:
        translator = QTranslator(app)
        if translator.load(name, directory):
            app.installTranslator(translator)
            return name
    return None


def install_icon(app: QApplication) -> None:
    """Sets the window icon. Set on the application rather than on each window so
    dialogs inherit it too; a missing file leaves Qt's default in place instead of
    blanking the icon.

    This is not what a Linux taskbar shows. GNOME (and every other shell that
    follows the desktop-entry spec) identifies a window by its app id / WM_CLASS,
    looks the matching `.desktop` file up and draws *its* `Icon=` — so the taskbar
    icon comes from `install-desktop.sh`, not from here. Windows and macOS do use
    this one, as do the WMs that read `_NET_WM_ICON`."""
    icon = QIcon(str(asset_path(ICON_NAME)))
    if not icon.isNull():
        app.setWindowIcon(icon)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="APCC Gerador de Equipas")
    parser.add_argument(
        "--database",
        metavar="PATH",
        help="database file to use (default: the per-user application data folder)",
    )
    arguments, qt_arguments = parser.parse_known_args(argv if argv is not None else sys.argv[1:])

    app = QApplication([sys.argv[0], *qt_arguments])
    app.setApplicationName("APCC Gerador de Equipas")
    app.setDesktopFileName(DESKTOP_FILE_NAME)
    install_icon(app)
    install_translations(app)
    apply_theme(app)

    # Resolved after QApplication exists: the default path depends on the app name.
    database = Database(arguments.database or default_database_path())
    try:
        window = MainWindow(database)
        window.show()
        return app.exec()
    finally:
        database.close()


if __name__ == "__main__":
    sys.exit(main())
