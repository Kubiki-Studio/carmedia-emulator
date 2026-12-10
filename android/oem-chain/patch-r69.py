#!/usr/bin/env python3
# Круг 69. Два падения приложения настроек com.chehejia.car.carsettings.
#
# СИМПТОМ. В логе загрузки образа круга 63 (снимок лежит в
# /private/tmp/claude-501/.../scratchpad/log63.txt, эмулятор поднялся в 16:17:39) на весь
# запуск приходится ровно два падения приложения настроек, оба в одну секунду, дословно:
#
#   log63.txt:19542
#   09-09 16:20:21.005  2550  3467 E AndroidRuntime: FATAL EXCEPTION: android_Write0
#   E AndroidRuntime: Process: com.chehejia.car.carsettings, PID: 2550
#   E AndroidRuntime: java.lang.NoSuchMethodError: No virtual method setSoundFxMode(I)I in class
#       Landroid/car/media/CarAudioManager; or its super classes (declaration of
#       'android.car.media.CarAudioManager' appears in /system/framework/android.car.jar)
#     at liauto.car.compact.audio.CarAudioAPI.setSoundFxMode(CarAudioAPI.java:287)
#     at ...storage.system.data.sound.volume.SoundEffectSetting.handleChangeSetting(...:102)
#     at ...storage.base.SettingItem.changeSetting(SettingItem.java:297)
#     at ...storage.base.SettingItem.restore(SettingItem.java:380)
#     at ...storage.system.BaseController.restoreSettings(BaseController.java:359)
#     at java.util.ArrayList.forEach(ArrayList.java:1262)
#     at ...storage.SettingsRepositoryImpl.restoreSettingSystem(SettingsRepositoryImpl.java:466)
#     ... io.reactivex ... Thread.run(Thread.java:923)
#
#   log63.txt:19569
#   09-09 16:20:21.023  2550 12639 E AndroidRuntime: FATAL EXCEPTION: android_Network0
#   E AndroidRuntime: Process: com.chehejia.car.carsettings, PID: 2550
#   E AndroidRuntime: java.lang.NoSuchMethodError: No virtual method setActiveSimSlot(I)I in class
#       Landroid/telephony/TelephonyManager; or its super classes (declaration of
#       'android.telephony.TelephonyManager' appears in /system/framework/framework.jar!classes2.dex)
#     at ...storage.utils.DeviceInfoUtil.setActiveSim(DeviceInfoUtil.java:295)
#     at ...storage.system.data.network.OperatorSetting.lambda$changeOperator$1(OperatorSetting.java:261)
#     ... io.reactivex ... Thread.run(Thread.java:923)
#
# ЧТО ЭТО ЛОМАЕТ. Процесс при этом НЕ умирает: pid 2550 стартовал в 16:18:12 (в 16:21:14 он сам
# пишет "TPU-driver-TimeRecordHelper: getProcessAliveTime processAliveTime = 181546") и живёт
# больше двадцати минут спустя (ps -A -o PID,ETIME: "2550  21:13  com.chehejia.car.carsettings").
# Ни строки "Sending signal ... SIG: 9", ни повторного "Start proc ... carsettings" в логе нет.
# Значит цена падений другая: NoSuchMethodError это Error, RxJava такие ошибки не глотает, а
# выбрасывает наверх, поэтому обе цепочки обрываются. Первая обрывает ArrayList.forEach внутри
# BaseController.restoreSettings, то есть восстановление системных настроек прекращается на пункте
# звуковых эффектов и все следующие пункты списка не применяются. Вторая обрывает переключение
# оператора связи. Почему обработчик приложения на этот раз не убил процесс, я не выяснял: на
# правку это не влияет.
#
# ПРИЧИНА. Оба метода это добавки Lixiang в AOSP, которых в нашем дереве нет, и оба доказаны по
# настоящей машине (дамп ~/Desktop/car-inventory/car-harvest-20260907-130931/pull/system/framework):
#   android.car.jar,  classes.dex:  Landroid/car/media/CarAudioManager;  метод setSoundFxMode[I] -> I
#   framework.jar, classes3.dex:    Landroid/telephony/TelephonyManager;  метод setActiveSimSlot[I] -> I
# (разобрано программой tools/DumpDiag.java). Второй значится и в нашем списке недостающих:
#   aosp/missing_flat.txt:911  Landroid/telephony/TelephonyManager;->setActiveSimSlot(I)I
#   aosp/used.txt:22           тот же символ, потребители ChjCarSettings.apk и ChjVoiceService.apk
#
# ПОЧЕМУ СЕМЬ МЕТОДОВ, А НЕ ДВА. Все обращения настроек к CarAudioManager идут через один
# переходник liauto.car.compact.audio.CarAudioAPI, вшитый в сам ChjCarSettings.apk. Разбор ссылок
# (dexlib2, см. отчёт круга) даёт пятнадцать методов, из них в нашем дереве нет семи. Один из них,
# setEqualizer, лежит в том же цикле восстановления, что и упавший setSoundFxMode: соседи по пакету
# storage/system/data/sound/volume/ EqualizerSetting.handleChangeSetting и
# EqualizerCustomSetting.handleChangeSetting устроены точно так же, поэтому починив только
# setSoundFxMode мы почти наверняка получим следующий NoSuchMethodError на том же forEach. Чтобы не
# тратить на это отдельный круг сборки, добавляю все семь. Уверенность у них разная, и это честно
# расписано у каждой заглушки ниже:
#   setSoundFxMode          - падение из лога, доказано;
#   setEqualizer            - следующий пункт того же цикла восстановления, ожидаемое падение;
#   getQXDMDebugState,
#   setQXDMDebugState,
#   startDiagLogCaptureFromCustom - отладочный экран (LogDialog, CommonSecondMenuPresenter.
#                             countingTopTaps), падение только при заходе руками;
#   getPlaybackChannelNum   - вызывается из CarAudioAPI.isDOLBY, а там стоит catch (Throwable),
#                             то есть сегодня это НЕ падение, заглушка лишь убирает ложное "не Dolby";
#   setRadarVolumeLevel     - внутри ChjCarSettings вызывающих не нашёл, кладу одну строку за
#                             компанию, потому что переходник CarAudioAPI его объявляет.
#
# ЗНАЧЕНИЯ ВОЗВРАТА.
#   CarAudioManager: у настоящих методов возврат int, и переходник CarAudioAPI результат почти везде
#   выбрасывает (setSoundFxMode, setEqualizer, setRadarVolumeLevel читают его в пустоту). Отдаём 0,
#   как соседние заглушки круга 62 и patch-carlib-lixiang.py ("успех, делать нечего").
#   getPlaybackChannelNum отдаёт 2: два канала это обычное стерео, isDOLBY сравнивает с > 2 и вернёт
#   false, то есть ровно то же, что сейчас на пустом менеджере.
#   TelephonyManager.setActiveSimSlot отдаёт 0, и это не произвол. Вызывающий код проверяет
#   попадание: OperatorSetting.lambda$changeOperator$1 делает
#       if (DeviceInfoUtil.setActiveSim(getContext(), i) - 1 != i) { ... вернуть настройку как была }
#   а DeviceInfoUtil.setActiveSim передаёт в setActiveSimSlot номер слота i+1. Ноль означает "ни один
#   слот не активен", условие срабатывает, приложение просто перечитывает текущее значение оператора
#   через Settings.System и на этом успокаивается. Эхо (i+1) означало бы "переключение удалось" и
#   увело бы выполнение в ветку VssApiImp.getInstance(...).activeSim(...), в непроверенный слой, где
#   вполне может ждать следующий недостающий символ. К тому же ноль это ровно то, что сам
#   DeviceInfoUtil.setActiveSim возвращает, когда TelephonyManager в системе нет (строка 305), то
#   есть родной для приложения ответ "ничего не произошло". Модема в эмуляторе нет, так и есть.
#
# ФОРМА ПРАВКИ. Заглушки вставляются перед закрывающей скобкой класса тем же приёмом, что в
# patch-r62.py (add_before_last_brace): на этих двух файлах он уже проверен, не зависит от того,
# применялись ли patch-carlib-lixiang.py и patch-framework.py, и обходит грабли круга 62 с чужой
# аннотацией @Override, потому что не лезет в середину файла. Каждый метод помечен /** @hide */,
# иначе metalava завалит сборку на проверке общедоступного API (так же сделано в patch-r53.py и
# patch-r62.py). Проверка наличия отдельная для каждого метода: круг общий, тем же файлом
# CarAudioManager.java могут пользоваться соседние правки, и повторный запуск не должен породить
# второй такой же метод (javac скажет "method is already defined").
#
# РАЗМЕР ОБРАЗА не меняется: правка чисто исходная, ни одного нового файла в раздел не кладётся.

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
CAR_AUDIO = ROOT / "packages/services/Car/car-lib/src/android/car/media/CarAudioManager.java"
TELEPHONY = ROOT / "frameworks/base/telephony/java/android/telephony/TelephonyManager.java"

# (имя метода для проверки наличия, текст вставки)
CAR_AUDIO_STUBS = [
    ("setSoundFxMode", """
    /**
     * @hide
     * carmedia (круг 69): добавка Lixiang. На машине переключает режим звукового эффекта.
     * Без него com.chehejia.car.carsettings падает на восстановлении настроек:
     * NoSuchMethodError setSoundFxMode(I)I в SoundEffectSetting.handleChangeSetting,
     * и весь дальнейший список системных настроек остаётся невосстановленным.
     * Усилителя в эмуляторе нет, отвечаем успехом.
     */
    public int setSoundFxMode(int mode) {
        android.util.Log.d("carmedia", "setSoundFxMode(" + mode + ") - без эффекта");
        return 0;
    }
"""),
    ("setEqualizer", """
    /**
     * @hide
     * carmedia (круг 69): добавка Lixiang, настройка эквалайзера (тип полосы, значение).
     * Следующий пункт того же цикла восстановления, что и setSoundFxMode:
     * EqualizerSetting.handleChangeSetting и EqualizerCustomSetting.handleChangeSetting.
     * Эквалайзера в эмуляторе нет, отвечаем успехом.
     */
    public int setEqualizer(int type, int value) {
        android.util.Log.d("carmedia", "setEqualizer(" + type + ", " + value + ") - без эффекта");
        return 0;
    }
"""),
    ("setRadarVolumeLevel", """
    /**
     * @hide
     * carmedia (круг 69): добавка Lixiang, громкость сигнала парктроника.
     * Вызывающих внутри ChjCarSettings не нашлось, метод объявлен переходником
     * liauto.car.compact.audio.CarAudioAPI. Кладём заглушку за компанию.
     */
    public int setRadarVolumeLevel(int level) {
        android.util.Log.d("carmedia", "setRadarVolumeLevel(" + level + ") - без эффекта");
        return 0;
    }
"""),
    ("getQXDMDebugState", """
    /**
     * @hide
     * carmedia (круг 69): добавка Lixiang, состояние отладочной записи звука QXDM.
     * Путь пользовательский: com.chehejia.car.carsettings.presentation.dialog.LogDialog.initView.
     * Записи нет, отвечаем нулём (выключено) - тем же значением, что отдаёт сам CarAudioAPI,
     * когда менеджера нет.
     */
    public int getQXDMDebugState(int type) {
        return 0;
    }
"""),
    ("setQXDMDebugState", """
    /**
     * @hide
     * carmedia (круг 69): добавка Lixiang, включение отладочной записи звука QXDM.
     * Путь пользовательский: LogDialog.onClick. Записывать нечем, отвечаем успехом.
     */
    public int setQXDMDebugState(int type, int state, int extra) {
        android.util.Log.d("carmedia", "setQXDMDebugState(" + type + ", " + state + ", " + extra + ") - без эффекта");
        return 0;
    }
"""),
    ("startDiagLogCaptureFromCustom", """
    /**
     * @hide
     * carmedia (круг 69): добавка Lixiang, снятие диагностического журнала звука.
     * Путь пользовательский: CommonSecondMenuPresenter.countingTopTaps (много нажатий по шапке).
     * Снимать нечего, отвечаем успехом.
     */
    public int startDiagLogCaptureFromCustom() {
        android.util.Log.d("carmedia", "startDiagLogCaptureFromCustom() - без эффекта");
        return 0;
    }
"""),
    ("getPlaybackChannelNum", """
    /**
     * @hide
     * carmedia (круг 69): добавка Lixiang, число каналов воспроизведения.
     * Сегодня это не падение: liauto.car.compact.audio.CarAudioAPI.isDOLBY заворачивает вызов в
     * catch (Throwable). Заглушка нужна, чтобы вместо перехваченной ошибки шёл честный ответ.
     * Два канала это обычное стерео, isDOLBY сравнивает с > 2 и вернёт false, как и сейчас.
     */
    public int getPlaybackChannelNum() {
        return 2;
    }
"""),
]

TELEPHONY_STUBS = [
    ("setActiveSimSlot", """
    /**
     * @hide
     * carmedia (круг 69): добавка Lixiang. На машине делает активным слот SIM с этим номером
     * (нумерация с единицы) и возвращает номер ставшего активным слота.
     * Без метода com.chehejia.car.carsettings падает при смене оператора:
     * NoSuchMethodError setActiveSimSlot(I)I в DeviceInfoUtil.setActiveSim, вызов из
     * OperatorSetting.lambda$changeOperator$1.
     * Модема в эмуляторе нет, поэтому отвечаем нулём: "ни один слот не активен". Вызывающий код
     * сверяет ответ с запрошенным слотом (setActiveSim(...) - 1 != i), не совпадает - перечитывает
     * текущее значение оператора и останавливается, не уходя в ветку VssApiImp.activeSim().
     * Ноль это же значение, которое сам DeviceInfoUtil.setActiveSim отдаёт, когда TelephonyManager
     * в системе отсутствует.
     */
    public int setActiveSimSlot(int slotIndex) {
        android.util.Log.d("carmedia", "setActiveSimSlot(" + slotIndex + ") - модема нет, возвращаю 0");
        return 0;
    }
"""),
]


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def add_before_last_brace(path, marker, code):
    """Вставляет code перед последней закрывающей скобкой файла. Идемпотентно по marker."""
    src = path.read_text(encoding="utf-8")
    if marker in src:
        print("  " + marker + ": уже есть, пропускаю")
        return False
    i = src.rstrip().rfind("}")
    if i < 0:
        fail(path.name + ": не нашёл закрывающую скобку класса, файл не тронут")
    path.write_text(src[:i] + code + src[i:], encoding="utf-8")
    print("  " + marker + ": добавлен")
    return True


def apply(path, stubs):
    print(str(path) + ":")
    if not path.is_file():
        fail("не найден " + str(path))
    added = 0
    for marker, code in stubs:
        if add_before_last_brace(path, marker, code):
            added += 1
    print("  добавлено методов: " + str(added))
    return added


def main():
    total = apply(CAR_AUDIO, CAR_AUDIO_STUBS)
    total += apply(TELEPHONY, TELEPHONY_STUBS)
    if total == 0:
        print("Ничего не добавлено: правка круга 69 уже применена целиком.")
    print()
    print("Проверка после сборки: в логе загрузки НЕ должно быть")
    print("  NoSuchMethodError ... setSoundFxMode ... CarAudioManager")
    print("  NoSuchMethodError ... setActiveSimSlot ... TelephonyManager")
    print("и ни одного FATAL EXCEPTION у процесса com.chehejia.car.carsettings")
    print("(команда: adb logcat -d | grep -A3 'FATAL EXCEPTION' | grep carsettings).")
    print("Косвенный признак, что восстановление настроек дошло до конца:")
    print("  BaseController.restoreSettings перестаёт обрываться, в логе идут")
    print("  строки восстановления пунктов, следующих за звуковыми эффектами.")


if __name__ == "__main__":
    main()
