#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Применяет цепочку превращения AOSP android-11.0.0_r48 в OEM-продукт
# carmedia (r112) поверх уже подготовленного checkout.
#
# Использование:
#   ./apply-oem-chain.sh /путь/к/aosp-checkout
#
# Требования: python3 в PATH; работающее дерево после
# scripts/build-android-image.sh sync; дополнительные входы
# (payload kit, frameworks-base tgz, оригинальный PackageInstaller.apk)
# уже распакованы в ожидаемые места. Патчи неидемпотентны: запускайте
# один раз на чистое дерево каждого проекта AOSP.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${1:?Укажите корень AOSP-checkout, например \$HOME/src/aosp-oem}"
export AOSP_ROOT="$ROOT"

run_python() { python3 "$HERE/$1" "$ROOT"; }

run_python patch-framework.py
run_python patch-carservice-lixiang.py
run_python patch-carlib-lixiang.py
run_python patch-gralloc-rgb888.py
run_python patch-surfacetexture.py
bash "$HERE/patch-64bitonly.sh" "$ROOT"

# Круги r44…r113 в возрастающем порядке; внутри одного номера -
# алфавитный порядок (r99: ai-area, build-identity, webview).
for stage in $( find "$HERE" -maxdepth 1 -name "*.py" -exec basename {} \; | sed -nE 's/^patch-r([0-9]+)([a-z]?)(-[A-Za-z0-9_-]+)?\.py$/\1 \2 &/p' \
        | sort -k1,1n -k2,2 -k3,3 | awk '{print $3}'); do
    echo "== ${stage%.py}"
    run_python "$stage"
done

echo "Цепочка применена. Проверьте статус git в изменённых проектах AOSP и соберите:"
echo "  source build/envsetup.sh && lunch carmedia_car_arm64-userdebug && m -j\$(nproc)"
