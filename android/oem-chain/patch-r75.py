#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Круг 75. Свет машины не доходит до трёхмерной модели: замыкаем «запрос света -> статус ламп».

СИМПТОМ (живая система, эмулятор emulator-5554, 10.09 06:21-06:31).
В нижнем баре кнопка света открывает панель «Exterior light» (OFF / габариты / ближний / Auto).
Выбор меняет только надпись в баре ("Auto lighting" / "Lighting off"), модель машины не меняется.
Лог при выборе «ближний» (дословно):

    I CarLightSignalPresenter: setOutLightLevel: level:2
    I CarPropertyHelper: setProperty:PropertyId=[1631586783:0x614009df],Value:4
    I CarLightSignalPresenter: OutLightSetting handleValueChanged: 2

а при выборе Auto запрос 0x614009df становится 1 (cmd car_service get-property-value 614009df).
Статусные свойства ламп при этом так и остаются нулями.

КТО РИСУЕТ МОДЕЛЬ И ЧТО ОН СЛУШАЕТ (по байткоду ChjEid.apk из дампа машины, classes4.dex).
Трёхмерная машина это левая карточка ЦЕНТРАЛЬНОГО экрана (окно eid_main_camera, владелец
com.lixiang.eid, dumpsys window: mDisplayId=0). На экране 2 работает com.lixiang.hud/.HudActivity
со своей плоской картинкой, это не рендерер eid.
Цепочка в eid:
  CarRepo.updateVehicleProperty(CarPropertyValue)
    -> VehiclePropertyUtils.updateVehicleModelState(RenderVehiclePropertyModel, propId, value)
    -> поля модели, которые уходят в Unity. Номера свойств заданы в
       com.chehejia.zeus.vehicle.VehicleSignals$Light (через ContactConstant/Signals):
         0x6140070a ExteriorLightInfo_MSG_LLowBeamDrvSts   -> setLowBeamOn(v==1)
         0x614006ef ExteriorLightInfo_MSG_HighBeamIndicator -> setHighBeamOn(v in [1,2]),
                    правило из assets/signals/vehicle_signal_map.json {"high_beam":{"on":[1,2]}}
         0x614006f0 ExteriorLightInfo_MSG_PositionIndicator -> setPositionIndicatorLightOn,
                    setLicenseLightOn, setCarRearRingLampOn, setCarClearanceLampOn (всё v==1)
         0x614006f1 ExteriorLightInfo_MSG_RearFogIndicator  -> setCarRearFogLampOpened(v==1)
         0x41400056 TurnLghtStsIndc     -> левый поворот при 1 и 3, правый при 2 и 3 (3 = аварийка)
         0x41400165 TurnLghtWorklndc    -> setTurnLightStatus(v)
         0x414007f9 BrkLghtCmd, 0x61400735 HighBrkLghtDrvSts, 0x41400178 RevsLghtCmd,
         0x6140072e/0x61400730 L/RTurnAstDrvSts
  Все эти свойства УЖЕ есть в матрице device/LixiangConfig.inc, и eid на них подписан
  (dumpsys car_service: "propId: 0x6140070a is registered by 1 client(s)", 0x614006ef 3 клиента,
  0x41400056 2 клиента). Проверено вживую через мост:
    am broadcast -f 0x01000000 -a com.carmedia.limesh.VHALSET --es prop 614006f0 --es value 1
  на модели загорается сквозная полоса огней (220 изменённых точек карточки против исходного
  кадра); аварийка 0x41400056=3 тоже меняет картинку.

ПРИЧИНА. Как с климатом (см. комментарий к ECHO в VhalBridge.java): оболочка пишет ЗАПРОС, а
статус ламп в машине выставляет блок кузова. У нас его нет, петля разомкнута.
Запрос и его значения сняты из CarControlService.apk (дамп машины),
com.lixiang.car.carcontrol.light.CarLightSignalPresenter:
  setOutLightLevel(level): Off(0)->2, Position(1)->3, LowBeam(2)->4, Auto(3)->1,
                           пишет setVehiclePropertyRequest(0x614009df, ...)
                           (0x614009df = ExteriorLightControl_SRV_ExteriorLightReq)
  setRearFogLightLevel(level): 1->1, иначе 2, пишет 0x614009e0 (ExteriorLightControl_SRV_RearFogReq);
                           при включении противотуманки сам переводит свет в LowBeam.
Уровень света сама служба держит в системной настройке chj_out_lamp (CarLightSignalPresenter$3,
OutLightSetting), а НЕ в статусном свойстве, поэтому наша запись статусов в петлю не вернётся.

ПОЧЕМУ НЕ В ECHO. Echo умеет «один запрос -> статусы с ОДНИМ переводом значений». Здесь один
запрос раскладывается на несколько ламп с разными переводами (габариты горят и в Position, и в
LowBeam, а ближний только в LowBeam). Менять тип Echo значит трогать 35 рабочих пар, поэтому
рядом заводится отдельная карта FAN (запрос -> список (статус, перевод)) со своей подпиской.
Правила те же, что у ECHO: запрос или все статусы без конфигурации в матрице -> пара пропускается;
значение, которого нет в переводе, в статус не кладём; повтор того же значения не пишем (общий
кэш echoed, цели у ECHO и FAN не пересекаются).

ПЕРЕВОД (запрос 0x614009df -> статусы):
   запрос              0x614006f0 габариты   0x6140070a ближний   0x614006ee индикатор ближнего
   2 Off                     0                     0                    0
   3 Position                1                     0                    0
   4 LowBeam                 1                     1                    1
   1 Auto                    0                     0                    0
Auto решено считать «днём»: сама модель eid всегда в дневном режиме (RenderVehiclePropertyModel
<init> ставит isDay=true, вызовов setDay в apk нет), а при загрузке запрос 0 и все статусы 0, то
есть Auto после правки выглядит так же, как сразу после старта. Поменять решение = одна строка.
Индикатор ближнего 0x614006ee добавлен, чтобы значок в верхнем баре совпадал с моделью
(IndicatorLampRepository на него реагирует: "add lampInfo:[LampInfo(lampId=1, flag=LOW_BEAM ...").
Дальний 0x614006ef сюда не входит: у него своя ветка управления.
Противотуманка: запрос 0x614009e0 1 -> 0x614006f1=1, 2 -> 0.

ЧЕГО ПРАВКА НЕ ДЕЛАЕТ. Поворотники и аварийка в оболочке не переключаются (в панели света их нет,
в машине это подрулевой рычаг и кнопка), их задают напрямую:
    car-ctl.py set TurnLghtStsIndc 3      (0 выкл, 1 левый, 2 правый, 3 аварийка)
Статическое значение даёт ровно горящую лампу, мигание не имитируется.

Меняется один файл: device/carmedia/lixiang/limesh/src/com/carmedia/limesh/app/VhalBridge.java.
Размер образа не меняется (несколько десятков строк Java в уже собираемом приложении).
"""

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
BRIDGE = ROOT / "device/carmedia/lixiang/limesh/src/com/carmedia/limesh/app/VhalBridge.java"

MARK = "круг 75"

# 1. Карта FAN ставится перед классом Rule (он один в файле).
ANCHOR_FAN = "    private static final class Rule {\n"

FAN_BLOCK = r'''    // carmedia (круг 75): свет снаружи. Один запрос раскладывается на несколько статусов ламп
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

'''

# 2. Подписка FAN в самом конце subscribeEcho(). Строки «subscribeEcho(); startWriting();» в
#    subscribe() не трогаем: на них стоит якорь круга 81 (applyPreset), и при повторном прогоне
#    кругов по порядку на чистом дереве наша вставка между ними сломала бы его.
OLD_CALL = ('        Log.i("VHAL: замкнул запрос->статус, пар: " + ok + " из " + ECHO.size());\n'
            '    }\n')
NEW_CALL = ('        Log.i("VHAL: замкнул запрос->статус, пар: " + ok + " из " + ECHO.size());\n'
            '        subscribeFan(); // carmedia (круг 75)\n'
            '    }\n')

# 3. Метод subscribeFan ставится перед configOf (он один в файле).
ANCHOR_METHOD = "    private CarPropertyConfig<?> configOf(int prop) {\n"

METHOD_BLOCK = r'''    /** carmedia (круг 75): запрос света -> несколько статусов ламп, у каждого свой перевод. */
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

'''


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def main():
    if not BRIDGE.is_file():
        fail("не найден " + str(BRIDGE))
    src = BRIDGE.read_text(encoding="utf-8")

    if MARK in src:
        print("VhalBridge.java: правка круга 75 уже стоит, пропускаю")
        return

    # Все якоря проверяем ДО записи, чтобы не оставить файл наполовину исправленным.
    for name, anchor in (("класс Rule", ANCHOR_FAN),
                         ("конец subscribeEcho (строка «замкнул запрос->статус»)", OLD_CALL),
                         ("метод configOf", ANCHOR_METHOD)):
        n = src.count(anchor)
        if n != 1:
            fail("VhalBridge.java: якорь «%s» найден %d раз, ожидался ровно один" % (name, n))
    for need in ("private final Map<Integer, String> echoed", "private void writeAsync(final int prop, final String value)",
                 "private static Map<Integer, Integer> vals(int... pairs)", "import java.util.ArrayList;",
                 "import java.util.List;"):
        if need not in src:
            fail("VhalBridge.java: нет ожидаемого места: " + need)

    src = src.replace(ANCHOR_FAN, FAN_BLOCK + ANCHOR_FAN, 1)
    src = src.replace(OLD_CALL, NEW_CALL, 1)
    src = src.replace(ANCHOR_METHOD, METHOD_BLOCK + ANCHOR_METHOD, 1)
    BRIDGE.write_text(src, encoding="utf-8")

    print("VhalBridge.java: добавлена карта FAN (запрос света -> статусы ламп) и её подписка")
    print()
    print("Проверка после сборки:")
    print("  adb logcat | grep 'VHAL: свет'   ->  'замкнул запрос->статусы ламп, запросов: 2 из 2'")
    print("  выбрать в панели света «ближний» -> в логе")
    print("    'VHAL: свет, запрос 0x614009df = 4 -> статус 0x6140070a = 1' (и 0x614006f0, 0x614006ee)")
    print("  cmd car_service get-property-value 614006f0  ->  int32Values: [1]")
    print("  на левой карточке центрального экрана у модели загорается сквозная полоса огней.")


if __name__ == "__main__":
    main()
