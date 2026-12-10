#!/usr/bin/env python3
# Круг 91. Режим раскладки водительского экрана Lixiang, часть 4 из 5: геометрия (DisplayPolicy).
#
# Симптом. В режиме 1 окна приложений у нас лежат на всю ширину 2880 под карточкой сайдбара
# (MainSidePanel, 974x1440 слева), конфигурация приложений w2880dp. На машине они правее карточки.
#
# Как на машине (дамп HU_SS2MAXF-full-20260906-011824 и apktool её services.jar):
#   - DisplayFrames экрана 0: mStable=[974,80][2880,1440], mDock=[974,80][2880,1440],
#     mContent=[974,80][2880,1440] (у пассажирского экрана левый край 0);
#   - InsetsSource type=ITYPE_QUICK_BAR frame=[0,0][974,1620] visible=true, провайдер MainSidePanel;
#   - обычная задача (ru.yandex.yandexnavi): w1906dp, mAppBounds=Rect(0, 0 - 1906, 1440).
#     Левый край appBounds 0 при ширине 2880-974: машина уменьшает только ширину
#     (getNonDecorDisplayWidth), а getNonDecorInsetsLw панель карточки не учитывает. Так и оставляем,
#     не "исправлять";
#   - DisplayPolicy: mQuickBar ставится в addWindowLw для TYPE_QUICK_BAR, там же
#     updateQuickBarProvider(getLiUiDriverLayoutMode() == 1). updateQuickBarProvider(show):
#     show -> setInsetProvider(ITYPE_QUICK_BAR, mQuickBar, lambda$15), иначе setInsetProvider(20, null,
#     null). lambda$15 (позиция LEFT): left=0, top=0, right=mQuickBarWidth, bottom=mDisplayHeight;
#   - beginLayoutLw: layoutNavigationBar, layoutStatusBar, затем layoutQuickBar(quickBarVisible =
#     провайдер виден && режим == 1). layoutQuickBar: рамки самого окна (parent/display = mUnrestricted,
#     content/visible/stable = mStable, decor пустой), computeFrame, затем при видимой панели
#     mStable/mStableFullscreen/mRestricted/mDock.left = 974, mSystem.left = 974,
#     mCurrent/mVoiceContent/mContent = mDock;
#   - layoutWindowLw в самом начале пропускает mQuickBar, как строку состояния и навигацию;
#   - getNonDecorDisplayWidth: если mHasQuickBar (водительский экран) и режим == 1 и поворот
#     landscape/seascape, ширина минус mQuickBarWidthForRotation[rotation];
#   - ширина из ресурса android:dimen/quickbar_width_landscape (0x01050227) = 974dp (aapt по
#     framework-res.apk машины; в другом квалификаторе 487dp). При 160 dpi это 974 px, столько же
#     запрашивает окно MainSidePanel;
#   - в дампе ITYPE_QUICK_BAR есть в Control map, то есть тип управляемый (controllable). Это нужно,
#     чтобы окно-провайдер не получало собственную вставку (InsetsStateController.getInsetsForDispatch
#     убирает источник только у своего управляемого провайдера). Управляющее окно (control target)
#     мы не назначаем: InsetsPolicy раздаёт управление только строке состояния и навигации, источник
#     остаётся видимым по состоянию сервера.
#
# Что переносим: всё перечисленное, позиция только LEFT, водительский экран = экран 0.
# Не переносим: BarController панели (прозрачность, временный показ, прятанье окна политикой в режиме 0;
# в режиме 0 сайдбар сам ставит RootView в GONE), layoutRightBar, вызов layoutQuickBar в
# simulateLayoutDisplay (у нас нет поворотов с фиксацией, WindowMetrics берут реальный InsetsState),
# чтения режима в TaskSnapshotController, RecentsAnimationController, Dimmer, ActivityRecord,
# InsetsSourceProvider (снимки задач, затемнение, анимация недавних), Task.getLiUiDriverLayoutModeInset
# (только путь size-compat, и арифметика там сомнительная: inset справа на полную ширину).
#
# Порядок: 88 -> 89 -> 90 -> 91 -> 92. Нужны круг 88 (ITYPE_QUICK_BAR) и круг 90 (место в
# WindowManagerService.setLiUiDriverLayoutMode для обновления провайдера).

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
WM_DIR = ROOT / "frameworks/base/services/core/java/com/android/server/wm"
DP = WM_DIR / "DisplayPolicy.java"
ISP = WM_DIR / "InsetsSourceProvider.java"
WMS = WM_DIR / "WindowManagerService.java"
RES = ROOT / "frameworks/base/core/res/res/values"
DIMENS = RES / "dimens.xml"
SYMBOLS = RES / "symbols.xml"
INSETS_STATE = ROOT / "frameworks/base/core/java/android/view/InsetsState.java"
MARK = "круг 91"

# ---------- DisplayPolicy.java ----------
DP_IMPORT_OLD = "import static android.view.InsetsState.ITYPE_NAVIGATION_BAR;\n"
DP_IMPORT_NEW = DP_IMPORT_OLD + "import static android.view.InsetsState.ITYPE_QUICK_BAR;\n"

DP_FIELD_OLD = "    private int mExtraNavBarAltPosition = ALT_BAR_UNKNOWN;\n"
DP_FIELD_NEW = DP_FIELD_OLD + """
    // carmedia (круг 91): панель карточки Lixiang (окно MainSidePanel типа TYPE_QUICK_BAR из
    // com.lixiang.sidebar), как mQuickBar/mQuickBarWidth в DisplayPolicy машины. Только экран 0.
    private WindowState mCarmediaQuickBar = null;
    private int mCarmediaQuickBarWidth = 0;
    private boolean mCarmediaQuickBarProviderSet = false;
"""

DP_ADD_OLD = """            default:
                if (attrs.providesInsetsTypes != null) {
"""
DP_ADD_NEW = """            case WindowManager.LayoutParams.TYPE_QUICK_BAR:
                // carmedia (круг 91): как addWindowLw машины: запоминаем панель карточки и
                // публикуем ITYPE_QUICK_BAR, если режим раскладки 1.
                if (mDisplayContent.isDefaultDisplay) {
                    mCarmediaQuickBar = win;
                    mCarmediaQuickBarProviderSet = false;
                    carmediaUpdateQuickBarProvider();
                    Slog.i(TAG, "QUICK BAR: " + win);
                }
                break;
""" + DP_ADD_OLD

DP_REMOVE_OLD = """        } else if (mExtraNavBarAlt == win) {
            mExtraNavBarAlt = null;
            mDisplayContent.setInsetProvider(ITYPE_EXTRA_NAVIGATION_BAR, null, null);
        }
"""
DP_REMOVE_NEW = """        } else if (mExtraNavBarAlt == win) {
            mExtraNavBarAlt = null;
            mDisplayContent.setInsetProvider(ITYPE_EXTRA_NAVIGATION_BAR, null, null);
        } else if (mCarmediaQuickBar == win) {
            // carmedia (круг 91): иначе после падения сайдбара источник 974 остался бы навсегда.
            mCarmediaQuickBar = null;
            mCarmediaQuickBarProviderSet = false;
            mDisplayContent.setInsetProvider(ITYPE_QUICK_BAR, null, null);
        }
"""

DP_BEGIN_OLD = """        updateSysUiVisibility |= layoutStatusBar(displayFrames, sysui,
                null /* simulatedContentFrame */);
"""
DP_BEGIN_NEW = DP_BEGIN_OLD + """        carmediaLayoutQuickBar(displayFrames); // carmedia (круг 91): как layoutQuickBar машины
"""

DP_LAYOUTWIN_OLD = """        if ((win == mStatusBar && !canReceiveInput(win)) || win == mNavigationBar
                || mScreenDecorWindows.contains(win)) {
            return;
        }
"""
DP_LAYOUTWIN_NEW = """        if ((win == mStatusBar && !canReceiveInput(win)) || win == mNavigationBar
                || mScreenDecorWindows.contains(win)
                // carmedia (круг 91): панель карточки уже разложена в beginLayoutLw, как на машине.
                || win == mCarmediaQuickBar) {
            return;
        }
"""

DP_WIDTH_OLD = """        if (displayCutout != null) {
            width -= displayCutout.getSafeInsetLeft() + displayCutout.getSafeInsetRight();
        }
        return width;
    }
"""
DP_WIDTH_NEW = """        // carmedia (круг 91): как на машине, в режиме 1 ширина приложений без панели карточки
        // (w1906dp). Левую вставку в getNonDecorInsetsLw машина не добавляет (appBounds 0..1906).
        width -= carmediaQuickBarWidthForRotation(rotation);
""" + DP_WIDTH_OLD

DP_CFG_OLD = """        mNavigationBarWidthForRotationDefault[seascapeRotation] =
                res.getDimensionPixelSize(R.dimen.navigation_bar_width);
"""
DP_CFG_NEW = DP_CFG_OLD + """
        // carmedia (круг 91): ширина панели карточки, ресурс как на машине.
        mCarmediaQuickBarWidth = res.getDimensionPixelSize(R.dimen.quickbar_width_landscape);
"""

DP_METHODS_ANCHOR = "    void updateHideNavInputEventReceiver() {\n"
DP_METHODS = """    // carmedia (круг 91): панель карточки Lixiang в режиме раскладки 1, по DisplayPolicy машины
    // (layoutQuickBar, updateQuickBarProvider, lambda$updateQuickBarProvider$15). Позиция только LEFT.
    private int carmediaQuickBarWidthForRotation(int rotation) {
        if (!mDisplayContent.isDefaultDisplay || mService.getLiUiDriverLayoutMode() != 1) {
            return 0;
        }
        final DisplayRotation displayRotation = mDisplayContent.getDisplayRotation();
        if (rotation != displayRotation.getLandscapeRotation()
                && rotation != displayRotation.getSeascapeRotation()) {
            return 0;
        }
        return mCarmediaQuickBarWidth;
    }

    /** Публикует или снимает ITYPE_QUICK_BAR по текущему режиму. Вызывать под mGlobalLock. */
    void carmediaUpdateQuickBarProvider() {
        final boolean show = mCarmediaQuickBar != null && mService.getLiUiDriverLayoutMode() == 1;
        if (show == mCarmediaQuickBarProviderSet) {
            return;
        }
        mCarmediaQuickBarProviderSet = show;
        Slog.i(TAG, "setQuickBarVisibleState show=" + show + " bar=" + mCarmediaQuickBar);
        if (show) {
            mDisplayContent.setInsetProvider(ITYPE_QUICK_BAR, mCarmediaQuickBar,
                    (displayFrames, windowState, inOutFrame) -> {
                        // Как lambda$15 машины: полоса на всю высоту экрана, не по окну (974x1440).
                        inOutFrame.left = 0;
                        inOutFrame.top = 0;
                        inOutFrame.right = carmediaQuickBarWidthForRotation(displayFrames.mRotation);
                        inOutFrame.bottom = displayFrames.mDisplayHeight;
                    });
        } else {
            mDisplayContent.setInsetProvider(ITYPE_QUICK_BAR, null, null);
        }
    }

    private void carmediaLayoutQuickBar(DisplayFrames displayFrames) {
        final WindowState bar = mCarmediaQuickBar;
        if (bar == null) {
            return;
        }
        // Сначала рамка самого окна, потом сужение DisplayFrames: иначе панель уехала бы на x=974.
        sTmpRect.setEmpty();
        final WindowFrames windowFrames = bar.getLayoutingWindowFrames();
        windowFrames.setFrames(displayFrames.mUnrestricted /* parentFrame */,
                displayFrames.mUnrestricted /* displayFrame */,
                displayFrames.mStable /* contentFrame */,
                displayFrames.mStable /* visibleFrame */, sTmpRect /* decorFrame */,
                displayFrames.mStable /* stableFrame */);
        bar.computeFrame(displayFrames);
        final int width = carmediaQuickBarWidthForRotation(displayFrames.mRotation);
        if (width <= 0) {
            return;
        }
        final int right = displayFrames.mUnrestricted.left + width;
        displayFrames.mStable.left = right;
        displayFrames.mStableFullscreen.left = right;
        displayFrames.mRestricted.left = right;
        displayFrames.mDock.left = right;
        displayFrames.mSystem.left = right;
        displayFrames.mCurrent.set(displayFrames.mDock);
        displayFrames.mVoiceContent.set(displayFrames.mDock);
        displayFrames.mContent.set(displayFrames.mDock);
    }

"""

# ---------- InsetsSourceProvider.java ----------
ISP_OLD = """        if (type == ITYPE_STATUS_BAR || type == ITYPE_NAVIGATION_BAR || type == ITYPE_CLIMATE_BAR
                || type == ITYPE_EXTRA_NAVIGATION_BAR) {
"""
ISP_NEW = """        if (type == ITYPE_STATUS_BAR || type == ITYPE_NAVIGATION_BAR || type == ITYPE_CLIMATE_BAR
                || type == ITYPE_EXTRA_NAVIGATION_BAR
                // carmedia (круг 91): панель карточки Lixiang управляемая, как на машине (есть в
                // Control map). Так окно MainSidePanel не получает собственную вставку.
                || type == android.view.InsetsState.ITYPE_QUICK_BAR) {
"""

# ---------- WindowManagerService.java ----------
WMS_HOOK = "                    // carmedia (круг 90): место для обновления панели карточки (DisplayPolicy)\n"
WMS_HOOK_NEW = ("                    // carmedia (круг 91): публикуем/снимаем ITYPE_QUICK_BAR по новому режиму.\n"
                "                    dc.getDisplayPolicy().carmediaUpdateQuickBarProvider();\n")

# ---------- ресурсы ----------
DIMEN_OLD = '    <dimen name="navigation_bar_width">48dp</dimen>\n'
DIMEN_NEW = DIMEN_OLD + """    <!-- carmedia (круг 91): ширина панели карточки Lixiang (окно MainSidePanel, TYPE_QUICK_BAR) в
         режиме раскладки liui_driver_layout_mode = 1. Имя и значение как в framework-res машины
         (android:dimen/quickbar_width_landscape = 974dp). При 160 dpi это 974 px. -->
    <dimen name="quickbar_width_landscape">974dp</dimen>
"""
SYMBOL_OLD = '  <java-symbol type="dimen" name="navigation_bar_width" />\n'
SYMBOL_NEW = SYMBOL_OLD + '  <java-symbol type="dimen" name="quickbar_width_landscape" />\n'


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def apply(path, edits, mark=MARK):
    if not path.is_file():
        fail("не найден " + str(path))
    src = path.read_text(encoding="utf-8")
    if mark in src:
        print("%s: правка уже стоит, пропускаю" % path.name)
        return
    for name, old, _ in edits:
        if src.count(old) != 1:
            fail("%s: не нашёл %s в ожидаемом виде (совпадений %d)" % (path.name, name, src.count(old)))
    for _, old, new in edits:
        src = src.replace(old, new, 1)
    if mark not in src:
        fail("%s: после правки нет метки, скрипт сломан" % path.name)
    path.write_text(src, encoding="utf-8")
    print("%s: правка применена" % path.name)


def check_deps():
    if not INSETS_STATE.is_file() or "ITYPE_QUICK_BAR" not in INSETS_STATE.read_text(encoding="utf-8"):
        fail("нет ITYPE_QUICK_BAR в InsetsState.java, сначала примени patch-r88.py")
    wms = WMS.read_text(encoding="utf-8") if WMS.is_file() else ""
    if "carmediaUpdateQuickBarProvider" not in wms and wms.count(WMS_HOOK) != 1:
        fail("WindowManagerService.java: нет метки круга 90, сначала примени patch-r90.py")
    wm = (ROOT / "frameworks/base/core/java/android/view/WindowManager.java")
    if "TYPE_QUICK_BAR = FIRST_SYSTEM_WINDOW + 210" not in wm.read_text(encoding="utf-8"):
        fail("WindowManager.java: нет TYPE_QUICK_BAR (2210), patch-framework.py не применён?")


def patch_wms():
    src = WMS.read_text(encoding="utf-8")
    if "carmediaUpdateQuickBarProvider" in src:
        print("WindowManagerService.java: вызов DisplayPolicy уже стоит, пропускаю")
        return
    WMS.write_text(src.replace(WMS_HOOK, WMS_HOOK_NEW, 1), encoding="utf-8")
    print("WindowManagerService.java: setLiUiDriverLayoutMode обновляет панель карточки")


def main():
    check_deps()
    apply(DP, [
        ("import ITYPE_NAVIGATION_BAR", DP_IMPORT_OLD, DP_IMPORT_NEW),
        ("mExtraNavBarAltPosition", DP_FIELD_OLD, DP_FIELD_NEW),
        ("addWindowLw default:", DP_ADD_OLD, DP_ADD_NEW),
        ("removeWindowLw mExtraNavBarAlt", DP_REMOVE_OLD, DP_REMOVE_NEW),
        ("beginLayoutLw layoutStatusBar", DP_BEGIN_OLD, DP_BEGIN_NEW),
        ("layoutWindowLw начало", DP_LAYOUTWIN_OLD, DP_LAYOUTWIN_NEW),
        ("getNonDecorDisplayWidth конец", DP_WIDTH_OLD, DP_WIDTH_NEW),
        ("onConfigurationChanged navigation_bar_width", DP_CFG_OLD, DP_CFG_NEW),
        ("updateHideNavInputEventReceiver", DP_METHODS_ANCHOR, DP_METHODS + DP_METHODS_ANCHOR),
    ])
    apply(ISP, [("mControllable по типу", ISP_OLD, ISP_NEW)])
    patch_wms()
    # quickbar_width_landscape (974dip) уже приходит из carmedia_lixiang.xml, выгрузки ресурсов
    # машины. Второе определение в dimens.xml aapt2 считает конфликтом, поэтому добавляем его
    # только если выгрузки нет. 974dp == 974px только при 160 dpi, как у AVD и у машины.
    lixiang = RES / "carmedia_lixiang.xml"
    if lixiang.is_file() and 'name="quickbar_width_landscape"' in lixiang.read_text(encoding="utf-8"):
        print("dimens.xml: quickbar_width_landscape уже есть в carmedia_lixiang.xml, пропускаю")
    else:
        apply(DIMENS, [("navigation_bar_width", DIMEN_OLD, DIMEN_NEW)])
    apply(SYMBOLS, [("java-symbol navigation_bar_width", SYMBOL_OLD, SYMBOL_NEW)],
          mark='name="quickbar_width_landscape"')
    print()
    print("Проверка после сборки (adb -s emulator-5554), режим 1 (по умолчанию):")
    print("  shell dumpsys window displays | grep -A9 'DisplayFrames w=2880'")
    print("      у экрана 0: mStable=[974,80][2880,1440] mDock=[974,80][2880,1440] mContent=[974,80]...")
    print("  shell dumpsys window | grep ITYPE_QUICK_BAR")
    print("      InsetsSource type=ITYPE_QUICK_BAR frame=[0,0][974,1620] visible=true")
    print("  shell dumpsys window windows | grep -A4 'MainSidePanel}:'   окно по-прежнему (0,0)(974x1440)")
    print("  shell dumpsys activity activities | grep -m3 'mAppBounds'")
    print("      у обычной полноэкранной задачи w1906dp, mAppBounds=Rect(0, 0 - 1906, 1440)")
    print("  скриншот: приложение (например com.kubiki.carmedia) начинается правее карточки, x=974")
    print("  режим 0 (пункт Настроек 'Central Control Screen Layout'): источник пустой, DisplayFrames")
    print("      слева 0, конфигурация снова w2880dp, карточка сайдбара скрыта (RootView GONE)")
    print("  logcat -s WindowManager: 'QUICK BAR: Window{... MainSidePanel}', 'setQuickBarVisibleState'")


if __name__ == "__main__":
    main()
