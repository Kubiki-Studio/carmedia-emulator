#!/usr/bin/env python3
# carmedia, круг 48: методы AppStateManager должны быть статическими — настройки машины зовут их
# как статические и падают с IncompatibleClassChangeError.
import io, os, sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'
P = os.path.join(ROOT, 'frameworks/base/core/java/android/app/AppStateManager.java')
s = io.open(P, encoding='utf-8').read()
if 'public static void addMutualSceneListener' in s:
    print('AppStateManager: уже статический')
else:
    for a, b in [
        ('public void addMutualSceneListener', 'public static void addMutualSceneListener'),
        ('public void removeMutualSceneListener', 'public static void removeMutualSceneListener'),
        ('public boolean isMutualSceneActionRunning', 'public static boolean isMutualSceneActionRunning'),
        ('public void setMutualSceneState', 'public static void setMutualSceneState'),
        ('public List<MutualSceneInfo> getMutualSceneActionInfos', 'public static List<MutualSceneInfo> getMutualSceneActionInfos'),
        ('public List<String> getMutualSceneRules', 'public static List<String> getMutualSceneRules'),
        ('public boolean isProcessRunning', 'public static boolean isProcessRunning'),
        ('public void reportNavigationStateChange', 'public static void reportNavigationStateChange'),
        ('public void reportScenarioEvent', 'public static void reportScenarioEvent'),
    ]:
        s = s.replace(a, b, 1)
    io.open(P, 'w', encoding='utf-8').write(s)
    print('AppStateManager: методы сделаны статическими')
