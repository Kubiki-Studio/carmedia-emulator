#!/usr/bin/env python3
# carmedia: Lixiang использует собственные значения AudioAttributes.usage (например 104 у службы
# предупреждений vehiclehealth). AOSP их не знает и бросает IllegalArgumentException прямо в
# конструкторе службы, отчего приложение падает в цикле. Принимаем неизвестные значения как есть.
import io, os, sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'
P = os.path.join(ROOT, 'frameworks/base/media/java/android/media/AudioAttributes.java')
src = io.open(P, encoding='utf-8').read()
old = '''                default:
                    throw new IllegalArgumentException("Invalid usage " + usage);
            }
            return this;'''
new = '''                default:
                    // carmedia: у Lixiang свои значения usage (104 и другие), падать на них нельзя
                    mUsage = usage;
                    break;
            }
            return this;'''
if 'carmedia: у Lixiang свои значения usage' in src:
    print('AudioAttributes: уже пропатчен')
elif old in src:
    io.open(P, 'w', encoding='utf-8').write(src.replace(old, new, 1))
    print('AudioAttributes: неизвестные usage принимаются')
else:
    raise SystemExit('AudioAttributes: не нашёл блок setUsage')
