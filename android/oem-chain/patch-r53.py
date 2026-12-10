#!/usr/bin/env python3
# Круг 53.
#
# ChjEid (рендерер трёхмерной машины, добавлен в круге 51) падал в цикле сразу после старта:
#
#   FATAL EXCEPTION: main
#   Process: com.lixiang.eid
#   java.lang.NoSuchMethodError: No interface method isAiAreaVisible(I)Z in class
#       Landroid/view/WindowManager; or its super classes
#       (declaration of 'android.view.WindowManager' appears in /system/framework/framework.jar!classes3.dex)
#     at com.lixiang.eid.reborn.behavior.park.ParkSvmAdaptiveDisplayAreaBehavior.onStart(...:54)
#     at com.lixiang.eid.reborn.entity.GlobalEntity.onStart(GlobalEntity.kt:217)
#     at com.lixiang.eid.reborn.MainEngine.performEngineStart(MainEngine.kt:49)
#
# ActivityManager перезапускал процесс снова и снова ("Process com.lixiang.eid has died: vis BTOP"),
# поэтому карточка в левой панели вечно показывала "Loading...", а поле скорости и передачи "--".
#
# Это тот же класс поломки, что уже разбирался: Lixiang добавляет в AOSP свои методы прямо в
# framework.jar, и без них приложения головы падают. Символ есть в нашем списке недостающих:
#   aosp/missing_flat.txt:1116  Landroid/view/WindowManager;->isAiAreaVisible(I)Z
#   aosp/missing_flat.txt:1129  Landroid/view/WindowManagerImpl;->isAiAreaVisible(I)Z
#   плюс три записи для скрытого AIDL IWindowManager (строки 926, 943, 960)
#
# Реализация нужна только на интерфейсе: приложение зовёт метод как interface method, а в
# WindowManager.java у нас уже лежит целый блок таких заглушек (patch-framework.py, раздел
# "WindowManager: методы LiUi и поля LayoutParams"), и все они объявлены как default. Значит
# WindowManagerImpl и AIDL трогать не нужно, default-метода достаточно.
#
# Значение. Рядом уже есть isAiAreaHidden(displayId), который возвращает true, то есть "область
# ИИ-помощника скрыта". Чтобы не получить противоречия, isAiAreaVisible возвращает false.
#
# Скрипт правит и дерево сборки, и patch-framework.py, чтобы правка не потерялась при пересоздании
# дерева с нуля.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
WM = ROOT / "frameworks/base/core/java/android/view/WindowManager.java"

ANCHOR = "    /** @hide */ default boolean isAiAreaHidden(int displayId) { return true; }"
ADDED = (
    "    /** @hide */ default boolean isAiAreaVisible(int displayId) { return false; }"
    "  // carmedia (круг 53): без него ChjEid падает в цикле на ParkSvmAdaptiveDisplayAreaBehavior"
)


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not WM.is_file():
        fail("не найден " + str(WM))
    src = WM.read_text(encoding="utf-8")

    if "isAiAreaVisible" in src:
        print("WindowManager.java: метод уже есть, пропускаю")
        return

    if ANCHOR not in src:
        fail("WindowManager.java: не нашёл соседний метод isAiAreaHidden (изменился блок заглушек?)")

    WM.write_text(src.replace(ANCHOR, ANCHOR + "\n" + ADDED, 1), encoding="utf-8")
    print("WindowManager.java: добавлен default boolean isAiAreaVisible(int)")
    print()
    print("Проверка после сборки: com.lixiang.eid должен перестать падать,")
    print("в логе не должно быть NoSuchMethodError isAiAreaVisible,")
    print("а карточка слева должна уйти с надписи Loading...")


if __name__ == "__main__":
    main()
