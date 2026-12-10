package com.carmedia.limesh.app;

import android.car.Car;
import android.car.VehicleAreaSeat;
import android.car.VehiclePropertyIds;
import android.car.hardware.CarPropertyConfig;
import android.car.hardware.CarPropertyValue;
import android.car.hardware.property.CarPropertyManager;
import android.content.Context;
import android.os.Handler;
import android.os.HandlerThread;

import com.carmedia.limesh.Log;
import com.carmedia.limesh.VssStore;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Тянет данные из VHAL (в эмуляторе туда пишет панель Extended Controls) и кладёт их
 * в сигналы VSS, которые читает оболочка Lixiang.
 */
class VhalBridge {

    private final Context ctx;
    private final VssStore store;
    private final List<Rule> rules = new ArrayList<Rule>();
    private final Map<Integer, Rule> byProp = new HashMap<Integer, Rule>();

    private Car car;
    private CarPropertyManager props;
    private HandlerThread thread;
    private Handler handler;
    private volatile boolean stopped;
    /** Что мы сами в последний раз положили в статусное свойство: дешёвая замена чтению машины. */
    private final Map<Integer, String> echoed = new java.util.concurrent.ConcurrentHashMap<Integer, String>();
    private float batteryCapacityWh;

    interface Conv { String convert(Object raw, int areaId); }

    /**
     * Обратная сторона: оболочка читает вендорные свойства машины напрямую из VHAL
     * (см. VehiclePropertyWrapper в LiSystemUI). В эмуляторе их некому заполнять,
     * поэтому пишем туда значения из хранилища сами.
     */
    private static final Map<String, Integer> WRITES = new java.util.LinkedHashMap<String, Integer>();
    static {
        WRITES.put("Vehicle.AmbientAirTemperature", Integer.valueOf(1633684061));                       // DspOtsdTemp
        WRITES.put("Vehicle.MSG.MSG_SOCDsp", Integer.valueOf(1094714306));                              // SOCDsp
        WRITES.put("Vehicle.Cabin.CLTC.MileageFinalResult", Integer.valueOf(1631586249));               // EVCLTCMileage
        WRITES.put("Vehicle.Cabin.CLTC.MileageFinalResultFuel", Integer.valueOf(1631586250));           // FuelCLTCMileage
        WRITES.put("Vehicle.VehInfo.CarCenter.BasicState.FuelLevelPos", Integer.valueOf(1094713886));   // FuelLvlCalcnPos
        WRITES.put("Vehicle.VehInfo.CarControl.VehicleBody.VehicleGearShift", Integer.valueOf(1094715383)); // ActuGearShiftPos
    }

    /** Значения, которые ставим один раз при старте, чтобы оболочка считала машину живой. */
    private static final int[][] STARTUP = {
        { 1094713890, 1 },    // ReadySta: готова к движению
        { 1631587176, 1 },    // VehicleModeSts
        { 1631587168, 1 },    // HUModeSts
        { 1094713422, 1 },    // LowVolPwrMd
    };


    /**
     * Оболочка нажимает кнопку и пишет «запросное» свойство (…Req), а показывает «статусное»
     * (…Sts), которое в машине возвращает ЭБУ. В эмуляторе ЭБУ нет, поэтому подтверждения не
     * приходит: панель климата ждёт его не дольше секунды (VehicleAcKeyEventProxy.TimeoutTask)
     * и откатывает кнопку обратно. Замыкаем петлю сами.
     *
     * Значения запроса и статуса почти нигде не совпадают. Соответствие снято из initLinkValue()
     * наследников com.lixiang.car.carcontrol.func.proxy.BaseFuncProcessor в CarControlService.apk:
     * linkFuncToProperty задаёт «функция -> запрос», linkPropertyToFunc задаёт «статус -> функция»,
     * склейка двух таблиц и даёт перевод, который здесь записан. Значение, которого в переводе нет,
     * в статус класть НЕЛЬЗЯ: оболочка не найдёт его среди своих и покажет функцию неизвестной.
     */
    private static final class Echo {
        /** Куда класть подтверждение. Обычно одно свойство, у обогрева зеркал два: оболочка
         *  считает функцию неизвестной, пока левый и правый статусы не равны между собой. */
        final int[] sts;
        /** Значение запроса -> значение статуса. null означает «копировать дословно»
         *  (так у скорости вентилятора и у температур, они идут один в один). */
        final Map<Integer, Integer> map;
        Echo(int[] sts, Map<Integer, Integer> map) { this.sts = sts; this.map = map; }
    }

    private static Map<Integer, Integer> vals(int... pairs) {
        Map<Integer, Integer> m = new java.util.LinkedHashMap<Integer, Integer>();
        for (int i = 0; i + 1 < pairs.length; i += 2) m.put(Integer.valueOf(pairs[i]), Integer.valueOf(pairs[i + 1]));
        return m;
    }

    private static final Map<Integer, Echo> ECHO = new java.util.LinkedHashMap<Integer, Echo>();

    private static void echo(int req, int sts) {
        ECHO.put(Integer.valueOf(req), new Echo(new int[] { sts }, null));
    }

    private static void echo(int req, int sts, Map<Integer, Integer> map) {
        ECHO.put(Integer.valueOf(req), new Echo(new int[] { sts }, map));
    }

    private static void echo2(int req, int stsA, int stsB, Map<Integer, Integer> map) {
        ECHO.put(Integer.valueOf(req), new Echo(new int[] { stsA, stsB }, map));
    }

    static {
        // питание климата, AUTO, A/C, SYNC
        echo(1094715844, 1631586883, vals(1, 1, 2, 0));   // HuFrtACSwReq -> ACSwSts
        echo(1094715841, 1631586889, vals(1, 1, 2, 0));   // HuFrtACAUTOSwReq -> FrtACAUTOSwSts
        echo(1631587046, 1631586891, vals(1, 1, 2, 0));   // ACACSwReq -> ACACSwSts
        echo(1631587039, 1631586892, vals(1, 1, 2, 0));   // SYNCSwReq -> SYNCSwSts
        // вентилятор и температуры идут дословно
        echo(1631587041, 1631586885);                     // FrtACBlwrGearManuReq -> FrtACBlwrGearManuSts
        echo(1631587051, 1631586886);                     // RrACBlwrGearManuReq -> RrACBlwrGearManuSts
        echo(1096812994, 1633684039);                     // HuFrtACLeftSetTempReq -> FrtACLeftSetTempSts
        echo(1633684196, 1633684040);                     // FrtACRightSetTempReq -> FrtACRightSetTempSts
        // направления обдува и рециркуляция
        echo(1631587037, 1631586884, vals(1, 0, 2, 1, 3, 2, 4, 3, 5, 4, 6, 5, 7, 6)); // FrtACAirOtltModeReq
        echo(1631587038, 1631586897, vals(1, 0, 2, 1, 3, 2));   // RrACAirOtltModeReq
        echo(1631587040, 1631586890, vals(1, 0, 2, 1, 3, 2));   // ACAirIntkModeReq -> ACAirIntkModeSts
        // режимы
        echo(1094716840, 1631587018, vals(1, 1, 2, 0));   // MaxColdReq -> MaxColdSts
        echo(1094717328, 1631587019, vals(1, 1, 2, 0));   // MaxHotReq -> MaxHotSts
        echo(1631587918, 1631587917, vals(1, 0, 2, 1));   // ECOACSwReq -> ECOACSwSts
        echo(1631587050, 1631586906, vals(1, 1, 2, 0));   // PM2_5PurifySwReq -> PM2_5PurifySwSts
        echo(1094715836, 1631586894, vals(1, 1, 2, 0));   // AcDefrostReq -> AcDefrostSts
        echo(1094715859, 1631587204, vals(1, 1, 2, 0));   // обогрев заднего стекла
        echo2(1094715858, 1631587228, 1631587229, vals(1, 1, 2, 0)); // обогрев зеркал: два статуса
        echo(1094715857, 1631586896, vals(1, 1, 2, 0));
        echo(1094715855, 1631586901, vals(1, 1, 2, 0));
        // подогрев и вентиляция сидений: команда на единицу больше статуса
        echo(1094715837, 1631586462, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715838, 1631586459, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715839, 1631586498, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715840, 1631586495, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715860, 1631586536, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715861, 1631586533, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715862, 1631587546, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715864, 1631586582, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715865, 1631586579, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715866, 1631587397, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715868, 1631587541, vals(1, 0, 2, 1, 3, 2, 4, 3));
        echo(1094715870, 1631587398, vals(1, 0, 2, 1, 3, 2, 4, 3));
        // прочее
        echo(557843458, 557846587, vals(0, 0, 1, 1));
        echo(1631587669, 1631587668, vals(1, 0, 2, 1));   // автоподогрев руля, статус перевёрнут
        echo(1631587056, 1631587023);                     // VentSWReq -> VentSWSts
        echo(1631588428, 1631588425);                     // SmrtEngySwReq -> SmrtEngySwSts
        echo(1900023811, 1900023812);                     // HuIpcMuteSonarReq -> ...State
        echo(1631586264, 1094714093);                     // DrvMdSwReq -> ActuDrvMdSw
    }

    // carmedia (круг 75): свет снаружи. Один запрос раскладывается на несколько статусов ламп
    // с разными переводами, поэтому это не ECHO, а своя карта. Запрос и значения сняты из
    // CarControlService.apk, CarLightSignalPresenter.setOutLightLevel / setRearFogLightLevel.
    // Статусы ламп читает рендерер модели com.lixiang.eid (VehiclePropertyUtils.updateVehicleModelState).
    private static final class Fan {
        final int sts;
        final Map<Integer, Integer> map;
        Fan(int sts, Map<Integer, Integer> map) { this.sts = sts; this.map = map; }
    }

    private static final Map<Integer, List<Fan>> FAN = new java.util.LinkedHashMap<Integer, List<Fan>>();

    private static void fan(int req, int sts, Map<Integer, Integer> map) {
        List<Fan> list = FAN.get(Integer.valueOf(req));
        if (list == null) {
            list = new ArrayList<Fan>();
            FAN.put(Integer.valueOf(req), list);
        }
        list.add(new Fan(sts, map));
    }

    static {
        // ExteriorLightControl_SRV_ExteriorLightReq 0x614009df: 1 Auto, 2 Off, 3 габариты, 4 ближний.
        // Auto считаем днём: модель eid всегда в дневном режиме, и так Auto выглядит как после старта.
        fan(0x614009df, 0x614006f0, vals(1, 0, 2, 0, 3, 1, 4, 1)); // -> PositionIndicator (габариты)
        fan(0x614009df, 0x6140070a, vals(1, 0, 2, 0, 3, 0, 4, 1)); // -> LLowBeamDrvSts (ближний)
        fan(0x614009df, 0x614006ee, vals(1, 0, 2, 0, 3, 0, 4, 1)); // -> LowBeamIndicator (значок в баре)
        // ExteriorLightControl_SRV_RearFogReq 0x614009e0: 1 вкл, 2 выкл.
        fan(0x614009e0, 0x614006f1, vals(1, 1, 2, 0));             // -> RearFogIndicator
    }

    private static final class Rule {
        final int prop;
        final String[] paths;
        final Conv conv;
        Rule(int prop, Conv conv, String... paths) { this.prop = prop; this.conv = conv; this.paths = paths; }
    }

    VhalBridge(Context ctx, VssStore store) {
        this.ctx = ctx;
        this.store = store;
        buildRules();
    }

    // ---------- таблица соответствий VHAL → VSS ----------

    private void buildRules() {
        // скорость, м/с → км/ч
        add(VehiclePropertyIds.PERF_VEHICLE_SPEED, (v, a) -> num(Math.abs(f(v)) * 3.6f, 0),
                "Vehicle.XCU.VehSpd");
        // общий пробег, км
        add(VehiclePropertyIds.PERF_ODOMETER, (v, a) -> num(f(v), 1),
                "Vehicle.Cabin.TotalOdometer");
        // наружная температура
        add(VehiclePropertyIds.ENV_OUTSIDE_TEMPERATURE, (v, a) -> num(f(v), 1),
                "Vehicle.AmbientAirTemperature", "Vehicle.Master.Weather.WeatherInfo.Temperature");
        // передача
        add(VehiclePropertyIds.GEAR_SELECTION, (v, a) -> gear(i(v)),
                "Vehicle.VehInfo.CarControl.VehicleBody.VehicleGearShift");
        // запас хода: сигнал в метрах и карточка в километрах
        add(VehiclePropertyIds.RANGE_REMAINING, null);
        // уровень тяговой батареи: Вт·ч → проценты, если знаем ёмкость
        add(VehiclePropertyIds.EV_BATTERY_LEVEL, (v, a) -> {
            float wh = f(v);
            if (batteryCapacityWh > 0) return num(Math.max(0, Math.min(100, wh / batteryCapacityWh * 100f)), 0);
            return num(wh, 0);
        }, "Vehicle.MSG.MSG_SOCDsp", "Vehicle.VehInfo.CarCenter.BasicState.PowerPercent");
        // топливо
        add(VehiclePropertyIds.FUEL_LEVEL, (v, a) -> num(f(v), 0),
                "Vehicle.VehInfo.CarCenter.BasicState.FuelLevelPos");
        // состояние питания
        add(VehiclePropertyIds.IGNITION_STATE, (v, a) -> String.valueOf(i(v)),
                "Vehicle.Soc.PowerManager.PowerState");
        // климат
        add(VehiclePropertyIds.HVAC_TEMPERATURE_SET, (v, a) -> num(f(v), 1),
                "Vehicle.Cabin.AC.SetTemp");
        add(VehiclePropertyIds.HVAC_TEMPERATURE_CURRENT, (v, a) -> num(f(v), 1),
                "Vehicle.Cabin.AC.IndoorTemp", "Vehicle.Cabin.AC.FrtACIncarTemp");
        add(VehiclePropertyIds.HVAC_POWER_ON, (v, a) -> String.valueOf(b(v) ? 1 : 0),
                "Vehicle.Cabin.AC.FOffStatus");
        add(VehiclePropertyIds.HVAC_AUTO_ON, (v, a) -> String.valueOf(b(v) ? 1 : 0),
                "Vehicle.Cabin.AC.AutoStatus");
        // двери, замки и окна разложены по зонам отдельно
        add(VehiclePropertyIds.DOOR_POS, null);
        add(VehiclePropertyIds.DOOR_LOCK, null);
        add(VehiclePropertyIds.WINDOW_POS, null);
    }

    private void add(int prop, Conv conv, String... paths) {
        Rule r = new Rule(prop, conv, paths);
        rules.add(r);
        byProp.put(Integer.valueOf(prop), r);
    }

    // ---------- жизненный цикл ----------

    void start() {
        thread = new HandlerThread("limesh-vhal");
        thread.start();
        handler = new Handler(thread.getLooper());
        handler.post(new Runnable() { public void run() { connect(0); } });
    }

    void stop() {
        stopped = true;
        try { if (car != null) car.disconnect(); } catch (Throwable ignored) {}
        if (thread != null) thread.quitSafely();
    }

    private void connect(final int attempt) {
        if (stopped) return;
        try {
            car = Car.createCar(ctx);
            if (car == null) throw new IllegalStateException("Car.createCar вернул null");
            props = (CarPropertyManager) car.getCarManager(Car.PROPERTY_SERVICE);
            if (props == null) throw new IllegalStateException("нет CarPropertyManager");
            subscribe();
            Log.i("мост VHAL подключён");
        } catch (Throwable t) {
            long delay = Math.min(30000, 2000L * (attempt + 1));
            Log.w("VHAL недоступен (" + t + "), повтор через " + delay + " мс");
            handler.postDelayed(new Runnable() { public void run() { connect(attempt + 1); } }, delay);
        }
    }

    /** Записать значение сигнала в вендорное свойство, тип берём из конфигурации. */
    private void write(int prop, String value) {
        try {
            CarPropertyConfig<?> cfg = configOf(prop);
            if (cfg == null) { Log.w("VHAL: пропускаю 0x" + Integer.toHexString(prop) + ", нет конфигурации"); return; }
            Class<?> type = cfg.getPropertyType();
            Log.i("VHAL: пишу 0x" + Integer.toHexString(prop) + " (" + type.getSimpleName() + ") = " + value);
            int area = 0;
            int[] areas = cfg.getAreaIds();
            if (areas != null && areas.length > 0) area = areas[0];
            if (type == Float.class) {
                props.setFloatProperty(prop, area, Float.parseFloat(value));
            } else if (type == Integer.class) {
                props.setIntProperty(prop, area, (int) Math.round(Double.parseDouble(value)));
            } else if (type == Boolean.class) {
                props.setBooleanProperty(prop, area, !"0".equals(value) && !"false".equalsIgnoreCase(value));
            } else {
                return;
            }
            if (Log.level <= Log.DEBUG) Log.d("VHAL записал 0x" + Integer.toHexString(prop) + " = " + value);
        } catch (Throwable t) {
            Log.w("не смог записать 0x" + Integer.toHexString(prop) + ": " + t);
        }
    }

    /**
     * Запись по просьбе снаружи (ControlReceiver). Возвращаемся сразу, не дожидаясь машины:
     * onReceive выполняется на главном потоке приложения, а write() внутри зовёт
     * props.setIntProperty, то есть синхронный binder в CarPropertyService. Пока служба занята,
     * этот вызов не возвращается, и рассылка отваливается по таймауту в минуту (так висел
     * car-ctl.py preset). Кладём работу на свой поток.
     */
    boolean writeExternal(final int prop, final String value) {
        if (props == null || handler == null) return false;
        return handler.post(new Runnable() {
            public void run() { write(prop, value); }
        });
    }

    /** То же самое, но с любого чужого потока: рассылки хранилища, доставки событий свойств. */
    private void writeAsync(final int prop, final String value) {
        if (props == null || handler == null) return;
        handler.post(new Runnable() {
            public void run() { write(prop, value); }
        });
    }

    private void startWriting() {
        for (int[] pair : STARTUP) write(pair[0], String.valueOf(pair[1]));
        for (Map.Entry<String, Integer> e : WRITES.entrySet()) {
            String v = store.get(e.getKey());
            if (v == null || v.length() == 0) continue;
            String out = gearAware(e.getKey(), v);
            if (out == null) continue;  // carmedia (круг 85): неизвестную передачу не пишем
            write(e.getValue().intValue(), out);
            Integer also = WRITES_ALSO.get(e.getKey());
            if (also != null) write(also.intValue(), out);
        }
        store.subscribeAll(new VssStore.Listener() {
            public void onChanged(String path, String value, double ts) {
                Integer prop = WRITES.get(path);
                if (prop == null) return;
                String out = gearAware(path, value);
                if (out == null) return;  // carmedia (круг 85)
                writeAsync(prop.intValue(), out);
                Integer also = WRITES_ALSO.get(path);
                if (also != null) writeAsync(also.intValue(), out);
            }
        });
        Log.i("VHAL: пишу вендорные свойства оболочки, всего " + WRITES.size());
    }

    /** Передача приходит буквой, а свойство числовое. */
    // carmedia (круг 85): коды передачи Lixiang, как их читает карточка com.lixiang.eid
    // (VehicleState$GearShiftPosState): 0 начальное, 1 R, 2 N, 3 D, 4 P, 5 P мигает.
    // Раньше буквы переводились в чужую кодировку, а 0 и прочее писалось как есть, и карточка
    // показывала "- -". Неизвестное значение теперь не пишем вовсе (null).
    private static String gearAware(String path, String value) {
        if (!path.endsWith("VehicleGearShift")) return value;
        String v = value.trim().toUpperCase();
        if (v.equals("R")) return "1";
        if (v.equals("N")) return "2";
        if (v.equals("D")) return "3";
        if (v.equals("P")) return "4";
        if (v.equals("1") || v.equals("2") || v.equals("3") || v.equals("4") || v.equals("5")) return v;
        return null;
    }

    /** carmedia (круг 85): вторая копия свойства для пути, передачу карточка читает из двух мест. */
    private static final Map<String, Integer> WRITES_ALSO = new java.util.HashMap<String, Integer>();
    static {
        WRITES_ALSO.put("Vehicle.VehInfo.CarControl.VehicleBody.VehicleGearShift",
                Integer.valueOf(1631586231)); // 0x614007b7 VehicleStatus_MSG_ActuGearShiftPos
    }

    private void subscribe() {
        try {
            CarPropertyValue<?> cap = props.getProperty(VehiclePropertyIds.INFO_EV_BATTERY_CAPACITY, 0);
            if (cap != null) batteryCapacityWh = f(cap.getValue());
        } catch (Throwable ignored) {}

        CarPropertyManager.CarPropertyEventCallback cb = new CarPropertyManager.CarPropertyEventCallback() {
            public void onChangeEvent(CarPropertyValue value) { apply(value); }
            public void onErrorEvent(int propId, int zone) {
                Log.w("VHAL ошибка свойства " + name(propId) + " зона " + zone);
            }
        };

        int ok = 0;
        for (Rule r : rules) {
            try {
                if (!props.isPropertyAvailable(r.prop, 0) && configOf(r.prop) == null) continue;
                props.registerCallback(cb, r.prop, CarPropertyManager.SENSOR_RATE_ONCHANGE);
                ok++;
                readInitial(r);
            } catch (Throwable t) {
                Log.w("не подписался на " + name(r.prop) + ": " + t);
            }
        }
        Log.i("подписан на свойств VHAL: " + ok + " из " + rules.size());
        subscribeEcho();
        startWriting();
        applyPreset(); // CARMEDIA (круг 81)
    }

    /**
     * Пресет VHAL (круг 81): раньше эти же 37 свойств выставлял только car-ctl.py preset
     * с хоста (adb broadcast VHALSET, по одному на каждую строку tools/preset-driving.tsv).
     * Здесь тот же tsv лежит в образе (assets/vhal-preset.tsv -> /system/etc/limesh/) и
     * применяется САМ, один раз, сразу после подключения к Car. Мы уже на потоке
     * limesh-vhal (connect() запущен через handler.post в start()), поэтому пишем через
     * write(prop, value) напрямую, как и соседняя таблица STARTUP - лишний handler.post
     * не нужен, свой поток уже есть, главный поток приложения не трогаем.
     *
     * Второй путь, /data/limesh/vhal-preset.tsv, для ручной правки с хоста без пересборки
     * образа (та же идея, что у /data/limesh/seed.json в VssStore.SEED_PATHS) - если он
     * есть, применяется ПОСЛЕ системного и может переопределить его построчно.
     *
     * screen.sh data и car-ctl.py preset с хоста от этого не ломаются: они шлют те же
     * broadcast VHALSET на те же свойства, write(prop, value) идемпотентен.
     */
    private static final String[] VHAL_PRESET_PATHS = {
        "/system/etc/limesh/vhal-preset.tsv",
        "/data/limesh/vhal-preset.tsv",
    };

    private void applyPreset() {
        int files = 0, applied = 0;
        for (String p : VHAL_PRESET_PATHS) {
            java.io.File f = new java.io.File(p);
            if (!f.isFile()) continue;
            files++;
            applied += applyPresetFile(f);
        }
        if (files == 0) {
            Log.w("VHAL: файла пресета не нашёл ни по одному из " + VHAL_PRESET_PATHS.length + " путей");
            return;
        }
        Log.i("VHAL: пресет применён, свойств выставлено " + applied);
    }

    private int applyPresetFile(java.io.File f) {
        int n = 0;
        java.io.BufferedReader r = null;
        try {
            r = new java.io.BufferedReader(new java.io.InputStreamReader(
                    new java.io.FileInputStream(f), "UTF-8"));
            String line;
            while ((line = r.readLine()) != null) {
                line = line.trim();
                if (line.length() == 0 || line.startsWith("#")) continue;
                String[] parts = line.split("\t");
                if (parts.length < 2) continue;
                String token = parts[0].trim();
                String value = parts[1].trim();
                try {
                    int prop = token.toLowerCase(java.util.Locale.ROOT).startsWith("0x")
                            ? (int) Long.parseLong(token.substring(2), 16)
                            : Integer.parseInt(token);
                    write(prop, value);
                    n++;
                } catch (NumberFormatException e) {
                    Log.w("VHAL: не понял строку пресета «" + line + "» в " + f);
                }
            }
        } catch (Throwable t) {
            Log.e("не смог прочитать пресет " + f, t);
        } finally {
            if (r != null) { try { r.close(); } catch (java.io.IOException ignored) {} }
        }
        return n;
    }


    /** Подписка на запросные свойства: отражаем запись в парное статусное с переводом значения. */
    private void subscribeEcho() {
        CarPropertyManager.CarPropertyEventCallback cb = new CarPropertyManager.CarPropertyEventCallback() {
            public void onChangeEvent(CarPropertyValue value) {
                Echo e = ECHO.get(Integer.valueOf(value.getPropertyId()));
                if (e == null) return;
                Object raw = value.getValue();
                if (raw == null) return;
                String out;
                if (e.map == null) {
                    out = (raw instanceof Boolean)
                            ? (((Boolean) raw).booleanValue() ? "1" : "0") : String.valueOf(raw);
                } else {
                    int req;
                    if (raw instanceof Boolean) {
                        req = ((Boolean) raw).booleanValue() ? 1 : 0;
                    } else if (raw instanceof Number) {
                        req = (int) Math.round(((Number) raw).doubleValue());
                    } else {
                        try { req = (int) Math.round(Double.parseDouble(String.valueOf(raw))); }
                        catch (Throwable t) { return; }
                    }
                    Integer to = e.map.get(Integer.valueOf(req));
                    // Значения, которого нет в переводе, в статус класть нельзя: оболочка не найдёт
                    // его среди своих и покажет функцию неизвестной, а кнопку откатит.
                    if (to == null) return;
                    out = String.valueOf(to.intValue());
                }
                for (int i = 0; i < e.sts.length; i++) {
                    int target = e.sts[i];
                    // Статус уже такой — молчим, иначе оболочка и машина уходят в переписку по кругу.
                    if (out.equals(echoed.put(Integer.valueOf(target), out))) continue;
                    Log.i("VHAL: запрос 0x" + Integer.toHexString(value.getPropertyId())
                            + " -> статус 0x" + Integer.toHexString(target) + " = " + out);
                    writeAsync(target, out);
                }
            }
            public void onErrorEvent(int propId, int zone) { }
        };
        int ok = 0;
        for (Map.Entry<Integer, Echo> e : ECHO.entrySet()) {
            int req = e.getKey().intValue();
            try {
                if (configOf(req) == null) continue;
                boolean anySts = false;
                for (int s : e.getValue().sts) if (configOf(s) != null) anySts = true;
                if (!anySts) continue;
                props.registerCallback(cb, req, CarPropertyManager.SENSOR_RATE_ONCHANGE);
                ok++;
            } catch (Throwable t) {
                Log.w("не подписался на запрос 0x" + Integer.toHexString(req) + ": " + t);
            }
        }
        Log.i("VHAL: замкнул запрос->статус, пар: " + ok + " из " + ECHO.size());
        subscribeFan(); // carmedia (круг 75)
    }

    /** carmedia (круг 75): запрос света -> несколько статусов ламп, у каждого свой перевод. */
    private void subscribeFan() {
        CarPropertyManager.CarPropertyEventCallback cb = new CarPropertyManager.CarPropertyEventCallback() {
            public void onChangeEvent(CarPropertyValue value) {
                List<Fan> list = FAN.get(Integer.valueOf(value.getPropertyId()));
                if (list == null) return;
                Object raw = value.getValue();
                if (raw == null) return;
                int req;
                if (raw instanceof Boolean) {
                    req = ((Boolean) raw).booleanValue() ? 1 : 0;
                } else if (raw instanceof Number) {
                    req = (int) Math.round(((Number) raw).doubleValue());
                } else {
                    try { req = (int) Math.round(Double.parseDouble(String.valueOf(raw))); }
                    catch (Throwable t) { return; }
                }
                for (Fan f : list) {
                    Integer to = f.map.get(Integer.valueOf(req));
                    // Значения нет в переводе (например 0 сразу после загрузки) -> статус не трогаем.
                    if (to == null) continue;
                    String out = String.valueOf(to.intValue());
                    if (out.equals(echoed.put(Integer.valueOf(f.sts), out))) continue;
                    Log.i("VHAL: свет, запрос 0x" + Integer.toHexString(value.getPropertyId()) + " = " + req
                            + " -> статус 0x" + Integer.toHexString(f.sts) + " = " + out);
                    writeAsync(f.sts, out);
                }
            }
            public void onErrorEvent(int propId, int zone) { }
        };
        int ok = 0;
        for (Map.Entry<Integer, List<Fan>> e : FAN.entrySet()) {
            int req = e.getKey().intValue();
            try {
                if (configOf(req) == null) continue;
                boolean anySts = false;
                for (Fan f : e.getValue()) if (configOf(f.sts) != null) anySts = true;
                if (!anySts) continue;
                props.registerCallback(cb, req, CarPropertyManager.SENSOR_RATE_ONCHANGE);
                ok++;
            } catch (Throwable t) {
                Log.w("не подписался на запрос света 0x" + Integer.toHexString(req) + ": " + t);
            }
        }
        Log.i("VHAL: свет, замкнул запрос->статусы ламп, запросов: " + ok + " из " + FAN.size());
    }

    private CarPropertyConfig<?> configOf(int prop) {
        try {
            List<CarPropertyConfig> list = props.getPropertyList();
            for (CarPropertyConfig<?> c : list) if (c.getPropertyId() == prop) return c;
            Log.w("VHAL: свойства 0x" + Integer.toHexString(prop) + " нет в списке доступных (всего " + list.size() + ")");
        } catch (Throwable t) {
            Log.w("VHAL: не смог прочитать список свойств: " + t);
        }
        return null;
    }

    private void readInitial(Rule r) {
        try {
            CarPropertyConfig<?> cfg = configOf(r.prop);
            if (cfg == null) return;
            int[] areas = cfg.getAreaIds();
            if (areas == null || areas.length == 0) areas = new int[]{0};
            for (int area : areas) {
                CarPropertyValue<?> v = props.getProperty(r.prop, area);
                if (v != null) apply(v);
            }
        } catch (Throwable ignored) {}
    }

    private void apply(CarPropertyValue<?> value) {
        try {
            Rule r = byProp.get(Integer.valueOf(value.getPropertyId()));
            if (r == null) return;
            int area = value.getAreaId();
            Object raw = value.getValue();

            if (r.conv == null) { applyZoned(value.getPropertyId(), area, raw); return; }
            String v = r.conv.convert(raw, area);
            if (v == null) return;
            for (String p : r.paths) store.set(p, v, true);
        } catch (Throwable t) {
            Log.e("не смог применить свойство " + value, t);
        }
    }

    /** Двери, замки и окна: раскладываем по местам салона. */
    private void applyZoned(int prop, int area, Object raw) {
        if (prop == VehiclePropertyIds.RANGE_REMAINING) {
            store.set("Vehicle.Powertrain.Range", num(f(raw), 0), true);
            store.set("Vehicle.Cabin.CLTC.MileageFinalResult", num(f(raw) / 1000f, 0), true);
            store.set("Vehicle.VehInfo.CarCenter.BasicState.VehicleEndurance", num(f(raw) / 1000f, 0), true);
            return;
        }
        String door = door(area);
        if (door == null) return;
        if (prop == VehiclePropertyIds.DOOR_POS) {
            store.set("Vehicle.Body.DoorSwitchStatus." + door, i(raw) > 0 ? "1" : "0", true);
            store.set("Vehicle.Body.DoorPosition." + door, String.valueOf(i(raw)), true);
        } else if (prop == VehiclePropertyIds.DOOR_LOCK) {
            store.set("Vehicle.Body.DoorLockStatus." + door, b(raw) ? "1" : "0", true);
        } else if (prop == VehiclePropertyIds.WINDOW_POS) {
            String w = window(area);
            if (w == null) return;
            store.set("Vehicle.Body.WindowPosition." + w, String.valueOf(i(raw)), true);
            store.set("Vehicle.Body.WindowStatus." + w, i(raw) > 0 ? "1" : "0", true);
        }
    }

    /** Зона VHAL → имя двери в сигналах Lixiang. */
    private static String door(int areaId) {
        if ((areaId & VehicleAreaSeat.SEAT_ROW_1_LEFT) != 0) return "MainDoor";
        if ((areaId & VehicleAreaSeat.SEAT_ROW_1_RIGHT) != 0) return "CopilotDoor";
        if ((areaId & VehicleAreaSeat.SEAT_ROW_2_LEFT) != 0) return "BackLeftDoor";
        if ((areaId & VehicleAreaSeat.SEAT_ROW_2_RIGHT) != 0) return "BackRightDoor";
        return null;
    }

    /** Зона VHAL → имя окна. */
    private static String window(int areaId) {
        if ((areaId & VehicleAreaSeat.SEAT_ROW_1_LEFT) != 0) return "MainWindow";
        if ((areaId & VehicleAreaSeat.SEAT_ROW_1_RIGHT) != 0) return "CopilotWindow";
        if ((areaId & VehicleAreaSeat.SEAT_ROW_2_LEFT) != 0) return "BackLeftWindow";
        if ((areaId & VehicleAreaSeat.SEAT_ROW_2_RIGHT) != 0) return "BackRightWindow";
        return null;
    }

    // ---------- мелочи ----------

    private static float f(Object o) { return o instanceof Number ? ((Number) o).floatValue() : 0f; }
    private static int i(Object o) {
        if (o instanceof Number) return ((Number) o).intValue();
        if (o instanceof Boolean) return ((Boolean) o).booleanValue() ? 1 : 0;
        return 0;
    }
    private static boolean b(Object o) {
        if (o instanceof Boolean) return ((Boolean) o).booleanValue();
        return i(o) != 0;
    }

    private static String num(float v, int decimals) {
        if (decimals <= 0) return String.valueOf(Math.round(v));
        double k = Math.pow(10, decimals);
        double r = Math.round(v * k) / k;
        return String.valueOf(r);
    }

    // carmedia (круг 85): по VehicleGear 0x1 NEUTRAL, 0x2 REVERSE, 0x4 PARK, 0x8 DRIVE,
    // 0x10 и выше ступени (едем вперёд). Неизвестное -> null, apply() его пропускает.
    private static String gear(int gear) {
        switch (gear) {
            case 0x0001: return "N";
            case 0x0002: return "R";
            case 0x0004: return "P";
            case 0x0008: return "D";
            default: return gear >= 0x0010 ? "D" : null;
        }
    }

    private static String name(int prop) {
        try { return VehiclePropertyIds.toString(prop); } catch (Throwable t) { return "0x" + Integer.toHexString(prop); }
    }
}
