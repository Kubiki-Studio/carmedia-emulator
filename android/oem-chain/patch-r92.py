#!/usr/bin/env python3
# Круг 92. Режим раскладки водительского экрана Lixiang, часть 5 из 5: состояние AI-области.
#
# Симптом. Панель приложений лаунчера (com.android.launcher3) на машине начинается с x=974, правее
# карточки, а у нас с x=20 и лежит под карточкой.
#
# Откуда. com.lixiang.window.ui.panel.FloatingUIService$2 (лаунчер, apktool) считает левую границу
# панели так: isAiAreaHide ? 0x14 (20) : (getLiUiDriverLayoutMode() == 1 ? 0x3ce (974) : 0x14).
# isAiAreaHide лаунчер берёт из onAiAreaStateChanged и WindowManager.isAiAreaHidden(displayId)
# (FloatingUIService, три вызова). Заглушка ранних кругов в WindowManager.java отвечает
# isAiAreaHidden = true для любого экрана и сразу после регистрации шлёт
# onAiAreaStateChanged(displayId, true, false). Поэтому граница 20 при любом режиме.
#
# Как на машине (apktool её services.jar, WindowManagerService.isAiAreaHidden(I)Z): нет экрана или
# экран не водительский (isDriverDisplay) -> true; иначе mAiAreaIsHidden.get(displayId), пустой
# SparseBooleanArray, то есть false, пока кто-то не вызовет setAiAreaState. Среди разобранных
# приложений (сайдбар, лаунчер, Настройки, NavigationBar, ChjEid) setAiAreaState никто не зовёт.
#
# Что делаем. В заглушке WindowManager.java: isAiAreaHidden(displayId) = displayId != DEFAULT_DISPLAY,
# и начальный onAiAreaStateChanged по тому же правилу. После круга 89 начальное состояние шлёт
# WindowManagerImpl, он берёт его из isAiAreaHidden, так что меняется в одном месте для обоих путей.
# isAiAreaVisible оставляем как в круге 53 (false).
#
# Риск, поэтому отдельным кругом, чтобы откатить одним файлом: ChjEid
# (ParkSvmAdaptiveDisplayAreaBehavior$liUiLayoutListener$1) на экране 0 ставит
# GlobalStore.isAiAreaVisible = !isAiAreaHidden, то есть станет true. На машине так и есть, но у нас
# это новое состояние для экрана парковочной камеры. После сборки проверить ChjEid (см. ниже).
#
# Порядок: 88 -> 89 -> 90 -> 91 -> 92. Круг 92 собирается и без остальных, но смысл имеет с ними
# (граница 974 только при режиме 1 из WMS).

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
WM = ROOT / "frameworks/base/core/java/android/view/WindowManager.java"
MARK = "круг 92"

HIDDEN_OLD = "    /** @hide */ default boolean isAiAreaHidden(int displayId) { return true; }\n"
HIDDEN_NEW = """    // carmedia (круг 92): как WindowManagerService.isAiAreaHidden машины: AI-область (левая карточка)
    // скрыта только на экранах без неё, на водительском по умолчанию нет. От этого лаунчер ставит левую
    // границу панели приложений: 974 при режиме раскладки 1, иначе 20 (FloatingUIService$2).
    /** @hide */ default boolean isAiAreaHidden(int displayId) {
        return displayId != android.view.Display.DEFAULT_DISPLAY;
    }
"""

INITIAL_OLD = "                listener.onAiAreaStateChanged(displayId, true, false);\n"
INITIAL_NEW = ("                listener.onAiAreaStateChanged(displayId, isAiAreaHidden(displayId), false);"
               " // carmedia (круг 92)\n")


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not WM.is_file():
        fail("не найден " + str(WM))
    src = WM.read_text(encoding="utf-8")
    if MARK in src:
        print("WindowManager.java: правка уже стоит, пропускаю")
        return
    for name, old in (("isAiAreaHidden", HIDDEN_OLD), ("начальный onAiAreaStateChanged", INITIAL_OLD)):
        if src.count(old) != 1:
            fail("WindowManager.java: не нашёл %s в ожидаемом виде (совпадений %d)" % (name, src.count(old)))
    src = src.replace(HIDDEN_OLD, HIDDEN_NEW, 1)
    src = src.replace(INITIAL_OLD, INITIAL_NEW, 1)
    WM.write_text(src, encoding="utf-8")
    print("WindowManager.java: AI-область на водительском экране не скрыта, как на машине")
    print()
    print("Проверка после сборки (adb -s emulator-5554):")
    print("  открыть панель приложений лаунчера: левый край и зона касаний с x=974 (было 20);")
    print("  shell dumpsys window windows | grep -A3 'RustFunAppPanel\\|RustAllAppTag'")
    print("  ChjEid: экран парковочной камеры (SVM) открывается и не падает,")
    print("  logcat -s ParkSvmAdaptiveDisplayA: 'onAiAreaStateChanged displayId=0, isAiAreaHidden=false'")
    print("  logcat -b crash -d: нет падений com.lixiang.eid / com.android.launcher3")
    print("Откат: вернуть две строки (return true; и onAiAreaStateChanged(displayId, true, false)).")


if __name__ == "__main__":
    main()
