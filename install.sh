#!/bin/sh
# One-command Coinpaper Lite installer for a prepared desktop session.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 -B "$here/install.py" --auto-config --enable --apply "$@"
