#!/usr/bin/env python3
# Круг 83. Окно списка приложений обрезано по высоте: 2880x1360 вместо 2880x1620.
#
# Что видно. Лаунчер создаёт окно RustAllAppTag (тип TYPE_LAUNCHPAD) размером 2880x1620 и ставит
# ему systemUiVisibility |= 0x80. У нас WMS вписывает окно между строкой состояния (80) и нижней
# панелью (180), и поверхность получается 2880x1360. Движок лаунчера рассчитан на 2880x1620
# (set_designed_size в логе) и ужимает макет по высоте: 1360/1620 = 0.84, по бокам остаются
# незатемнённые полосы по ~230 точек, сетка иконок съезжает и строка вылезает под панель.
#
# Как на машине. Разобрано по framework.jar машины (apktool, android/view/ViewRootImpl.smali):
# в adjustLayoutParamsForCompatibility у Lixiang есть добавка в самом конце, перед setFitInsetsTypes:
#     if ((sysUiVis & 0x80) != 0) {          // у Lixiang это LAYOUT_HIDE_QUICK_BAR
#         types &= ~Type.systemBars();
#         inOutParams.systemUiVisibility |= 0x200000;
#     }
# То есть окно с этим битом не вписывается в системные панели и получает весь экран.
# Подтверждение с машины: в её logcat поверхность списка "width = 2880, height = 1620",
# а в её dumpsys window у RustAllAppTag sysui=LAYOUT_HIDE_QUICK_BAR.
#
# Что переносим. Только снятие systemBars из fitInsetsTypes. Бит 0x200000 НЕ ставим: у Lixiang он
# переназначен под их быструю панель, а в нашем AOSP это STATUS_BAR_DISABLE_HOME, и он выключил бы
# кнопку «домой». Бит 0x80 в systemUiVisibility в нашем AOSP ничем не занят.
# Тот же бит ставят панели климата и массажа из com.lixiang.car.navi, на машине они тоже во весь экран.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
VRI = ROOT / "frameworks/base/core/java/android/view/ViewRootImpl.java"

ANCHOR = """        inOutParams.setFitInsetsTypes(types);
        inOutParams.setFitInsetsIgnoringVisibility(ignoreVis);
"""

ADDED = """        // carmedia (круг 83): добавка Lixiang, перенесена по framework.jar машины.
        // Окно с битом 0x80 в systemUiVisibility (у Lixiang LAYOUT_HIDE_QUICK_BAR) не вписывается
        // в системные панели и получает весь экран. Так лаунчер получает для списка приложений
        // поверхность 2880x1620, под которую свёрстан его движок; без этого было 2880x1360 и макет
        // съезжал. Бит 0x200000, который машина ставит здесь же, не переносим: в AOSP это
        // STATUS_BAR_DISABLE_HOME.
        if ((sysUiVis & 0x80) != 0) {
            types &= ~Type.systemBars();
        }
"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not VRI.is_file():
        fail("не найден " + str(VRI))
    src = VRI.read_text(encoding="utf-8")
    if "круг 83" in src:
        print("ViewRootImpl.java: правка уже стоит, пропускаю")
        return
    if src.count(ANCHOR) != 1:
        fail("ViewRootImpl.java: не нашёл setFitInsetsTypes в adjustLayoutParamsForCompatibility")
    VRI.write_text(src.replace(ANCHOR, ADDED + ANCHOR, 1), encoding="utf-8")
    print("ViewRootImpl.java: окна с sysui 0x80 получают весь экран, как на машине")
    print()
    print("Проверка после сборки:")
    print("  logcat: GRTDecorView surfaceChanged ... width = 2880, height = 1620")
    print("  dumpsys window: RustAllAppTag с кадром [0,0][2880,1620]")
    print("  список приложений без полос по краям и без строки под панелью")


if __name__ == "__main__":
    main()
