#!/usr/bin/env python3
"""Добавки Lixiang к framework Android 11 (android-11.0.0_r48), которых ждут приложения головы.

Запускать в корне дерева AOSP: python3 patch-framework.py . Повторный запуск ничего не портит:
каждая вставка помечена комментарием «carmedia:» и пропускается, если уже есть.

Что добавляем (список получен сравнением framework.jar головы HU_SS2MAXF с ванильным и
ссылками приложений LiSideBarFront, LiSystemUI, Launcher8155F, NavigationBar, CarSystemUI,
SystemWidgets, см. playground/lixiang/missing.py):
  - поля и методы в существующих классах (TaskInfo, ActivityOptions, LayoutParams, View...),
    все со @hide, чтобы не трогать публичный API;
  - новые методы в скрытых AIDL (IActivityTaskManager, IWindowManager, IStatusBarService,
    IRecentsAnimationController, IWallpaperEngine) с пустыми реализациями в system_server;
  - IKeyguardStateCallback.onShowingStateChanged получает второй аргумент displayId;
  - типы окон Lixiang (2200..2214) и их слои в WindowManagerPolicy, как на машине;
  - пользователь COPILOT (21473);
  - launch cookie из Android 12 (ActivityOptions → ActivityRecord → TaskInfo), чтобы TaskView
    сайдбара находил свои задачи.
"""
import os, re, sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else '.'
MARK = 'carmedia:'
changed = []

def read(p):
    with open(os.path.join(ROOT, p), encoding='utf-8') as f: return f.read()

def write(p, s):
    with open(os.path.join(ROOT, p), 'w', encoding='utf-8') as f: f.write(s)
    changed.append(p)

def has(p, code):
    lines = [l.strip() for l in code.strip().splitlines() if l.strip()]
    tagged = [l for l in lines if MARK in l]
    tag = tagged[0] if tagged else lines[0]
    return tag in read(p)

def before_last_brace(p, code):
    """Вставка перед последней } файла (конец внешнего класса)."""
    if has(p, code): return
    s = read(p); i = s.rstrip().rfind('}')
    write(p, s[:i] + code.rstrip('\n') + '\n' + s[i:])

def after_line(p, anchor, code, start_anchor=None):
    """Вставка после первой строки, содержащей anchor (после start_anchor, если задан)."""
    if has(p, code): return
    s = read(p); pos = 0
    if start_anchor:
        pos = s.index(start_anchor)
    i = s.index(anchor, pos); j = s.index('\n', i) + 1
    write(p, s[:j] + code.rstrip('\n') + '\n' + s[j:])

def before_line(p, anchor, code, start_anchor=None, skip_annotations=False):
    if has(p, code): return
    s = read(p); pos = s.index(start_anchor) if start_anchor else 0
    i = s.index(anchor, pos); i = s.rfind('\n', 0, i) + 1
    if skip_annotations:
        while True:
            prev = s.rfind('\n', 0, i - 1) + 1
            line = s[prev:i].strip()
            if line.startswith('@') or line.startswith('//'): i = prev
            else: break
    write(p, s[:i] + code.rstrip('\n') + '\n' + s[i:])

def replace(p, old, new, count=1):
    s = read(p)
    if new in s and old not in s: return
    if old not in s: sys.exit('нет якоря в %s: %s' % (p, old))
    write(p, s.replace(old, new, count))

B = 'frameworks/base/'
C = B + 'core/java/'
S = B + 'services/core/java/com/android/server/'

# --- TaskInfo: поля Android 12/Lixiang и их parcel ---
before_last_brace(C + 'android/app/TaskInfo.java', '''
    // carmedia: поля из Android 12 и Lixiang, которых ждут приложения головы
    /** @hide */ public java.util.ArrayList<android.os.IBinder> launchCookies = new java.util.ArrayList<>();
    /** @hide */ public int parentTaskId = -1;
    /** @hide */ public int getWindowingMode() { return configuration.windowConfiguration.getWindowingMode(); }
    /** @hide */ public boolean hasParentTask() { return parentTaskId != -1; }
''')
after_line(C + 'android/app/TaskInfo.java', 'displayId = source.readInt();', '''        // carmedia: parcel добавок
        launchCookies.clear();
        source.readBinderList(launchCookies);
        parentTaskId = source.readInt();''')
after_line(C + 'android/app/TaskInfo.java', 'dest.writeInt(displayId);', '''        // carmedia: parcel добавок (порядок как в readFromParcel)
        dest.writeBinderList(launchCookies);
        dest.writeInt(parentTaskId);''')

# --- ActivityOptions: launch cookie и removeWithTaskOrganizer ---
before_last_brace(C + 'android/app/ActivityOptions.java', '''
    // carmedia: launch cookie из Android 12, нужен TaskView сайдбара
    private static final String KEY_LAUNCH_COOKIE = "android.activity.launchCookie";
    private static final String KEY_REMOVE_WITH_TASK_ORGANIZER = "android.activity.removeWithTaskOrganizer";
    private android.os.IBinder mLaunchCookie;
    private boolean mRemoveWithTaskOrganizer;
    /** @hide */ public void setLaunchCookie(android.os.IBinder cookie) { mLaunchCookie = cookie; }
    /** @hide */ public android.os.IBinder getLaunchCookie() { return mLaunchCookie; }
    /** @hide */ public void setRemoveWithTaskOrganizer(boolean remove) { mRemoveWithTaskOrganizer = remove; }
    /** @hide */ public boolean getRemoveWithTaskOrganizer() { return mRemoveWithTaskOrganizer; }
''')
after_line(C + 'android/app/ActivityOptions.java', 'mLaunchWindowingMode = opts.getInt(KEY_LAUNCH_WINDOWING_MODE, WINDOWING_MODE_UNDEFINED);', '''        // carmedia: launch cookie
        mLaunchCookie = opts.getBinder(KEY_LAUNCH_COOKIE);
        mRemoveWithTaskOrganizer = opts.getBoolean(KEY_REMOVE_WITH_TASK_ORGANIZER, false);''')
before_line(C + 'android/app/ActivityOptions.java', 'if (mLaunchWindowingMode != WINDOWING_MODE_UNDEFINED) {', '''        // carmedia: launch cookie
        if (mLaunchCookie != null) b.putBinder(KEY_LAUNCH_COOKIE, mLaunchCookie);
        if (mRemoveWithTaskOrganizer) b.putBoolean(KEY_REMOVE_WITH_TASK_ORGANIZER, true);''', start_anchor='public Bundle toBundle()')

# --- ActivityRecord / ActivityStarter / Task: cookie доезжает до TaskInfo ---
after_line(S + 'wm/ActivityRecord.java', 'private boolean mTaskOverlay = false;', '''    android.os.IBinder mLaunchCookie; // carmedia: launch cookie из ActivityOptions''')
after_line(S + 'wm/ActivityStarter.java', 'mLastStartActivityRecord = r;', '''        r.mLaunchCookie = checkedOptions != null ? checkedOptions.getLaunchCookie() : null; // carmedia: launch cookie''',
           start_anchor='final ActivityRecord r = new ActivityRecord(mService, callerApp, callingPid, callingUid,')
after_line(S + 'wm/Task.java', 'info.displayId = getDisplayId();', '''        // carmedia: launch cookie, родительская задача и ориентация для TaskView сайдбара
        info.launchCookies.clear();
        forAllActivities((ActivityRecord r) -> { if (r.mLaunchCookie != null) info.launchCookies.add(r.mLaunchCookie); });
        info.parentTaskId = (getParent() != null && getParent().asTask() != null) ? getParent().asTask().mTaskId : -1;''', start_anchor='void fillTaskInfo(TaskInfo info, boolean stripExtras)')

# --- TaskOrganizer: конструктор и registerOrganizer() из Android 12 ---
before_last_brace(C + 'android/window/TaskOrganizer.java', '''
    // carmedia: сигнатуры Android 12, которыми пользуется сайдбар головы
    private java.util.concurrent.Executor mCarmediaExecutor;
    public TaskOrganizer() {} // как неявный конструктор из test API
    /** @hide */ public TaskOrganizer(ITaskOrganizerController controller, java.util.concurrent.Executor executor) {
        this();
        mCarmediaExecutor = executor;
    }
    /** @hide */
    @RequiresPermission(android.Manifest.permission.MANAGE_ACTIVITY_STACKS)
    public java.util.List registerOrganizer() {
        registerOrganizer(android.app.WindowConfiguration.WINDOWING_MODE_MULTI_WINDOW);
        return new java.util.ArrayList();
    }
''')
before_last_brace(C + 'android/window/WindowContainerTransaction.java', '''
    /** @hide */ public boolean isEmpty() { return mChanges.isEmpty() && mHierarchyOps.isEmpty(); } // carmedia:
''')

# --- UserHandle.COPILOT ---
before_last_brace(C + 'android/os/UserHandle.java', '''
    // carmedia: второй пилот головы Lixiang
    /** @hide */ public static final int USER_COPILOT = 21473;
    /** @hide */ public static final UserHandle COPILOT = new UserHandle(USER_COPILOT);
''')

# --- WindowManager: методы LiUi и поля LayoutParams ---
after_line(C + 'android/view/WindowManager.java', 'public interface WindowManager extends ViewManager {', '''
    // carmedia: раскладка LiUi головы Lixiang. На машине этим управляет WindowManagerService, здесь
    // состояние на процесс: режим 1 = с боковой панелью (0 = полный экран, панель скрыта), слушатели
    // получают текущие значения сразу после регистрации, иначе сайдбар и бары SystemUI не показываются.
    /** @hide */
    interface LiUiLayoutListener {
        // default, как на машине: слушатели реализуют не все методы
        default void onAiAreaLocationChanged(int displayId, int location) {}
        default void onAiAreaStateChanged(int displayId, boolean hidden, boolean animate) {}
        default void onFullscreenStateChanged(int displayId, boolean fullscreen) {}
        default void onLiUiDriverLayoutModeChange(int displayId, int mode) {}
        default void onLiUiNavUiChanged(int displayId, boolean shown, LayoutParams params) {}
    }
    /** @hide */
    final class LiUiState {
        static volatile int sMode = 1;
        static final java.util.ArrayList<LiUiLayoutListener> sListeners = new java.util.ArrayList<>();
        private LiUiState() {}
    }
    /** @hide */ default void addLiUiLayoutListener(final int displayId, final LiUiLayoutListener listener) {
        if (listener == null) return;
        synchronized (LiUiState.sListeners) { LiUiState.sListeners.add(listener); }
        final int mode = LiUiState.sMode;
        new android.os.Handler(android.os.Looper.getMainLooper()).post(() -> {
            try {
                listener.onLiUiDriverLayoutModeChange(displayId, mode);
                listener.onFullscreenStateChanged(displayId, false);
                listener.onAiAreaStateChanged(displayId, true, false);
            } catch (RuntimeException e) {
                android.util.Log.w("LiUi", "listener failed", e);
            }
        });
    }
    /** @hide */ default void removeLiUiLayoutListener(int displayId, LiUiLayoutListener listener) {
        synchronized (LiUiState.sListeners) { LiUiState.sListeners.remove(listener); }
    }
    /** @hide */ default int getAiAreaLocation(int displayId) { return 0; }
    /** @hide */ default int getLiUiDriverLayoutMode() { return LiUiState.sMode; }
    /** @hide */ default void setLiUiDriverLayoutMode(final int mode) {
        LiUiState.sMode = mode;
        final java.util.ArrayList<LiUiLayoutListener> copy;
        synchronized (LiUiState.sListeners) { copy = new java.util.ArrayList<>(LiUiState.sListeners); }
        new android.os.Handler(android.os.Looper.getMainLooper()).post(() -> {
            for (LiUiLayoutListener l : copy) {
                try { l.onLiUiDriverLayoutModeChange(0, mode); } catch (RuntimeException e) { }
            }
        });
    }
    /** @hide */ default LayoutParams getNavParamsSetByApp(int displayId) { return null; }
    /** @hide */ default boolean getRequestedVisibility(int displayId, int type) { return true; }
    /** @hide */ default boolean isAiAreaHidden(int displayId) { return true; }
    /** @hide */ default boolean isAiAreaVisible(int displayId) { return false; }  // carmedia (круг 53): без него ChjEid падает в цикле
    /** @hide */ default boolean isWindowInsetsVisible(int displayId, int type) { return true; }
''')
after_line(C + 'android/view/WindowManager.java', '        public int privateFlags;', '''
        // carmedia: поля LayoutParams головы Lixiang
        /** @hide */ public boolean coverAiArea;
        /** @hide */ public int liuiFlags;
        /** @hide */ public float navigationBarAlpha = 1f;
        /** @hide */ public int navigationBarColor;
        /** @hide */ public static final int LIUI_FLAG_DO_NOT_CONTROL_INSETS = 0x1;
        /** @hide */ public static final int LIUI_FLAG_DO_NOT_SHOW_STATUSBAR_MASK = 0x2;
        /** @hide */ public static final int LIUI_FLAG_DO_NOT_SHOW_NAVIGATIONBAR_MASK = 0x4;
        /** @hide */ public static final int LIUI_FLAG_CHANGE_NAVIGATIONBAR_UI_STATE = 0x8;
        /** @hide */ public static final int TYPE_SVM = FIRST_SYSTEM_WINDOW + 201;
        /** @hide */ public static final int TYPE_HVAC = FIRST_SYSTEM_WINDOW + 202;
        /** @hide */ public static final int TYPE_LAUNCHPAD = FIRST_SYSTEM_WINDOW + 203;
        /** @hide */ public static final int TYPE_VOICE_ASSISTANT = FIRST_SYSTEM_WINDOW + 205;
        /** @hide */ public static final int TYPE_HEADS_UP = FIRST_SYSTEM_WINDOW + 206;
        /** @hide */ public static final int TYPE_CONTROL_CENTER = FIRST_SYSTEM_WINDOW + 208;
        /** @hide */ public static final int TYPE_SCREEN_ROUNDED_CORNERS = FIRST_SYSTEM_WINDOW + 209;
        /** @hide */ public static final int TYPE_QUICK_BAR = FIRST_SYSTEM_WINDOW + 210;
        /** @hide */ public static final int TYPE_VOICE_ASSIATANT_RESULT = FIRST_SYSTEM_WINDOW + 211;
''')
after_line(C + 'android/view/WindowManager.java', 'out.writeInt(privateFlags);', '''            // carmedia: parcel полей Lixiang
            out.writeBoolean(coverAiArea);
            out.writeInt(liuiFlags);
            out.writeFloat(navigationBarAlpha);
            out.writeInt(navigationBarColor);''')
after_line(C + 'android/view/WindowManager.java', 'privateFlags = in.readInt();', '''            // carmedia: parcel полей Lixiang, чтение (маркер отличается от записи, иначе вставка пропускается)
            coverAiArea = in.readBoolean();
            liuiFlags = in.readInt();
            navigationBarAlpha = in.readFloat();
            navigationBarColor = in.readInt();''')
after_line(C + 'android/view/WindowManager.java', 'int changes = 0;', '''            // carmedia: поля Lixiang
            if (coverAiArea != o.coverAiArea) { coverAiArea = o.coverAiArea; changes |= FLAGS_CHANGED; }
            if (liuiFlags != o.liuiFlags) { liuiFlags = o.liuiFlags; changes |= FLAGS_CHANGED; }
            if (navigationBarAlpha != o.navigationBarAlpha) { navigationBarAlpha = o.navigationBarAlpha; changes |= FLAGS_CHANGED; }
            if (navigationBarColor != o.navigationBarColor) { navigationBarColor = o.navigationBarColor; changes |= FLAGS_CHANGED; }''',
           start_anchor='public final int copyFrom(LayoutParams o) {')

# --- Notification, Ranking ---
after_line(C + 'android/app/Notification.java', '    public static class Builder {', '''        // carmedia: настройки heads-up головы Lixiang, в эмуляторе без эффекта
        /** @hide */ public Builder setForceShowDetail(boolean force) { return this; }
        /** @hide */ public Builder setHeadsUpDuration(int durationMs) { return this; }
        /** @hide */ public Builder setHeadsUpOnly(boolean only) { return this; }
        /** @hide */ public Builder setShowHeadsUpInAllGear(boolean show) { return this; }
''')
after_line(C + 'android/app/Notification.java', '    public static class BigPictureStyle extends Style {', '''        // carmedia: добавки Lixiang
        /** @hide */ public BigPictureStyle setBigPictureResId(int resId) { return this; }
        /** @hide */ public BigPictureStyle setShowTitle(boolean show) { return this; }
''')

# --- SurfaceControl, SurfaceView, View, ViewRootImpl, ImageView ---
after_line(C + 'android/view/SurfaceControl.java', '    public static class Transaction implements Closeable, Parcelable {', '''        /** @hide */ public Transaction setBackgroundBlurRect(SurfaceControl sc, int left, int top, int right, int bottom) { return this; } // carmedia:
''')
before_last_brace(C + 'android/view/SurfaceControl.java', '''
    // carmedia: добавки Lixiang
    /** @hide */ public String getName() { return mName; }
    /** @hide */ public static Bitmap screenshotWithDisplay(Rect sourceCrop, int width, int height,
            boolean useIdentityTransform, int rotation, int displayId) {
        return screenshot(sourceCrop, width, height, useIdentityTransform, rotation);
    }
''')
before_last_brace(C + 'android/view/SurfaceView.java', '''
    // carmedia: тени SurfaceView головы Lixiang, в эмуляторе без эффекта
    /** @hide */ public void setShadowRadius(float radius) {}
    /** @hide */ public void setShadowSettings(int color, int flags, float radius, float dx, float dy, float alpha) {}
''')
before_last_brace(C + 'android/view/View.java', '''
    // carmedia: анимации нажатия и маски головы Lixiang, в эмуляторе без эффекта
    /** @hide */ public boolean isClickAnimEnabled(int type) { return false; }
    /** @hide */ public void setClickAnimEnabled(int type, boolean enabled) {}
    /** @hide */ public void setClickAnimScale(float scale) {}
    /** @hide */ public void setLimitAccessibility(boolean limit) {}
    /** @hide */ public void setMaskCircle(float radius) {}
    /** @hide */ public void setMaskRoundRect(float rx, float ry) {}
    /** @hide */ public void setMaskRoundRect(android.graphics.RectF rect, float rx, float ry) {}
    /** @hide */ public void setMaskRoundRect(android.graphics.RectF rect, float[] radii) {}
    /** @hide */ public void setMaskRoundRect(float[] radii) {}
''')
before_last_brace(C + 'android/view/ViewRootImpl.java', '''
    /** @hide */ public void dispatchBlurRegions(float[][] regions, long frameNumber) {} // carmedia:
''')
before_last_brace(C + 'android/widget/ImageView.java', '''
    // carmedia: эффекты ImageView головы Lixiang, в эмуляторе без эффекта
    /** @hide */ public void setDefaultHoverAnimEnabled(boolean enabled) {}
    /** @hide */ public void setHaloRoundRect(float a, float b, float c, float d, float e, float f) {}
    /** @hide */ public void setHoverAnimScale(float scale) {}
    /** @hide */ public void setShadowEnabled(boolean enabled) {}
''')

# --- прочие менеджеры ---
before_last_brace(C + 'android/app/Dialog.java', '''
    /** @hide */ public void setDynamicAnimatorEnabled(boolean enabled) {} // carmedia:
''')
before_last_brace(C + 'android/content/pm/PackageManager.java', '''
    /** @hide */ public boolean getPackageForbiddenTemporarilySetting(int userId, String packageName) { return false; } // carmedia:
''')
before_last_brace(C + 'android/hardware/display/DisplayManager.java', '''
    /** @hide */ public void setTemporaryBrightnessForDisplay(float brightness, int displayId) { setTemporaryBrightness(brightness); } // carmedia:
''')
before_last_brace(B + 'media/java/android/media/AudioManager.java', '''
    // carmedia: громкость A2DP головы Lixiang сводится к обычной
    /** @hide */ public int getStreamVolumeFromA2dp(int streamType, int device) { return getStreamVolume(streamType); }
    /** @hide */ public void setStreamVolumeToA2dp(int streamType, int index, int flags, int device) { setStreamVolume(streamType, index, flags); }
''')
before_last_brace(C + 'android/net/EthernetManager.java', '''
    // carmedia: правила P2P головы Lixiang, в эмуляторе нет
    /** @hide */ public boolean setF8155P2pRule(boolean enable, String a, String b) { return false; }
    /** @hide */ public boolean setR8155P2pRule(boolean enable, String a) { return false; }
''')
before_last_brace(C + 'android/os/Debug.java', '''
    /** @hide */ public static void fastdumpHprofData(String fileName) throws IOException { dumpHprofData(fileName); } // carmedia:
''')
before_last_brace(C + 'com/android/server/SystemConfig.java', '''
    /** @hide */ public android.util.ArraySet<String> getPermissionBlacklistedPrivApps() { return new android.util.ArraySet<>(); } // carmedia:
''')
before_last_brace(C + 'android/view/RemoteAnimationTarget.java', '''
    // carmedia: поля Android 12/Lixiang
    /** @hide */ public Rect taskContentInsets = new Rect();
    /** @hide */ public android.app.ActivityManager.RunningTaskInfo taskInfo;
''')
before_last_brace(C + 'com/android/internal/statusbar/RegisterStatusBarResult.java', '''
    // carmedia: реестр иконок статус-бара головы Lixiang, в эмуляторе пустой
    public final ArrayMap<String, Object> mStatusIcons = new ArrayMap<>();
    public final ArrayMap<String, Object> mStatusIconIntents = new ArrayMap<>();
''')

# --- AIDL и реализации ---
before_last_brace(C + 'android/app/IActivityTaskManager.aidl', '''
    // carmedia: recents на конкретном дисплее, у нас просто recents
    void startRecentsActivityForDisplay(in Intent intent, in IAssistDataReceiver assistDataReceiver,
            in IRecentsAnimationRunner recentsAnimationRunner, int displayId);
''')
before_last_brace(S + 'wm/ActivityTaskManagerService.java', '''
    // carmedia: recents на конкретном дисплее сводится к обычному
    @Override
    public void startRecentsActivityForDisplay(Intent intent, IAssistDataReceiver assistDataReceiver,
            IRecentsAnimationRunner recentsAnimationRunner, int displayId) {
        startRecentsActivity(intent, assistDataReceiver, recentsAnimationRunner);
    }
''')
before_last_brace(C + 'android/view/IRecentsAnimationController.aidl', '''
    void detachQuickBarFromApp(); // carmedia: добавка Lixiang
''')
before_line(S + 'wm/RecentsAnimationController.java', 'public void hideCurrentInputMethod() {', '''        @Override
        public void detachQuickBarFromApp() {} // carmedia: добавка Lixiang, без эффекта
''', start_anchor='new IRecentsAnimationController.Stub() {', skip_annotations=True)
before_last_brace(C + 'android/view/IWindowManager.aidl', '''
    void hideTransientBarsByType(int displayId, in int[] types); // carmedia: добавка Lixiang
''')
before_line(S + 'wm/WindowManagerService.java', 'public void setNavBarVirtualKeyHapticFeedbackEnabled(boolean enabled) {', '''    @Override
    public void hideTransientBarsByType(int displayId, int[] types) {} // carmedia: добавка Lixiang, без эффекта
''', skip_annotations=True)
replace(C + 'com/android/internal/policy/IKeyguardStateCallback.aidl',
        'void onShowingStateChanged(boolean showing);',
        'void onShowingStateChanged(boolean showing, int displayId); // carmedia: displayId как у Lixiang')
replace(S + 'policy/keyguard/KeyguardStateMonitor.java',
        'public void onShowingStateChanged(boolean showing) {',
        'public void onShowingStateChanged(boolean showing, int displayId) { // carmedia: displayId как у Lixiang')
replace(B + 'packages/SystemUI/src/com/android/systemui/keyguard/KeyguardViewMediator.java',
        'callback.onShowingStateChanged(showing);', 'callback.onShowingStateChanged(showing, 0); // carmedia:')
replace(B + 'packages/SystemUI/src/com/android/systemui/keyguard/KeyguardViewMediator.java',
        'callback.onShowingStateChanged(mShowing);', 'callback.onShowingStateChanged(mShowing, 0); // carmedia:')
before_last_brace(C + 'com/android/internal/statusbar/IStatusBarService.aidl', '''
    // carmedia: добавки Lixiang
    RegisterStatusBarResult getRegisterStatusBarResult();
    void registerSecondaryStatusBar(IStatusBar bar);
''')
before_last_brace(S + 'statusbar/StatusBarManagerService.java', '''
    // carmedia: добавки Lixiang: второй статус-бар не ведём, результат регистрации отдаём заново
    @Override
    public RegisterStatusBarResult getRegisterStatusBarResult() {
        final IStatusBar bar = mBar;
        return bar == null ? null : registerStatusBar(bar);
    }
    @Override
    public void registerSecondaryStatusBar(IStatusBar bar) {}
''')

# --- типы окон Lixiang и их слои ---
P = S + 'policy/WindowManagerPolicy.java'
after_line(P, 'default int getWindowLayerFromTypeLw(int type, boolean canAddInternalSystemWindow) {', '''        final int lixiangLayer = getLixiangWindowLayerFromTypeLw(type); // carmedia:
        if (lixiangLayer > 0) return lixiangLayer;''')
replace(P, '''    default int getMaxWindowLayer() {
        return 35;''', '''    default int getMaxWindowLayer() {
        return 36; // carmedia: TYPE_SCREEN_ROUNDED_CORNERS головы Lixiang лежит на 36''')
before_last_brace(P, '''
    /**
     * carmedia: слои окон головы Lixiang (таблица getOverlayWindowLayerFromTypeLw из services.jar
     * HU_SS2MAXF): свои типы 2200..2214 и переставленные стандартные. 0 значит «по обычной таблице».
     */
    default int getLixiangWindowLayerFromTypeLw(int type) {
        switch (type) {
            case 2000: return 19;   // STATUS_BAR
            case 2002: return 24;   // PHONE
            case 2005: return 25;   // TOAST
            case 2009: return 23;   // KEYGUARD_DIALOG
            case 2019: return 18;   // NAVIGATION_BAR
            case 2020: return 26;   // VOLUME_OVERLAY
            case 2200: return 2;
            case 2201: return 4;    // TYPE_SVM
            case 2202: return 14;   // TYPE_HVAC
            case 2203: return 17;   // TYPE_LAUNCHPAD
            case 2204: return 28;
            case 2205: return 21;   // TYPE_VOICE_ASSISTANT
            case 2206: return 13;   // TYPE_HEADS_UP
            case 2207: return 29;
            case 2208: return 22;   // TYPE_CONTROL_CENTER
            case 2209: return 36;   // TYPE_SCREEN_ROUNDED_CORNERS
            case 2210: return 3;    // TYPE_QUICK_BAR
            case 2211: return 20;   // TYPE_VOICE_ASSIATANT_RESULT
            case 2212: return 14;
            case 2213: return 3;
            case 2214: return 14;
            default: return 0;
        }
    }
''')

# --- SystemServiceRegistry: службы головы Lixiang ---
SSR = C + 'android/app/SystemServiceRegistry.java'
before_line(SSR, '    private static <T> void registerService(@NonNull String serviceName,', '''    // carmedia: регистрация службы Lixiang по имени класса. Классы лежат в lixiang-compat (boot classpath),
    // самих служб нет, менеджер создаётся конструктором без аргументов как заглушка. Если класса нет,
    // getSystemService вернёт null, как на голом Android.
    @SuppressWarnings({"unchecked", "rawtypes"})
    private static void registerLixiangService(final String name, final String className) {
        try {
            final Class cls = Class.forName(className);
            registerService(name, cls, new CachedServiceFetcher() {
                @Override
                public Object createService(ContextImpl ctx) throws ServiceNotFoundException {
                    try {
                        return cls.getDeclaredConstructor().newInstance();
                    } catch (ReflectiveOperationException e) {
                        throw new ServiceNotFoundException(name);
                    }
                }
            });
        } catch (Throwable t) {
            // класса нет в этом процессе
        }
    }

''')
before_line(SSR, '        registerService(Context.ACCESSIBILITY_SERVICE, AccessibilityManager.class,', '''        // carmedia: службы головы Lixiang (имена как в SystemServiceRegistry прошивки HU_SS2MAXF)
        registerLixiangService("theme", "com.lixiang.theme.ThemeManager");
        registerLixiangService("dynamic_config", "com.lixiang.config.DynamicConfigManager");
        registerLixiangService("car_light", "com.lixiang.car.light.CarLightManager");
        registerLixiangService("car_key", "com.lixiang.car.input.CarKeyManager");
        registerLixiangService("ext_devices", "com.lixiang.os.ExtDevicesManager");
        registerLixiangService("remote", "com.lixiang.remote.RemoteManager");
        registerLixiangService("tee_proxy", "com.lixiang.security.TeeProxyManager");
''')

# --- boot jars: пакеты Lixiang в lixiang-compat разрешены в boot classpath ---
AL = 'build/make/core/tasks/check_boot_jars/package_allowed_list.txt'
_al = read(AL)
for _pkg in [
    'com\\.android\\..*',
    'com\\.carmedia\\..*',
    'com\\.lixiang\\..*',
    'com\\.rti\\..*',
    'core\\.java\\..*',
]:
    if _pkg not in _al:
        _al = _al.rstrip('\n') + '\n' + _pkg + '\n'
write(AL, _al)

# --- TaskOrganizer.getExecutor (отдельная вставка: у блока выше свой маркер) ---
before_line(C + 'android/window/TaskOrganizer.java', '    /** @hide */ public TaskOrganizer(ITaskOrganizerController controller', '''    /** @hide */ public java.util.concurrent.Executor getExecutor() { // carmedia: getExecutor из Android 12, TaskView сайдбара
        return mCarmediaExecutor != null ? mCarmediaExecutor : (r -> r.run());
    }
''')

# --- car-lib: CarPropertyManager.registerCallback(AbsCarPropertyEventListener, ...) головы Lixiang ---
CPM = 'packages/services/Car/car-lib/src/android/car/hardware/property/CarPropertyManager.java'
before_line(CPM, '    public boolean registerCallback(@NonNull CarPropertyEventCallback callback,', '''    // carmedia: слушатель с флагами из car-lib головы Lixiang (CarControlService, ChjCarSettings)
    /** @hide */
    public abstract static class AbsCarPropertyEventListener implements CarPropertyEventCallback {
        private final int mFlags;
        public AbsCarPropertyEventListener(int flags) { mFlags = flags; }
        public int getFlags() { return mFlags; }
        public abstract void onPropertyEvent(CarPropertyValue value);
        @Override public void onChangeEvent(CarPropertyValue value) { onPropertyEvent(value); }
        @Override public void onErrorEvent(int propId, int zone) { }
    }
    /** @hide */
    public boolean registerCallback(@NonNull AbsCarPropertyEventListener listener, int propertyId, float rate) {
        return registerCallback((CarPropertyEventCallback) listener, propertyId, rate);
    }
    /** @hide */
    public void registerCallbackBatch(@NonNull AbsCarPropertyEventListener listener, ArraySet<Integer> propertyIds, float rate) {
        if (propertyIds == null) return;
        for (int i = 0; i < propertyIds.size(); i++) {
            registerCallback((CarPropertyEventCallback) listener, propertyIds.valueAt(i), rate);
        }
    }

''')

# --- BackgroundBlurDrawable из Android 12 (mindui-effect-lib, навигация) ---
BBD = C + 'com/android/internal/graphics/drawable/BackgroundBlurDrawable.java'
if not os.path.exists(os.path.join(ROOT, BBD)):
    os.makedirs(os.path.dirname(os.path.join(ROOT, BBD)), exist_ok=True)
    write(BBD, '''package com.android.internal.graphics.drawable;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.view.ViewRootImpl;

/**
 * carmedia: заглушка BackgroundBlurDrawable из Android 12 для библиотек головы Lixiang (mindui-effect-lib,
 * Materials). Размытия фона в Android 11 нет, рисуем полупрозрачный цвет с теми же скруглениями.
 * @hide
 */
public final class BackgroundBlurDrawable extends Drawable {
    /** @hide */
    public interface BlurUpdateListener {
        void onBlurUpdate(BackgroundBlurDrawable drawable);
    }
    /** @hide */
    public static final class Aggregator {
        public Aggregator(ViewRootImpl viewRoot) {}
        public BackgroundBlurDrawable createBackgroundBlurDrawable(android.content.Context context) {
            return new BackgroundBlurDrawable();
        }
        public boolean hasRegions() { return false; }
        public boolean hasUpdates() { return false; }
    }
    private final Paint mPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float[] mRadii = new float[8];
    private final RectF mRectF = new RectF();
    private int mBlurRadius;
    private BlurUpdateListener mListener;

    public BackgroundBlurDrawable() {
        mPaint.setColor(0x00000000);
    }
    public void setBlurRadius(int radius) { mBlurRadius = radius; invalidateSelf(); }
    public void setCornerRadius(float radius) { setCornerRadius(radius, radius, radius, radius); }
    public void setCornerRadius(float tl, float tr, float bl, float br) {
        mRadii[0] = mRadii[1] = tl; mRadii[2] = mRadii[3] = tr; mRadii[4] = mRadii[5] = br; mRadii[6] = mRadii[7] = bl;
        invalidateSelf();
    }
    public void setColor(int color) { mPaint.setColor(color); invalidateSelf(); }
    public void setBlurUpdateListener(BlurUpdateListener listener) { mListener = listener; }
    public void setUseCustomBlurDispatcher(boolean use) {}
    @Override public void draw(Canvas canvas) {
        if (mPaint.getColor() == 0) return;
        mRectF.set(getBounds());
        android.graphics.Path path = new android.graphics.Path();
        path.addRoundRect(mRectF, mRadii, android.graphics.Path.Direction.CW);
        canvas.drawPath(path, mPaint);
    }
    @Override public void setAlpha(int alpha) { mPaint.setAlpha(alpha); invalidateSelf(); }
    @Override public void setColorFilter(ColorFilter colorFilter) { mPaint.setColorFilter(colorFilter); }
    @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    @Override public String toString() { return "BackgroundBlurDrawable{blurRadius=" + mBlurRadius + "}"; }
}
''')
before_last_brace(C + 'android/view/ViewRootImpl.java', '''
    // carmedia: размытие фона из Android 12, которое ждут библиотеки головы Lixiang
    /** @hide */ public com.android.internal.graphics.drawable.BackgroundBlurDrawable createBackgroundBlurDrawable() {
        return new com.android.internal.graphics.drawable.BackgroundBlurDrawable();
    }
    /** @hide */ public void dispatchBlendedBlurRegions(float[][] regions, int[][] a, int[][] b, long frameNumber) {}
''')

# --- RemoteViews.setColor из Android 12 (виджеты VehicleCentreService) ---
RV = C + 'android/widget/RemoteViews.java'
after_line(RV, '    private static final int SET_INT_TAG_TAG = 22;', """    private static final int CARMEDIA_RESOURCE_COLOR_TAG = 60; // carmedia: setColor(viewId, method, colorRes)""")
after_line(RV, '                return new SetDrawableTint(parcel);', """            case CARMEDIA_RESOURCE_COLOR_TAG: // carmedia
                return new ResourceColorReflectionAction(parcel);""")
before_last_brace(RV, """
    // carmedia: RemoteViews.setColor из Android 12, цвет берётся из ресурсов приложения виджета при применении
    private final class ResourceColorReflectionAction extends Action {
        final String mMethodName;
        final int mColorResource;
        ResourceColorReflectionAction(int viewId, String methodName, int colorResource) {
            this.viewId = viewId; mMethodName = methodName; mColorResource = colorResource;
        }
        ResourceColorReflectionAction(Parcel in) {
            viewId = in.readInt(); mMethodName = in.readString(); mColorResource = in.readInt();
        }
        @Override public void writeToParcel(Parcel dest, int flags) {
            dest.writeInt(viewId); dest.writeString(mMethodName); dest.writeInt(mColorResource);
        }
        @Override public int getActionTag() { return CARMEDIA_RESOURCE_COLOR_TAG; }
        @Override public String getActionName() { return "ResourceColorReflectionAction"; }
        @Override public void apply(View root, ViewGroup rootParent, OnClickHandler handler) {
            final View view = root.findViewById(viewId);
            if (view == null) return;
            try {
                final int color = view.getContext().getResources().getColor(mColorResource, view.getContext().getTheme());
                final Method m = view.getClass().getMethod(mMethodName, int.class);
                m.invoke(view, color);
            } catch (Throwable t) {
                Log.w(LOG_TAG, "carmedia setColor failed: " + mMethodName, t);
            }
        }
    }
    /** @hide */
    public void setColor(int viewId, String methodName, int colorResource) {
        addAction(new ResourceColorReflectionAction(viewId, methodName, colorResource));
    }
""")

print('изменено файлов: %d' % len(set(changed)))
for p in sorted(set(changed)): print('  ' + p)
