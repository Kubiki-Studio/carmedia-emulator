#!/bin/bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
package="$root/apps/CarMediaEmulator"
output="$root/dist"
app="$output/CarMedia Emulator.app"

flags=(--package-path "$package" --configuration release -Xcc "-ffile-prefix-map=$package/.build/checkouts=/CarMediaEmulator/deps")
swift build "${flags[@]}" --product CarMediaEmulator
bin=$(swift build "${flags[@]}" --show-bin-path)

mkdir -p "$output"
stage=$(mktemp -d "$output/.app.XXXXXX")
trap 'rm -rf "$stage"' EXIT
bundle="$stage/CarMedia Emulator.app"
runtime="$bundle/Contents/Resources/runtime"
resources="$bundle/Contents/Resources"
mkdir -p "$bundle/Contents/MacOS" "$runtime/tools" "$runtime/avd"
install -m 755 "$bin/CarMediaEmulator" "$bundle/Contents/MacOS/CarMediaEmulator"
cp "$package/Info.plist" "$bundle/Contents/Info.plist"
cp "$root/tools/"{screen.sh,system-image.sh,encryptionkey.sh,resmon.sh,preset-driving.tsv,LixiangCockpit.swift,LixiangCockpit-Info.plist} "$runtime/tools/"
cp "$root/tools/encryptionkey.img.gz" "$runtime/tools/"
cp -R "$package/Runtime/avd/lixiang-a11.avd" "$runtime/avd/"

# Brand icon: render the SVG, round the corners like macOS, pack an .icns.
icon_work=$(mktemp -d)
trap 'rm -rf "$stage" "$icon_work"' EXIT
mkdir -p "$icon_work/AppIcon.iconset"
qlmanage -t -s 1024 -o "$icon_work" "$package/Assets/carmedia-icon.svg" >/dev/null 2>&1
icon_source="$icon_work/carmedia-icon.svg.png"
xcrun swift "$root/scripts/mask-app-icon.swift" "$icon_source" "$icon_source"
for spec in "16 icon_16x16.png" "32 icon_16x16@2x.png" \
            "32 icon_32x32.png" "64 icon_32x32@2x.png" \
            "128 icon_128x128.png" "256 icon_128x128@2x.png" \
            "256 icon_256x256.png" "512 icon_256x256@2x.png" \
            "512 icon_512x512.png" "1024 icon_512x512@2x.png"; do
    size="${spec%% *}"
    name="${spec#* }"
    sips -z "$size" "$size" "$icon_source" --out "$icon_work/AppIcon.iconset/$name" >/dev/null
done
iconutil -c icns "$icon_work/AppIcon.iconset" -o "$resources/AppIcon.icns"
codesign --force --deep --sign - "$bundle"
codesign --verify --deep --strict "$bundle"
if [[ -e "$app" ]]; then
    backup=$(mktemp -d "$output/.previous.XXXXXX")
    mv "$app" "$backup/"
    if ! mv "$bundle" "$app"; then
        mv "$backup/CarMedia Emulator.app" "$app"
        rmdir "$backup"
        exit 1
    fi
    rm -rf "$backup"
else
    mv "$bundle" "$app"
fi
printf 'Готово: %s\n' "$app"
