#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Круг 93. Левая карточка водительского экрана в раскладке 2/3 (LiSideBarFront, com.lixiang.sidebar 1.14.6).
#
# СИМПТОМ: при liui_driver_layout_mode=1 левая карточка над плеером залита ровным #282a2d
#   (скриншот r87-d0: прямоугольник [21,80]-[953,1049] без единого шва), нет машины и скорости.
#   В 3/3 первая карточка лаунчера (EidWidget) рисует светлый фон, машину и "62 km/h".
#
# ЧТО ОКАЗАЛОСЬ (разбор по коду и логу r87-boot-logcat):
#   - Это не "нет запасного вида без движка карт". И EidWidget (экран WIDGET=5), и
#     MapEidCardActivity (EidCardView, экран CARD=7) используют один и тот же layout_mini
#     из eid-sdk. Машина в 3/3 это живой рендер Unity из ChjEid (он в образе и работает:
#     TYPE_UNITY_RENDER_FIRST_FRAME_DRAWN_FINISH приходит и для screenId=5, и для screenId=7),
#     скорость это обычный TextView AdasSpeedInfoView поверх.
#   - Карточка в 2/3 в правильном режиме: MapEidCardModeManager init defaultMode=1 (EID),
#     setEidModeViewState, процесс onemap считает setSpeedInfo 62. Но на экране нет даже этого
#     TextView. Значит окно MapEidCardActivity внутри TaskView сайдбара (com.android.wm.shell.TaskView
#     из Android 12, у нас AOSP 11 с частичными заглушками TaskOrganizer) не попадает в композицию.
#     #282a2d это car_grey_900, фон, а не содержимое задачи.
#   - SurfaceView с surfaceViewID=2 (LBS_SDK_sidebar OneMapManager createMapView 933x1360) это
#     WidgetSurfaceView карточки OneMapWidget лаунчера справа (процесс сайдбара), а не MainSidePanel.
#     К левой карточке он отношения не имеет.
#
# ПРАВКА (не чиним TaskView, обходим его): в 2/3 сайдбар вместо запуска MapEidCardActivity
#   вешает в ту же рамку SideBarActivityView (933x1360, поверх дыры TaskView) вид EidWidget,
#   то есть ровно ту карточку, что работает в 3/3. Виджет берётся штатным путём плагинов
#   сайдбара: SideBarState.getModel().mBgDataModel.widgetsModel.getCustomLauncherWidgetHost(
#   ctx, "com.liauto.onemap.widget.eid.EidWidget", "com.liauto.onemap"), затем createView().
#   1) classes2.dex, SideBarActivityView.startVoiceActivity(): в ветке запуска активити
#      if (SideCard.show(this)) return;
#   2) classes2.dex, SideBarActivityView.changeToFullScreenMode() и onDetachedFromWindow():
#      SideCard.hide(this) (onRelease виджета, TaskView снова VISIBLE).
#   3) новый classes4.dex: класс com.carmedia.sidebar.SideCard (исходник sidecard/src/SideCard.java,
#      всё чужое через reflection). Прячет TaskView (INVISIBLE), создаёт виджет с задержкой 1.5 с
#      (лаунчер при 3/3 -> 2/3 зовёт у своего EidWidget onRelease -> EidSdkApplication.onTerminate,
#      это синглтон на процесс, наш экземпляр должен родиться после), зовёт onAdded(null), чтобы
#      касания в рамке остались у окна сайдбара (как у штатной "карточки поверх активити").
#      Выключатель: setprop persist.carmedia.sidecard 0, тогда запускается MapEidCardActivity.
#      Работает только на дисплее 0 (как getVoiceIntent оригинала): SideBarActivityView есть и у
#      CopilotSidePanel/RearSidePanel, их не трогаем.
#   Смали-разница: sidecard/src/smali.diff. Остальные записи apk байт-в-байт. Проверено разбором dex:
#   наборы классов/методов/полей classes2 после apktool d/b совпадают с дампом, у нашего classes2
#   добавлены ровно две ссылки SideCard.show/hide.
#
# ИДЕМПОТЕНТНОСТЬ: в apk уже наш classes2.dex и classes4.dex, ничего не делаем. Исходный classes2.dex
#   принят равным дампу машины (md5 ниже): ни один прежний круг LiSideBarFront.apk не правит,
#   apps/ получены из дампа переподписью, dex при этом не меняется. Если там что-то третье, стоп.
# ИНТЕГРАЦИЯ: android_app_import "LiSideBarFront", certificate "platform", dex_preopt выключен,
#   сборка сама переподпишет apk, подпись здесь не нужна.
# ПРОВЕРКА после сборки (liui_driver_layout_mode=1):
#   - logcat: CarMediaSideCard "show: EidWidget scheduled", через 1.5 с "create: EidWidget attached",
#     EidWidgetSideBar createView, Reborn_BaseScreen_EidWidgetView performRenderFirstFrameDrawnFinish
#     screenId=WIDGET; и НЕТ "START u0 ... MapEidCardActivity" и "SideBar_SideBarActivityView: onTaskCreated".
#   - экран: рамка [21,80]-[953,1049] больше не ровный #282a2d, а как первая карточка в 3/3
#     (светлый фон, машина, скорость или P); прозрачные поля всего MainSidePanel получают
#     штатный sidebar_background, чтобы decor crop эмулятора не показывал чёрный слой.
#   - плохой признак: после "create: EidWidget attached" пришло "Reborn_EidSdkApplication: onTerminate
#     appId=SIDE_BAR" (лаунчер отпустил свой виджет позже 1.5 с). Тогда увеличить CREATE_DELAY_MS.
#   - откат без пересборки: setprop persist.carmedia.sidecard 0 и перезапуск сайдбара.
import hashlib, os, shutil, subprocess, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("AOSP_ROOT", sys.argv[1] if len(sys.argv) > 1 else "."))
APK = ROOT / "device/carmedia/lixiang/apps/LiSideBarFront.apk"
DATA = HERE / "sidecard"
NEW_C2 = DATA / "classes2.dex"
NEW_C4 = DATA / "classes4.dex"
BACKUP = DATA / "LiSideBarFront.apk.before-sidecard"
ORIG_C2_MD5 = "16de656229ecb3d44491a5e3b5cff8eb"   # classes2.dex из дампа машины (7199708 байт)
NEW_C2_MD5 = "f804941614f6fa26b5a76662b52a31ee"    # наш, с тремя вызовами SideCard (7216328 байт)
NEW_C4_MD5 = "9353597ee568e25c06ac895059efd42c"    # SideCard + подложка и refresh Light/Dark


def md5(b):
    return hashlib.md5(b).hexdigest()


def die(msg):
    print("ОШИБКА: " + msg)
    sys.exit(1)


def main():
    c2 = NEW_C2.read_bytes()
    c4 = NEW_C4.read_bytes()
    if md5(c2) != NEW_C2_MD5:
        die("sidecard/classes2.dex не тот (md5 %s)" % md5(c2))
    if md5(c4) != NEW_C4_MD5:
        die("sidecard/classes4.dex не тот (md5 %s)" % md5(c4))
    if not APK.is_file():
        die("нет %s" % APK)
    with zipfile.ZipFile(APK) as z:
        names = z.namelist()
        cur = md5(z.read("classes2.dex"))
        cur4 = md5(z.read("classes4.dex")) if "classes4.dex" in names else None
    if cur == NEW_C2_MD5 and cur4 == NEW_C4_MD5:
        print("уже пропатчен, ничего не делаю")
        return
    if cur != ORIG_C2_MD5:
        die("в %s неизвестный classes2.dex (%s), не трогаю" % (APK, cur))
    if cur4 is not None:
        die("в %s уже есть чужой classes4.dex (%s), не трогаю" % (APK, cur4))
    if not BACKUP.exists():
        shutil.copy2(APK, BACKUP)
    tmp = APK.with_suffix(".unaligned")
    with zipfile.ZipFile(APK) as src, zipfile.ZipFile(tmp, "w") as dst:
        dex_info = None
        for info in src.infolist():
            ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            ni.compress_type = info.compress_type
            ni.external_attr = info.external_attr
            if info.filename == "classes2.dex":
                dex_info = info
                data = c2
            else:
                data = src.read(info.filename)
            dst.writestr(ni, data)
            if info.filename == "classes3.dex":
                # classes4.dex сразу за classes3.dex, с теми же атрибутами (в дампе dex лежат без сжатия)
                n4 = zipfile.ZipInfo("classes4.dex", date_time=info.date_time)
                n4.compress_type = info.compress_type
                n4.external_attr = info.external_attr
                dst.writestr(n4, c4)
        if dex_info is None:
            die("в apk нет classes2.dex")
    za = ROOT / "out/host/linux-x86/bin/zipalign"
    za = str(za) if za.exists() else shutil.which("zipalign")
    if not za:
        die("нет zipalign")
    aligned = APK.with_suffix(".aligned")
    subprocess.check_call([za, "-f", "-p", "4", str(tmp), str(aligned)])
    subprocess.check_call([za, "-c", "-p", "4", str(aligned)])
    tmp.unlink()
    with zipfile.ZipFile(aligned) as z:
        if md5(z.read("classes2.dex")) != NEW_C2_MD5 or md5(z.read("classes4.dex")) != NEW_C4_MD5:
            die("в собранном apk не наши dex")
    aligned.replace(APK)
    print("пропатчен: %s, заменён classes2.dex, добавлен classes4.dex (SideCard)" % APK)


if __name__ == "__main__":
    main()
