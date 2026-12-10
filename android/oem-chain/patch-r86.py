#!/usr/bin/env python3
# Круг 86. На пассажирском экране нет нижнего дока и строки состояния.
#
# Разобрано агентом и проверено вживую (перезапуск двух процессов поднимает оба окна):
#   Док RustFunAppPanel (com.android.launcher3) и строка StatusBar-D1 (com.lixiang.car.systemui)
#   привязаны к экрану номер 1. Оба процесса стартуют раньше, чем эмулятор поднимает пассажирский
#   экран, и ждут вызова IStatusBar.onDisplayReady(1). Регистрируются они для этого через
#   IStatusBarService.registerSecondaryStatusBar (launcher: applist/systemui/CommandQueue,
#   systemui: CommandQueueImpl). У нас registerSecondaryStatusBar пустой (заглушка из ранних кругов),
#   и onDisplayReady уходит только в mBar (com.android.systemui), поэтому окна так и не создаются.
#
# Как на машине (apktool по её services.jar, com/android/server/statusbar/StatusBarManagerService):
#   поле mSecondaryBars (List), registerSecondaryStatusBar: enforceStatusBarService(), add в список под
#   mLock, SecondaryDeathRecipient.linkToDeath; StatusBarManagerService$1 рассылает по этому списку
#   около двадцати вызовов IStatusBar, в том числе onDisplayReady.
#
# Что переносим: список, регистрацию с очисткой при смерти процесса и рассылку onDisplayReady.
# Остальные вызовы (disable, addQsTile, animateCollapsePanels...) не трогаем, пока не понадобятся.
# enforceStatusBarService() НЕ ставим: у лаунчера и car.systemui в нашем образе нет права
# android.permission.STATUS_BAR_SERVICE (проверено dumpsys package), проверка уронила бы оба
# приложения SecurityException. Вызывающего пишем в лог.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
SBMS = ROOT / "frameworks/base/services/core/java/com/android/server/statusbar/StatusBarManagerService.java"
MARK = "круг 86"

FIELD_ANCHOR = "    private final Object mLock = new Object();\n"
FIELD_ADDED = """    // carmedia (круг 86): второстепенные строки состояния Lixiang (док пассажира в launcher3,
    // StatusBar-D1 в com.lixiang.car.systemui). На машине это поле mSecondaryBars.
    private final ArrayList<IStatusBar> mCarmediaSecondaryBars = new ArrayList<>();
"""

OLD_REGISTER = "    public void registerSecondaryStatusBar(IStatusBar bar) {}\n"
NEW_REGISTER = """    public void registerSecondaryStatusBar(IStatusBar bar) {
        // carmedia (круг 86): как на машине, но без enforceStatusBarService(): у лаунчера и
        // car.systemui в нашем образе нет STATUS_BAR_SERVICE, проверка уронила бы их.
        if (bar == null) return;
        Slog.i(TAG, "registerSecondaryStatusBar bar=" + bar + " pid=" + Binder.getCallingPid());
        synchronized (mLock) {
            mCarmediaSecondaryBars.add(bar);
        }
        try {
            bar.asBinder().linkToDeath(() -> {
                synchronized (mLock) {
                    mCarmediaSecondaryBars.remove(bar);
                }
            }, 0);
        } catch (RemoteException e) {
            synchronized (mLock) {
                mCarmediaSecondaryBars.remove(bar);
            }
        }
    }
"""

OLD_READY = """        public void onDisplayReady(int displayId) {
            if (mBar != null) {
                try {
                    mBar.onDisplayReady(displayId);
                } catch (RemoteException ex) {}
            }
        }
"""
NEW_READY = """        public void onDisplayReady(int displayId) {
            if (mBar != null) {
                try {
                    mBar.onDisplayReady(displayId);
                } catch (RemoteException ex) {}
            }
            // carmedia (круг 86): как на машине, рассылаем и второстепенным строкам состояния.
            // По этому вызову launcher3 ставит док RustFunAppPanel, а car.systemui StatusBar-D1
            // на пассажирском экране, который эмулятор поднимает уже после их старта.
            final ArrayList<IStatusBar> secondary;
            synchronized (mLock) {
                secondary = new ArrayList<>(mCarmediaSecondaryBars);
            }
            for (IStatusBar b : secondary) {
                try {
                    b.onDisplayReady(displayId);
                } catch (RemoteException ex) {
                    Slog.w(TAG, "secondary onDisplayReady " + displayId + " failed: " + ex);
                }
            }
        }
"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not SBMS.is_file():
        fail("не найден " + str(SBMS))
    src = SBMS.read_text(encoding="utf-8")
    if MARK in src:
        print("StatusBarManagerService.java: правка уже стоит, пропускаю")
        return
    for name, old in (("mLock", FIELD_ANCHOR), ("registerSecondaryStatusBar", OLD_REGISTER),
                      ("onDisplayReady", OLD_READY)):
        if src.count(old) != 1:
            fail("StatusBarManagerService.java: не нашёл %s в ожидаемом виде" % name)
    if "import android.os.Binder;" not in src:
        src = src.replace("import android.os.IBinder;\n", "import android.os.Binder;\nimport android.os.IBinder;\n", 1)
    src = src.replace(FIELD_ANCHOR, FIELD_ANCHOR + FIELD_ADDED, 1)
    src = src.replace(OLD_REGISTER, NEW_REGISTER, 1)
    src = src.replace(OLD_READY, NEW_READY, 1)
    SBMS.write_text(src, encoding="utf-8")
    print("StatusBarManagerService.java: registerSecondaryStatusBar и рассылка onDisplayReady, как на машине")
    print()
    print("Проверка после сборки (без перезапуска процессов руками):")
    print("  logcat: StatusBarManagerService: registerSecondaryStatusBar bar=... (два раза)")
    print("  после ./screen.sh start на экране 1 окна RustFunAppPanel и StatusBar-D1")
    print("  (adb shell dumpsys window windows | grep -E 'RustFunAppPanel|StatusBar-D1')")


if __name__ == "__main__":
    main()
