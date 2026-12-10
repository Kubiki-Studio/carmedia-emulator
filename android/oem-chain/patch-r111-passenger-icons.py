#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Круг 111: вернуть штатный источник иконок пассажирского дока.

В r106 пустой док эмулятора временно наполнялся через RecentViewManager. Этот
менеджер работает от UserHandle.SYSTEM, поэтому сторонние APK (включая
CarMedia) получали обычную Android-иконку. Затем JSON-имя маски менялось на
``main_mask`` уже после того, как bitmap был загружен в Rust под именем
``fun_rear_mask``. Несовпадение имени и текстуры и дало одинаковые чёрные
плашки вокруг всех значков.

После r107 настоящий Copilot-профиль уже существует: user id 21473, serial 10.
Поэтому обход больше не нужен. Заводской FunHotSeatContainerManager читает
отдельный container=-101 с profileId=10. IconCache для Copilot/Rear запрашивает
готовый ``icon_rectangle`` и парную ``background_rectangle`` у ThemeManager;
если тематического PNG для стороннего приложения нет, используется штатная
прямоугольная заглушка, а не иконка APK от Driver.

Payload собран из classes3.dex r107: только FunHotSeatContainerManager и два
его штатных анонимных класса заменены оригиналами из Launcher8155F.apk дампа
HU_SS2MAXF. FunAllAppContainerManager остаётся на Copilot container=-112, а
правки HVAC r106 находятся в других файлах APK и сохраняются.

Применение после r110: python3 patch-r111-passenger-icons.py /build/aosp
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
PAYLOAD = HERE / "r111/classes3.dex"

R107_DEX_MD5 = "e752d80869d9c1ca41b6812cb440ab6d"
R111_DEX_MD5 = "ea23a0b36df6967615dd972790569134"


def fail(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def md5(data):
    return hashlib.md5(data).hexdigest()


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
    fail("не найден zipalign")


def main():
    if not APK.is_file():
        fail("не найден " + str(APK))
    if not PAYLOAD.is_file():
        fail("не найден payload " + str(PAYLOAD))

    payload = PAYLOAD.read_bytes()
    if md5(payload) != R111_DEX_MD5:
        fail("неверный payload classes3.dex: " + md5(payload))

    with zipfile.ZipFile(APK) as archive:
        current = md5(archive.read("classes3.dex"))
    if current == R111_DEX_MD5:
        print("Launcher8155F.apk: штатный passenger icon pipeline уже восстановлен")
        return
    if current != R107_DEX_MD5:
        fail("неожиданный classes3.dex Launcher8155F.apk: " + current)

    backup = Path(os.environ.get("R111_BACKUP", str(APK) + ".before-r111"))
    if not backup.exists():
        shutil.copy2(APK, backup)
        print("копия APK: " + str(backup))

    unaligned = APK.with_suffix(".r111-unaligned")
    aligned = APK.with_suffix(".r111-aligned")
    for path in (unaligned, aligned):
        if path.exists():
            path.unlink()

    with zipfile.ZipFile(APK) as source, zipfile.ZipFile(unaligned, "w") as dest:
        for info in source.infolist():
            data = payload if info.filename == "classes3.dex" else source.read(info.filename)
            dest.writestr(clone_info(info), data)

    zipalign = find_zipalign()
    subprocess.run([zipalign, "-f", "-p", "4", str(unaligned), str(aligned)], check=True)
    subprocess.run([zipalign, "-c", "-p", "4", str(aligned)], check=True)
    unaligned.unlink()

    with zipfile.ZipFile(aligned) as archive:
        if md5(archive.read("classes3.dex")) != R111_DEX_MD5:
            fail("новый classes3.dex не прошёл проверку")
    aligned.replace(APK)

    print("Launcher8155F.apk: обход RecentViewManager удалён")
    print("Пассажирский док снова читает container=-101/profileId=10")
    print("Иконки снова используют Copilot/Rear icon_rectangle + background_rectangle")


if __name__ == "__main__":
    main()
