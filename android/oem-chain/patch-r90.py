#!/usr/bin/env python3
# Круг 90. Режим раскладки водительского экрана Lixiang, часть 3 из 5: состояние в WindowManagerService.
#
# Симптом. Режима раскладки в системе нет: нет ключа Settings.System liui_driver_layout_mode, нет
# хранителя, сайдбар и лаунчер получают значение из заглушки в своём процессе.
#
# Как на машине (apktool её services.jar, com/android/server/wm/WindowManagerService):
#   - поле mCurrentLiUiDriverLayoutMode, в конце конструктора
#     Settings.System.getInt(cr, "liui_driver_layout_mode", 1) (по умолчанию 1);
#   - getLiUiDriverLayoutMode() отдаёт поле;
#   - setLiUiDriverLayoutMode(mode): тот же режим -> "Current layout mode not change! Do nothing!";
#     иначе clearCallingIdentity, Settings.System.putInt(cr, "liui_driver_layout_mode", mode), под
#     mGlobalLock запись поля и mRoot.updateScreenSizeConfigLocked(0, activity) (там
#     DisplayContent.sendNewConfiguration()), затем WindowManagerService$16 в mLayoutExecutor:
#     рассылка ILiUiLayoutListener.onLiUiDriverLayoutModeChange по RemoteCallbackList mLayoutListeners;
#     в конце H.FORCE_STOP_ALL_FREEZING через 2 с (у нас заморозки экрана нет, не переносим);
#   - add/removeLiUiLayoutListener: register/unregister в mLayoutListeners (WindowManagerService$11/$12).
#   - Проверки прав нет. Наблюдателя на строку настроек нет: единственный вход это setLiUiDriverLayoutMode.
# Дамп машины (dumpsys settings): liui_driver_layout_mode pkg:android value:1 default:1,
#   driving_screen_layout_status pkg:com.chehejia.car.carsettings value:0 default:0.
#
# Значение по умолчанию. Берём механизм машины (getInt с умолчанием 1) и дополнительно в systemReady
# записываем строку, если её нет, чтобы приложения, которые читают Settings.System напрямую
# (ChjOneMap SettingsProviderManager и др.), видели 1, как на машине. Через DatabaseHelper
# SettingsProvider не делаем: его значения по умолчанию ставятся только при создании/обновлении базы,
# а эмулятор не стираем. driving_screen_layout_status не трогаем: это строка самих Настроек
# (com.chehejia.car.carsettings пишет её сама, у нас она уже 0, что соответствует режиму 1).
#
# Не переносим: updateAiAreaLocation и наблюдатель Settings.Global ai_area_switch_position. На машине
# он зовёт setLiUiDriverLayoutMode(ai_area_switch_position == 0 ? 0 : 1), но только при изменении
# строки; ключа нет ни на машине, ни у нас, а его значение по умолчанию (0) дало бы режим 0,
# противоположный установившемуся на машине.
#
# Геометрию (панель карточки в DisplayPolicy) сюда вставляет круг 91 на место метки-заглушки.
#
# Порядок: 88 -> 89 -> 90 -> 91 -> 92. Круг 90 не соберётся без круга 89 (ILiUiLayoutListener и
# новые методы IWindowManager), круг 89 не соберётся без круга 90.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
WMS = ROOT / "frameworks/base/services/core/java/com/android/server/wm/WindowManagerService.java"
MARK = "круг 90"
HOOK = "                    // carmedia (круг 90): место для обновления панели карточки (DisplayPolicy)\n"

FIELD_ANCHOR = "    SettingsObserver mSettingsObserver;\n"
FIELD_ADDED = """
    // carmedia (круг 90): режим раскладки водительского экрана Lixiang, как в WMS машины:
    // 1 = карточка слева закреплена, окна приложений правее неё (раскладка 2/3), 0 = на весь экран.
    // Хранится в Settings.System liui_driver_layout_mode, по умолчанию 1.
    static final String CARMEDIA_LIUI_DRIVER_LAYOUT_MODE = "liui_driver_layout_mode";
    private volatile int mCurrentLiUiDriverLayoutMode = 1;
    private final android.os.RemoteCallbackList<android.view.ILiUiLayoutListener>
            mLiUiLayoutListeners = new android.os.RemoteCallbackList<>();
"""

CTOR_ANCHOR = "        mSettingsObserver = new SettingsObserver();\n"
CTOR_ADDED = """
        // carmedia (круг 90): как в конце конструктора WMS машины. SettingsProvider к этому моменту
        // уже поднят (SystemServer: installSystemProviders раньше WindowManagerService.main), try на
        // всякий случай: при ошибке остаётся 1, как значение по умолчанию на машине.
        try {
            mCurrentLiUiDriverLayoutMode = Settings.System.getInt(mContext.getContentResolver(),
                    CARMEDIA_LIUI_DRIVER_LAYOUT_MODE, 1);
        } catch (RuntimeException e) {
            Slog.w(TAG_WM, "liui_driver_layout_mode read failed", e);
        }
"""

READY_ANCHOR = "        UiThread.getHandler().post(mSettingsObserver::loadSettings);\n"
READY_ADDED = "        carmediaSeedLiUiDriverLayoutMode(); // carmedia (круг 90)\n"

METHODS_ANCHOR = ("    public void hideTransientBarsByType(int displayId, int[] types) {}"
                  " // carmedia: добавка Lixiang, без эффекта\n")
METHODS_ADDED = """
    // carmedia (круг 90): режим раскладки водительского экрана Lixiang, перенесено по services.jar
    // машины (WindowManagerService.get/setLiUiDriverLayoutMode, add/removeLiUiLayoutListener, $16).
    private void carmediaSeedLiUiDriverLayoutMode() {
        // На машине строка есть всегда (pkg:android, default:1). У нас после первой загрузки её нет,
        // пишем текущее значение, чтобы приложения, читающие Settings.System напрямую, видели 1.
        try {
            if (Settings.System.getString(mContext.getContentResolver(),
                    CARMEDIA_LIUI_DRIVER_LAYOUT_MODE) == null) {
                Settings.System.putInt(mContext.getContentResolver(),
                        CARMEDIA_LIUI_DRIVER_LAYOUT_MODE, mCurrentLiUiDriverLayoutMode);
                Slog.i(TAG_WM, "liui_driver_layout_mode seeded: " + mCurrentLiUiDriverLayoutMode);
            }
        } catch (RuntimeException e) {
            Slog.w(TAG_WM, "liui_driver_layout_mode seed failed", e);
        }
    }

    @Override
    public int getLiUiDriverLayoutMode() {
        return mCurrentLiUiDriverLayoutMode;
    }

    @Override
    public void setLiUiDriverLayoutMode(int liuiDriverLayoutMode) {
        if (liuiDriverLayoutMode == mCurrentLiUiDriverLayoutMode) {
            Slog.i(TAG_WM, "Current layout mode not change! Do nothing!");
            return;
        }
        Slog.i(TAG_WM, "setLiUiDriverLayoutMode " + mCurrentLiUiDriverLayoutMode + " -> "
                + liuiDriverLayoutMode + " callingPid=" + Binder.getCallingPid());
        final long ident = Binder.clearCallingIdentity();
        try {
            Settings.System.putInt(mContext.getContentResolver(),
                    CARMEDIA_LIUI_DRIVER_LAYOUT_MODE, liuiDriverLayoutMode);
            synchronized (mGlobalLock) {
                mCurrentLiUiDriverLayoutMode = liuiDriverLayoutMode;
                final DisplayContent dc = getDefaultDisplayContentLocked();
                if (dc != null) {
""" + HOOK + """                    // Как updateScreenSizeConfigLocked машины: новая конфигурация экрана
                    // (ширина приложений из DisplayPolicy.getNonDecorDisplayWidth) и раскладка.
                    dc.setLayoutNeeded();
                    dc.sendNewConfiguration();
                }
                mWindowPlacerLocked.requestTraversal();
            }
        } finally {
            Binder.restoreCallingIdentity(ident);
        }
        // Как WindowManagerService$16 машины: слушателям раскладки, displayId 0.
        synchronized (mLiUiLayoutListeners) {
            final int n = mLiUiLayoutListeners.beginBroadcast();
            try {
                for (int i = 0; i < n; i++) {
                    try {
                        mLiUiLayoutListeners.getBroadcastItem(i).onLiUiDriverLayoutModeChange(
                                android.view.Display.DEFAULT_DISPLAY, liuiDriverLayoutMode);
                    } catch (RemoteException e) {
                        Slog.w(TAG_WM, "onLiUiDriverLayoutModeChange: " + e);
                    }
                }
            } finally {
                mLiUiLayoutListeners.finishBroadcast();
            }
        }
    }

    @Override
    public void addLiUiLayoutListener(android.view.ILiUiLayoutListener listener) {
        if (listener != null) {
            mLiUiLayoutListeners.register(listener);
        }
    }

    @Override
    public void removeLiUiLayoutListener(android.view.ILiUiLayoutListener listener) {
        if (listener != null) {
            mLiUiLayoutListeners.unregister(listener);
        }
    }

"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not WMS.is_file():
        fail("не найден " + str(WMS))
    src = WMS.read_text(encoding="utf-8")
    if MARK in src:
        print("WindowManagerService.java: правка уже стоит, пропускаю")
        return
    if "LiUiDriverLayoutMode" in src:
        fail("WindowManagerService.java: LiUi уже есть без метки круга 90, разберись руками")
    for name, old in (("mSettingsObserver (поле)", FIELD_ANCHOR),
                      ("new SettingsObserver() (конструктор)", CTOR_ANCHOR),
                      ("systemReady loadSettings", READY_ANCHOR),
                      ("hideTransientBarsByType", METHODS_ANCHOR)):
        if src.count(old) != 1:
            fail("WindowManagerService.java: не нашёл %s в ожидаемом виде (совпадений %d)"
                 % (name, src.count(old)))
    src = src.replace(FIELD_ANCHOR, FIELD_ANCHOR + FIELD_ADDED, 1)
    src = src.replace(CTOR_ANCHOR, CTOR_ANCHOR + CTOR_ADDED, 1)
    src = src.replace(READY_ANCHOR, READY_ANCHOR + READY_ADDED, 1)
    src = src.replace(METHODS_ANCHOR, METHODS_ANCHOR + METHODS_ADDED, 1)
    WMS.write_text(src, encoding="utf-8")
    print("WindowManagerService.java: режим раскладки, настройка и слушатели, как на машине")
    print()
    print("Собирать вместе с кругом 89. Проверка после сборки:")
    print("  adb -s emulator-5554 shell settings get system liui_driver_layout_mode      -> 1")
    print("  logcat -s WindowManager: 'liui_driver_layout_mode seeded: 1' (только в первую загрузку)")
    print("  settings put system liui_driver_layout_mode 0 НИЧЕГО не меняет на ходу (на машине тоже):")
    print("  режим меняется только через setLiUiDriverLayoutMode, то есть пункт Настроек")
    print("  'Central Control Screen Layout' (driving_screen_layout_status 1 -> режим 0, 0 -> режим 1)")
    print("  logcat -s WindowManager: 'setLiUiDriverLayoutMode 1 -> 0 callingPid=...'")


if __name__ == "__main__":
    main()
