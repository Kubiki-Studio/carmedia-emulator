#!/usr/bin/env python3
"""Круг 100: не запрашивать у Filament неподдерживаемый feature level.

На macOS эмулятор отдаёт голосовому RustUI OpenGL ES 3.0 и Filament feature
level 1. ChjVoiceService безусловно просит level 2, после чего встроенный Filament
делает panic в FEngine::setActiveFeatureLevel и процесс падает примерно раз в
25–27 секунд.

В приватной libinterface.so меняется одна инструкция в проверке Filament:

    b.lo panic

на

    csel w19, w19, w8, hs

То есть запрошенный уровень сохраняется, если backend его поддерживает, иначе
ограничивается реально поддерживаемым. На настоящей голове поведение не меняется.

Применение: python3 patch-r100-voice-filament.py /build/aosp
"""

import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
APK = ROOT / "device/carmedia/lixiang/apps/ChjVoiceService.apk"
BACKUP = APK.with_name(APK.name + ".before-r100")
ENTRY = "lib/arm64-v8a/libinterface.so"

ORIGINAL_SHA256 = "bc1515e82aaa19c8ebcd48d700c1611f2a92f47733517167b57904e0739b756e"
PATCHED_SHA256 = "d8b05bdc2e0c4a052843c05b78d91c69dc3284c4a582f4bab2b18954da13d6dc"
LIB_SIZE = 13_318_552
FILE_OFFSET = 0xAA9618
ORIGINAL_INSN = bytes.fromhex("03 01 00 54")  # b.lo 0xaaa638
PATCHED_INSN = bytes.fromhex("73 22 88 1a")   # csel w19, w19, w8, hs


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
        current = archive.read(ENTRY)

    current_sha = sha256(current)
    if current_sha == PATCHED_SHA256:
        print(f"уже применено: {ENTRY} ({current_sha})")
        return
    if len(current) != LIB_SIZE or current_sha != ORIGINAL_SHA256:
        die(f"неожиданная {ENTRY}: размер {len(current)}, sha256 {current_sha}")
    if current[FILE_OFFSET:FILE_OFFSET + 4] != ORIGINAL_INSN:
        die("по адресу патча нет ожидаемой инструкции b.lo")

    patched = bytearray(current)
    patched[FILE_OFFSET:FILE_OFFSET + 4] = PATCHED_INSN
    patched = bytes(patched)
    if sha256(patched) != PATCHED_SHA256:
        die("контрольная сумма пропатченной библиотеки не совпала")

    if not BACKUP.exists():
        shutil.copy2(APK, BACKUP)
        print(f"копия исходного apk: {BACKUP}")

    temporary = APK.with_name(APK.name + ".r100tmp")
    aligned = APK.with_name(APK.name + ".r100aligned")
    for path in (temporary, aligned):
        if path.exists():
            path.unlink()

    with zipfile.ZipFile(APK) as source, zipfile.ZipFile(temporary, "w") as destination:
        for info in source.infolist():
            data = patched if info.filename == ENTRY else source.read(info.filename)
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
            die("в готовом apk нет пропатченной библиотеки")

    aligned.replace(APK)
    print(f"пропатчен {APK}: Filament feature level ограничен возможностями backend")
    print("Проверка: после запуска com.chehejia.car.voice не должно быть Filament Panic")
    print("и Fatal signal 6 в потоке XFW:Main минимум две минуты.")


if __name__ == "__main__":
    main()
