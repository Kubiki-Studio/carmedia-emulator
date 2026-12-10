#!/usr/bin/env python3
# Круг 82. Список приложений рисуется на чёрном фоне вместо прозрачного.
#
# Что видно. Окно RustAllAppTag объявлено прозрачным (fmt=TRANSLUCENT), но его буфер в
# SurfaceFlinger непрозрачный: activeBuffer RGBx_8888, isOpaque=1. Всё вокруг панели чёрное.
#
# Кто рисует. Лаунчер Lixiang рисует список движком на Rust (libinterface.so), внутри которого
# Filament (читает debug.filament.backend), бэкенд OpenGL ES через EGL.
#
# Почему без альфы. Разобрано дизассемблером (llvm-objdump по libinterface.so):
#   Filament выбирает конфиг атрибутами RENDERABLE=ES2, RED 8, GREEN 8, BLUE 8,
#   ALPHA = (прозрачное окно ? 8 : 0), DEPTH 24, и просит ровно один конфиг.
#   Отдельный конфиг под каждое окно он берёт ТОЛЬКО если драйвер умеет EGL_KHR_no_config_context.
#   Иначе все окна получают конфиг общего контекста, а он выбран с ALPHA 0.
# На машине драйвер Adreno это расширение умеет, прозрачное окно получает конфиг с альфой.
# Эмуляторный EGL (goldfish) расширения не имеет (в dumpsys SurfaceFlinger его нет), ALPHA 0 по
# правилам сортировки EGL даёт RGB888 без альфы, а goldfish для такого конфига ставит буферу окна
# формат RGBX (eglDisplay.cpp, getConfigNativePixelFormat). Отсюда чёрный фон.
#
# Что делаем. В eglChooseConfig эмуляторного EGL: если приложение альфу не требовало, а лучший
# найденный конфиг это RGB888 без альфы, ставим первым его двойника с альфой 8, совпадающего во
# всём остальном (глубина, трафарет, сэмплы, типы поверхностей). Поведение становится как на
# настоящих GPU: собственный рендерер Android (hwui) и так работает на 8888 с альфой.
# Непрозрачным окнам это ничего не меняет: WMS помечает их слои OPAQUE по формату окна, а Filament
# для непрозрачных цепочек сам пишет альфу 1 (POST_PROCESS_OPAQUE).
# Хост эмулятора не трогаем: запрос к нему тот же, меняется только порядок ответа.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
EGL = ROOT / "device/generic/goldfish-opengl/system/egl/egl.cpp"

FUNC = ("EGLBoolean eglChooseConfig(EGLDisplay dpy, const EGLint *attrib_list, EGLConfig *configs, "
        "EGLint config_size, EGLint *num_config)\n{")

HELPERS = r"""// carmedia (круг 82): двойник конфига с альфой. Подробности в patch-r82.py.
// Filament в лаунчере Lixiang без EGL_KHR_no_config_context берёт для всех окон конфиг общего
// контекста, выбранный с ALPHA 0; здесь это RGB888 без альфы, и прозрачное окно списка
// приложений получает непрозрачный буфер RGBX. На машине (Adreno) такого не бывает.
static bool carmediaAlphaNotRequired(const EGLint* attrib_list) {
    bool alphaFree = true;
    if (!attrib_list) return true;
    for (const EGLint* p = attrib_list; p[0] != EGL_NONE; p += 2) {
        if (p[0] == EGL_CONFIG_ID) return false;  // конфиг назван явно, порядок не трогаем
        if (p[0] == EGL_ALPHA_SIZE) alphaFree = (p[1] == 0 || p[1] == EGL_DONT_CARE);
    }
    return alphaFree;
}

static EGLint carmediaConfigAttr(uint32_t index, EGLint attrib) {
    EGLint value = 0;
    s_display.getConfigAttrib(s_display.getConfigAtIndex(index), attrib, &value);
    return value;
}

static bool carmediaIsRgb888(uint32_t index) {
    return carmediaConfigAttr(index, EGL_RED_SIZE) == 8
            && carmediaConfigAttr(index, EGL_GREEN_SIZE) == 8
            && carmediaConfigAttr(index, EGL_BLUE_SIZE) == 8;
}

// Если первый конфиг RGB888 без альфы, ставит первым его двойника с альфой 8.
static void carmediaPreferAlphaTwin(uint32_t* cfg, int n) {
    if (n < 2 || carmediaConfigAttr(cfg[0], EGL_ALPHA_SIZE) != 0 || !carmediaIsRgb888(cfg[0])) {
        return;
    }
    static const EGLint kSame[] = { EGL_DEPTH_SIZE, EGL_STENCIL_SIZE, EGL_SAMPLES, EGL_SAMPLE_BUFFERS };
    static const EGLint kSuperset[] = { EGL_SURFACE_TYPE, EGL_RENDERABLE_TYPE };
    for (int j = 1; j < n; j++) {
        if (carmediaConfigAttr(cfg[j], EGL_ALPHA_SIZE) != 8 || !carmediaIsRgb888(cfg[j])) continue;
        bool twin = true;
        for (EGLint a : kSame) {
            if (carmediaConfigAttr(cfg[j], a) != carmediaConfigAttr(cfg[0], a)) { twin = false; break; }
        }
        for (EGLint a : kSuperset) {
            const EGLint want = carmediaConfigAttr(cfg[0], a);
            if (twin && (carmediaConfigAttr(cfg[j], a) & want) != want) twin = false;
        }
        if (!twin) continue;
        const uint32_t chosen = cfg[j];
        memmove(cfg + 1, cfg, j * sizeof(uint32_t));
        cfg[0] = chosen;
        static bool logged = false;
        if (!logged) {
            logged = true;
            ALOGI("carmedia: eglChooseConfig: RGB888 without alpha replaced by its alpha twin");
        }
        return;
    }
}

"""

ANCHOR = "    uint32_t* tempConfigs[config_size];\n    DEFINE_AND_VALIDATE_HOST_CONNECTION(EGL_FALSE);\n"

BLOCK = r"""    // carmedia (круг 82): спрашиваем хост обо всех подходящих конфигах (свой буфер, а не
    // tempConfigs размером config_size), ставим первым двойника с альфой и отдаём столько,
    // сколько просили. Запрос только количества (configs == NULL) идёт прежним путём.
    if (configs != NULL && config_size > 0 && carmediaAlphaNotRequired(attrib_list)
            && s_display.getNumConfigs() > 0) {
        DEFINE_AND_VALIDATE_HOST_CONNECTION(EGL_FALSE);
        const int total = s_display.getNumConfigs();
        uint32_t* all = new uint32_t[total];
        const int found = rcEnc->rcChooseConfig(rcEnc,
                local_attrib_list ? local_attrib_list : (EGLint*)attrib_list,
                attribs_size * sizeof(EGLint), all, total);
        if (found > 0) {
            carmediaPreferAlphaTwin(all, found);
            const int count = found < config_size ? found : config_size;
            for (int i = 0; i < count; i++) {
                configs[i] = s_display.getConfigAtIndex(all[i]);
            }
            *num_config = count;
            delete [] all;
            if (local_attrib_list) delete [] local_attrib_list;
            return EGL_TRUE;
        }
        delete [] all;
        // ничего не нашлось или ошибка: пусть прежний путь ответит как положено
    }

"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not EGL.is_file():
        fail("не найден " + str(EGL))
    src = EGL.read_text(encoding="utf-8")
    if "круг 82" in src:
        print("egl.cpp: правка уже стоит, пропускаю")
        return
    if src.count(FUNC) != 1:
        fail("egl.cpp: не нашёл eglChooseConfig в ожидаемом виде")
    if src.count(ANCHOR) != 1:
        fail("egl.cpp: не нашёл tempConfigs/DEFINE_AND_VALIDATE_HOST_CONNECTION в eglChooseConfig")
    src = src.replace(FUNC, HELPERS + FUNC, 1)
    src = src.replace(ANCHOR, BLOCK + ANCHOR, 1)
    EGL.write_text(src, encoding="utf-8")
    print("egl.cpp: eglChooseConfig ставит первым двойника RGB888 с альфой")
    print()
    print("Проверка после сборки:")
    print("  в логе лаунчера строка 'carmedia: eglChooseConfig: RGB888 without alpha replaced'")
    print("  dumpsys SurfaceFlinger: слой RustAllAppTag с буфером RGBA_8888, isOpaque=0")
    print("  список приложений поверх домашнего экрана, а не на чёрном")
    print("  не сломались: 3D машина в левой карточке, HUD, карта, плеер")


if __name__ == "__main__":
    main()
