package com.carmedia.limesh;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Сервис veh.&lt;domain&gt;.vss.rpc.server: методы get/getBatch/set/setBatch/
 * getByTemplatePath/setByTemplatePath/offChange и подписки change/changeTemplate.
 */
public class VssService implements RpcService {

    private final VssStore store;
    /** Значение по умолчанию для незаданных переменных шаблона, обычно идентификатор аккаунта. */
    private volatile String defaultAccountId = "0";
    /** Отдавать ли текущее значение сразу при подписке. */
    private volatile boolean emitOnSubscribe = true;

    private final Map<String, Reg> byId = new ConcurrentHashMap<String, Reg>();
    private final Map<String, Reg> byKey = new ConcurrentHashMap<String, Reg>();

    public VssService(VssStore store) { this.store = store; }

    public void setDefaultAccountId(String id) { this.defaultAccountId = id; }
    public void setEmitOnSubscribe(boolean v) { this.emitOnSubscribe = v; }

    private static final class Reg {
        final String id, appId, path, key;
        final boolean template;
        final VssStore.Listener listener;
        Reg(String id, String appId, String path, String key, boolean template, VssStore.Listener l) {
            this.id = id; this.appId = appId; this.path = path; this.key = key;
            this.template = template; this.listener = l;
        }
    }

    // ---------- обычные вызовы ----------

    public List<Object> call(String name, List<Object> args) throws Exception {
        if ("get".equals(name)) {
            String appId = str(args, 0);
            String path = resolve(str(args, 1));
            List<Object> out = Json.list();
            out.add(settings(appId, path));
            return out;
        }
        if ("getBatch".equals(name)) {
            String appId = str(args, 0);
            List<Object> paths = args.size() > 1 && args.get(1) instanceof List ? Json.asList(args.get(1)) : Json.list();
            List<Object> items = Json.list();
            for (Object p : paths) items.add(item(resolve(Json.str(p))));
            Map<String, Object> batch = Json.map();
            batch.put("appId", appId);
            batch.put("items", items);
            List<Object> out = Json.list();
            out.add(batch);
            return out;
        }
        if ("getByTemplatePath".equals(name)) {
            String appId = str(args, 0);
            String path = resolveTemplate(str(args, 1), args.size() > 2 ? args.get(2) : null);
            List<Object> out = Json.list();
            out.add(settings(appId, path));
            return out;
        }
        if ("set".equals(name)) {
            String path = resolve(str(args, 1));
            String value = str(args, 2);
            apply(path, value);
            return Json.list();
        }
        if ("setByTemplatePath".equals(name)) {
            String path = resolveTemplate(str(args, 1), args.size() > 3 ? args.get(3) : null);
            apply(path, str(args, 2));
            return Json.list();
        }
        if ("setBatch".equals(name)) {
            List<Object> rows = args.size() > 1 && args.get(1) instanceof List ? Json.asList(args.get(1)) : Json.list();
            for (Object row : rows) {
                if (!(row instanceof List)) continue;
                List<Object> r = Json.asList(row);
                if (r.size() < 2) continue;
                apply(resolve(Json.str(r.get(0))), Json.str(r.get(1)));
            }
            return Json.list();
        }
        if ("offChange".equals(name)) {
            String key = key(str(args, 0), resolve(str(args, 1)));
            Reg reg = byKey.remove(key);
            if (reg != null) {
                byId.remove(reg.id);
                store.unsubscribe(reg.listener);
                Log.i("отписка " + key);
            }
            return Json.list();
        }
        Log.w("неизвестный метод vss: " + name + " " + Json.write(args));
        throw new IllegalArgumentException("404 Not Found:" + name);
    }

    // ---------- подписки ----------

    public List<Object> subscribe(String name, List<Object> args, final Emitter emitter) throws Exception {
        final String appId = str(args, 0);
        final String rawPath = str(args, 1);
        final boolean template = "changeTemplate".equals(name);
        final String path = template ? rawPath : resolve(rawPath);

        VssStore.Listener listener = new VssStore.Listener() {
            public void onChanged(String p, String value, double ts) {
                List<Object> result = Json.list();
                result.add(settingsOf(appId, p, value, ts));
                emitter.emit(result);
            }
        };
        Reg reg = new Reg(emitter.id(), appId, path, key(appId, path), template, listener);
        Reg old = byKey.put(reg.key, reg);
        if (old != null) { byId.remove(old.id); store.unsubscribe(old.listener); }
        byId.put(reg.id, reg);

        if (template) store.subscribePattern(path, listener);
        else store.subscribe(path, listener);

        Log.i("подписка " + name + " " + appId + " " + path);

        if (!emitOnSubscribe || template) return null;
        List<Object> first = Json.list();
        first.add(settings(appId, path));
        return first;
    }

    public void unsubscribe(String id) {
        Reg reg = byId.remove(id);
        if (reg == null) return;
        byKey.remove(reg.key, reg);
        store.unsubscribe(reg.listener);
        Log.i("снята подписка " + reg.key);
    }

    // ---------- вспомогательное ----------

    private void apply(String path, String value) {
        if (path == null) return;
        if (!store.has(path)) Log.w("запись в неизвестный сигнал " + path);
        store.set(path, value, true);
        Log.i("set " + path + " = " + value);
    }

    private String str(List<Object> args, int i) {
        return i < args.size() ? Json.str(args.get(i)) : null;
    }

    private String key(String appId, String path) { return appId + "|" + path; }

    /** Подставить в путь идентификатор аккаунта, если остался placeholder. */
    private String resolve(String path) {
        if (path == null) return null;
        if (path.indexOf("{{") < 0) return path;
        Map<String, Object> vars = Json.map();
        vars.put("AccountId", defaultAccountId);
        String out = VssStore.resolveTemplate(path, vars);
        return out.indexOf("{{") < 0 ? out : out.replaceAll("\\{\\{[^}]*\\}\\}", defaultAccountId);
    }

    private String resolveTemplate(String template, Object varsObj) {
        Map<String, Object> vars = varsObj instanceof Map ? Json.asMap(varsObj) : Json.map();
        String out = VssStore.resolveTemplate(template, vars);
        return resolve(out);
    }

    private Map<String, Object> item(String path) {
        Map<String, Object> m = Json.map();
        m.put("path", path);
        m.put("value", store.has(path) ? store.get(path) : "");
        m.put("ts", Double.valueOf(store.ts(path)));
        m.put("meta", Json.map());
        return m;
    }

    private Map<String, Object> settings(String appId, String path) {
        Map<String, Object> m = item(path);
        m.put("appId", appId);
        return m;
    }

    private Map<String, Object> settingsOf(String appId, String path, String value, double ts) {
        Map<String, Object> m = Json.map();
        m.put("appId", appId);
        m.put("path", path);
        m.put("value", value);
        m.put("ts", Double.valueOf(ts));
        m.put("meta", Json.map());
        return m;
    }

    public List<String> knownPaths() { return new ArrayList<String>(store.paths()); }
}
