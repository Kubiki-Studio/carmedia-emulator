#!/usr/bin/env python3
# carmedia, круг 45:
#  1) VehicleHealth — без него слоты предупреждений в нижнем баре пустые ("warning view holder with
#     null warning info"), SystemUI рисует в них заглушки-восклицательные знаки.
#  2) WeatherServer — источник данных для виджета погоды.
#  3) ChjTeeProxy — служба tee_proxy, зарегистрированная в SystemServiceRegistry.
#  4) Конфигурационные свойства машины из дампа HU_SS2MAXF.
import io, os, sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'
LX = os.path.join(ROOT, 'device/carmedia/lixiang')

def read(p):
    with io.open(p, encoding='utf-8') as f: return f.read()
def write(p, s):
    with io.open(p, 'w', encoding='utf-8') as f: f.write(s)

BP = os.path.join(LX, 'Android.bp')
bp = read(BP)
add = ''
for name, priv in [('VehicleHealth', True), ('WeatherServer', False), ('ChjTeeProxy', True)]:
    apk = {'VehicleHealth': 'vehiclehealth', 'WeatherServer': 'WeatherServer', 'ChjTeeProxy': 'ChjTeeProxy'}[name]
    if 'name: "%s"' % name in bp:
        print('Android.bp: %s уже есть' % name); continue
    add += '''
android_app_import {
    name: "%s",
    apk: "apps/%s.apk",
    certificate: "platform",
    privileged: %s,
    dex_preopt: {
        enabled: false,
    },
}
''' % (name, apk, 'true' if priv else 'false')
if add:
    write(BP, bp.rstrip() + '\n' + add)
    print('Android.bp: добавлены модули')

MK = os.path.join(LX, 'carmedia_car_arm64.mk')
mk = read(MK)
anchor = '    LassServer \\\n'
if anchor not in mk:
    raise SystemExit('mk: не нашёл якорь LassServer')
newpkgs = [p for p in ['VehicleHealth', 'WeatherServer', 'ChjTeeProxy'] if '    %s \\' % p not in mk]
if newpkgs:
    mk = mk.replace(anchor, anchor + ''.join('    %s \\\n' % p for p in newpkgs), 1)
    print('mk: добавлены пакеты', newpkgs)

props = [
    ('persist.sys.vehicle.models', '2'),
    ('persist.sys.vehicle.hmi.options', '3'),
    ('persist.sys.vehicle.sales.area', 'CHN'),
    ('ro.boot.automodel', '1142052123FFFF48F91C5FFF4204E3FFFF'),
]
missing = [(k, v) for k, v in props if k + '=' not in mk]
if missing:
    mk += ('\n# carmedia: конфигурационные слова машины из дампа HU_SS2MAXF — по ним приложения головы\n'
           '# определяют модель, число мест и регион.\n')
    for k, v in missing:
        mk += 'PRODUCT_PROPERTY_OVERRIDES += %s=%s\n' % (k, v)
    print('mk: добавлены свойства', [k for k, _ in missing])
write(MK, mk)
