#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Круг 81. Образ должен заполнять себя данными сам при загрузке.

СИМПТОМ: после чистой загрузки оболочка показывает нули и прочерки везде, где раньше
были осмысленные значения (скорость, пробег, шины, заряд, климат, ряд сигналов шины
данных). Заполняются они только когда с хоста руками выполняют

    playground/lixiang/tools/screen.sh data

а внутри это:
  - tools/preset-driving.tsv  (37 строк) - свойства VHAL, через
    com.carmedia.limesh.VHALSET -> VhalBridge.writeExternal -> CarPropertyManager;
  - tools/bus-signals.txt (130 путей, wc -l даёт 129 - в файле нет финального перевода
    строки, но нечистых/повторяющихся строк нет, проверено: awk 'NF' | sort -u | wc -l
    тоже 130) - пути шины данных, через com.carmedia.limesh.SET -> VssStore.set(...,"0").
    Без них оболочка жалуется в лог на missedSignals, а VssStore.get(path) отдаёт null,
    а не "0" (пути не входят в LiAutoXSignal.json ни одним из 130 - проверено:
    ни одна строка bus-signals.txt не встречается как подстрока в assets/LiAutoXSignal.json).

ПРИЧИНА: VssStore эту рассылку уже "автозагружает" - MeshService.startAll() читает
LiAutoXSignal.json (специи), затем идёт по SEED_PATHS и подгружает
/system/etc/limesh-seed.json (значимые ~57 значений, эти уже лежат в образе с круга,
где заводили limesh-seed, PRODUCT_PACKAGES += ... limesh-seed) и /data/limesh/seed.json
(ручная правка). НО bus-signals.txt (130 путей-заглушек) туда никогда не попадал -
их заливал только screen.sh отдельным циклом broadcast SET. VHAL-пресет из
preset-driving.tsv не заводился в образе вообще ни в каком виде: VhalBridge.STARTUP
(4 записи) и WRITES (6 записей, только эхо из VSS обратно в VHAL) это разные,
куда более узкие таблицы.

ПРАВКА (два независимых куска, оба идемпотентны):

  А. bus-signals.txt -> assets/bus-signals-seed.json (130 путей, всем "0", сформирован
     этим же патчем детерминированно из tools/bus-signals.txt) -> prebuilt_etc
     "limesh-bus-signals-seed" -> PRODUCT_PACKAGES -> файл на устройстве
     /system/etc/limesh-bus-signals-seed.json. Добавлен В НАЧАЛО MeshService.SEED_PATHS,
     то есть грузится ПЕРВЫМ: осмысленные значения из limesh-seed.json, которые идут
     следом, перекрывают нулевые заглушки там, где пути совпадают (VssStore.set
     последней записи побеждает). Формат и место (assets приложения, prebuilt_etc в
     /system/etc) выбраны потому, что ровно так уже заведён limesh-seed.json - никакой
     новой инфраструктуры, только третий файл в тот же список.

  Б. preset-driving.tsv -> assets/vhal-preset.tsv (37 строк, тот же tsv, что и на хосте,
     скопирован как есть) -> prebuilt_etc "limesh-vhal-preset" -> PRODUCT_PACKAGES ->
     файл на устройстве /system/etc/limesh/vhal-preset.tsv (тот же sub_dir "limesh", что
     и у LiAutoXSignal.json). VhalBridge.subscribe() применяет его ОДИН раз сразу после
     startWriting(), то есть на потоке limesh-vhal (том самом HandlerThread, на котором
     и так исполняется весь subscribe() - connect() запускается через handler.post в
     start()), а не в главном потоке приложения. Пишет напрямую через write(prop, value),
     как и STARTUP-таблица рядом - лишний handler.post не нужен, поток уже свой.
     Второй путь, /data/limesh/vhal-preset.tsv, для ручной правки с хоста без пересборки
     (та же идея, что и у /data/limesh/seed.json в VssStore) - если он есть, применяется
     ПОСЛЕ системного и может переопределить его построчно.

РУЧНОЕ УПРАВЛЕНИЕ С ХОСТА НЕ ЛОМАЕТСЯ: screen.sh fill_data и car-ctl.py preset шлют те
же самые broadcast SET / VHALSET, что и раньше. Раз данные уже на месте, эти вызовы
просто перезапишут те же значения теми же значениями (VssStore.set и write(prop,value)
идемпотентны) - вреда нет, просто скрипт станет ненужным для чистой загрузки.

ПОПУТНЫЙ ВОПРОС (ряд значков климата в нижнем баре: подогрев сидений, обдув стекла,
зеркала, лючок) - ОТВЕТ ЧЕСТНО НЕПОЛНЫЙ. Этот конкретный ряд - 5 слотов "custom car buttons"
(com.lixiang.car.navi.navigationbar.custom.car.NaviCarCustomizedBtnProxy,
контейнеры view_custom_car1..5, декомпилировано из NavigationBar.apk,
~/Desktop/li/LiNavigation/java_src) - в разобранном исходнике НИГДЕ не читает пути VSS
через com.carmedia.limesh: и порядок слотов (Settings.Global "navi_custom_car_btns",
иначе жёстко зашитый в CustomConstant дефолт), и состояние каждой кнопки
(CarChargePortCapButtonView и соседи держат ControlFuncManager/ControlFunc.Vehicle.*,
т.е. func-id из CarControlService, а не VssStore). Проверено ЖИВЫМ ОПЫТОМ на
emulator-5554: force-stop com.carmedia.limesh (все 130 путей шины пропадают из памяти,
остаются только spec и limesh-seed.json) и следом force-stop + restart
com.lixiang.car.navi (клиент нижнего бара, чтобы он не просто держал старую картинку,
а честно перечитал данные) - ряд из 5 значков не изменился ни разу
(скриншоты circle81/baseline.png, reset.png, navireset.png в scratchpad, все три
показывают одинаковый набор). Значит от 130 путей bus-signals.txt этот ряд не зависит.
Дальше сузить я не смог БЕЗ полной перезагрузки эмулятора (VHAL живёт в отдельном
процессе вендор-HAL, а не в нашем приложении, force-stop limesh его не трогает,
рестарт client'а тоже не помогает вернуть VHAL к нулевым значениям) - а эмулятор общий,
на нём параллельно ещё несколько агентов, полную перезагрузку я сознательно не делал.
Рабочая гипотеза (не проверена экспериментом): дело не в bus-signals.txt, а в каких-то
из 37 VHAL-свойств preset-driving.tsv, которые CarControlService транслирует в
func_diag_power_mode_id / func_diag_psd_config_id / func_diag_hood_config_id
(см. NaviCustomDataPresenter.getDefaultCarCustomValue) - то есть эта правка (пункт Б)
скорее всего и есть настоящее исправление для этого ряда, просто не факт, что дело
именно в signal-заглушках пункта А. Отдельно, побочно и достоверно: force-stop
limesh (без рестарта client'а) сам по себе проявил ДРУГОЙ эффект - в верхнем баре
слева на пару минут появляются три цветных значка (похожи на индикаторы фар/фонарей),
которые пропадают обратно после дозаливки всех 130 путей; какой именно путь за них
отвечает, не выяснял - не то, что просили, отметил только чтобы не потерять находку.

ПРОВЕРКА ПОСЛЕ СБОРКИ:
  - adb shell cat /system/etc/limesh-bus-signals-seed.json | wc -l  (130 записей в JSON)
  - adb shell cat /system/etc/limesh/vhal-preset.tsv | wc -l  (37 строк с TAB + 1 комментарий)
  - свежая загрузка ДО запуска screen.sh data: спидометр и карточка справа уже не нули
    и не прочерки (скорость 62, заряд 78%, шины 240/240/230/230 и т.д. из preset-driving.tsv);
  - лог: "VHAL: пресет применён, свойств выставлено 37" и "значений из
    /system/etc/limesh-bus-signals-seed.json: 130".
  - screen.sh data по-прежнему отрабатывает без ошибок (идемпотентно поверх уже
    заполненных данных).

Идемпотентно: повторный запуск ничего не портит, при несовпадении текста якоря скрипт
честно останавливается и не трогает файлы.

Запуск: python3 patch-r81.py /build/aosp
Отдельно перед запуском: залить assets/bus-signals-seed.json и assets/vhal-preset.tsv
в device/carmedia/lixiang/limesh/assets/ на сервере (эта правка сама их не создаёт на
сервере, только патчит Android.bp/Java/mk - файлы этого патча лежат рядом, в
scratchpad, и заливаются отдельной командой, см. отчёт).
"""

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")

LIMESH = ROOT / "device/carmedia/lixiang/limesh"
BP = LIMESH / "Android.bp"
MESH_SERVICE = LIMESH / "src/com/carmedia/limesh/app/MeshService.java"
VHAL_BRIDGE = LIMESH / "src/com/carmedia/limesh/app/VhalBridge.java"
DEVICE_MK = ROOT / "device/carmedia/lixiang/carmedia_car_arm64.mk"

ASSET_BUS_SEED = LIMESH / "assets/bus-signals-seed.json"
ASSET_VHAL_PRESET = LIMESH / "assets/vhal-preset.tsv"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def patch(path, anchor, new, note, already_marker=None):
    if not path.is_file():
        fail("не найден " + str(path))
    src = path.read_text(encoding="utf-8")
    if already_marker is not None and already_marker in src:
        print(path.name + ": " + note + " уже применено, пропускаю")
        return
    if src.count(anchor) != 1:
        fail(path.name + ": не нашёл ожидаемый фрагмент для «" + note + "» "
             "(якорь встречается " + str(src.count(anchor)) + " раз, а не 1)")
    path.write_text(src.replace(anchor, new, 1), encoding="utf-8")
    print(path.name + ": " + note)


# ---------------------------------------------------------------- 0. активы на месте

def check_assets():
    for f, expect_min in ((ASSET_BUS_SEED, 100), (ASSET_VHAL_PRESET, 30)):
        if not f.is_file():
            fail("не найден актив " + str(f) + " - его надо залить на сервер ДО запуска патча "
                 "(см. docstring)")
        size = f.stat().st_size
        if size < expect_min:
            fail("актив " + str(f) + " подозрительно маленький (" + str(size) + " байт)")
        print("актив на месте: " + str(f) + " (" + str(size) + " байт)")


# ---------------------------------------------------------------- А. Android.bp

BP_ANCHOR = """prebuilt_etc {
    name: "limesh-seed",
    src: "assets/seed.json",
    filename: "limesh-seed.json",
}
"""

BP_NEW = BP_ANCHOR + """
// CARMEDIA (круг 81): нулевые заглушки под все пути шины из tools/bus-signals.txt -
// без них VssStore.get(path) отдаёт null и оболочка жалуется в лог на missedSignals.
// Грузится ПЕРВЫМ в MeshService.SEED_PATHS, limesh-seed.json из блока выше перекрывает
// нулевые заглушки там, где пути совпадают.
prebuilt_etc {
    name: "limesh-bus-signals-seed",
    src: "assets/bus-signals-seed.json",
    filename: "limesh-bus-signals-seed.json",
}

// CARMEDIA (круг 81): свойства VHAL (скорость, передача, пробег, шины, климат и т.д.),
// раньше их выставлял только car-ctl.py preset с хоста. Тот же sub_dir, что и у
// LiAutoXSignal.json, применяется VhalBridge при подключении к Car (см. VhalBridge.java).
prebuilt_etc {
    name: "limesh-vhal-preset",
    src: "assets/vhal-preset.tsv",
    filename: "vhal-preset.tsv",
    sub_dir: "limesh",
}
"""


def patch_bp():
    patch(BP, BP_ANCHOR, BP_NEW, "добавлены модули limesh-bus-signals-seed и limesh-vhal-preset",
          already_marker="limesh-bus-signals-seed")


# ---------------------------------------------------------------- Б. device.mk (PRODUCT_PACKAGES)

MK_ANCHOR = "PRODUCT_PACKAGES += LiMeshBridge limesh-signal-spec limesh-seed\n"
MK_NEW = ("PRODUCT_PACKAGES += LiMeshBridge limesh-signal-spec limesh-seed "
          "limesh-bus-signals-seed limesh-vhal-preset\n"
          "# CARMEDIA (круг 81): выше добавлены два новых модуля - нулевые заглушки под\n"
          "# 130 путей шины (bus-signals.txt) и пресет VHAL (preset-driving.tsv), раньше\n"
          "# то и другое доливал только screen.sh data с хоста.\n")


def patch_mk():
    patch(DEVICE_MK, MK_ANCHOR, MK_NEW, "PRODUCT_PACKAGES: добавлены limesh-bus-signals-seed и limesh-vhal-preset",
          already_marker="limesh-bus-signals-seed")


# ---------------------------------------------------------------- В. MeshService.java

MESH_ANCHOR = """    private static final String[] SEED_PATHS = {
        "/system/etc/limesh-seed.json",
        "/data/limesh/seed.json",
    };"""

MESH_NEW = """    private static final String[] SEED_PATHS = {
        // CARMEDIA (круг 81): нулевые заглушки под все пути шины данных из
        // tools/bus-signals.txt (сформированы в assets/bus-signals-seed.json). Грузится
        // ПЕРВЫМ: осмысленные значения из limesh-seed.json ниже перекрывают нулевые
        // заглушки там, где путь совпадает (VssStore.set последней записи побеждает).
        // Без этого файла оболочка жалуется в лог на missedSignals и часть путей вообще
        // не находит (VssStore.get отдаёт null, а не "0") - раньше их доливал только
        // screen.sh data broadcast'ом SET с хоста.
        "/system/etc/limesh-bus-signals-seed.json",
        "/system/etc/limesh-seed.json",
        "/data/limesh/seed.json",
    };"""


def patch_mesh_service():
    patch(MESH_SERVICE, MESH_ANCHOR, MESH_NEW,
          "SEED_PATHS: добавлен /system/etc/limesh-bus-signals-seed.json первым",
          already_marker="limesh-bus-signals-seed.json")


# ---------------------------------------------------------------- Г. VhalBridge.java

VHAL_ANCHOR = """        Log.i("подписан на свойств VHAL: " + ok + " из " + rules.size());
        subscribeEcho();
        startWriting();
    }"""

VHAL_NEW = """        Log.i("подписан на свойств VHAL: " + ok + " из " + rules.size());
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
                String[] parts = line.split("\\t");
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
    }"""


def patch_vhal_bridge():
    patch(VHAL_BRIDGE, VHAL_ANCHOR, VHAL_NEW,
          "subscribe(): добавлен вызов applyPreset() + сами методы applyPreset/applyPresetFile",
          already_marker="applyPreset()")


def main():
    if not ROOT.is_dir():
        fail("не найдено дерево сборки: " + str(ROOT))
    check_assets()
    patch_bp()
    patch_mk()
    patch_mesh_service()
    patch_vhal_bridge()
    print()
    print("Готово. round2.sh НЕ запускаю - по правилам круга сборку делает главная сессия.")


if __name__ == "__main__":
    main()
