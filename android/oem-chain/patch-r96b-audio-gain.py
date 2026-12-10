#!/usr/bin/env python3
# carmedia (круг 96b): усиления шин под HAL эмулятора, иначе музыка почти не слышна.
#
# Это отдельная правка и она про выбор, а не про поломку. В круге 80 политика звука получила усиления
# машины: от -7200 до 0 mB, по умолчанию -3600, шаг 72 (медиа, передний пассажир, задние места, 100 шагов)
# и 360 (остальные, 20 шагов). На машине это верно. А HAL эмулятора audio.primary.caremu
# (device/generic/car/emulator/audio/driver/audio_hw.c, adev_set_audio_port_config) не читает диапазон из
# политики: у него зашит свой (-3200..600, шаг 100), и по формуле он переводит mB буквально в децибелы
# и умножает отсчёты на 10^(дБ/20). Что это значит сейчас (dumpsys car_service, CarAudioService):
#   группа 0, медиа BUS00_MEDIA, индекс 19 из 100 -> -5832 mB -> около -58 дБ, то есть тишина;
#   группа 1, системные звуки и уведомления BUS01, индекс 10 из 20 -> -3600 mB -> -36 дБ, еле слышно.
# Стоковая политика эмулятора потому и держит -3200..600 с нулём по умолчанию.
#
# Что делаем: то же число шагов и те же положения по умолчанию, что у машины, но диапазон уже:
#   медиа, передний пассажир, задние места: -3000..0, шаг 30, по умолчанию -1500 (индекс 50 из 100);
#   остальные шины: -3000..0, шаг 150, по умолчанию -1500 (индекс 10 из 20).
# Проверка делимости: 3000/30 = 100, 1500/30 = 50, 3000/150 = 20, 1500/150 = 10, всё целое, как требует
# CarVolumeGroup; в группе 1 обе шины (BUS01 и BUS06) с одинаковым шагом 150.
# Сохранённые индексы (android.car.VOLUME_GROUP/N в settings system) остаются: медиа 19 -> -2430 mB,
# около -25 дБ, громкость поднимается как обычно, ползунком или кнопками.
# Если нужны именно машинные числа, эту правку не применять, а громкость держать у максимума.
#
# Применение: python3 patch-r96b-audio-gain.py /build/aosp

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
XML = ROOT / "device/carmedia/lixiang/etc/audio/audio_policy_configuration.xml"
MARK = "carmedia (круг 96b)"

GAIN_TMPL = 'minValueMB="%s" maxValueMB="0" defaultValueMB="%s" stepValueMB="%s"/>'
MEDIA_OLD = GAIN_TMPL % ("-7200", "-3600", "72")
MEDIA_NEW = GAIN_TMPL % ("-3000", "-1500", "30")
OTHER_OLD = GAIN_TMPL % ("-7200", "-3600", "360")
OTHER_NEW = GAIN_TMPL % ("-3000", "-1500", "150")

BUSES = [
    ("BUS00_MEDIA", MEDIA_OLD, MEDIA_NEW),
    ("BUS01_SYS_NOTIFICATION", OTHER_OLD, OTHER_NEW),
    ("BUS02_NAV_GUIDANCE", OTHER_OLD, OTHER_NEW),
    ("BUS03_PHONE", OTHER_OLD, OTHER_NEW),
    ("BUS05_ASSISTANT", OTHER_OLD, OTHER_NEW),
    ("BUS06_RING", OTHER_OLD, OTHER_NEW),
    ("BUS07_NOA", OTHER_OLD, OTHER_NEW),
    ("BUS08_FRONT_PASSENGER", MEDIA_OLD, MEDIA_NEW),
    ("BUS11_Bmk", OTHER_OLD, OTHER_NEW),
    ("BUS16_REAR_SEAT", MEDIA_OLD, MEDIA_NEW),
]

HEADER_OLD = """  те же имена tagName и mixPort, те же усиления (от -7200 до 0 mB, по умолчанию -3600,
  шаг 72 у медиа, переднего пассажира и задних мест, шаг 360 у остальных). Адреса обязаны совпадать
"""
HEADER_NEW = """  те же имена tagName и mixPort, то же число шагов громкости (100 у медиа, переднего пассажира и задних
  мест, 20 у остальных) и те же положения по умолчанию (50 и 10). Адреса обязаны совпадать
"""
LIST_OLD = """  - служебные выходы QTI (deep_buffer, compressed_offload, voip и прочие) и динамик/гарнитуры не нужны.
"""
LIST_NEW = LIST_OLD + """  - carmedia (круг 96b): усиления от -3000 до 0 mB, по умолчанию -1500, шаг 30 и 150, а у машины
    от -7200 до 0, по умолчанию -3600, шаг 72 и 360. HAL эмулятора переводит mB буквально в децибелы,
    и с машинными числами медиа по умолчанию звучала на -36 дБ, а при индексе 19 на -58 дБ.
"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not XML.is_file():
        fail("не найден " + str(XML))
    src = XML.read_text(encoding="utf-8")
    if MARK in src:
        print("audio_policy_configuration.xml: усиления уже исправлены, пропускаю")
        return
    for name, old in (("строки про усиления в шапке", HEADER_OLD), ("пункт про служебные выходы QTI", LIST_OLD)):
        n = src.count(old)
        if n != 1:
            fail("audio_policy_configuration.xml: якорь «%s» найден %d раз, нужен ровно один" % (name, n))
    # Каждая шина: адрес встречается ровно один раз, строка усиления ровно одна внутри её devicePort.
    for bus, old, new in BUSES:
        head = 'address="%s">' % bus
        n = src.count(head)
        if n != 1:
            fail("audio_policy_configuration.xml: %s найден %d раз, нужен ровно один" % (head, n))
        start = src.index(head)
        end = src.find("</devicePort>", start)
        if end < 0:
            fail("audio_policy_configuration.xml: у %s нет </devicePort>" % bus)
        block = src[start:end]
        if block.count(old) != 1:
            fail("audio_policy_configuration.xml: у %s нет ожидаемой строки усиления: %s" % (bus, old))
        src = src[:start] + block.replace(old, new, 1) + src[end:]
    src = src.replace(HEADER_OLD, HEADER_NEW, 1).replace(LIST_OLD, LIST_NEW, 1)
    XML.write_text(src, encoding="utf-8")
    print("audio_policy_configuration.xml: 10 шин, усиления -3000..0 mB, по умолчанию -1500")
    print()
    print("Проверка после сборки (adb -s emulator-5554 shell ...):")
    print("  dumpsys car_service --services CarAudioService | grep 'Gain values'")
    print("      -> у групп '-3000 0 -1500 ...', индексы 0 100 50 и 0 20 10")
    print("  logcat -d | grep 'set audio gain'   -> коэффициенты порядка 0.05..0.2, а не 0.001")


if __name__ == "__main__":
    main()
