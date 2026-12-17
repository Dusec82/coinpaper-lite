#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
qsb=${QSB:-$(command -v qsb || command -v pyside6-qsb || echo /usr/lib/qt6/bin/qsb)}
for shader in aurora.frag curtains.frag; do
    "$qsb" --qt6 -o "$shader.qsb" "$shader"
done
