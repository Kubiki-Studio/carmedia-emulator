#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Круг 66. Плеер над нижним баром пуст: гейт питания плюс отсутствие играющего источника.

СИМПТОМ (снят с живой системы, adb logcat, эмулятор emulator-5554, 09.09 16:45):

    I F_LiMCenterMediaInfoManagerMaster: handleMediaInfoUpdated: com.chehejia.car.voicespace[0] changed of [PlaybackState]
    W F_LiMCenterMediaInfoManagerMaster: handleMediaInfoUpdated: Ignore new mediaInfo, because car power is not in normal state.

Эти две строки повторяются каждые три секунды. То есть медиацентр ВИДИТ сессию и выбрасывает её.
В dumpsys media_session единственная живая сессия это voicespace:

    voicespace.MediaSupportService com.chehejia.car.voicespace/voicespace.MediaSupportService
      active=true
      state=PlaybackState {state=2, ... }      <- STATE_PAUSED
      metadata: null

ПРИЧИНА ПЕРВАЯ: гейт питания. Цепочка разобрана по байткоду, каждое звено проверено:

  1. X01MediaCenter, classes5.dex,
     Lcom/lixiang/car/mc/mediainfo/MediaInfoManagerMaster;->handleMediaInfoUpdated, инструкции 216-221:
         invoke-interface Lcom/lixiang/car/mc/core/service/ICarEventService;->isPowerNormal()Z
         if-nez
         const-string "handleMediaInfoUpdated: Ignore new mediaInfo, because car power is not in normal state."
         return-void
  2. Lcom/lixiang/car/mc/car/CarEventManagerMaster;->isPowerNormal, инструкции 32-36:
     результат это currentPowerState == 2, а currentPowerState берётся из
         Lcom/lixiang/lass/core/car/power/CarPowerManager;->getCarPowerState()I
  3. Настоящий CarPowerManager лежит в com.lixiang.lass.framework.jar (в apk он заглушка "Stub!").
     Его getService() берёт биндер по имени "car_power" у СВОЕГО менеджера сервисов
     (com.lixiang.lass.core.os.ServiceManager, он биндится к пакету com.lixiang.lass).
  4. LassServer.apk, Lcom/lixiang/lass/server/car/CarPowerManagerService;->getCarPowerState:
         getPowerService() -> Landroid/car/power/LiCarPowerManager;->getCurrentState()I
     а getPowerService это LiCarPowerManagerHelper.getLiCarPowerManager, то есть
     CarAdapter.getCarManager("car_power_service").
  5. lixiang-compat.jar, Landroid/car/power/LiCarPowerManager;->getCurrentState:
         invoke-interface Landroid/car/power/ILiCarPowerManager;->getCurrentState()I
     а в Landroid/car/power/ILiCarPowerManager$Stub; поле
         TRANSACTION_getCurrentState : I = 0x5
  6. Биндер для "car_power_service" в нашем образе выдаёт patch-carservice-lixiang.py:
     класс LixiangNullBinder в ICarImpl.java на ЛЮБУЮ транзакцию пишет
         reply.writeNoException(); reply.writeInt(0); reply.writeInt(0);
     то есть getCurrentState() возвращает 0 = PM_STATE_UNPOWERED, а нужно 2 = PM_STATE_NORMAL
     (константы взяты из самого LiCarPowerManager: PM_STATE_NORMAL : I = 0x2).

  Правка A: научить LixiangNullBinder отдавать не ноль для отдельных пар
  (имя сервиса, код транзакции), и завести там "car_power_service" + 5 -> 2.
  Ключ обязательно с именем сервиса: один и тот же класс обслуживает car_diag_service,
  car_power_service и work_model, а транзакция 5 у них означает разное.
  Форма ответа не меняется: как и раньше пишутся writeNoException и два int, меняется
  только значение первого (AIDL-прокси для метода, возвращающего int, читает ровно его).

ПРИЧИНА ВТОРАЯ: даже с открытым гейтом показывать нечего.

  Единственная сессия в системе это voicespace: STATE_PAUSED и пустые metadata.
  handleMediaInfoUpdated, инструкции 240-255: если новая сессия НЕ играет, она уходит в
      "Ignore new mediaInfo, because the new is different area or different package, and it not playing."
  А до карточки доходит только то, что прошло проверку
      Lcom/lixiang/car/mediabar/util/MediaBarUtils;->isSupportMediaBar(Landroid/os/Bundle;)
  которая целиком такая: extras.getInt("mediaBarDisplayType", 0) > 0,
  и проверку
      Lcom/lixiang/car/mc/core/utils/ExtrasBundleUtils;->isAppControllable(Landroid/os/Bundle;)
  которая такая: extras.getInt("mediaControlState", -1) == 0.
  Ни LocalMediaPlayer, ни CarMediaApp, ни com.android.music этих ключей не ставят, а
  com.android.music вдобавок в чёрном списке медиацентра:
      Lcom/lixiang/car/mc/core/monitor/mediabutton/core/SessionControllerManager;-><init>
      const-string "com.android.bluetooth" / const-string "com.android.music"
  Белого списка пакетов там нет, только этот чёрный, так что свой источник примут.

  Правка B: свой источник в нашем приложении LiMeshBridge (com.carmedia.limesh, платформенная
  подпись, android.uid.system, android:persistent) - служба LocalMediaService, которая держит
  MediaSession с заполненными metadata, состоянием STATE_PLAYING и теми самыми extras.
  Набор extras скопирован с настоящего источника головы, VoiceSpace.apk, classes3.dex,
      Lcom/chehejia/car/voicespace/media/SpaceMediaBrowserService;->initExtraBuilder:
          setGlobalMediaType(1000), setMediaBarDisplayType(1000), setMediaControlState(0),
          putButton(1001, 3, true), putButton(1002, 5, ...), putButton(1003, 4, ...)
  где 1001..1003 это BUTTON_POSITION_1..3, а 3/5/4 это BUTTON_TYPE_PREVIOUS/PLAY_PAUSE/NEXT
  (константы из Lcom/lixiang/lass/core/media/MediaSessionOptions;). Bundle собирается руками,
  по строковым ключам: класса MediaSessionOptions в нашем com.lixiang.lass.framework.jar НЕТ
  (проверено разбором jar-а с сервера), он есть только внутри apk оболочки.

  ЧЕСТНО И ЯВНО: ЗВУКА НЕТ. LocalMediaService не открывает MediaPlayer, не запрашивает
  аудиофокус и не проигрывает файл. Это источник метаданных и состояния, ровно такая же
  заглушка, как MockCarService, LixiangNullBinder и таблица ECHO в VhalBridge. Сделано так
  намеренно: на этом хосте эмулятор уже имеет воспроизводимое зависание на канале goldfish
  (hang52.sample, hang63.sample), и вечный MediaPlayer с аудиофокусом - лишний риск ради
  того, чего в режиме -no-window всё равно никто не услышит.

ВАЖНО ПРО ПОРЯДОК: половинки не работают по отдельности.
  Только A - ничего не изменится: единственная сессия (voicespace) на паузе и без metadata,
  её отбросит следующая же проверка.
  Только B - ничего не изменится: гейт питания выбросит наши данные до всех остальных проверок.
  Карточка заполнится, только когда в образе есть обе.

ПРОВЕРКА ПОСЛЕ СБОРКИ:
  - в логе НЕТ строки "Ignore new mediaInfo, because car power is not in normal state";
  - есть "handleMediaInfoUpdated: The new is playing, update active." для com.carmedia.limesh;
  - в MB_TitleChangeProcessor finalTitle уже не "No Content";
  - dumpsys media_session показывает сессию com.carmedia.limesh, active=true, state=3.
  Руками с консоли:
      adb shell am startservice -n com.carmedia.limesh/.app.LocalMediaService --es cmd next
      adb shell am startservice -n com.carmedia.limesh/.app.LocalMediaService --es cmd pause

Идемпотентно: повторный запуск ничего не портит. Если якорь не найден, скрипт честно
останавливается с сообщением и не трогает файл.

Запуск: python3 patch-r66.py /build/aosp
"""

import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")

ICAR = ROOT / "packages/services/Car/service/src/com/android/car/ICarImpl.java"
LIMESH = ROOT / "device/carmedia/lixiang/limesh"
MEDIA_SRC = LIMESH / "src/com/carmedia/limesh/app/LocalMediaService.java"
MANIFEST = LIMESH / "AndroidManifest.xml"
BOOT = LIMESH / "src/com/carmedia/limesh/app/BootReceiver.java"

MARK = "круг 66"


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


# ---------------------------------------------------------------- правка A

ICAR_ANCHOR = """    private static final class LixiangNullBinder extends android.os.Binder {
        private final String mName;
        LixiangNullBinder(String name) { mName = name; attachInterface(null, name); }
        @Override protected boolean onTransact(int code, android.os.Parcel data, android.os.Parcel reply, int flags) {
            if (code == INTERFACE_TRANSACTION) { reply.writeString(mName); return true; }
            if (code >= FIRST_CALL_TRANSACTION && code <= LAST_CALL_TRANSACTION) {
                if (reply != null) { reply.writeNoException(); reply.writeInt(0); reply.writeInt(0); }
                return true;
            }
            try { return super.onTransact(code, data, reply, flags); } catch (RemoteException e) { return false; }
        }
    }"""

ICAR_NEW = """    private static final class LixiangNullBinder extends android.os.Binder {
        // CARMEDIA (круг 66): пары «имя сервиса#код транзакции» -> первое int в ответе.
        // Заглушка одна на три сервиса, поэтому ключ обязательно с именем: транзакция 5
        // у car_diag_service и у car_power_service это разные методы.
        // android.car.power.ILiCarPowerManager$Stub.TRANSACTION_getCurrentState = 5,
        // а LiCarPowerManager.PM_STATE_NORMAL = 2. Пока тут был ноль (PM_STATE_UNPOWERED),
        // MediaCenter выбрасывал все медиаданные: «car power is not in normal state».
        private static final java.util.Map<String, Integer> CARMEDIA_STUB_INTS = new java.util.HashMap<>();
        static {
            CARMEDIA_STUB_INTS.put("car_power_service#5", 2);
        }
        private final String mName;
        LixiangNullBinder(String name) { mName = name; attachInterface(null, name); }
        @Override protected boolean onTransact(int code, android.os.Parcel data, android.os.Parcel reply, int flags) {
            if (code == INTERFACE_TRANSACTION) { reply.writeString(mName); return true; }
            if (code >= FIRST_CALL_TRANSACTION && code <= LAST_CALL_TRANSACTION) {
                if (reply != null) {
                    Integer carmediaValue = CARMEDIA_STUB_INTS.get(mName + "#" + code); // CARMEDIA
                    reply.writeNoException();
                    reply.writeInt(carmediaValue == null ? 0 : carmediaValue.intValue());
                    reply.writeInt(0);
                }
                return true;
            }
            try { return super.onTransact(code, data, reply, flags); } catch (RemoteException e) { return false; }
        }
    }"""


def patch_icar():
    if not ICAR.is_file():
        fail("не найден " + str(ICAR))
    src = ICAR.read_text(encoding="utf-8")
    if "CARMEDIA_STUB_INTS" in src:
        print("ICarImpl.java: значения заглушки уже заведены, пропускаю")
        return
    if src.count(ICAR_ANCHOR) != 1:
        fail("ICarImpl.java: не нашёл класс LixiangNullBinder в ожидаемом виде "
             "(не применён patch-carservice-lixiang.py или его текст изменился)")
    ICAR.write_text(src.replace(ICAR_ANCHOR, ICAR_NEW, 1), encoding="utf-8")
    print("ICarImpl.java: car_power_service, транзакция 5 -> 2 (PM_STATE_NORMAL)")


# ---------------------------------------------------------------- правка B

LOCAL_MEDIA_JAVA = r'''package com.carmedia.limesh.app;

import android.app.Service;
import android.content.Intent;
import android.media.MediaMetadata;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.Bundle;
import android.os.IBinder;
import android.os.SystemClock;
import android.util.Log;

import java.util.ArrayList;

/**
 * Локальный источник музыки для карточки плеера (круг 66).
 *
 * Карточку над нижним баром рисует виджет com.lixiang.car.mediabar.SideBarMediaBarWidget из
 * X01MediaCenter, а данные ему даёт медиацентр из активных MediaSession системы. В нашем образе
 * играющей сессии не было ни одной, поэтому карточка честно показывала состояние по умолчанию:
 * finalTitle = No Content, все кнопки enable=false, PlaybackState STATE_NONE.
 *
 * Эта служба держит одну MediaSession с заполненными metadata и состоянием STATE_PLAYING.
 *
 * ЗВУКА НЕТ: MediaPlayer не открывается, аудиофокус не запрашивается, файл не проигрывается.
 * Это источник метаданных и состояния, такая же заглушка, как MockCarService рядом.
 *
 * Ключи и значения в extras взяты из com.lixiang.lass.core.media.MediaSessionOptions (класс лежит
 * внутри apk оболочки, в нашем com.lixiang.lass.framework.jar его нет, поэтому Bundle собирается
 * руками по строковым ключам). Набор повторяет настоящий источник головы,
 * com.chehejia.car.voicespace/media/SpaceMediaBrowserService.initExtraBuilder.
 *
 * Ручное управление с консоли:
 *   adb shell am startservice -n com.carmedia.limesh/.app.LocalMediaService --es cmd next
 *   adb shell am startservice -n com.carmedia.limesh/.app.LocalMediaService --es cmd prev
 *   adb shell am startservice -n com.carmedia.limesh/.app.LocalMediaService --es cmd play
 *   adb shell am startservice -n com.carmedia.limesh/.app.LocalMediaService --es cmd pause
 */
public class LocalMediaService extends Service {

    public static final String TAG = "LiMeshMedia";

    /** Ключи extras сессии, MediaSessionOptions.EXTRA_*. */
    private static final String EXTRA_MEDIA_TYPE = "mediaType";
    private static final String EXTRA_MEDIA_BAR_DISPLAY_TYPE = "mediaBarDisplayType";
    private static final String EXTRA_MEDIA_CONTROL_STATE = "mediaControlState";
    private static final String EXTRA_APP_TYPE = "appType";
    private static final String EXTRA_BUTTON_SETTINGS = "buttonSettings";
    private static final String EXTRA_BUTTON_POSITION = "buttonPosition";
    private static final String EXTRA_BUTTON_TYPE = "buttonType";
    private static final String EXTRA_BUTTON_ENABLED = "buttonEnabled";
    private static final String EXTRA_BUTTON_KEEP_IN_MINI_CARD = "buttonKeepInMiniCard";

    /** Значения оттуда же. */
    private static final int MEDIA_TYPE_MUSIC = 1000;              // MEDIA_TYPE_MUSIC = 0x3e8
    private static final int MEDIA_BAR_DISPLAY_TYPE_DEFAULT = 1000; // MEDIA_BAR_DISPLAY_TYPE_DEFAULT
    private static final int MEDIA_CONTROL_STATE_CONTROLLABLE = 0;
    private static final int APP_TYPE_CAR = 0;
    private static final int BUTTON_POSITION_1 = 1001;
    private static final int BUTTON_POSITION_2 = 1002;
    private static final int BUTTON_POSITION_3 = 1003;
    private static final int BUTTON_TYPE_PREVIOUS = 3;
    private static final int BUTTON_TYPE_NEXT = 4;
    private static final int BUTTON_TYPE_PLAY_PAUSE = 5;

    private static final long ACTIONS =
            PlaybackState.ACTION_PLAY
            | PlaybackState.ACTION_PAUSE
            | PlaybackState.ACTION_PLAY_PAUSE
            | PlaybackState.ACTION_STOP
            | PlaybackState.ACTION_SEEK_TO
            | PlaybackState.ACTION_SKIP_TO_NEXT
            | PlaybackState.ACTION_SKIP_TO_PREVIOUS;

    /** Название, исполнитель, альбом, длительность в миллисекундах. */
    private static final String[][] TRACKS = {
        {"Ночная трасса", "CarMedia", "Playground", "213000"},
        {"Тихий город", "CarMedia", "Playground", "184000"},
        {"Дорога домой", "CarMedia", "Playground", "241000"},
    };

    private MediaSession mSession;
    private int mTrack;
    private boolean mPlaying = true;
    private long mBasePosition;
    private long mBaseAt;

    private final MediaSession.Callback mCallback = new MediaSession.Callback() {
        @Override public void onPlay() { setPlaying(true); }
        @Override public void onPause() { setPlaying(false); }
        @Override public void onStop() { setPlaying(false); }
        @Override public void onSkipToNext() { step(1); }
        @Override public void onSkipToPrevious() { step(-1); }
        @Override public void onSeekTo(long position) {
            mBasePosition = position < 0 ? 0 : position;
            mBaseAt = SystemClock.elapsedRealtime();
            publishState();
        }
    };

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        try {
            mSession = new MediaSession(this, "CarMediaLocal");
            mSession.setCallback(mCallback);
            mSession.setExtras(sessionExtras());
            mBasePosition = 0;
            mBaseAt = SystemClock.elapsedRealtime();
            publishMetadata();
            publishState();
            mSession.setActive(true);
            Log.i(TAG, "сессия поднята, трек: " + TRACKS[mTrack][0]);
        } catch (Throwable t) {
            Log.e(TAG, "не смог поднять медиасессию", t);
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String cmd = intent == null ? null : intent.getStringExtra("cmd");
        if (cmd != null && mSession != null) {
            if ("play".equals(cmd)) {
                setPlaying(true);
            } else if ("pause".equals(cmd)) {
                setPlaying(false);
            } else if ("next".equals(cmd)) {
                step(1);
            } else if ("prev".equals(cmd)) {
                step(-1);
            } else {
                Log.w(TAG, "не знаю команду: " + cmd);
            }
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        if (mSession != null) {
            mSession.setActive(false);
            mSession.release();
            mSession = null;
        }
        super.onDestroy();
    }

    private void setPlaying(boolean playing) {
        if (mPlaying == playing) {
            publishState();
            return;
        }
        mBasePosition = position();
        mBaseAt = SystemClock.elapsedRealtime();
        mPlaying = playing;
        publishState();
        Log.i(TAG, playing ? "играем" : "пауза");
    }

    private void step(int delta) {
        mTrack = (mTrack + delta + TRACKS.length) % TRACKS.length;
        mBasePosition = 0;
        mBaseAt = SystemClock.elapsedRealtime();
        publishMetadata();
        publishState();
        Log.i(TAG, "трек: " + TRACKS[mTrack][0]);
    }

    private long duration() {
        try {
            return Long.parseLong(TRACKS[mTrack][3]);
        } catch (NumberFormatException e) {
            return 200000L;
        }
    }

    private long position() {
        long pos = mBasePosition;
        if (mPlaying) {
            pos += SystemClock.elapsedRealtime() - mBaseAt;
        }
        long total = duration();
        if (total > 0 && pos >= total) {
            pos = pos % total;
            mBasePosition = pos;
            mBaseAt = SystemClock.elapsedRealtime();
        }
        return pos;
    }

    private void publishState() {
        if (mSession == null) {
            return;
        }
        long now = SystemClock.elapsedRealtime();
        PlaybackState state = new PlaybackState.Builder()
                .setActions(ACTIONS)
                .setState(mPlaying ? PlaybackState.STATE_PLAYING : PlaybackState.STATE_PAUSED,
                        position(), mPlaying ? 1.0f : 0.0f, now)
                .build();
        mSession.setPlaybackState(state);
    }

    private void publishMetadata() {
        if (mSession == null) {
            return;
        }
        String[] track = TRACKS[mTrack];
        MediaMetadata metadata = new MediaMetadata.Builder()
                .putString(MediaMetadata.METADATA_KEY_MEDIA_ID, "carmedia-local-" + mTrack)
                .putString(MediaMetadata.METADATA_KEY_TITLE, track[0])
                .putString(MediaMetadata.METADATA_KEY_DISPLAY_TITLE, track[0])
                .putString(MediaMetadata.METADATA_KEY_ARTIST, track[1])
                .putString(MediaMetadata.METADATA_KEY_DISPLAY_SUBTITLE, track[1])
                .putString(MediaMetadata.METADATA_KEY_ALBUM, track[2])
                // MediaSessionOptions.MEDIA_METADATA_GENRE_MUSIC
                .putString(MediaMetadata.METADATA_KEY_GENRE, "music")
                .putLong(MediaMetadata.METADATA_KEY_DURATION, duration())
                .build();
        mSession.setMetadata(metadata);
    }

    /** Кнопка нижнего ряда карточки: позиция, тип, включена. */
    private static Bundle button(int position, int type) {
        Bundle bundle = new Bundle();
        bundle.putInt(EXTRA_BUTTON_POSITION, position);
        bundle.putInt(EXTRA_BUTTON_TYPE, type);
        bundle.putBoolean(EXTRA_BUTTON_ENABLED, true);
        bundle.putBoolean(EXTRA_BUTTON_KEEP_IN_MINI_CARD, false);
        return bundle;
    }

    /**
     * Без mediaBarDisplayType > 0 медиацентр считает источник неподдерживающим карточку
     * (MediaBarUtils.isSupportMediaBar), без mediaControlState == 0 - неуправляемым
     * (ExtrasBundleUtils.isAppControllable), и в обоих случаях сбрасывает активный источник.
     */
    private static Bundle sessionExtras() {
        Bundle extras = new Bundle();
        extras.putInt(EXTRA_MEDIA_TYPE, MEDIA_TYPE_MUSIC);
        extras.putInt(EXTRA_MEDIA_BAR_DISPLAY_TYPE, MEDIA_BAR_DISPLAY_TYPE_DEFAULT);
        extras.putInt(EXTRA_MEDIA_CONTROL_STATE, MEDIA_CONTROL_STATE_CONTROLLABLE);
        extras.putInt(EXTRA_APP_TYPE, APP_TYPE_CAR);
        ArrayList<Bundle> buttons = new ArrayList<Bundle>();
        buttons.add(button(BUTTON_POSITION_1, BUTTON_TYPE_PREVIOUS));
        buttons.add(button(BUTTON_POSITION_2, BUTTON_TYPE_PLAY_PAUSE));
        buttons.add(button(BUTTON_POSITION_3, BUTTON_TYPE_NEXT));
        extras.putParcelableArrayList(EXTRA_BUTTON_SETTINGS, buttons);
        return extras;
    }
}
'''

MANIFEST_ANCHOR = """        <service
            android:name=".app.MeshService"
            android:exported="false"
            android:directBootAware="true"/>
"""

MANIFEST_NEW = MANIFEST_ANCHOR + """
        <!--
            carmedia (круг 66): локальный источник музыки для карточки плеера.
            exported=true нужен только для ручной проверки с консоли
            (am startservice с параметром es cmd next), других вызывающих у службы нет.
            Двойной дефис внутри XML-комментария запрещён, поэтому пример команды здесь без него.
        -->
        <service
            android:name=".app.LocalMediaService"
            android:exported="true"
            android:directBootAware="true"/>
"""

BOOT_ANCHOR = """        markProvisioned(context);
        context.startService(new Intent(context, MeshService.class));
"""

BOOT_NEW = """        markProvisioned(context);
        context.startService(new Intent(context, MeshService.class));
        // carmedia (круг 66): локальный источник музыки, иначе карточка плеера над нижним
        // баром остаётся пустой - играющей сессии в образе нет ни одной.
        context.startService(new Intent(context, LocalMediaService.class));
"""


def write_local_media():
    if not LIMESH.is_dir():
        fail("не найден каталог limesh: " + str(LIMESH))
    if MEDIA_SRC.is_file():
        old = MEDIA_SRC.read_text(encoding="utf-8")
        if old == LOCAL_MEDIA_JAVA:
            print("LocalMediaService.java: уже на месте и совпадает, пропускаю")
            return
        fail("LocalMediaService.java уже есть, но отличается от ожидаемого. "
             "Разберись руками, файл не тронут: " + str(MEDIA_SRC))
    MEDIA_SRC.write_text(LOCAL_MEDIA_JAVA, encoding="utf-8")
    print("LocalMediaService.java: создан (%d байт)" % len(LOCAL_MEDIA_JAVA.encode("utf-8")))


def patch_manifest():
    if not MANIFEST.is_file():
        fail("не найден " + str(MANIFEST))
    src = MANIFEST.read_text(encoding="utf-8")
    if ".app.LocalMediaService" in src:
        print("AndroidManifest.xml: служба уже объявлена, пропускаю")
        return
    if src.count(MANIFEST_ANCHOR) != 1:
        fail("AndroidManifest.xml: не нашёл объявление .app.MeshService в ожидаемом виде")
    MANIFEST.write_text(src.replace(MANIFEST_ANCHOR, MANIFEST_NEW, 1), encoding="utf-8")
    print("AndroidManifest.xml: объявлена служба .app.LocalMediaService")


def patch_boot():
    if not BOOT.is_file():
        fail("не найден " + str(BOOT))
    src = BOOT.read_text(encoding="utf-8")
    if "LocalMediaService.class" in src:
        print("BootReceiver.java: запуск уже добавлен, пропускаю")
        return
    if src.count(BOOT_ANCHOR) != 1:
        fail("BootReceiver.java: не нашёл запуск MeshService в ожидаемом виде")
    BOOT.write_text(src.replace(BOOT_ANCHOR, BOOT_NEW, 1), encoding="utf-8")
    print("BootReceiver.java: LocalMediaService поднимается после загрузки")


def main():
    if not ROOT.is_dir():
        fail("не найдено дерево сборки: " + str(ROOT))
    patch_icar()
    write_local_media()
    patch_manifest()
    patch_boot()
    print()
    print("Обе половинки нужны вместе: одна только заглушка питания или один только источник")
    print("карточку не заполнят. Правка limesh не требует изменений в Android.bp:")
    print("там уже srcs: [\"src/**/*.java\"].")


if __name__ == "__main__":
    main()
