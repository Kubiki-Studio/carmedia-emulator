#!/usr/bin/env python3
# Круг 54. VIN, марка и модель машины в VHAL.
#
# Голосовой помощник падал в цикле при старте (за 7 минут наблюдения 1134 падения, все его):
#   FATAL EXCEPTION: main, Process: com.chehejia.car.voice:tts
#   java.lang.RuntimeException: Unable to create application
#       com.chehejia.car.voice.AppInitController:
#       java.lang.IllegalArgumentException: vin is empty
# Заодно com.lixiang.lidownloadprovider ходит в облако с параметром vin=no_vin, а X01_XMode пишет
#   [MultiModeConfig] getModeEnableMap: null, vehicleModel = [UNKNOWN],
#   set usedUnKnowVehicleModel = [true]
# и включает урезанный набор режимов.
#
# Свойство системы persist.sys.vehicle.vin в образе ЕСТЬ и равно LW433B1Z9PA000001, но читают не
# его: оболочка берёт VIN из VHAL, а свойства INFO_VIN (0x11100100) не было ни в нашей матрице
# device/LixiangConfig.inc (0 вхождений), ни в стандартной DefaultConfig.h (тоже 0).
#
# Здесь же чиним марку и модель: в стандартной конфигурации AOSP они заданы как "Toy Vehicle" и
# "Speedy Model", что для образа головы Lixiang просто неверно и мешает опознать машину.
#
# Значения взяты из образа и дампа настоящей машины:
#   VIN         persist.sys.vehicle.vin = LW433B1Z9PA000001
#   марка       Lixiang (理想汽车), латиницей как в прошивке
#   модель      L7, голова HU_SS2MAXF
#   год выпуска 2023 (символ P в позиции модельного года VIN)

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
CFG = ROOT / "hardware/interfaces/automotive/vehicle/2.0/default/impl/vhal_v2_0/DefaultConfig.h"

VIN = "LW433B1Z9PA000001"

# Якорь: блок INFO_MAKE в стандартной конфигурации, взят из файла дословно.
ANCHOR = """        {.config =
                 {
                         .prop = toInt(VehicleProperty::INFO_MAKE),
                         .access = VehiclePropertyAccess::READ,
                         .changeMode = VehiclePropertyChangeMode::STATIC,
                 },
         .initialValue = {.stringValue = "Toy Vehicle"}},"""

REPLACEMENT = """        // carmedia (круг 54): VIN машины. Без него com.chehejia.car.voice падает в цикле на
        // IllegalArgumentException: vin is empty, а lidownloadprovider уходит в облако с vin=no_vin.
        // Свойства INFO_VIN не было ни в стандартной конфигурации, ни в нашей матрице.
        // Значение совпадает с системным свойством persist.sys.vehicle.vin в образе.
        {.config =
                 {
                         .prop = toInt(VehicleProperty::INFO_VIN),
                         .access = VehiclePropertyAccess::READ,
                         .changeMode = VehiclePropertyChangeMode::STATIC,
                 },
         .initialValue = {.stringValue = "%s"}},
        // carmedia (круг 54): марка и модель. В стандартной конфигурации AOSP тут заглушки
        // "Toy Vehicle" и "Speedy Model", из-за чего оболочка не опознаёт машину
        // (в логе X01_XMode: vehicleModel = [UNKNOWN], usedUnKnowVehicleModel = true).
        {.config =
                 {
                         .prop = toInt(VehicleProperty::INFO_MAKE),
                         .access = VehiclePropertyAccess::READ,
                         .changeMode = VehiclePropertyChangeMode::STATIC,
                 },
         .initialValue = {.stringValue = "Lixiang"}},""" % VIN

MODEL_OLD = '         .initialValue = {.stringValue = "Speedy Model"}},'
MODEL_NEW = '         .initialValue = {.stringValue = "L7"}},  // carmedia (круг 54): было "Speedy Model"'


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not CFG.is_file():
        fail("не найден " + str(CFG))
    src = CFG.read_text(encoding="utf-8")

    if "круг 54" in src:
        print("DefaultConfig.h: уже поправлен, пропускаю")
        return

    if "INFO_VIN" in src:
        fail("DefaultConfig.h: INFO_VIN уже есть, править нельзя, будет дубль")
    if ANCHOR not in src:
        fail("DefaultConfig.h: не нашёл блок INFO_MAKE (изменился файл?)")
    src = src.replace(ANCHOR, REPLACEMENT, 1)
    print("DefaultConfig.h: добавлен INFO_VIN = " + VIN)
    print("DefaultConfig.h: марка Toy Vehicle -> Lixiang")

    if MODEL_OLD in src:
        src = src.replace(MODEL_OLD, MODEL_NEW, 1)
        print("DefaultConfig.h: модель Speedy Model -> L7")
    else:
        print("ВНИМАНИЕ: блок модели не найден, марка и VIN всё равно записаны")

    CFG.write_text(src, encoding="utf-8")
    print()
    print("Проверка после сборки:")
    print("  в логе НЕ должно быть 'vin is empty' и падений com.chehejia.car.voice;")
    print("  adb shell dumpsys car_service | grep -i vin  должен показать " + VIN)


if __name__ == "__main__":
    main()
