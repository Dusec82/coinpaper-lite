#!/bin/sh
# Restore the wallpaper and remove Coinpaper Lite and its timer.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 -B "$here/install.py" --uninstall "$@"
