#!/usr/bin/env python3
# carmedia, круг 50: командные свойства климата, которых не было в конфигурации VHAL.
#
# Панель климата нажимает кнопку, CarControlService переводит нажатие в «запросное» свойство и
# пишет его в VHAL. Пятнадцати таких свойств в LixiangConfig.inc не было вовсе: питание климата,
# AUTO, SYNC, рециркуляция, ECO, MaxCold, MaxHot, обдув лобового, обогревы заднего стекла и
# зеркал, вторая зона, температура пассажира. Запись в отсутствующее свойство не проходит,
# события нет, подтверждения нет, и панель через секунду откатывает кнопку назад
# (VehicleAcKeyEventProxy.TimeoutTask). Статусные свойства при этом все на месте.
import io, os, sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'
INC = os.path.join(ROOT, 'hardware/interfaces/automotive/vehicle/2.0/default/impl/vhal_v2_0/LixiangConfig.inc')
NEW = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'newprops.txt')

src = io.open(INC, encoding='utf-8').read()
lines = [l.strip() for l in io.open(NEW, encoding='utf-8') if l.strip()]
added, skipped = [], []
for l in lines:
    prop = l.split('.prop = ')[1].split(',')[0]
    if '.prop = %s,' % prop in src:
        skipped.append(prop)
    else:
        added.append(l)
if added:
    src = src.rstrip('\n') + '\n\n// carmedia: командные свойства климата, которых не было в матрице головы.\n// Без них нажатие некому подтвердить и панель откатывает кнопку через секунду.\n' + '\n'.join('    ' + a for a in added) + '\n'
    io.open(INC, 'w', encoding='utf-8').write(src)
print('добавлено свойств:', len(added), 'уже было:', len(skipped))
