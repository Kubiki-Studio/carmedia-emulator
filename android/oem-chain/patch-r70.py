#!/usr/bin/env python3
# Круг 70. Три значка-ярлыка в левом нижнем баре: кружки с восклицательным знаком.
#
# СИМПТОМ (снят на живом эмуляторе, adb logcat, после adb shell cmd uimode night yes,
# которое заставляет бар перечитать значки; ночной режим сразу возвращён в auto):
#   I ThemeManagerWrapper: getNaviAppIcon: packageName:com.lixiang.car.x.svm-com.lixiang.car.x.svm.MainActivity,flag:2048
#   I NaviAppLinearLayout: getIconBitmap: customAppBtn:CustomAppBtnData{...packageName='com.lixiang.car.x.svm'...},
#       获取图标资源为null, 置为默认图片：android.graphics.Bitmap@884feaf
#   I ThemeManagerWrapper: getNaviAppIcon: packageName:com.liauto.onemap-com.liauto.onemap.activity.MainActivity,flag:2048
#   I NaviAppLinearLayout: ... 获取图标资源为null ...
#   I ThemeManagerWrapper: getNaviAppIcon: packageName:com.chehejia.car.carsettings,flag:2048
#   I NaviAppLinearLayout: ... 获取图标资源为null ...
# «获取图标资源为null, 置为默认图片» = «ресурс значка пришёл null, ставлю картинку по умолчанию».
# Картинка по умолчанию это R.drawable.icv_bottom_bar_custom_app_default (0x7f08074c) из
# com.lixiang.car.navi — тот самый восклицательный знак.
#
# ЦЕПОЧКА (разобрана по dex, все три звена перечитаны глазами):
#   1. NavigationBar.apk, com.lixiang.car.navi.navigationbar.custom.app.NaviAppLinearLayout.getIconBitmap:
#      ключ = имя пакета, а для com.lixiang.car.x.svm и com.liauto.onemap это «пакет-класс»
#      (в коде StringBuilder: packageName + "-" + className). Дальше
#      mThemeManagerWrapper.getNaviAppIcon(ключ, конфигурация), и если null — заглушка.
#   2. com.lixiang.fw.wrapper.ThemeManagerWrapper (в том же apk): mThemeManager это
#      Context.getSystemService(com.lixiang.theme.ThemeManager.class), флаг собирается как
#      (ночной режим ? 1 : 0) XOR 1, потом OR 0x800 (FLAG_ICON_DOCK_APP) — отсюда flag:2048 в логе,
#      и зовётся ThemeManager.getPackageLogoBitmap(ключ, флаг).
#   3. com.lixiang.theme.ThemeManager в НАШЕМ lixiang-compat.jar — пустая заглушка:
#          .method public getPackageLogoBitmap(Ljava/lang/String;I)Landroid/graphics/Bitmap;
#              .locals 2
#              const/4 v0, 0x0
#              return-object v0
#      То есть null возвращается всегда и всем. Проверено, что на устройстве работает именно эта
#      заглушка: classes.dex из /system/framework/lixiang-compat.jar, снятый с emulator-5554,
#      и classes.dex из device/carmedia/lixiang/framework/lixiang-compat.jar сервера сборки имеют
#      один md5 8f02abab65fb96af3ad97bf18a256700.
#
# КАК ЭТО УСТРОЕНО НА МАШИНЕ. Настоящий ThemeManager (framework.jar головы HU_SS2MAXF, classes4.dex)
# только прокси: mService.getPackageLogoBitmap(...). Служба живёт в system_server,
# liauto-frameworks-service.jar, класс com.lixiang.server.theme.ThemeManagerService$BinderService,
# и она не рисует значки, а ЧИТАЕТ ГОТОВЫЕ PNG с диска:
#   getLogoFileFromSystemPath: "/system/media/theme/logo/" + [ключ + "_"] + flagToString(флаг & 1)
#       + "_" + flagToString(флаг & 0x1ffe) + [ "_" + тип кузова ] + ".png"
#   flagToString: 0=dark, 1=light, 2=icon_square, 4=icon_rectangle, 8=icon_rectangle_hover,
#       0x10=background_square, 0x20=background_square_application, 0x40=background_rectangle,
#       0x80=background_rectangle_hover, 0x100=icon_media_bar, 0x200=icon_media_app,
#       0x400=icon_recent_app, 0x800=icon_dock_app, 0x1000=icon_control_center_media_bar
#   порядок попыток (getPackageLogoBitmap): внешний цикл useCarType = {false, true},
#       внутренний useCloudPath = {true, false}; облачный каталог берётся из
#       Settings.Global cloud_theme_logo_path, у нас его нет, остаются два системных пути.
#   декодирование: BitmapFactory.decodeFile(путь) без Options (важно: плотность и размер 1:1).
# Каталог /system/media/theme/logo в дампе машины есть: 770 файлов, 5,0 МБ. Наши три ключа в нём
# лежат ровно под теми именами, что просит бар:
#   com.lixiang.car.x.svm-com.lixiang.car.x.svm.MainActivity_dark_icon_dock_app.png
#   com.liauto.onemap-com.liauto.onemap.activity.MainActivity_dark_icon_dock_app.png
#   com.chehejia.car.carsettings_dark_icon_dock_app.png
# (и такие же _light_ для дневной темы). В нашем образе каталога нет вовсе:
#   adb shell ls /system/media  ->  bootanimation.zip
#
# ПРАВКА. Чужой apk (NavigationBar.apk) не трогаем: перенастройкой это не лечится, ключ и путь
# зашиты в коде бара. Делаем две вещи:
#   1) Кладём в образ /system/media/theme/logo целиком из дампа машины (770 PNG, 5,0 МБ) —
#      это делает данный скрипт, строкой PRODUCT_COPY_FILES в carmedia_car_arm64.mk.
#   2) Учим ThemeManager читать эти файлы. Службы ThemeManagerService у нас нет и городить её
#      в system_server ради чтения файла незачем: в lixiang-compat.jar тело
#      getPackageLogoBitmap заменено на вызов нового класса com.carmedia.theme.LogoLoader,
#      который повторяет файловый алгоритм службы дословно (имя файла, порядок попыток,
#      decodeFile без Options, тип кузова из ro.boot.automodel как в CarProductUtils.getCarType).
#      Это НЕ пересборка чужого apk: lixiang-compat.jar — наш собственный jar-заглушка,
#      собранный нами же (исходников у него нет, см. round51-findings.txt, пункт про генератор),
#      и правится он тем же способом, каким собран: расшивкой dex.
#      Правленый jar уже загружен на сервер сборки, старый сохранён рядом как
#      lixiang-compat.jar.before-r70 (md5 15a458f658a745b9c7bf289b4c52f12f).
#
# Скрипт идемпотентен: повторный запуск видит свою строку в .mk и ничего не делает.
# Если правленого jar или картинок в дереве нет, скрипт честно останавливается и говорит, чего
# не хватает, вместо того чтобы записать в .mk строку про несуществующие файлы.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
DEV = ROOT / "device/carmedia/lixiang"
MK = DEV / "carmedia_car_arm64.mk"
JAR = DEV / "framework/lixiang-compat.jar"
LOGO = DEV / "media/theme/logo"

# Метка внутри dex правленого lixiang-compat.jar (поле com.carmedia.theme.LogoLoader.MARK).
MARK = b"carmedia-r70-theme-logo"

# Якорь: блок голосовых данных круга 60, он последний в файле и заведомо на месте.
ANCHOR = "PRODUCT_COPY_FILES += $(foreach f,$(shell find $(LIXIANG_DIR)/etc/voice -type f 2>/dev/null),\\"

MK_BLOCK = """
# carmedia (круг 70): готовые значки приложений из дампа машины, 770 файлов, 5,0 МБ.
# Их читает ThemeManager (см. com.carmedia.theme.LogoLoader в lixiang-compat.jar) по путям вида
# /system/media/theme/logo/<ключ>_<dark|light>_<форма>[_<кузов>].png. Без них три ярлыка нижнего
# бара (круговой обзор, карта, настройки) рисуются заглушкой с восклицательным знаком, а в строке
# Recent apps лаунчера у всех плиток один и тот же default_recent.
PRODUCT_COPY_FILES += $(foreach f,$(shell find $(LIXIANG_DIR)/media/theme/logo -type f 2>/dev/null),\\
    $(f):$(TARGET_COPY_OUT_SYSTEM)/media/theme/logo/$(patsubst $(LIXIANG_DIR)/media/theme/logo/%,%,$(f)))
"""


def fail(msg):
    print(f"ОШИБКА: {msg}")
    sys.exit(1)


def main():
    if not MK.exists():
        fail(f"не нахожу {MK}")

    if not JAR.exists():
        fail(f"нет {JAR}")
    if MARK not in JAR.read_bytes():
        fail(
            f"в {JAR} нет метки {MARK.decode()}: там лежит СТАРЫЙ lixiang-compat.jar с пустой "
            "заглушкой ThemeManager.getPackageLogoBitmap. Залей правленый jar круга 70 "
            "(в нём класс com.carmedia.theme.LogoLoader), иначе значки останутся заглушками."
        )

    if not LOGO.is_dir():
        fail(f"нет каталога {LOGO} — залей 770 PNG из дампа машины (system/media/theme/logo)")
    pngs = [p for p in LOGO.iterdir() if p.is_file() and p.suffix == ".png"]
    junk = [p.name for p in LOGO.iterdir() if p.name.startswith("._")]
    if junk:
        fail(f"в {LOGO} лежит мусор macOS ({len(junk)} файлов, например {junk[0]}), удали: find {LOGO} -name '._*' -delete")
    if len(pngs) < 700:
        fail(f"в {LOGO} всего {len(pngs)} png, ожидалось 770 — залилось не всё")

    mk = MK.read_text(encoding="utf-8")
    if "media/theme/logo" in mk:
        print("carmedia_car_arm64.mk: значки тем уже прописаны, пропускаю")
    else:
        if ANCHOR not in mk:
            fail("в carmedia_car_arm64.mk не нашёл якорь (блок PRODUCT_COPY_FILES с etc/voice)")
        mk = mk.rstrip("\n") + "\n" + MK_BLOCK
        MK.write_text(mk, encoding="utf-8")
        print("carmedia_car_arm64.mk: добавлено копирование /system/media/theme/logo")

    print(f"\nкруг 70: правка применена (jar с меткой на месте, png в дереве: {len(pngs)})")


if __name__ == "__main__":
    main()
