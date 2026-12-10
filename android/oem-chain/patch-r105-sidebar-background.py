#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# carmedia (круг 105): подложка закреплённой левой плитки в режиме 2/3.
#
# MainSidePanel штатно прозрачен: на машине сквозь него видна полноэкранная
# подложка MainLauncher. В AOSP-эмуляторе поверхность лаунчера обрезана системным
# decor crop по границе QUICK_BAR (x=974), поэтому прозрачные поля панели чёрные.
#
# XML-background не подходит: код панели очищает его во время инициализации.
# SideCard.show() уже выполняется после инициализации MainSidePanel, поэтому новая
# версия classes4.dex в этот момент задаёт корню штатный theme-aware ресурс
# sidebar_background (#c0c8d9 днём, #000000 ночью).
#
# Этот скрипт мигрирует только известный classes4.dex круга 93 на версию круга
# 105. classes2.dex и все остальные записи APK остаются без изменений.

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
    "f804941614f6fa26b5a76662b52a31ee",  # круг 93, SideCard
    "39f58f9d76e19d8952272bd747714567",  # круг 103, AI-area callback поверх SideCard
}
OLD_C4_MD5 = {
    "022cba9a69e2aac7eb2f7dbe02d25b8a",  # круг 93
    "307a83f25216f7047cc36891a3d496d8",  # промежуточная r105 без подложки под доком
    "a64250541dfc9625bc97a0f872736417",  # прежняя r105 без обновления Light/Dark
}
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
    if not NEW_C4.is_file():
        die("не найден " + str(NEW_C4))
    replacement = NEW_C4.read_bytes()
    if md5(replacement) != NEW_C4_MD5:
        die("sidecard/classes4.dex не тот (md5 %s)" % md5(replacement))

    with zipfile.ZipFile(APK) as archive:
        names = archive.namelist()
        if "classes2.dex" not in names or "classes4.dex" not in names:
            die("в APK нет classes2.dex или classes4.dex")
        current_c2 = md5(archive.read("classes2.dex"))
        current_c4 = md5(archive.read("classes4.dex"))
    if current_c2 not in EXPECTED_C2_MD5:
        die("неизвестный classes2.dex (%s), не трогаю" % current_c2)
    if current_c4 == NEW_C4_MD5:
        print("фон MainSidePanel уже исправлен, ничего не делаю")
        return
    if current_c4 not in OLD_C4_MD5:
        die("неизвестный classes4.dex (%s), не трогаю" % current_c4)

    backup = Path(os.environ.get("R105_BACKUP", str(APK) + ".before-r105"))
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
    print("пропатчен: %s (SideCard задаёт корню sidebar_background при показе)" % APK)


if __name__ == "__main__":
    main()
