#!/usr/bin/env python3
# Круг 64. Ещё одна форма конструктора менеджеров Lixiang.
#
# Круг 63 зарегистрировал службу li-chime, и биндер для неё теперь выдаётся: строки
# "could not get binder for service:li-chime" в логе больше НЕТ. Но рендерер трёхмерной машины
# по-прежнему крутится в цикле повторов (73 раза за три минуты), и причина сместилась на шаг:
#
#   E CAR.L: carmedia: no known constructor for android.car.hardware.property.LiCarChimePropertyManager
#   E Reborn_CarRepo: java.lang.NullPointerException: null cannot be cast to non-null type
#       android.car.hardware.property.LiCarChimePropertyManager
#     at com.lixiang.eid.reborn.repo.CarRepo.processChimePropertyManager(CarRepo.kt:221)
#   I Reborn_CarRepo: [t-car] retryGetCarManagerAction
#
# То есть биндер есть, класс в образе есть (lixiang-compat.jar), а наша фабрика
# carmediaCreateLixiangManager (patch-carservice-lixiang.py) не смогла его создать: она перебирает
# конструкторы и знает три формы, а у этого класса форма четвёртая.
#
# Разобрано программой tools/DumpDiag.java по android.car.jar настоящей машины:
#   Landroid/car/hardware/property/LiCarChimePropertyManager;
#     <init>[Landroid/car/Car;, Landroid/car/ICar;, Landroid/os/IBinder;] -> V
# то есть (Car, ICar, IBinder). Все три аргумента у фабрики под рукой: this, mService, binder.
#
# Правка: добавить эту форму в перебор. Заодно она может закрыть другие менеджеры Lixiang с той же
# сигнатурой, если они всплывут дальше.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
CAR = ROOT / "packages/services/Car/car-lib/src/android/car/Car.java"

ANCHOR = """                if (t.length == 5 && t[0] == Car.class && t[1] == IBinder.class && t[2] == android.content.Context.class
                        && t[3] == ICar.class && t[4] == android.os.Handler.class) return c.newInstance(this, binder, mContext, mService, mEventHandler);"""

ADDED = """
                // carmedia (круг 64): форма (Car, ICar, IBinder). Такой конструктор у
                // android.car.hardware.property.LiCarChimePropertyManager, без него рендерер
                // трёхмерной машины бесконечно повторяет getCarManagerAction и не разворачивает сцену.
                if (t.length == 3 && t[0] == Car.class && t[1] == ICar.class && t[2] == IBinder.class)
                    return c.newInstance(this, mService, binder);"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not CAR.is_file():
        fail("не найден " + str(CAR))
    src = CAR.read_text(encoding="utf-8")

    if "круг 64" in src:
        print("Car.java: форма конструктора уже добавлена, пропускаю")
        return
    if ANCHOR not in src:
        fail("Car.java: не нашёл перебор конструкторов (правка patch-carservice-lixiang.py не применена?)")

    CAR.write_text(src.replace(ANCHOR, ANCHOR + ADDED, 1), encoding="utf-8")
    print("Car.java: добавлена форма конструктора (Car, ICar, IBinder)")
    print()
    print("Проверка после сборки: в логе НЕ должно быть")
    print("  carmedia: no known constructor for ... LiCarChimePropertyManager")
    print("  cast to non-null type ... LiCarChimePropertyManager")
    print("  retryGetCarManagerAction по кругу")
    print("и карточка в левой панели должна показать машину.")


if __name__ == "__main__":
    main()
