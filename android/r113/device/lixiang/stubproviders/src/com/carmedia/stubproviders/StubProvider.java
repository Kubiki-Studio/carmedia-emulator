package com.carmedia.stubproviders;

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
        VI.put("vin_code", prop("persist.sys.vehicle.vin", ""));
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
