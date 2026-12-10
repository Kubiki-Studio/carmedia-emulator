#!/usr/bin/env python3
# Круг 73. Довожу до конца семейство CarRatedFloatListeners и добавляю setTrustedOverlay.
#
# ЧАСТЬ 1. getFlag(), и заодно исправление моей же недоделки из круга 72.
#
# После круга 72 падения на addAndUpdateRate исчезли (0 в логе), но вылез следующий метод того же
# класса, у тех же приложений:
#   java.lang.NoSuchMethodError: No virtual method getFlag()I
#     in class Landroid/car/hardware/property/LiCarChimePropertyManager$ChimePropertyListeners;
#     or its super classes
#   Падают com.chehejia.car.vehiclehealth (201 раз) и com.lixiang.eid (68 раз).
#
# Списки методов сверены полностью (tools/DumpDiag.java по android.car.jar настоящей машины против
# нашего исходника). У Lixiang в com.android.car.internal.CarRatedFloatListeners одиннадцать методов,
# у нас было девять. Не хватало ровно двух, и это связанная пара:
#   addAndUpdateRate(Object, float, int) - добавлен в круге 72
#   getFlag() -> int                     - добавляется здесь
# В круге 72 я сделал перегрузку заглушкой и ТРЕТИЙ АРГУМЕНТ ПРОСТО ОТБРОСИЛ. Теперь видно, что он
# и есть тот самый флаг, который потом читают через getFlag(). Поэтому здесь правка честная:
# аргумент запоминается в поле и возвращается. Заодно переписываю перегрузку из круга 72.
# У CarRatedListeners (целочисленного соседа) getFlag в прошивке НЕТ, его не трогаем.
#
# ЧАСТЬ 2. setTrustedOverlay для голосового помощника.
#   java.lang.NoSuchMethodError: No virtual method setTrustedOverlay()V
#     in class Landroid/view/WindowManager$LayoutParams;
#   Падает com.chehejia.car.voice (20 раз).
# Это добавка Lixiang к параметрам окна: помечает окно доверенным наложением, чтобы система не
# гасила касания под ним. В AOSP 11 такого метода нет вовсе. У нас гасить нечего, поэтому метод
# пустой: приложение получает void, которого ждёт, и продолжает работу.

import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
RATED = ROOT / "packages/services/Car/car-lib/src/com/android/car/internal/CarRatedFloatListeners.java"
WM = ROOT / "frameworks/base/core/java/android/view/WindowManager.java"

OLD_STUB = """    /**
     * carmedia (круг 72): добавка Lixiang, трёхаргументная перегрузка.
     * Её зовёт LiCarChimePropertyManager$ChimePropertyListeners, и без неё
     * com.chehejia.car.vehiclehealth и com.lixiang.eid падают на NoSuchMethodError.
     * Третий аргумент у нас ни на что не влияет: частотой опроса в эмуляторе никто не управляет,
     * поэтому пересылаем вызов в обычную двухаргументную реализацию ниже.
     */
    public boolean addAndUpdateRate(T listener, float updateRate, int unusedId) {
        return addAndUpdateRate(listener, updateRate);
    }
"""

NEW_STUB = """    /**
     * carmedia (круги 72 и 73): добавки Lixiang к этому классу. В прошивке машины у него
     * одиннадцать методов, в AOSP девять; не хватало связанной пары ниже.
     *
     * Третий аргумент перегрузки это флаг, который потом читают через getFlag(). В круге 72 я
     * ошибочно счёл его лишним и отбрасывал, из-за чего getFlag() было нечего возвращать и
     * com.chehejia.car.vehiclehealth с com.lixiang.eid продолжали падать. Теперь он запоминается.
     */
    private int mCarmediaFlag;

    /** @hide carmedia: добавка Lixiang, см. выше. */
    public boolean addAndUpdateRate(T listener, float updateRate, int flag) {
        mCarmediaFlag = flag;
        return addAndUpdateRate(listener, updateRate);
    }

    /** @hide carmedia: добавка Lixiang, возвращает флаг из трёхаргументного addAndUpdateRate. */
    public int getFlag() {
        return mCarmediaFlag;
    }
"""

WM_ANCHOR = "        public int privateFlags;"

WM_ADDED = """
        /**
         * @hide
         * carmedia (круг 73): добавка Lixiang. На машине помечает окно доверенным наложением,
         * чтобы система не гасила касания под ним. Без метода com.chehejia.car.voice падает на
         * NoSuchMethodError. У нас гасить нечего, поэтому метод ничего не делает.
         */
        public void setTrustedOverlay() {
        }
"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    # --- часть 1 ---
    if not RATED.is_file():
        fail("не найден " + str(RATED))
    src = RATED.read_text(encoding="utf-8")

    if "getFlag" in src:
        print("CarRatedFloatListeners.java: getFlag уже есть, пропускаю")
    elif OLD_STUB in src:
        RATED.write_text(src.replace(OLD_STUB, NEW_STUB, 1), encoding="utf-8")
        print("CarRatedFloatListeners.java: заглушка круга 72 заменена на честную пару с getFlag()")
    else:
        anchor = "    public boolean addAndUpdateRate(T listener, float updateRate) {"
        if anchor not in src:
            fail("CarRatedFloatListeners.java: не нашёл ни заглушку круга 72, ни якорь")
        RATED.write_text(src.replace(anchor, NEW_STUB + "\n" + anchor, 1), encoding="utf-8")
        print("CarRatedFloatListeners.java: добавлена пара addAndUpdateRate(T,float,int) и getFlag()")

    # --- часть 2 ---
    if not WM.is_file():
        fail("не найден " + str(WM))
    wm = WM.read_text(encoding="utf-8")
    if "setTrustedOverlay" in wm:
        print("WindowManager.java: setTrustedOverlay уже есть, пропускаю")
    elif WM_ANCHOR not in wm:
        fail("WindowManager.java: не нашёл поле privateFlags как якорь")
    else:
        WM.write_text(wm.replace(WM_ANCHOR, WM_ANCHOR + "\n" + WM_ADDED, 1), encoding="utf-8")
        print("WindowManager.java: добавлен LayoutParams.setTrustedOverlay()")

    print()
    print("Проверка после сборки: в логе НЕ должно быть")
    print("  NoSuchMethodError ... getFlag ... ChimePropertyListeners")
    print("  NoSuchMethodError ... setTrustedOverlay ... LayoutParams")
    print("и падения vehiclehealth, eid, voice должны прекратиться.")


if __name__ == "__main__":
    main()
