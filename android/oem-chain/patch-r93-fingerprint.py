#!/usr/bin/env python3
# carmedia (круг 93): ro.build.fingerprint как на машине.
#
# Голосовой сервис com.chehejia.car.voice (ChjVoiceService) падал по кругу раз в ~27 секунд:
#   Abort message: 'Must use __system_property_read_callback() to read ...'
# Его нативный код читает ro.build.fingerprint старым __system_property_get, а bionic
# разрешает так читать только значения до 91 символа. Наш fingerprint init собирал сам из
# ro.product.* и получалось 99 символов:
#   LI_AUTO/HU_SS2MAXF/emulator64_arm64:11/RD2A.211001.002/eng.root.20260906.081421:userdebug/test-keys
# На машине (getprop.txt HU_SS2MAXF) он короткий, 57 символов:
#   HU_SS2MAXF-user-SE-RK-LIA.RB27.rc1.0270-20260511-752-prod
# Ставим то же значение. init вычисляет fingerprint только если свойство не задано, а у ro.*
# побеждает первое значение, поэтому строка идёт в тот же блок до inherit-product, где уже
# стоит ro.build.product. Остальные *.build.fingerprint не трогаем: на машине они тоже длинные.
#
# Применение: python3 patch-r93-fingerprint.py /build/aosp

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"
MARK = "ro.build.fingerprint=HU_SS2MAXF-user-SE-RK-LIA.RB27.rc1.0270-20260511-752-prod"
OLD = "    ro.boot.position.type=F\n"
NEW = ("    ro.boot.position.type=F \\\n"
       "    " + MARK + "\n")
COMMENT_OLD = "# Значения взяты из getprop.txt машины (HU_SS2MAXF, L7). Свойство должно идти ДО inherit-product: первое побеждает.\n"
COMMENT_NEW = COMMENT_OLD + (
    "# carmedia (круг 93): ro.build.fingerprint как на машине. Вычисленный init'ом был 99 символов, и\n"
    "# ChjVoiceService падал в __system_property_get (лимит 91), раз в ~27 секунд.\n")


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not MK.is_file():
        fail("не найден " + str(MK))
    src = MK.read_text(encoding="utf-8")
    if MARK in src:
        print("carmedia_car_arm64.mk: fingerprint уже задан, пропускаю")
        return
    for name, old in (("ro.boot.position.type=F", OLD), ("комментарий блока свойств", COMMENT_OLD)):
        if src.count(old) != 1:
            fail("carmedia_car_arm64.mk: не нашёл %s в ожидаемом виде (совпадений %d)" % (name, src.count(old)))
    src = src.replace(OLD, NEW, 1).replace(COMMENT_OLD, COMMENT_NEW, 1)
    MK.write_text(src, encoding="utf-8")
    print("carmedia_car_arm64.mk: ro.build.fingerprint = значение с машины (57 символов)")
    print()
    print("Проверка после сборки (adb -s emulator-5554):")
    print("  shell getprop ro.build.fingerprint   -> HU_SS2MAXF-user-SE-RK-LIA.RB27.rc1.0270-20260511-752-prod")
    print("  logcat -b crash | grep car.voice     -> пусто, голосовой сервис больше не падает")


if __name__ == "__main__":
    main()
