#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Круг 107: настоящий пассажирский Android-профиль Lixiang.

Дамп HU_SS2MAXF показывает не отдельного текущего пользователя для каждого
дисплея, а следующую схему:

* Driver (user 0) остаётся current user и держит обе системные оболочки;
* PsgLauncher работает как user 0 на display 1;
* пассажирские приложения запускаются на display 1 как managed-profile
  Copilot (user 21473), с отдельными данными, аккаунтами и recent tasks;
* HUD на display 2 остаётся у Driver.

Прошивка машины добавляет три изменения поверх AOSP 11: объявляет поддержку
managed users, выдаёт профилю с именем Copilot фиксированный ID 21473 и создаёт
с последующим фоновым запуском этот профиль из InitialUserSetter. Здесь
воспроизводится та же последовательность. Пассажирский all-apps снова читает
штатный COPILOT-контейнер -112; временная подмена на user-0 container -111 из
r106 удаляется, остальные правки дока и HVAC сохраняются.

Применение после r106: python3 patch-r107-multiuser.py /build/aosp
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
MARK = "carmedia (круг 107)"

UMS = ROOT / "frameworks/base/services/core/java/com/android/server/pm/UserManagerService.java"
INITIAL_USER_SETTER = (
    ROOT
    / "packages/services/Car/user/car-user-lib/src/android/car/userlib/InitialUserSetter.java"
)
PRODUCT_MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"
FEATURE_XML = ROOT / "device/carmedia/lixiang/permissions/carmedia-managed-users.xml"
APK = ROOT / "device/carmedia/lixiang/apps/Launcher8155F.apk"
DEX_PAYLOAD = HERE / "r107/classes3.dex"

R106_DEX_MD5 = "fa0fc892435afaf5d130fc8a3b0bdfb6"
R107_DEX_MD5 = "e752d80869d9c1ca41b6812cb440ab6d"


def fail(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def md5(data):
    return hashlib.md5(data).hexdigest()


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


UMS_SERIAL_OLD = """                                if (mNextSerialNumber < 0
                                        || mNextSerialNumber <= userData.info.id) {
                                    mNextSerialNumber = userData.info.id + 1;
                                }
"""
UMS_SERIAL_NEW = """                                // carmedia (круг 107): ID Copilot зарезервирован в
                                // верхней границе диапазона и не должен превращать следующий
                                // обычный serialNumber в 21474. На машине Copilot имеет serial 10.
                                if ((mNextSerialNumber < 0
                                        || mNextSerialNumber <= userData.info.id)
                                        && userData.info.id != UserHandle.USER_COPILOT) {
                                    mNextSerialNumber = userData.info.id + 1;
                                }
"""

UMS_ID_OLD = """                userId = getNextAvailableId();
                Environment.getUserSystemDirectory(userId).mkdirs();
"""
UMS_ID_NEW = """                // carmedia (круг 107): точное правило прошивки HU_SS2MAXF.
                // Обычные пользователи получают следующий свободный ID, а managed-profile
                // с зарезервированным именем Copilot всегда получает 21473.
                userId = "Copilot".equals(name)
                        ? UserHandle.USER_COPILOT : getNextAvailableId();
                Environment.getUserSystemDirectory(userId).mkdirs();
"""

IUS_START_OLD = """    private void executeDefaultBehavior(@NonNull InitialUserInfo info, boolean fallback) {
        if (!mHelper.hasInitialUser()) {
"""
IUS_START_NEW = """    private void executeDefaultBehavior(@NonNull InitialUserInfo info, boolean fallback) {
        // carmedia (круг 107): как InitialUserSetter настоящей головы, один раз создаём
        // managed-profile Copilot. PsgLauncher остаётся у Driver, а LauncherApps видит
        // профиль в той же profile group и запускает его приложения на display 1.
        // 0x01110099 = com.android.internal.R.bool.config_hasCopilotUser. The
        // stable framework resource is present in framework-res, but this car-user-lib
        // module's generated R stub does not expose the vendor-added symbolic name.
        final boolean hasCopilotUser = mContext.getResources().getBoolean(0x01110099);
        if (hasCopilotUser && mUm.getUserInfo(UserHandle.USER_COPILOT) == null) {
            final UserInfo profileUser = mUm.createProfileForUser(
                    "Copilot", UserManager.USER_TYPE_PROFILE_MANAGED,
                    UserInfo.FLAG_MANAGED_PROFILE, UserHandle.USER_SYSTEM);
            if (profileUser == null) {
                Log.e(TAG, "cannot create Copilot profile user");
            } else {
                Log.i(TAG, "created Copilot profile " + profileUser.toFullString());
            }
        }

        if (!mHelper.hasInitialUser()) {
"""

IUS_RESOURCE_SYMBOL = "com.android.internal.R.bool.config_hasCopilotUser"
IUS_RESOURCE_LITERAL = "0x01110099"

IUS_END_OLD = """                    .build(), fallback);
        }
    }

    @VisibleForTesting
    void fallbackDefaultBehavior"""
IUS_END_NEW = """                    .build(), fallback);
        }

        if (hasCopilotUser) {
            try {
                if (!ActivityManager.getService().startUserInBackground(UserHandle.USER_COPILOT)) {
                    Log.e(TAG, "cannot start background Copilot user "
                            + UserHandle.USER_COPILOT);
                }
            } catch (RemoteException e) {
                Log.e(TAG, "RemoteException starting Copilot user", e);
            }
        }
    }

    @VisibleForTesting
    void fallbackDefaultBehavior"""

PRODUCT_USER_PROPS_OLD = """PRODUCT_SYSTEM_DEFAULT_PROPERTIES += ro.fw.mu.headless_system_user=false
"""
PRODUCT_USER_PROPS_NEW = """PRODUCT_SYSTEM_DEFAULT_PROPERTIES += \\
    ro.fw.mu.headless_system_user=false \\
    android.car.number_pre_created_users=0 \\
    android.car.number_pre_created_guests=0
"""

PRODUCT_PERMISSION_OLD = """    $(LIXIANG_DIR)/permissions/default-permissions-lixiang.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/default-permissions/default-permissions-lixiang.xml
"""
PRODUCT_PERMISSION_NEW = """    $(LIXIANG_DIR)/permissions/default-permissions-lixiang.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/default-permissions/default-permissions-lixiang.xml \\
    $(LIXIANG_DIR)/permissions/carmedia-managed-users.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/permissions/carmedia-managed-users.xml
"""

FEATURE_XML_CONTENT = """<?xml version=\"1.0\" encoding=\"utf-8\"?>
<!-- carmedia (круг 107): возможности, присутствующие в HU_SS2MAXF. -->
<permissions>
    <feature name=\"android.software.device_admin\" />
    <feature name=\"android.software.managed_users\" />
</permissions>
"""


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


def patch_launcher():
    if not APK.is_file():
        fail("не найден " + str(APK))
    if not DEX_PAYLOAD.is_file():
        fail("не найден payload " + str(DEX_PAYLOAD))
    payload = DEX_PAYLOAD.read_bytes()
    if md5(payload) != R107_DEX_MD5:
        fail("неверный md5 payload classes3.dex: " + md5(payload))

    with zipfile.ZipFile(APK) as archive:
        current = md5(archive.read("classes3.dex"))
    if current == R107_DEX_MD5:
        print("Launcher8155F.apk: COPILOT container -112 уже восстановлен")
        return
    if current != R106_DEX_MD5:
        fail("неожиданный classes3.dex Launcher8155F.apk: " + current)

    backup = Path(os.environ.get("R107_BACKUP", str(APK) + ".before-r107"))
    if not backup.exists():
        shutil.copy2(APK, backup)

    unaligned = APK.with_suffix(".r107-unaligned")
    aligned = APK.with_suffix(".r107-aligned")
    for path in (unaligned, aligned):
        if path.exists():
            path.unlink()
    with zipfile.ZipFile(APK) as source, zipfile.ZipFile(unaligned, "w") as dest:
        for info in source.infolist():
            data = payload if info.filename == "classes3.dex" else source.read(info.filename)
            dest.writestr(clone_info(info), data)

    zipalign = ROOT / "out/host/linux-x86/bin/zipalign"
    if not zipalign.is_file():
        found = shutil.which("zipalign")
        if not found:
            fail("не найден zipalign")
        zipalign = Path(found)
    subprocess.run([str(zipalign), "-f", "-p", "4", str(unaligned), str(aligned)], check=True)
    subprocess.run([str(zipalign), "-c", "-p", "4", str(aligned)], check=True)
    unaligned.unlink()

    with zipfile.ZipFile(aligned) as archive:
        if md5(archive.read("classes3.dex")) != R107_DEX_MD5:
            fail("новый classes3.dex не прошёл проверку")
    aligned.replace(APK)
    print("Launcher8155F.apk: временный user-0 all-apps заменён штатным COPILOT -112")


def main():
    replace_once(UMS, UMS_SERIAL_OLD, UMS_SERIAL_NEW, "serial Copilot")
    replace_once(UMS, UMS_ID_OLD, UMS_ID_NEW, "фиксированный ID 21473")
    # Migrate the first r107 draft too: the framework stable ID is valid, but the
    # car-user-lib module cannot compile a vendor-added symbolic field in its R stub.
    ius_source = INITIAL_USER_SETTER.read_text(encoding="utf-8")
    if IUS_RESOURCE_SYMBOL in ius_source:
        INITIAL_USER_SETTER.write_text(
            ius_source.replace(IUS_RESOURCE_SYMBOL, IUS_RESOURCE_LITERAL, 1),
            encoding="utf-8",
        )
        print("InitialUserSetter.java: ссылка R заменена стабильным ID 0x01110099")
    ius_source = INITIAL_USER_SETTER.read_text(encoding="utf-8")
    if ("final boolean hasCopilotUser" in ius_source
            and 'mUm.createProfileForUser(\n                    "Copilot"' in ius_source):
        print("InitialUserSetter.java: создание Copilot уже установлено")
    else:
        replace_once(INITIAL_USER_SETTER, IUS_START_OLD, IUS_START_NEW, "создание Copilot")
    replace_once(INITIAL_USER_SETTER, IUS_END_OLD, IUS_END_NEW, "фоновый запуск Copilot")
    replace_once(PRODUCT_MK, PRODUCT_USER_PROPS_OLD, PRODUCT_USER_PROPS_NEW,
                 "multi-user свойства")
    replace_once(PRODUCT_MK, PRODUCT_PERMISSION_OLD, PRODUCT_PERMISSION_NEW,
                 "managed-users feature XML")

    FEATURE_XML.parent.mkdir(parents=True, exist_ok=True)
    if FEATURE_XML.exists() and FEATURE_XML.read_text(encoding="utf-8") != FEATURE_XML_CONTENT:
        fail("существующий feature XML отличается: " + str(FEATURE_XML))
    FEATURE_XML.write_text(FEATURE_XML_CONTENT, encoding="utf-8")
    print("carmedia-managed-users.xml: device_admin и managed_users объявлены")

    patch_launcher()
    print("Круг 107 применён. Проверка после чистой загрузки:")
    print("  users: Driver 0 + Copilot 21473 (MANAGED, RUNNING_UNLOCKED)")
    print("  display 1: PsgLauncher u0; запускаемые приложения u21473")
    print("  display 2: HUD u0; current user остаётся 0")


if __name__ == "__main__":
    main()
