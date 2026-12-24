#!/bin/sh
# Pack everything into dist/mk75, which runs without Python.
set -e
cd "$(dirname "$0")"
# Ctrl+C reaches every process in the terminal, so passing it on again would interrupt the cleanup.
uvx --managed-python --python 3.13 --from pyinstaller==6.22.3 pyinstaller --onefile --clean --noconfirm \
  --name mk75 --paths . --add-data "$PWD/mk75/page.html:mk75" --add-data "$PWD/udev:udev" --specpath build \
  --bootloader-ignore-signals mk75/__main__.py
(cd dist && sha256sum mk75 > mk75.sha256)
