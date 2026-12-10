package com.carmedia.limesh;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.Charset;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Хранилище сигналов VSS: спецификация из LiAutoXSignal.json плюс текущие значения
 * и подписки на изменения. Значения хранятся строками — так их отдаёт настоящий mesh-vss
 * (клиентский Converter читает value как строку).
 */
public class VssStore {

    private static final Charset UTF8 = Charset.forName("UTF-8");

    /** Описание сигнала из спецификации. */
    public static final class Spec {
        public final String path;
        public final String datatype;   // string, int32, double, boolean, …
        public final String type;       // sensor, actuator, attribute
        public final String unit;
        public final String description;
        public final String def;
        Spec(String path, String datatype, String type, String unit, String description, String def) {
            this.path = path; this.datatype = datatype; this.type = type;
            this.unit = unit; this.description = description; this.def = def;
        }
    }

    public interface Listener {
        void onChanged(String path, String value, double ts);
    }

    private final Map<String, Spec> specs = new LinkedHashMap<String, Spec>();
    private final Map<String, String> values = new ConcurrentHashMap<String, String>();
    private final Map<String, Double> stamps = new ConcurrentHashMap<String, Double>();
    /** Точные подписки: путь → слушатели. */
    private final Map<String, CopyOnWriteArrayList<Listener>> exact = new ConcurrentHashMap<String, CopyOnWriteArrayList<Listener>>();
    /** Шаблонные подписки: regexp пути → слушатели. */
    private final List<Object[]> patterns = new CopyOnWriteArrayList<Object[]>();

    // ---------- загрузка ----------

    /** Разобрать LiAutoXSignal.json и создать все сигналы со значениями по умолчанию. */
    public int loadSpec(File file) throws IOException {
        String text = read(new FileInputStream(file));
        Object root = Json.parse(text);
        Map<String, Object> m = Json.asMap(root);
        Object vehicle = m.get("Vehicle");
        if (vehicle == null) throw new IOException("в спецификации нет узла Vehicle");
        walk(Json.asMap(vehicle), "Vehicle");
        for (Spec s : specs.values()) {
            values.put(s.path, s.def != null ? s.def : defaultFor(s.datatype));
            stamps.put(s.path, Double.valueOf(0));
        }
        return specs.size();
    }

    private void walk(Map<String, Object> node, String path) {
        Object children = node.get("children");
        if (children instanceof Map) {
            for (Map.Entry<String, Object> e : Json.asMap(children).entrySet()) {
                if (e.getValue() instanceof Map) walk(Json.asMap(e.getValue()), path + "." + e.getKey());
            }
            return;
        }
        String type = Json.str(node.get("type"));
        if (type == null || "branch".equals(type)) return;
        specs.put(path, new Spec(path,
                Json.str(node.get("datatype")),
                type,
                Json.str(node.get("unit")),
                Json.str(node.get("description")),
                node.get("default") == null ? null : Json.str(node.get("default"))));
    }

    /** Догрузить значения из файла вида {"Vehicle.X.Y": "42", …}. */
    public int loadSeed(File file) throws IOException {
        if (!file.isFile()) return 0;
        Object root = Json.parse(read(new FileInputStream(file)));
        int n = 0;
        for (Map.Entry<String, Object> e : Json.asMap(root).entrySet()) {
            set(e.getKey(), Json.str(e.getValue()), false);
            n++;
        }
        return n;
    }

    private static String read(InputStream in) throws IOException {
        try {
            ByteArrayOutputStream bos = new ByteArrayOutputStream(1 << 20);
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) bos.write(buf, 0, n);
            return new String(bos.toByteArray(), UTF8);
        } finally {
            try { in.close(); } catch (IOException ignored) {}
        }
    }

    private static String defaultFor(String datatype) {
        if (datatype == null) return "";
        if (datatype.startsWith("int") || datatype.startsWith("uint")) return "0";
        if ("double".equals(datatype) || "float".equals(datatype)) return "0";
        if ("boolean".equals(datatype)) return "false";
        return "";
    }

    // ---------- доступ ----------

    public boolean has(String path) { return specs.containsKey(path) || values.containsKey(path); }

    public Spec spec(String path) { return specs.get(path); }

    public String get(String path) { return values.get(path); }

    public double ts(String path) {
        Double d = stamps.get(path);
        return d == null ? 0 : d.doubleValue();
    }

    public List<String> paths() { return new ArrayList<String>(specs.keySet()); }

    public int size() { return specs.size(); }

    /**
     * Записать значение; при изменении поставить рассылку в очередь и сразу вернуться.
     *
     * Раньше подписчиков звали прямо из потока того, кто позвал set(). А подписчики ходят в
     * машину через binder (VhalBridge) и пишут в сокет клиента (VssMapService),
     * и у этих действий нет верхней границы по времени. Из-за этого рассылка
     * com.carmedia.limesh.SET висела до самого таймаута: ControlReceiver.onReceive выполняется
     * на главном потоке приложения.
     */
    public void set(String path, String value, boolean notify) {
        if (value == null) value = "";
        String old = values.put(path, value);
        double ts = System.currentTimeMillis() / 1000.0;
        stamps.put(path, Double.valueOf(ts));
        if (!notify) return;
        if (value.equals(old)) return;
        enqueue(path, value, ts);
    }

    public void set(String path, String value) { set(path, value, true); }

    // ---------- очередь рассылки ----------

    /** Сколько разных путей может ждать рассылки. Повторы по одному пути схлопываются. */
    private static final int PENDING_LIMIT = 4096;

    private static final class Ev {
        final String path;
        String value;
        double ts;
        Ev(String path, String value, double ts) { this.path = path; this.value = value; this.ts = ts; }
    }

    private final java.util.LinkedHashMap<String, Ev> pending = new java.util.LinkedHashMap<String, Ev>();
    private final Object pendingLock = new Object();
    private Thread dispatcher;
    private long dropped;

    private void enqueue(String path, String value, double ts) {
        synchronized (pendingLock) {
            Ev e = pending.get(path);
            if (e != null) {
                e.value = value;
                e.ts = ts;
            } else if (pending.size() >= PENDING_LIMIT) {
                dropped++;
                if (dropped % 1000 == 1) Log.w("очередь рассылки переполнена, отброшено " + dropped);
                return;
            } else {
                pending.put(path, new Ev(path, value, ts));
            }
            if (dispatcher == null) {
                dispatcher = new Thread(new Runnable() { public void run() { dispatchLoop(); } }, "limesh-vss");
                dispatcher.setDaemon(true);
                dispatcher.start();
            }
            pendingLock.notifyAll();
        }
    }

    private void dispatchLoop() {
        while (true) {
            Ev e;
            synchronized (pendingLock) {
                while (pending.isEmpty()) {
                    try { pendingLock.wait(); } catch (InterruptedException ie) { return; }
                }
                java.util.Iterator<Ev> it = pending.values().iterator();
                e = it.next();
                it.remove();
            }
            fire(e.path, e.value, e.ts);
        }
    }

    private void fire(String path, String value, double ts) {
        CopyOnWriteArrayList<Listener> ls = exact.get(path);
        if (ls != null) for (Listener l : ls) safe(l, path, value, ts);
        for (Object[] pat : patterns) {
            if (((java.util.regex.Pattern) pat[0]).matcher(path).matches()) {
                safe((Listener) pat[1], path, value, ts);
            }
        }
    }

    private void safe(Listener l, String path, String value, double ts) {
        try { l.onChanged(path, value, ts); } catch (Exception e) { Log.e("подписчик упал на " + path, e); }
    }

    // ---------- подписки ----------

    public void subscribe(String path, Listener l) {
        CopyOnWriteArrayList<Listener> ls = exact.get(path);
        if (ls == null) {
            ls = new CopyOnWriteArrayList<Listener>();
            CopyOnWriteArrayList<Listener> prev = ((ConcurrentHashMap<String, CopyOnWriteArrayList<Listener>>) exact).putIfAbsent(path, ls);
            if (prev != null) ls = prev;
        }
        ls.add(l);
    }

    /** Подписка на любые изменения хранилища. */
    public void subscribeAll(Listener l) {
        patterns.add(new Object[]{ java.util.regex.Pattern.compile(".*"), l, "*" });
    }

    public void subscribePattern(String templatePath, Listener l) {
        patterns.add(new Object[]{ java.util.regex.Pattern.compile(templateToRegex(templatePath)), l, templatePath });
    }

    public void unsubscribe(Listener l) {
        for (CopyOnWriteArrayList<Listener> ls : exact.values()) ls.remove(l);
        List<Object[]> drop = new LinkedList<Object[]>();
        for (Object[] p : patterns) if (p[1] == l) drop.add(p);
        patterns.removeAll(drop);
    }

    /** Vehicle.{{AccountId}}.CarSettings.X → regexp с любым значением вместо {{…}}. */
    public static String templateToRegex(String template) {
        StringBuilder b = new StringBuilder("^");
        int i = 0;
        while (i < template.length()) {
            int open = template.indexOf("{{", i);
            if (open < 0) { b.append(java.util.regex.Pattern.quote(template.substring(i))); break; }
            int close = template.indexOf("}}", open);
            if (close < 0) { b.append(java.util.regex.Pattern.quote(template.substring(i))); break; }
            if (open > i) b.append(java.util.regex.Pattern.quote(template.substring(i, open)));
            b.append("[^.]+");
            i = close + 2;
        }
        return b.append("$").toString();
    }

    /** Подставить значения переменных шаблона: {{AccountId}} + {"AccountId":"1"} → путь. */
    public static String resolveTemplate(String template, Map<String, Object> vars) {
        String out = template;
        if (vars != null) {
            for (Map.Entry<String, Object> e : vars.entrySet()) {
                out = out.replace("{{" + e.getKey() + "}}", Json.str(e.getValue()));
            }
        }
        return out;
    }

    /** Все существующие пути, подходящие под шаблон. */
    public List<String> matching(String templatePath) {
        List<String> out = new ArrayList<String>();
        java.util.regex.Pattern p = java.util.regex.Pattern.compile(templateToRegex(templatePath));
        for (String path : values.keySet()) if (p.matcher(path).matches()) out.add(path);
        Collections.sort(out);
        return out;
    }
}
