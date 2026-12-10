#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Круг 78. Ящик приложений: строка "Recently Opened" пустая, потому что лаунчеру не хватает
# шестого кандидата.
#
# ЧТО БЫЛО ЗАЯВЛЕНО И ЧТО ОКАЗАЛОСЬ (живой эмулятор emulator-5554, 2026-09-10):
#   Заявка: "ящик открывается, заголовки Recently Opened и All есть, плиток нет".
#   На текущем образе это НЕ воспроизводится. Плитки в разделе All рисуются:
#   Map, AD, LIVIS, DVR, Browser, Settings, Phone, Discharger на первой странице, дальше ещё страницы
#   (снимки экрана drawer_s.png и drawer2_s.png, второй снят после перезапуска процесса лаунчера).
#   В базе 16 строк container=-111:
#     sqlite3 /data/data/com.android.launcher3/databases/launcher.db
#       "select _id,title,container from favorites where container=-111;"   -> 16 строк
#   Старое подозрение "AppMessageReceiver: on_all_app_list failed" на текущем образе не подтвердилось,
#   при старте лаунчера (pid 19027) все три посылки проходят:
#     I/GrtMessageSend: sendRustAppInfos: type = 20000json = {"infos":[{"cell_x":0,... "mask":"main_mask" ...
#     I/RustLauncher3: AppMessageReceiver: on_all_app_list success      (три раза подряд)
#     I/RustLauncher3: BaseActivity: on_all_app_list_inner
#   То есть путь база -> Java -> JSON -> Rust -> экран для All сейчас рабочий. Круг 65 (доложил
#   приложения с меткой system_screen_show) и собранный с ним образ это и починили.
#
# ЧТО НА САМОМ ДЕЛЕ ПУСТОЕ: строка "Recently Opened". В логе при каждом изменении задач:
#     I/NavApp.RecentViewPresenter: packageName: com.lixiang.appstore
#     I/NavApp.RecentViewPresenter: packageName: com.lixiang.car.taskmaster
#     I/NavApp.RecentViewPresenter: packageName: com.lixiang.car.tuning
#     I/NavApp.RecentViewPresenter: packageName: com.lixiang.car.browser
#     I/NavApp.RecentViewPresenter: packageName: com.lixiang.sharescreen
#     I/RustRecentContainerManager: bindItems: items = [... 6 штук, последняя targetComponent=null ...]
#     I/RustRecentContainerManager: bindItems return :5
#   и посылки в Rust нет вовсе (ни одной строки on_recent_app_list).
#
# ПРИЧИНА (smali Launcher8155F.apk, classes2/classes3):
#   1) com.lixiang.applist.rust.allapp.RustRecentContainerManager$2.updateRecent:
#        if (list.size() < 6) { Log.i(TAG, "bindItems return :" + size); return; }
#      и то же в RustRecentContainerManager.bindItemInfos ("bindItemInfos: shortcuts is null or size < 6").
#      Строка недавних отправляется в Rust только если кандидатов ровно шесть.
#   2) Кандидатов собирает com.lixiang.applist.recents.RecentViewManager: недавние задачи
#      (минус EXCLUDE_PKG: sidebar, launcher3, x.svm, eid, psglauncher, provision, onemap, carsettings)
#      плюс сохранённый список из prefs "recent_app" плюс ВСЕГДА жёсткий список DEFAULT_PKG
#      (getFromLocal: split(",") затем addAll(DEFAULT_PKG)), дальше makeRecentAppsToItems оставляет
#      только установленные и прошедшие LiRecentAppFilter (метка system_screen_show).
#      DEFAULT_PKG в прошивке: carcenter, appstore, qqmusic, neteasemusic, x.video, x.tencentvideo,
#      paintingmaster, taskmaster, tuning, browser, weather, sharescreen, helpcenter (13 штук).
#      На машине стоят все 13, так что шесть есть всегда. У нас стоят пять из них
#      (appstore, taskmaster, tuning, browser, sharescreen), шестой слот остаётся с intent=null,
#      его отбрасывают, выходит 5 < 6 и строка не отправляется.
#   ПРОВЕРЕНО ОПЫТОМ на живом эмуляторе: после am start com.lixiang.car.dvr/.activity.home.MainActivity
#   кандидатов стало шесть и сразу:
#     I/RustRecentContainerManager: bindItemInfos: sendRecentRustAppInfos {"infos":[{"cell_x":0,... "title":"DVR" ...
#     I/RustLauncher3: AppMessageReceiver: on_recent_app_list success
#   То есть Rust-часть строку недавних принимает, не хватает только шестого кандидата.
#
# ПРАВКА: дописать в DEFAULT_PKG (конструктор RecentViewManager, после com.lixiang.car.helpcenter)
# семь приложений машины, которые в образе УЖЕ стоят (круг 65) и проходят фильтр
# (AppFilter/LiRecentAppFilter "result =true" в логе):
#   com.lixiang.car.dvr, com.chehejia.car.btphone, com.lixiang.fmradio, com.lixiang.car.bluetoothmusic,
#   com.lixiang.wirelesscast, com.lixiang.sslink, com.lixiang.car.discharger.
# Почему так, а не снять порог 6: с шестью элементами Rust-часть уже проверена (on_recent_app_list
# success выше), а как она поведёт себя на пяти, неизвестно; на машине меньше шести не бывает.
# Неустановленные пакеты из списка отбрасываются самим лаунчером (getActivityList пустой),
# так что лишние имена безвредны. Работает и на уже заполненных данных: DEFAULT_PKG дописывается
# к сохранённому списку при каждом чтении.
#
# КАК СДЕЛАНО: в apk меняется ТОЛЬКО classes2.dex. Готовый classes2.dex собран на маке
# (apktool 2.12.0: apktool d -r серверного apk, правка smali, apktool b, из результата взят
# только classes2.dex), лежит рядом со скриптом: r78/classes2.dex. Смали-разница с исходником:
# только семь вставок "# carmedia r78" в RecentViewManager.<init>.
# Скрипт берёт device/carmedia/lixiang/apps/Launcher8155F.apk (он уже отличается от дампа:
# там без META-INF и с изменённым lib/arm64-v8a/libinterface.so, это сохраняется как есть),
# подменяет одну запись, сохраняя порядок и способ хранения всех 1971 записей (всё STORED,
# extractNativeLibs=false), потом zipalign -p 4 (библиотеки должны лечь по границе страницы).
# Подпись не нужна: в Android.bp у Launcher8155F certificate: "platform", сборка переподписывает сама.
# Прибавка к образу около 23 КБ.
#
# ИДЕМПОТЕНТНОСТЬ: если в apk уже наш classes2.dex, скрипт ничего не делает. Если там ни исходный,
# ни наш, скрипт останавливается и ничего не трогает.
#
# НЕ ЗАКРЫТО ЭТИМ КРУГОМ (записано, не доказано):
#   - Под карточкой ящика (между её низом и нижним баром) видна верхняя строка следующей страницы
#     (плитки Tune Master, Bluetooth Music, FM, App Store, WirelessCast). Похоже на отсутствие
#     обрезки по границам пейджера в Rust-части; на машине кадра с открытым ящиком нет, сравнить
#     не с чем.
#   - Фон справа от карточки чёрный (размытие фона, BlurController, у нас не работает).

import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
APK = ROOT / "device/carmedia/lixiang/apps/Launcher8155F.apk"
HERE = Path(__file__).resolve().parent
NEW_DEX = HERE / "r78" / "classes2.dex"
BACKUP = HERE / "r78" / "Launcher8155F.apk.before-r78"

ENTRY = "classes2.dex"
ORIG_DEX_MD5 = "498b7091fbf5889a5736485496598696"   # classes2.dex из дампа и из apps/ на сервере
NEW_DEX_MD5 = "bfb69277d7d5d6ce16366f6b66f9c9ac"    # наш, с дописанным DEFAULT_PKG
NEW_DEX_SIZE = 6256264


def die(msg):
    print("ОСТАНОВКА: " + msg)
    sys.exit(1)


def md5(b):
    return hashlib.md5(b).hexdigest()


def find_zipalign():
    cand = ROOT / "out/host/linux-x86/bin/zipalign"
    if cand.is_file():
        return str(cand)
    w = shutil.which("zipalign")
    if w:
        return w
    die("не найден zipalign (ни %s, ни в PATH); без выравнивания библиотек apk ставить нельзя" % cand)


def main():
    if not APK.is_file():
        die("нет %s" % APK)
    with zipfile.ZipFile(APK) as z:
        names = z.namelist()
        if ENTRY not in names:
            die("в %s нет записи %s" % (APK, ENTRY))
        cur = md5(z.read(ENTRY))
    if cur == NEW_DEX_MD5:
        print("уже применено: в %s наш %s (%s)" % (APK.name, ENTRY, cur))
        return
    if cur != ORIG_DEX_MD5:
        die("%s в %s неожиданный (md5 %s), ждал исходный %s; кто-то уже менял лаунчер, "
            "разберись руками" % (ENTRY, APK, cur, ORIG_DEX_MD5))

    if not NEW_DEX.is_file():
        die("нет %s (залей рядом со скриптом)" % NEW_DEX)
    new = NEW_DEX.read_bytes()
    if len(new) != NEW_DEX_SIZE or md5(new) != NEW_DEX_MD5:
        die("%s не тот: размер %d md5 %s" % (NEW_DEX, len(new), md5(new)))

    if not BACKUP.exists():
        shutil.copy2(APK, BACKUP)
        print("копия исходного apk: %s" % BACKUP)

    tmp = APK.with_name(APK.name + ".r78tmp")
    aligned = APK.with_name(APK.name + ".r78aligned")
    for p in (tmp, aligned):
        if p.exists():
            p.unlink()

    with zipfile.ZipFile(APK) as src, zipfile.ZipFile(tmp, "w") as dst:
        for info in src.infolist():
            data = new if info.filename == ENTRY else src.read(info.filename)
            ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            ni.compress_type = info.compress_type
            ni.external_attr = info.external_attr
            ni.create_system = info.create_system
            dst.writestr(ni, data)

    za = find_zipalign()
    subprocess.run([za, "-p", "-f", "4", str(tmp), str(aligned)], check=True)
    subprocess.run([za, "-c", "-p", "4", str(aligned)], check=True)
    tmp.unlink()

    # сверка: те же записи в том же порядке, тот же способ хранения, изменилась только одна
    with zipfile.ZipFile(BACKUP) as a, zipfile.ZipFile(aligned) as b:
        ia, ib = a.infolist(), b.infolist()
        if [i.filename for i in ia] != [i.filename for i in ib]:
            die("после пересборки поменялся список записей, apk не трогаю")
        changed = [x.filename for x, y in zip(ia, ib)
                   if x.CRC != y.CRC or x.compress_type != y.compress_type]
        if changed != [ENTRY]:
            die("после пересборки изменились не те записи: %s" % changed[:10])
        if md5(b.read(ENTRY)) != NEW_DEX_MD5:
            die("в собранном apk не наш classes2.dex")

    aligned.replace(APK)
    print("пропатчен: %s, заменён %s (%s -> %s), размер apk %d байт"
          % (APK, ENTRY, ORIG_DEX_MD5, NEW_DEX_MD5, APK.stat().st_size))
    print("проверка после сборки:")
    print("  adb logcat | grep -E 'bindItems return|sendRecentRustAppInfos|on_recent_app_list'")
    print("  ждём sendRecentRustAppInfos и 'on_recent_app_list success' без запуска приложений руками,")
    print("  и шесть плиток в строке Recently Opened при открытом ящике (шестая кнопка левого бара).")


if __name__ == "__main__":
    main()
