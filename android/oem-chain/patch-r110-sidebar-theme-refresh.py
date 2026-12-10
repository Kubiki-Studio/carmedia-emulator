#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# carmedia (круг 110): обновление подложки MainSidePanel при смене Light/Dark.
#
# r105 разрешал color/sidebar_background в ARGB один раз внутри SideCard.show().
# Штатное переключение темы не пересоздаёт MainSidePanel, поэтому сохранённый ColorDrawable
# продолжал рисовать прежний цвет. Новая версия SideCard регистрирует ComponentCallbacks и
# при onConfigurationChanged повторно разрешает тот же ресурс из values/values-night.

import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("AOSP_ROOT", sys.argv[1] if len(sys.argv) > 1 else "."))
APK = ROOT / "device/carmedia/lixiang/apps/LiSideBarFront.apk"
NEW_C4 = HERE / "sidecard/classes4.dex"
EXPECTED_C2_MD5 = {
    "f804941614f6fa26b5a76662b52a31ee",  # r93
    "39f58f9d76e19d8952272bd747714567",  # r103
}
OLD_C4_MD5 = "a64250541dfc9625bc97a0f872736417"
NEW_C4_MD5 = "9353597ee568e25c06ac895059efd42c"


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


def main():
    if not APK.is_file():
        die("не найден " + str(APK))
    replacement = NEW_C4.read_bytes()
    if md5(replacement) != NEW_C4_MD5:
        die("sidecard/classes4.dex не тот (md5 %s)" % md5(replacement))

    with zipfile.ZipFile(APK) as archive:
        if "classes2.dex" not in archive.namelist() or "classes4.dex" not in archive.namelist():
            die("в APK нет classes2.dex или classes4.dex")
        current_c2 = md5(archive.read("classes2.dex"))
        current_c4 = md5(archive.read("classes4.dex"))
    if current_c2 not in EXPECTED_C2_MD5:
        die("неизвестный classes2.dex (%s), не трогаю" % current_c2)
    if current_c4 == NEW_C4_MD5:
        print("обновление темы SideCard уже установлено")
        return
    if current_c4 != OLD_C4_MD5:
        die("неизвестный classes4.dex (%s), не трогаю" % current_c4)

    backup = Path(os.environ.get("R110_BACKUP", str(APK) + ".before-r110"))
    if not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(APK, backup)

    unaligned = APK.with_suffix(".unaligned")
    with zipfile.ZipFile(APK) as source, zipfile.ZipFile(unaligned, "w") as dest:
        for info in source.infolist():
            data = replacement if info.filename == "classes4.dex" else source.read(info.filename)
            dest.writestr(clone_info(info), data)

    zipalign = ROOT / "out/host/linux-x86/bin/zipalign"
    zipalign = str(zipalign) if zipalign.exists() else (os.environ.get("ZIPALIGN") or shutil.which("zipalign"))
    if not zipalign:
        die("нет zipalign")
    aligned = APK.with_suffix(".aligned")
    subprocess.check_call([zipalign, "-f", "-p", "4", str(unaligned), str(aligned)])
    subprocess.check_call([zipalign, "-c", "-p", "4", str(aligned)])
    unaligned.unlink()
    with zipfile.ZipFile(aligned) as archive:
        if md5(archive.read("classes2.dex")) != current_c2:
            die("classes2.dex неожиданно изменился")
        if md5(archive.read("classes4.dex")) != NEW_C4_MD5:
            die("проверка не увидела новый classes4.dex")
    aligned.replace(APK)
    print("пропатчен: %s (SideCard обновляет фон при Light/Dark)" % APK)


if __name__ == "__main__":
    main()
