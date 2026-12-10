#!/usr/bin/env python3
# Круг 58. Последний известный упор рендерера трёхмерной машины.
#
# После круга 57 (библиотека DDS и VIN) ChjEid прошёл ещё дальше и падает уже здесь:
#
#   FATAL EXCEPTION
#   Process: com.lixiang.eid
#   java.lang.NoSuchMethodError: No interface method
#     setAllowSystemToStartActivity(Landroid/app/IActivityStartController;Ljava/lang/String;)V
#     in class Landroid/app/IActivityManager;
#     at com.lixiang.eid.reborn.behavior.park.AMSControlBehavior.unlockAMS(AMSControlBehavior.kt:198)
#
# Это добавка Lixiang в AOSP: приложение просит систему разрешить запуск активностей из фона и
# передаёт свой обратный вызов, которому система сообщает о запрещённых запусках.
#
# Проверяющий агент ещё в разборе трёхмерной машины предупреждал, что этот символ НЕ однострочник:
# в отличие от isAiAreaVisible (круг 53), тут нужен ещё и сам тип android.app.IActivityStartController,
# которого в нашем дереве нет вообще. Поэтому правка из трёх частей.
#
# Интерфейс разобран из framework.jar настоящей машины программой tools/DumpDiag.java:
#   Landroid/app/IActivityStartController;  DESCRIPTOR = "android.app.IActivityStartController"
#   единственный метод: onActivityStartProhibited(String, boolean, Intent) -> void
#   TRANSACTION_onActivityStartProhibited = 1
#
# Поведение заглушки: запоминать нечего, запусков из фона мы не запрещаем, поэтому метод пустой.
# Обратный вызов не дёргаем никогда: на машине он срабатывает только когда система ЗАПРЕТИЛА запуск,
# а у нас запретов нет.
#
# Новый файл .aidl подхватывается сборкой автоматически: frameworks/base/Android.bp строка 32
# содержит подстановку "core/java/**/*.aidl".

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
AIDL_NEW = ROOT / "frameworks/base/core/java/android/app/IActivityStartController.aidl"
AIDL_AM = ROOT / "frameworks/base/core/java/android/app/IActivityManager.aidl"
AMS = ROOT / "frameworks/base/services/core/java/com/android/server/am/ActivityManagerService.java"

# ВНИМАНИЕ, три грабли, на которых я споткнулся при первой попытке (четыре неудачные сборки):
#  1. У параметра-ИНТЕРФЕЙСА в AIDL направление (in/out) указывать НЕЛЬЗЯ.
#  2. AIDL требует ЯВНЫЙ import даже для типа из своего пакета. Соседи в этом же файле
#     импортируются так же: import android.app.ActivityManager; и т.д. Без импорта сборка падает
#     на "Failed to resolve", и это НЕ связано ни с кэшем сборки, ни с кодировкой.
#  3. Комментарии в .aidl держим на латинице: смешивать не стоит, файл читает отдельный разборщик.

IFACE = """/*
 * carmedia (round 58): Lixiang addition to AOSP, restored from the real head unit framework.jar.
 * Callback the system uses to report a prohibited activity start.
 * DESCRIPTOR "android.app.IActivityStartController", single method
 * onActivityStartProhibited(String, boolean, Intent), transaction 1.
 */
package android.app;

import android.content.Intent;

/** @hide */
interface IActivityStartController {
    void onActivityStartProhibited(String packageName, boolean background, in Intent intent);
}
"""

AM_IMPORT_ANCHOR = "import android.app.GrantedUriPermission;"
AM_IMPORT = "import android.app.IActivityStartController;  // carmedia (round 58)"

AM_METHOD = """
    // carmedia (round 58): Lixiang addition. ChjEid asks the system to allow background activity
    // starts and passes a callback for prohibition reports. Without this method it dies with
    // NoSuchMethodError in AMSControlBehavior.unlockAMS.
    void setAllowSystemToStartActivity(IActivityStartController controller, String packageName);
"""

# Якорь берём ВМЕСТЕ с чужой аннотацией @Override и возвращаем её на место: если вставить блок
# между аннотацией и её методом, javac скажет "Override is not a repeatable annotation type".
AMS_ANCHOR = """    @Override
    public boolean enableAppFreezer(boolean enable) {"""

AMS_METHOD = """    // carmedia (круг 58): добавка Lixiang, см. IActivityStartController.aidl. Запусков из фона мы
    // не запрещаем, поэтому разрешение выдаётся молча, а обратный вызов не дёргается никогда:
    // на машине он срабатывает только на ЗАПРЕЩЁННЫЙ запуск.
    @Override
    public void setAllowSystemToStartActivity(android.app.IActivityStartController controller,
            String packageName) {
        Slog.i(TAG, "setAllowSystemToStartActivity: " + packageName + " (carmedia: allowed)");
    }

"""


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    for p in (AIDL_AM, AMS):
        if not p.is_file():
            fail("не найден " + str(p))

    # 1. Сам интерфейс
    if AIDL_NEW.exists():
        print("IActivityStartController.aidl: уже есть, пропускаю")
    else:
        AIDL_NEW.write_text(IFACE, encoding="utf-8")
        print("IActivityStartController.aidl: создан")

    # 2. Метод в IActivityManager
    am = AIDL_AM.read_text(encoding="utf-8")
    if "setAllowSystemToStartActivity" in am:
        print("IActivityManager.aidl: метод уже есть, пропускаю")
    else:
        i = am.rstrip().rfind("}")
        if i < 0:
            fail("IActivityManager.aidl: не нашёл закрывающую скобку")
        am = am[:i] + AM_METHOD + am[i:]
        if AM_IMPORT not in am:
            if AM_IMPORT_ANCHOR not in am:
                fail("IActivityManager.aidl: не нашёл якорь для импорта")
            am = am.replace(AM_IMPORT_ANCHOR, AM_IMPORT_ANCHOR + "\n" + AM_IMPORT, 1)
        AIDL_AM.write_text(am, encoding="utf-8")
        print("IActivityManager.aidl: добавлены импорт и setAllowSystemToStartActivity")

    # 3. Пустая реализация в службе
    ams = AMS.read_text(encoding="utf-8")
    if "setAllowSystemToStartActivity" in ams:
        print("ActivityManagerService.java: реализация уже есть, пропускаю")
    else:
        if AMS_ANCHOR not in ams:
            fail("ActivityManagerService.java: не нашёл @Override + enableAppFreezer как якорь")
        ams = ams.replace(AMS_ANCHOR, AMS_METHOD + AMS_ANCHOR, 1)
        AMS.write_text(ams, encoding="utf-8")
        print("ActivityManagerService.java: добавлена пустая реализация")

    print()
    print("Проверка после сборки: в логе НЕ должно быть")
    print("  NoSuchMethodError ... setAllowSystemToStartActivity")
    print("процесс com.lixiang.eid должен наконец пережить старт целиком.")


if __name__ == "__main__":
    main()
