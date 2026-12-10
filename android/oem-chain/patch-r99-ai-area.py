#!/usr/bin/env python3
"""Круг 99: динамическое состояние AI-области, как в оригинальной голове Lixiang.

Окна климата уже передают LayoutParams.coverAiArea=true (круг 94), но AOSP не
обрабатывает этот флаг. На машине DisplayContent собирает состояние всех видимых
окон во время layout, WindowManagerService рассылает его ILiUiLayoutListener, а
LiSideBarFront скрывает карточки, пока область перекрыта.

Применение: python3 patch-r99-ai-area.py /build/aosp
"""

import sys
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
BASE = ROOT / "frameworks/base"
DISPLAY_CONTENT = BASE / "services/core/java/com/android/server/wm/DisplayContent.java"
DISPLAY_POLICY = BASE / "services/core/java/com/android/server/wm/DisplayPolicy.java"
WMS = BASE / "services/core/java/com/android/server/wm/WindowManagerService.java"
IWM = BASE / "core/java/android/view/IWindowManager.aidl"
WM_IMPL = BASE / "core/java/android/view/WindowManagerImpl.java"
MARK = "круг 99"


def fail(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def patch(path, edits):
    if not path.is_file():
        fail("не найден " + str(path))
    source = path.read_text(encoding="utf-8")
    if MARK in source:
        print(f"{path.name}: правка уже стоит, пропускаю")
        return
    for name, old, _new in edits:
        count = source.count(old)
        if count != 1:
            fail(f"{path.name}: якорь {name!r}, совпадений {count}, ожидалось 1")
    for _name, old, new in edits:
        source = source.replace(old, new, 1)
    if MARK not in source:
        fail(f"{path.name}: после правки нет метки {MARK!r}")
    path.write_text(source, encoding="utf-8")
    print(f"{path.name}: правка применена")


DC_IMPORT_OLD = "import static android.view.InsetsState.ITYPE_IME;\n"
DC_IMPORT_NEW = """import static android.view.InsetsState.ITYPE_IME;
import static android.view.InsetsState.ITYPE_QUICK_BAR; // carmedia (круг 99)
"""

DC_FIELD_OLD = "    private boolean mTmpWindowsBehindIme;\n"
DC_FIELD_NEW = """    private boolean mTmpWindowsBehindIme;

    // carmedia (круг 99): состояние области левой карточки. Имена и жизненный цикл повторяют
    // mCur/PreIsAiAreaHidden/Covered из services.jar машины.
    private boolean mCarmediaCurAiAreaCovered;
    private boolean mCarmediaCurAiAreaHidden;
    private boolean mCarmediaPreviousAiAreaCovered;
    private boolean mCarmediaPreviousAiAreaHidden;
"""

DC_CONSUMER_OLD = "    private final Consumer<WindowState> mPerformLayout = w -> {\n"
DC_CONSUMER_NEW = """    // carmedia (круг 99): DisplayContent.updateGestureState машины, только часть AI-area.
    // Климат и другие полноэкранные окна ставят coverAiArea; отсутствие/скрытие quick bar означает,
    // что сама AI-область скрыта. Состояние собирается по всем видимым окнам каждого layout.
    private void carmediaUpdateAiAreaState(WindowState win) {
        if (win == null || !win.isVisibleLw()) {
            return;
        }
        if (win.getAttrs().coverAiArea) {
            mCarmediaCurAiAreaCovered = true;
        }
        if (!mCarmediaCurAiAreaHidden
                && (getInsetsPolicy().isHidden(ITYPE_QUICK_BAR)
                        || !mDisplayPolicy.carmediaHasQuickBar())) {
            mCarmediaCurAiAreaHidden = true;
        }
    }

    private final Consumer<WindowState> mPerformLayout = w -> {
"""

DC_CALL_OLD = """            final boolean firstLayout = !w.isLaidOut();
            getDisplayPolicy().layoutWindowLw(w, null, mDisplayFrames);
"""
DC_CALL_NEW = """            final boolean firstLayout = !w.isLaidOut();
            carmediaUpdateAiAreaState(w); // carmedia (круг 99)
            getDisplayPolicy().layoutWindowLw(w, null, mDisplayFrames);
"""

DC_RESET_OLD = """        // Used to indicate that we have processed the IME window.
        mTmpWindowsBehindIme = false;

        // First perform layout of any root windows (not attached to another window).
"""
DC_RESET_NEW = """        // Used to indicate that we have processed the IME window.
        mTmpWindowsBehindIme = false;

        // carmedia (круг 99): как на машине, каждый layout заново собирает состояние по окнам.
        mCarmediaCurAiAreaCovered = false;
        mCarmediaCurAiAreaHidden = false;

        // First perform layout of any root windows (not attached to another window).
"""

DC_NOTIFY_OLD = """        // First perform layout of any root windows (not attached to another window).
        forAllWindows(mPerformLayout, true /* traverseTopToBottom */);

        // Used to indicate that we have processed the dream window and all additional attached
"""
DC_NOTIFY_NEW = """        // First perform layout of any root windows (not attached to another window).
        forAllWindows(mPerformLayout, true /* traverseTopToBottom */);

        // carmedia (круг 99): DisplayContent.performLayout машины вызывает setAiAreaState только
        // при изменении, чтобы не будить сайдбар на каждом проходе layout.
        if (mCarmediaPreviousAiAreaCovered != mCarmediaCurAiAreaCovered
                || mCarmediaPreviousAiAreaHidden != mCarmediaCurAiAreaHidden) {
            mCarmediaPreviousAiAreaCovered = mCarmediaCurAiAreaCovered;
            mCarmediaPreviousAiAreaHidden = mCarmediaCurAiAreaHidden;
            mWmService.setAiAreaState(mDisplayId, mCarmediaCurAiAreaHidden,
                    mCarmediaCurAiAreaCovered);
        }

        // Used to indicate that we have processed the dream window and all additional attached
"""

DP_ANCHOR_OLD = """    private int carmediaQuickBarWidthForRotation(int rotation) {
"""
DP_ANCHOR_NEW = """    // carmedia (круг 99): аналог проверки mQuickBar != null в DisplayContent машины.
    boolean carmediaHasQuickBar() {
        return mCarmediaQuickBar != null;
    }

    private int carmediaQuickBarWidthForRotation(int rotation) {
"""

WMS_FIELD_OLD = """    private final android.os.RemoteCallbackList<android.view.ILiUiLayoutListener>
            mLiUiLayoutListeners = new android.os.RemoteCallbackList<>();
"""
WMS_FIELD_NEW = """    private final android.os.RemoteCallbackList<android.view.ILiUiLayoutListener>
            mLiUiLayoutListeners = new android.os.RemoteCallbackList<>();
    // carmedia (круг 99): последнее состояние AI-области по displayId, как mAiAreaIsHidden
    // и mAiAreaState в WindowManagerService машины.
    private final android.util.SparseBooleanArray mCarmediaAiAreaHidden =
            new android.util.SparseBooleanArray();
    private final android.util.SparseBooleanArray mCarmediaAiAreaCovered =
            new android.util.SparseBooleanArray();
"""

WMS_METHOD_OLD = """    public void setNavBarVirtualKeyHapticFeedbackEnabled(boolean enabled) {
"""
WMS_METHOD_NEW = """    // carmedia (круг 99): WindowManagerService.setAiAreaState машины. Рассылка вынесена
    // из layout в Handler, чтобы Binder-вызовы приложений не выполнялись под глобальным WM lock.
    void setAiAreaState(int displayId, boolean isAiAreaHidden, boolean isAiAreaCovered) {
        mCarmediaAiAreaHidden.put(displayId, isAiAreaHidden);
        mCarmediaAiAreaCovered.put(displayId, isAiAreaCovered);
        Slog.i(TAG_WM, "setAiAreaState displayId=" + displayId + " hidden="
                + isAiAreaHidden + " covered=" + isAiAreaCovered);
        mH.post(() -> {
            synchronized (mLiUiLayoutListeners) {
                final int count = mLiUiLayoutListeners.beginBroadcast();
                try {
                    for (int i = 0; i < count; i++) {
                        try {
                            mLiUiLayoutListeners.getBroadcastItem(i).onAiAreaStateChanged(
                                    displayId, isAiAreaHidden, isAiAreaCovered);
                        } catch (RemoteException e) {
                            Slog.w(TAG_WM, "onAiAreaStateChanged: " + e);
                        }
                    }
                } finally {
                    mLiUiLayoutListeners.finishBroadcast();
                }
            }
        });
    }

    @Override
    public boolean isAiAreaHidden(int displayId) {
        return displayId != android.view.Display.DEFAULT_DISPLAY
                || mCarmediaAiAreaHidden.get(displayId, false);
    }

    public void setNavBarVirtualKeyHapticFeedbackEnabled(boolean enabled) {
"""

IWM_OLD = """    int getLiUiDriverLayoutMode();
    void setLiUiDriverLayoutMode(int liuiDriverLayoutMode);
"""
IWM_NEW = """    int getLiUiDriverLayoutMode();
    void setLiUiDriverLayoutMode(int liuiDriverLayoutMode);
    // carmedia (круг 99): текущее динамическое состояние левой AI-области.
    boolean isAiAreaHidden(int displayId);
"""

IMPL_OLD = """    @Override
    public int getLiUiDriverLayoutMode() {
"""
IMPL_NEW = """    // carmedia (круг 99): состояние хранится в WMS, а не в статической заглушке интерфейса.
    @Override
    public boolean isAiAreaHidden(int displayId) {
        try {
            return WindowManagerGlobal.getWindowManagerService().isAiAreaHidden(displayId);
        } catch (RemoteException e) {
            return displayId != Display.DEFAULT_DISPLAY;
        }
    }

    @Override
    public int getLiUiDriverLayoutMode() {
"""


def main():
    patch(DISPLAY_CONTENT, [
        ("ITYPE_IME import", DC_IMPORT_OLD, DC_IMPORT_NEW),
        ("layout state field", DC_FIELD_OLD, DC_FIELD_NEW),
        ("mPerformLayout declaration", DC_CONSUMER_OLD, DC_CONSUMER_NEW),
        ("mPerformLayout call", DC_CALL_OLD, DC_CALL_NEW),
        ("AI state reset", DC_RESET_OLD, DC_RESET_NEW),
        ("AI state notification", DC_NOTIFY_OLD, DC_NOTIFY_NEW),
    ])
    patch(DISPLAY_POLICY, [("quick bar helper", DP_ANCHOR_OLD, DP_ANCHOR_NEW)])
    patch(WMS, [
        ("LiUi listener fields", WMS_FIELD_OLD, WMS_FIELD_NEW),
        ("AI area methods", WMS_METHOD_OLD, WMS_METHOD_NEW),
    ])
    patch(IWM, [("LiUi AIDL methods", IWM_OLD, IWM_NEW)])
    patch(WM_IMPL, [("WindowManagerImpl get mode", IMPL_OLD, IMPL_NEW)])
    print("Круг 99 AI-area применён. После сборки открыть/закрыть климат и проверить")
    print("setAiAreaState covered=true/false и исчезновение/возврат левой карточки.")


if __name__ == "__main__":
    main()
