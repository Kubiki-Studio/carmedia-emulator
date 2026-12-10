package com.carmedia.limesh.app;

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
 * Это источник метаданных и состояния, без аудиофайлов.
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
