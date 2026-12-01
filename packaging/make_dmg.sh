#!/bin/sh
# Build dist/Gagoo.app and dist/Gagoo.dmg from this repo.
# Ad-hoc signature so this Mac can launch it. Notarization needs a
# Developer ID Application certificate, which this Mac does not have.
set -eu
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
PY=".venv/bin/python3"
"$PY" -m pip install 'pyinstaller>=6.0'
"$PY" -m PyInstaller --noconfirm --windowed --name Gagoo \
  --osx-bundle-identifier com.gagoo.desktop \
  --distpath "$ROOT/dist" --workpath "$ROOT/build" --specpath "$ROOT/packaging" \
  --collect-all PySide6 \
  --add-data "$ROOT/VERSION:." \
  --add-data "$ROOT/CHANGELOG.md:." \
  --add-data "$ROOT/rules:rules" \
  --add-data "$ROOT/skills:skills" \
  --add-data "$ROOT/teams:teams" \
  --add-data "$ROOT/web:web" \
  "$ROOT/gagoo.py"
# Qt ships helper apps the window never opens. Their symlinks make codesign loop.
find dist/Gagoo.app -type d \( \
  -name 'Assistant.app' -o -name 'Assistant__dot__app' \
  -o -name 'Designer.app' -o -name 'Designer__dot__app' \
  -o -name 'Linguist.app' -o -name 'Linguist__dot__app' \
\) -prune -exec rm -rf {} +
codesign --force --deep --sign - dist/Gagoo.app
rm -rf dist/dmg
mkdir -p dist/dmg
cp -R dist/Gagoo.app dist/dmg/
ln -s /Applications dist/dmg/Applications
hdiutil create -volname Gagoo -srcfolder dist/dmg -ov dist/Gagoo.dmg
echo "Wrote $(pwd)/dist/Gagoo.app"
echo "Wrote $(pwd)/dist/Gagoo.dmg"
