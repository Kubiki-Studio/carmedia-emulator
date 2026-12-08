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
mkdir -p "$bundle/Contents/MacOS" "$runtime/tools" "$runtime/avd"
install -m 755 "$bin/CarMediaEmulator" "$bundle/Contents/MacOS/CarMediaEmulator"
cp "$package/Info.plist" "$bundle/Contents/Info.plist"
cp "$root/tools/"{screen.sh,system-image.sh,resmon.sh,preset-driving.tsv,LixiangCockpit.swift,LixiangCockpit-Info.plist} "$runtime/tools/"
cp -R "$package/Runtime/avd/lixiang-a11.avd" "$runtime/avd/"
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
