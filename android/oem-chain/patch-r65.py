#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Круг 65. Пустой ящик приложений: в панели нечего показывать, потому что в образе почти нет
# приложений с меткой system_screen_show.
#
# СИМПТОМ (снимок экрана, шестая кнопка левого бара): ящик открывается, заголовки
# "Recently Opened" и "All" нарисованы, плиток нет.
#
# ПРИЧИНА (разобрано по байткоду Launcher8155F.apk из дампа машины,
# ~/Desktop/car-inventory/HU_SS2MAXF-full-20260906-011824/pull/system_ext/priv-app/Launcher8155F/):
#
#   1) Ящик рисует лаунчер (пакет com.android.launcher3), содержимое берётся из строк favorites
#      с container = CONTAINER_ALL_APP_PANEL = -0x6f = -111
#      (smali/com/android/launcher3/LauncherSettings$Favorites.smali строка 35).
#
#   2) База засевается ОДИН РАЗ при создании раскладкой res/xml/all_panel_apps.xml: 32 записи вида
#        <resolve launcher:container="-111" launcher:screen="0" launcher:x="4" launcher:y="0">
#            <favorite launcher:packageName="com.lixiang.car.dvr" />
#        </resolve>
#      Разбирает их DefaultLayoutParser$ResolveParser: если ни один дочерний favorite не
#      разрешается в установленную активити, метод возвращает -1 и в базу НЕ пишется ничего
#      (smali/com/android/launcher3/DefaultLayoutParser$ResolveParser.smali, строки 219..231).
#      То есть у отсутствующих приложений не остаётся даже пустого места.
#
#   3) Дальше, на каждой загрузке модели, лаунчер дописывает в ту же панель установленные
#      приложения, которых в базе нет: LauncherModel.addAndBindAddedWorkspaceItemsWhenLoad
#      ставит в очередь com.android.launcher3.lixiang.LiAddAllPanelItemsWhenLoadTask
#      (LauncherModel.smali строка 325), а тот кладёт плитку в первую свободную клетку
#      (методы findSpaceForItem / findNextAvailableIconSpaceInScreen, лог
#      "Can't find space to add the item").
#
#   4) Кого именно считать «своим», решает com.lixiang.applist.mode.LiAppFilter
#      (res/values/strings.xml: <string name="app_filter_class">com.lixiang.applist.mode.LiAppFilter</string>).
#      В методе support():
#         defaultMark = (ApplicationInfo.flags & FLAG_SYSTEM) != 0 ? false : true
#         return activityInfo.metaData.getBoolean("system_screen_show", defaultMark)
#      Для системного приложения без метки ответ ВСЕГДА false. Все приложения AOSP и почти вся
#      наша подборка Lixiang метки не несут и в ящик не попадут никогда.
#
# ЧТО СЕЙЧАС В ОБРАЗЕ (живой эмулятор emulator-5554, чтение базы лаунчера):
#   sqlite3 /data/data/com.android.launcher3/databases/launcher.db
#     "select _id,title,container,screen,cellX,cellY from favorites;"
#   1|Map|-111|0|0|0     com.liauto.onemap/.activity.MainActivity
#   2|AD|-111|0|1|0      com.liauto.onemap/.EidActivity
#   3|Browser|-111|0|5|0 com.lixiang.car.browser/.activity.MainActivity
#   4|Settings|-111|0|0|1 com.chehejia.car.carsettings/.presentation.SettingsActivity
#   5|TaskMaster|-111|1|1|0
#   6|Tune Master|-111|1|2|0
#   7|LIVIS|-111|0|2|0   com.chehejia.car.voicespace/.ui.activity.PrivacyBlankActivity
# То есть строк семь из тридцати двух. Утверждение «ни одно установленное приложение метку не
# несёт» неверно: dumpsys package вообще не печатает meta-data активити, поэтому та проверка
# ничего не показала. Метку несут ровно эти шесть установленных пакетов, седьмую строку (LIVIS)
# дописал фильтр в свободную клетку от неустановленного com.lixiang.car.x.svm.
#
# ПРАВКА: доложить в образ приложения машины, которые метку РЕАЛЬНО несут. Проверено дословно
# через aapt2 dump xmltree по AndroidManifest.xml каждого apk: meta-data system_screen_show
# value=true стоит внутри активити с intent-filter MAIN/LAUNCHER. Обязательные uses-library
# (effect-lib, com.lixiang.lass.framework, liauto.carengine, lixiang-framework) все объявлены в
# device/carmedia/lixiang/permissions/lixiang-libraries.xml и все jar лежат в framework/.
# Все девять apk содержат нативные библиотеки под arm64-v8a.
#
# ПОЧЕМУ ИМЕННО ЭТИ ДЕВЯТЬ: они есть в заводской раскладке all_panel_apps.xml, они родные
# лишиановские (не требуют входа в китайские аккаунты, в отличие от QQMusic, NetEase, iQiyi,
# Tencent, Bilibili) и они самые лёгкие. Тяжёлые из той же раскладки специально НЕ берём:
# carcenter 175 МБ, HelpCenter 121 МБ, X01Svm 119 МБ, Weather 101 МБ, PaintingMaster 67 МБ.
# Отдельно НЕ берём CommonPlayer: у него метка стоит в значении false, то есть машина сама
# прячет его из ящика.
#
# ПРО СБРОС ДАННЫХ ЛАУНЧЕРА: он НЕ нужен для того, чтобы плитки появились. Путь дописывания
# (пункт 3 выше) отрабатывает на каждой загрузке модели, и живая база это подтверждает строкой
# LIVIS, которой в all_panel_apps.xml нет вовсе. Сброс нужен только если хочется ЗАВОДСКИХ
# координат: посев из all_panel_apps.xml идёт один раз при создании базы, он уже прошёл на
# системе без этих пакетов, поэтому новые плитки лягут в первые свободные клетки, а не туда,
# где они стоят на настоящей машине. Данные пользователя чистить самим нельзя.
#
# ЧЕСТНАЯ ОГОВОРКА: эта правка удлиняет СПИСОК, но не доказано, что после неё появятся ПЛИТКИ.
# Живой лог фильтра (adb logcat -s AppFilter, окно с 09-09 16:51:16) показывает ровно семь строк
# "result =true" и ровно семь строк в базе, то есть содержимое списка сейчас не пустое, а плиток
# на экране всё равно нет. Значит, обрыв дальше по дороге от базы к экрану, и там стоит
# подозрение из круга 49: "AppMessageReceiver: on_all_app_list failed". Проверить это в текущем
# логе не удалось: за всё окно (40509 строк) нет ни одного упоминания all_app_list и AllAppUI,
# то есть ящик при мне никто не открывал.
#
# ИДЕМПОТЕНТНОСТЬ: перед каждой вставкой проверяется, нет ли уже такого имени модуля.
# Часть модулей (например LiDisCharger) может добавить параллельный круг, тогда мы её пропустим.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
LIX = ROOT / "device/carmedia/lixiang"
BP = LIX / "Android.bp"
MK = LIX / "carmedia_car_arm64.mk"
APPS = LIX / "apps"

# (модуль, файл apk, privileged, размер в байтах, пакет, откуда в дампе, короткое описание)
# privileged повторяет место приложения на настоящей машине: priv-app -> true, app -> false.
NEW_APPS = [
    ("ChjBTPhone", "ChjBTPhone.apk", True, 17129896,
     "com.chehejia.car.btphone", "system/system/priv-app/ChjBTPhone",
     "телефон по Bluetooth, заводская клетка экран 0 x2 y1"),
    ("SSLink", "SSLink.apk", True, 19474580,
     "com.lixiang.sslink", "system/system/priv-app/SSLink",
     "связь с телефоном, заводская клетка экран 2 x1 y0"),
    ("X01FMRadio", "X01FMRadio.apk", True, 27726231,
     "com.lixiang.fmradio", "system/system/priv-app/X01FMRadio",
     "радио, заводская клетка экран 1 x5 y0"),
    ("DVR", "DVR.apk", False, 31568105,
     "com.lixiang.car.dvr", "system/system/app/DVR",
     "видеорегистратор, заводская клетка экран 0 x4 y0"),
    ("WirelessCast", "WirelessCast.apk", True, 32515731,
     "com.lixiang.wirelesscast", "system/system/priv-app/WirelessCast",
     "беспроводная трансляция, заводская клетка экран 1 x4 y2"),
    ("ShareScreen", "ShareScreen.apk", True, 33176253,
     "com.lixiang.sharescreen", "system/system/priv-app/ShareScreen",
     "показ экрана, заводская клетка экран 1 x5 y2"),
    ("LiDisCharger", "LiDisCharger.apk", True, 38399053,
     "com.lixiang.car.discharger", "system/system/priv-app/LiDisCharger",
     "внешняя розетка машины, заводская клетка экран 0 x5 y1"),
    ("BluetoothMusic", "BluetoothMusic.apk", False, 44760723,
     "com.lixiang.car.bluetoothmusic", "system/system/app/BluetoothMusic",
     "музыка по Bluetooth, заводская клетка экран 1 x3 y0"),
    ("AppStore", "AppStore.apk", True, 46681457,
     "com.lixiang.appstore", "system/system/priv-app/AppStore",
     "магазин приложений, заводская клетка экран 1 x0 y1; заодно должен убрать "
     "строку 'appstore not exist,unlawful register'"),
]

BP_BLOCK = """
// carmedia (круг 65): {desc}.
// Пакет {pkg}, метка system_screen_show=true на пусковой активити (проверено aapt2),
// из дампа {src}.
android_app_import {{
    name: "{name}",
    apk: "apps/{apk}",
    certificate: "platform",
    privileged: {priv},
    dex_preopt: {{
        enabled: false,
    }},
}}
"""

MK_HEADER = """
# carmedia (круг 65): приложения машины для ящика приложений (шестая кнопка левого бара).
# Панель показывает только те приложения, у чьей пусковой активити есть
# meta-data system_screen_show=true (см. com.lixiang.applist.mode.LiAppFilter в Launcher8155F).
# Без них в ящике рисуются только заголовки. Подробности в patch-r65.py.
PRODUCT_PACKAGES += \\
"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def check_apks():
    if not APPS.is_dir():
        fail("нет каталога " + str(APPS))
    bad = []
    for name, apk, priv, size, pkg, src, desc in NEW_APPS:
        f = APPS / apk
        if not f.is_file():
            bad.append("нет файла " + str(f))
            continue
        real = f.stat().st_size
        if real != size:
            bad.append("размер %s: ожидался %d, на диске %d" % (f, size, real))
    if bad:
        fail("apk не залиты или залиты не те:\n  " + "\n  ".join(bad) +
             "\nЗалить из дампа ~/Desktop/car-inventory/HU_SS2MAXF-full-20260906-011824/pull, "
             "командой COPYFILE_DISABLE=1 tar, затем find <каталог> -name '._*' -delete")


def patch_bp():
    if not BP.is_file():
        fail("не найден " + str(BP))
    src = BP.read_text(encoding="utf-8")
    if "android_app_import {" not in src:
        fail("Android.bp: не вижу ни одного android_app_import, это не тот файл")

    added = []
    skipped = []
    for name, apk, priv, size, pkg, dumpsrc, desc in NEW_APPS:
        if ('name: "%s"' % name) in src:
            skipped.append(name)
            continue
        src += BP_BLOCK.format(name=name, apk=apk, priv=("true" if priv else "false"),
                               pkg=pkg, src=dumpsrc, desc=desc)
        added.append(name)

    if added:
        BP.write_text(src, encoding="utf-8")
        print("Android.bp: добавлены модули: " + ", ".join(added))
    if skipped:
        print("Android.bp: уже были на месте, пропущены: " + ", ".join(skipped))
    if not added and not skipped:
        fail("Android.bp: список приложений в patch-r65.py пуст, это ошибка в самом скрипте")
    return added


def patch_mk():
    if not MK.is_file():
        fail("не найден " + str(MK))
    src = MK.read_text(encoding="utf-8")
    if "PRODUCT_PACKAGES" not in src:
        fail("carmedia_car_arm64.mk: не вижу PRODUCT_PACKAGES, это не тот файл")

    lines = src.splitlines()
    present = set()
    for ln in lines:
        t = ln.strip().rstrip("\\").strip()
        if t in [a[0] for a in NEW_APPS]:
            present.add(t)
        if t.startswith("PRODUCT_PACKAGES") and "+=" in t:
            for w in t.split("+=", 1)[1].replace("\\", " ").split():
                if w in [a[0] for a in NEW_APPS]:
                    present.add(w)

    missing = [a[0] for a in NEW_APPS if a[0] not in present]
    if not missing:
        print("carmedia_car_arm64.mk: все модули уже в PRODUCT_PACKAGES, пропускаю")
        return

    block = MK_HEADER + "".join("    %s \\\n" % n for n in missing[:-1]) + "    %s\n" % missing[-1]
    if not src.endswith("\n"):
        src += "\n"
    MK.write_text(src + block, encoding="utf-8")
    print("carmedia_car_arm64.mk: в PRODUCT_PACKAGES добавлены: " + ", ".join(missing))
    if len(missing) != len(NEW_APPS):
        already = [a[0] for a in NEW_APPS if a[0] in present]
        print("carmedia_car_arm64.mk: уже были на месте: " + ", ".join(already))


def main():
    check_apks()
    added = patch_bp()
    patch_mk()
    total = sum(a[3] for a in NEW_APPS)
    mine = sum(a[3] for a in NEW_APPS if a[0] in added)
    print()
    print("Вес всех девяти apk из таблицы: %.1f МБ (%.1f МиБ)." % (total / 1e6, total / 1048576.0))
    print("Из них добавлено ЭТИМ запуском: %.1f МБ (%.1f МиБ), модулей %d."
          % (mine / 1e6, mine / 1048576.0, len(added)))
    print("Разница это модули, которые уже добавил параллельный круг (например LiDisCharger).")
    print("Раздел super: BOARD_SUPER_PARTITION_SIZE = 8598323200 байт (BoardConfig.mk строка 33).")
    print("Образы прошлой сборки в out/target/product/emulator64_arm64:")
    print("  system.img 3536166912 + vendor.img 1281900544 + product.img 196624384")
    print("  + system_ext.img 63176704 = 5 078 568 544 байт, то есть занято около 4,73 ГиБ,")
    print("  а не 7,2 ГБ, как сказано в общем описании круга. Запас порядка 3,2 ГиБ.")
    print()
    print("Проверка после сборки:")
    print("  adb shell sqlite3 /data/data/com.android.launcher3/databases/launcher.db \\")
    print("    'select _id,title,container,screen,cellX,cellY from favorites;'")
    print("  строк с container=-111 должно стать заметно больше семи;")
    print("  в логе фильтра: adb logcat -s AppFilter -> 'result componentName =..., result =true'")
    print("  для добавленных пакетов.")
    print("Сброс данных лаунчера НЕ требуется: дописывание идёт на каждой загрузке модели.")
    print("Он нужен только ради заводских координат плиток из res/xml/all_panel_apps.")


if __name__ == "__main__":
    main()
