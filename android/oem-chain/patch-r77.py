#!/usr/bin/env python3
# Круг 77. Пассажирский экран пишет "Load failed. tap to retry": в образе нет сети,
# потому что wpa_supplicant падает на проверке CFI.
#
# СИМПТОМ. На экране 1 (1920x1080) в фокусе com.lixiang.psglauncher, на пустом фоне надпись
# "Load failed. tap to retry" (строка startup_error_tip из PsgLauncher.apk). После нажатия
# текст меняется на "Load failed. check your network" (startup_network_error_tip).
# Логкат процесса psglauncher, эмулятор 2026-09-10:
#   Psg.front.Psg_MainFragment: onCreateView:before load data false
#   Psg.front.Psg_MainFragment: onCreateView:before load data  isLoad:false
#   Psg_StartUpTipView: isStartUpTip: true
#   Psg_StartUpTipView: showErrorTip() called
#   Psg_StartUpTipView: loadFail:
#   HttpAgent: onServiceConnected get jwt error Unable to resolve host "api-hmi.chehejia.com":
#     No address associated with hostname
#
# ЧТО ЭТО НЕ. Не провайдер, не служба, не метод framework и не отсутствующее приложение.
# Во всём логе процесса нет ни "Failed to find provider", ни NoSuchMethodError, ни
# NoClassDefFoundError для самого лаунчера. Единственный промах класса
#   TPU-driver-PluginLoader: load error : Didn't find class "com.lixiang.car.xirang.maliang.AnnInfo"
# это сканер плагинов TPU, на загрузку ленты он не влияет (запрос истории через TPU после него
# проходит: "query video history success"). Провайдер TPU отвечает, служба медиацентра
# подключается ("CarMediaInfoManager: onServiceConnected ... MediaCenterService").
#
# ПРИЧИНА В КОДЕ ПРИЛОЖЕНИЯ. Главный экран PsgLauncher это облачная лента (фильмы, каналы,
# сервера *.chehejia.com и aliyun). Решение показать ошибку принимает
# MainFragment.onCreateView (smali_classes2, PsgLauncher.apk 2.0.1):
#   isLoad = NETCONFIGENTITY.isLoadInit() ? true : NetConnectivityUtil.isDefaultDataActive()
#   если VIN не пуст, лента ещё не грузилась и isLoad -> AdultViewModel.loadFeedData()
#   иначе -> mStartUpTipView.showErrorTip()
# NetConfigEntity у нас {isLoadInit=false, connectOutTime=5, retryDur=7} (из лога), VIN есть
# (StringCache: mName=Vin, mCache=LW433B1Z9PA000001). isDefaultDataActive() обходит
# ConnectivityManager.getAllNetworks() и ищет сеть с NET_CAPABILITY_INTERNET (12) и хотя бы одним
# маршрутом. Таких сетей в образе НЕТ:
#   $ adb shell dumpsys connectivity | grep "Active default network"
#     Active default network: none
#   $ adb shell ip addr: eth0 DOWN, wlan0 <NO-CARRIER> DOWN
#   $ adb shell cmd wifi status -> Wifi is disabled (и после "svc wifi enable" тоже)
#
# ПОЧЕМУ НЕТ СЕТИ. Сеть эмулятора идёт через wlan0 (VirtWifi), а wlan0 не поднимается: при каждом
# включении wifi падает wpa_supplicant, и WifiService откатывается из EnabledState в DisabledState
# (dumpsys wifi: rec[14] EnabledState -> rec[15] dest=DisabledState сразу после падения).
# Надгробие из логката (svc wifi enable, 2026-09-10 06:32:06):
#   pid: 11235, name: wpa_supplicant  >>> /vendor/bin/hw/wpa_supplicant <<<
#   signal 6 (SIGABRT), code -1 (SI_QUEUE)
#   #00 libc.so (abort+164)
#   #01 /vendor/bin/hw/wpa_supplicant (__cfi_check_fail+32)
#   #02 /vendor/bin/hw/wpa_supplicant (__cfi_check+18920)
#   #03 /vendor/bin/hw/wpa_supplicant (...V1_3::implementation::StaIface::getMacAddressInternal()+188)
#   #05 /vendor/bin/hw/wpa_supplicant (...StaIface::getMacAddress(...))
# Это аборт проверки CFI на косвенном вызове. Цепочка по исходникам дерева:
#   hidl/1.3/sta_iface.cpp:969 getMacAddressInternal -> wpa_drv_driver_cmd(...)
#   wpa_supplicant/driver_i.h:608  return wpa_s->driver->driver_cmd(...)   <- косвенный вызов
#   src/drivers/driver_nl80211.c:11600  .driver_cmd = wpa_driver_nl80211_driver_cmd
# wpa_driver_nl80211_driver_cmd лежит в статической библиотеке lib_driver_cmd_simulated
# (device/generic/goldfish/wifi/wpa_supplicant_8_lib, её выбирает наш BoardConfig:
# BOARD_WPA_SUPPLICANT_PRIVATE_LIB := lib_driver_cmd_simulated). Сам wpa_supplicant собирается
# с CFI, потому что external/wpa_supplicant_8 стоит в PRODUCT_CFI_INCLUDE_PATHS
# (build/make/target/product/cfi-common.mk, подключается через media_system.mk), а каталога
# goldfish-библиотеки в этом списке нет. Функция из библиотеки без CFI не попадает в таблицу
# переходов CFI, и первая же проверка на driver_cmd роняет процесс. Для настоящих чипов Google
# решил это так же: в cfi-common.mk рядом с external/wpa_supplicant_8 стоят их private-библиотеки
# (hardware/broadcom/wlan/bcmdhd/wpa_supplicant_8_lib, hardware/qcom/wlan/qcwcn/wpa_supplicant_8_lib,
# device/google/cuttlefish/guest/libs/wpa_supplicant_8_lib).
#
# ПРАВКА. В наш продукт дописать
#   PRODUCT_CFI_INCLUDE_PATHS += device/generic/goldfish/wifi/wpa_supplicant_8_lib
# Тогда config_sanitizers.mk (строки ~107-117: для arm64 модуль, чей LOCAL_PATH попадает в
# include-пути, получает my_sanitize := cfi) соберёт lib_driver_cmd_simulated с CFI, и косвенный
# вызов пройдёт проверку. PRODUCT_CFI_INCLUDE_PATHS это списочная переменная продукта
# (build/make/core/product.mk:311 _product_list_vars), значения из унаследованных mk
# складываются, поэтому += после inherit-product работает. Файлы goldfish и wpa_supplicant_8
# не трогаем. Прибавка к образу: ноль (та же библиотека, только с другими флагами).
#
# ЧЕГО ЭТА ПРАВКА НЕ ДЕЛАЕТ, ЧЕСТНО.
# 1) Без сборки не проверено, что после неё wifi поднимается. Проверено только, что причина
#    падения именно CFI на driver_cmd (надгробие + исходники выше).
# 2) Даже с сетью лента PsgLauncher берётся из облака Li Auto: api-hmi.chehejia.com, токен JWT
#    через HttpAgent, httpdns-sc.aliyuncs.com. Сеть лишь открывает калитку isDefaultDataActive().
#    Если облако не отдаст контент эмулятору с нашим VIN, loadFeedData упадёт, и MainFragment$8
#    (наблюдатель mMutableLiveDataFail) снова вызовет showErrorTip(). Это выяснится только после
#    сборки, по логкату.
# 3) Офлайн показать ленту в образе нельзя: кэш ленты это Room-база
#    /data/user/0/com.lixiang.psglauncher/databases/ChjFeedCacheDatabase.db, она в /data, а не в
#    образе. Опыт с подложенной базой (8 роликов, 4 канала) на живом эмуляторе: ролики из кэша
#    читаются ("CacheVideoInfoObserver onNext"), но экран не меняется, потому что
#    "syncHistoryAndFeed: isChannelDataEmpty return" срабатывает раньше, чем
#    "loadLocalChannelData: result=true", а таблица каналов в этой версии вообще не читается.
#    База после опыта возвращена в исходное состояние.
#
# ЗАМЕТКА ПРО ПРИЛОЖЕНИЯ ИЗ ДАМПА. Каналы музыки лента строит по установленным плеерам
# (updateChannelData: com.lixiang.neteasemusic, com.lixiang.car.qqmusic, com.lixiang.car.kugou).
# В нашем логе "updateChannelData: mediaInfoList=[]". В дампе есть:
#   ~/Desktop/car-inventory/HU_SS2MAXF-full-20260906-011824/pull/system/system/prebuilt/
#     com.lixiang.neteasemusic/NetEaseMusic/NetEaseMusic.apk   60 346 914 байт
#     com.lixiang.car.qqmusic/QQMusic/QQMusic.apk              98 741 228 байт
#   Kugou в дампе нет. На ошибку "Load failed" они не влияют (калитка сети стоит раньше),
#   поэтому этой правкой НЕ добавляются.
#
# ПРОВЕРКА ПОСЛЕ СБОРКИ:
#   adb shell cmd wifi status                          -> Wifi is enabled, подключение к VirtWifi
#   adb shell dumpsys connectivity | grep "Active default network"   -> не none
#   adb logcat | grep -c "name: wpa_supplicant"         -> 0
#   adb logcat | grep -E "Psg_MainFragment|Psg_StartUpTipView|HttpAgent"
#     ждём "onCreateView:before load data  isLoad:true" и "onCreateView: init first load"
#   adb exec-out screencap -p -d 1 > psg.png
# Если wifi при загрузке выключен (settings global wifi_on = 0), включить: adb shell svc wifi enable.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"
BOARD = ROOT / "device/carmedia/emulator64_arm64/BoardConfig.mk"
LIB_DIR = "device/generic/goldfish/wifi/wpa_supplicant_8_lib"
LIB_MK = ROOT / LIB_DIR / "Android.mk"
CFI_COMMON = ROOT / "build/make/target/product/cfi-common.mk"
PRODUCT_MK = ROOT / "build/make/core/product.mk"
DRIVER_I = ROOT / "external/wpa_supplicant_8/wpa_supplicant/driver_i.h"

MARK = "carmedia (круг 77)"

ADD = """
# carmedia (круг 77): wpa_supplicant собран с CFI (external/wpa_supplicant_8 в cfi-common.mk), а его
# private-библиотека lib_driver_cmd_simulated из goldfish без CFI. Косвенный вызов
# wpa_s->driver->driver_cmd из StaIface::getMacAddressInternal роняет процесс в __cfi_check_fail,
# wifi не поднимается, в образе нет сети, пассажирский лаунчер пишет "Load failed".
# Собираем библиотеку тоже с CFI, как Google делает для bcmdhd, qcwcn и cuttlefish.
PRODUCT_CFI_INCLUDE_PATHS += """ + LIB_DIR + "\n"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def need_file(p, what):
    if not p.is_file():
        fail("не найден " + what + ": " + str(p))


def check_premise():
    # Все посылки правки проверяются по дереву. Если хоть одна не так, правка бессмысленна.
    board = BOARD.read_text(encoding="utf-8")
    if "BOARD_WPA_SUPPLICANT_PRIVATE_LIB := lib_driver_cmd_simulated" not in board:
        fail("BoardConfig.mk: не нашёл 'BOARD_WPA_SUPPLICANT_PRIVATE_LIB := lib_driver_cmd_simulated', "
             "wpa_supplicant собирается с другой библиотекой, правка не про неё")
    lib = LIB_MK.read_text(encoding="utf-8")
    if "LOCAL_MODULE := lib_driver_cmd_simulated" not in lib:
        fail(str(LIB_MK) + ": модуль lib_driver_cmd_simulated здесь не объявлен")
    if "cfi" in lib.lower():
        fail(str(LIB_MK) + ": в файле уже есть упоминание cfi, кто-то правил его руками, разберись")
    cfi = CFI_COMMON.read_text(encoding="utf-8")
    if "external/wpa_supplicant_8" not in cfi:
        fail("cfi-common.mk: external/wpa_supplicant_8 не в PRODUCT_CFI_INCLUDE_PATHS, "
             "значит wpa_supplicant без CFI и причина падения другая")
    if LIB_DIR in cfi:
        fail("cfi-common.mk: " + LIB_DIR + " уже в списке, правка не нужна, причина падения другая")
    if "_product_list_vars += PRODUCT_CFI_INCLUDE_PATHS" not in PRODUCT_MK.read_text(encoding="utf-8"):
        fail("product.mk: PRODUCT_CFI_INCLUDE_PATHS не списочная переменная продукта, "
             "+= из нашего mk может не сработать")
    if "return wpa_s->driver->driver_cmd(" not in DRIVER_I.read_text(encoding="utf-8"):
        fail("driver_i.h: не нашёл косвенный вызов wpa_s->driver->driver_cmd, исходник другой")


def patch_mk():
    src = MK.read_text(encoding="utf-8")
    if MARK in src:
        print("carmedia_car_arm64.mk: строка круга 77 уже есть, пропускаю")
        return
    if LIB_DIR in src:
        fail("carmedia_car_arm64.mk: " + LIB_DIR + " уже упомянут без метки круга 77, разберись руками")
    if "$(call inherit-product" not in src:
        fail("carmedia_car_arm64.mk: не нашёл ни одного inherit-product, файл не тот")
    bak = MK.with_name(MK.name + ".bak77")
    if not bak.exists():
        bak.write_text(src, encoding="utf-8")
    if not src.endswith("\n"):
        src += "\n"
    MK.write_text(src + ADD, encoding="utf-8")
    print("carmedia_car_arm64.mk: добавлено PRODUCT_CFI_INCLUDE_PATHS += " + LIB_DIR)
    print("  копия до правки: " + str(bak))


def main():
    need_file(MK, "carmedia_car_arm64.mk")
    need_file(BOARD, "BoardConfig.mk")
    need_file(LIB_MK, "Android.mk библиотеки lib_driver_cmd_simulated")
    need_file(CFI_COMMON, "cfi-common.mk")
    need_file(PRODUCT_MK, "build/make/core/product.mk")
    need_file(DRIVER_I, "wpa_supplicant/driver_i.h")
    check_premise()
    patch_mk()
    print()
    print("Проверка после сборки (подробно в шапке файла):")
    print("  adb shell cmd wifi status; adb shell dumpsys connectivity | grep 'Active default network'")
    print("  adb logcat | grep -c 'name: wpa_supplicant'   -> должно быть 0")
    print("  adb logcat | grep -E 'Psg_MainFragment|Psg_StartUpTipView'   -> isLoad:true")


if __name__ == "__main__":
    main()
