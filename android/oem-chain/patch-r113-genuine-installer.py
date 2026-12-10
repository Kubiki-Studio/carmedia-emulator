#!/usr/bin/env python3
"""Круг 113: подлинный установщик Lixiang вместо AOSP PackageInstaller.

r112 собирался со штатным AOSP `packages/apps/PackageInstaller`, поэтому в образе
оказывался ванильный установщик без вендорной защиты «установка из внешних
источников запрещена» (строка not_allow_install_app_from_open_source, гейт в
InstallStart, читает persist.chj.debug.disable_opensource_install, по умолчанию
true). На реальной голове стоит подлинный установщик Chehejia с этим гейтом. Чтобы
эмулятор вёл себя как машина, подкладываем APK с головы как prebuilt и перекрываем
им AOSP-модуль. `certificate: "platform"` заставляет сборку переподписать его нашим
платформенным ключом (тем же, что framework), `overrides: ["PackageInstaller"]`
убирает из продукта AOSP-сборку. Сам APK берётся с машины HU_SS2MAXF (2 242 032 Б,
без ссылок на com.lixiang/com.chehejia/android.car, чистый AOSP-derived) и кладётся
в device/carmedia/lixiang/apps/PackageInstaller.apk перед применением патча.

Применение:
  scp PackageInstaller.apk root@SERVER:/build/aosp/device/carmedia/lixiang/apps/
  python3 patch-r113-genuine-installer.py /build/aosp
Затем: scripts/build-server-release.sh r113
"""

import sys
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
BP = ROOT / "device/carmedia/lixiang/Android.bp"
MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"
APK = ROOT / "device/carmedia/lixiang/apps/PackageInstaller.apk"
NAME = "PackageInstallerLixiang"

MK_LINE = """
# carmedia (круг 113): включить подлинный установщик в продукт. overrides в Android.bp
# уберёт из образа AOSP PackageInstaller (как LiCarSystemUI перекрывает CarSystemUI).
PRODUCT_PACKAGES += PackageInstallerLixiang
"""

BLOCK = """
// carmedia (круг 113): подлинный установщик Lixiang с головы HU_SS2MAXF вместо
// ванильного AOSP PackageInstaller — возвращает штатный блок установки из внешних
// источников. Переподписывается платформенным ключом сборки (certificate: platform).
android_app_import {
    name: "%s",
    apk: "apps/PackageInstaller.apk",
    certificate: "platform",
    privileged: true,
    dex_preopt: {
        enabled: false,
    },
    overrides: ["PackageInstaller"],
}
""" % NAME


def fail(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def main():
    if not BP.is_file():
        fail(f"нет {BP} — сначала разложи device/carmedia/lixiang в дерево")
    if not MK.is_file():
        fail(f"нет {MK} — не тот device-каталог?")
    if not APK.is_file():
        fail(f"нет {APK} — сначала scp подлинный PackageInstaller.apk в apps/")
    size = APK.stat().st_size
    if size < 1_000_000:
        fail(f"{APK} подозрительно мал ({size} Б) — это точно подлинный установщик?")

    # 1) модуль prebuilt в Android.bp (overrides AOSP PackageInstaller)
    bp = BP.read_text()
    if NAME in bp:
        print(f"Android.bp: {NAME} уже есть — пропускаю")
    else:
        if not bp.endswith("\n"):
            bp += "\n"
        BP.write_text(bp + BLOCK)
        print(f"Android.bp: добавлен {NAME} (overrides PackageInstaller)")

    # 2) включение модуля в продукт (иначе overrides не сработает)
    mk = MK.read_text()
    if NAME in mk:
        print(f"carmedia_car_arm64.mk: {NAME} уже в PRODUCT_PACKAGES — пропускаю")
    else:
        if not mk.endswith("\n"):
            mk += "\n"
        MK.write_text(mk + MK_LINE)
        print(f"carmedia_car_arm64.mk: {NAME} добавлен в PRODUCT_PACKAGES")

    print("дальше: scripts/build-server-release.sh r113")


if __name__ == "__main__":
    main()
