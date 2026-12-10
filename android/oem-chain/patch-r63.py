#!/usr/bin/env python3
# Круг 63. Менеджер звуковых сигналов машины: рендерер застрял на нём в цикле повторов.
#
# После круга 62 ChjEid перестал падать СОВСЕМ (в системе осталось два падения, и оба чужие),
# процесс живёт, RSS 570 МБ, окно eid_main_camera с поверхностью на месте, надпись Loading ушла.
# Но карточка пустая: сцена не разворачивается, потому что рендерер крутится в цикле повторов.
#
# В логе видно всю цепочку:
#   W CAR.SERVICE: getCarService for disabled service:li-chime
#   W CAR.L   : getCarManager could not get binder for service:li-chime
#   E Reborn_CarRepo: java.lang.NullPointerException: null cannot be cast to non-null type
#       android.car.hardware.property.LiCarChimePropertyManager
#     at com.lixiang.eid.reborn.repo.CarRepo.processChimePropertyManager(CarRepo.kt:221)
#     at com.lixiang.eid.reborn.repo.CarRepo.getCarManagerAction$lambda$2(CarRepo.kt:170)
#   I Reborn_CarRepo: [t-car] retryGetCarManagerAction
# и так по кругу. Исключение ловится, процесс не падает, но инициализация не заканчивается.
#
# Класс в образе ЕСТЬ: android.car.hardware.property.LiCarChimePropertyManager лежит в
# lixiang-compat.jar (12 вхождений), ровно там же, где рабочий LiCarDiagManager (44 вхождения).
# Не хватало только регистрации: наша правка CarService раздаёт заглушки-биндеры по карте
# LIXIANG_MANAGERS, а службы li-chime в ней не было.
#
# Правка: дописать строку в ту же карту в patch-carservice-lixiang.py. Механизм отработан на трёх
# менеджерах (диагностика, питание, режим работы), заглушка отвечает на любую транзакцию
# «без исключения» и двумя нулями, чего этим менеджерам достаточно.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
ICAR = ROOT / "packages/services/Car/service/src/com/android/car/ICarImpl.java"

ANCHOR = '        LIXIANG_MANAGERS.put("work_model", "android.car.model.CarModelManager");'
ADDED = (
    '        // CARMEDIA (круг 63): звуковые сигналы машины. Без этой строки рендерер трёхмерной\n'
    '        // машины com.lixiang.eid бесконечно повторяет getCarManagerAction и не разворачивает\n'
    '        // сцену: CarRepo.processChimePropertyManager падает на приведении null к типу менеджера.\n'
    '        LIXIANG_MANAGERS.put("li-chime", "android.car.hardware.property.LiCarChimePropertyManager");'
)


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not ICAR.is_file():
        fail("не найден " + str(ICAR))
    src = ICAR.read_text(encoding="utf-8")

    if "li-chime" in src:
        print("ICarImpl.java: li-chime уже зарегистрирован, пропускаю")
        return
    if ANCHOR not in src:
        fail("ICarImpl.java: не нашёл карту LIXIANG_MANAGERS (правка круга 44 не применена?)")

    ICAR.write_text(src.replace(ANCHOR, ANCHOR + "\n" + ADDED, 1), encoding="utf-8")
    print("ICarImpl.java: зарегистрирована служба li-chime")
    print()
    print("Проверка после сборки: в логе НЕ должно быть")
    print("  getCarManager could not get binder for service:li-chime")
    print("  cast to non-null type ... LiCarChimePropertyManager")
    print("  retryGetCarManagerAction по кругу")
    print("и карточка в левой панели должна показать машину.")


if __name__ == "__main__":
    main()
