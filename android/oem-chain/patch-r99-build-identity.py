#!/usr/bin/env python3
"""Круг 99: полная build identity оригинальной HU_SS2MAXF для голосового сервиса.

В r93 был перенесён только fingerprint. Аварийное сообщение ChjVoiceService после
этого стало точной конкатенацией Build.FINGERPRINT, Build.TIME и Build.TYPE; два
последних значения всё ещё принадлежали эмулятору. Здесь воспроизводятся все три
значения из getprop настоящей машины, не меняя userdebug-вариант самой сборки.

Применение: python3 patch-r99-build-identity.py /build/aosp
"""

import sys
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
BUILDINFO = ROOT / "build/make/tools/buildinfo.sh"
MARK = "carmedia (круг 99)"

DATE_OLD = ('echo "ro.build.date=`$DATE`"\n'
            'echo "ro.build.date.utc=`$DATE +%s`"\n'
            'echo "ro.build.type=$TARGET_BUILD_TYPE"\n')
DATE_NEW = '''# carmedia (круг 99): полная build identity из getprop HU_SS2MAXF. ChjVoiceService
# валидирует fingerprint/date/type вместе; вариант сборки остаётся userdebug, меняются только props.
echo "ro.build.date=Mon May 11 23:16:27 CST 2026"
echo "ro.build.date.utc=1778512587"
echo "ro.build.type=user"
'''


def fail(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def main():
    if not BUILDINFO.is_file():
        fail("не найден " + str(BUILDINFO))
    source = BUILDINFO.read_text(encoding="utf-8")
    if MARK in source:
        print("buildinfo.sh: правка уже стоит, пропускаю")
        return
    if source.count(DATE_OLD) != 1:
        fail(f"buildinfo.sh: блок date/type найден {source.count(DATE_OLD)} раз, ожидался один")
    BUILDINFO.write_text(source.replace(DATE_OLD, DATE_NEW, 1), encoding="utf-8")
    print("buildinfo.sh: ro.build.date/date.utc/type совпадают с HU_SS2MAXF")
    print("Проверка: getprop ro.build.type -> user; crash-буфер без com.chehejia.car.voice >= 2 минут")


if __name__ == "__main__":
    main()
