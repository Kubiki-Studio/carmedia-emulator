#!/usr/bin/env python3
"""Круг 101: пропустить Android 12 RenderEffect в голосовом APK на Android 11.

После ограничения Filament feature level голосовой UI проходит дальше и вызывает
RenderEffect.createBlurEffect + View.setRenderEffect. Образ основан на Android 11,
а оба API появились только в Android 12, поэтому процесс падает с
NoClassDefFoundError: android.graphics.RenderEffect.

Размытие относится только к декоративной тени голосовой плашки. Скрипт заменяет
17 code units этого вызова на nop в classes11.dex, затем пересчитывает SHA-1 и
Adler-32 заголовка dex. Остальная инициализация контейнера не меняется.

Применение после r100: python3 patch-r101-voice-rendereffect.py /build/aosp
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
BACKUP = APK.with_name(APK.name + ".before-r101")
ENTRY = "classes11.dex"

ORIGINAL_SHA256 = "d5b868d769c6212f242baf4d6042056cd17034dcbf50b1b68d8b20a3c6ad5f00"
PATCHED_SHA256 = "0af81a383257bea5c7cb2cfe73ff01b4329f652615d96ec3e23e60af32ff6ea8"
DEX_SIZE = 2_877_328
START = 0xDFCE2
END = 0xDFD04
ORIGINAL_CODE = bytes.fromhex(
    "62 09 16 00 "          # sget-object Shader.TileMode.MIRROR
    "15 0a 8c 42 "          # const/high16 70.0f
    "71 30 26 01 aa 09 "    # RenderEffect.createBlurEffect
    "0c 09 "                # move-result-object
    "54 2a f8 5a "          # holder
    "6e 10 df 0a 0a 00 "    # getBGShadow
    "0c 0a "                # move-result-object
    "6e 20 b2 0d 9a 00"     # BGShadow.setRenderEffect
)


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
        die("по адресу патча нет ожидаемой последовательности RenderEffect")

    patched = bytearray(current)
    patched[START:END] = bytes(END - START)  # nop = 0x0000
    patched[12:32] = hashlib.sha1(patched[32:]).digest()
    checksum = zlib.adler32(patched[12:]) & 0xFFFFFFFF
    patched[8:12] = checksum.to_bytes(4, "little")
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
        print(f"копия apk перед r101: {BACKUP}")

    temporary = APK.with_name(APK.name + ".r101tmp")
    aligned = APK.with_name(APK.name + ".r101aligned")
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
    print(f"пропатчен {APK}: декоративный RenderEffect пропущен на Android 11")
    print("Проверка: нет NoClassDefFoundError RenderEffect и PID голоса стабилен две минуты.")


if __name__ == "__main__":
    main()
