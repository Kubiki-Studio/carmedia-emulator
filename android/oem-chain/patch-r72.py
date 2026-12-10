#!/usr/bin/env python3
# Круг 72. Разбор регресса после круга 71.
#
# Круг 71 добавил в образ четырнадцать приложений из дампа машины, и число падений выросло
# с 2 до 774 за три минуты. Причин ровно две, обе найдены.
#
# ПРИЧИНА 1: не хватает трёхаргументной перегрузки addAndUpdateRate (163 + 62 падения).
#   java.lang.NoSuchMethodError: No virtual method addAndUpdateRate(Ljava/lang/Object;FI)Z
#     in class Landroid/car/hardware/property/LiCarChimePropertyManager$ChimePropertyListeners;
#     or its super classes (declaration appears in /system/framework/lixiang-compat.jar)
#   Падают com.chehejia.car.vehiclehealth (163 раза) и com.lixiang.eid (62 раза).
# Разобрано программой tools/FindMethod.java по android.car.jar настоящей машины: метод объявлен
# не в самом ChimePropertyListeners (у него только конструктор, onPropertyChanged, onPropertyError
# и лямбда), а в родителе com.android.car.internal.CarRatedFloatListeners, причём это ДОБАВКА
# Lixiang к AOSP: у них ДВЕ перегрузки,
#   addAndUpdateRate(Object, float)      - есть и у нас, строка 88 нашего файла
#   addAndUpdateRate(Object, float, int) - у нас НЕТ
# Третий аргумент это, судя по имени класса и соседям, идентификатор зоны или свойства; на итог
# в нашем эмуляторе он не влияет, потому что частотой опроса у нас никто не управляет.
# Поэтому перегрузка просто пересылает вызов в существующую двухаргументную реализацию: поведение
# остаётся тем же, что у AOSP, а приложения перестают падать.
#
# ЗАМЕЧАНИЕ ПРО КРУГИ 63 и 64. Регистрация службы li-chime и форма конструктора (Car, ICar, IBinder)
# были правильными: без них рендерер бесконечно повторял getCarManagerAction. Но они ОТКРЫЛИ путь
# к коду, который дальше упирается в эту перегрузку. То есть круг 72 не отменяет их, а доводит.
#
# ПРИЧИНА 2: приложение кругового обзора не может загрузить свою нативную библиотеку (520 падений).
#   java.lang.UnsatisfiedLinkError ... System.loadLibrary
#   dlopen failed: library "/system/priv-app/X01Svm/X01Svm.apk!/lib/arm64-v8a/libinterface.so"
# Это 520 падений из 774, больше всех остальных вместе взятых. Приложение весит 119 МБ, а нужно
# было только ради значка в нижнем баре. Убираем его из сборки: пользы ноль, вреда много.
# Сам файл apps/X01Svm.apk на сервере оставляем, чтобы можно было вернуться к нему позже,
# когда разберёмся с его нативными зависимостями.

import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
RATED = ROOT / "packages/services/Car/car-lib/src/com/android/car/internal/CarRatedFloatListeners.java"
DEV = ROOT / "device/carmedia/lixiang"
BP = DEV / "Android.bp"
MK = DEV / "carmedia_car_arm64.mk"

ANCHOR = "    public boolean addAndUpdateRate(T listener, float updateRate) {"

ADDED = """    /**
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


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    # --- часть 1: перегрузка ---
    if not RATED.is_file():
        fail("не найден " + str(RATED))
    src = RATED.read_text(encoding="utf-8")
    if "круг 72" in src:
        print("CarRatedFloatListeners.java: перегрузка уже есть, пропускаю")
    elif ANCHOR not in src:
        fail("CarRatedFloatListeners.java: не нашёл двухаргументный addAndUpdateRate как якорь")
    else:
        RATED.write_text(src.replace(ANCHOR, ADDED + ANCHOR, 1), encoding="utf-8")
        print("CarRatedFloatListeners.java: добавлена перегрузка addAndUpdateRate(T, float, int)")

    # --- часть 2: убрать приложение кругового обзора из сборки ---
    mk = MK.read_text(encoding="utf-8")
    if re.search(r"^\s*X01Svm\s*\\?\s*$", mk, re.M):
        mk = re.sub(r"^\s*X01Svm\s*\\?\s*\n", "", mk, count=1, flags=re.M)
        MK.write_text(mk, encoding="utf-8")
        print("carmedia_car_arm64.mk: X01Svm убран из PRODUCT_PACKAGES")
    else:
        print("carmedia_car_arm64.mk: X01Svm в списке пакетов не найден, пропускаю")

    bp = BP.read_text(encoding="utf-8")
    m = re.search(r'\nandroid_app_import \{\n\s*name: "X01Svm",.*?\n\}\n', bp, re.S)
    if m:
        BP.write_text(bp.replace(m.group(0), "\n"), encoding="utf-8")
        print("Android.bp: блок android_app_import X01Svm удалён")
    else:
        print("Android.bp: блок X01Svm не найден, пропускаю")

    print()
    print("Проверка после сборки: падений должно стать заметно меньше 774;")
    print("  в логе НЕ должно быть addAndUpdateRate и libinterface.so;")
    print("  com.lixiang.eid и com.chehejia.car.vehiclehealth должны перестать падать.")


if __name__ == "__main__":
    main()
