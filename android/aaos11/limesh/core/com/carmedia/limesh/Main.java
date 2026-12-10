package com.carmedia.limesh;

import java.io.File;

/**
 * Запуск сервера на десктопе — для отладки протокола против настоящего клиентского SDK.
 *
 *   java -cp out com.carmedia.limesh.Main --spec LiAutoXSignal.json [--seed seed.json]
 *        [--port 52600] [--domain hu-f] [--debug]
 */
public final class Main {

    public static void main(String[] args) throws Exception {
        String spec = null, seed = null, domain = "hu-f";
        int port = 52600;
        for (int i = 0; i < args.length; i++) {
            String a = args[i];
            if ("--spec".equals(a)) spec = args[++i];
            else if ("--seed".equals(a)) seed = args[++i];
            else if ("--port".equals(a)) port = Integer.parseInt(args[++i]);
            else if ("--domain".equals(a)) domain = args[++i];
            else if ("--debug".equals(a)) Log.level = Log.DEBUG;
            else { System.err.println("не понял аргумент " + a); System.exit(2); }
        }
        if (spec == null) { System.err.println("нужен --spec путь/к/LiAutoXSignal.json"); System.exit(2); }

        VssStore store = new VssStore();
        int n = store.loadSpec(new File(spec));
        Log.i("сигналов в спецификации: " + n);
        if (seed != null) Log.i("значений из seed: " + store.loadSeed(new File(seed)));

        VssService vss = new VssService(store);
        MeshServer server = new MeshServer(port);
        server.register("veh." + domain + ".vss.rpc.server", vss);
        server.register("veh." + domain + ".settings.rpc.server", new SettingsService(store));
        server.register("veh." + domain + ".topic.rpc.server", new QuietService("topic"));
        server.register("veh." + domain + ".configurator.rpc.server", new QuietService("configurator"));
        server.setStreamFallback(new SilentService());
        server.registerStreamSuffix(".vss.vssMap", new VssMapService(store, domain + "-vss"));
        server.start();

        // Демо-движение: скорость и температура меняются, чтобы видеть подписки.
        Thread ticker = new Thread(() -> {
            double t = 0;
            while (true) {
                try { Thread.sleep(1000); } catch (InterruptedException e) { return; }
                t += 1;
                store.set("Vehicle.Speed", String.valueOf((int) (60 + 20 * Math.sin(t / 10))));
                store.set("Vehicle.AmbientAirTemperature", String.valueOf(Math.round((21 + 3 * Math.sin(t / 30)) * 10) / 10.0));
            }
        }, "limesh-ticker");
        ticker.setDaemon(true);
        ticker.start();
    }
}
