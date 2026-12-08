#!/bin/bash
# Устанавливает пользовательский архив системного образа в layout Android SDK,
# который ожидает лаунчер и AVD lixiang-a11. Сам архив в репозиторий не входит:
# см. README, раздел «Запуск с образом».
#
# Использование: scripts/install-image.sh путь/до/образа.zip
# Ожидается архив вида arm64-v8a/system.img (+ vendor.img, ramdisk.img и т.д.).
set -euo pipefail

[ $# -eq 1 ] || { echo "Использование: $0 путь/до/образа.zip"; exit 2; }
ARCHIVE=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
[ -f "$ARCHIVE" ] || { echo "Нет архива: $ARCHIVE"; exit 1; }

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
SDK="${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}"
ADB="$SDK/platform-tools/adb"
IMAGE_PARENT="$SDK/system-images/android-30/android-automotive-lixiang"

unzip -t "$ARCHIVE" >/dev/null
unzip -Z1 "$ARCHIVE" 'arm64-v8a/system.img' >/dev/null 2>&1 || {
  echo "Архив не похож на образ: нет arm64-v8a/system.img"; exit 1;
}

if [ -x "$ADB" ] && "$ADB" -s emulator-5554 get-state >/dev/null 2>&1; then
  "$ADB" -s emulator-5554 emu kill || true
  for _ in $(seq 1 30); do
    "$ADB" -s emulator-5554 get-state >/dev/null 2>&1 || break
    sleep 1
  done
fi

mkdir -p "$IMAGE_PARENT"
unzip -o "$ARCHIVE" -d "$IMAGE_PARENT"

# shellcheck source=../tools/encryptionkey.sh
source "$ROOT/tools/encryptionkey.sh"
install_encryptionkey "$IMAGE_PARENT/arm64-v8a/encryptionkey.img"
echo "Образ установлен: $IMAGE_PARENT/arm64-v8a"
echo "Запуск: откройте CarMedia Emulator.app либо tools/screen.sh start"
