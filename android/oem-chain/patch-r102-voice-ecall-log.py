#!/usr/bin/env python3
"""Круг 102: убрать единственный вызов отсутствующего vendor Ecall_log.

После инициализации UI голосовой сервис доходит до проверки eCall и вызывает
android.util.Ecall_log.i(). Этот приватный класс был добавлен в framework реальной
машины, но отсутствует в AOSP 11. Вызов служит только для журнала; метод-обёртка
ECall_Log.i не использует возвращаемое значение. Шесть байт invoke-static заменяются
на nop, логика eCall остаётся без изменений.

Применение после r101: python3 patch-r102-voice-ecall-log.py /build/aosp
"""

import hashlib
import shutil
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
APK = ROOT / "device/carmedia/lixiang/apps/ChjVoiceService.apk"
BACKUP = APK.with_name(APK.name + ".before-r102")
ENTRY = "classes10.dex"

ORIGINAL_SHA256 = "7412302065f216a76e3d30418e8a78664f6a83ea30d824446833f6860a224e46"
PATCHED_SHA256 = "aeff2661db91981921294bf9bc5d31c9f2205932b0fc958bea37539b26831100"
DEX_SIZE = 5_706_576
START = 0x1DC4B2
END = 0x1DC4B8
ORIGINAL_CODE = bytes.fromhex("71 20 a8 01 87 00")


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


def patch_dex(current):
    if len(current) != DEX_SIZE or sha256(current) != ORIGINAL_SHA256:
        die(f"неожиданный {ENTRY}: размер {len(current)}, sha256 {sha256(current)}")
    if current[START:END] != ORIGINAL_CODE:
        die("по адресу патча нет ожидаемого вызова Ecall_log.i")
    patched = bytearray(current)
    patched[START:END] = bytes(END - START)
    patched[12:32] = hashlib.sha1(patched[32:]).digest()
    patched[8:12] = (zlib.adler32(patched[12:]) & 0xFFFFFFFF).to_bytes(4, "little")
    patched = bytes(patched)
    if sha256(patched) != PATCHED_SHA256:
        die("контрольная сумма пропатченного dex не совпала")
    return patched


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
    patched = patch_dex(current)

    if not BACKUP.exists():
        shutil.copy2(APK, BACKUP)
        print(f"копия apk перед r102: {BACKUP}")

    temporary = APK.with_name(APK.name + ".r102tmp")
    aligned = APK.with_name(APK.name + ".r102aligned")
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
            die("в готовом apk нет пропатченного dex")

    aligned.replace(APK)
    print(f"пропатчен {APK}: отсутствующий Ecall_log больше не вызывается")
    print("Проверка: нет NoClassDefFoundError android.util.Ecall_log и PID стабилен.")


if __name__ == "__main__":
    main()
