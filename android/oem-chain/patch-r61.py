#!/usr/bin/env python3
# Круг 61. Производитель машины: снимает лицензионную проверку, которая убивала рендерер.
#
# ЧТО ОКАЗАЛОСЬ НА САМОМ ДЕЛЕ. Мы полдня считали, что трёхмерная машина не рисуется из-за графики
# (эмулятор даёт GLES 3.0, а приложению нужен 3.1). Это НЕВЕРНО. Графика к моменту падения уже
# поднята: Unity получил контекст GLES 3.0, eglMakeCurrent прошёл на двух потоках, поток
# UnityGfxDeviceWorker жив. Приложение убивает ЛИЦЕНЗИОННАЯ ПРОВЕРКА.
#
# Механизм, пойман по отчёту о падении и подтверждён независимо проверяющим агентом вживую:
#   tombstone, поток t_work, кадр #01:
#     /system/priv-app/ChjEid/ChjEid.apk!libssai_jni.so (Java_com_li_ssai_edge_Platform_check+216)
#     -> abort() из libc
#   java-цепочка: VoiceReportRepo.initAction -> EngineFactory.init -> GlobalConfig.config
#     -> com.li.ssai.edge.Platform.collectPlatformInfoAndCheck -> native check(String)
#   Platform.collectPlatformInfoAndCheck кладёт android.os.Build.MANUFACTURER и список установленных
#   пакетов com.lixiang.* в JSON и отдаёт в нативную li::ssai::edge::platform::check
#   (экспорт из libssai_common.so). Та сравнивает поле manufacturer: длина 7 -> memcmp "LI_AUTO",
#   длина 13 -> memcmp "LEADING_IDEAL". Ничего другого не принимается.
#   В логе дословно:
#     I SSAI_JNI: SSAI SDK platform check: {"manufacturer":"unknown","packageList":[...]}
#     D SSAI_Platform: manufacturer is not right: unknown
#     I SSAI_JNI: SSAI SDK platform check fail abort
#   Вторая ветка проверки (наличие хотя бы одного пакета com.lixiang.*) у нас проходит: их 20.
#   Единственное падающее условие - производитель.
#
# ЧТО В ОБРАЗЕ СЕЙЧАС И ЧТО В МАШИНЕ:
#   у нас:    ro.product.manufacturer = unknown, ro.product.system.manufacturer = Android,
#             остальные разделы unknown
#   в машине: ro.product.manufacturer = LI_AUTO и то же самое во ВСЕХ разделах
#             (odm, product, system, system_ext, vendor)
#
# ЛЕЧЕНИЕ: выставить PRODUCT_MANUFACTURER, из него сборка делает ro.product.<раздел>.manufacturer,
# а init собирает из них ro.product.manufacturer. Заодно приводим марку к машинной: PRODUCT_BRAND
# сейчас "Android", в машине "LI_AUTO". Модель оставляем свою, она описательная и ни на что не влияет.
#
# ПОБОЧНАЯ ПОЛЬЗА: этой же проверкой пользуется голосовой движок SSAI (отсюда и имя libssai_*),
# так что правка нужна и ему, а не только рендереру машины.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"

OLD = 'PRODUCT_BRAND := Android'

NEW = """# carmedia (круг 61): производитель должен быть ровно LI_AUTO.
# Нативная проверка li::ssai::edge::platform::check в libssai_common.so принимает только
# "LI_AUTO" или "LEADING_IDEAL" и при любом другом значении вызывает abort(). Из-за этого
# рендерер трёхмерной машины com.lixiang.eid падал в цикле каждые две секунды, а карточка в левой
# панели вечно показывала Loading. В настоящей машине LI_AUTO стоит во всех разделах.
PRODUCT_MANUFACTURER := LI_AUTO
PRODUCT_BRAND := LI_AUTO"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not MK.is_file():
        fail("не найден " + str(MK))
    src = MK.read_text(encoding="utf-8")

    if "PRODUCT_MANUFACTURER := LI_AUTO" in src:
        print("carmedia_car_arm64.mk: производитель уже выставлен, пропускаю")
        return
    if OLD not in src:
        fail("carmedia_car_arm64.mk: не нашёл строку PRODUCT_BRAND := Android")

    MK.write_text(src.replace(OLD, NEW, 1), encoding="utf-8")
    print("carmedia_car_arm64.mk: PRODUCT_MANUFACTURER = LI_AUTO, PRODUCT_BRAND = LI_AUTO")
    print()
    print("Проверка после сборки:")
    print("  adb shell getprop ro.product.manufacturer  -> LI_AUTO")
    print("  в логе НЕ должно быть 'manufacturer is not right' и падений com.lixiang.eid;")
    print("  карточка в левой панели должна уйти с надписи Loading.")


if __name__ == "__main__":
    main()
