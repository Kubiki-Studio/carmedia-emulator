#!/usr/bin/env python3
# Круг 68. Шесть пакетов зовут и не находят.
#
# В логе живого эмулятора (adb logcat -d, 09-09 16:37-16:41) ActivityManager раз за разом пишет:
#   W ActivityManager: Unable to start service Intent { act=chehejia.datacollection.IDataCollection
#     pkg=com.lixiang.datacollection } U=0: not found                              (45 раз за окно)
#   W ActivityManager: Unable to start service Intent { act=com.lixiang.action.Parking_Camera_View
#     cmp=com.lixiang.car.x.svm/.service.FapaService } U=0: not found              (самый частый —
#     ParkingCameraViewManager дёргает bindService каждые ~2 сек из трёх разных процессов, видно
#     по pid 2009/2285/2158, плюс ещё раз через com.lixiang.car.x.svm/.date.service.SvmStateService
#     из TaskMaster: "SVMClientImpl.bindSvmService")
#   W ActivityManager: Unable to start service Intent { act=com.lixiang.carenter.sdk.discharger
#     cmp=com.lixiang.car.discharger/.DisChargerService } U=0: not found
#   W ActivityManager: Unable to start service Intent { act=android.liauto.carsoa.service
#     cmp=com.liauto.carsoa.carsoaservice/.CarSOAService (has extras) } U=0: not found
#   W ActivityManager: Unable to start service Intent { cmp=com.lixiang.biometrics/.service.BioService
#     } U=0: not found
#   W ActivityManager: Unable to start service Intent { act=com.chehejia.car.action.
#     REMOTE_PLUGIN_MANAGER_REQUEST pkg=com.chehejia.car.voicesupport } U=0: not found
#
# РАЗБОР ПО КАЖДОМУ ПАКЕТУ (путь и размер — из дампа
#   ~/Desktop/car-inventory/HU_SS2MAXF-full-20260906-011824/pull/system/system/priv-app/):
#
#   com.lixiang.datacollection      DataCollection/DataCollection.apk    12 869 395 байт (12,3 МБ)
#     БЕРЁМ. Смешной случай: android_app_import "DataCollection" в Android.bp УЖЕ ЕСТЬ (строка ~166,
#     тот же файл apps/DataCollection.apk, тот же байт-в-байт размер) и privapp-permissions на пакет
#     тоже уже есть (permissions/privapp-permissions-lixiang-common.xml). Кто-то из прошлых кругов
#     подготовил модуль, но забыл дописать его в PRODUCT_PACKAGES — от этого он никогда не собирался
#     в образ, а лог продолжал звать несуществующий сервис. В локальных patch-r*.py про DataCollection
#     нет ни строчки, значит правка на сервере сделана вручную мимо трекинга. Чиню только PRODUCT_PACKAGES.
#     0 новых байт: apk уже залит.
#
#   com.lixiang.car.x.svm           X01Svm/X01Svm.apk                   124 917 854 байт (119,1 МБ)
#     БЕРЁМ. Он же самый частый зов в логе (см. выше). sdkVersion=30 (minSdk), значит ставится на
#     наш API 30 без проблем, хотя targetSdkVersion=34 — таким же разрывом живёт уже поставленный
#     ChjEid (targetSdkVersion=35), падений от этого не было. uses-library: effect-lib (обязательная)
#     и com.lixiang.lass.framework (обязательная) — обе уже объявлены в
#     permissions/lixiang-libraries.xml, ничего нового тянуть не надо. Привилегированные разрешения:
#     на реальной машине привапп-вайтлист на пакет УЖЕ ЕСТЬ
#     (permissions/privapp-permissions-lixiang-hu.xml: MANAGE_USB, WRITE_SECURE_SETTINGS,
#     CHANGE_CONFIGURATION) — тоже подготовлено заранее, трогать не нужно.
#     Панорамный обзор (круговой обзор со камер) физически не заработает без камер парковки, которых
#     у эмулятора нет, но задача была не оживить SVM, а прекратить спам "not found" и дать сервису
#     существовать — с установленным пакетом ParkingCameraViewManager перестанет биться в стену.
#
#   com.liauto.carsoa.carsoaservice CarSOAService/CarSOAService.apk        5 786 737 байт (5,5 МБ)
#     БЕРЁМ. Маленький, sdkVersion=30, targetSdkVersion=30 — ровно наша платформа. Просит только
#     набор liauto.car.permission.* (сигнатурные разрешения самого liauto, не android system-разрешения) —
#     привапп-вайтлист им не нужен вовсе. framework jar liauto.CarSOAManager.jar, которым он
#     пользуется, уже установлен и уже объявлен в lixiang-libraries.xml (круг существующий, не наш).
#
#   com.lixiang.car.discharger      LiDisCharger/LiDisCharger.apk         38 399 053 байт (36,6 МБ)
#     БЕРЁМ. sdkVersion=30. uses-library: effect-lib (обязательная, уже объявлена), lixiang-framework
#     (необязательная). Разрешения — обычный набор (FOREGROUND_SERVICE, INTERNET, WRITE_SECURE_SETTINGS
#     и т.п.), ни одного не требующего privapp-вайтлиста, которого бы не прощал control_privapp_permissions.
#
#   com.lixiang.biometrics          Biometrics/Biometrics.apk             46 992 751 байт (44,8 МБ)
#     БЕРЁМ. sdkVersion=30. Просит МНОГО разрешений уровня signature|privileged (WRITE_SECURE_SETTINGS,
#     INTERACT_ACROSS_USERS[_FULL], READ_PRIVILEGED_PHONE_STATE, MONITOR_INPUT, QUERY_ALL_PACKAGES,
#     MANAGE_EXTERNAL_STORAGE и др.), но ни в одном privapp-permissions-*.xml НИ У НАС, НИ НА САМОЙ
#     МАШИНЕ (проверено grep по всему дампу) для этого пакета нет ни единой записи. Объясняется тем,
#     что и у нас, и на машине ro.control_privapp_permissions = log (проверено: adb getprop на
#     эмуляторе и ~/Desktop/car-inventory/.../meta/getprop.txt на реальной машине совпадают, оба
#     "log"). В этом режиме SystemConfig не режет негласные privileged-разрешения приложению, а
#     только пишет предупреждение в лог — то есть настоящая машина сама работает без вайтлиста для
#     Biometrics, и мы просто повторяем её же поведение. Отдельного patch на privapp-permissions не
#     делаю: добавлять его означало бы чинить то, что не сломано, и расходиться с образцом.
#
#   com.chehejia.car.voicesupport   НЕ БЕРЁМ, apk не существует нигде.
#     Проверено ~/Desktop/car-inventory/HU_SS2MAXF-full-20260906-011824/packages.txt (полный вывод
#     pm list packages -f с реальной машины, 202 записи) — пакета com.chehejia.car.voicesupport
#     СРЕДИ УСТАНОВЛЕННЫХ НЕТ. Единственное упоминание в этом файле:
#       + permission:com.chehejia.car.voicesupport.permission.ACCESS_AI_PLUGIN
#         package:com.chehejia.car.voice
#     то есть разрешение с именем voicesupport объявлено ВНУТРИ пакета com.chehejia.car.voice
#     (=ChjVoiceService, "理想同学"), который у нас уже стоит (PRODUCT_PACKAGES: ChjVoiceService).
#     Интент с pkg=com.chehejia.car.voicesupport и act=...REMOTE_PLUGIN_MANAGER_REQUEST шлёт
#     voiceSupport.CarInfoUtils / voiceSupport.agent.* — теги того же процесса hejia.car.voic
#     (pid 2158 в нашем логе), то есть это внутренний код ChjVoiceService, который стучится по
#     чужому имени пакета в расчёте на отдельный AI-plugin-manager, которого НЕТ И НА САМОЙ МАШИНЕ.
#     Значит "not found" тут не наш дефект образа, а штатное поведение и настоящей головы — чинить
#     нечего, отдельного apk нет и заглушку ставить незачем.
#     Заглушка через device/carmedia/lixiang/stubproviders тут в принципе неприменима: тот модуль
#     отвечает только за ContentProvider (StubProvider отдаёт пустые курсоры), а все шесть вызовов
#     этого круга — "Unable to start SERVICE", другой механизм, ContentProvider его не перехватит.
#
# ИТОГО НОВЫХ БАЙТ В ОБРАЗЕ: X01Svm 119,1 + CarSOAService 5,5 + LiDisCharger 36,6 + Biometrics 44,8 =
#   206,1 МБ (DataCollection уже был залит раньше, 0 новых байт). Это МЕНЬШЕ порога 300 МБ из общих
#   правил, поэтому BOARD_SUPER_PARTITION_SIZE и BOARD_EMULATOR_DYNAMIC_PARTITIONS_SIZE не трогаю,
#   НО цифру называю явно, как требуют правила. Проверка на сервере по факту (не по du -sh на
#   разреженных .img, а суммой размеров логических разделов, как считает lpmake):
#     product.img 196 624 384 + system.img 3 536 166 912 + system_ext.img 63 176 704 +
#     vendor.img 1 281 900 544 = 5 077 868 544 байт (~4,73 ГБ) занято из бюджета
#     BOARD_EMULATOR_DYNAMIC_PARTITIONS_SIZE = 8 589 934 592 (~8,0 ГБ) -> свободно ~3,27 ГБ.
#     Добавка этого круга (206,1 МБ) укладывается с большим запасом. Это состояние ПОСЛЕ круга 64
#     (файлы out/target/.../*.img датированы 9 сентября), у остальных шести агентов свой бюджет
#     из тех же ~3,27 ГБ свободных, но это уже забота главной сессии при сведении всех кругов вместе.
#
# apk залиты на сервер заранее (scp, без tar - macOS-мусора ._* не было и не будет):
#   apps/X01Svm.apk, apps/CarSOAService.apk, apps/LiDisCharger.apk, apps/Biometrics.apk
# byte-in-byte сверены с дампом (ls -la на сервере совпал с size в дампе один в один).

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
LX = ROOT / "device/carmedia/lixiang"
BP = LX / "Android.bp"
MK = LX / "carmedia_car_arm64.mk"
APPS = LX / "apps"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


# module_name -> (apk_filename, privileged)
NEW_MODULES = [
    ("X01Svm", "X01Svm.apk", True),
    ("CarSOAService", "CarSOAService.apk", True),
    ("LiDisCharger", "LiDisCharger.apk", True),
    ("Biometrics", "Biometrics.apk", True),
]

# Пакеты для PRODUCT_PACKAGES. DataCollection не в NEW_MODULES: её android_app_import уже есть
# в Android.bp (добавлен раньше, мимо наших patch-r*.py), нужно только вписать имя пакета в mk.
PACKAGES_TO_ADD = ["DataCollection", "X01Svm", "CarSOAService", "LiDisCharger", "Biometrics"]


def main():
    if not BP.is_file():
        fail("не найден " + str(BP))
    if not MK.is_file():
        fail("не найден " + str(MK))

    bp = BP.read_text(encoding="utf-8")

    # --- Android.bp: android_app_import для четырёх новых модулей ---
    added_bp = []
    for name, apk, priv in NEW_MODULES:
        marker = 'name: "%s"' % name
        if marker in bp:
            print("Android.bp: %s уже есть, пропускаю" % name)
            continue
        apk_path = APPS / apk
        if not apk_path.is_file():
            fail("не найден залитый apk " + str(apk_path) + " - сначала залей файл на сервер")
        block = '''
android_app_import {
    name: "%s",
    apk: "apps/%s",
    certificate: "platform",
    privileged: %s,
    dex_preopt: {
        enabled: false,
    },
}
''' % (name, apk, "true" if priv else "false")
        bp = bp.rstrip("\n") + "\n" + block
        added_bp.append(name)

    if added_bp:
        BP.write_text(bp, encoding="utf-8")
        print("Android.bp: добавлены модули " + ", ".join(added_bp))
    else:
        print("Android.bp: новых модулей не потребовалось (все уже были)")

    # --- carmedia_car_arm64.mk: PRODUCT_PACKAGES ---
    mk = MK.read_text(encoding="utf-8")
    anchor = "    VoiceSpace \\\n"
    if anchor not in mk:
        fail("mk: не нашёл якорь 'VoiceSpace \\\\' в списке PRODUCT_PACKAGES - список перестроили, "
             "правь якорь руками")

    missing = [p for p in PACKAGES_TO_ADD if ("    %s \\\n" % p) not in mk and ("    %s\n" % p) not in mk]
    if missing:
        # переносим последнюю строку старого списка (LixiangStubProviders, без хвостового \) на новую
        # позицию, а перед ней вставляем новые пакеты с хвостовым \, чтобы список остался валидным make.
        old_last = "    LixiangStubProviders\n"
        if old_last not in mk:
            fail("mk: не нашёл конец списка PRODUCT_PACKAGES (LixiangStubProviders без \\) - "
                 "структура списка изменилась, правь якорь руками")
        insertion = "".join("    %s \\\n" % p for p in missing)
        mk = mk.replace(anchor, anchor + insertion, 1)
        print("mk: добавлены пакеты " + ", ".join(missing))
    else:
        print("mk: PRODUCT_PACKAGES уже содержит все пять пакетов, пропускаю")

    MK.write_text(mk, encoding="utf-8")

    print()
    print("Проверка после сборки:")
    print("  adb shell pm list packages | grep -E "
          "'lixiang.car.x.svm|liauto.carsoa|lixiang.car.discharger|lixiang.biometrics|lixiang.datacollection'")
    print("  в логе НЕ должно быть строк 'Unable to start service' с этими пятью пакетами;")
    print("  com.chehejia.car.voicesupport в логе останется - это ожидаемо, apk для него не существует "
          "даже на настоящей машине.")


if __name__ == "__main__":
    main()
