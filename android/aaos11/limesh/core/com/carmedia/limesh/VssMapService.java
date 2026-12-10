package com.carmedia.limesh;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Канал veh.&lt;VIN&gt;.&lt;domain&gt;.vss.vssMap — репликация карты сигналов по scuttlebutt.
 * Так за данными ходит DataCenter, а через него лаунчер и карточки.
 *
 * На проводе три вида элементов:
 *   объект  {"id":…, "clock":{источник: время}, "meta":…}  — слепок часов
 *   массив  [[path, value, keyVars, meta, setIfNotEqual], ts, sourceId] — обновление
 *   строка  "SYNC" — обмен историей закончен
 */
public class VssMapService implements StreamService {

    private static final String SYNC = "SYNC";
    /** Сколько обновлений класть в одну посылку, чтобы не собирать кадр на мегабайты. */
    private static final int CHUNK = 200;

    private final VssStore store;
    private final String sourceId;
    private final Map<String, Peer> peers = new ConcurrentHashMap<String, Peer>();
    private final Map<String, VssStore.Listener> listeners = new ConcurrentHashMap<String, VssStore.Listener>();

    public VssMapService(VssStore store, String sourceId) {
        this.store = store;
        this.sourceId = sourceId;
    }

    public void onOpen(final Peer peer) {
        peers.put(peer.key(), peer);
        Log.i("vssMap: подключился " + peer.peerUri());
        peer.send(digest());
        // Клиент свой слепок не присылает, поэтому историю отдаём сразу: у него всё равно пусто.
        sendHistory(peer, Json.map());
        peer.send(SYNC);
        subscribe(peer);
    }

    public void onData(Peer peer, Object item) {
        if (item instanceof Map) {
            Map<String, Object> d = Json.asMap(item);
            Object clock = d.get("clock");
            Log.i("vssMap: слепок от " + Json.str(d.get("id")) + ", часы " + Json.write(clock));
            sendHistory(peer, clock instanceof Map ? Json.asMap(clock) : Json.map());
            peer.send(SYNC);
            subscribe(peer);
            return;
        }
        if (item instanceof List) {
            applyUpdate(Json.asList(item));
            return;
        }
        if (SYNC.equals(item)) {
            Log.i("vssMap: клиент " + peer.peerUri() + " синхронизирован");
            return;
        }
        Log.w("vssMap: непонятный элемент " + Json.write(item));
    }

    public void onClose(Peer peer) {
        peers.remove(peer.key());
        VssStore.Listener l = listeners.remove(peer.key());
        if (l != null) store.unsubscribe(l);
        Log.i("vssMap: отключился " + peer.peerUri());
    }

    // ---------- отправка ----------

    private Map<String, Object> digest() {
        Map<String, Object> clock = Json.map();
        clock.put(sourceId, Double.valueOf(now()));
        Map<String, Object> d = Json.map();
        d.put("id", sourceId);
        d.put("clock", clock);
        d.put("meta", null);
        return d;
    }

    /** Отдать клиенту всё, чего у него ещё нет по нашим часам. */
    private void sendHistory(Peer peer, Map<String, Object> peerClock) {
        double since = 0;
        Object v = peerClock.get(sourceId);
        if (v instanceof Number) since = ((Number) v).doubleValue();

        List<String> paths = store.paths();
        int sent = 0;
        List<Object> batch = new ArrayList<Object>(CHUNK);
        for (String path : paths) {
            String value = store.get(path);
            if (value == null || value.length() == 0) continue;
            double ts = tsMillis(path);
            if (ts <= since) continue;
            batch.add(update(path, value, ts));
            sent++;
            if (batch.size() >= CHUNK) { flush(peer, batch); batch = new ArrayList<Object>(CHUNK); }
        }
        if (!batch.isEmpty()) flush(peer, batch);
        Log.i("vssMap: отдал историю, обновлений " + sent + " из " + paths.size());
    }

    private void flush(Peer peer, List<Object> batch) {
        for (Object u : batch) peer.send(u);
    }

    /** [[path, value, keyVars, meta, setIfNotEqual], ts, sourceId] */
    private List<Object> update(String path, String value, double ts) {
        List<Object> body = Json.list();
        body.add(path);
        body.add(value);
        body.add(null);
        body.add(Json.map());
        body.add(Boolean.FALSE);

        List<Object> u = Json.list();
        u.add(body);
        u.add(Double.valueOf(ts));
        u.add(sourceId);
        return u;
    }

    /** Слать клиенту дальнейшие изменения хранилища. */
    private void subscribe(final Peer peer) {
        if (listeners.containsKey(peer.key())) return;
        VssStore.Listener l = new VssStore.Listener() {
            public void onChanged(String path, String value, double ts) {
                Peer p = peers.get(peer.key());
                if (p == null) return;
                p.send(update(path, value, ts <= 0 ? now() : ts * 1000.0));
            }
        };
        listeners.put(peer.key(), l);
        store.subscribeAll(l);
    }

    // ---------- приём ----------

    private void applyUpdate(List<Object> u) {
        if (u.size() < 1 || !(u.get(0) instanceof List)) {
            Log.w("vssMap: обновление странного вида " + Json.write(u));
            return;
        }
        List<Object> body = Json.asList(u.get(0));
        if (body.isEmpty()) return;
        String path = Json.str(body.get(0));
        Object value = body.size() > 1 ? body.get(1) : null;
        String text = value == null ? "" : (value instanceof String ? (String) value : Json.write(value));
        // Пишем без оповещения: значение пришло от клиента, ему же его возвращать не надо.
        store.set(path, text, false);
        if (Log.level <= Log.DEBUG) Log.d("vssMap: клиент записал " + path + " = " + text);
    }

    private static double now() { return System.currentTimeMillis(); }

    /** Время сигнала в миллисекундах: часы scuttlebutt считают в них. */
    private double tsMillis(String path) {
        double ts = store.ts(path);
        return ts > 0 ? ts * 1000.0 : now();
    }

    private Map<String, Object> emptyMeta() { return new HashMap<String, Object>(); }
}
