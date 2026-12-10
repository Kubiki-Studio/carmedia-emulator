#!/usr/bin/env python3
# Круг 56. Шина данных DDS для рендерера трёхмерной машины.
#
# После круга 55 (метод CarKeyManager.setCallbackLooper) ChjEid прошёл дальше и упёрся в следующее:
#
#   FATAL EXCEPTION
#   Process: com.lixiang.eid
#   java.lang.ExceptionInInitializerError
#     at com.liauto.dds.supporter.MapappDDSNode.setQosProfiles(MapappDDSNode.java:34)
#     at com.liauto.dds.supporter.MapappDDSNode.<init>(MapappDDSNode.java:51)
#     at com.lixiang.eid.reborn.repo.DDSRepo.initAction$lambda$1(DDSRepo.kt:259)
#   Caused by: java.lang.IllegalStateException:
#     Class com.rti.dds.domain.DomainParticipantFactoryImpl not found on class path
#     at com.rti.dds.domain.DomainParticipantFactory.create_singletonI
#
# RTI Connext DDS это промышленная шина, через которую машина раздаёт данные. В нашем образе уже
# лежат её НАТИВНЫЕ библиотеки (проверено в госте: /system/lib64/libnddsc.so, libnddscore.so,
# libnddsjava.so, librticonnextmsgc.so - их копирует правило PRODUCT_COPY_FILES для lib64/car/*.so).
# Не хватало только java-части: Lixiang встроила её прямо в свой framework.jar, а у нас её нет.
# В самом ChjEid.apk класса тоже нет (проверено: 0 вхождений DomainParticipantFactoryImpl).
#
# КАК СОБРАН librtidds.jar. Классы вытащены из framework.jar настоящей машины
# (~/Desktop/car-inventory/car-harvest-20260907-130931/pull/system/framework/framework.jar,
# все com.rti.* лежат в classes4.dex) своей программой на dexlib2:
#   playground/lixiang/aosp/tools/ExtractRti.java
# Взято 657 классов с префиксом Lcom/rti/, записано в один classes.dex через DexPool,
# упаковано в jar. Размер 297 662 байта.
#
# Подключается ровно как libomsclient в круге 51: dex_import плюс ОБЕ строки
# PRODUCT_PACKAGES и PRODUCT_BOOT_JARS. Только boot jar недостаточно: классы попадут в загрузочный
# образ, но сам файл в /system/framework не установится, а BOOTCLASSPATH ссылается на файл.
# В boot classpath он нужен потому, что приложение зовёт эти классы без uses-library, как и на машине.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
DEV = ROOT / "device/carmedia/lixiang"
BP = DEV / "Android.bp"
MK = DEV / "carmedia_car_arm64.mk"
JAR = DEV / "framework/librtidds.jar"

BP_BLOCK = """
// carmedia (круг 56): java-часть шины RTI Connext DDS, 657 классов com.rti.*, вытащено из
// framework.jar настоящей машины. Нативные библиотеки DDS в образе уже есть. Без этой библиотеки
// рендерер трёхмерной машины ChjEid падает на DomainParticipantFactoryImpl not found on class path.
// В boot classpath, потому что приложения зовут эти классы без uses-library, как и на машине.
dex_import {
    name: "librtidds",
    jars: ["framework/librtidds.jar"],
}
"""

MK_BLOCK = """
# carmedia (круг 56): см. Android.bp, модуль librtidds. Нужны ОБЕ строки: без PRODUCT_PACKAGES
# файл не установится в /system/framework, а BOOTCLASSPATH ссылается именно на файл.
PRODUCT_PACKAGES += librtidds
PRODUCT_BOOT_JARS += librtidds
"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not JAR.exists():
        fail("нет " + str(JAR) + " - собери его через tools/ExtractRti.java и залей на сервер")
    if not BP.is_file() or not MK.is_file():
        fail("не нахожу " + str(BP) + " или " + str(MK))

    bp = BP.read_text(encoding="utf-8")
    if "librtidds" in bp:
        print("Android.bp: модуль уже есть, пропускаю")
    else:
        anchor = 'dex_import {\n    name: "libomsclient",'
        if anchor not in bp:
            fail("в Android.bp не нашёл образец dex_import libomsclient")
        BP.write_text(bp.replace(anchor, BP_BLOCK.lstrip("\n") + "\n" + anchor, 1), encoding="utf-8")
        print("Android.bp: добавлен dex_import librtidds")

    mk = MK.read_text(encoding="utf-8")
    if "librtidds" in mk:
        print("carmedia_car_arm64.mk: уже прописан, пропускаю")
    else:
        anchor = "PRODUCT_BOOT_JARS += libomsclient"
        if anchor not in mk:
            fail("в carmedia_car_arm64.mk не нашёл строку PRODUCT_BOOT_JARS += libomsclient")
        MK.write_text(mk.replace(anchor, anchor + "\n" + MK_BLOCK.strip("\n"), 1), encoding="utf-8")
        print("carmedia_car_arm64.mk: добавлены PRODUCT_PACKAGES и PRODUCT_BOOT_JARS для librtidds")

    print()
    print("Проверка после сборки:")
    print("  ls /system/framework/librtidds.jar  должен существовать в образе;")
    print("  в логе НЕ должно быть DomainParticipantFactoryImpl not found;")
    print("  процесс com.lixiang.eid должен пережить DDSRepo.initAction.")


if __name__ == "__main__":
    main()
