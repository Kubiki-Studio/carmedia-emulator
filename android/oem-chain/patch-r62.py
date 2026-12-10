#!/usr/bin/env python3
# Круг 62. Передача поверхности рендереру и звук помощника.
#
# Круг 61 снял лицензионную проверку (PRODUCT_MANUFACTURER = LI_AUTO), и ChjEid наконец ЗАЖИЛ:
# процесс держится, RSS 543 МБ, окно eid_main_camera создано, надпись "Loading..." с карточки ушла.
# Но машина всё ещё не рисуется, и в логе видно почему, причём одна из двух причин лежит ровно
# на пути отрисовки:
#
#   java.lang.NoSuchMethodError: No virtual method setDesiredFps(ILjava/lang/String;)V
#     in class Landroid/view/Surface;
#     at com.lixiang.eid.reborn.service.EidEventServer.onSurfaceChange(EidEventServer.kt:249)
#     at com.lixiang.eid.aidl.IEidEventServer$Stub.onTransact(IEidEventServer.java:108)
#
# То есть карточка отдаёт рендереру свою поверхность, тот пытается задать ей частоту кадров
# и падает: метода нет. Это добавка Lixiang в AOSP, в нашем дереве её не было.
# В списке недостающих символов он значится пять раз (aosp/missing_flat.txt):
#   строка 548  Landroid/graphics/SurfaceTexture;->setDesiredFps(ILjava/lang/String;)V
#   строка 1000 Landroid/view/Surface;->setDesiredFps(ILjava/lang/String;)V
#   строка 1019 Landroid/view/SurfaceControl;->setDesiredFps(ILjava/lang/String;)V
#   строка 1022 Landroid/view/SurfaceView;->setDesiredFps(ILjava/lang/String;)V
#   строка 1026 Landroid/view/TextureView;->setDesiredFps(ILjava/lang/String;)V
# Добавляем во все пять: приложения зовут его на разных типах, а стоит он одну строку.
#
# Вторая причина, звук:
#   java.lang.NoSuchMethodError: No virtual method setSoundSpeedEnable(Z)I
#     in class Landroid/car/media/CarAudioManager;
#
# ЧТО ДЕЛАЮТ ЗАГЛУШКИ. На машине setDesiredFps просит систему держать заданную частоту кадров для
# этой поверхности, второй аргумент это имя запрашивающего (для учёта). У нас частотой никто не
# управляет, поверхность обновляется как обычно, поэтому метод только пишет в журнал и возвращается:
# приложение получает то, что ждёт (void), и продолжает работу. setSoundSpeedEnable включает
# зависимость громкости от скорости; в эмуляторе усилителя нет, возвращаем 0 = успех.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
FB = ROOT / "frameworks/base/core/java"
CAR_AUDIO = ROOT / "packages/services/Car/car-lib/src/android/car/media/CarAudioManager.java"

STUB = """
    /**
     * @hide
     * carmedia (круг 62): добавка Lixiang. На машине просит систему держать заданную частоту кадров
     * для этой поверхности, второй аргумент - имя запрашивающего. У нас частотой никто не управляет,
     * поэтому только отмечаемся в журнале. Без метода com.lixiang.eid падает в
     * EidEventServer.onSurfaceChange, и трёхмерная машина не рисуется.
     */
    public void setDesiredFps(int fps, String requester) {
        android.util.Log.d("carmedia", "setDesiredFps(" + fps + ", " + requester + ") - без эффекта");
    }
"""

TARGETS = [
    (FB / "android/view/Surface.java", "public class Surface implements Parcelable {"),
    (FB / "android/view/SurfaceControl.java", None),
    (FB / "android/view/SurfaceView.java", None),
    (FB / "android/view/TextureView.java", None),
    # SurfaceTexture лежит не в core/java, а в graphics/java (проверено на дереве сборки)
    (ROOT / "frameworks/base/graphics/java/android/graphics/SurfaceTexture.java", None),
]

AUDIO_STUB = """
    /**
     * @hide
     * carmedia (круг 62): добавка Lixiang. Включает зависимость громкости от скорости движения.
     * В эмуляторе усилителя нет, поэтому просто отвечаем успехом.
     */
    public int setSoundSpeedEnable(boolean enable) {
        android.util.Log.d("carmedia", "setSoundSpeedEnable(" + enable + ") - без эффекта");
        return 0;
    }
"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def add_before_last_brace(path, code, marker):
    if not path.is_file():
        print("  пропускаю, нет файла: " + path.name)
        return False
    src = path.read_text(encoding="utf-8")
    if marker in src:
        print("  " + path.name + ": уже есть, пропускаю")
        return False
    i = src.rstrip().rfind("}")
    if i < 0:
        fail(path.name + ": не нашёл закрывающую скобку класса")
    path.write_text(src[:i] + code + src[i:], encoding="utf-8")
    print("  " + path.name + ": добавлен метод")
    return True


def main():
    print("setDesiredFps:")
    n = 0
    for path, _ in TARGETS:
        if add_before_last_brace(path, STUB, "setDesiredFps"):
            n += 1
    if n == 0:
        print("  нигде не добавлено (уже применён?)")

    print("setSoundSpeedEnable:")
    add_before_last_brace(CAR_AUDIO, AUDIO_STUB, "setSoundSpeedEnable")

    print()
    print("Проверка после сборки: в логе НЕ должно быть")
    print("  NoSuchMethodError ... setDesiredFps ... Surface")
    print("  NoSuchMethodError ... setSoundSpeedEnable ... CarAudioManager")
    print("и карточка в левой панели должна показать трёхмерную машину.")


if __name__ == "__main__":
    main()
