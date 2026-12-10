#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Круг 79. com.lixiang.datacollection падает в цикле: не может опубликовать свою службу.

СИМПТОМ (снят с живой системы, adb logcat -b crash, эмулятор emulator-5554, 10.09 06:17-06:18,
за окно наблюдения около десяти падений подряд, каждые ~20 секунд):

    E AndroidRuntime: FATAL EXCEPTION: main
    E AndroidRuntime: Process: com.lixiang.datacollection, PID: 8788
    E AndroidRuntime: java.lang.RuntimeException: Unable to create service
        com.lixiang.datacollection.service.DataCollectionService: java.lang.SecurityException:
    E AndroidRuntime:   at android.os.IServiceManager$Stub$Proxy.addService(IServiceManager.java:380)
    E AndroidRuntime:   at android.os.ServiceManagerProxy.addService(ServiceManagerNative.java:72)
    E AndroidRuntime:   at android.os.ServiceManager.addService(ServiceManager.java:197)
    E AndroidRuntime:   at android.os.ServiceManager.addService(ServiceManager.java:166)
    E AndroidRuntime:   at com.lixiang.datacollection.service.DataCollectionService.onCreate(...:345)

Рядом в логе (denial снят ровно на том же вызове, того же pid):

    E SELinux : avc:  denied  { add } for pid=8788 uid=1000 name=chj.binder.datacollection
        scontext=u:r:system_app:s0 tcontext=u:object_r:default_android_service:s0
        tclass=service_manager permissive=0

ПРИЧИНА. DataCollectionService.onCreate() публикует себя в ServiceManager под именем
"chj.binder.datacollection". Это имя не описано в sepolicy AOSP, поэтому service_manager
относит его к типу по умолчанию default_android_service, а системным приложениям (домен
system_app, сюда попадает и DataCollection - оно priv-app, работает от uid 1000, это видно
и в самом avc: uid=1000) добавлять службы этого типа нельзя. addService возвращает
SecurityException без текста, ActivityThread.handleCreateService оборачивает её в
RuntimeException и валит процесс. DataCollection - persistent-процесс (ActivityManager в логе:
"Re-adding persistent process"), поэтому падение зацикливается.

Дублирующий (не фатальный) denial в том же окне, не по адресной книге service_manager, а на
запись в корень /data - к этому падению отношения не имеет (это WARN, процесс после него жил
дальше вплоть до строки 345, значит фатальным был именно addService):

    avc: denied { write } for name="/" dev="vdc" tcontext=u:object_r:system_data_root_file:s0
        tclass=dir scontext=u:r:system_app:s0

Эту вторую придирку не трогаю: нет доказательств, что она валит процесс, а не просто шумит
(IOException где-то внутри LiStorageServiceUtil, судя по W ContextImpl рядом). Если после сборки
она всё ещё будет в логе и найдётся её собственный симптом - разбирать отдельным кругом.

ПРОВЕРЕНО: приложение реально просит только ОДНО имя службы. В его дексах (classes.dex,
classes2.dex вытащенных из /system/priv-app/DataCollection/DataCollection.apk) строка
"chj.binder.datacollection" встречается один раз, других имён вида "chj.binder.*" нет:
    strings classes.dex classes2.dex | grep -i "chj.binder" -> ровно одна строка.
Из этого не следует, что службу никто, кроме самого DataCollection, не ищет (find никаких
других процессов я не видел - avc на find просто ещё ни разу не было, потому что add ни разу
не проходил). find добавляю тем же приложениям, что и add, по образцу уже работающего
device/carmedia/lixiang/limesh/sepolicy (там car_emulator_service тоже даётся паре add+find
одним правилом на system_app) - это симметрично и не расширяет круг сверх уже одобренного
паттерна, но отдельно от add не доказано логом, честно об этом пишу.

РЕШЕНИЕ. Заводим новый тип службы в sepolicy и разрешаем system_app публиковать и находить её,
точно так же, как уже сделано для car_emulator_service. Новый каталог
device/carmedia/lixiang/sepolicy (не внутри limesh - служба telemetрии к mesh-мосту отношения
не имеет) подключается через BOARD_SEPOLICY_DIRS в BoardConfig.mk рядом с уже существующей
записью на limesh/sepolicy.

ПРОВЕРКА ПОСЛЕ СБОРКИ:
  - в логе НЕТ "Unable to create service com.lixiang.datacollection...DataCollectionService";
  - НЕТ avc: denied { add } ... name=chj.binder.datacollection;
  - adb shell service list | grep chj.binder.datacollection - служба видна;
  - adb logcat -b crash за несколько минут не содержит com.lixiang.datacollection вовсе.

Идемпотентно: повторный запуск ничего не портит, файлы проверяются на совпадение содержимого
перед перезаписью. Если якорь в BoardConfig.mk не найден, скрипт честно останавливается и
BoardConfig.mk не трогает.

Запуск: python3 patch-r79.py /build/aosp
"""

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")

BOARD = ROOT / "device/carmedia/emulator64_arm64/BoardConfig.mk"
SEPOLICY_DIR = ROOT / "device/carmedia/lixiang/sepolicy"

MARK = "круг 79"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


# ---------------------------------------------------------------- файлы sepolicy

SERVICE_TE = """# carmedia (круг 79): служба com.lixiang.datacollection.service.DataCollectionService
# публикует себя в ServiceManager под именем "chj.binder.datacollection". AOSP не знает такого
# имени, оно получает тип по умолчанию (default_android_service), на который у system_app нет
# прав - приложение падало в SecurityException и перезапускалось по кругу (persistent-процесс).
# Симптом: avc: denied { add } for ... name=chj.binder.datacollection scontext=u:r:system_app:s0
type datacollection_service, service_manager_type;
"""

SERVICE_CONTEXTS = """chj.binder.datacollection                 u:object_r:datacollection_service:s0
"""

SYSTEM_APP_TE = """# carmedia (круг 79): DataCollection работает как priv-app от system (uid 1000, домен
# system_app) и публикует свою службу телеметрии. add подтверждён логом (avc denied { add }),
# find даю по тому же правилу для симметрии с car_emulator_service (device/carmedia/lixiang/
# limesh/sepolicy/system_app.te) - отдельного denial на find в логе не было, потому что add ни
# разу не проходил.
allow system_app datacollection_service:service_manager { add find };
"""

SEPOLICY_FILES = {
    "service.te": SERVICE_TE,
    "service_contexts": SERVICE_CONTEXTS,
    "system_app.te": SYSTEM_APP_TE,
}


def write_sepolicy_files():
    SEPOLICY_DIR.mkdir(parents=True, exist_ok=True)
    for name, content in SEPOLICY_FILES.items():
        path = SEPOLICY_DIR / name
        if path.is_file():
            old = path.read_text(encoding="utf-8")
            if old == content:
                print("%s: уже на месте и совпадает, пропускаю" % name)
                continue
            fail("%s уже есть, но отличается от ожидаемого. Разберись руками, файл не "
                 "тронут: %s" % (name, path))
        path.write_text(content, encoding="utf-8")
        print("%s: создан (%d байт)" % (name, len(content.encode("utf-8"))))


# ---------------------------------------------------------------- BoardConfig.mk

BOARD_ANCHOR = (
    "# Правила для службы мок-машины CarEngine (см. device/carmedia/lixiang/limesh/sepolicy)\n"
    "BOARD_SEPOLICY_DIRS += device/carmedia/lixiang/limesh/sepolicy\n"
)

BOARD_ADDED = (
    "\n"
    "# carmedia (круг 79): DataCollection падал в цикле - не мог опубликовать свою службу\n"
    "# chj.binder.datacollection (см. device/carmedia/lixiang/sepolicy)\n"
    "BOARD_SEPOLICY_DIRS += device/carmedia/lixiang/sepolicy\n"
)


def patch_boardconfig():
    if not BOARD.is_file():
        fail("не найден " + str(BOARD))
    src = BOARD.read_text(encoding="utf-8")
    if "device/carmedia/lixiang/sepolicy" in src:
        print("BoardConfig.mk: запись уже добавлена, пропускаю")
        return
    if src.count(BOARD_ANCHOR) != 1:
        fail("BoardConfig.mk: не нашёл строку BOARD_SEPOLICY_DIRS на limesh/sepolicy в "
             "ожидаемом виде")
    BOARD.write_text(src.replace(BOARD_ANCHOR, BOARD_ANCHOR + BOARD_ADDED, 1), encoding="utf-8")
    print("BoardConfig.mk: добавлена запись BOARD_SEPOLICY_DIRS на lixiang/sepolicy")


def main():
    if not ROOT.is_dir():
        fail("не найдено дерево сборки: " + str(ROOT))
    write_sepolicy_files()
    patch_boardconfig()
    print()
    print("Новых файлов вне дерева сборки не требуется - все три файла sepolicy создаёт сам")
    print("этот скрипт. Проверить после сборки: adb logcat -b crash не содержит")
    print("com.lixiang.datacollection, adb shell service list видит chj.binder.datacollection.")


if __name__ == "__main__":
    main()
