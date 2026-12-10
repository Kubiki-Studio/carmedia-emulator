#!/usr/bin/env python3
# carmedia, круг 46:
#  1) BluetoothAdapter.getAdapterById(int) — метод, добавленный Lixiang в AOSP. Без него служба
#     Bluetooth в LassServer роняет процесс com.lixiang.lass; тот перезапускается десятки раз в
#     секунду, забивает лог и подвешивает эмулятор целиком.
#  2) /system/etc/lass/com.lixiang.lass.api.xml — уровень API оболочки, читает BuildExtra.Version.
#     Без файла каждый вызов пишет FileNotFoundException в лог (тысячи строк в секунду).
import io, os, sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'

BA = os.path.join(ROOT, 'frameworks/base/core/java/android/bluetooth/BluetoothAdapter.java')
src = io.open(BA, encoding='utf-8').read()
if 'getAdapterById' in src:
    print('BluetoothAdapter: уже пропатчен')
else:
    anchor = '''    public static synchronized BluetoothAdapter getDefaultAdapter() {'''
    add = '''    /**
     * carmedia: у Lixiang в AOSP добавлен выбор адаптера по идентификатору (передний и задний
     * контроллеры). В эмуляторе адаптер один, поэтому отдаём его же.
     * @hide
     */
    public static BluetoothAdapter getAdapterById(int id) {
        return getDefaultAdapter();
    }

'''
    assert anchor in src, 'не нашёл getDefaultAdapter'
    io.open(BA, 'w', encoding='utf-8').write(src.replace(anchor, add + anchor, 1))
    print('BluetoothAdapter: добавлен getAdapterById')

LX = os.path.join(ROOT, 'device/carmedia/lixiang')
xml_dir = os.path.join(LX, 'etc/lass')
os.makedirs(xml_dir, exist_ok=True)
xml = os.path.join(xml_dir, 'com.lixiang.lass.api.xml')
io.open(xml, 'w', encoding='utf-8').write('''<?xml version="1.0" encoding="utf-8"?>
<level>
    <api>16</api>
    <preview_api>13</preview_api>
    <os_version_code>80500</os_version_code>
</level>
''')

MK = os.path.join(LX, 'carmedia_car_arm64.mk')
mk = io.open(MK, encoding='utf-8').read()
line = '$(LIXIANG_DIR)/etc/lass/com.lixiang.lass.api.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/lass/com.lixiang.lass.api.xml'
if line in mk:
    print('mk: уровень API уже копируется')
else:
    mk += ('\n# carmedia: уровень API оболочки Lixiang, читает BuildExtra.Version; без файла каждый\n'
           '# вызов пишет FileNotFoundException и лог захлёбывается.\n'
           'PRODUCT_COPY_FILES += \\\n    ' + line + '\n')
    io.open(MK, 'w', encoding='utf-8').write(mk)
    print('mk: добавлено копирование com.lixiang.lass.api.xml')
