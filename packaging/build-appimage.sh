#!/usr/bin/env bash
# Baut dist/Densha_Bridge.AppImage. Der Dateiname bleibt ueber alle Versionen gleich,
# damit ein Update den Startmenue-Eintrag nicht zerlegt.
set -euo pipefail
cd "$(dirname "$0")/.."
TOOL_VERSION=1.9.0

pyinstaller --noconfirm --distpath build/out --workpath build/work packaging/densha-bridge.spec
dir=build/AppDir
rm -rf "$dir"
mkdir -p "$dir/usr/share/icons/hicolor/256x256/apps" dist
cp -a build/out/densha-bridge "$dir/app"
cp packaging/densha-bridge.desktop packaging/densha-bridge.png "$dir/"
cp packaging/densha-bridge.png "$dir/.DirIcon"
cp packaging/densha-bridge.png "$dir/usr/share/icons/hicolor/256x256/apps/"
echo "X-AppImage-Version=$(cat VERSION)" >> "$dir/densha-bridge.desktop"
cat > "$dir/AppRun" <<'EOS'
#!/bin/sh
exec "$(dirname "$(readlink -f "$0")")/app/densha-bridge" "$@"
EOS
chmod +x "$dir/AppRun"
[ -f build/appimagetool ] || curl -fsSL -o build/appimagetool \
  "https://github.com/AppImage/appimagetool/releases/download/$TOOL_VERSION/appimagetool-x86_64.AppImage"
chmod +x build/appimagetool
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 build/appimagetool --no-appstream "$dir" dist/Densha_Bridge.AppImage
