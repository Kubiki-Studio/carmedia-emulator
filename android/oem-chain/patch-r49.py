#!/usr/bin/env python3
# carmedia, круг 49: снять шторм событий VHAL.
#
# Все 1204 свойства головы в LixiangConfig.inc были объявлены CONTINUOUS с minSampleRate 1.0.
# Из-за этого любая подписка приложения «по изменению» (частота 0) принудительно поднималась до
# 1 Гц: VehicleHalManager::checkSampleRate поднимает 0 до config.minSampleRate, а
# EmulatedVehicleHal::subscribe заводит на каждое такое свойство запись в общем RecurrentTimer.
# Раз в секунду таймер переотдавал всем подписчикам НЕИЗМЕНИВШИЕСЯ значения: у настроек машины
# 369 подписок, и одно событие разворачивалось примерно в двадцать строк лога и десяток
# binder-вызовов по цепочке оболочки. Замер: 489 событий за четыре секунды, 12 048 строк лога.
#
# Правки:
#  1) все свойства головы переводим в ON_CHANGE, частоты обнуляем — таймер для них вообще не
#     регистрируется, начальное значение приложение всё равно получает от
#     CarPropertyService.getAndDispatchPropertyInitValue;
#  2) событие на запись шлём только при реальном изменении значения: VehiclePropertyStore
#     возвращает true и для записи байт в байт того же самого, поэтому вторая половина шторма
#     шла с пути записи.
import io, os, re, sys, shutil
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'
VH = os.path.join(ROOT, 'hardware/interfaces/automotive/vehicle/2.0/default/impl/vhal_v2_0')

INC = os.path.join(VH, 'LixiangConfig.inc')
src = io.open(INC, encoding='utf-8').read()
cont = src.count('VehiclePropertyChangeMode::CONTINUOUS')
if cont == 0:
    print('LixiangConfig.inc: уже ON_CHANGE')
else:
    if not os.path.exists(INC + '.bak-continuous'):
        shutil.copy2(INC, INC + '.bak-continuous')
    src = src.replace('VehiclePropertyChangeMode::CONTINUOUS', 'VehiclePropertyChangeMode::ON_CHANGE')
    src = src.replace('.minSampleRate = 1.0f, .maxSampleRate = 10.0f',
                      '.minSampleRate = 0.0f, .maxSampleRate = 0.0f')
    io.open(INC, 'w', encoding='utf-8').write(src)
    print('LixiangConfig.inc: переведено свойств в ON_CHANGE:', cont)

EV = os.path.join(VH, 'EmulatedVehicleHal.cpp')
ev = io.open(EV, encoding='utf-8').read()
OLD = """void EmulatedVehicleHal::onPropertyValue(const VehiclePropValue& value, bool updateStatus) {
    VehiclePropValuePtr updatedPropValue = getValuePool()->obtain(value);

    if (mPropStore->writeValue(*updatedPropValue, updateStatus)) {
        getEmulatorOrDie()->doSetValueFromClient(*updatedPropValue);
        doHalEvent(std::move(updatedPropValue));
    }
}"""
NEW = """// carmedia: сравнение значений сигнала без учёта времени и порядкового номера.
static bool carmediaSameRawValue(const VehiclePropValue::RawValue& a,
                                 const VehiclePropValue::RawValue& b) {
    return a.int32Values == b.int32Values && a.floatValues == b.floatValues &&
           a.int64Values == b.int64Values && a.bytes == b.bytes &&
           a.stringValue == b.stringValue;
}

void EmulatedVehicleHal::onPropertyValue(const VehiclePropValue& value, bool updateStatus) {
    VehiclePropValuePtr updatedPropValue = getValuePool()->obtain(value);

    // carmedia: событие только на изменение. VehiclePropertyStore::writeValue отвечает true и на
    // запись байт в байт того же самого значения, поэтому оболочка, переписывающая свои сигналы
    // по кругу, порождала поток событий на пустом месте: 489 событий за четыре секунды и
    // 12 048 строк лога, после чего гость переставал отвечать.
    auto before = mPropStore->readValueOrNull(*updatedPropValue);
    const bool changed = before == nullptr ||
                         !carmediaSameRawValue(before->value, updatedPropValue->value) ||
                         before->status != updatedPropValue->status;

    if (mPropStore->writeValue(*updatedPropValue, updateStatus)) {
        getEmulatorOrDie()->doSetValueFromClient(*updatedPropValue);
        if (changed) doHalEvent(std::move(updatedPropValue));
    }
}"""
if 'carmediaSameRawValue' in ev:
    print('EmulatedVehicleHal.cpp: уже пропатчен')
elif OLD in ev:
    io.open(EV, 'w', encoding='utf-8').write(ev.replace(OLD, NEW, 1))
    print('EmulatedVehicleHal.cpp: событие шлётся только при изменении значения')
else:
    raise SystemExit('EmulatedVehicleHal.cpp: тело onPropertyValue не совпало, править вручную')
