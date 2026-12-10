#!/usr/bin/env python3
# Круг 85. Левая карточка с машиной показывает "- -" вместо передачи и скорости.
#
# Разобрано агентом по ChjEid.apk (apktool) и проверено на эмуляторе:
#   com.lixiang.eid.reborn.repo.CarRepo.updateVehicleProperty читает три свойства:
#     0x41600622 VehDisplaySpd                    -> скорость, км/ч
#     0x414007f7 ActuGearShiftPos                  -> передача
#     0x614007b7 VehicleStatus_MSG_ActuGearShiftPos -> та же передача, побеждает последнее событие
#   DriveCenterBehavior.getSpeedInfoShow(speed, gear): передача 4 -> "P", передача 0 -> "--",
#   иначе скорость "63 km/h". Коды передачи Lixiang (VehicleState$GearShiftPosState):
#   0 начальное, 1 R, 2 N, 3 D, 4 P, 5 P мигает, 7 ошибка.
#   Проверка: 0x414007f7 = 3 -> "63 km/h", оба = 4 -> "P", сигнал шины VehicleGearShift = 0 -> "- -".
#
# Причина в нашем мосте limesh (VhalBridge):
#   1. gearAware() переводил буквы в чужую кодировку (P=1, R=2, N=3, D=4), а всё прочее, в том числе 0,
#      писал как есть. Сигнал шины со значением 0 затирал передачу, и карточка показывала "- -".
#   2. Передача писалась только в 0x414007f7, а 0x614007b7 держал старое значение, и карточка
#      прыгала в зависимости от того, какое событие пришло последним.
#   3. Обратное правило gear(int) из стандартного GEAR_SELECTION было перепутано
#      (VehicleGear: 0x1 N, 0x2 R, 0x4 P, 0x8 D), а неизвестное число уходило на шину строкой.
#
# Что делаем: коды Lixiang в gearAware, неизвестное значение не пишем вовсе; передачу пишем в оба
# свойства; gear(int) по VehicleGear, неизвестное -> null (apply() такое пропускает).
# Скорость мостом НЕ пишем: на машине её дают CAN-свойства, а у нас пресет; копия с шины при старте
# могла бы затереть пресет нулём.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
VB = ROOT / "device/carmedia/lixiang/limesh/src/com/carmedia/limesh/app/VhalBridge.java"
MARK = "круг 85"

OLD_GEAR_AWARE = """    private static String gearAware(String path, String value) {
        if (!path.endsWith("VehicleGearShift")) return value;
        String v = value.trim().toUpperCase();
        if (v.equals("P")) return "1";
        if (v.equals("R")) return "2";
        if (v.equals("N")) return "3";
        if (v.equals("D")) return "4";
        return value;
    }
"""

NEW_GEAR_AWARE = """    // carmedia (круг 85): коды передачи Lixiang, как их читает карточка com.lixiang.eid
    // (VehicleState$GearShiftPosState): 0 начальное, 1 R, 2 N, 3 D, 4 P, 5 P мигает.
    // Раньше буквы переводились в чужую кодировку, а 0 и прочее писалось как есть, и карточка
    // показывала "- -". Неизвестное значение теперь не пишем вовсе (null).
    private static String gearAware(String path, String value) {
        if (!path.endsWith("VehicleGearShift")) return value;
        String v = value.trim().toUpperCase();
        if (v.equals("R")) return "1";
        if (v.equals("N")) return "2";
        if (v.equals("D")) return "3";
        if (v.equals("P")) return "4";
        if (v.equals("1") || v.equals("2") || v.equals("3") || v.equals("4") || v.equals("5")) return v;
        return null;
    }

    /** carmedia (круг 85): вторая копия свойства для пути, передачу карточка читает из двух мест. */
    private static final Map<String, Integer> WRITES_ALSO = new java.util.HashMap<String, Integer>();
    static {
        WRITES_ALSO.put("Vehicle.VehInfo.CarControl.VehicleBody.VehicleGearShift",
                Integer.valueOf(1631586231)); // 0x614007b7 VehicleStatus_MSG_ActuGearShiftPos
    }
"""

OLD_START_LOOP = """            if (v != null && v.length() > 0) write(e.getValue().intValue(), gearAware(e.getKey(), v));
        }
        store.subscribeAll(new VssStore.Listener() {
            public void onChanged(String path, String value, double ts) {
                Integer prop = WRITES.get(path);
                if (prop != null) writeAsync(prop.intValue(), gearAware(path, value));
            }
        });"""

NEW_START_LOOP = """            if (v == null || v.length() == 0) continue;
            String out = gearAware(e.getKey(), v);
            if (out == null) continue;  // carmedia (круг 85): неизвестную передачу не пишем
            write(e.getValue().intValue(), out);
            Integer also = WRITES_ALSO.get(e.getKey());
            if (also != null) write(also.intValue(), out);
        }
        store.subscribeAll(new VssStore.Listener() {
            public void onChanged(String path, String value, double ts) {
                Integer prop = WRITES.get(path);
                if (prop == null) return;
                String out = gearAware(path, value);
                if (out == null) return;  // carmedia (круг 85)
                writeAsync(prop.intValue(), out);
                Integer also = WRITES_ALSO.get(path);
                if (also != null) writeAsync(also.intValue(), out);
            }
        });"""

OLD_GEAR = """    private static String gear(int gear) {
        switch (gear) {
            case 0x0001: return "P";   // GEAR_NEUTRAL / PARK по VehicleGear
            case 0x0002: return "R";
            case 0x0004: return "N";
            case 0x0008: return "D";
            default: return gear >= 0x0010 ? "D" : String.valueOf(gear);
        }
    }"""

NEW_GEAR = """    // carmedia (круг 85): по VehicleGear 0x1 NEUTRAL, 0x2 REVERSE, 0x4 PARK, 0x8 DRIVE,
    // 0x10 и выше ступени (едем вперёд). Неизвестное -> null, apply() его пропускает.
    private static String gear(int gear) {
        switch (gear) {
            case 0x0001: return "N";
            case 0x0002: return "R";
            case 0x0004: return "P";
            case 0x0008: return "D";
            default: return gear >= 0x0010 ? "D" : null;
        }
    }"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not VB.is_file():
        fail("не найден " + str(VB))
    src = VB.read_text(encoding="utf-8")
    if MARK in src:
        print("VhalBridge.java: правка уже стоит, пропускаю")
        return
    for name, old in (("gearAware", OLD_GEAR_AWARE), ("цикл startWriting", OLD_START_LOOP), ("gear(int)", OLD_GEAR)):
        if src.count(old) != 1:
            fail("VhalBridge.java: не нашёл %s в ожидаемом виде" % name)
    src = src.replace(OLD_GEAR_AWARE, NEW_GEAR_AWARE, 1)
    src = src.replace(OLD_START_LOOP, NEW_START_LOOP, 1)
    src = src.replace(OLD_GEAR, NEW_GEAR, 1)
    VB.write_text(src, encoding="utf-8")
    print("VhalBridge.java: передача в кодах Lixiang, в оба свойства, неизвестное не пишется")
    print()
    print("Проверка после сборки:")
    print("  adb shell am broadcast -a com.carmedia.limesh.SET --es path "
          "Vehicle.VehInfo.CarControl.VehicleBody.VehicleGearShift --es value 0")
    print("    -> 0x414007f7 не меняется, карточка не показывает '- -'")
    print("  ... --es value P -> оба свойства 0x414007f7 и 0x614007b7 = 4, карточка 'P'")
    print("  ... --es value D -> оба = 3, карточка показывает скорость")


if __name__ == "__main__":
    main()
