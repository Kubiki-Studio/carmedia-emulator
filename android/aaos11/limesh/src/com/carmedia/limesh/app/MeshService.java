package com.carmedia.limesh.app;

import android.app.Service;
import android.content.Intent;
import android.os.IBinder;
import android.os.SystemProperties;

import com.carmedia.limesh.Log;
import com.carmedia.limesh.MeshServer;
import com.carmedia.limesh.QuietService;
import com.carmedia.limesh.SilentService;
import com.carmedia.limesh.SettingsService;
import com.carmedia.limesh.VssMapService;
import com.carmedia.limesh.VssService;
import com.carmedia.limesh.VssStore;

import java.io.File;

/**
 * Держит mesh-сервер на localhost:52600 живым всё время работы системы.
 * Заменяет связку mesh-proxy + mesh-vss, которой нет в образе.
 */
public class MeshService extends Service {

    public static final String TAG = "LiMesh";
    private static final int PORT = 52600;

    /** Открытый тестовый набор сигналов. */
    private static final String[] SPEC_PATHS = { "/system/etc/limesh/test-signals.json" };
    private static final String[] SEED_PATHS = {
        "/system/etc/limesh-seed.json",
    };

    private static MeshService instance;
    private MeshServer server;
    private VssStore store;
    private VssService vss;
    private VhalBridge vhal;

    /** Записать значение прямо в свойство машины (для ручной правки с консоли). */
    public static boolean writeVhal(int prop, String value) {
        MeshService s = instance;
        if (s == null || s.vhal == null) return false;
        return s.vhal.writeExternal(prop, value);
    }

    public static VssStore store() { return instance == null ? null : instance.store; }

    @Override
    public void onCreate() {
        super.onCreate();
        instance = this;
        Log.sink = new Log.Sink() {
            public void write(int level, String msg, Throwable t) {
                switch (level) {
                    case Log.DEBUG: android.util.Log.d(TAG, msg); break;
                    case Log.WARN:  android.util.Log.w(TAG, msg); break;
                    case Log.ERROR: android.util.Log.e(TAG, msg, t); break;
                    default:        android.util.Log.i(TAG, msg);
                }
            }
        };
        if (SystemProperties.getBoolean("persist.limesh.debug", false)) Log.level = Log.DEBUG;

        try {
            startAll();
        } catch (Throwable t) {
            android.util.Log.e(TAG, "не смог поднять mesh-сервер", t);
        }
    }

    private void startAll() throws Exception {
        store = new VssStore();
        File spec = firstExisting(SPEC_PATHS);
        if (spec == null) {
            android.util.Log.e(TAG, "нет файла спецификации сигналов, сервер не поднимаю");
            return;
        }
        Log.i("спецификация: " + spec + ", сигналов: " + store.loadSpec(spec));
        for (String p : SEED_PATHS) {
            File f = new File(p);
            if (f.isFile()) Log.i("значений из " + p + ": " + store.loadSeed(f));
        }

        String domain = SystemProperties.get("persist.domain", "hu-f");
        vss = new VssService(store);
        vss.setDefaultAccountId(SystemProperties.get("persist.sys.account.id", "0"));

        SettingsService settings = new SettingsService(store);
        settings.setDefaultAccountId(SystemProperties.get("persist.sys.account.id", "0"));

        server = new MeshServer(PORT);
        server.register("veh." + domain + ".vss.rpc.server", vss);
        server.register("veh." + domain + ".settings.rpc.server", settings);
        server.register("veh." + domain + ".topic.rpc.server", new QuietService("topic"));
        server.register("veh." + domain + ".configurator.rpc.server", new QuietService("configurator"));
        // Остальные адреса шины (jobService, downloader, uploader, meshProxy и то, что придёт с VIN
        // в имени) отвечают вхолостую: иначе клиенты бесконечно переоткрывают порты.
        server.setStreamFallback(new SilentService());
        // Карта значений: канал veh.<VIN>.<domain>.vss.vssMap, поверх него репликация scuttlebutt.
        // Через него за данными ходит DataCenter, а через него лаунчер и карточки.
        server.registerStreamSuffix(".vss.vssMap", new VssMapService(store, "hu-f-vss"));
        server.start();
        Log.i("mesh-vss поднят, домен " + domain);

        vhal = new VhalBridge(this, store);
        vhal.start();
    }

    private static File firstExisting(String[] paths) {
        for (String p : paths) {
            File f = new File(p);
            if (f.isFile()) return f;
        }
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        if (vhal != null) vhal.stop();
        if (server != null) server.stop();
        instance = null;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
