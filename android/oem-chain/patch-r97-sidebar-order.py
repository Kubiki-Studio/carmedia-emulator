#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# carmedia (круг 97): порядок карточек главного экрана по умолчанию, как на машине.
#
# СИМПТОМ: в раскладке 2/3 первой карточкой справа от закреплённой панели идёт карта (OneMapWidget),
#   за ней «горячие темы», и только потом часы с погодой и компасом и поездка с шинами.
#   На машине (screens/display-19261220808869000.png в дампе HU_SS2MAXF-full-20260906-011824)
#   сразу за левой карточкой идут часы с погодой и компасом, потом поездка с шинами.
# ГДЕ ЗАДАНО: сайдбар (com.lixiang.sidebar, LiSideBarFront.apk) при первом запуске заполняет
#   li_launcher.db (таблица favorites) из res/xml/workspace_widgets.xml (контейнер -100, режим 2/3)
#   и res/xml/full_mode_workspace_widgets.xml (контейнер -101, режим 3/3). В apk имена ресурсов
#   сжаты: это res/nb.xml и res/Qa.xml (aapt2 dump resources: 0x7f110004 и 0x7f110002).
# ПРАВКА: в двух бинарных xml меняем только атрибут launcher:x у нужных карточек. Значение x там
#   строка из пула строк ("0", "1", ...), поэтому просто перенаправляем ссылку на другую
#   уже существующую строку: размер файлов и остальные записи apk не меняются.
#   Режим 2/3 (-100): погода+компас x0, поездка+шины x1, карта x2, горячие темы x3, дальше как было.
#   Режим 3/3 (-101): кемпинг x0, машина (EidWidget) x1, погода+медиа x2, поездка+шины x3, карта x4,
#   горячие темы x5, дальше как было.
# ВАЖНО: действует только на новую базу сайдбара (чистый userdata). В уже запущенном эмуляторе
#   порядок хранится в li_launcher.db, его правят отдельно (UPDATE favorites SET cellX=...).
# ИНТЕГРАЦИЯ: apk идёт в образ через android_app_import "LiSideBarFront" (certificate "platform"),
#   сборка сама переподпишет apk. Остальные записи apk (в том числе dex, если его меняет другая
#   правка) переносятся как есть.
# Применение: AOSP_ROOT=/build/aosp python3 patch-r97-sidebar-order.py
import os, shutil, struct, subprocess, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("AOSP_ROOT", "."))
APK = ROOT / "device/carmedia/lixiang/apps/LiSideBarFront.apk"
BACKUP = HERE / "LiSideBarFront.apk.before-sidebar-order"

W = "com.lixiang.car.systemwidgets.weather.widget.SystemWeatherWidget"
C = "com.lixiang.car.systemwidgets.compass.widget.SystemCompassWidget"
TRIP = "com.lixiang.vehicle.widget.ui.VehicleCentreTripWidget"
TIRE = "com.lixiang.vehicle.widget.ui.VehicleCentreTireWidget"
MAP = "com.liauto.onemap.widget.OneMapWidget"
HOT = "com.chehejia.car.voicespace.hotTopic.widget.HotTopicWidgetProvider"
CAMP = "com.lixiang.car.systemwidgets.camp.card.SystemCampWidget"
EID = "com.liauto.onemap.widget.eid.EidWidget"
MEDIA = "com.lixiang.car.mediabar.LauncherMediaBarWidget"

# имя записи в apk -> (контейнер для проверки, {className: новый x})
TARGETS = {
    "res/nb.xml": ("-100", {W: 0, C: 0, TRIP: 1, TIRE: 1, MAP: 2, HOT: 3}),
    "res/Qa.xml": ("-101", {CAMP: 0, EID: 1, W: 2, MEDIA: 2, TRIP: 3, TIRE: 3, MAP: 4, HOT: 5}),
}

RES_STRING_POOL, RES_XML_START_ELEMENT = 0x0001, 0x0102
TYPE_STRING, TYPE_INT_DEC = 0x03, 0x10


def die(msg):
    print("ОШИБКА: " + msg)
    sys.exit(1)


def read_pool(buf, off):
    _t, hsize, _size, count, _styles, flags, sstart, _ = struct.unpack_from("<HHIIIIII", buf, off)
    utf8 = bool(flags & 0x100)
    offs = struct.unpack_from("<%dI" % count, buf, off + hsize)
    base = off + sstart
    out = []
    for o in offs:
        p = base + o
        if utf8:
            n = buf[p]; p += 2 if n & 0x80 else 1          # длина в символах
            n = buf[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | buf[p + 1]; p += 2
            else:
                p += 1
            out.append(buf[p:p + n].decode("utf-8"))
        else:
            n = struct.unpack_from("<H", buf, p)[0]; p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", buf, p)[0]; p += 2
            out.append(buf[p:p + 2 * n].decode("utf-16-le"))
    return out


def patch_axml(data, container, want):
    """Вернуть (новые байты, число изменённых атрибутов, текущие x по className)."""
    buf = bytearray(data)
    t, hsize, total = struct.unpack_from("<HHI", buf, 0)
    if t != 0x0003:
        die("не бинарный xml")
    pool, off, changed, seen = None, hsize, 0, {}
    while off < total:
        ct, ch, cs = struct.unpack_from("<HHI", buf, off)
        if ct == RES_STRING_POOL:
            pool = read_pool(buf, off)
            idx = {s: i for i, s in enumerate(pool)}
        elif ct == RES_XML_START_ELEMENT:
            ext = off + ch
            a_start, a_size, a_count = struct.unpack_from("<HHH", buf, ext + 8)
            attrs = {}
            for k in range(a_count):
                ao = ext + a_start + k * a_size
                name, raw = struct.unpack_from("<iI", buf, ao + 4)
                attrs[pool[name]] = (ao, raw)
            if "className" in attrs and "x" in attrs:
                cls = pool[attrs["className"][1]]
                if "container" in attrs and pool[attrs["container"][1]] != container:
                    die("контейнер у %s не %s" % (cls, container))
                ao = attrs["x"][0]
                dtype = buf[ao + 15]
                cur = struct.unpack_from("<i", buf, ao + 16)[0]
                seen[cls] = pool[cur] if dtype == TYPE_STRING else str(cur)
                if cls in want and seen[cls] != str(want[cls]):
                    new = str(want[cls])
                    if dtype == TYPE_STRING:
                        if new not in idx:
                            die("в пуле строк нет \"%s\"" % new)
                        struct.pack_into("<I", buf, ao + 8, idx[new])
                        struct.pack_into("<I", buf, ao + 16, idx[new])
                    elif dtype == TYPE_INT_DEC:
                        struct.pack_into("<i", buf, ao + 16, want[cls])
                    else:
                        die("неожиданный тип x у %s: 0x%x" % (cls, dtype))
                    changed += 1
        off += cs
    missing = [c for c in want if c not in seen]
    if missing:
        die("в раскладке нет карточек: " + ", ".join(missing))
    return bytes(buf), changed


def main():
    if not APK.is_file():
        die("не найден " + str(APK))
    new_entries = {}
    with zipfile.ZipFile(APK) as z:
        for name, (container, want) in TARGETS.items():
            data, n = patch_axml(z.read(name), container, want)
            if n:
                new_entries[name] = data
            print("%s (контейнер %s): изменено атрибутов x: %d" % (name, container, n))
    if not new_entries:
        print("порядок карточек уже как на машине, ничего не делаю")
        return
    if not BACKUP.exists():
        shutil.copy2(APK, BACKUP)
    tmp = APK.with_suffix(".unaligned")
    with zipfile.ZipFile(APK) as src, zipfile.ZipFile(tmp, "w") as dst:
        for info in src.infolist():
            ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            ni.compress_type = info.compress_type
            ni.external_attr = info.external_attr
            dst.writestr(ni, new_entries.get(info.filename) or src.read(info.filename))
    za = ROOT / "out/host/linux-x86/bin/zipalign"
    za = str(za) if za.exists() else (os.environ.get("ZIPALIGN") or shutil.which("zipalign"))
    if not za:
        die("нет zipalign")
    aligned = APK.with_suffix(".aligned")
    subprocess.check_call([za, "-f", "-p", "4", str(tmp), str(aligned)])
    subprocess.check_call([za, "-c", "-p", "4", str(aligned)])
    tmp.unlink()
    aligned.replace(APK)
    print("пропатчен: %s" % APK)
    print()
    print("Проверка после сборки на чистом userdata (adb -s emulator-5554):")
    print("  shell sqlite3 -readonly /data/data/com.lixiang.sidebar/databases/li_launcher.db \\")
    print("    'select container,cellX,cellY,coalesce(appWidgetProvider,intent) from favorites order by container,cellX,cellY'")
    print("  у -100 первыми погода и компас (cellX 0), поездка и шины (cellX 1), карта cellX 2")


if __name__ == "__main__":
    main()
