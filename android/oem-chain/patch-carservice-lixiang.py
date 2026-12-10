#!/usr/bin/env python3
"""Заглушки Lixiang-сервисов в AOSP CarService (круг 23+).
Клиенты головы (navi, carcontrol, carsettings, xmode) бесконечно опрашивают car_diag_service/car_power_service/work_model,
которых в AOSP CarService нет: два процесса по 96 % CPU и сотни тысяч строк лога. Родной CarService.apk Lixiang на эмуляторе
не работает (другой VHAL). Здесь: (1) ICarImpl отдаёт для этих имён «нулевой» Binder — на любой вызов отвечает
writeNoException + два int 0 (int/boolean/float → 0, String → "", Parcelable → null, list → пусто, long → 0);
(2) getCarManagerClassForFeature возвращает класс менеджера Lixiang из lixiang-compat.jar; (3) Car.constructCarManager
умеет конструктор (Context, IBinder), как у LiCarDiagManager. Идемпотентно. Запуск: python3 patch-carservice-lixiang.py /build/aosp
"""
import sys, os
root = sys.argv[1] if len(sys.argv) > 1 else '.'
def patch(rel, old, new, marker):
    p = os.path.join(root, rel); s = open(p).read()
    if marker in s: print('уже:', rel); return
    assert s.count(old) == 1, 'не найден блок в ' + rel
    open(p, 'w').write(s.replace(old, new, 1)); print('пропатчен:', rel)

CAR = 'packages/services/Car/car-lib/src/android/car/Car.java'
# менеджеры Lixiang НЕ наследуют CarManagerBase, поэтому живут в отдельной карте объектов
patch(CAR,
"""    private final HashMap<String, CarManagerBase> mServiceMap = new HashMap<>();
""",
"""    private final HashMap<String, CarManagerBase> mServiceMap = new HashMap<>();
    // CARMEDIA: менеджеры Lixiang (LiCarDiagManager, LiCarPowerManager, CarModelManager) не наследуют CarManagerBase
    private final HashMap<String, Object> mCarmediaObjects = new HashMap<>();
    private Object carmediaCreateLixiangManager(String serviceName, IBinder binder) {
        String className;
        try { className = mService.getCarManagerClassForFeature(serviceName); } catch (RemoteException e) { return null; }
        if (className == null || !className.startsWith("android.car.")) return null;
        try {
            Class<?> cls = mContext.getClassLoader().loadClass(className);
            for (Constructor<?> c : cls.getConstructors()) {
                Class<?>[] t = c.getParameterTypes();
                if (t.length == 2 && t[0] == android.content.Context.class && t[1] == IBinder.class) return c.newInstance(mContext, binder);
                if (t.length == 2 && t[0] == IBinder.class && t[1] == android.content.Context.class) return c.newInstance(binder, mContext);
                if (t.length == 5 && t[0] == Car.class && t[1] == IBinder.class && t[2] == android.content.Context.class
                        && t[3] == ICar.class && t[4] == android.os.Handler.class) return c.newInstance(this, binder, mContext, mService, mEventHandler);
            }
            Log.e(TAG_CAR, "carmedia: no known constructor for " + className);
        } catch (Exception e) {
            Log.e(TAG_CAR, "carmedia: cannot construct " + className, e);
        }
        return null;
    }
""", 'CARMEDIA: менеджеры Lixiang')
patch(CAR,
"""            manager = mServiceMap.get(serviceName);
            if (manager == null) {
                try {
                    IBinder binder = mService.getCarService(serviceName);
                    if (binder == null) {
                        Log.w(TAG_CAR, "getCarManager could not get binder for service:"
                                + serviceName);
                        return null;
                    }
                    manager = createCarManagerLocked(serviceName, binder);
""",
"""            manager = mServiceMap.get(serviceName);
            Object carmediaObj = mCarmediaObjects.get(serviceName); // CARMEDIA
            if (carmediaObj != null) {
                return carmediaObj;
            }
            if (manager == null) {
                try {
                    IBinder binder = mService.getCarService(serviceName);
                    if (binder == null) {
                        Log.w(TAG_CAR, "getCarManager could not get binder for service:"
                                + serviceName);
                        return null;
                    }
                    carmediaObj = carmediaCreateLixiangManager(serviceName, binder); // CARMEDIA
                    if (carmediaObj != null) {
                        mCarmediaObjects.put(serviceName, carmediaObj);
                        return carmediaObj;
                    }
                    manager = createCarManagerLocked(serviceName, binder);
""", 'mCarmediaObjects.get(serviceName); // CARMEDIA')

ICAR = 'packages/services/Car/service/src/com/android/car/ICarImpl.java'
patch(ICAR,
"""    @Override
    public IBinder getCarService(String serviceName) {
        if (!mFeatureController.isFeatureEnabled(serviceName)) {
""",
"""    // CARMEDIA: заглушки сервисов Lixiang, которых нет в AOSP CarService
    private static final java.util.Map<String, String> LIXIANG_MANAGERS = new java.util.HashMap<>();
    static {
        LIXIANG_MANAGERS.put("car_diag_service", "android.car.lidiag.LiCarDiagManager");
        LIXIANG_MANAGERS.put("car_power_service", "android.car.power.LiCarPowerManager");
        LIXIANG_MANAGERS.put("work_model", "android.car.model.CarModelManager");
    }
    private final java.util.Map<String, IBinder> mLixiangStubs = new java.util.HashMap<>();
    /** Binder, отвечающий на любую транзакцию «без исключения» и двумя нулями. */
    private static final class LixiangNullBinder extends android.os.Binder {
        private final String mName;
        LixiangNullBinder(String name) { mName = name; attachInterface(null, name); }
        @Override protected boolean onTransact(int code, android.os.Parcel data, android.os.Parcel reply, int flags) {
            if (code == INTERFACE_TRANSACTION) { reply.writeString(mName); return true; }
            if (code >= FIRST_CALL_TRANSACTION && code <= LAST_CALL_TRANSACTION) {
                if (reply != null) { reply.writeNoException(); reply.writeInt(0); reply.writeInt(0); }
                return true;
            }
            try { return super.onTransact(code, data, reply, flags); } catch (RemoteException e) { return false; }
        }
    }
    private synchronized IBinder getLixiangStub(String name) {
        IBinder b = mLixiangStubs.get(name);
        if (b == null) { b = new LixiangNullBinder(name); mLixiangStubs.put(name, b); }
        return b;
    }

    @Override
    public IBinder getCarService(String serviceName) {
        if (LIXIANG_MANAGERS.containsKey(serviceName)) {
            return getLixiangStub(serviceName);
        }
        if (!mFeatureController.isFeatureEnabled(serviceName)) {
""", 'CARMEDIA: заглушки сервисов Lixiang')
patch(ICAR,
"""    public String getCarManagerClassForFeature(String featureName) {
        if (mCarExperimentalFeatureServiceController == null) {
""",
"""    public String getCarManagerClassForFeature(String featureName) {
        if (LIXIANG_MANAGERS.containsKey(featureName)) { // CARMEDIA
            return LIXIANG_MANAGERS.get(featureName);
        }
        if (mCarExperimentalFeatureServiceController == null) {
""", '// CARMEDIA\n            return LIXIANG_MANAGERS')

# --- ICar.registerServiceStateListener / unregisterServiceStateListener (менеджеры Lixiang зовут их в конструкторе) ---
patch('packages/services/Car/car-lib/src/android/car/ICar.aidl',
"""    String getCarManagerClassForFeature(in String featureName) = 19;
""",
"""    String getCarManagerClassForFeature(in String featureName) = 19;
    // CARMEDIA: ICar головы Lixiang (CarModelManager, LiCarPowerManager)
    void registerServiceStateListener(in String serviceName, in ICarConnectionListener listener) = 20;
    void unregisterServiceStateListener(in String serviceName, in ICarConnectionListener listener) = 21;
""", 'CARMEDIA: ICar головы Lixiang')
patch(ICAR,
"""    @Override
    public String getCarManagerClassForFeature(String featureName) {
""",
"""    // CARMEDIA: слушатели состояния сервисов Lixiang — сервис «всегда подключён»
    @Override
    public void registerServiceStateListener(String serviceName, android.car.ICarConnectionListener listener) {
        if (listener == null) return;
        try {
            listener.onConnected();
        } catch (RemoteException e) {
            Log.w(CarLog.TAG_SERVICE, "carmedia: onConnected failed for " + serviceName);
        }
    }
    @Override
    public void unregisterServiceStateListener(String serviceName, android.car.ICarConnectionListener listener) { }

    @Override
    public String getCarManagerClassForFeature(String featureName) {
""", 'CARMEDIA: слушатели состояния сервисов Lixiang')

patch('packages/services/Car/car-lib/src/android/car/ICar.aidl',
"""package android.car;
""",
"""package android.car;

import android.car.ICarConnectionListener; // CARMEDIA
""", 'import android.car.ICarConnectionListener; // CARMEDIA')
