#!/usr/bin/env python3
# carmedia (круг 98): часовой пояс эмулятора берём у хоста (у пользователя Москва).
#
# СИМПТОМ: часы в строке состояния и на карточке идут по GMT (12:19 при московских 15:19).
#   getprop: persist.sys.timezone = GMT, qemu.timezone = Europe/Moscow.
# ПОЧЕМУ: goldfish/init.ranchu.rc переносит пояс хоста строкой
#     setprop persist.sys.timezone ${vendor.qemu.timezone}
#   а наш эмулятор передаёт пояс в свойстве qemu.timezone (vendor.qemu.timezone пустое), поэтому
#   init.ranchu.rc ставит пустое значение, и остаётся GMT, записанный AlarmManager при первом старте.
#   Кроме того, persist.sys.timezone в sepolicy это exported_system_prop, а vendor_init в goldfish
#   может ставить только qemu_prop, так что правило в vendor-разделе не годится.
# ПРАВКА: свой rc в system_ext/etc/init (его команды исполняет init, ему можно ставить любые
#   свойства, а требования mainline_system.mk к путям system на system_ext не распространяются):
#     on property:qemu.timezone=*
#         setprop persist.sys.timezone ${qemu.timezone}
#   qemu-props выставляет qemu.timezone рано, до старта system_server, так что AlarmManager
#   сразу поднимается с поясом хоста. Работает и на уже созданном userdata: при каждой загрузке
#   persist.sys.timezone перезаписывается поясом хоста.
#
# Применение: python3 patch-r98-timezone.py /build/aosp

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
DEV = ROOT / "device/carmedia/lixiang"
MK = DEV / "carmedia_car_arm64.mk"
RC = DEV / "init/carmedia-timezone.rc"
MARK = "carmedia-timezone.rc"

RC_TEXT = """# carmedia (круг 98): часовой пояс эмулятора как у хоста. Эмулятор передаёт его в qemu.timezone,
# а goldfish/init.ranchu.rc читает vendor.qemu.timezone, которого у нас нет. См. patch-r98-timezone.py.
on property:qemu.timezone=*
    setprop persist.sys.timezone ${qemu.timezone}
"""

ANCHOR = "PRODUCT_ARTIFACT_PATH_REQUIREMENT_ALLOWED_LIST += root/init.zygote64.rc\n"
ADD = ANCHOR + (
    "# carmedia (круг 98): часовой пояс хоста (qemu.timezone -> persist.sys.timezone), см. init/carmedia-timezone.rc\n"
    "PRODUCT_COPY_FILES += device/carmedia/lixiang/init/carmedia-timezone.rc:$(TARGET_COPY_OUT_SYSTEM_EXT)/etc/init/carmedia-timezone.rc\n")


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not MK.is_file():
        fail("не найден " + str(MK))
    RC.parent.mkdir(parents=True, exist_ok=True)
    if not RC.is_file() or RC.read_text(encoding="utf-8") != RC_TEXT:
        RC.write_text(RC_TEXT, encoding="utf-8")
        print("init/carmedia-timezone.rc: записан")
    else:
        print("init/carmedia-timezone.rc: уже на месте")
    src = MK.read_text(encoding="utf-8")
    if MARK in src:
        print("carmedia_car_arm64.mk: PRODUCT_COPY_FILES уже стоит, пропускаю")
    else:
        if src.count(ANCHOR) != 1:
            fail("carmedia_car_arm64.mk: не нашёл строку init.zygote64.rc (совпадений %d)" % src.count(ANCHOR))
        MK.write_text(src.replace(ANCHOR, ADD, 1), encoding="utf-8")
        print("carmedia_car_arm64.mk: rc добавлен в system_ext/etc/init")
    print()
    print("Проверка после сборки (adb -s emulator-5554):")
    print("  shell getprop persist.sys.timezone   -> Europe/Moscow (как qemu.timezone)")
    print("  shell date                           -> MSK, время как на Mac")


if __name__ == "__main__":
    main()
