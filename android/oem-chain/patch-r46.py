#!/usr/bin/env python3
# carmedia: com.lixiang.os.ExtDevicesManager — внешние устройства (микрофон-донгл, VR, AR-очки).
# Настоящий класс лежит в пропатченном Lixiang framework.jar машины, у нас его не было. Без него
# падали сразу двое: com.lixiang.lass (NonSdkExtDevicesManager берёт его через getSystemService) и
# настройки машины (их android.li.compat.ExtAPI$ExtDeviceEventListener наследует внутренний
# интерфейс этого класса, и без него не грузится). Службы ext_devices в эмуляторе нет, поэтому
# методы возвращают пустые значения вместо обращения к ней.
import io, os, sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'
P = os.path.join(ROOT, 'frameworks/base/core/java/com/lixiang/os/ExtDevicesManager.java')
os.makedirs(os.path.dirname(P), exist_ok=True)
with io.open(P, 'w', encoding='utf-8') as f:
    f.write('''/*
 * carmedia: менеджер внешних устройств головы Lixiang, см. patch-r46.py.
 * Сигнатуры повторяют настоящий класс из framework.jar прошивки HU_SS2MAXF.
 */
package com.lixiang.os;

import android.content.Context;
import android.os.Bundle;
import android.util.Log;

import java.util.ArrayList;
import java.util.List;

/** @hide */
public class ExtDevicesManager {
    private static final String TAG = "ExtDevicesManager";

    /** @hide */
    public static final int DEVICE_TYPE_ALL = -1;
    /** @hide */
    public static final int DEVICE_DONGLE_MIC = 1;
    /** @hide */
    public static final int DEVICE_VR = 2;
    /** @hide */
    public static final int DEVICE_AR_GLASSES = 3;
    /** @hide */
    public static final int FLAG_SKIP_INIT_CALLBACK = 1;

    /** @hide */
    public interface ExtDeviceEventListener {
        void onEventNotify(int deviceType, int eventId, Object[] argv);
    }

    private final List<ExtDeviceEventListener> mListeners = new ArrayList<>();

    /** @hide */
    public ExtDevicesManager() {
    }

    /** @hide */
    public ExtDevicesManager(Context context) {
    }

    /** @hide */
    public String getBasicInfo(int deviceType, String key) {
        return null;
    }

    /** @hide */
    public int getProfileVersion(int deviceType) {
        return 0;
    }

    /** @hide */
    public Object getDeviceInfo(int deviceType, int prodId) {
        return null;
    }

    /** @hide */
    public int setDeviceInfo(int deviceType, int prodId, Object arg) {
        return -1;
    }

    /** @hide */
    public Object[] invokeAction(int deviceType, int actionId, Object[] argv) {
        return null;
    }

    /** @hide */
    public void registerDeviceEventListener(int deviceType, ExtDeviceEventListener listener) {
        registerDeviceEventListener(deviceType, 0, listener);
    }

    /** @hide */
    public void registerDeviceEventListener(int deviceType, int flags,
            ExtDeviceEventListener listener) {
        if (listener == null) {
            return;
        }
        synchronized (mListeners) {
            if (!mListeners.contains(listener)) {
                mListeners.add(listener);
            }
        }
        Log.i(TAG, "registerDeviceEventListener: deviceType=" + deviceType + " flags=" + flags);
    }

    /** @hide */
    public void unregisterDeviceEventListener(int deviceType, ExtDeviceEventListener listener) {
        synchronized (mListeners) {
            mListeners.remove(listener);
        }
    }

    /** @hide */
    public Object[] bundleToObjArray(Bundle bundle) {
        if (bundle == null) {
            return null;
        }
        final Object[] objs = new Object[bundle.size()];
        int i = 0;
        for (String key : bundle.keySet()) {
            objs[i++] = bundle.get(key);
        }
        return objs;
    }

    /** @hide */
    public Bundle objArrayToBundle(Object[] objs) {
        final Bundle bundle = new Bundle();
        if (objs == null) {
            return bundle;
        }
        for (int i = 0; i < objs.length; i++) {
            final Object o = objs[i];
            final String key = String.valueOf(i);
            if (o instanceof Integer) {
                bundle.putInt(key, (Integer) o);
            } else if (o instanceof Long) {
                bundle.putLong(key, (Long) o);
            } else if (o instanceof Boolean) {
                bundle.putBoolean(key, (Boolean) o);
            } else if (o instanceof Float) {
                bundle.putFloat(key, (Float) o);
            } else if (o instanceof Double) {
                bundle.putDouble(key, (Double) o);
            } else if (o instanceof String) {
                bundle.putString(key, (String) o);
            }
        }
        return bundle;
    }
}
''')
print('ExtDevicesManager.java записан')
