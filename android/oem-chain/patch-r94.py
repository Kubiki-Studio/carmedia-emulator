#!/usr/bin/env python3
# Круг 94. Флаг LAYOUT_HIDE_QUICK_BAR (0x200000) у панелей Lixiang и подложка под нижней панелью.
#
# Симптомы на экране 0 (2880x1620) в режиме раскладки 1:
#   1. Панель климата VehicleAcPanel_d0_d0 (com.lixiang.car.navi, тип 2202 TYPE_HVAC) рисует содержимое
#      правее x=974, левый край обрезан. На машине климат во весь экран вместе с карточкой.
#   3. Полоса вокруг скруглённого нижнего бара (y 1440..1620) темнее фона экрана. На машине её нет.
#   (Симптом 2, иконки панели приложений RustAllAppTag под нижним баром, этим кругом НЕ чинится,
#   см. раздел «Симптом 2» ниже.)
#
# ---------------------------------------------------------------------------------------------------
# Как на машине (дамп HU_SS2MAXF-full-20260906-011824; apktool её framework.jar и services.jar,
# jadx DisplayPolicy; apktool NavigationBar.apk и Launcher8155F.apk).
#
# Кто ставит флаги окнам:
#   - com.lixiang.car.navi, com.lixiang.fw.wrapper.SystemWindowManager.addVehicleAcPanel (и
#     addSeatMassageView): type 0x89a (2202), liuiFlags = 1 (FORCE_DO_NOT_CONTROL_INSETS),
#     coverAiArea = true, softInputMode = 0x10, systemUiVisibility |= 0x80. Бит 0x200000 приложение
#     НЕ ставит.
#   - com.android.launcher3, com.lixiang.applist.manager.SystemWindowManager.addNavigationBarPanel(II)
#     (зовёт RustAllAppPanel): type 0x89b (2203), getLayoutParams пишет liuiFlags, systemUiVisibility
#     |= 0x80. Бит 0x200000 тоже не ставит.
#   Поля liuiFlags и coverAiArea у нас есть (patch-framework.py), в Parcel и copyFrom они идут. Их не
#   было видно только потому, что наш LayoutParams.toString их не печатает.
#
# Кто добавляет 0x200000: framework.jar машины, android/view/ViewRootImpl.adjustLayoutParamsForCompatibility
#   (smali, .line 2237..2239):
#       if ((sysUiVis & 0x80) != 0) {
#           types &= ~Type.systemBars();
#           inOutParams.systemUiVisibility |= 0x200000;
#       }
#   Круг 83 перенёс только первую строку, бит сознательно не ставил. Отсюда у нас "sysui=" пустой
#   (0x80 в AOSP имени не имеет), а на машине "sysui=LAYOUT_HIDE_QUICK_BAR STATUS_BAR_DISABLE_HOME".
#   В View машины SYSTEM_UI_FLAG_LAYOUT_HIDE_QUICK_BAR = 0x200000, тот же бит, что STATUS_BAR_DISABLE_HOME,
#   в flagMapping mSystemUiVisibility оба имени, поэтому в дампе их два. У MainLauncher (сайдбар) бит
#   у нас уже стоит (vsysui ... STATUS_BAR_DISABLE_HOME), не хватает только второго имени в отладке.
#
# Порядок правил в adjustLayoutParamsForCompatibility машины (.line 2214..2239): statusBars, systemBars,
#   затем quickBars (0x200000 или FLAG_TRANSLUCENT_NAVIGATION), затем блок TOAST/IME, затем 0x80.
#   Круг 88 поставил правило quickBars после блока IME. Переносим его на место машины.
#
# Что делает бит дальше: framework.jar машины, android/view/InsetsState.calculateInsets (.line 247..248):
#       if ((legacySystemUiFlags & 0x200000) != 0) compatInsetsTypes &= ~Type.quickBars();
#   То есть у окна с этим битом WindowInsets.getSystemWindowInsets() не содержит панель карточки.
#   Сейчас у нас systemBars() включает QUICK_BARS (круг 88), и панель климата получает в системных
#   вставках left=974, отсюда сдвиг содержимого (симптом 1).
#
# Подложка под нижней панелью (симптом 3): framework.jar машины,
#   com/android/internal/policy/DecorView.updateColorViewInt (.line 1714..1728 и 1802..1806). В самом
#   конце вид цветной подложки ставится VISIBLE только если mCanDrawMask и условие Lixiang, иначе
#   INVISIBLE, какой бы ни был цвет. Для навигационной панели (insetsType == ITYPE_NAVIGATION_BAR):
#       (liuiFlags & 0x4) == 0 && (sysUi & HIDE_NAVIGATION) == 0
#       && (sysUi & LAYOUT_HIDE_NAVIGATION) != 0 && (sysUi & 0x40) == 0
#   mCanDrawMask (конструктор DecorView, .line 329..331): экран не 2 && окно активности
#   (PhoneWindow.mIsActivityPhoneWindow) && isEnableDrawMask(пакет); isEnableDrawMask = пакета нет в
#   массиве config_NotDrawMaskPackage (framework-res машины, id 0x0107000b: com.lixiang.sidebar,
#   com.chehejia.car.carsettings, com.chehejia.car.btphone, com.lixiang.car.commonplayer,
#   com.lixiang.car.tuning, com.lixiang.car.testdrive, com.liauto.onemap); если массива нет, true.
#   Сайдбар (MainLauncher, com.lixiang.sidebar) в этом списке, поэтому на машине под нижней панелью
#   домашнего экрана подложка DecorView не рисуется никогда. У нас DecorView из AOSP: подложка видна
#   при FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS и непрозрачном navigationBarColor темы. Окно нижней панели
#   (CarNavigationBarBottom, 2880x1620 с круга 87b) прозрачное вокруг скругления, и в эти углы видна
#   подложка окна под ним. Массив config_NotDrawMaskPackage у нас уже есть в
#   core/res/res/values/carmedia_lixiang.xml, не хватало java-symbol.
#   navigationBarColor/navigationBarAlpha в LayoutParams (у всех окон машины 0 и 1.0) тут ни при чём:
#   их читает только WindowManagerService.setNavigationBarChanged -> ILiUiLayoutListener.onLiUiNavUiChanged
#   -> NavigationBar NavigationAutoHideController.updateNaviUiByParams -> NavigationBarBgView.setImmersive.
#   Без окон с liuiFlags CHANGE_NAVIGATIONBAR_UI_STATE (0x8) машина отдаёт new LayoutParams(), ровно
#   как наша заглушка getNavParamsSetByApp.
#
# ---------------------------------------------------------------------------------------------------
# Что переносим:
#   ViewRootImpl.java: бит 0x200000 в ветке круга 83; правило круга 88 переезжает перед блок TOAST/IME.
#   InsetsState.java: правило compatInsetsTypes для 0x200000.
#   View.java: второе имя LAYOUT_HIDE_QUICK_BAR для 0x200000 в отладочной строке (как у машины).
#   WindowManager.java: LayoutParams.toString печатает coverAiArea, navigationBarAlpha,
#     navigationBarColor и liuiFlags с именами, как у машины (для сверки dumpsys).
#   symbols.xml: java-symbol для config_NotDrawMaskPackage.
#   PhoneWindow.java: признак окна активности (у машины mIsActivityPhoneWindow).
#   DecorView.java: mCanDrawMask и правило видимости подложки ТОЛЬКО для навигационной панели.
#
# Не переносим (найдено, но симптомов под это нет; кандидаты на следующий круг):
#   - половину правила DecorView для строки состояния (insetsType == 0: liuiFlags 0x2, FULLSCREEN,
#     LAYOUT_FULLSCREEN, 0x40, экран != 1, !CarProductUtils.isRearSystem()). Поменяла бы подложку
#     строки состояния у всех активностей сразу;
#   - FORCE_DO_NOT_CONTROL_INSETS на сервере: DisplayContent.mFindFocusedWindow (lambda$new$3) не даёт
#     фокус окну с liuiFlags & 1 и ведёт mCanControlInsetsFocuseWin; InsetsPolicy.updateBarControlTarget
#     выходит сразу для такого окна; DisplayPolicy.updateSystemUiVisibilityLw берёт тогда
#     findControlInsetsFocusedWindow. Меняет фокус глобально, отдельным кругом;
#   - правила 0x200000 в DisplayPolicy.getLayoutHint (outFrame = mUnrestricted) и в legacy-ветке
#     layoutWindowLw (cf.left = 0). В NEW_INSETS_MODE_FULL (наш режим и режим машины) клиентские
#     вставки считаются из InsetsState, а сервер кладёт cf из mDock/mContent в FULL-ветке, как машина.
#     Поэтому "Cur insets: content=[974,80]..." в dumpsys window останется и после этого круга;
#   - SYSTEM_UI_FLAG_HIDE_QUICK_BAR (0x40) в controlInsetsForCompatibility (см. круг 88);
#   - coverAiArea -> DisplayContent.updateGestureState -> WMS.setAiAreaState -> onAiAreaStateChanged
#     (так на машине карточка уступает климату). Это тема левой карточки, её ведёт другой разбор.
#
# Симптом 2 (RustAllAppTag). Этот круг поставит окну sysui 0x200000, как на машине, но на раскладку
# списка это не повлияет: список рисует Rust-движок через com.lixiang.platform.glue.GRTDecorView,
# который забирает всю поверхность окна (willYouTakeTheSurface), вставок из Java не читает
# (providePendingInsetsController = null, в libinterface.so нет вызовов WindowInsets). Кадр окна
# 2880x1620 и у нас, и на машине. Разница, которую видно по дампам: у машины mGlobalConfiguration
# w1906dp h1360dp, appBounds 1906x1440, у нас в дампе круга 87 было w2880dp. Движок получает
# Configuration (GRTAgent.onConfigurationChanged). Проверять после сборки 88..92 (круг 91 должен был
# дать 1906), см. команды в отчёте.
#
# Риски:
#   - 0x200000 в AOSP это STATUS_BAR_DISABLE_HOME. Бит уходит в SystemUI от окна в фокусе. Панель
#     климата NOT_FOCUSABLE. RustAllAppTag фокус взять может (на машине нет, см. FORCE_DO_NOT_CONTROL_INSETS
#     выше), но MainLauncher в фокусе у нас уже несёт этот бит, так что нового состояния нет.
#   - Правило DecorView прячет подложку навигационной панели у всех активностей, кроме случая
#     LAYOUT_HIDE_NAVIGATION без HIDE_NAVIGATION (и не из списка пакетов). Так на машине.
#
# Порядок: после 83, 88..92. Скрипт идемпотентный: в каждом файле своя метка "круг 94".
# Применение: python3 patch-r94.py /build/aosp

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
BASE = ROOT / "frameworks/base"
VIEW_DIR = BASE / "core/java/android/view"
POLICY_DIR = BASE / "core/java/com/android/internal/policy"
VIEW_ROOT = VIEW_DIR / "ViewRootImpl.java"
INSETS_STATE = VIEW_DIR / "InsetsState.java"
VIEW = VIEW_DIR / "View.java"
WINDOW_MANAGER = VIEW_DIR / "WindowManager.java"
PHONE_WINDOW = POLICY_DIR / "PhoneWindow.java"
DECOR_VIEW = POLICY_DIR / "DecorView.java"
SYMBOLS = BASE / "core/res/res/values/symbols.xml"
MARK = "круг 94"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def check(path, edits):
    """Проверка без записи: файл есть и каждый якорь ровно один раз (или правка уже стоит)."""
    if not path.is_file():
        fail("не найден " + str(path))
    src = path.read_text(encoding="utf-8")
    if MARK in src:
        return
    for name, old, _ in edits:
        if src.count(old) != 1:
            fail("%s: не нашёл %s в ожидаемом виде (совпадений %d)" % (path.name, name, src.count(old)))


def apply(path, edits):
    src = path.read_text(encoding="utf-8")
    if MARK in src:
        print("%s: правка уже стоит, пропускаю" % path.name)
        return
    for _, old, new in edits:
        src = src.replace(old, new, 1)
    if MARK not in src:
        fail("%s: после правки нет метки, скрипт сломан" % path.name)
    path.write_text(src, encoding="utf-8")
    print("%s: правка применена" % path.name)


# ---------- ViewRootImpl.java ----------
# Правило круга 88 стоит после блока TOAST/IME. Убираем его оттуда...
VRI_R88_OLD = """        // carmedia (круг 88): как adjustLayoutParamsForCompatibility машины. Бит 0x200000 (у Lixiang
        // SYSTEM_UI_FLAG_LAYOUT_HIDE_QUICK_BAR, в AOSP он же STATUS_BAR_DISABLE_HOME) или
        // FLAG_TRANSLUCENT_NAVIGATION: окно не вписывается в панель карточки и лежит под ней.
        // Снимаем только QUICK_BARS, остальные системные панели не трогаем.
        if ((sysUiVis & 0x200000) != 0 || (flags & FLAG_TRANSLUCENT_NAVIGATION) != 0) {
            types &= ~Type.QUICK_BARS;
        }
"""
VRI_R88_NEW = ""

# ...и ставим перед блоком TOAST/IME, как в smali машины (.line 2223..2225 перед .line 2227).
VRI_TOAST_OLD = """        if (type == TYPE_TOAST || type == TYPE_SYSTEM_ALERT) {
"""
VRI_TOAST_NEW = """        // carmedia (круг 88): как adjustLayoutParamsForCompatibility машины. Бит 0x200000 (у Lixiang
        // SYSTEM_UI_FLAG_LAYOUT_HIDE_QUICK_BAR, в AOSP он же STATUS_BAR_DISABLE_HOME) или
        // FLAG_TRANSLUCENT_NAVIGATION: окно не вписывается в панель карточки и лежит под ней.
        // Снимаем только QUICK_BARS, остальные системные панели не трогаем.
        // carmedia (круг 94): правило стоит до блока TOAST/IME, как у машины, чтобы проверка
        // "все systemBars на месте" для ADJUST_RESIZE видела уже снятый QUICK_BARS.
        if ((sysUiVis & 0x200000) != 0 || (flags & FLAG_TRANSLUCENT_NAVIGATION) != 0) {
            types &= ~Type.QUICK_BARS;
        }
        if (type == TYPE_TOAST || type == TYPE_SYSTEM_ALERT) {
"""

VRI_R83_OLD = """        // съезжал. Бит 0x200000, который машина ставит здесь же, не переносим: в AOSP это
        // STATUS_BAR_DISABLE_HOME.
        if ((sysUiVis & 0x80) != 0) {
            types &= ~Type.systemBars();
        }
"""
VRI_R83_NEW = """        // съезжал.
        // carmedia (круг 94): бит 0x200000 теперь ставим, как машина (.line 2239). У Lixiang это
        // SYSTEM_UI_FLAG_LAYOUT_HIDE_QUICK_BAR: по нему InsetsState.calculateInsets убирает панель
        // карточки из системных вставок окна (иначе панель климата сдвигалась на 974). В AOSP тот же
        // бит STATUS_BAR_DISABLE_HOME, у MainLauncher он и так стоит.
        if ((sysUiVis & 0x80) != 0) {
            types &= ~Type.systemBars();
            inOutParams.systemUiVisibility |= 0x200000;
        }
"""

VRI_EDITS = [
    ("правило круга 88 после блока IME", VRI_R88_OLD, VRI_R88_NEW),
    ("начало блока TOAST/IME", VRI_TOAST_OLD, VRI_TOAST_NEW),
    ("ветку круга 83 (бит 0x80)", VRI_R83_OLD, VRI_R83_NEW),
]

# ---------- InsetsState.java ----------
IS_FULLSCREEN_OLD = """        if ((legacyWindowFlags & FLAG_FULLSCREEN) != 0) {
            compatInsetsTypes &= ~statusBars();
        }
"""
IS_FULLSCREEN_NEW = """        if ((legacyWindowFlags & FLAG_FULLSCREEN) != 0) {
            compatInsetsTypes &= ~statusBars();
        }
        // carmedia (круг 94): как InsetsState.calculateInsets машины (.line 247..248). Окно с
        // SYSTEM_UI_FLAG_LAYOUT_HIDE_QUICK_BAR (0x200000) не получает панель карточки в системных
        // вставках (getSystemWindowInsets и fitSystemWindows), только в getInsets(Type.QUICK_BARS).
        if ((legacySystemUiFlags & 0x200000) != 0) {
            compatInsetsTypes &= ~Type.QUICK_BARS;
        }
"""
IS_EDITS = [("правило FLAG_FULLSCREEN в calculateInsets", IS_FULLSCREEN_OLD, IS_FULLSCREEN_NEW)]

# ---------- View.java ----------
VIEW_MAP_OLD = """            @ViewDebug.FlagToString(mask = SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN,
                    equals = SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN,
                    name = "LAYOUT_FULLSCREEN"),
"""
VIEW_MAP_NEW = """            @ViewDebug.FlagToString(mask = SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN,
                    equals = SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN,
                    name = "LAYOUT_FULLSCREEN"),
            // carmedia (круг 94): как flagMapping машины, у Lixiang 0x200000 это
            // SYSTEM_UI_FLAG_LAYOUT_HIDE_QUICK_BAR. Только имя в отладочной строке dumpsys.
            @ViewDebug.FlagToString(mask = 0x200000,
                    equals = 0x200000,
                    name = "LAYOUT_HIDE_QUICK_BAR"),
"""
VIEW_EDITS = [("имя LAYOUT_FULLSCREEN в flagMapping", VIEW_MAP_OLD, VIEW_MAP_NEW)]

# ---------- WindowManager.java ----------
WM_TOSTRING_OLD = """            if (mFitInsetsIgnoringVisibility) {
                sb.append(System.lineSeparator());
                sb.append(prefix).append("  fitIgnoreVis");
            }
"""
WM_TOSTRING_NEW = """            if (mFitInsetsIgnoringVisibility) {
                sb.append(System.lineSeparator());
                sb.append(prefix).append("  fitIgnoreVis");
            }
            // carmedia (круг 94): поля Lixiang в dumpsys, как печатает LayoutParams.toString машины.
            sb.append(System.lineSeparator());
            sb.append(prefix).append("  coverAiArea=").append(coverAiArea)
                    .append(" navigationBarAlpha=").append(navigationBarAlpha)
                    .append(" navigationBarColor=").append(navigationBarColor);
            if (liuiFlags != 0) {
                final String[] liuiNames = {"FORCE_DO_NOT_CONTROL_INSETS", "NOT_SHOW_STATUSBAR_MASK",
                        "DO_NOT_SHOW_NAVIGATIONBAR_MASK", "CHANGE_NAVIGATIONBAR_UI_STATE"};
                sb.append(System.lineSeparator());
                sb.append(prefix).append("  liuiFlags=");
                int rest = liuiFlags;
                for (int i = 0; i < liuiNames.length; i++) {
                    if ((liuiFlags & (1 << i)) != 0) {
                        sb.append(liuiNames[i]).append(' ');
                        rest &= ~(1 << i);
                    }
                }
                if (rest != 0) {
                    sb.append("0x").append(Integer.toHexString(rest));
                }
            }
"""
WM_EDITS = [("печать fitIgnoreVis в toString", WM_TOSTRING_OLD, WM_TOSTRING_NEW)]

# ---------- symbols.xml ----------
SYM_OLD = "</resources>\n"
SYM_NEW = """  <!-- carmedia (круг 94): список пакетов без подложки под панелями, DecorView (как у машины) -->
  <java-symbol type="array" name="config_NotDrawMaskPackage" />
</resources>
"""
SYM_EDITS = [("закрывающий </resources>", SYM_OLD, SYM_NEW)]

# ---------- PhoneWindow.java ----------
PW_FIELD_OLD = "    private boolean mUseDecorContext = false;\n"
PW_FIELD_NEW = """    private boolean mUseDecorContext = false;
    // carmedia (круг 94): окно активности, как PhoneWindow.mIsActivityPhoneWindow машины. Читает
    // DecorView (подложка под навигационной панелью).
    boolean mCarmediaIsActivityWindow = false;
"""
PW_CTOR_OLD = "        mUseDecorContext = true;\n"
PW_CTOR_NEW = """        mUseDecorContext = true;
        mCarmediaIsActivityWindow = true; // carmedia (круг 94)
"""
PW_EDITS = [
    ("поле mUseDecorContext", PW_FIELD_OLD, PW_FIELD_NEW),
    ("mUseDecorContext = true в конструкторе активности", PW_CTOR_OLD, PW_CTOR_NEW),
]

# ---------- DecorView.java ----------
DV_FIELD_OLD = "    private final int mSemiTransparentBarColor;\n"
DV_FIELD_NEW = """    private final int mSemiTransparentBarColor;

    // carmedia (круг 94): как DecorView.mCanDrawMask машины. Можно ли окну рисовать подложку под
    // навигационной панелью: экран не 2, окно активности, пакета нет в config_NotDrawMaskPackage.
    private boolean mCarmediaCanDrawMask;

    // carmedia (круг 94): как DecorView.isEnableDrawMask машины: false, если имя пакета входит в
    // строку списка; нет списка, true.
    private static boolean carmediaIsEnableDrawMask(Context context) {
        final String pkg = context.getPackageName();
        String[] list = null;
        try {
            list = context.getResources().getStringArray(R.array.config_NotDrawMaskPackage);
        } catch (android.content.res.Resources.NotFoundException e) {
            // как у машины: нет списка, значит можно
        }
        if (list == null || pkg == null) {
            return true;
        }
        for (String item : list) {
            if (item != null && item.contains(pkg)) {
                return false;
            }
        }
        return true;
    }
"""
DV_CTOR_OLD = """        mForceWindowDrawsBarBackgrounds = context.getResources().getBoolean(
                R.bool.config_forceWindowDrawsStatusBarBackground)
                && context.getApplicationInfo().targetSdkVersion >= N;
"""
DV_CTOR_NEW = """        mForceWindowDrawsBarBackgrounds = context.getResources().getBoolean(
                R.bool.config_forceWindowDrawsStatusBarBackground)
                && context.getApplicationInfo().targetSdkVersion >= N;
        // carmedia (круг 94): как конструктор DecorView машины (.line 329..331).
        mCarmediaCanDrawMask = context.getDisplayId() != 2
                && window != null && window.mCarmediaIsActivityWindow
                && carmediaIsEnableDrawMask(context);
"""
DV_TAIL_OLD = """        state.visible = show;
        state.color = color;
    }
"""
DV_TAIL_NEW = """        // carmedia (круг 94): как конец updateColorViewInt машины (.line 1728 и 1802..1806), только для
        // навигационной панели. Подложка видна, лишь если окну можно рисовать подложку
        // (mCarmediaCanDrawMask) и оно само лежит под панелью: LAYOUT_HIDE_NAVIGATION без
        // HIDE_NAVIGATION, без 0x40 (у Lixiang HIDE_QUICK_BAR) и без liuiFlags
        // DO_NOT_SHOW_NAVIGATIONBAR_MASK (0x4). Иначе INVISIBLE при любом цвете. Без этого вокруг
        // скруглённой нижней панели видна тёмная подложка домашнего экрана (сайдбар в списке пакетов).
        if (view != null && state.attributes.insetsType
                == android.view.InsetsState.ITYPE_NAVIGATION_BAR) {
            final int liuiFlags = mWindow.getAttributes().liuiFlags;
            final boolean lixiangShow = (liuiFlags & 0x4) == 0
                    && (sysUiVis & SYSTEM_UI_FLAG_HIDE_NAVIGATION) == 0
                    && (sysUiVis & SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION) != 0
                    && (sysUiVis & 0x40) == 0;
            view.setVisibility(mCarmediaCanDrawMask && lixiangShow ? VISIBLE : INVISIBLE);
        }
        state.visible = show;
        state.color = color;
    }
"""
DV_EDITS = [
    ("поле mSemiTransparentBarColor", DV_FIELD_OLD, DV_FIELD_NEW),
    ("mForceWindowDrawsBarBackgrounds в конструкторе", DV_CTOR_OLD, DV_CTOR_NEW),
    ("конец updateColorViewInt", DV_TAIL_OLD, DV_TAIL_NEW),
]

PLAN = [
    (VIEW_ROOT, VRI_EDITS),
    (INSETS_STATE, IS_EDITS),
    (VIEW, VIEW_EDITS),
    (WINDOW_MANAGER, WM_EDITS),
    (SYMBOLS, SYM_EDITS),
    (PHONE_WINDOW, PW_EDITS),
    (DECOR_VIEW, DV_EDITS),
]


def main():
    # Сначала проверяем все файлы, потом пишем: не оставляем дерево в половинчатом состоянии.
    for path, edits in PLAN:
        check(path, edits)
    for path, edits in PLAN:
        apply(path, edits)


if __name__ == "__main__":
    main()
