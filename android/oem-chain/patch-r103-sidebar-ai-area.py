#!/usr/bin/env python3
"""Круг 103: доставить событие coverAiArea до карточек сайдбара.

WindowManager уже рассылает onAiAreaStateChanged(IZZ), но анонимный делегат
WindowManagerUtils$1 в LiSideBarFront пересылал только смену режима раскладки.
При этом готовая реализация BaseMvvmService.onAiAreaStateChanged(IZZ), которая
переключает SystemCard/Media/CarWidget, в APK есть, но никогда не вызывалась.

Скрипт заменяет classes2.dex вариантом с одним методом делегата. Для сервисов
BaseMvvmService он вызывает существующую трёхаргументную реализацию, для остальных
слушателей сохраняет обычный двухаргументный callback.

Применение: python3 patch-r103-sidebar-ai-area.py /build/aosp
"""

import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
APK = ROOT / "device/carmedia/lixiang/apps/LiSideBarFront.apk"
HERE = Path(__file__).resolve().parent
NEW_DEX = HERE / "r103-sidebar" / "classes2.dex"
BACKUP = APK.with_name(APK.name + ".before-r103")
ENTRY = "classes2.dex"

ORIGINAL_SHA256 = "76fb9d7944eaff569b82074cb847f1d4b542ae60cad1b8f120d77b49d797d531"
PATCHED_SHA256 = "ca805d100bd2d3ba8dca1298c78133410ee833e66a06bba1db47085eaf96e20d"
PATCHED_SIZE = 7_216_392


def die(message):
    print("ОСТАНОВКА: " + message)
    raise SystemExit(1)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def find_zipalign():
    candidate = ROOT / "out/host/linux-x86/bin/zipalign"
    if candidate.is_file():
        return str(candidate)
    executable = shutil.which("zipalign")
    if executable:
        return executable
    die(f"не найден zipalign (ни {candidate}, ни в PATH)")


def main():
    if not APK.is_file():
        die(f"нет {APK}")
    with zipfile.ZipFile(APK) as archive:
        if ENTRY not in archive.namelist():
            die(f"в {APK} нет {ENTRY}")
        current_sha = sha256(archive.read(ENTRY))
    if current_sha == PATCHED_SHA256:
        print(f"уже применено: {ENTRY} ({current_sha})")
        return
    if current_sha != ORIGINAL_SHA256:
        die(f"неожиданный {ENTRY}: sha256 {current_sha}")
    if not NEW_DEX.is_file():
        die(f"нет {NEW_DEX}")
    new_dex = NEW_DEX.read_bytes()
    if len(new_dex) != PATCHED_SIZE or sha256(new_dex) != PATCHED_SHA256:
        die(f"неверный новый dex: размер {len(new_dex)}, sha256 {sha256(new_dex)}")

    if not BACKUP.exists():
        shutil.copy2(APK, BACKUP)
        print(f"копия apk перед r103: {BACKUP}")

    temporary = APK.with_name(APK.name + ".r103tmp")
    aligned = APK.with_name(APK.name + ".r103aligned")
    for path in (temporary, aligned):
        if path.exists():
            path.unlink()

    with zipfile.ZipFile(APK) as source, zipfile.ZipFile(temporary, "w") as destination:
        for info in source.infolist():
            data = new_dex if info.filename == ENTRY else source.read(info.filename)
            new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            new_info.create_system = info.create_system
            new_info.comment = info.comment
            destination.writestr(new_info, data)

    zipalign = find_zipalign()
    subprocess.run([zipalign, "-p", "-f", "4", str(temporary), str(aligned)], check=True)
    subprocess.run([zipalign, "-c", "-p", "4", str(aligned)], check=True)
    temporary.unlink()

    with zipfile.ZipFile(BACKUP) as before, zipfile.ZipFile(aligned) as after:
        old_entries = before.infolist()
        new_entries = after.infolist()
        if [i.filename for i in old_entries] != [i.filename for i in new_entries]:
            die("после пересборки изменился список записей apk")
        changed = [old.filename for old, new in zip(old_entries, new_entries)
                   if old.CRC != new.CRC or old.compress_type != new.compress_type]
        if changed != [ENTRY]:
            die(f"после пересборки изменились неожиданные записи: {changed[:10]}")
        if sha256(after.read(ENTRY)) != PATCHED_SHA256:
            die("в готовом apk нет нового classes2.dex")

    aligned.replace(APK)
    print(f"пропатчен {APK}: AI-area callback доходит до BaseMvvmService")
    print("Проверка: при открытии климата SideBar_BaseMvvmService получает covered=true")
    print("и левая карточка исчезает; после закрытия covered=false и карточка возвращается.")


if __name__ == "__main__":
    main()
