#!/bin/bash
# Builds "Mac Remote.app": a click-to-start / click-to-stop app with the server inside.
# Usage: ./build_app.sh [destination folder]   (default: ~/Desktop)
set -euo pipefail

cd "$(dirname "$0")"
DEST="${1:-$HOME/Desktop}"
APP="$DEST/Mac Remote.app"
BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT

if [ -e "$APP" ]; then
  echo "\"$APP\" already exists. Remove it first, or pass another folder." >&2
  exit 1
fi

echo "Drawing icon..."
mkdir -p "$BUILD/icon.iconset"
/usr/bin/python3 make_icon.py "$BUILD/icon1024.png" 1024
for s in 16 32 128 256 512; do
  sips -z $s $s "$BUILD/icon1024.png" --out "$BUILD/icon.iconset/icon_${s}x${s}.png" >/dev/null
  d=$((s * 2))
  sips -z $d $d "$BUILD/icon1024.png" --out "$BUILD/icon.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$BUILD/icon.iconset" -o "$BUILD/applet.icns"

echo "Building app..."
osacompile -o "$APP" MacRemote.applescript
cp remote.py index.html "$APP/Contents/Resources/"
cp "$BUILD/applet.icns" "$APP/Contents/Resources/applet.icns"
rm -f "$APP/Contents/Resources/Assets.car"
PLIST="$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Delete :CFBundleIconName" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier local.macremote.toggle" "$PLIST" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string local.macremote.toggle" "$PLIST"
codesign --force --deep -s - "$APP"

echo "Done: $APP"
echo "Click it to start the remote; click it again to stop."
