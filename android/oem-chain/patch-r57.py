#!/usr/bin/env python3
# Круг 57. VIN и сведения о машине через провайдер диагностики.
#
# Голосовой помощник падает при старте (за 7 минут наблюдения 1134 падения, все его):
#   FATAL EXCEPTION: main, Process: com.chehejia.car.voice:tts
#   java.lang.IllegalArgumentException: vin is empty
# Заодно lidownloadprovider ходит в облако с vin=no_vin, а X01_XMode пишет vehicleModel = [UNKNOWN].
#
# ПОЧЕМУ ПРАВКА КРУГА 54 НЕ ПОМОГЛА. Там был добавлен INFO_VIN в конфигурацию VHAL. Свойство
# зарегистрировалось (dumpsys car_service его показывает), но оболочка читает VIN НЕ оттуда.
# В логе виден настоящий источник: "LiCarDiagManager: callback vehicle info changed, ID=vin_code".
#
# КАК ЭТО УСТРОЕНО НА САМОМ ДЕЛЕ. Разобран android.car.jar настоящей машины
# (~/Desktop/car-inventory/car-harvest-20260907-130931/pull/system/framework/android.car.jar)
# своей программой на dexlib2 (playground/lixiang/aosp/tools/DumpDiag.java). Класс
# android.car.lidiag.LiCarDiag устроен ровно как android.provider.Settings:
#   DIAG_AUTHORITY          = "com.lixiang.car.diag.store.licardiaginfostore"
#   CALL_METHOD_GET_VI      = "GET_vi"      (плюс GET_hc, GET_DTC, SET_vi и прочие)
#   DiagTable.NAME/VALUE    = "name" / "value"
#   LiCarDiag$VI.VI_VIN     = "vin_code"
# То есть клиент зовёт ContentResolver.call(authority, "GET_vi", "vin_code", extras) и читает из
# возвращённого Bundle строку по ключу "value". Никакого курсора и никакого binder.
#
# Наш StubProvider (device/carmedia/lixiang/stubproviders) обслуживает нужные полномочия, но метод
# call() не переопределяет вовсе, поэтому ContentProvider возвращает null, а клиент видит пустоту.
#
# ЛЕЧЕНИЕ: научить заглушку отвечать на GET_vi и родственные вызовы. Значения берём из системных
# свойств образа, чтобы не держать вторую копию правды: persist.sys.vehicle.vin уже равно
# LW433B1Z9PA000001, persist.sys.vehicle.sales.area = CHN, persist.sys.vehicle.models = 2.
# Если свойство пустое, отдаём разумное значение по умолчанию.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
SP = ROOT / "device/carmedia/lixiang/stubproviders/src/com/carmedia/stubproviders/StubProvider.java"

NEW_SOURCE = '''package com.carmedia.stubproviders;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemProperties;
import android.util.Log;

import java.util.HashMap;
import java.util.Map;

/**
 * Провайдер-пустышка для полномочий Lixiang, которых нет без родного CarService.
 *
 * Курсорные запросы по-прежнему отдают пустой курсор с запрошенной проекцией. А вот вызовы call()
 * теперь обслуживаются: класс android.car.lidiag.LiCarDiag устроен как android.provider.Settings и
 * спрашивает сведения о машине методом "GET_vi" с именем ключа в аргументе, ожидая строку в Bundle
 * по ключу "value". Раньше call() не был переопределён, ContentProvider возвращал null, и оболочка
 * получала пустой VIN: голосовой помощник падал на "vin is empty", загрузчик ходил в облако с
 * vin=no_vin, а X01_XMode считал модель машины неизвестной.
 */
public class StubProvider extends ContentProvider {
    private static final String TAG = "CarMediaStub";

    /** Имена методов из android.car.lidiag.LiCarDiag. */
    private static final String CALL_GET_VI = "GET_vi";
    private static final String CALL_GET_HC = "GET_hc";
    private static final String CALL_GET_DTC = "GET_DTC";
    /** Ключ значения в ответном Bundle, LiCarDiag$DiagTable.VALUE. */
    private static final String VALUE = "value";

    /** Сведения о машине: ключи из LiCarDiag$VI. */
    private static final Map<String, String> VI = new HashMap<String, String>();
    static {
        // VI_VIN. Берём из системного свойства образа, чтобы правда была в одном месте.
        VI.put("vin_code", prop("persist.sys.vehicle.vin", "LW433B1Z9PA000001"));
        // VI_VC_SALES_AREA и VI_VC_MODELS: тем же путём.
        VI.put("sales_area", prop("persist.sys.vehicle.sales.area", "CHN"));
        VI.put("vc_models", prop("persist.sys.vehicle.models", "2"));
        VI.put("ecu_name", "HU");
        VI.put("vm_date", "2023-01-01");
    }

    private static String prop(String key, String def) {
        try {
            String v = SystemProperties.get(key, "");
            return (v != null && !v.isEmpty()) ? v : def;
        } catch (Throwable t) {
            return def;
        }
    }

    @Override public boolean onCreate() { return true; }

    @Override public Cursor query(Uri uri, String[] projection, String selection, String[] args, String sortOrder) {
        return new MatrixCursor(projection != null ? projection : new String[] {"_id"});
    }

    @Override public String getType(Uri uri) { return "vnd.android.cursor.dir/vnd.carmedia.stub"; }
    @Override public Uri insert(Uri uri, ContentValues values) { return uri; }
    @Override public int delete(Uri uri, String selection, String[] args) { return 0; }
    @Override public int update(Uri uri, ContentValues values, String selection, String[] args) { return 0; }

    @Override
    public Bundle call(String method, String arg, Bundle extras) {
        if (method == null) {
            return null;
        }
        String value = null;
        if (CALL_GET_VI.equals(method)) {
            value = VI.get(arg);
        } else if (CALL_GET_HC.equals(method) || CALL_GET_DTC.equals(method)) {
            // Счётчиков наработки и кодов неисправностей у нас нет: отдаём пустое значение, но
            // именно Bundle, а не null. Клиент отличает "нет данных" от "провайдер не ответил".
            value = "";
        } else {
            return null;
        }
        if (value == null) {
            // Ключ неизвестен: пустая строка честнее, чем null, и не роняет клиента.
            value = "";
        }
        Log.i(TAG, "call " + method + " " + arg + " -> " + value);
        Bundle out = new Bundle();
        out.putString(VALUE, value);
        return out;
    }
}
'''


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not SP.is_file():
        fail("не найден " + str(SP))
    src = SP.read_text(encoding="utf-8")

    if "CALL_GET_VI" in src:
        print("StubProvider.java: уже поправлен, пропускаю")
        return
    if "class StubProvider extends ContentProvider" not in src:
        fail("StubProvider.java: не похоже на ожидаемый файл, править не буду")

    SP.write_text(NEW_SOURCE, encoding="utf-8")
    print("StubProvider.java: добавлен call() с ответами на GET_vi / GET_hc / GET_DTC")
    print()
    print("Проверка после сборки:")
    print("  в логе НЕ должно быть 'vin is empty' и падений com.chehejia.car.voice;")
    print("  в логе должна появиться строка CarMediaStub: call GET_vi vin_code -> LW433B1Z9PA000001;")
    print("  X01_XMode не должен писать vehicleModel = [UNKNOWN].")


if __name__ == "__main__":
    main()
