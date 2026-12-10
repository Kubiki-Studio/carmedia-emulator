#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Круг 108: штатный фильтр системных приложений профиля Copilot.

Настоящая HU_SS2MAXF не устанавливает в user 21473 все вендорные приложения
головы. CopilotPackageSettings читает /system/etc/copilotSytemApp.xml и для
пакетов com.lixiang.*, com.chehejia.* и com.liauto.* оставляет только явно
разрешённые. Обычные Android-пакеты и сторонние пассажирские приложения этот
фильтр не затрагивает.

Применение после r107: python3 patch-r108-copilot-packages.py /build/aosp
"""

import sys
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
SETTINGS = ROOT / "frameworks/base/services/core/java/com/android/server/pm/Settings.java"
INSTALLER = (
    ROOT
    / "frameworks/base/services/core/java/com/android/server/pm/UserSystemPackageInstaller.java"
)
COPILOT_SETTINGS = (
    ROOT
    / "frameworks/base/services/core/java/com/android/server/pm/CopilotPackageSettings.java"
)
PRODUCT_MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"
COPILOT_XML = ROOT / "device/carmedia/lixiang/permissions/copilotSytemApp.xml"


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


COPILOT_SETTINGS_JAVA = r'''/*
 * carmedia (круг 108): порт CopilotPackageSettings из HU_SS2MAXF.
 */
package com.android.server.pm;

import android.util.ArraySet;
import android.util.Slog;
import android.util.Xml;

import org.xmlpull.v1.XmlPullParser;

import java.io.File;
import java.io.FileInputStream;
import java.nio.charset.StandardCharsets;

final class CopilotPackageSettings {
    private static final String TAG = "CopilotPackageSettings";
    private static final String CONFIG_FILE = "/system/etc/copilotSytemApp.xml";
    private static final String TAG_APP = "copilot-app";
    private static final String ATTR_PACKAGE_NAME = "packageName";

    private static final CopilotPackageSettings INSTANCE = new CopilotPackageSettings();

    private ArraySet<String> mCopilotPackages;

    static CopilotPackageSettings getInstance() {
        return INSTANCE;
    }

    synchronized ArraySet<String> getCopilotPackages() {
        if (mCopilotPackages != null) {
            return mCopilotPackages;
        }
        final File config = new File(CONFIG_FILE);
        if (!config.isFile()) {
            Slog.e(TAG, "Copilot package config is missing: " + CONFIG_FILE);
            return null; // Fail open, like the original firmware.
        }
        final ArraySet<String> packages = new ArraySet<>();
        try (FileInputStream stream = new FileInputStream(config)) {
            final XmlPullParser parser = Xml.newPullParser();
            parser.setInput(stream, StandardCharsets.UTF_8.name());
            int type;
            while ((type = parser.next()) != XmlPullParser.END_DOCUMENT) {
                if (type != XmlPullParser.START_TAG || !TAG_APP.equals(parser.getName())) {
                    continue;
                }
                final String packageName = parser.getAttributeValue(null, ATTR_PACKAGE_NAME);
                if (packageName != null && !packageName.isEmpty()) {
                    packages.add(packageName.trim());
                }
            }
        } catch (Exception e) {
            Slog.e(TAG, "Cannot read " + CONFIG_FILE, e);
            return null;
        }
        mCopilotPackages = packages;
        Slog.i(TAG, "Loaded " + packages.size() + " Copilot packages");
        return mCopilotPackages;
    }

    boolean isLiautoPackage(String packageName) {
        return packageName != null && (packageName.startsWith("com.lixiang")
                || packageName.startsWith("com.chehejia")
                || packageName.startsWith("com.liauto"));
    }
}
'''


COPILOT_XML_CONTENT = '''<?xml version="1.0" encoding="utf-8" standalone="yes" ?>
<!-- carmedia (круг 108): точный allowlist Copilot из HU_SS2MAXF. -->
<documents>
    <copilot-app packageName="com.android.providers.contacts" />
    <copilot-app packageName="com.android.providers.downloads.ui" />
    <copilot-app packageName="com.android.providers.downloads" />
    <copilot-app packageName="com.android.providers.media.module" />
    <copilot-app packageName="com.android.providers.media" />
    <copilot-app packageName="com.android.providers.telephony" />
    <copilot-app packageName="com.baidu.input" />
    <copilot-app packageName="com.lixiang.bluetoothconnect" />
    <copilot-app packageName="com.lixiang.car.kg" />
    <copilot-app packageName="com.lixiang.car.atomospresentation" />
    <copilot-app packageName="com.lixiang.sharescreen" />
    <copilot-app packageName="com.lixiang.car.commonplayer" />
    <copilot-app packageName="com.lixiang.teeproxy" />
    <copilot-app packageName="com.lixiang.car.paintingmaster" />
    <copilot-app packageName="com.lixiang.car.browser" />
    <copilot-app packageName="com.lixiang.wirelesscast" />
    <copilot-app packageName="com.lixiang.car.bluetoothmusic" />
    <copilot-app packageName="com.chehejia.car.voicespace" />
    <copilot-app packageName="com.lixiang.car.localmusic" />
</documents>
'''


SETTINGS_METHOD_ANCHOR = '''    void createNewUserLI(@NonNull PackageManagerService service, @NonNull Installer installer,
'''
SETTINGS_METHOD_PATCH = '''    // carmedia (круг 108): HU_SS2MAXF keeps only explicitly allowed Liauto
    // packages in Copilot. Filter them before app-data preparation, as the original
    // Settings.getTargetPackageSettings() does.
    private Collection<PackageSetting> getCarmediaTargetPackageSettings(@UserIdInt int userId) {
        if (userId != UserHandle.USER_COPILOT) {
            return mPackages.values();
        }
        final CopilotPackageSettings settings = CopilotPackageSettings.getInstance();
        final ArraySet<String> whitelist = settings.getCopilotPackages();
        if (whitelist == null) {
            return mPackages.values();
        }
        final ArraySet<PackageSetting> result = new ArraySet<>();
        for (int i = 0; i < mPackages.size(); i++) {
            final String packageName = mPackages.keyAt(i);
            final PackageSetting packageSetting = mPackages.valueAt(i);
            if (packageSetting.isSystem() && settings.isLiautoPackage(packageName)
                    && !whitelist.contains(packageName)) {
                packageSetting.setInstalled(false, userId);
                Slog.i(TAG, "Filtered " + packageName + " from Copilot " + userId);
                continue;
            }
            result.add(packageSetting);
        }
        return result;
    }

    void createNewUserLI(@NonNull PackageManagerService service, @NonNull Installer installer,
'''

SETTINGS_COLLECTION_OLD = '''            Collection<PackageSetting> packages = mPackages.values();
'''
SETTINGS_COLLECTION_NEW = '''            Collection<PackageSetting> packages =
                    getCarmediaTargetPackageSettings(userHandle);
'''

INSTALLER_SETUP_OLD = '''        final PackageManagerInternal pmInt = LocalServices.getService(PackageManagerInternal.class);
        // Install/uninstall system packages per user.
'''
INSTALLER_SETUP_NEW = '''        final PackageManagerInternal pmInt = LocalServices.getService(PackageManagerInternal.class);
        // carmedia (круг 108): keep the same Copilot filter active on first boot
        // and OTA reconciliation, not just at profile creation time.
        final CopilotPackageSettings copilotSettings = CopilotPackageSettings.getInstance();
        final ArraySet<String> copilotWhitelist = copilotSettings.getCopilotPackages();
        // Install/uninstall system packages per user.
'''

INSTALLER_DECISION_OLD = '''                final boolean install =
                        (userWhitelist == null || userWhitelist.contains(pkg.getPackageName()))
                                && !pkgSetting.getPkgState().isHiddenUntilInstalled();
'''
INSTALLER_DECISION_NEW = '''                boolean install =
                        (userWhitelist == null || userWhitelist.contains(pkg.getPackageName()))
                                && !pkgSetting.getPkgState().isHiddenUntilInstalled();
                if (userId == UserHandle.USER_COPILOT && copilotWhitelist != null
                        && copilotSettings.isLiautoPackage(pkg.getPackageName())
                        && !copilotWhitelist.contains(pkg.getPackageName())) {
                    install = false;
                }
'''

PRODUCT_COPY_OLD = '''    $(LIXIANG_DIR)/permissions/carmedia-managed-users.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/permissions/carmedia-managed-users.xml
'''
PRODUCT_COPY_NEW = '''    $(LIXIANG_DIR)/permissions/carmedia-managed-users.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/permissions/carmedia-managed-users.xml \\
    $(LIXIANG_DIR)/permissions/copilotSytemApp.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/copilotSytemApp.xml
'''


def write_exact(path, content, label):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") != content:
        fail(f"существующий {label} отличается: {path}")
    path.write_text(content, encoding="utf-8")
    print(f"{path.name}: {label} установлен")


def main():
    write_exact(COPILOT_SETTINGS, COPILOT_SETTINGS_JAVA, "CopilotPackageSettings")
    write_exact(COPILOT_XML, COPILOT_XML_CONTENT, "allowlist Copilot")
    replace_once(SETTINGS, SETTINGS_METHOD_ANCHOR, SETTINGS_METHOD_PATCH,
                 "фильтр app-data Copilot")
    replace_once(SETTINGS, SETTINGS_COLLECTION_OLD, SETTINGS_COLLECTION_NEW,
                 "отбор пакетов нового Copilot")
    replace_once(INSTALLER, INSTALLER_SETUP_OLD, INSTALLER_SETUP_NEW,
                 "allowlist при first boot/OTA")
    replace_once(INSTALLER, INSTALLER_DECISION_OLD, INSTALLER_DECISION_NEW,
                 "отключение лишних Liauto-пакетов")
    replace_once(PRODUCT_MK, PRODUCT_COPY_OLD, PRODUCT_COPY_NEW,
                 "copilotSytemApp.xml в system")
    print("Круг 108 применён. После чистой загрузки в u21473 должны остаться только")
    print("разрешённые Liauto-пакеты; Driver u0 и сторонние passenger apps не меняются.")


if __name__ == "__main__":
    main()
