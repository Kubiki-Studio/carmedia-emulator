#!/bin/bash
# Правки дерева AOSP 11 (android-11.0.0_r48) для сборки arm64 без 32-битной архитектуры
# (плата device/carmedia/emulator64_arm64). Apple Silicon не исполняет AArch32, поэтому образ
# для эмулятора на M-чипах должен быть только 64-битным. Запуск повторно безопасен.
#
#   ROOT=/build/aosp ./patch-64bitonly.sh
set -eo pipefail
ROOT="${ROOT:-/build/aosp}"; cd "$ROOT"

# 1. Список continuous_native_tests ссылается на 32-битный тест, без него упаковка тестов
#    падает «Unknown installed file for module 'resolv_gold_test'».
sed -i '/^\s*resolv_gold_test \\\?$/d' platform_testing/build/tasks/tests/native_test_list.mk

# 2. Костыль для OnePlus7 делает символическую ссылку в system/lib (32 бита) и вешает её на цель
#    droid безусловно; без 32-битного libbluetooth.so ninja останавливается.
f=device/google/vrservices/xr/packages/BluetoothQtiSymlink/Android.mk
if ! grep -q "carmedia" "$f"; then
  { echo '# carmedia: только при наличии 32-битной архитектуры'; echo 'ifneq ($(TARGET_2ND_ARCH),)'; cat "$f"; echo 'endif'; } > "$f.new" && mv "$f.new" "$f"
fi

# 3. Службы, которые AOSP 11 собирает только 32-битными «чтобы бинарь всегда лежал по одному пути»
#    (mediaserver, cameraserver, drmserver, аудио-HAL, камера 2.4, cas, omx): без них нет звука и медиа.
#    "first" = единственная (64-битная) архитектура платы.
for f in frameworks/av/media/mediaserver/Android.bp frameworks/av/camera/cameraserver/Android.bp \
         frameworks/av/drm/drmserver/Android.bp hardware/interfaces/audio/common/all-versions/default/service/Android.bp \
         hardware/interfaces/camera/provider/2.4/default/Android.bp hardware/interfaces/cas/1.2/default/Android.bp \
         $(grep -rl --include=Android.bp 'name: "android.hardware.media.omx@1.0-service"' frameworks/av hardware/interfaces | head -1); do
  sed -i 's/compile_multilib: "32",/compile_multilib: "first", \/\/ carmedia: было "32"/' "$f"
done
#    drm@1.0-service описан в Android.mk
sed -i 's/^LOCAL_32_BIT_ONLY := true$/# carmedia: LOCAL_32_BIT_ONLY := true/' hardware/interfaces/drm/1.0/default/Android.mk

echo "patch-64bitonly: готово"
