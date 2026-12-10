#!/usr/bin/env python3
# carmedia (круг 96): в образе нет ни одного декодера, звуки касаний и музыка молчат.
#
# Что видно на эмуляторе. Системные звуки касаний не грузятся: в dumpsys audio, раздел SoundEffects,
#   effects loading started
#   effects unloading started        (через 15 секунд, таймаут загрузки, "completed" так и нет)
# а поток AS.SfxWorker висит, вызовы playSoundEffect копятся в его очереди и не исполняются. Одновременно
# в логе init раз в секунду:
#   Control message: Could not find 'android.hardware.media.omx@1.0::IOmxStore/default' for ctl.interface_start
# SoundPool декодирует ogg через MediaCodecList, а тот первым делом зовёт IOmxStore::getService().
#
# Почему нет службы. android.hardware.media.omx@1.0-service (frameworks/av/services/mediacodec/Android.bp)
# собирается только 32-битной: compile_multilib: "32", так же и программные OMX-кодеки
# (libstagefright_softomx-defaults). Наш продукт только 64-битный (core_64_bit_only.mk, Apple Silicon не
# исполняет 32-битный ARM), поэтому модуль из base_vendor.mk молча не попадает в образ. А
# device/generic/goldfish/manifest.xml его объявляет, и hwservicemanager ждёт объявленный HAL вечно.
# Вдобавок goldfish в init.ranchu.rc ставит debug.stagefright.ccodec 0, то есть прячет кодеки Codec 2.0
# (служба media.swcodec работает, IComponentStore/software зарегистрирован, но список его не видит).
# Получается, что кодеков нет совсем, а любой, кто строит их список, виснет.
#
# Что делаем, три правки:
#   1. manifest.xml goldfish: убираем android.hardware.media.omx. В матрице совместимости он
#      optional="true", проверка VINTF это пропускает. getService для необъявленного HAL сразу отдаёт null.
#   2. init.ranchu.rc: debug.stagefright.ccodec 4 вместо 0, все программные кодеки c2.android.* из
#      media.swcodec доступны. Goldfish выключал их из-за ION (b/143473631), у ядра 5.4 эмулятора /dev/ion
#      есть. Переопределение через ядро (-qemu -append qemu.media.ccodec=N) по-прежнему работает второй
#      строкой setprop. Если с видео будут проблемы, осторожный вариант: 1 (сначала звуковые c2).
#   3. MediaCodecList.cpp: построитель, который вернул ошибку, пропускаем, а не обрываем весь список.
#      Иначе OmxInfoBuilder (он идёт первым) без IOmxStore отдаёт NO_INIT, цикл делает break, и
#      построитель Codec 2.0 не вызывается вовсе. OmxInfoBuilder выходит с NO_INIT до того, как что-то
#      записал, поэтому пропуск ничего не портит.
# Громкость шин отдельно, в patch-r96b-audio-gain.py.
#
# Применение: python3 patch-r96-audio.py /build/aosp

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
MARK = "carmedia (круг 96)"

MANIFEST_OLD = """    <hal format="hidl">
        <name>android.hardware.media.omx</name>
        <transport>hwbinder</transport>
        <version>1.0</version>
        <interface>
            <name>IOmx</name>
            <instance>default</instance>
        </interface>
        <interface>
            <name>IOmxStore</name>
            <instance>default</instance>
        </interface>
    </hal>
"""
MANIFEST_NEW = """    <!-- carmedia (круг 96): android.hardware.media.omx (IOmx, IOmxStore) убран. Служба
         android.hardware.media.omx@1.0-service собирается только 32-битной, а продукт carmedia только
         64-битный, поэтому в образ она не попадает. Объявленный, но не запущенный HAL вешал всех, кто
         строит список кодеков (SoundPool, MediaPlayer). Кодеки даёт Codec 2.0 из media.swcodec. -->
"""

RC_OLD = """    setprop debug.stagefright.ccodec 0
"""
RC_NEW = """    # carmedia (круг 96): 4 вместо 0. OMX-службы в 64-битном образе нет, без Codec 2.0 кодеков нет вовсе.
    setprop debug.stagefright.ccodec 4
"""

MCL_OLD = """    for (MediaCodecListBuilderBase *builder : builders) {
        if (builder == nullptr) {
            ALOGD("ignored a null builder");
            continue;
        }
        mInitCheck = builder->buildMediaCodecList(&writer);
        if (mInitCheck != OK) {
            break;
        }
    }
"""
MCL_NEW = """    // carmedia (круг 96): построитель с ошибкой пропускаем, а не обрываем список. В 64-битном образе
    // эмулятора нет IOmxStore, OmxInfoBuilder отдаёт NO_INIT, и раньше из-за break не вызывался
    // построитель Codec 2.0, то есть кодеков не было вовсе. Список годен, если сработал хоть один.
    bool anyBuilderOk = false;
    status_t lastBuilderErr = NO_INIT;
    for (MediaCodecListBuilderBase *builder : builders) {
        if (builder == nullptr) {
            ALOGD("ignored a null builder");
            continue;
        }
        status_t builderErr = builder->buildMediaCodecList(&writer);
        if (builderErr != OK) {
            ALOGW("ignored failed builder (%d)", builderErr);
            lastBuilderErr = builderErr;
            continue;
        }
        anyBuilderOk = true;
    }
    mInitCheck = anyBuilderOk ? OK : lastBuilderErr;
"""

EDITS = [
    ("device/generic/goldfish/manifest.xml", [("hal android.hardware.media.omx", MANIFEST_OLD, MANIFEST_NEW)]),
    ("device/generic/goldfish/init.ranchu.rc", [("setprop debug.stagefright.ccodec 0", RC_OLD, RC_NEW)]),
    ("frameworks/av/media/libstagefright/MediaCodecList.cpp", [("цикл по builders", MCL_OLD, MCL_NEW)]),
]


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def plan(rel, edits):
    path = ROOT / rel
    if not path.is_file():
        fail("не найден " + str(path))
    src = path.read_text(encoding="utf-8")
    if MARK in src:
        return path, None
    for name, old, _ in edits:
        n = src.count(old)
        if n != 1:
            fail("%s: якорь «%s» найден %d раз, нужен ровно один" % (rel, name, n))
    for _, old, new in edits:
        src = src.replace(old, new, 1)
    return path, src


def main():
    # Сначала проверяем все файлы, потом пишем: правка не должна примениться наполовину.
    results = [(rel,) + plan(rel, edits) for rel, edits in EDITS]
    for rel, path, src in results:
        if src is None:
            print(rel + ": уже исправлен, пропускаю")
        else:
            path.write_text(src, encoding="utf-8")
            print(rel + ": исправлен")
    print()
    print("Проверка после сборки (adb -s emulator-5554 shell ...):")
    print("  getprop debug.stagefright.ccodec                      -> 4")
    print("  logcat -d | grep -c 'Could not find.*media.omx'       -> 0")
    print("  dumpsys audio | grep -A3 'Sound Effects Loading'      -> 'effects loading completed'")
    print("  dumpsys audio | grep 'Total messages'                 -> очередь SfxHandler пустая")
    print("  service call audio 41 i32 0   (playSoundEffect, щелчок)")
    print("  dumpsys media.audio_flinger | grep -B30 'address: BUS01' | grep 'Total writes' -> больше нуля")
    print("  logcat -d | grep 'pcm_open(out) failed'               -> пусто")


if __name__ == "__main__":
    main()
