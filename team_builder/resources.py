"""Locating files that ship alongside the code.

The app draws everything else itself, so this exists for the handful of real
files in `team_builder/assets`. A frozen build unpacks its data next to the
package rather than into the source tree, hence the `_MEIPASS` branch — see the
packaging recipe in the README for the matching `--add-data`.
"""

from __future__ import annotations

import sys
from pathlib import Path


def asset_path(name: str) -> Path:
    """Absolute path to `assets/<name>`. The file may not exist: callers are
    expected to degrade gracefully rather than assume a packaged build kept it."""
    meipass = getattr(sys, "_MEIPASS", None)
    base = Path(meipass) / "team_builder" if meipass else Path(__file__).resolve().parent
    return base / "assets" / name
