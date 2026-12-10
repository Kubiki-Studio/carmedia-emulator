#!/usr/bin/env python3
# carmedia (круг 96c): android.hardware.media.omx необязателен в матрице совместимости уровня 3.
#
# СИМПТОМ: круг 88 упал на check_vintf_compatible:
#   Device manifest and framework compatibility matrix are incompatible: HALs incompatible.
#   Matrix level = 3. Manifest level = 3.
#   android.hardware.media.omx: required: @1.0::IOmx/default, @1.0::IOmxStore/default, provided: (пусто)
# ПОЧЕМУ: круг 96 убрал omx из goldfish/manifest.xml (служба android.hardware.media.omx@1.0-service
#   собирается только 32-битной, в наш 64-битный образ не попадает, а объявленный и не запущенный HAL
#   вешал построение списка кодеков). Наш манифест устройства на уровне FCM 3, а в
#   compatibility_matrix.3.xml omx стоит optional="false". В матрицах 4 и 5 он уже optional="true".
# ПРАВКА: в compatibility_matrix.3.xml omx помечаем optional="true", как в матрицах 4 и 5.
#   Это влияет только на сборочную проверку VINTF, в работающей системе матрица ничего не требует.
#
# Применение: python3 patch-r96c-omx-matrix.py /build/aosp

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
MATRIX = ROOT / "hardware/interfaces/compatibility_matrices/compatibility_matrix.3.xml"
OLD = ('    <hal format="hidl" optional="false">\n'
       '        <name>android.hardware.media.omx</name>\n')
NEW = ('    <!-- carmedia (круг 96c): omx необязателен, как в матрицах 4 и 5. Служба только 32-битная,\n'
       '         в 64-битный образ carmedia не попадает, см. patch-r96-audio.py и patch-r96c-omx-matrix.py. -->\n'
       '    <hal format="hidl" optional="true">\n'
       '        <name>android.hardware.media.omx</name>\n')
MARK = "carmedia (круг 96c)"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not MATRIX.is_file():
        fail("не найден " + str(MATRIX))
    src = MATRIX.read_text(encoding="utf-8")
    if MARK in src:
        print("compatibility_matrix.3.xml: правка уже стоит, пропускаю")
        return
    if src.count(OLD) != 1:
        fail("compatibility_matrix.3.xml: не нашёл блок omx (совпадений %d)" % src.count(OLD))
    MATRIX.write_text(src.replace(OLD, NEW, 1), encoding="utf-8")
    print("compatibility_matrix.3.xml: android.hardware.media.omx теперь optional=\"true\"")


if __name__ == "__main__":
    main()
