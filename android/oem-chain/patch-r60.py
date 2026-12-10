#!/usr/bin/env python3
# Круг 60. Голосовой помощник целиком: данные движка распознавания и синтеза речи.
#
# Процесс синтеза речи падал в цикле:
#   E TTSDecoder(1.0.3.0): ERROR (AcousticEncoder():src/tts-decoder.cc:282)
#     Failed to read tokens from: /vendor/etc/voice/ssai/tts/acoustic_model/tokens.txt,
#     [2] No such file or directory
#   E libc++abi: terminating with uncaught exception of type DecoderFatalError
#   I Zygote: Process NNNNN exited due to signal 6 (Aborted)
# и в логе видно, что помощник ищет ещё девять каталогов: asr, cai, dp, kws, nlg, nlu, post, sdk.
#
# Владелец решил ставить помощника ЦЕЛИКОМ, а не только синтез. Кладём весь /vendor/etc/voice
# из дампа настоящей машины: 1,2 ГБ, 2809 файлов.
#   nlu 339 МБ (понимание речи), asr 293 МБ (распознавание), tts 113 МБ (синтез),
#   sv 44 МБ (голосовой отпечаток), kws 37 МБ (ключевые слова), sse 26 МБ, vad 23 МБ (детектор речи),
#   nlg 21 МБ (генерация ответов), cai 17 МБ, post 7,1 МБ, dp и sdk по мелочи,
#   плюс liblisaRT_skel.so, version.json, version.txt, ssai_sdk_nlu_config.json, FILELIST.
# Источник: ~/Desktop/car-inventory/car-harvest-20260907-130931/pull/vendor/etc/voice
# Загружено на сервер в device/carmedia/lixiang/etc/voice
#
# ВАЖНО, ПОЧЕМУ ЗДЕСЬ ЖЕ МЕНЯЕТСЯ РАЗМЕТКА. Раздел super у нас уже расширен до 6 ГБ (иначе не
# влезали приложения Lixiang), и он ЗАПОЛНЕН: собранный super.img занимает 6152 МБ из 6152 МБ
# доступных. Ещё 1,2 ГБ туда просто не поместятся, сборка упадёт на переполнении раздела.
# Поэтому поднимаем с 6 до 8 ГБ, оставляя около 800 МБ запаса на будущее.
# Заголовок метаданных super занимает 8 МБ сверх размера динамических разделов, как и было.
#
# Последствие: образ вырастет примерно с 2,0 до 3,2 ГБ, скачивание с девяти минут до пятнадцати.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
BOARD = ROOT / "device/carmedia/emulator64_arm64/BoardConfig.mk"
MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"
VOICE = ROOT / "device/carmedia/lixiang/etc/voice"

OLD_SIZES = """BOARD_SUPER_PARTITION_SIZE := 6450839552
BOARD_EMULATOR_DYNAMIC_PARTITIONS_SIZE := 6442450944"""

NEW_SIZES = """# carmedia (круг 60): было 6 ГБ и раздел заполнялся под завязку (super.img 6152 из 6152 МБ).
# Голосовой движок целиком это ещё 1,2 ГБ, поэтому 8 ГБ плюс те же 8 МБ на заголовок метаданных.
BOARD_SUPER_PARTITION_SIZE := 8598323200
BOARD_EMULATOR_DYNAMIC_PARTITIONS_SIZE := 8589934592"""

COPY_BLOCK = """
# carmedia (круг 60): данные голосового движка из дампа настоящей машины, 1,2 ГБ, 2809 файлов.
# Без них процесс синтеза речи падает в цикле на отсутствующем
# /vendor/etc/voice/ssai/tts/acoustic_model/tokens.txt, а помощник не поднимается целиком.
PRODUCT_COPY_FILES += $(foreach f,$(shell find $(LIXIANG_DIR)/etc/voice -type f 2>/dev/null),\\
    $(f):$(TARGET_COPY_OUT_VENDOR)/etc/voice/$(patsubst $(LIXIANG_DIR)/etc/voice/%,%,$(f)))
"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not BOARD.is_file():
        fail("не найден " + str(BOARD))
    if not MK.is_file():
        fail("не найден " + str(MK))
    if not VOICE.is_dir():
        fail("нет " + str(VOICE) + " — сначала залей данные голосового движка на сервер")

    n = sum(1 for _ in VOICE.rglob("*") if _.is_file())
    if n < 2000:
        fail("в " + str(VOICE) + " только " + str(n) + " файлов, ожидалось около 2809: заливка не закончилась?")
    print("файлов голосового движка на месте: " + str(n))

    b = BOARD.read_text(encoding="utf-8")
    if "круг 60" in b:
        print("BoardConfig.mk: разметка уже поднята, пропускаю")
    elif OLD_SIZES not in b:
        fail("BoardConfig.mk: не нашёл прежние размеры разделов")
    else:
        BOARD.write_text(b.replace(OLD_SIZES, NEW_SIZES, 1), encoding="utf-8")
        print("BoardConfig.mk: super поднят с 6 до 8 ГБ")

    m = MK.read_text(encoding="utf-8")
    if "etc/voice" in m:
        print("carmedia_car_arm64.mk: правило копирования уже есть, пропускаю")
    else:
        MK.write_text(m.rstrip("\n") + "\n" + COPY_BLOCK, encoding="utf-8")
        print("carmedia_car_arm64.mk: добавлено копирование /vendor/etc/voice")

    print()
    print("Проверка после сборки:")
    print("  ls /vendor/etc/voice/ssai/tts/acoustic_model/tokens.txt должен существовать в госте;")
    print("  в логе НЕ должно быть DecoderFatalError и падений com.chehejia.car.voice:tts.")


if __name__ == "__main__":
    main()
