#!/usr/bin/env python3
# Круг 88. Режим раскладки водительского экрана Lixiang, часть 1 из 5: тип вставок панели карточки.
#
# Симптом. На машине при liui_driver_layout_mode=1 (раскладка 2/3) левая карточка с 3D-машиной
# (окно MainSidePanel из com.lixiang.sidebar, тип TYPE_QUICK_BAR=2210, 974x1440) закреплена слева,
# а все окна приложений лежат правее неё. У нас приложения растягиваются на всю ширину под карточкой.
#
# Как на машине (дамп HU_SS2MAXF-full-20260906-011824, services/window.txt, и apktool её framework.jar):
#   - в InsetsState есть отдельный источник ITYPE_QUICK_BAR = 20 (LAST_TYPE = 0x14, SIZE = 0x15),
#     в дампе "InsetsSource type=ITYPE_QUICK_BAR frame=[0,0][974,1620] visible=true";
#   - в WindowInsets$Type отдельный бит QUICK_BARS = 0x200 (LAST = 0x200, SIZE = 10, WINDOW_DECOR
#     остался 0x100), systemBars() = 0x207, то есть панель карточки входит в системные панели;
#     quickBars() возвращает 0x200; InsetsState.toInternalType(0x200) -> 20, toPublicType(20) -> 0x200;
#   - ViewRootImpl.adjustLayoutParamsForCompatibility снимает quickBars из fitInsetsTypes, если в
#     systemUiVisibility стоит 0x200000 (у Lixiang SYSTEM_UI_FLAG_LAYOUT_HIDE_QUICK_BAR) или во flags
#     FLAG_TRANSLUCENT_NAVIGATION. Так домашний экран, панель приложений лаунчера и попапы остаются
#     на весь экран, а обычные приложения вписываются правее карточки.
#   - getDefaultVisibility не менялся: скрыт по умолчанию только IME.
#
# Почему нужен именно тип вставок. Наш образ в NEW_INSETS_MODE_FULL (persist.debug.new_insets пуст).
# В этом режиме DisplayPolicy.layoutWindowLw строит рамку окна из источников InsetsState, а не из
# DisplayFrames, поэтому одним сужением DisplayFrames окна не сдвинуть. Машина делает так же.
#
# Что переносим здесь (только клиентская часть framework, без поведения): константы ITYPE_QUICK_BAR и
# Type.QUICK_BARS, отображение между ними, systemBars() с новым битом, скрытый quickBars(), правило
# ViewRootImpl для 0x200000 / FLAG_TRANSLUCENT_NAVIGATION. Источник пока никто не публикует, поэтому
# сам по себе круг 88 ничего на экране не меняет. Публикует его DisplayPolicy в круге 91.
#
# Бит 0x200000 в AOSP это ещё и STATUS_BAR_DISABLE_HOME (в дампе машины у этих окон оба имени сразу,
# там та же коллизия). Круг 83 его не переносил, потому что там речь шла о снятии всех systemBars.
# Здесь снимаем только QUICK_BARS, ровно как машина. Правило круга 83 (бит 0x80 снимает все
# systemBars) теперь снимает и QUICK_BARS, так как они входят в systemBars(). Это совпадает с машиной:
# окно панели приложений RustAllAppTag там несёт LAYOUT_HIDE_QUICK_BAR и лежит на весь экран.
#
# Не переносим: SYSTEM_UI_FLAG_HIDE_QUICK_BAR (0x40) в controlInsetsForCompatibility (приложение
# просит спрятать панель карточки). У нас у источника нет управляющего окна (см. круг 91), просьба
# ничего бы не сделала.
#
# Порядок: 88 -> 89 -> 90 -> 91 -> 92. Круг 91 не соберётся без круга 88 (ITYPE_QUICK_BAR).

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
VIEW = ROOT / "frameworks/base/core/java/android/view"
INSETS_STATE = VIEW / "InsetsState.java"
WINDOW_INSETS = VIEW / "WindowInsets.java"
VIEW_ROOT = VIEW / "ViewRootImpl.java"
MARK = "круг 88"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def apply(path, edits):
    if not path.is_file():
        fail("не найден " + str(path))
    src = path.read_text(encoding="utf-8")
    if MARK in src:
        print("%s: правка уже стоит, пропускаю" % path.name)
        return
    for name, old, _ in edits:
        if src.count(old) != 1:
            fail("%s: не нашёл %s в ожидаемом виде (совпадений %d)" % (path.name, name, src.count(old)))
    for _, old, new in edits:
        src = src.replace(old, new, 1)
    if MARK not in src:
        fail("%s: после правки нет метки, скрипт сломан" % path.name)
    path.write_text(src, encoding="utf-8")
    print("%s: правка применена" % path.name)


# ---------- InsetsState.java ----------
IS_INTDEF_OLD = """            ITYPE_CLIMATE_BAR,
            ITYPE_EXTRA_NAVIGATION_BAR
    })
"""
IS_INTDEF_NEW = """            ITYPE_CLIMATE_BAR,
            ITYPE_EXTRA_NAVIGATION_BAR,
            ITYPE_QUICK_BAR
    })
"""

IS_CONST_OLD = """    public static final int ITYPE_EXTRA_NAVIGATION_BAR = 19;

    static final int LAST_TYPE = ITYPE_EXTRA_NAVIGATION_BAR;
"""
IS_CONST_NEW = """    public static final int ITYPE_EXTRA_NAVIGATION_BAR = 19;

    // carmedia (круг 88): панель карточки Lixiang (окно MainSidePanel, TYPE_QUICK_BAR) слева на
    // водительском экране. Номер как в framework.jar машины (LAST_TYPE = 0x14). Публичный тип
    // WindowInsets.Type.QUICK_BARS, источник публикует DisplayPolicy (круг 91) в режиме
    // liui_driver_layout_mode = 1.
    public static final int ITYPE_QUICK_BAR = 20;

    static final int LAST_TYPE = ITYPE_QUICK_BAR;
"""

IS_TOINTERNAL_OLD = """        if ((types & Type.IME) != 0) {
            result.add(ITYPE_IME);
        }
        return result;
    }
"""
IS_TOINTERNAL_NEW = """        if ((types & Type.IME) != 0) {
            result.add(ITYPE_IME);
        }
        if ((types & Type.QUICK_BARS) != 0) {
            result.add(ITYPE_QUICK_BAR);
        }
        return result;
    }
"""

IS_TOPUBLIC_OLD = """            case ITYPE_BOTTOM_DISPLAY_CUTOUT:
                return Type.DISPLAY_CUTOUT;
            default:
                throw new IllegalArgumentException("Unknown type: " + type);
"""
IS_TOPUBLIC_NEW = """            case ITYPE_BOTTOM_DISPLAY_CUTOUT:
                return Type.DISPLAY_CUTOUT;
            case ITYPE_QUICK_BAR:
                return Type.QUICK_BARS;
            default:
                throw new IllegalArgumentException("Unknown type: " + type);
"""

IS_TOSTRING_OLD = """            case ITYPE_EXTRA_NAVIGATION_BAR:
                return "ITYPE_EXTRA_NAVIGATION_BAR";
"""
IS_TOSTRING_NEW = """            case ITYPE_EXTRA_NAVIGATION_BAR:
                return "ITYPE_EXTRA_NAVIGATION_BAR";
            case ITYPE_QUICK_BAR:
                return "ITYPE_QUICK_BAR";
"""

# ---------- WindowInsets.java ----------
WI_CONST_OLD = """        static final int LAST = 1 << 8;
        static final int SIZE = 9;
        static final int WINDOW_DECOR = LAST;
"""
WI_CONST_NEW = """        static final int WINDOW_DECOR = 1 << 8;

        // carmedia (круг 88): панель карточки Lixiang, как в framework.jar машины: QUICK_BARS = 0x200,
        // LAST = 0x200, SIZE = 10, WINDOW_DECOR остался 0x100. Внутренний тип InsetsState.ITYPE_QUICK_BAR.
        static final int QUICK_BARS = 1 << 9;

        static final int LAST = QUICK_BARS;
        static final int SIZE = 10;
"""

WI_INDEX_OLD = """                case WINDOW_DECOR:
                    return 8;
"""
WI_INDEX_NEW = """                case WINDOW_DECOR:
                    return 8;
                case QUICK_BARS:
                    return 9;
"""

WI_TOSTRING_OLD = """            if ((types & WINDOW_DECOR) != 0) {
                result.append("windowDecor |");
            }
"""
WI_TOSTRING_NEW = """            if ((types & WINDOW_DECOR) != 0) {
                result.append("windowDecor |");
            }
            if ((types & QUICK_BARS) != 0) {
                result.append("quickBars |");
            }
"""

WI_INTDEF_OLD = """                SYSTEM_GESTURES, MANDATORY_SYSTEM_GESTURES, TAPPABLE_ELEMENT, DISPLAY_CUTOUT})
"""
WI_INTDEF_NEW = """                SYSTEM_GESTURES, MANDATORY_SYSTEM_GESTURES, TAPPABLE_ELEMENT, DISPLAY_CUTOUT,
                QUICK_BARS})
"""

WI_SYSBARS_OLD = """        public static @InsetsType int systemBars() {
            return STATUS_BARS | NAVIGATION_BARS | CAPTION_BAR;
        }
"""
WI_SYSBARS_NEW = """        public static @InsetsType int systemBars() {
            // carmedia (круг 88): как на машине (0x207), панель карточки Lixiang входит в системные.
            return STATUS_BARS | NAVIGATION_BARS | CAPTION_BAR | QUICK_BARS;
        }

        /**
         * carmedia (круг 88): панель карточки Lixiang слева на водительском экране, как quickBars()
         * в framework.jar машины.
         * @hide
         */
        public static @InsetsType int quickBars() {
            return QUICK_BARS;
        }
"""

# ---------- ViewRootImpl.java ----------
VR_OLD = """        if ((sysUiVis & 0x80) != 0) {
            types &= ~Type.systemBars();
        }
"""
VR_NEW = """        if ((sysUiVis & 0x80) != 0) {
            types &= ~Type.systemBars();
        }
        // carmedia (круг 88): как adjustLayoutParamsForCompatibility машины. Бит 0x200000 (у Lixiang
        // SYSTEM_UI_FLAG_LAYOUT_HIDE_QUICK_BAR, в AOSP он же STATUS_BAR_DISABLE_HOME) или
        // FLAG_TRANSLUCENT_NAVIGATION: окно не вписывается в панель карточки и лежит под ней.
        // Снимаем только QUICK_BARS, остальные системные панели не трогаем.
        if ((sysUiVis & 0x200000) != 0 || (flags & FLAG_TRANSLUCENT_NAVIGATION) != 0) {
            types &= ~Type.QUICK_BARS;
        }
"""


def main():
    vr_src = VIEW_ROOT.read_text(encoding="utf-8") if VIEW_ROOT.is_file() else ""
    if MARK not in vr_src and "круг 83" not in vr_src:
        fail("ViewRootImpl.java: нет правки круга 83 (бит 0x80), сначала примени patch-r83.py")
    apply(INSETS_STATE, [
        ("@IntDef ITYPE", IS_INTDEF_OLD, IS_INTDEF_NEW),
        ("ITYPE_EXTRA_NAVIGATION_BAR/LAST_TYPE", IS_CONST_OLD, IS_CONST_NEW),
        ("toInternalType", IS_TOINTERNAL_OLD, IS_TOINTERNAL_NEW),
        ("toPublicType", IS_TOPUBLIC_OLD, IS_TOPUBLIC_NEW),
        ("typeToString", IS_TOSTRING_OLD, IS_TOSTRING_NEW),
    ])
    apply(WINDOW_INSETS, [
        ("LAST/SIZE/WINDOW_DECOR", WI_CONST_OLD, WI_CONST_NEW),
        ("indexOf", WI_INDEX_OLD, WI_INDEX_NEW),
        ("toString", WI_TOSTRING_OLD, WI_TOSTRING_NEW),
        ("@IntDef InsetsType", WI_INTDEF_OLD, WI_INTDEF_NEW),
        ("systemBars()", WI_SYSBARS_OLD, WI_SYSBARS_NEW),
    ])
    apply(VIEW_ROOT, [
        ("правило круга 83 (0x80)", VR_OLD, VR_NEW),
    ])
    print()
    print("Сам по себе круг 88 на экране ничего не меняет, источник ITYPE_QUICK_BAR публикует круг 91.")
    print("Проверка после сборки всех кругов 88-92:")
    print("  adb -s emulator-5554 logcat -b crash -d        пусто, нет 'Unknown type: 20' и")
    print("                                                 'type needs to be >= FIRST and <= LAST'")
    print("  adb -s emulator-5554 shell dumpsys window | grep ITYPE_QUICK_BAR")


if __name__ == "__main__":
    main()
