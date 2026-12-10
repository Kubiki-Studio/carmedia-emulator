#!/usr/bin/env python3
"""Круг 104: освобождать AI-area и скрывать quick bar под полноэкранным климатом.

Круги 99 и 103 восстановили coverAiArea -> onAiAreaStateChanged, но одной
рассылки приложению недостаточно: DisplayPolicy продолжал резервировать 974 px
под TYPE_QUICK_BAR, а поверхность MainSidePanel оставалась выше окна климата.

Эта правка делает состояние covered частью политики quick bar: снимает inset,
скрывает само системное окно и отправляет новую конфигурацию дисплея. При
закрытии климата исходная ширина и панель возвращаются.

Применение: python3 patch-r104-climate-fullscreen.py /build/aosp
"""

import sys
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
BASE = ROOT / "frameworks/base"
DISPLAY_POLICY = BASE / "services/core/java/com/android/server/wm/DisplayPolicy.java"
WMS = BASE / "services/core/java/com/android/server/wm/WindowManagerService.java"
MARK = "круг 104"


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


DP_FIELD_OLD = """    private WindowState mCarmediaQuickBar = null;
    private int mCarmediaQuickBarWidth = 0;
    private boolean mCarmediaQuickBarProviderSet = false;
"""
DP_FIELD_NEW = """    private WindowState mCarmediaQuickBar = null;
    private int mCarmediaQuickBarWidth = 0;
    private boolean mCarmediaQuickBarProviderSet = false;
    // carmedia (круг 104): полноэкранное окно с coverAiArea временно заменяет quick bar.
    private boolean mCarmediaAiAreaCovered = false;
"""

DP_ADD_OLD = """                    mCarmediaQuickBar = win;
                    mCarmediaQuickBarProviderSet = false;
                    carmediaUpdateQuickBarProvider();
                    Slog.i(TAG, \"QUICK BAR: \" + win);
"""
DP_ADD_NEW = """                    mCarmediaQuickBar = win;
                    mCarmediaQuickBarProviderSet = false;
                    carmediaUpdateQuickBarProvider();
                    if (mCarmediaAiAreaCovered) {
                        win.hideLw(false /* doAnimation */);
                    }
                    Slog.i(TAG, \"QUICK BAR: \" + win);
"""

DP_WIDTH_OLD = """    private int carmediaQuickBarWidthForRotation(int rotation) {
        if (!mDisplayContent.isDefaultDisplay || mService.getLiUiDriverLayoutMode() != 1) {
            return 0;
        }
"""
DP_WIDTH_NEW = """    private int carmediaQuickBarWidthForRotation(int rotation) {
        if (!mDisplayContent.isDefaultDisplay || mService.getLiUiDriverLayoutMode() != 1
                || mCarmediaAiAreaCovered) {
            return 0;
        }
"""

DP_PROVIDER_OLD = """    void carmediaUpdateQuickBarProvider() {
        final boolean show = mCarmediaQuickBar != null && mService.getLiUiDriverLayoutMode() == 1;
"""
DP_PROVIDER_NEW = """    void carmediaUpdateQuickBarProvider() {
        final boolean show = mCarmediaQuickBar != null && mService.getLiUiDriverLayoutMode() == 1
                && !mCarmediaAiAreaCovered;
"""

DP_SETTER_ANCHOR = """    private void carmediaLayoutQuickBar(DisplayFrames displayFrames) {
"""
DP_SETTER_NEW = """    // carmedia (круг 104): вызывается под mGlobalLock после смены coverAiArea.
    void carmediaSetAiAreaCovered(boolean covered) {
        if (mCarmediaAiAreaCovered == covered) {
            return;
        }
        mCarmediaAiAreaCovered = covered;
        carmediaUpdateQuickBarProvider();
        if (mCarmediaQuickBar != null) {
            if (covered) {
                mCarmediaQuickBar.hideLw(false /* doAnimation */);
            } else {
                mCarmediaQuickBar.showLw(false /* doAnimation */);
            }
        }
        Slog.i(TAG, "setAiAreaCovered covered=" + covered + " bar=" + mCarmediaQuickBar);
    }

    private void carmediaLayoutQuickBar(DisplayFrames displayFrames) {
"""

WMS_HANDLER_OLD = """        mH.post(() -> {
            synchronized (mLiUiLayoutListeners) {
                final int count = mLiUiLayoutListeners.beginBroadcast();
"""
WMS_HANDLER_NEW = """        mH.post(() -> {
            // carmedia (круг 104): освобождаем геометрию дисплея и скрываем поверхность
            // quick bar вне layout-прохода, но под глобальной блокировкой WindowManager.
            synchronized (mGlobalLock) {
                final DisplayContent dc = mRoot.getDisplayContent(displayId);
                if (dc != null) {
                    dc.getDisplayPolicy().carmediaSetAiAreaCovered(isAiAreaCovered);
                    dc.setLayoutNeeded();
                    dc.sendNewConfiguration();
                    mWindowPlacerLocked.requestTraversal();
                }
            }
            synchronized (mLiUiLayoutListeners) {
                final int count = mLiUiLayoutListeners.beginBroadcast();
"""


def main():
    patch(DISPLAY_POLICY, [
        ("quick bar covered field", DP_FIELD_OLD, DP_FIELD_NEW),
        ("quick bar registration", DP_ADD_OLD, DP_ADD_NEW),
        ("quick bar width", DP_WIDTH_OLD, DP_WIDTH_NEW),
        ("quick bar provider", DP_PROVIDER_OLD, DP_PROVIDER_NEW),
        ("covered state setter", DP_SETTER_ANCHOR, DP_SETTER_NEW),
    ])
    patch(WMS, [("AI area handler", WMS_HANDLER_OLD, WMS_HANDLER_NEW)])
    print("Круг 104 применён. После сборки проверить климат: MainSidePanel должен")
    print("скрыться, конфигурация стать w2880dp, после закрытия вернуться к w1906dp.")


if __name__ == "__main__":
    main()
