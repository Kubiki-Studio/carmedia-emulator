#!/usr/bin/env python3
# Круг 74. Здоровье машины падало на неизвестной группе громкости.
#
# После круга 73 падения рендерера и голосового помощника прекратились полностью
# (com.lixiang.eid 0, com.chehejia.car.voice 0), но осталось одно шумное приложение:
# com.chehejia.car.vehiclehealth, 230 падений за три минуты. Причина:
#
#   java.lang.IllegalArgumentException: groupId(-1) is out of range is out of range of [0, 3] (too low)
#     at android.car.media.ICarAudio$Stub$Proxy.getGroupVolume(ICarAudio.java:493)
#     at android.car.media.CarAudioManager.getGroupVolume(CarAudioManager.java:271)
#     at com.lixiang.carcenter.platform.manager.CarAudioManagerProxy.getGroupVolume(...:98)
#     at com.chehejia.car.vehiclehealth.display.hu.tts.VehicleTTSManagerImpl.registerAudioVolumeListener(...:339)
#     at ...VehicleTTSManagerImpl$carConnectListener$1.onConnected(...:322)
#
# То есть приложение подписывается на громкость своего канала оповещений, спрашивает у обёртки
# Lixiang номер группы, получает -1 (группа не найдена) и передаёт это дальше как есть, а наша
# служба звука на -1 бросает исключение.
#
# ПОЧЕМУ ГРУППЫ НЕТ. У нас стандартная эмуляторная разметка звука
# (device/generic/car/emulator/audio/car_audio_configuration.xml): три зоны, в каждой одна группа
# с обычными контекстами AOSP (music, navigation, call и так далее). Каналов Lixiang там нет,
# поэтому поиск группы по их каналу и возвращает -1. Правильное решение это описать разметку звука
# машины целиком, но её ещё надо разобрать из прошивки, а падает приложение уже сейчас.
#
# ЧТО ДЕЛАЕМ. Смягчаем проверку в CarAudioZone.getVolumeGroup: на номер вне диапазона не бросаем
# исключение, а отдаём первую группу (она есть всегда: зона без групп не создаётся). Приложение
# получает осмысленную громкость вместо падения. Поведение для нормальных номеров не меняется.
#
# ЭТО ЗАПЛАТКА, А НЕ ЛЕЧЕНИЕ, и так и помечено в комментарии в коде: настоящее лечение это
# разметка звука машины. Записано в задел.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
ZONE = ROOT / "packages/services/Car/service/src/com/android/car/audio/CarAudioZone.java"

OLD = """    CarVolumeGroup getVolumeGroup(int groupId) {
        Preconditions.checkArgumentInRange(groupId, 0, mVolumeGroups.size() - 1,
                "groupId(" + groupId + ") is out of range");
        return mVolumeGroups.get(groupId);
    }"""

NEW = """    CarVolumeGroup getVolumeGroup(int groupId) {
        // carmedia (круг 74): ЗАПЛАТКА, не лечение.
        // У нас стандартная эмуляторная разметка звука, каналов Lixiang в ней нет, поэтому обёртка
        // com.lixiang.carcenter.platform.manager.CarAudioManagerProxy не находит группу и передаёт
        // сюда -1. На исключении com.chehejia.car.vehiclehealth падал 230 раз за три минуты в
        // VehicleTTSManagerImpl.registerAudioVolumeListener.
        // Отдаём первую группу вместо исключения: она существует всегда, зона без групп не
        // создаётся. Для нормальных номеров поведение не меняется.
        // Настоящее лечение: описать разметку звука машины (car_audio_configuration.xml) по
        // прошивке, тогда номер группы будет находиться честно.
        if (groupId < 0 || groupId >= mVolumeGroups.size()) {
            android.util.Log.w("carmedia",
                    "getVolumeGroup: groupId " + groupId + " вне диапазона [0, "
                            + (mVolumeGroups.size() - 1) + "], отдаю первую группу");
            return mVolumeGroups.get(0);
        }
        return mVolumeGroups.get(groupId);
    }"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not ZONE.is_file():
        fail("не найден " + str(ZONE))
    src = ZONE.read_text(encoding="utf-8")

    if "круг 74" in src:
        print("CarAudioZone.java: заплатка уже стоит, пропускаю")
        return
    if OLD not in src:
        fail("CarAudioZone.java: не нашёл метод getVolumeGroup в ожидаемом виде")

    ZONE.write_text(src.replace(OLD, NEW, 1), encoding="utf-8")
    print("CarAudioZone.java: getVolumeGroup больше не бросает исключение на неизвестной группе")
    print()
    print("Проверка после сборки: в логе НЕ должно быть")
    print("  groupId(-1) is out of range")
    print("и падения com.chehejia.car.vehiclehealth должны прекратиться.")


if __name__ == "__main__":
    main()
