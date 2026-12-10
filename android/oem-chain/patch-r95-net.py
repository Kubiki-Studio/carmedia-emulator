#!/usr/bin/env python3
# carmedia (круг 95): сеть и телефония в эмуляторе.
#
# 1. Нет сети. В логе загрузки:
#      execns: Could not execute command '/vendor/bin/ip link set radio0-peer up': No such file or directory
#      netmgr: Bridge unable to add interface 'eth0', no such interface
#    и netmgr перезапускается по кругу. init.wifi.sh (goldfish) переносит eth0 в пространство router,
#    создаёт пару radio0/radio0-peer и поднимает интерфейсы командой /vendor/bin/ip. Этого файла в образе
#    нет: goldfish/vendor.mk ставит модуль ip_vendor, а в external/iproute2 тега android-11.0.0_r48 такого
#    модуля нет, есть только системный ip. PRODUCT_ENFORCE_PACKAGES_EXIST у нас выключен, поэтому сборка
#    молча пропустила неизвестное имя (iw_vendor из того же списка существует и стоит). Итог: eth0 остался
#    в основном пространстве, radio0 не создан, мост br0 в router пустой, у Android нет ни вайфая, ни данных.
#    Звать /system/bin/ip из вендорного скрипта нельзя (Treble запрещает вендору исполнять системные файлы),
#    поэтому собираем вендорный вариант: ip_vendor со stem "ip" и vendor: true, общие части ip вынесены в
#    cc_defaults, а библиотеки libiprouteutil, libnetlink и заголовки iproute2_headers получили
#    vendor_available. Метка /vendor/bin/ip (goldfish_ip_exec) и права goldfish_setup на неё в sepolicy
#    goldfish уже есть. NETNS_RUN_DIR = /mnt/run не трогаем: init.wifi.sh передаёт ip pid, а не имя
#    пространства.
#
# 2. createns не переживает выход ranchu-net. Служба oneshot, и init в Android 11 при её выходе убивает
#    всю её группу процессов ("Killed 1 additional processes from a oneshot process group ... This is new
#    behavior"), а демон createns, который держит пространство router, живёт в этой группе. Пространство не
#    пропадает, пока в нём есть netmgr и hostapd (их запуск успевает до выхода скрипта), но pid в
#    /data/vendor/var/run/netns/router.pid уже мёртвый, и любой перезапуск через execns падает:
#      execns: Cannot open network namespace 'router' at '/proc/290/ns/net'
#    В стоковом образе так же, там это просто не всплывает. Держим ranchu-net живой спящим циклом, пока
#    включён вайфай через mac80211_hwsim: тогда init группу не трогает и createns живёт до выключения.
#
# 3. Нет телефонии. com.android.phone висит в PhoneFactory.makeDefaultPhones на
#      HidlServiceManagement: Waited one second for android.hardware.radio@1.1::IRadio/slot1
#    и раз в минуту получает ANR. IRadio регистрирует libgoldfish-rild, но у нас он пишет только
#      RILD: **RIL Daemon Started** / RIL_Init starting sleep loop
#    то есть сразу уходит в goto done. Причина: PRODUCT_SHIPPING_API_LEVEL в нашей цепочке не задан,
#    build/make/core/config.mk оставляет PRODUCT_COMPATIBLE_PROPERTY=false, и goldfish/radio/rild/Android.mk
#    ставит rild_goldfish.legacy.rc и собирает rild с LIB_PATH_PROPERTY "rild.libpath". А arm64-vendor.mk
#    задаёт только vendor.rild.libpath. У x86 и x86_64 goldfish ставит PRODUCT_SHIPPING_API_LEVEL := 28 и
#    получает rild_goldfish.rc с vendor.rild.libpath; у arm64 в r48 этого нет. Передаём путь к библиотеке
#    ключом -l прямо в legacy rc: rild_goldfish.c берёт его раньше свойства. Путь lib64 зашит сознательно:
#    legacy rc в этом дереве ставит только arm64, x86 и x86_64 идут через rild_goldfish.rc.
#    Задавать PRODUCT_SHIPPING_API_LEVEL или PRODUCT_COMPATIBLE_PROPERTY_OVERRIDE не надо: это включит
#    ro.actionable_compatible_property.enabled и проверку вендорных свойств по списку, а в нашем vendor
#    build.prop много свойств Lixiang (persist.sys.vehicle.*, ro.boot.board.* и др.), без которых оболочка
#    падает.
#    Возможность android.hardware.telephony не добавляем: в pm-features.txt машины её тоже нет (только
#    android.hardware.telephony.carrierlock), а TYPE_MOBILE в ConnectivityService и так поддержан.
#
# Применение: python3 patch-r95-net.py /build/aosp

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
MARK = "carmedia (круг 95)"

IPROUTE_ROOT_OLD = """cc_library_headers {
    name: "iproute2_headers",
    export_include_dirs: ["include"],
}
"""
IPROUTE_ROOT_NEW = """// carmedia (круг 95): vendor_available нужен вендорному ip_vendor (см. ip/Android.bp).
cc_library_headers {
    name: "iproute2_headers",
    vendor_available: true,
    export_include_dirs: ["include"],
}
"""

LIB_UTIL_OLD = """cc_library_shared {
    name: "libiprouteutil",
    defaults: ["iproute2_defaults"],
"""
LIB_UTIL_NEW = """// carmedia (круг 95): vendor_available нужен вендорному ip_vendor (см. ip/Android.bp).
cc_library_shared {
    name: "libiprouteutil",
    defaults: ["iproute2_defaults"],
    vendor_available: true,
"""
LIB_NETLINK_OLD = """cc_library_shared {
    name: "libnetlink",
    defaults: ["iproute2_defaults"],
"""
LIB_NETLINK_NEW = """cc_library_shared {
    name: "libnetlink",
    defaults: ["iproute2_defaults"],
    vendor_available: true,
"""

IP_OLD = """cc_binary {
    name: "ip",
    defaults: ["iproute2_defaults"],
"""
IP_NEW = """// carmedia (круг 95): общие настройки ip вынесены в ip_defaults, чтобы собрать из тех же исходников
// ещё и вендорный /vendor/bin/ip (модуль ip_vendor ниже). Сам системный ip не меняется.
cc_defaults {
    name: "ip_defaults",
    defaults: ["iproute2_defaults"],
"""
IP_APPEND = """
cc_binary {
    name: "ip",
    defaults: ["ip_defaults"],
}

// carmedia (круг 95): /vendor/bin/ip для init.wifi.sh из goldfish. goldfish/vendor.mk ставит ip_vendor,
// но в android-11.0.0_r48 модуля нет, и без него eth0 не уходит в пространство router, а radio0 не
// создаётся: у эмулятора нет сети.
cc_binary {
    name: "ip_vendor",
    stem: "ip",
    vendor: true,
    defaults: ["ip_defaults"],
}
"""

NET_SH_OLD = """    *) ifconfig eth1 "$my_ip" netmask 255.255.255.0 up
    ;;
esac
"""
NET_SH_NEW = NET_SH_OLD + """
# carmedia (круг 95): пока вайфай идёт через mac80211_hwsim, не выходим.
# ranchu-net объявлена oneshot, и init в Android 11 при выходе такой службы убивает всю её группу
# процессов, в том числе демон createns, который держит пространство router. Его pid лежит в
# /data/vendor/var/run/netns/router.pid, по нему execns входит в пространство, поэтому после его смерти
# любой перезапуск netmgr или hostapd падал: "Cannot open network namespace 'router'".
# Спящий цикл держит службу живой, init её группу не трогает, createns живёт до выключения.
case "$wifi_hwsim" in
    1) while true; do sleep 86400; done
       ;;
esac
"""

RILD_OLD = """service ril-daemon /vendor/bin/hw/libgoldfish-rild
"""
RILD_NEW = """# carmedia (круг 95): путь к библиотеке модема ключом -l. Legacy rc ставится, когда
# PRODUCT_COMPATIBLE_PROPERTY=false (у arm64 не задан PRODUCT_SHIPPING_API_LEVEL), и такой rild читает
# свойство rild.libpath, а arm64-vendor.mk задаёт только vendor.rild.libpath. Без ключа rild сразу
# уходил в спящий цикл, IRadio/slot1 не появлялся, com.android.phone висел и ловил ANR.
# Путь lib64: в этом дереве legacy rc получает только arm64.
service ril-daemon /vendor/bin/hw/libgoldfish-rild -l /vendor/lib64/libgoldfish-ril.so
"""

EDITS = [
    ("external/iproute2/Android.bp", [("iproute2_headers", IPROUTE_ROOT_OLD, IPROUTE_ROOT_NEW)], None),
    ("external/iproute2/lib/Android.bp", [("libiprouteutil", LIB_UTIL_OLD, LIB_UTIL_NEW),
                                         ("libnetlink", LIB_NETLINK_OLD, LIB_NETLINK_NEW)], None),
    ("external/iproute2/ip/Android.bp", [("cc_binary ip", IP_OLD, IP_NEW)], IP_APPEND),
    ("device/generic/goldfish/init.ranchu-net.sh", [("блок eth1 в конце", NET_SH_OLD, NET_SH_NEW)], None),
    ("device/generic/goldfish/radio/rild/rild_goldfish.legacy.rc", [("service ril-daemon", RILD_OLD, RILD_NEW)],
     None),
]


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def plan(rel, edits, append):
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
    if append:
        if not src.endswith("}\n"):
            fail("%s: файл кончается не на '}', дописывать модуль некуда" % rel)
        src += append
    return path, src


def main():
    # Сначала проверяем все файлы, потом пишем: правка не должна примениться наполовину.
    results = [(rel,) + plan(rel, edits, append) for rel, edits, append in EDITS]
    for rel, path, src in results:
        if src is None:
            print(rel + ": уже исправлен, пропускаю")
        else:
            path.write_text(src, encoding="utf-8")
            print(rel + ": исправлен")
    print()
    print("Проверка после сборки (adb -s emulator-5554 shell ...):")
    print("  ls -l /vendor/bin/ip                        -> файл есть")
    print("  ip -br addr                                 -> wlan0 192.168.232.x и/или radio0 10.0.2.x")
    print("  dumpsys connectivity | grep 'Active default' -> не none")
    print("  ping -c1 8.8.8.8                            -> ответ есть")
    print("  logcat -d | grep -c 'netmgr.*exited'        -> 0")
    print("  getprop init.svc.ranchu-net                 -> running (так и задумано)")
    print("  service check phone; service check isub     -> found")
    print("  dumpsys telephony.registry | grep -E 'mServiceState|mSignalStrength' -> IN_SERVICE, сигнал не null")
    print("  logcat -d | grep 'ANR in com.android.phone' -> пусто")


if __name__ == "__main__":
    main()
