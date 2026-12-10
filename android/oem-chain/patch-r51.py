#!/usr/bin/env python3
# Круг 51.
#
# Голосовой помощник com.chehejia.car.voice падал в цикле каждые четыре секунды:
#   FATAL EXCEPTION: DefaultDispatcher-worker-1
#   java.lang.NoClassDefFoundError: Failed resolution of:
#       Lcom/lixiang/omsclient/manager/OmsClientManager$OmsDataCallback;
#     at com.lixiang.vrc.vision.OmsEventManager.getInstance(OmsEventManager.java:60)
#     at com.lixiang.vrc.vision.component.VisionComponent.init(VisionComponent.java:24)
#     ...
#     at com.chehejia.car.voice.VoiceApp.initVrcProcess(VoiceApp.java:426)
# и ActivityManager тут же перезапускал службы. Отсюда же шёл поток лога: в пике до 2700 строк
# в секунду с тегами lidiag.DIAG, LiCarDiagManager, voice.car.CarManager.
#
# OMS это система наблюдения за салоном (камера водителя), голосовой помощник поднимает её в
# составе VisionComponent. Класс живёт в отдельной библиотеке /system/framework/libomsclient.jar
# (102 386 байт), она есть в дампе машины
#   ~/Desktop/car-inventory/car-harvest-20260907-130931/pull/system/framework/libomsclient.jar
# и в нашем образе её не было.
#
# Библиотека НЕ объявлена ни в одном permissions/*.xml машины, и голосовой помощник не просит её
# через uses-library (проверено: dumpsys package com.chehejia.car.voice показывает только
# effect-lib, com.lixiang.lass.framework и необязательную lixiang-framework). Значит на машине она
# лежит в boot classpath. Подключаем ровно тем же способом, что уже отработан на lixiang-compat и
# liauto-carengine: dex_import плюс PRODUCT_BOOT_JARS.
#
# Файл уже загружен на сервер сборки в device/carmedia/lixiang/framework/libomsclient.jar.

import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
DEV = ROOT / "device/carmedia/lixiang"
BP = DEV / "Android.bp"
MK = DEV / "carmedia_car_arm64.mk"
JAR = DEV / "framework/libomsclient.jar"

BP_BLOCK = """
// carmedia (круг 51): библиотека системы наблюдения за салоном. Её зовёт голосовой помощник через
// com.lixiang.vrc.vision.OmsEventManager и без неё падает в цикле, унося за собой поток лога.
// На машине она в boot classpath и приложения берут её без uses-library, поэтому не как shared library.
dex_import {
    name: "libomsclient",
    jars: ["framework/libomsclient.jar"],
}
"""

# Внимание: нужны ОБЕ строки, ровно как у lixiang-compat. Только PRODUCT_BOOT_JARS недостаточно:
# классы попадут в загрузочный образ (boot-libomsclient.art/.oat/.vdex соберутся), но сам jar
# в /system/framework НЕ установится, а BOOTCLASSPATH ссылается именно на файл.
MK_BLOCK = """
# carmedia (круг 51): см. Android.bp, модуль libomsclient. В boot classpath, иначе голосовой помощник
# падает на NoClassDefFoundError OmsClientManager$$OmsDataCallback и перезапускается каждые 4 секунды.
PRODUCT_PACKAGES += libomsclient
PRODUCT_BOOT_JARS += libomsclient
"""


def fail(msg):
    print(f"ОШИБКА: {msg}")
    sys.exit(1)


def main():
    if not JAR.exists():
        fail(f"нет {JAR} — загрузи libomsclient.jar из дампа машины")
    if not BP.exists() or not MK.exists():
        fail(f"не нахожу {BP} или {MK}")

    bp = BP.read_text(encoding="utf-8")
    if "libomsclient" in bp:
        print("Android.bp: модуль уже есть, пропускаю")
    else:
        anchor = 'dex_import {\n    name: "lixiang-compat",'
        if anchor not in bp:
            fail("в Android.bp не нашёл образец dex_import lixiang-compat")
        bp = bp.replace(anchor, BP_BLOCK.lstrip("\n") + "\n" + anchor, 1)
        BP.write_text(bp, encoding="utf-8")
        print("Android.bp: добавлен dex_import libomsclient")

    mk = MK.read_text(encoding="utf-8")
    if "PRODUCT_BOOT_JARS += libomsclient" in mk:
        print("carmedia_car_arm64.mk: boot jar уже прописан, пропускаю")
    else:
        anchor = "PRODUCT_BOOT_JARS += lixiang-compat"
        if anchor not in mk:
            fail("в carmedia_car_arm64.mk не нашёл строку PRODUCT_BOOT_JARS += lixiang-compat")
        mk = mk.replace(anchor, anchor + "\n" + MK_BLOCK.strip("\n"), 1)
        MK.write_text(mk, encoding="utf-8")
        print("carmedia_car_arm64.mk: добавлен PRODUCT_BOOT_JARS += libomsclient")

    patch_car_java()
    patch_chjeid()

    print("\nкруг 51: правка применена")


# ---------------------------------------------------------------------------
# Часть 3. Карточка в левой панели: и картинка машины, и скорость с передачей.
#
# Карточку рисует не виджет лаунчера, а отдельная активность
# com.liauto.onemap/.mapeidcard.MapEidCardActivity: в dumpsys window это окно с рамкой
# [21,80][954,1440] поверх окна MainSidePanel сайдбара. Внутри неё лежат
#   com.lixiang.eid.sdk.EidCardView          - трёхмерная машина,
#   com.lixiang.eid.sdk.view.center.AdasSpeedInfoView - одно большое поле (TextView car_speed,
#       150sp), в котором показывается либо цифра скорости, либо буква передачи;
#       setGearP() кладёт туда строку "P", значение по умолчанию - строка speed_invalid "--".
# То есть обе жалобы пользователя (нет машины, нет скорости и передачи) это одна карточка.
#
# Сам рендер onemap не делает: в его lib/arm64-v8a нет ни libil2cpp.so, ни libunity.so,
# ни assets/bin/Data. Всё это есть только в ChjEid.apk, а его в образе не было, отсюда
# и вечное "Loading...", и 54 записи в логе
#   Unable to start service Intent { act=com.lixiang.eid.sdk.event
#       cmp=com.lixiang.eid/.service.MultiScreenEventService } : not found
#
# ChjEid.apk: 240 254 355 байт, Unity/IL2CPP, нативные библиотеки ТОЛЬКО под arm64-v8a
# (libil2cpp.so 29 МБ, libunity.so 16 МБ) - архитектура совпадает с нашим эмулятором.
# Файл уже загружен на сервер в device/carmedia/lixiang/apps/ChjEid.apk.
#
# Заметка на будущее: проверяющий агент забраковал сопутствующий шаг с заглушками
# framework (метод setAllowSystemToStartActivity просит тип android.app.IActivityStartController,
# которого в нашем дереве нет вообще). Тот шаг сюда НЕ включён.

EID_BP = """
// carmedia (круг 51): рендерер трёхмерной модели машины (Unity/IL2CPP, только arm64-v8a).
// К нему привязывается com.lixiang.eid.sdk.EidCardView внутри MapEidCardActivity приложения
// карты. Без него левая карточка вечно показывает "Loading...", а поле скорости и передачи "--".
android_app_import {
    name: "ChjEid",
    apk: "apps/ChjEid.apk",
    certificate: "platform",
    privileged: true,
    dex_preopt: {
        enabled: false,
    },
}
"""


def patch_chjeid():
    apk = DEV / "apps/ChjEid.apk"
    if not apk.exists():
        fail(f"нет {apk} — загрузи ChjEid.apk из дампа машины")

    bp = BP.read_text(encoding="utf-8")
    if '"ChjEid"' in bp:
        print("Android.bp: ChjEid уже есть, пропускаю")
    else:
        anchor = 'android_app_import {\n    name: "ChjOneMap",'
        if anchor not in bp:
            fail("в Android.bp не нашёл образец android_app_import ChjOneMap")
        bp = bp.replace(anchor, EID_BP.lstrip("\n") + "\n" + anchor, 1)
        BP.write_text(bp, encoding="utf-8")
        print("Android.bp: добавлен android_app_import ChjEid")

    mk = MK.read_text(encoding="utf-8")
    if "ChjEid" in mk:
        print("carmedia_car_arm64.mk: ChjEid уже в списке пакетов, пропускаю")
    else:
        anchor = "    ChjOneMap \\"
        if anchor not in mk:
            fail("в carmedia_car_arm64.mk не нашёл строку с ChjOneMap в PRODUCT_PACKAGES")
        mk = mk.replace(anchor, anchor + "\n    ChjEid \\", 1)
        MK.write_text(mk, encoding="utf-8")
        print("carmedia_car_arm64.mk: ChjEid добавлен в PRODUCT_PACKAGES")


# ---------------------------------------------------------------------------
# Часть 2. Приложение настроек убивает само себя, а вместе с ним пропадают
# и меню настроек, и выезжающий сверху центр управления.
#
# com.chehejia.car.carsettings берёт объект android.car.Car устаревшим путём:
# Car.createCar(context, ServiceConnection) плюс connect(). В нашем образе к моменту
# первых обращений mService ещё null, getCarManager возвращает null, обёртка
# ImplVehicleCarAPI кладёт этот null в Single.map, получается
#   NullPointerException: The mapper function returned a null value
# необработанная OnErrorNotImplementedException уходит в обработчик приложения
# (SettingsApplication.setRxJavaErrorHandler), и тот шлёт своему процессу SIG 9.
# Процесс умирает примерно через секунду после старта, каждый раз.
#
# А оба нужных экрана рисует именно эта служба:
#   CarStateService.onCreate -> initSettings()   -> SettingsRoot   -> WindowManager.addView
#   CarStateService.onCreate -> initQuickPanel() -> QuickPanelView -> WindowManager.addView
# То есть настройки и центр управления это не активности, а окна поверх экрана,
# и пока процесс не живёт, показывать нечего. Одна правка чинит оба пункта.
#
# ВАЖНО, почему правка именно такая. Два проверяющих агента забраковали более простые
# варианты, и оба по делу, я перечитал исходник на сервере сборки и свёл их вместе:
#   - Car.java:1347 connect() кидает IllegalStateException из любого состояния кроме
#     STATE_DISCONNECTED. Значит трогать mConnectionState в getCarManager НЕЛЬЗЯ:
#     штатный вызов connect() после этого начнёт падать.
#   - Car.java:936 ранний выход из onServiceConnected срабатывает ДО присвоения
#     STATE_CONNECTED и ДО клиентского колбэка. Значит если посадить биндер заранее,
#     настоящее подключение пройдёт мимо: состояние навсегда останется CONNECTING,
#     а клиент не получит ни onServiceConnected, ни onLifecycleChanged.
#   - Локальной переменной не обойтись: carmediaCreateLixiangManager (Car.java:985 и :994)
#     сам разыменовывает mService, поэтому биндер надо класть именно в поле.
# Отсюда две согласованные вставки ниже.

CAR = "packages/services/Car/car-lib/src/android/car/Car.java"

CAR_GET_OLD = """        synchronized (mLock) {
            if (mService == null) {
                Log.w(TAG_CAR, "getCarManager not working while car service not ready");
                return null;
            }"""

CAR_GET_NEW = """        synchronized (mLock) {
            if (mService == null) {
                // carmedia: ChjCarSettings создаёт Car устаревшим путём createCar(context, ServiceConnection)
                // и обращается к менеджерам до того, как придёт onServiceConnected. Берём car_service
                // напрямую из ServiceManager, ровно как это делает createCar(Context) на строках 1097 и 1205.
                // mConnectionState НЕ трогаем: connect() кидает IllegalStateException из любого состояния
                // кроме STATE_DISCONNECTED, и штатные вызывающие сломались бы.
                IBinder carmediaBinder = ServiceManager.getService(CAR_SERVICE_BINDER_SERVICE_NAME);
                if (carmediaBinder != null) {
                    mService = ICar.Stub.asInterface(carmediaBinder);
                }
            }
            if (mService == null) {
                Log.w(TAG_CAR, "getCarManager not working while car service not ready");
                return null;
            }"""

CAR_CONN_OLD = """                if (mService != null && mService.asBinder().equals(newService.asBinder())) {
                    // already connected.
                    return;
                }"""

CAR_CONN_NEW = """                if (mService != null && mConnectionState == STATE_CONNECTED
                        && mService.asBinder().equals(newService.asBinder())) {
                    // already connected.
                    return;
                }
                // carmedia: раньше здесь был выход только по совпадению биндера. Мы сажаем биндер заранее
                // в getCarManager, состояние при этом остаётся CONNECTING, и без проверки состояния
                // настоящее подключение уходило бы в этот ранний выход: ни STATE_CONNECTED,
                // ни клиентского onServiceConnected/onLifecycleChanged."""


def patch_car_java():
    f = ROOT / CAR
    if not f.exists():
        fail(f"не нахожу {f}")
    src = f.read_text(encoding="utf-8")

    if "carmediaBinder" in src:
        print("Car.java: getCarManager уже поправлен, пропускаю")
    else:
        if CAR_GET_OLD not in src:
            fail("Car.java: не нашёл исходный блок getCarManager (проверь, не менялся ли файл)")
        src = src.replace(CAR_GET_OLD, CAR_GET_NEW, 1)
        print("Car.java: getCarManager берёт car_service напрямую")

    if "mConnectionState == STATE_CONNECTED" in src:
        print("Car.java: onServiceConnected уже поправлен, пропускаю")
    else:
        if CAR_CONN_OLD not in src:
            fail("Car.java: не нашёл ранний выход в onServiceConnected")
        src = src.replace(CAR_CONN_OLD, CAR_CONN_NEW, 1)
        print("Car.java: ранний выход onServiceConnected теперь учитывает состояние")

    f.write_text(src, encoding="utf-8")


if __name__ == "__main__":
    main()
