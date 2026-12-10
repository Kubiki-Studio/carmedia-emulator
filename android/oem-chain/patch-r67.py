#!/usr/bin/env python3
# Круг 67. Дополнительные экраны: пассажирский и HUD.
#
# СИМПТОМ. В образе ОДИН экран, а у настоящей Li L7 (HU_SS2MAXF) их три.
# На эмуляторе, живой замер 2026-09-09:
#   $ adb shell dumpsys display
#     mNextNonDefaultDisplayId=1
#     Display Devices: size=1
#     DisplayDeviceInfo{"Built-in Screen": ... 2880 x 1620 ... FLAG_DEFAULT_DISPLAY ...}
#   $ adb shell dumpsys activity activities
#     Display #0 ... ResumedActivity: com.lixiang.sidebar/com.lixiang.launcher.activity.MainLauncher
# Пассажирского лаунчера и HUD в образе нет вообще:
#   $ adb shell pm list packages | grep -E 'psglauncher|lixiang.hud'   -> пусто
#
# КАК УСТРОЕНЫ ЭКРАНЫ НА МАШИНЕ (дамп, round51-findings.txt строка 4):
#   displayId 0  shared-disp-0  2880x1620  порт 136  центральный, водительский
#   displayId 1  shared-disp-5  2880x1620  порт 77   пассажирский, com.lixiang.psglauncher,
#                активити com.lixiang.passenger.presentation.home.Launcher
#   displayId 2  shared-disp-3  800x300    порт 139  HUD, com.lixiang.hud/.HudActivity,
#                категория android.intent.category.HUD_HOME
#
# КАК ЭКРАНЫ ПОДНИМАЮТСЯ В ЭМУЛЯТОРЕ 35.6.11 (разобрано и ПРОВЕРЕНО ОПЫТОМ, круг 67).
# Механизм гостевой, не HAL:
#   1. Эмулятор читает из config.ini AVD ключи hw.displayN.width/height/density/xOffset/yOffset/flag
#      (N = 1..3). Имена и значения по умолчанию: emulator/lib/hardware-properties.ini строки 370-399,
#      "Pixel width of the second display", default 0. Разрешённый набор виден в
#      ~/.android/avd/lixiang-a11.avd/hardware-qemu.ini строки 51-68 (файл пишет сам эмулятор при
#      запуске), там же hw.multi_display_window = false и hw.hotplug_multi_display = false.
#   2. Эмулятор шлёт кадр ADD по каналу multiDisplay в гостя.
#   3. В госте кадр принимает служба com.android.emulator.multidisplay (device/generic/goldfish/
#      MultiDisplayProvider), она есть в нашем образе: adb shell pm list packages показывает
#      package:com.android.emulator.multidisplay.
#   4. Служба делает DisplayManager.createVirtualDisplay(..., flag, ..., UNIQUE_DISPLAY_ID[index]),
#      где UNIQUE_DISPLAY_ID = {"notUsed","1234562","1234563",...}
#      (MultiDisplayService.java строки 34-41 и 139-152 в дереве сборки).
#      Манифест службы: sharedUserId="android.uid.system", то есть вызов идёт от uid 1000.
#
# ПОЧЕМУ ФЛАГ 1737, А НЕ 713 (значение по умолчанию).
# Флаг по умолчанию собирается в MultiDisplayService.java строки 42-47:
#   PUBLIC(1) | OWN_CONTENT_ONLY(8) | ROTATES_WITH_CONTENT(128) | SUPPORTS_TOUCH(64)
#   | SHOULD_SHOW_SYSTEM_DECORATIONS(512) = 713.
# Но DisplayManagerService.java строки 2212-2214 срезают украшения у недоверенного экрана:
#   if ((flags & VIRTUAL_DISPLAY_FLAG_TRUSTED) == 0) {
#       flags &= ~VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS;
#   }
# а DisplayContent.supportsSystemDecorations() (строки 4830-4838) требует ещё и isTrusted().
# Без украшений на экран не пускают домашнюю активити (RootWindowContainer.
# shouldPlaceSecondaryHomeOnDisplayArea, строка 1716). Право на TRUSTED у службы есть:
# DisplayManagerService.java строка 2203 освобождает uid SYSTEM от ADD_TRUSTED_DISPLAY.
# Итого нужен 713 + TRUSTED(1024) = 1737.
# ПРОВЕРЕНО НА ЖИВОМ ЭМУЛЯТОРЕ (adb emu multidisplay add 1 2880 1620 160 1737):
#   mBaseDisplayInfo=DisplayInfo{"Emulator 2D Display", displayId 1,
#     FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS, FLAG_TRUSTED, real 2880 x 1620, ... density 160 ...
#     uniqueId "virtual:com.android.emulator.multidisplay:1234562" ...}
# и туда штатно уехала чужая активити:
#   $ adb shell am start --display 1 -n com.android.deskclock/.DeskClock
#   Display #1 ... mResumedActivity: ActivityRecord{... com.android.deskclock/.DeskClock t8}
#   $ adb exec-out screencap -p -d 1  -> PNG 2880x1620 с нарисованными часами.
# Три гейта постановки домашней активити на дополнительный экран тоже сняты, замерено там же:
#   feature:android.software.activities_on_secondary_displays присутствует (pm list features),
#   settings get global device_provisioned = 1,
#   украшения и доверие подтверждены строкой DisplayInfo выше.
#
# ОГРАНИЧЕНИЕ РАЗМЕРА, КОТОРОГО РАНЬШЕ НЕ ЗНАЛИ: сторона экрана не меньше 320.
# Замер перебором, тот же эмулятор:
#   800x300 -> KO: setMultiDisplay not supported     800x316 -> KO
#   800x304 -> KO                                    800x320 -> OK
#   200x320 -> KO   300x320 -> KO   320x320 -> OK
# Поэтому HUD у нас 800x320, а не 800x300 как на машине. Отклонение 20 пикселей по высоте.
#
# НОМЕР ЭКРАНА НЕ ЯВЛЯЕТСЯ НАДЁЖНЫМ ЯКОРЕМ. displayId выдаёт счётчик
# mNextNonDefaultDisplayId, он только растёт: после трёх добавлений и удалений тот же самый
# hw.display1 получил displayId 4 (uniqueId при этом остался "...multidisplay:1234562").
# А uniqueId берётся из таблицы UNIQUE_DISPLAY_ID строго по номеру экрана эмулятора, поэтому
#   индекс 1 (hw.display1) <-> "virtual:com.android.emulator.multidisplay:1234562"
#   индекс 2 (hw.display2) <-> "virtual:com.android.emulator.multidisplay:1234563"
# всегда. Правка ниже опознаёт HUD по uniqueId, а displayId оставлен запасным условием.
#
# ЧТО ДЕЛАЕТ ЭТА ПРАВКА
#
# 1) Кладёт в образ два приложения из дампа настоящей машины:
#    PsgLauncher.apk 62 653 166 байт (com.lixiang.psglauncher 2.0.1), пассажирский лаунчер;
#    HUD.apk         43 348 726 байт (com.lixiang.hud 1.24.0.0), проектор на лобовое стекло.
#    Источник: ~/Desktop/car-inventory/HU_SS2MAXF-full-20260906-011824/pull/system/system/priv-app/
#    Оба на машине лежат в /system/priv-app, поэтому privileged: true.
#
# 2) Пассажирскому лаунчеру НЕ нужна правка фреймворка: он объявляет
#      android.intent.action.MAIN + android.intent.category.SECONDARY_HOME (aapt2 dump xmltree,
#      строка 119 манифеста, у activity-alias com.lixiang.passenger.presentation.home.Launcher),
#    а наш оверлей уже направляет туда стоковый механизм AOSP:
#      device/carmedia/lixiang/overlay/.../values/config.xml
#        <string name="config_secondaryHomePackage">com.lixiang.psglauncher</string>
#        <bool name="config_useSystemProvidedLauncherForSecondary">true</bool>
#    ActivityTaskManagerService.getSecondaryHomeIntent при этом bool подставляет пакет из конфига
#    независимо от предпочтительного (строки 5871-5883).
#
# 3) HUD правку фреймворка ТРЕБУЕТ. Он объявляет android.intent.category.HUD_HOME
#    (aapt2 dump xmltree, строка 63 манифеста, activity com.lixiang.hud.HudActivity), а такой
#    категории в AOSP нет вообще: домашние активити ищутся только по CATEGORY_HOME и
#    CATEGORY_SECONDARY_HOME. На машине выбор делает патченный RootWindowContainer, у нас его нет.
#    Добавляем ветку в resolveSecondaryHomeActivity: для экрана HUD сначала искать HUD_HOME.
#    Без неё на экран 800x320 уехал бы пассажирский лаунчер (он подходит под общий путь).
#    Гейты постановки домашней активити при этом сохраняются: startHomeOnTaskDisplayArea всё равно
#    прогоняет canStartHomeOnDisplayArea над тем, что вернула эта функция (строки 1528-1534).
#
# 4) libLiSDKCamera.jar (40 974 байта) эта правка НЕ добавляет, хотя он HUD нужен.
#    HUD зовёт восемь классов com.lixiang.camera (LiCameraManager, LiCameraDevice, CameraInfo,
#    CameraInfo$CameraResolution, CameraMetadata, CameraStream, CameraStreamConfiguration,
#    utils.LiCameraCrop), и в нашем образе их не было ни в одном jar (сверка ссылок HUD.apk со
#    всеми 26 jar-ами BOOTCLASSPATH живого эмулятора плюс shared-jar-ами Lixiang). Но пока шёл
#    этот разбор, тот же jar в boot classpath уже завёл КРУГ 71 (ради голосового помощника,
#    NoClassDefFoundError Lcom/lixiang/camera/LiCameraEventCallbacks;):
#      device/carmedia/lixiang/Android.bp  dex_import { name: "libLiSDKCamera", ... }
#      carmedia_car_arm64.mk строки 121-122  PRODUCT_PACKAGES/PRODUCT_BOOT_JARS += libLiSDKCamera
#    Второе такое же описание уронило бы сборку на повторе имени модуля Soong, поэтому здесь его
#    нет. Сам файл device/carmedia/lixiang/framework/libLiSDKCamera.jar на сервере лежит, 40 974
#    байта, md5 96cf79b89304efe513174b945959832b, ровно как в дампе машины.
#
# ЧТО ПРОВЕРЕНО И ОКАЗАЛОСЬ НЕ НУЖНЫМ (важно, чтобы это не добавили заново по старым запискам).
# В round51-findings.txt было предложено написать заглушку core.java.com.lixiang.CarProductUtils
# (её зовут оба приложения: PsgLauncher - isFrontSystem, isRearSystem, getScreenType, isSS2PRO,
# isUnifiedAnimEnabled; HUD - isSS2MAX, isSS2PRO). Заглушка НЕ НУЖНА и была бы ВРЕДНА:
# класс уже есть в lixiang-compat.jar, а тот уже в boot classpath собранного образа.
#   $ adb shell 'echo $BOOTCLASSPATH' | tr : '\n' | grep compat
#     /system/framework/lixiang-compat.jar
#   $ adb shell ls -l /system/framework/lixiang-compat.jar
#     -rw-r--r-- 1 root root 2318715 ... /system/framework/lixiang-compat.jar
#   разбор classes.dex этого jar: Lcore/java/com/lixiang/CarProductUtils; и
#   Lcore/java/com/lixiang/CarProductUtils$ProductInfo; определены.
# Второе определение того же класса в boot classpath ничего хорошего не даст.
#
# ЧТО ОСТАЛОСЬ НЕПРОВЕРЕННЫМ (честно):
# - Само поведение PsgLauncher и HUD на экране увидеть без сборки нельзя: пакетов в образе нет,
#   ставить их в чужой эмулятор запрещено.
# - Ограничение "сторона не меньше 320" замерено через консольную команду эмулятора
#   (adb emu multidisplay add). Проверяет ли эмулятор то же самое на пути config.ini при запуске,
#   не проверено, поэтому в config.ini предлагается заведомо законный 800x320.
# - Ссылки HUD на com.lixiang.vehicle.configmanager (22 класса) не закрыты ничем и закрывать их
#   не надо: этих классов нет ни в одном jar и НА САМОЙ МАШИНЕ (проверен весь
#   pull/system/system/**/*.jar), их каждое приложение носит с собой, а HUD - нет. На машине HUD
#   работает, значит этот код у него недостижим.
#
# РАЗМЕР: +106,0 МБ (два apk; libLiSDKCamera.jar на 40 КБ идёт кругом 71, не нами).
# dex_preopt выключен, как у соседних приложений,
# то есть odex-ов не прибавится. В разделе super 8 ГБ занято около 7,2 ГБ, запас есть,
# BoardConfig.mk трогать не надо.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
BP = ROOT / "device/carmedia/lixiang/Android.bp"
MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"
RWC = ROOT / "frameworks/base/services/core/java/com/android/server/wm/RootWindowContainer.java"
APPS = ROOT / "device/carmedia/lixiang/apps"
FRAMEWORK = ROOT / "device/carmedia/lixiang/framework"

MARK = "круг 67"

BP_ADD = """
// carmedia (круг 67): пассажирский лаунчер, второй экран машины (на машине displayId 1,
// shared-disp-5, 2880x1620). Пакет com.lixiang.psglauncher, activity-alias
// com.lixiang.passenger.presentation.home.Launcher объявляет android.intent.category.SECONDARY_HOME,
// а наш оверлей уже задаёт config_secondaryHomePackage = com.lixiang.psglauncher.
// Из дампа system/system/priv-app/PsgLauncher, 62 653 166 байт.
android_app_import {
    name: "PsgLauncher",
    apk: "apps/PsgLauncher.apk",
    certificate: "platform",
    privileged: true,
    dex_preopt: {
        enabled: false,
    },
}

// carmedia (круг 67): проектор на лобовое стекло (на машине displayId 2, shared-disp-3, 800x300;
// у нас 800x320, эмулятор не создаёт экран со стороной меньше 320).
// Пакет com.lixiang.hud, activity com.lixiang.hud.HudActivity объявляет
// android.intent.category.HUD_HOME; ветку под эту категорию добавляет эта же правка
// в RootWindowContainer. Из дампа system/system/priv-app/HUD, 43 348 726 байт.
android_app_import {
    name: "HUD",
    apk: "apps/HUD.apk",
    certificate: "platform",
    privileged: true,
    dex_preopt: {
        enabled: false,
    },
}

// carmedia (круг 67): классы com.lixiang.camera, которые зовёт HUD, приходят из
// libLiSDKCamera.jar. Его dex_import уже описан выше кругом 71, второй раз не объявляем.
"""

MK_ADD = """
# carmedia (круг 67): пассажирский экран и HUD.
# PsgLauncher встаёт на дополнительный экран стоковым путём AOSP: наш оверлей уже задаёт
# config_secondaryHomePackage = com.lixiang.psglauncher и config_useSystemProvidedLauncherForSecondary,
# а сам apk объявляет android.intent.category.SECONDARY_HOME.
# HUD объявляет android.intent.category.HUD_HOME, которой в AOSP нет: ветку под неё добавляет
# эта же правка в RootWindowContainer.java.
# Сами экраны создаёт эмулятор по ключам hw.display1.* и hw.display2.* в config.ini AVD,
# в образе для этого ничего делать не надо: гостевая служба com.android.emulator.multidisplay
# уже стоит (она приходит из emulator_system.mk).
# HUD зовёт ещё и классы com.lixiang.camera из libLiSDKCamera.jar; этот boot jar уже добавлен
# кругом 71 выше, повторно его сюда не пишем (иначе дубль в PRODUCT_BOOT_JARS).
PRODUCT_PACKAGES += PsgLauncher HUD
"""

RWC_ANCHOR = """        // Resolve activities in the same package as currently selected primary home activity.
        Intent homeIntent = mService.getHomeIntent();"""

RWC_ADD = """        // carmedia (круг 67): экран проектора на лобовое стекло (HUD).
        // На машине его домашняя активити выбирается не по CATEGORY_SECONDARY_HOME, а по
        // собственной категории android.intent.category.HUD_HOME (её объявляет
        // com.lixiang.hud/.HudActivity), и в AOSP такого пути нет. Без этой ветки на маленький
        // экран 800x320 уехал бы пассажирский лаунчер: он подходит под общий путь ниже.
        // Экран опознаём по uniqueId, а не по номеру: номер выдаёт растущий счётчик
        // mNextNonDefaultDisplayId (замерено: после пересоздания тот же экран получил displayId 4),
        // а uniqueId служба com.android.emulator.multidisplay берёт строго по номеру экрана
        // эмулятора, поэтому hw.display2 это всегда "...multidisplay:1234563".
        // Номер 2 оставлен ТОЛЬКО как запасной путь на случай, когда uniqueId недоступен.
        // Если бы номер проверялся вместе с uniqueId, а не вместо него, пассажирский экран,
        // которому счётчик выдал 2, забрал бы себе HUD, и лаунчер пассажира не появился бы вовсе.
        final DisplayContent carmediaDisplay = taskDisplayArea.getDisplayContent();
        final String carmediaUniqueId =
                carmediaDisplay == null ? null : carmediaDisplay.getDisplayInfo().uniqueId;
        final boolean carmediaIsHud = carmediaUniqueId != null
                ? carmediaUniqueId.endsWith("com.android.emulator.multidisplay:1234563")
                : taskDisplayArea.getDisplayId() == 2;
        if (carmediaIsHud) {
            final Intent carmediaHudIntent = new Intent(Intent.ACTION_MAIN);
            carmediaHudIntent.addCategory("android.intent.category.HUD_HOME");
            carmediaHudIntent.addFlags(Intent.FLAG_DEBUG_TRIAGED_MISSING);
            final List<ResolveInfo> carmediaHudList = resolveActivities(userId, carmediaHudIntent);
            Slog.i(TAG, "carmedia: экран HUD displayId=" + taskDisplayArea.getDisplayId()
                    + " uniqueId=" + carmediaUniqueId
                    + ", кандидатов на HUD_HOME: " + carmediaHudList.size());
            if (!carmediaHudList.isEmpty()) {
                return Pair.create(carmediaHudList.get(0).activityInfo, carmediaHudIntent);
            }
        }

"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def need_file(p, what):
    if not p.is_file():
        fail("не найден " + what + ": " + str(p))


def need_blob(p, size, what):
    if not p.is_file():
        fail("не залит " + what + ": " + str(p) + " (залейте его на сервер сборки)")
    real = p.stat().st_size
    if real != size:
        fail(what + " битый: " + str(p) + " весит " + str(real)
             + " байт вместо " + str(size))


def patch_bp():
    src = BP.read_text(encoding="utf-8")
    if MARK in src:
        print("Android.bp: приложения круга 67 уже описаны, пропускаю")
        return
    if "android_app_import {" not in src:
        fail("Android.bp: не похоже на файл сборки приложений Lixiang, "
             "ни одного android_app_import")
    BP.write_text(src.rstrip("\n") + "\n" + BP_ADD, encoding="utf-8")
    print("Android.bp: добавлены PsgLauncher и HUD")


def patch_mk():
    src = MK.read_text(encoding="utf-8")
    if MARK in src:
        print("carmedia_car_arm64.mk: строки круга 67 уже есть, пропускаю")
        return
    if "PRODUCT_NAME := carmedia_car_arm64" not in src:
        fail("carmedia_car_arm64.mk: не нашёл PRODUCT_NAME := carmedia_car_arm64, "
             "это не тот файл")
    MK.write_text(src.rstrip("\n") + "\n" + MK_ADD, encoding="utf-8")
    print("carmedia_car_arm64.mk: добавлены PsgLauncher и HUD")


def patch_rwc():
    src = RWC.read_text(encoding="utf-8")
    if MARK in src:
        print("RootWindowContainer.java: ветка HUD_HOME уже есть, пропускаю")
        return
    if src.count(RWC_ANCHOR) != 1:
        fail("RootWindowContainer.java: якорь в resolveSecondaryHomeActivity не найден "
             "или встречается не один раз, файл трогать не буду")
    for need in ("import android.content.pm.ResolveInfo;", "import android.util.Pair;",
                 "import android.util.Slog;", "import android.content.Intent;",
                 "import java.util.List;"):
        if need not in src:
            fail("RootWindowContainer.java: нет строки '" + need
                 + "', вставка не соберётся")
    RWC.write_text(src.replace(RWC_ANCHOR, RWC_ADD + RWC_ANCHOR, 1), encoding="utf-8")
    print("RootWindowContainer.java: в resolveSecondaryHomeActivity добавлена ветка HUD_HOME")


def main():
    need_file(BP, "Android.bp приложений Lixiang")
    need_file(MK, "carmedia_car_arm64.mk")
    need_file(RWC, "RootWindowContainer.java")
    need_blob(APPS / "PsgLauncher.apk", 62653166, "PsgLauncher.apk")
    need_blob(APPS / "HUD.apk", 43348726, "HUD.apk")
    # не наш файл (его завёл круг 71), поэтому только наличие, без сверки размера
    need_file(FRAMEWORK / "libLiSDKCamera.jar",
              "libLiSDKCamera.jar (классы com.lixiang.camera, их зовёт HUD; jar добавлен кругом 71)")
    patch_bp()
    patch_mk()
    patch_rwc()
    print()
    print("ГОТОВО. Что должна сделать главная сессия ПОМИМО сборки:")
    print("  в ~/.android/avd/lixiang-a11.avd/config.ini дописать восемь строк")
    print("    hw.display1.width = 2880")
    print("    hw.display1.height = 1620")
    print("    hw.display1.density = 160")
    print("    hw.display1.flag = 1737")
    print("    hw.display2.width = 800")
    print("    hw.display2.height = 320")
    print("    hw.display2.density = 160")
    print("    hw.display2.flag = 1737")
    print("  либо, не трогая config.ini, добавить в строку запуска эмулятора")
    print("    -multidisplay 1,2880,1620,160,1737 -multidisplay 2,800,320,160,1737")
    print("    (повторение ключа для двух экранов НЕ проверено, config.ini надёжнее)")


if __name__ == "__main__":
    main()
