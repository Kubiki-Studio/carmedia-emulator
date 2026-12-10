#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Круг 106: штатный док и климат пассажирского экрана.

В дампе машины нижний RustFunAppPanel получает шесть последних приложений из
COPILOT-профиля, кнопку всех приложений и NavigationHvacCopilotGroup. В
эмуляторе есть только user 0, поэтому FunHotSeatContainerManager и
FunAllAppContainerManager смотрели в пустые контейнеры, а HVAC рисовался через
SurfaceTexture, прозрачную на goldfish.

Правка сохраняет штатный протокол Rust-панели:
  * FunAllAppContainerManager читает заполненный контейнер user 0 (-111);
  * FunHotSeatContainerManager подписывается на RecentViewManager, оставляет
    его порядок, но берёт готовые иконку/intent/title из списка all-apps;
  * в док отправляется полный снимок из шести элементов после завершения
    первичного binding;
  * Android-view климата дополнительно рисуется обычным Canvas и размещается в
    отдельном правом нижнем NAVIGATION_BAR_PANEL, сохраняя штатные обработчики;
  * отступ HVAC исправлен для видимой области высотой 160 px.

APK в исходном образе обфусцирует имя layout как res/zz.xml. Payload содержит
тот же compiled XML из пересобранного APK; resources.arsc не меняется.
AOSP android_app_import сам переподписывает APK platform-ключом.

Применение: python3 patch-r106-passenger-bottom-bar.py /build/aosp
"""

import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
APK = ROOT / "device/carmedia/lixiang/apps/Launcher8155F.apk"
PAYLOAD = HERE / "r106"

REPLACEMENTS = {
    "classes.dex": (
        "535bc169293746b457bb040475ec52c6",
        "369f209c265cf45e6dad91c365540f39",
        PAYLOAD / "classes.dex",
    ),
    "classes3.dex": (
        "b629ed0c22c29cf5beca24c9a9e5c288",
        "fa0fc892435afaf5d130fc8a3b0bdfb6",
        PAYLOAD / "classes3.dex",
    ),
    "res/zz.xml": (
        "f6ea8504e7a185ad6cb3955208834660",
        "0a1fa1c07781c381fdbb0a9e7bda8db0",
        PAYLOAD / "rust_fun_app_container.binxml",
    ),
}


def md5(data):
    return hashlib.md5(data).hexdigest()


def die(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def clone_info(info):
    result = zipfile.ZipInfo(info.filename, date_time=info.date_time)
    result.compress_type = info.compress_type
    result.comment = info.comment
    result.extra = info.extra
    result.create_system = info.create_system
    result.create_version = info.create_version
    result.extract_version = info.extract_version
    result.flag_bits = info.flag_bits
    result.internal_attr = info.internal_attr
    result.external_attr = info.external_attr
    return result


def find_zipalign():
    candidate = ROOT / "out/host/linux-x86/bin/zipalign"
    if candidate.is_file():
        return str(candidate)
    result = os.environ.get("ZIPALIGN") or shutil.which("zipalign")
    if result:
        return result
    die("не найден zipalign; без выравнивания native-библиотек APK использовать нельзя")


def main():
    if not APK.is_file():
        die("не найден " + str(APK))

    payload = {}
    for entry, (_old_md5, new_md5, path) in REPLACEMENTS.items():
        if not path.is_file():
            die("не найден payload " + str(path))
        data = path.read_bytes()
        if md5(data) != new_md5:
            die("неверный payload %s: md5 %s" % (path, md5(data)))
        payload[entry] = data

    with zipfile.ZipFile(APK) as archive:
        names = archive.namelist()
        missing = [entry for entry in REPLACEMENTS if entry not in names]
        if missing:
            die("в APK отсутствуют записи: " + ", ".join(missing))
        current = {entry: md5(archive.read(entry)) for entry in REPLACEMENTS}

    if all(current[e] == REPLACEMENTS[e][1] for e in REPLACEMENTS):
        print("пассажирский док r106 уже установлен, ничего не делаю")
        return
    unexpected = [
        "%s=%s" % (entry, current[entry])
        for entry, (old_md5, _new_md5, _path) in REPLACEMENTS.items()
        if current[entry] != old_md5
    ]
    if unexpected:
        die("неожиданная или частично применённая версия APK: " + ", ".join(unexpected))

    backup = Path(os.environ.get("R106_BACKUP", str(APK) + ".before-r106"))
    if not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(APK, backup)
        print("копия исходного APK: " + str(backup))

    unaligned = APK.with_suffix(".r106-unaligned")
    aligned = APK.with_suffix(".r106-aligned")
    for path in (unaligned, aligned):
        if path.exists():
            path.unlink()

    with zipfile.ZipFile(APK) as source, zipfile.ZipFile(unaligned, "w") as dest:
        for info in source.infolist():
            data = payload.get(info.filename, source.read(info.filename))
            dest.writestr(clone_info(info), data)

    zipalign = find_zipalign()
    subprocess.run([zipalign, "-f", "-p", "4", str(unaligned), str(aligned)], check=True)
    subprocess.run([zipalign, "-c", "-p", "4", str(aligned)], check=True)
    unaligned.unlink()

    with zipfile.ZipFile(backup) as before, zipfile.ZipFile(aligned) as after:
        before_info = before.infolist()
        after_info = after.infolist()
        if [i.filename for i in before_info] != [i.filename for i in after_info]:
            die("после пересборки изменился список записей APK")
        changed = [
            left.filename
            for left, right in zip(before_info, after_info)
            if left.CRC != right.CRC or left.compress_type != right.compress_type
        ]
        if changed != list(REPLACEMENTS):
            die("изменились не те записи APK: " + repr(changed))
        for entry, (_old_md5, new_md5, _path) in REPLACEMENTS.items():
            if md5(after.read(entry)) != new_md5:
                die("проверка не увидела новый " + entry)

    aligned.replace(APK)
    print("пропатчен: %s" % APK)
    print("заменены только: " + ", ".join(REPLACEMENTS))
    print("после сборки проверить display 1: шесть recent-иконок, all-apps и интерактивный HVAC")


if __name__ == "__main__":
    main()
