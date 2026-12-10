#!/usr/bin/env python3
# Круг 59. Ещё три провайдера, которых нет без родных приложений Lixiang.
#
# После круга 57 (заглушка провайдера диагностики отвечает на GET_vi) падение голосового помощника
# на "vin is empty" ушло, но он стал падать по другой причине:
#
#   FATAL EXCEPTION: DefaultDispatcher-worker-1
#   Process: com.chehejia.car.voice
#   java.lang.SecurityException: Failed to find provider com.lixiang.appstore.data.db.MainProvider
#     for user 0; expected to find a valid ContentProvider for this authority
#     at android.content.ContentResolver.registerContentObserver(ContentResolver.java:2627)
#     at com.lixiang.appstore.sdk.TaskDataObserver.registerCallback(TaskDataObserver.java:54)
#     at com.lixiang.appstore.sdk.TaskDataManager.queryAllAppInfoAsync(TaskDataManager.java:668)
#
# За 140 секунд наблюдения: 69 таких падений плюс 205 записей
# "ActivityThread: Failed to find provider info for ...".
#
# Полный список адресов, которые ищут и не находят (собран из логката круга 58):
#   com.lixiang.appstore.data.db.MainProvider  - магазин приложений, зовёт голосовой помощник
#   com.lixiang.car.helpcenter                 - справочный центр
#   car.serviceunit                            - служебный блок машины
# Самих приложений в образе нет (AppStore.apk, HelpCenter.apk есть в дампе, но не добавлены).
#
# Правка: дописать эти адреса в наш StubProvider. Он уже обслуживает провайдер диагностики и
# отдаёт пустой курсор на запрос, а на call() с методом GET_vi выдаёт сведения о машине.
# Для новых адресов достаточно пустого курсора: наблюдатель регистрируется, исключения нет.
#
# Заметка на будущее: 1,2 ГБ данных голосового движка (/vendor/etc/voice/ssai) в образе тоже нет,
# из-за чего отдельно падает процесс синтеза речи:
#   TTSDecoder: Failed to read tokens from: /vendor/etc/voice/ssai/tts/acoustic_model/tokens.txt
# Это ЗДЕСЬ НЕ ЧИНИТСЯ: только каталог tts весит 113 МБ, весь ssai 1,2 ГБ. Решение за владельцем.

import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
MANIFEST = ROOT / "device/carmedia/lixiang/stubproviders/AndroidManifest.xml"

OLD = '''        <provider android:name=".StubProvider"
            android:authorities="com.lixiang.car.diag.store.licardiaginfostore"
            android:exported="true" android:multiprocess="false" android:directBootAware="true" />'''

NEW = '''        <!-- carmedia (круг 59): адреса перечислены через точку с запятой, один провайдер обслуживает все.
             licardiaginfostore  - диагностика, отдаёт VIN и сведения о машине через call() GET_vi;
             appstore            - магазин приложений, без него голосовой помощник падает на
                                   SecurityException в TaskDataObserver.registerCallback;
             helpcenter          - справочный центр;
             car.serviceunit     - служебный блок машины. -->
        <provider android:name=".StubProvider"
            android:authorities="com.lixiang.car.diag.store.licardiaginfostore;com.lixiang.appstore.data.db.MainProvider;com.lixiang.car.helpcenter;car.serviceunit"
            android:exported="true" android:multiprocess="false" android:directBootAware="true" />'''


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not MANIFEST.is_file():
        fail("не найден " + str(MANIFEST))
    src = MANIFEST.read_text(encoding="utf-8")

    if "com.lixiang.appstore.data.db.MainProvider" in src:
        print("AndroidManifest.xml: адреса уже добавлены, пропускаю")
        return
    if OLD not in src:
        fail("AndroidManifest.xml: не нашёл объявление провайдера в ожидаемом виде")

    MANIFEST.write_text(src.replace(OLD, NEW, 1), encoding="utf-8")
    print("AndroidManifest.xml: добавлены три адреса (appstore, helpcenter, car.serviceunit)")
    print()
    print("Проверка после сборки: в логе НЕ должно быть")
    print("  SecurityException: Failed to find provider com.lixiang.appstore...")
    print("  ActivityThread: Failed to find provider info for ...")


if __name__ == "__main__":
    main()
