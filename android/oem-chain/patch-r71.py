#!/usr/bin/env python3
# Круг 71. Голосовой помощник: снять три упора, из-за которых он вообще не поднимается.
#
# СИМПТОМ. Процесс com.chehejia.car.voice перезапускается каждые 3 секунды, десять раз за
# полминуты (pid 20751, 21018, 21203, 21408, 21597, 21856, 22050, 22271, 22539, 22726 - все
# оборвались на одной и той же строке). То есть это не "два падения в системе", а непрерывная
# петля перезапуска.
#
# УПОР 1: ключевые слова, второй уровень (KWS L2).
#   I SSAI_WakeupProcessor: WakeupProcessor::init /vendor/etc/voice/ssai/kws/distributed_mic,
#     conf/config.l1.main.arm16.json, conf/config.l1.global.arm16.json, conf/config.l2.cdsp.json
#   I LISART_LOG: [Lisa::init] json file begin 000 ! json:.../model/kws.conformer.dsp.int8.20241008.json
#   E AsrDecoder(v1.4.5): ERROR (AsrDecoderContextImpl():src/asr-decoder.cc:280)
#     Execution failed [-2]: [infer_->init(...)] LisaRT error
#   F libc: Fatal signal 6 (SIGABRT) ... (hejia.car.voice)
#
# УПОР 2: распознавание речи (offline ASR).
#   I asr_decoder_creater.h: Before init, model: /vendor/etc/voice/ssai/asr/,
#     conf: conf/config.feat+infer.cpu.json
#   I LISART_LOG: runtime: cpu
#   E LISART_LOG: [ERROR] invalid lib handle:1
#   E AsrDecoder(v1.4.5): ERROR (Zipformer():src/zipformer.h:83) Execution failed [-2]:
#     [encoder_->init(...)] LisaRT error
#
# ПРИЧИНА УПОРОВ 1 и 2. Имя файла настроек движок склеивает из строки в libssai_speech.so
# ("conf/config.l2." видно в strings) и значения runtime_type из /vendor/etc/voice/ssai/sdk/config.json.
# Там три места просят Hexagon-ускоритель Qualcomm, которого в эмуляторе нет:
#   /speech/kws/runtime_type_l2 = cdsp
#   /speech/carplay_kws/runtime_type_l2 = cdsp
#   /speech/offline_asr/runtime_type = cdsp
# LisaRT под каждый runtime подгружает свою библиотеку (в libssai_lisa.so лежат имена
# liblisa_arm.so, liblisa_arm16.so, liblisa_cdsp.so, liblisa_cpu.so, liblisa_qnn.so).
# В образе живой машины и в самом ChjVoiceService.apk есть liblisa_arm.so и liblisa_arm16.so,
# а liblisa_cdsp.so тянет за собой libcdsprpc.so, которой в эмуляторе нет:
#   E LISART_LOG: [LibManager::load] dlopen open failed [liblisa_cdsp.so]:
#     dlopen failed: library "libcdsprpc.so" not found
# Отдельная засада: liblisa_cpu.so НЕ существует нигде - ни в apk, ни в дампах машины
#   E LISART_LOG: [LibManager::load] dlopen open failed [liblisa_cpu.so]:
#     dlopen failed: library "liblisa_cpu.so" not found
# то есть "cpu" как runtime не работает в принципе, работает только "arm" и "arm16".
#
# ПОЧЕМУ ПРАВКА ИМЕННО ТАКАЯ.
#   KWS L2: рядом с config.l2.cdsp.json лежат готовые config.l2.arm.json и config.l2.cpu.json,
#     и модели под них (kws.conformer.arm.20241008.json + kws.conformer.20241008.bin) уже в образе.
#     Ставим "arm": соседний обработчик area уже ходит через config.area.arm.json и работает.
#   Offline ASR: вариантов файла настроек всего два, config.feat+infer.cpu.json и .cdsp.json,
#     варианта .arm.json нет, поэтому имя оставляем "cpu" (иначе движок будет искать
#     несуществующий conf/config.feat+infer.arm.json), а сам runtime меняем внутри модели:
#     в zip_former.encoder.lisart.cpu.json заголовок "runtime": "cpu" -> "arm".
#     Файл при этом называется .cpu.json, но описывает arm-движок; трогать имя нельзя,
#     на него ссылается conf/config.feat+infer.cpu.json.
#
# ПРОВЕРЕНО ЖИВЬЁМ (без сборки, подменой файлов через mount -o bind на emulator-5554,
# после проверки монтирования сняты, md5 файлов вернулся к исходному f0a4dc69...):
#   I SSAI_WakeupProcessor: WakeupProcessor::init ... conf/config.l2.arm.json
#   I LISART_LOG: [Lisa::init] json file begin ... kws.conformer.arm.20241008.json
#   I LISART_LOG: [Lisa::init] json file end 000 !        <- KWS L2 поднялся
#   I LISART_LOG: runtime: arm / [Engine::init] 000 / [Engine::init] 111
#   I SSAI_OfflineAsrGroup: OfflineAsrGroup::CreateInfer context success
#   I SSAI_OfflineAsrGroup: OfflineAsrGroup::init success   <- распознавание поднялось
#   I SSAI_SpeechEngine: TryAddProcessor: ...VadInitConfig / AudioKwsInitConfig / SvInitConfig /
#     AsrInitConfig                                         <- все обработчики движка встали
#   плюс поднялось понимание речи: [Lisa::init] ... nlu/domain_classification/bert_domain.json,
#   runtime arm16, Engine::init 111.
#   SIGABRT из движка пропал полностью.
#
# УПОР 3 (вскрылся только после первых двух, раньше был закрыт падением движка):
#   E AndroidRuntime: FATAL EXCEPTION: DefaultDispatcher-worker-1
#   E AndroidRuntime: Process: com.chehejia.car.voice
#   E AndroidRuntime: java.lang.NoClassDefFoundError: Failed resolution of:
#     Lcom/lixiang/camera/LiCameraEventCallbacks;
#   E AndroidRuntime:   at ...captureservice.beimpl.AcousticBackendProxy.initVisionWakeup(:1292)
#   E AndroidRuntime:   at ...captureservice.CaptureServiceController.getInstance(:33)
#   E AndroidRuntime:   at com.chehejia.car.voice.VoiceApp.initGlobalEngines(VoiceApp.java:445)
#   E AndroidRuntime: Caused by: java.lang.ClassNotFoundException: com.lixiang.camera.LiCameraEventCallbacks
#   (dumpsys activity exit-info com.chehejia.car.voice: reason=4 (APP CRASH(EXCEPTION)))
#
# ПРИЧИНА УПОРА 3. Классы com.lixiang.camera.* лежат в /system/framework/libLiSDKCamera.jar
# настоящей машины (40 974 байта, 40 классов, среди них Lcom/lixiang/camera/LiCameraEventCallbacks;),
# и на машине этот jar в boot classpath: рядом лежит boot-libLiSDKCamera.vdex. Приложение зовёт
# эти классы без uses-library (в его AndroidManifest.xml объявлены только effect-lib,
# lixiang-framework и com.lixiang.lass.framework), значит и у нас jar нужен именно в boot classpath.
# Делаем как с librtidds и libomsclient в кругах 51 и 56: dex_import в Android.bp плюс ОБЕ строки
# PRODUCT_PACKAGES и PRODUCT_BOOT_JARS (без первой файл не установится в /system/framework,
# а BOOTCLASSPATH ссылается именно на файл).
# Разбор кода показывает, что дальше по пути ничего лишнего не подгружается: конструктор
# VisionWakeupManager зовёт RgbVisionCameraManager.getInstance, тот заводит HandlerThread и
# машину состояний, к службе камеры никто на этом шаге не обращается.
#
# ЧЕГО ЭТА ПРАВКА НЕ ДОКАЗЫВАЕТ. Упор 3 без сборки проверить нечем: boot classpath задаётся при
# загрузке, подменой файла его не поменять. Синтез речи и произнесение фразы тоже не проверены:
# процесс синтеза com.chehejia.car.voice:tts жив и ошибок TTSDecoder в логе нет, но его дёргает
# главный процесс, который пока падает. Проверять после сборки.
#
# РАЗМЕР. Прибавка 40 974 байта (один jar). Файлы настроек правятся на месте, размер не меняется.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
LIX = ROOT / "device/carmedia/lixiang"
SDK_CONF = LIX / "etc/voice/ssai/sdk/config.json"
ASR_MODEL = LIX / "etc/voice/ssai/asr/model/zip_former.encoder.lisart.cpu.json"
BP = LIX / "Android.bp"
MK = LIX / "carmedia_car_arm64.mk"
JAR = LIX / "framework/libLiSDKCamera.jar"

L2_OLD = '"runtime_type_l2": "cdsp"'
L2_NEW = '"runtime_type_l2": "arm"'
ASR_OLD = '"runtime_type": "cdsp"'
ASR_NEW = '"runtime_type": "cpu"'
RT_OLD = '"runtime": "cpu"'
RT_NEW = '"runtime": "arm"'

BP_ANCHOR = """dex_import {
    name: "lixiang-compat",
    jars: ["framework/lixiang-compat.jar"],
}"""

BP_ADDED = """

// carmedia (круг 71): SDK камер салона Lixiang, 40 классов com.lixiang.camera.*, вытащено из
// /system/framework/libLiSDKCamera.jar настоящей машины. Голосовой помощник при запуске зовёт
// AcousticBackendProxy.initVisionWakeup и падает на
// NoClassDefFoundError Lcom/lixiang/camera/LiCameraEventCallbacks;, перезапускаясь по кругу.
// В boot classpath, потому что приложение зовёт эти классы без uses-library, как и на машине
// (там рядом с jar лежит boot-libLiSDKCamera.vdex).
dex_import {
    name: "libLiSDKCamera",
    jars: ["framework/libLiSDKCamera.jar"],
}"""

MK_ANCHOR = """PRODUCT_PACKAGES += librtidds
PRODUCT_BOOT_JARS += librtidds"""

MK_ADDED = """
# carmedia (круг 71): см. Android.bp, модуль libLiSDKCamera. Классы com.lixiang.camera.*, без них
# голосовой помощник падает на NoClassDefFoundError LiCameraEventCallbacks в initVisionWakeup
# и перезапускается каждые 3 секунды. Нужны ОБЕ строки, как и для librtidds.
PRODUCT_PACKAGES += libLiSDKCamera
PRODUCT_BOOT_JARS += libLiSDKCamera"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def patch_sdk_conf():
    if not SDK_CONF.is_file():
        fail("не найден " + str(SDK_CONF) + " (данные голосового движка круга 60 не залиты?)")
    src = SDK_CONF.read_text(encoding="utf-8")
    n_l2 = src.count(L2_OLD)
    n_asr = src.count(ASR_OLD)
    if n_l2 == 0 and n_asr == 0:
        if src.count(L2_NEW) == 2 and src.count(ASR_NEW) == 1:
            print("config.json: runtime_type уже переставлены, пропускаю")
            return False
        fail("config.json: cdsp нет, но и ожидаемых arm/cpu нет - файл изменён кем-то ещё, "
             "разберись руками")
    if n_l2 != 2 or n_asr != 1:
        fail("config.json: ожидал ровно 2 строки %s и 1 строку %s, нашёл %d и %d - "
             "файл не тот, ничего не меняю" % (L2_OLD, ASR_OLD, n_l2, n_asr))
    out = src.replace(L2_OLD, L2_NEW).replace(ASR_OLD, ASR_NEW)
    if "cdsp" in out:
        fail("config.json: после замены остался cdsp, останавливаюсь")
    SDK_CONF.write_text(out, encoding="utf-8")
    print("config.json: kws.runtime_type_l2 и carplay_kws.runtime_type_l2 cdsp -> arm, "
          "offline_asr.runtime_type cdsp -> cpu")
    return True


def patch_asr_model():
    if not ASR_MODEL.is_file():
        fail("не найден " + str(ASR_MODEL))
    src = ASR_MODEL.read_text(encoding="utf-8")
    n = src.count(RT_OLD)
    if n == 0:
        if src.count(RT_NEW) == 1:
            print("zip_former.encoder.lisart.cpu.json: runtime уже arm, пропускаю")
            return False
        fail("zip_former.encoder.lisart.cpu.json: не нашёл ни %s, ни %s" % (RT_OLD, RT_NEW))
    if n != 1:
        fail("zip_former.encoder.lisart.cpu.json: ожидал ровно одну строку %s, нашёл %d" % (RT_OLD, n))
    ASR_MODEL.write_text(src.replace(RT_OLD, RT_NEW, 1), encoding="utf-8")
    print("zip_former.encoder.lisart.cpu.json: runtime cpu -> arm "
          "(liblisa_cpu.so не существует, liblisa_arm.so есть)")
    return True


def patch_bp():
    if not BP.is_file():
        fail("не найден " + str(BP))
    src = BP.read_text(encoding="utf-8")
    if "libLiSDKCamera" in src:
        print("Android.bp: модуль libLiSDKCamera уже есть, пропускаю")
        return False
    if BP_ANCHOR not in src:
        fail("Android.bp: не нашёл блок dex_import lixiang-compat, некуда вставлять")
    BP.write_text(src.replace(BP_ANCHOR, BP_ANCHOR + BP_ADDED, 1), encoding="utf-8")
    print("Android.bp: добавлен dex_import libLiSDKCamera")
    return True


def patch_mk():
    if not MK.is_file():
        fail("не найден " + str(MK))
    src = MK.read_text(encoding="utf-8")
    if "libLiSDKCamera" in src:
        print("carmedia_car_arm64.mk: libLiSDKCamera уже есть, пропускаю")
        return False
    if MK_ANCHOR not in src:
        fail("carmedia_car_arm64.mk: не нашёл пару строк librtidds, некуда вставлять")
    MK.write_text(src.replace(MK_ANCHOR, MK_ANCHOR + MK_ADDED, 1), encoding="utf-8")
    print("carmedia_car_arm64.mk: добавлены PRODUCT_PACKAGES и PRODUCT_BOOT_JARS для libLiSDKCamera")
    return True


def main():
    if not JAR.is_file():
        fail("не найден " + str(JAR) + " - залей libLiSDKCamera.jar из дампа машины "
             "(system/framework/libLiSDKCamera.jar, 40974 байта)")
    size = JAR.stat().st_size
    if size != 40974:
        fail("libLiSDKCamera.jar весит %d байт вместо 40974 - залит не тот файл" % size)
    changed = False
    for step in (patch_sdk_conf, patch_asr_model, patch_bp, patch_mk):
        changed = step() or changed
    print("готово" if changed else "всё уже было применено, дерево не тронуто")


if __name__ == "__main__":
    main()
