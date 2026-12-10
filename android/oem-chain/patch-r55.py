#!/usr/bin/env python3
# Круг 55. Рендерер машины падал уже ПОСЛЕ того, как поднял графику.
#
# Круг 53 добавил isAiAreaVisible, и ChjEid перестал падать на нём. Но карточка в левой панели
# всё равно осталась с надписью "Loading...". Разбор показал, что причина не в графике:
# процесс com.lixiang.eid валится каждые примерно две секунды на ДРУГОМ недостающем методе,
# причём уже после инициализации Unity:
#
#   FATAL EXCEPTION: t_ENGINE
#   Process: com.lixiang.eid
#   java.lang.NoSuchMethodError: No virtual method
#       setCallbackLooper(Landroid/os/Looper;)V in class Lcom/lixiang/car/input/CarKeyManager;
#     at com.lixiang.eid.reborn.repo.CarKeyRepo.onStart(CarKeyRepo.kt:28)
#
# Дальше приложение убивает себя сигналом 9 и перезапускается. Клиент карточки к нему привязаться
# не успевает, отсюда вечное "Loading...".
#
# CarKeyManager это НАШ собственный класс, целиком написанный в patch-r44.py
# (frameworks/base/core/java/com/lixiang/car/input/CarKeyManager.java): в настоящем framework.jar
# машины он есть, у нас его не было, и мы написали свою реализацию. В ней просто нет этого метода.
# На это указывал ещё проверяющий агент в разборе трёхмерной машины: из четырёх недостающих
# символов тривиален ровно один, и это он.
#
# Реализация: на машине метод задаёт поток, в котором приходят обратные вызовы клавиш. У нас
# обратных вызовов от железа нет вовсе (клавиш руля в эмуляторе нет), поэтому достаточно запомнить
# Looper и отдавать его обратно. Пустое тело тоже сработало бы, но так честнее: если приложение
# потом прочитает значение, оно получит то, что положило.
#
# Номер круга: 54 уже занят правкой VIN и марки в DefaultConfig.h, поэтому это 55.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
CKM = ROOT / "frameworks/base/core/java/com/lixiang/car/input/CarKeyManager.java"

ANCHOR = """    /** @hide */
    public void setCarKeyEnabled(boolean enabled) {"""

ADDED = """    /** @hide */
    public void setCallbackLooper(android.os.Looper looper) {
        // carmedia (круг 55): на машине задаёт поток обратных вызовов клавиш руля. В эмуляторе
        // источника таких событий нет, поэтому просто запоминаем, чтобы геттер отдавал заданное.
        // Без этого метода com.lixiang.eid (рендерер трёхмерной машины) падает в цикле на
        // CarKeyRepo.onStart и карточка в левой панели вечно показывает Loading.
        mCallbackLooper = looper;
    }

    /** @hide */
    public android.os.Looper getCallbackLooper() {
        return mCallbackLooper != null ? mCallbackLooper : android.os.Looper.getMainLooper();
    }

"""

FIELD_ANCHOR = "    public CarKeyManager() {"
FIELD_ADDED = """    // carmedia (круг 55): поток обратных вызовов, см. setCallbackLooper
    private volatile android.os.Looper mCallbackLooper;

"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not CKM.is_file():
        fail("не найден " + str(CKM))
    src = CKM.read_text(encoding="utf-8")

    if "setCallbackLooper" in src:
        print("CarKeyManager.java: метод уже есть, пропускаю")
        return

    if FIELD_ANCHOR not in src:
        fail("CarKeyManager.java: не нашёл конструктор, поле некуда добавить")
    src = src.replace(FIELD_ANCHOR, FIELD_ADDED + FIELD_ANCHOR, 1)

    if ANCHOR not in src:
        fail("CarKeyManager.java: не нашёл метод setCarKeyEnabled как якорь")
    src = src.replace(ANCHOR, ADDED + ANCHOR, 1)

    CKM.write_text(src, encoding="utf-8")
    print("CarKeyManager.java: добавлены setCallbackLooper(Looper) и getCallbackLooper()")
    print()
    print("Проверка после сборки: в логе НЕ должно быть")
    print("  NoSuchMethodError ... setCallbackLooper ... CarKeyManager")
    print("процесс com.lixiang.eid должен жить дольше пары секунд,")
    print("а карточка слева уйти с надписи Loading...")


if __name__ == "__main__":
    main()
