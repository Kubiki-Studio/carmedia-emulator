#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Круг 109: заводская политика установки пакетов для Copilot 21473.

В HU_SS2MAXF профиль Copilot не наследует ограничительный список системных
пакетов AOSP managed-profile. Обычные Android- и сторонние системные пакеты
остаются установленными, а CopilotPackageSettings фильтрует только пакеты
com.lixiang.*, com.chehejia.* и com.liauto.* по copilotSytemApp.xml.

Применение после r108: python3 patch-r109-copilot-install-policy.py /build/aosp
"""

import sys
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
SETTINGS = ROOT / "frameworks/base/services/core/java/com/android/server/pm/Settings.java"
INSTALLER = (
    ROOT
    / "frameworks/base/services/core/java/com/android/server/pm/UserSystemPackageInstaller.java"
)


def fail(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def replace_once(path, old, new, label):
    if not path.is_file():
        fail("не найден " + str(path))
    source = path.read_text(encoding="utf-8")
    if new in source:
        print(f"{path.name}: {label} уже установлен")
        return
    count = source.count(old)
    if count != 1:
        fail(f"{path.name}: якорь {label!r} найден {count} раз, ожидался один")
    path.write_text(source.replace(old, new, 1), encoding="utf-8")
    print(f"{path.name}: {label} установлен")


SETTINGS_OLD = '''                final boolean shouldReallyInstall = shouldMaybeInstall &&
                        (skipPackageWhitelist || userTypeInstallablePackages.contains(ps.name));
'''
SETTINGS_NEW = '''                // carmedia (круг 109): the original Copilot profile keeps all
                // ordinary system packages. getCarmediaTargetPackageSettings() has already
                // removed only unapproved Liauto packages, so the generic managed-profile
                // allowlist must not filter this collection a second time.
                final boolean shouldReallyInstall = shouldMaybeInstall &&
                        (userHandle == UserHandle.USER_COPILOT || skipPackageWhitelist
                                || userTypeInstallablePackages.contains(ps.name));
'''

INSTALLER_OLD = '''                boolean install =
                        (userWhitelist == null || userWhitelist.contains(pkg.getPackageName()))
                                && !pkgSetting.getPkgState().isHiddenUntilInstalled();
                if (userId == UserHandle.USER_COPILOT && copilotWhitelist != null
                        && copilotSettings.isLiautoPackage(pkg.getPackageName())
                        && !copilotWhitelist.contains(pkg.getPackageName())) {
                    install = false;
                }
'''
INSTALLER_NEW = '''                final String packageName = pkg.getPackageName();
                final boolean hiddenUntilInstalled =
                        pkgSetting.getPkgState().isHiddenUntilInstalled();
                final boolean install;
                if (userId == UserHandle.USER_COPILOT) {
                    // carmedia (круг 109): mirror HU_SS2MAXF. Copilot keeps normal
                    // Android/third-party packages and filters only Liauto packages.
                    // A missing XML fails open, matching the profile-creation path.
                    install = !hiddenUntilInstalled && (copilotWhitelist == null
                            || !copilotSettings.isLiautoPackage(packageName)
                            || copilotWhitelist.contains(packageName));
                } else {
                    install = (userWhitelist == null || userWhitelist.contains(packageName))
                            && !hiddenUntilInstalled;
                }
'''


def main():
    replace_once(SETTINGS, SETTINGS_OLD, SETTINGS_NEW,
                 "обход AOSP allowlist при создании Copilot")
    replace_once(INSTALLER, INSTALLER_OLD, INSTALLER_NEW,
                 "заводская first-boot/OTA политика Copilot")
    print("Круг 109 применён. После чистой загрузки Copilot 21473 должен получить")
    print("обычные системные пакеты (SystemUI, сеть, providers, WebView), но не")
    print("лишние Liauto-приложения вне copilotSytemApp.xml.")


if __name__ == "__main__":
    main()
