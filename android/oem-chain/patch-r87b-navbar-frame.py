#!/usr/bin/env python3
# Круг 87b. Док на пассажирском экране сжат в полоску ~320x16 по центру.
#
# Что видно (круг 84): окно дока RustFunAppPanel (launcher3, ty=NAVIGATION_BAR, fillxfill) получает
# кадр [0,1440][2880,1620], то есть 180 точек, и Rust-движок ужимает свою раскладку 2880x1620 в эту
# высоту (180/1620 = 0.11), остаётся крошечная плашка. Та же беда, что была у списка приложений.
#
# Как на машине. В её dumpsys window обе нижние панели, CarNavigationBarBottom (com.lixiang.car.navi)
# на центральном экране и RustFunAppPanel на пассажирском, запрашивают w=2880 h=1620, а logcat даёт
# поверхность 2880x1620. В framework-res машины (apktool):
#     navigation_bar_frame_height            = 1620dip   <- высота окна навигационной панели
#     navigation_bar_frame_height_landscape  = 1620dip
#     navigation_bar_height                  = 180dip    <- сколько панель отнимает у остальных окон
# DisplayPolicy у машины штатный AOSP 11: кадр окна по frame_height, вставки по navigation_bar_height
# (у неё InsetsSource NAVIGATION_BAR frame=[0,1440][2880,1620]). Касания панели сами ограничивают
# своим touchable region (у нас у CarNavigationBarBottom уже (20,1440,2860,1620)).
#
# Почему у нас не так: наш overlay собран из «отличающихся» значений framework-res машины, а в AOSP
# navigation_bar_frame_height не число, а ссылка на navigation_bar_height, и значение потерялось.
# Дописываем оба ресурса в оба файла overlay (values и values-sw900dp, как navigation_bar_height).

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
RES = ROOT / "device/carmedia/lixiang/overlay/frameworks/base/core/res/res"
FILES = [RES / "values/dimens.xml", RES / "values-sw900dp/dimens.xml"]
ANCHOR = '    <dimen name="navigation_bar_height_landscape">180dp</dimen>\n'
ADDED = ('    <!-- carmedia (круг 87b): как в framework-res машины. Окно нижней панели на весь экран,\n'
         '         вставка остаётся navigation_bar_height. Без этого Rust-док сжимался в полоску. -->\n'
         '    <dimen name="navigation_bar_frame_height">1620dp</dimen>\n'
         '    <dimen name="navigation_bar_frame_height_landscape">1620dp</dimen>\n')


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    for f in FILES:
        if not f.is_file():
            fail("не найден " + str(f))
        src = f.read_text(encoding="utf-8")
        if "navigation_bar_frame_height" in src:
            print("%s: уже есть, пропускаю" % f.relative_to(ROOT))
            continue
        if src.count(ANCHOR) != 1:
            fail("%s: не нашёл navigation_bar_height_landscape" % f.relative_to(ROOT))
        f.write_text(src.replace(ANCHOR, ANCHOR + ADDED, 1), encoding="utf-8")
        print("%s: добавлены navigation_bar_frame_height = 1620dp" % f.relative_to(ROOT))
    print()
    print("Проверка после сборки:")
    print("  dumpsys window: RustFunAppPanel и CarNavigationBarBottom с mFrame=[0,0][2880,1620]")
    print("  InsetsSource NAVIGATION_BAR по-прежнему [0,1440][2880,1620] (окна приложений не съехали)")
    print("  после ./screen.sh ui док на пассажирском экране нормального размера")
    print("  касания в приложениях над нижней панелью проходят")


if __name__ == "__main__":
    main()
