#!/usr/bin/env bash
# Installs a desktop entry for the current checkout, so the app has a name and an
# icon in the applications list and in the taskbar/dock.
#
# A Linux shell does not take the taskbar icon from the running window — GNOME
# reads the window's app id (Wayland) or WM_CLASS (X11), finds the .desktop file
# that claims it, and draws that file's Icon=. Without this file the window is
# unrecognised and gets the generic placeholder, however good the icon Qt loaded.
#
# The entry points at this directory, so it keeps working as the code changes and
# breaks if the checkout is moved — re-run it then. Uninstall by deleting the file
# it prints.
set -euo pipefail
cd "$(dirname "$0")"

root="$PWD"
# Same basename as main.DESKTOP_FILE_NAME: that is the link between window and entry.
id="apcc-gerador-equipas"
target="${XDG_DATA_HOME:-$HOME/.local/share}/applications/$id.desktop"

mkdir -p "$(dirname "$target")"
cat > "$target" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=APCC Gerador de Equipas
Comment=Gerador de equipas para campos APCC
Exec=$root/run.sh
Icon=$root/team_builder/assets/icon.png
Terminal=false
Categories=Education;
# X11 has no app id: Qt builds WM_CLASS from the application name, which is what
# the shell matches against here.
StartupWMClass=APCC Gerador de Equipas
EOF
chmod +x "$target"

if command -v desktop-file-validate > /dev/null; then
    desktop-file-validate "$target"
fi
if command -v update-desktop-database > /dev/null; then
    update-desktop-database "$(dirname "$target")" 2> /dev/null || true
fi

echo "Instalado: $target"
