#!/usr/bin/env python3
# Круг 89. Режим раскладки водительского экрана Lixiang, часть 2 из 5: API (AIDL и WindowManagerImpl).
#
# Симптом. Режим раскладки (liui_driver_layout_mode) у нас живёт в заглушке WindowManager.java из ранних
# кругов: статическое поле на процесс (LiUiState.sMode = 1). Настройки машины (пункт
# "Central Control Screen Layout") меняют режим только в своём процессе, сайдбар и лаунчер об этом
# не узнают, система раскладку не меняет.
#
# Как на машине (apktool её framework.jar):
#   - android.view.ILiUiLayoutListener, oneway (все transact с FLAG_ONEWAY), пять методов:
#     onAiAreaStateChanged(IZZ), onAiAreaLocationChanged(II), onFullscreenStateChanged(IZ),
#     onLiUiDriverLayoutModeChange(II), onLiUiNavUiChanged(IZLandroid/view/WindowManager$LayoutParams;);
#   - IWindowManager: addLiUiLayoutListener(ILiUiLayoutListener), removeLiUiLayoutListener(...),
#     getLiUiDriverLayoutMode()I, setLiUiDriverLayoutMode(I) (TRANSACTION 0x75, 0x76, 0x82, 0x81;
#     номера транзакций нам не важны, приложения ходят через WindowManager, а не через Stub);
#   - WindowManagerImpl: mLayoutChangeListeners (ArrayMap слушатель -> displayId), mLiUiLock,
#     внутренний класс LiUiLayoutListenerDelegate extends ILiUiLayoutListener.Stub, который раздаёт
#     вызовы слушателям своего displayId прямо на binder-потоке; делегат регистрируется в WMS при
#     первом слушателе и снимается при последнем. getLiUiDriverLayoutMode() при RemoteException
#     возвращает 1. setLiUiDriverLayoutMode пишет в лог "setLiUiDriverLayoutMode: LayoutMode= ".
#
# Кто пользуется (apktool приложений машины):
#   - com.chehejia.car.carsettings ScreenLayoutSetting: handleChangeSetting(v) ->
#     setLiUiDriverLayoutMode(v == 1 ? 0 : 1), getSetting() = (getLiUiDriverLayoutMode() == 0 ? 1 : 0).
#     Своё значение пункта carsettings хранит в Settings.System driving_screen_layout_status,
#     то есть driving_screen_layout_status 0 <-> режим 1 (карточка закреплена, 2/3),
#     driving_screen_layout_status 1 <-> режим 0 (на весь экран, 3/3);
#   - com.lixiang.sidebar: WindowManagerUtils.addLiUiLayoutListener, SideBarState$1 и MainSidePanel
#     (режим 0: RootView GONE и changeToFullScreenMode, режим 1: RootView VISIBLE и
#     changeToMultiScreenMode), GoHomeInputConsumer читает getLiUiDriverLayoutMode;
#   - com.android.launcher3: LauncherWindowProxy (слушатель), FloatingUIService$2 (левая граница
#     панели приложений: 0x3ce = 974 при режиме 1, иначе 0x14 = 20; см. круг 92);
#   - ChjEid (ParkSvmAdaptiveDisplayAreaBehavior), ChjOneMap, NavigationBar, VoiceSpace и другие.
#
# Что делаем. AIDL как на машине. В WindowManagerImpl переопределяем четыре метода заглушки, теперь
# они идут в WindowManagerService (круг 90). Сами методы-заглушки в WindowManager.java оставляем как
# запасной вариант для других реализаций интерфейса.
# Отличие от машины: сразу после регистрации отдаём слушателю текущее состояние на главном потоке
# (режим из WMS, fullscreen=false, AI-область по isAiAreaHidden), как делала заглушка: без этого
# сайдбар и бары SystemUI не показываются, onFullscreenStateChanged и onAiAreaStateChanged у нас
# из WMS никто не шлёт. Вызовы из WMS, как на машине, идут слушателям на binder-потоке.
#
# Порядок: 88 -> 89 -> 90 -> 91 -> 92. Круг 89 не соберётся без круга 90: WindowManagerService
# обязан реализовать новые методы IWindowManager. Применять оба до сборки.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
VIEW = ROOT / "frameworks/base/core/java/android/view"
LISTENER_AIDL = VIEW / "ILiUiLayoutListener.aidl"
IWM_AIDL = VIEW / "IWindowManager.aidl"
WM_IMPL = VIEW / "WindowManagerImpl.java"
MARK_AIDL = "carmedia (round 89)"
MARK = "круг 89"

LISTENER_TEXT = """/*
 * carmedia (round 89): Lixiang layout listener, ported from the car framework.jar
 * (android.view.ILiUiLayoutListener, all calls are FLAG_ONEWAY there).
 * WindowManagerService calls it, WindowManagerImpl hands the calls to WindowManager.LiUiLayoutListener.
 */

package android.view;

import android.view.WindowManager;

/**
 * {@hide}
 */
oneway interface ILiUiLayoutListener {
    void onAiAreaStateChanged(int displayId, boolean isAiAreaHidden, boolean isAiAreaCovered);
    void onAiAreaLocationChanged(int displayId, int location);
    void onFullscreenStateChanged(int displayId, boolean isFullscreen);
    void onLiUiDriverLayoutModeChange(int displayId, int liuiDriverLayoutMode);
    void onLiUiNavUiChanged(int displayId, boolean isNeedChangedByApp,
            in WindowManager.LayoutParams params);
}
"""

IWM_IMPORT_OLD = "import android.view.IDisplayWindowRotationController;\n"
IWM_IMPORT_NEW = ("import android.view.IDisplayWindowRotationController;\n"
                  "import android.view.ILiUiLayoutListener;\n")
IWM_METHODS_ANCHOR = "    void hideTransientBarsByType(int displayId, in int[] types);"
IWM_METHODS = """
    // carmedia (round 89): Lixiang driver layout mode (Settings.System liui_driver_layout_mode),
    // ported from the car framework.jar. State lives in WindowManagerService.
    void addLiUiLayoutListener(ILiUiLayoutListener listener);
    void removeLiUiLayoutListener(ILiUiLayoutListener listener);
    int getLiUiDriverLayoutMode();
    void setLiUiDriverLayoutMode(int liuiDriverLayoutMode);
"""

IMPL_ANCHOR = """    @Override
    public WindowMetrics getCurrentWindowMetrics() {
"""
IMPL_BLOCK = """    // carmedia (круг 89): режим раскладки водительского экрана Lixiang и слушатели раскладки, как в
    // WindowManagerImpl машины. Состояние хранит WindowManagerService, сюда оно приходит через
    // IWindowManager и ILiUiLayoutListener. Слушатели держим по displayId (на машине
    // mLayoutChangeListeners), в службе один делегат на экземпляр, пока есть хоть один слушатель.
    // Отличие от машины: после регистрации сразу отдаём текущее состояние на главном потоке, как
    // заглушка ранних кругов в WindowManager.java (без этого не показываются сайдбар и бары SystemUI).
    private static final String CARMEDIA_LIUI_TAG = "WindowManagerImpl";
    private final Object mCarmediaLiUiLock = new Object();
    private final android.util.ArrayMap<LiUiLayoutListener, Integer> mCarmediaLiUiListeners =
            new android.util.ArrayMap<>();
    private CarmediaLiUiDelegate mCarmediaLiUiDelegate;

    private interface CarmediaLiUiCall {
        void call(LiUiLayoutListener listener);
    }

    /** Как WindowManagerImpl$LiUiLayoutListenerDelegate машины: вызовы на binder-потоке. */
    private final class CarmediaLiUiDelegate extends ILiUiLayoutListener.Stub {
        private void dispatch(int displayId, String what, CarmediaLiUiCall call) {
            final android.util.ArrayMap<LiUiLayoutListener, Integer> copy;
            synchronized (mCarmediaLiUiLock) {
                copy = new android.util.ArrayMap<>(mCarmediaLiUiListeners);
            }
            for (int i = 0; i < copy.size(); i++) {
                if (copy.valueAt(i) != displayId) {
                    continue;
                }
                try {
                    call.call(copy.keyAt(i));
                } catch (RuntimeException e) {
                    android.util.Log.w(CARMEDIA_LIUI_TAG, what + " failed", e);
                }
            }
        }

        @Override
        public void onAiAreaStateChanged(int displayId, boolean isAiAreaHidden,
                boolean isAiAreaCovered) {
            dispatch(displayId, "onAiAreaStateChanged",
                    l -> l.onAiAreaStateChanged(displayId, isAiAreaHidden, isAiAreaCovered));
        }

        @Override
        public void onAiAreaLocationChanged(int displayId, int location) {
            dispatch(displayId, "onAiAreaLocationChanged",
                    l -> l.onAiAreaLocationChanged(displayId, location));
        }

        @Override
        public void onFullscreenStateChanged(int displayId, boolean isFullscreen) {
            dispatch(displayId, "onFullscreenStateChanged",
                    l -> l.onFullscreenStateChanged(displayId, isFullscreen));
        }

        @Override
        public void onLiUiDriverLayoutModeChange(int displayId, int liuiDriverLayoutMode) {
            android.util.Log.i(CARMEDIA_LIUI_TAG, "onLiUiDriverLayoutModeChange displayId= "
                    + displayId + " mode= " + liuiDriverLayoutMode);
            dispatch(displayId, "onLiUiDriverLayoutModeChange",
                    l -> l.onLiUiDriverLayoutModeChange(displayId, liuiDriverLayoutMode));
        }

        @Override
        public void onLiUiNavUiChanged(int displayId, boolean isNeedChangedByApp,
                WindowManager.LayoutParams params) {
            dispatch(displayId, "onLiUiNavUiChanged",
                    l -> l.onLiUiNavUiChanged(displayId, isNeedChangedByApp, params));
        }
    }

    @Override
    public void addLiUiLayoutListener(final int displayId, final LiUiLayoutListener listener) {
        if (listener == null) {
            return;
        }
        synchronized (mCarmediaLiUiLock) {
            if (mCarmediaLiUiDelegate == null) {
                final CarmediaLiUiDelegate delegate = new CarmediaLiUiDelegate();
                try {
                    WindowManagerGlobal.getWindowManagerService().addLiUiLayoutListener(delegate);
                    mCarmediaLiUiDelegate = delegate;
                } catch (RemoteException e) {
                    android.util.Log.w(CARMEDIA_LIUI_TAG, "addLiUiLayoutListener failed", e);
                }
            }
            mCarmediaLiUiListeners.put(listener, displayId);
        }
        final int mode = getLiUiDriverLayoutMode();
        final boolean aiAreaHidden = isAiAreaHidden(displayId);
        new android.os.Handler(android.os.Looper.getMainLooper()).post(() -> {
            try {
                listener.onLiUiDriverLayoutModeChange(displayId, mode);
                listener.onFullscreenStateChanged(displayId, false);
                listener.onAiAreaStateChanged(displayId, aiAreaHidden, false);
            } catch (RuntimeException e) {
                android.util.Log.w(CARMEDIA_LIUI_TAG, "initial LiUi state failed", e);
            }
        });
    }

    @Override
    public void removeLiUiLayoutListener(int displayId, LiUiLayoutListener listener) {
        synchronized (mCarmediaLiUiLock) {
            if (mCarmediaLiUiListeners.remove(listener) == null) {
                return;
            }
            if (mCarmediaLiUiListeners.isEmpty() && mCarmediaLiUiDelegate != null) {
                try {
                    WindowManagerGlobal.getWindowManagerService()
                            .removeLiUiLayoutListener(mCarmediaLiUiDelegate);
                } catch (RemoteException e) {
                    android.util.Log.w(CARMEDIA_LIUI_TAG, "removeLiUiLayoutListener failed", e);
                }
                mCarmediaLiUiDelegate = null;
            }
        }
    }

    @Override
    public int getLiUiDriverLayoutMode() {
        try {
            return WindowManagerGlobal.getWindowManagerService().getLiUiDriverLayoutMode();
        } catch (RemoteException e) {
            return 1; // как на машине
        }
    }

    @Override
    public void setLiUiDriverLayoutMode(int mode) {
        android.util.Log.i(CARMEDIA_LIUI_TAG, "setLiUiDriverLayoutMode: LayoutMode= " + mode);
        try {
            WindowManagerGlobal.getWindowManagerService().setLiUiDriverLayoutMode(mode);
        } catch (RemoteException e) {
            android.util.Log.w(CARMEDIA_LIUI_TAG, "setLiUiDriverLayoutMode failed", e);
        }
    }

"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def patch_listener_aidl():
    LISTENER_TEXT.encode("ascii")  # AIDL в этом дереве только ASCII
    if LISTENER_AIDL.is_file():
        if LISTENER_AIDL.read_text(encoding="utf-8") != LISTENER_TEXT:
            fail("ILiUiLayoutListener.aidl уже есть и отличается, разберись руками: %s" % LISTENER_AIDL)
        print("ILiUiLayoutListener.aidl: на месте")
        return
    LISTENER_AIDL.write_text(LISTENER_TEXT, encoding="utf-8")
    print("ILiUiLayoutListener.aidl: создан")


def patch_iwm():
    if not IWM_AIDL.is_file():
        fail("не найден " + str(IWM_AIDL))
    IWM_METHODS.encode("ascii")
    src = IWM_AIDL.read_text(encoding="utf-8")
    if MARK_AIDL in src:
        print("IWindowManager.aidl: правка уже стоит, пропускаю")
        return
    if src.count(IWM_IMPORT_OLD) != 1:
        fail("IWindowManager.aidl: не нашёл import IDisplayWindowRotationController")
    if src.count(IWM_METHODS_ANCHOR) != 1:
        fail("IWindowManager.aidl: не нашёл hideTransientBarsByType (круг с ним не применён?)")
    if "LiUiDriverLayoutMode" in src or "ILiUiLayoutListener" in src:
        fail("IWindowManager.aidl: методы LiUi уже есть без метки круга 89, разберись руками")
    src = src.replace(IWM_IMPORT_OLD, IWM_IMPORT_NEW, 1)
    at = src.index(IWM_METHODS_ANCHOR)
    eol = src.index("\n", at) + 1
    src = src[:eol] + IWM_METHODS + src[eol:]
    IWM_AIDL.write_text(src, encoding="utf-8")
    print("IWindowManager.aidl: добавлены add/removeLiUiLayoutListener и get/setLiUiDriverLayoutMode")


def patch_impl():
    if not WM_IMPL.is_file():
        fail("не найден " + str(WM_IMPL))
    src = WM_IMPL.read_text(encoding="utf-8")
    if MARK in src:
        print("WindowManagerImpl.java: правка уже стоит, пропускаю")
        return
    if src.count(IMPL_ANCHOR) != 1:
        fail("WindowManagerImpl.java: не нашёл getCurrentWindowMetrics")
    if "LiUiDriverLayoutMode" in src:
        fail("WindowManagerImpl.java: методы LiUi уже есть без метки круга 89, разберись руками")
    src = src.replace(IMPL_ANCHOR, IMPL_BLOCK + IMPL_ANCHOR, 1)
    WM_IMPL.write_text(src, encoding="utf-8")
    print("WindowManagerImpl.java: слушатели и режим раскладки идут через WindowManagerService")


def main():
    wm = VIEW / "WindowManager.java"
    if not wm.is_file() or "interface LiUiLayoutListener" not in wm.read_text(encoding="utf-8"):
        fail("WindowManager.java: нет интерфейса LiUiLayoutListener (patch-framework.py не применён?)")
    patch_listener_aidl()
    patch_iwm()
    patch_impl()
    print()
    print("Собирать вместе с кругом 90 (реализация в WindowManagerService).")
    print("Проверка после сборки:")
    print("  adb -s emulator-5554 shell dumpsys window | head   (system_server жив)")
    print("  logcat: WindowManagerImpl: onLiUiDriverLayoutModeChange ... при смене режима в Настройках")


if __name__ == "__main__":
    main()
