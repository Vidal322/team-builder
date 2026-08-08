"""Launcher for packaged builds.

PyInstaller runs its entry script as a top-level module, which breaks the
relative imports inside team_builder/main.py. Pointing the build at this file
instead keeps the package importable as a package.
"""

import sys

from team_builder.main import main

if __name__ == "__main__":
    sys.exit(main())
