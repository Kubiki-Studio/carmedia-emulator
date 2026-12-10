#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Круг 112: не давать строкам driver all-apps рисоваться под нижним доком.

Launcher8155F рисует RustAllAppTag нативным GRTDecorView. Ему обязательно нужна
поверхность полного проектного размера 2880x1620: уменьшение самого буфера до
рабочей высоты снова включает масштаб 1360/1620 и ломает всю сетку (круг 83).

На r111 при перелистывании Rust временно рисует входящую строку ниже рабочей
области all-apps. Окно навигационной панели полноэкранное, но его скруглённая
плашка прозрачна в нижнем внешнем отступе; поэтому кусок иконки виден у нижнего
края экрана. Touchable region и DisplayFrames уже правильные: рабочая нижняя
граница равна mStable.bottom (1440), а поверхность остаётся 1620.

Исправление ограничивает только crop поверхности TYPE_LAUNCHPAD по стабильной
нижней границе. Размер буфера и Configuration не меняются, левая QUICK_BAR-
граница сохраняется, остальные окна (включая TYPE_HVAC и пассажирский док) не
затрагиваются.

Применение после r111: python3 patch-r112-allapps-bottom-clip.py /build/aosp
"""

import sys
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
WSA = ROOT / "frameworks/base/services/core/java/com/android/server/wm/WindowStateAnimator.java"
MARK = "круг 112"

IMPORT_OLD = "import static android.view.WindowManager.LayoutParams.TYPE_INPUT_METHOD;\n"
IMPORT_NEW = IMPORT_OLD + "import static android.view.WindowManager.LayoutParams.TYPE_LAUNCHPAD;\n"

CROP_OLD = """        w.calculatePolicyCrop(mSystemDecorRect);

        if (DEBUG_WINDOW_CROP) Slog.d(TAG, "Applying decor to crop win=" + w + " mDecorFrame="
"""
CROP_NEW = """        w.calculatePolicyCrop(mSystemDecorRect);

        // carmedia (круг 112): RustAllAppTag обязан сохранить полноразмерный буфер 2880x1620,
        // но его перелистываемые строки не должны быть видны ниже рабочей области, под
        // скруглённым нижним доком. Ограничиваем только композиционный crop TYPE_LAUNCHPAD
        // стабильной нижней границей дисплея; размеры поверхности и Configuration не меняем.
        if (w.mAttrs.type == TYPE_LAUNCHPAD && displayContent.isDefaultDisplay) {
            final DisplayFrames frames = w.getDisplayFrames(displayContent.mDisplayFrames);
            final int stableBottomInWindow = frames.mStable.bottom - w.getFrameLw().top;
            if (stableBottomInWindow > 0
                    && stableBottomInWindow < mSystemDecorRect.bottom) {
                mSystemDecorRect.bottom = stableBottomInWindow;
            }
        }

        if (DEBUG_WINDOW_CROP) Slog.d(TAG, "Applying decor to crop win=" + w + " mDecorFrame="
"""


def fail(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def main():
    if not WSA.is_file():
        fail("не найден " + str(WSA))
    source = WSA.read_text(encoding="utf-8")
    if MARK in source:
        print("WindowStateAnimator.java: правка уже стоит, пропускаю")
        return
    if source.count(IMPORT_OLD) != 1:
        fail("не найден import TYPE_INPUT_METHOD в ожидаемом виде")
    if source.count(CROP_OLD) != 1:
        fail("не найден вызов calculatePolicyCrop в ожидаемом виде")

    source = source.replace(IMPORT_OLD, IMPORT_NEW, 1)
    source = source.replace(CROP_OLD, CROP_NEW, 1)
    if MARK not in source:
        fail("после правки нет метки, скрипт сломан")
    WSA.write_text(source, encoding="utf-8")

    print("WindowStateAnimator.java: TYPE_LAUNCHPAD обрезается по mStable.bottom")
    print("Буфер Rust остаётся 2880x1620; нижняя crop-граница на голове — 1440")


if __name__ == "__main__":
    main()
