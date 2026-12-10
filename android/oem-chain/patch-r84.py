#!/usr/bin/env python3
# Круг 84. com.lixiang.datacollection падает при старте: нет системной службы chj.dcs.manager.
#
# После круга 79 приложение научилось публиковать свою службу chj.binder.datacollection, и упало
# на следующем шаге (3 раза за загрузку круга 81):
#   java.lang.RuntimeException: Unable to create service
#       com.lixiang.datacollection.service.DataCollectionService: java.lang.NullPointerException:
#       Attempt to invoke interface method 'boolean com.lixiang.framework.dcs.IDcsSystemManager
#       .registerTrackDataCallback(...ITrackDataListener)' on a null object reference
#
# Откуда null. com.lixiang.framework.dcs.DcsSystemManager (framework.jar машины) берёт биндер как
# ServiceManager.getService("chj.dcs.manager"). У нас такой службы нет.
#
# Как на машине (разобрано apktool по её framework.jar, services.jar и sepolicy):
#   - службу публикует сам system_server: строка "chj.dcs.manager" в com/android/server/SystemServer;
#   - system_ext_service_contexts: chj.dcs.manager  u:object_r:chj_dcs_manager_service:s0;
#   - тип входит в system_server_service и app_api_service.
#   Интерфейс IDcsSystemManager, пять методов: pushTrackData(TrackDataWrapper),
#   register/unregisterTrackDataCallback(ITrackDataListener), register/unregisterEapTrackDataCallback.
#   Это сбор телеметрии (треки событий) для отправки в облако Lixiang.
#
# Что делаем. Публикуем из system_server заглушку под тем же именем: любой вызов интерфейса
# отвечает «без исключения» и единицей (для register* это true, остальные методы void и лишнее
# значение не читают). Телеметрию никуда не отправляем: облака у эмулятора нет.
# Sepolicy: тип и контекст как на машине, отдельным файлом dcs.te плюс строка в service_contexts
# из круга 79.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
SS = ROOT / "frameworks/base/services/java/com/android/server/SystemServer.java"
SEPOLICY_DIR = ROOT / "device/carmedia/lixiang/sepolicy"
MARK = "круг 84"

SS_ANCHOR = """            if (mPackageManager.hasSystemFeature(PackageManager.FEATURE_AUTOMOTIVE)) {
                t.traceBegin("StartCarServiceHelperService");
                mSystemServiceManager.startService(CAR_SERVICE_HELPER_SERVICE_CLASS);
                t.traceEnd();
"""

SS_ADDED = """
                // carmedia (круг 84): заглушка системной службы Lixiang chj.dcs.manager.
                // На машине её публикует system_server; com.lixiang.framework.dcs.DcsSystemManager
                // берёт её через ServiceManager.getService("chj.dcs.manager"), и без неё
                // com.lixiang.datacollection падал на NullPointerException при старте службы.
                // Любой вызов IDcsSystemManager отвечает без исключения и единицей: register*
                // получают true, void-методы лишнее значение не читают. Телеметрию не отправляем.
                t.traceBegin("CarmediaDcsManagerStub");
                try {
                    ServiceManager.addService("chj.dcs.manager", new Binder() {
                        @Override
                        protected boolean onTransact(int code, Parcel data, Parcel reply,
                                int flags) throws android.os.RemoteException {
                            if (code >= FIRST_CALL_TRANSACTION && code <= LAST_CALL_TRANSACTION) {
                                if (reply != null) {
                                    reply.writeNoException();
                                    reply.writeInt(1);
                                }
                                return true;
                            }
                            return super.onTransact(code, data, reply, flags);
                        }
                    });
                } catch (Throwable e) {
                    reportWtf("publishing chj.dcs.manager stub", e);
                }
                t.traceEnd();
"""

DCS_TE = """# carmedia (круг 84): системная служба Lixiang chj.dcs.manager, заглушку публикует system_server
# (frameworks/base/services/java/com/android/server/SystemServer.java). Тип и атрибуты как в
# sepolicy машины: system_server_service даёт system_server право add, а system_app (там живёт
# com.lixiang.datacollection) и приложениям право find.
type chj_dcs_manager_service, app_api_service, system_server_service, service_manager_type;
"""

CONTEXT_LINE = "chj.dcs.manager                           u:object_r:chj_dcs_manager_service:s0\n"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def patch_systemserver():
    src = SS.read_text(encoding="utf-8")
    if MARK in src:
        print("SystemServer.java: заглушка уже стоит, пропускаю")
        return
    if src.count(SS_ANCHOR) != 1:
        fail("SystemServer.java: не нашёл блок StartCarServiceHelperService")
    SS.write_text(src.replace(SS_ANCHOR, SS_ANCHOR + SS_ADDED, 1), encoding="utf-8")
    print("SystemServer.java: добавлена заглушка chj.dcs.manager")


def patch_sepolicy():
    ctx = SEPOLICY_DIR / "service_contexts"
    if not ctx.is_file():
        fail("нет %s (круг 79 не применён?)" % ctx)
    te = SEPOLICY_DIR / "dcs.te"
    if te.is_file() and te.read_text(encoding="utf-8") != DCS_TE:
        fail("dcs.te уже есть и отличается, разберись руками: %s" % te)
    te.write_text(DCS_TE, encoding="utf-8")
    print("dcs.te: на месте")
    text = ctx.read_text(encoding="utf-8")
    if "chj.dcs.manager" in text:
        print("service_contexts: строка уже есть, пропускаю")
    else:
        if not text.endswith("\n"):
            text += "\n"
        ctx.write_text(text + CONTEXT_LINE, encoding="utf-8")
        print("service_contexts: добавлена строка chj.dcs.manager")


def main():
    if not SS.is_file():
        fail("не найден " + str(SS))
    patch_systemserver()
    patch_sepolicy()
    print()
    print("Проверка после сборки:")
    print("  adb shell service list | grep chj.dcs.manager")
    print("  logcat -b crash: нет падений com.lixiang.datacollection")
    print("  нет avc denied на chj_dcs_manager_service")


if __name__ == "__main__":
    main()
