#!/bin/sh
# Pack everything into one file in dist/, which runs without Python.
set -e
cd "$(dirname "$0")"
name=mk75
[ "$(uname)" = Darwin ] && name="mk75-mac-$(uname -m)"
# Ctrl+C reaches every process in the terminal, so passing it on again would interrupt the cleanup.
uvx --managed-python --python 3.13 --from pyinstaller==6.22.3 pyinstaller --onefile --clean --noconfirm \
  --name "$name" --paths . --add-data "$PWD/mk75/page.html:mk75" --add-data "$PWD/udev:udev" --specpath build \
  --bootloader-ignore-signals mk75/__main__.py
cd dist
if command -v sha256sum >/dev/null; then sha256sum "$name"; else shasum -a 256 "$name"; fi > "$name.sha256"
