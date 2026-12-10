package com.carmedia.limesh;

import java.util.List;
import java.util.Map;

/**
 * Сервис veh.&lt;domain&gt;.settings.rpc.server: те же значения, что и у VSS, но своя обёртка ответа
 * ({appId, path, value, update}). Настройки живут в том же хранилище сигналов.
 */
public class SettingsService implements RpcService {

    private final VssStore store;
    private volatile String defaultAccountId = "0";

    public SettingsService(VssStore store) { this.store = store; }

    public void setDefaultAccountId(String id) { this.defaultAccountId = id; }

    public List<Object> call(String name, List<Object> args) throws Exception {
        String appId = arg(args, 0);
        String path = resolve(arg(args, 1));
        if ("get".equals(name)) {
            List<Object> out = Json.list();
            out.add(entry(appId, path));
            return out;
        }
        if ("set".equals(name)) {
            store.set(path, arg(args, 2), true);
            Log.i("settings set " + path + " = " + arg(args, 2));
            return Json.list();
        }
        throw new IllegalArgumentException("404 Not Found:" + name);
    }

    public List<Object> subscribe(String name, List<Object> args, Emitter emitter) throws Exception {
        Log.w("settings: подписка " + name + " не поддержана");
        return null;
    }

    public void unsubscribe(String id) { }

    private Map<String, Object> entry(String appId, String path) {
        Map<String, Object> m = Json.map();
        m.put("appId", appId);
        m.put("path", path);
        m.put("value", store.has(path) ? store.get(path) : "");
        return m;
    }

    private String arg(List<Object> args, int i) { return i < args.size() ? Json.str(args.get(i)) : null; }

    private String resolve(String path) {
        if (path == null || path.indexOf("{{") < 0) return path;
        return path.replaceAll("\\{\\{[^}]*\\}\\}", defaultAccountId);
    }
}
