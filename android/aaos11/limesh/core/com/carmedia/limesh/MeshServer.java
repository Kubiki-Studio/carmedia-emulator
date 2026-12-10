package com.carmedia.limesh;

import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.Charset;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedList;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Замена mesh-proxy + mesh-vss: слушает 52600 и говорит родным протоколом Lixiang.
 *
 * Кадр: varint-длина + UTF-8 JSON.
 * Команда: [id, meta, cmd, sourceUri, destUri, fromPortId, toPortId, ...хвост]
 *   con     [..., replyId]
 *   end     [..., replyId, endOrError?]
 *   sinkEnd [..., payload[], endOrError?]
 *   open    [..., abort?]
 *   req     [..., abort?]
 *   res     [..., replyId, dataList[]]
 * Поверх порт-стрима — RPC: запрос {reqId,name,args,type}, ответ {replyTo,replyAt,result,isPing,error}.
 */
public class MeshServer {

    private static final Charset UTF8 = Charset.forName("UTF-8");
    private static final String CHARSET62 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ";
    /** Как часто мы шлём con по висящему чтению; клиент отваливается по своему readTimeout (5 с). */
    private static final int OUR_CONTINUE_INTERVAL = 3333;
    private static final int DEFAULT_PEER_CONTINUE = 3333;
    private static final int MAX_FRAME = 4 * 1024 * 1024;

    private final int port;
    private final Map<String, RpcService> services = new ConcurrentHashMap<String, RpcService>();
    private final Map<String, StreamService> streams = new ConcurrentHashMap<String, StreamService>();
    /** Потоковый сервис для адресов, оканчивающихся на суффикс (например ".vss.vssMap"). */
    private final Map<String, StreamService> streamSuffixes = new ConcurrentHashMap<String, StreamService>();
    /** Кого подставлять на неизвестный адрес: иначе клиент вечно переоткрывает порт. */
    private volatile RpcService fallback;
    private volatile StreamService streamFallback;
    private final Map<String, Boolean> unknownSeen = new ConcurrentHashMap<String, Boolean>();
    private final ScheduledExecutorService timers = Executors.newScheduledThreadPool(2, r -> {
        Thread t = new Thread(r, "limesh-timer");
        t.setDaemon(true);
        return t;
    });
    private final Random rnd = new Random();
    private final AtomicBoolean running = new AtomicBoolean(false);
    private ServerSocket server;

    public MeshServer(int port) { this.port = port; }

    /** Зарегистрировать сервис под его mesh-URI, например veh.hu-f.vss.rpc.server. */
    public void register(String uri, RpcService service) { services.put(uri, service); }

    /** Обработчик для всех прочих адресов шины; null означает игнорировать такие open. */
    public void setFallback(RpcService service) { this.fallback = service; }

    /** Молчаливая заглушка на все незнакомые адреса. */
    public void setStreamFallback(StreamService service) { this.streamFallback = service; }

    /** Потоковый сервис на точный адрес. */
    public void registerStream(String uri, StreamService service) { streams.put(uri, service); }

    /** Потоковый сервис на все адреса с таким окончанием (адрес содержит VIN, он меняется). */
    public void registerStreamSuffix(String suffix, StreamService service) { streamSuffixes.put(suffix, service); }

    private StreamService streamFor(String uri) {
        StreamService s = streams.get(uri);
        if (s != null) return s;
        for (Map.Entry<String, StreamService> e : streamSuffixes.entrySet()) {
            if (uri.endsWith(e.getKey())) return e.getValue();
        }
        return null;
    }

    public void start() throws IOException {
        server = new ServerSocket();
        server.setReuseAddress(true);
        server.bind(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), port), 64);
        running.set(true);
        Thread acceptor = new Thread(this::acceptLoop, "limesh-accept");
        acceptor.setDaemon(false);
        acceptor.start();
        Log.i("mesh-сервер слушает 127.0.0.1:" + port + ", сервисы: " + services.keySet());
    }

    public void stop() {
        running.set(false);
        try { if (server != null) server.close(); } catch (IOException ignored) {}
        timers.shutdownNow();
    }

    private void acceptLoop() {
        while (running.get()) {
            try {
                Socket s = server.accept();
                s.setTcpNoDelay(true);
                Conn c = new Conn(s);
                Thread t = new Thread(c, "limesh-conn-" + s.getPort());
                t.setDaemon(true);
                t.start();
            } catch (IOException e) {
                if (running.get()) Log.e("accept упал", e);
            }
        }
    }

    private String uid4() {
        StringBuilder b = new StringBuilder(4);
        for (int i = 0; i < 4; i++) b.append(CHARSET62.charAt(rnd.nextInt(62)));
        return b.toString();
    }

    private String shortUuid() {
        return java.util.UUID.randomUUID().toString().replace("-", "");
    }

    // ================= соединение =================

    private final class Conn implements Runnable {
        private final Socket sock;
        private final InputStream in;
        private final OutputStream out;
        private final Map<String, Port> ports = new LinkedHashMap<String, Port>();
        private final Object writeLock = new Object();

        Conn(Socket s) throws IOException {
            this.sock = s;
            this.in = new java.io.BufferedInputStream(s.getInputStream(), 65536);
            this.out = new java.io.BufferedOutputStream(s.getOutputStream(), 65536);
        }

        public void run() {
            Log.i("подключился клиент " + sock.getRemoteSocketAddress());
            // Первый кадр в relay-стриме клиент трактует как рукопожатие (vars) и не маршрутизирует,
            // поэтому шлём его сами, иначе первое настоящее сообщение будет съедено.
            Map<String, Object> hello = Json.map();
            hello.put("vars", Json.map());
            sendRaw(hello);
            try {
                while (!sock.isClosed()) {
                    byte[] frame = readFrame();
                    if (frame == null) break;
                    String text = new String(frame, UTF8);
                    Object parsed;
                    try {
                        parsed = Json.parse(text);
                    } catch (RuntimeException bad) {
                        Log.w("нечитаемый кадр (" + frame.length + " Б): " + preview(text));
                        continue;
                    }
                    if (!(parsed instanceof List)) { Log.w("кадр не массив: " + preview(text)); continue; }
                    try {
                        handle(Json.asList(parsed));
                    } catch (Exception e) {
                        Log.e("ошибка обработки кадра " + preview(text), e);
                    }
                }
            } catch (EOFException eof) {
                Log.i("клиент закрыл соединение " + sock.getRemoteSocketAddress());
            } catch (IOException e) {
                Log.i("соединение оборвано: " + e);
            } finally {
                close();
            }
        }

        private String preview(String t) { return t.length() > 300 ? t.substring(0, 300) + "…" : t; }

        private void close() {
            synchronized (Conn.this) {
                for (Port p : new ArrayList<Port>(ports.values())) p.destroy();
                ports.clear();
            }
            try { sock.close(); } catch (IOException ignored) {}
        }

        // ---- кадры ----

        private byte[] readFrame() throws IOException {
            int len = readVarint();
            if (len < 0) return null;
            if (len > MAX_FRAME) throw new IOException("кадр " + len + " Б больше лимита");
            byte[] buf = new byte[len];
            int off = 0;
            while (off < len) {
                int n = in.read(buf, off, len - off);
                if (n < 0) throw new EOFException();
                off += n;
            }
            return buf;
        }

        private int readVarint() throws IOException {
            int result = 0, shift = 0;
            while (true) {
                int b = in.read();
                if (b < 0) return -1;
                result |= (b & 0x7f) << shift;
                if ((b & 0x80) == 0) return result;
                shift += 7;
                if (shift > 35) throw new IOException("слишком длинный varint");
            }
        }

        void send(List<Object> cmd) { sendRaw(cmd); }

        void sendRaw(Object cmd) {
            byte[] body = Json.write(cmd).getBytes(UTF8);
            try {
                synchronized (writeLock) {
                    int v = body.length;
                    while ((v & ~0x7f) != 0) { out.write((v & 0x7f) | 0x80); v >>>= 7; }
                    out.write(v & 0x7f);
                    out.write(body);
                    out.flush();
                }
                if (Log.level <= Log.DEBUG) Log.d("→ " + preview(new String(body, UTF8)));
            } catch (IOException e) {
                Log.i("не смог отправить, закрываю: " + e);
                try { sock.close(); } catch (IOException ignored) {}
            }
        }

        // ---- разбор команд ----

        private void handle(List<Object> a) {
            if (a.size() < 7) { Log.w("короткая команда: " + a); return; }
            String id = Json.str(a.get(0));
            Map<String, Object> meta = a.get(1) instanceof Map ? Json.asMap(a.get(1)) : Json.map();
            String cmd = Json.str(a.get(2));
            String srcUri = Json.str(a.get(3));   // отправитель = клиент
            String dstUri = Json.str(a.get(4));   // получатель = мы
            String fromPortId = Json.str(a.get(5));
            String toPortId = Json.str(a.get(6));

            if (Log.level <= Log.DEBUG) Log.d("← " + cmd + " " + srcUri + "→" + dstUri + " " + fromPortId + "→" + toPortId + " id=" + id);

            if ("open".equals(cmd)) {
                StreamService stream = streamFor(dstUri);
                RpcService svc = stream == null ? services.get(dstUri) : null;
                if (stream == null && svc == null) {
                    if (unknownSeen.put(dstUri, Boolean.TRUE) == null) {
                        Log.i("незнакомый адрес " + dstUri + " (просил " + srcUri + ")");
                    }
                    stream = streamFallback;
                    if (stream == null) svc = fallback;
                }
                if (stream == null && svc == null) {
                    Log.w("нет сервиса " + dstUri + " (просил " + srcUri + "), игнорирую open");
                    return;
                }
                onOpen(svc, stream, id, meta, srcUri, dstUri, fromPortId);
                return;
            }

            Port p;
            synchronized (Conn.this) { p = ports.get(key(srcUri, fromPortId)); }
            if (p == null) {
                if (!"con".equals(cmd)) Log.w("нет порта для " + cmd + " от " + srcUri + "/" + fromPortId);
                return;
            }
            if (toPortId != null && !toPortId.equals(p.portId)) {
                Log.w("чужой toPortId " + toPortId + " (наш " + p.portId + ")");
                return;
            }

            if ("req".equals(cmd)) {
                p.processMeta(meta);
                Object abort = a.size() >= 8 ? a.get(7) : null;
                if (abort != null) { p.peerReadAborted(id, abort); return; }
                p.addPeerRead(id);
            } else if ("res".equals(cmd)) {
                String replyId = a.size() >= 8 ? Json.str(a.get(7)) : null;
                List<Object> dataList = a.size() >= 9 && a.get(8) instanceof List ? Json.asList(a.get(8)) : Json.list();
                p.onRes(replyId, dataList);
            } else if ("con".equals(cmd)) {
                // клиенту нечего нам сказать — просто держит наше чтение живым
            } else if ("end".equals(cmd)) {
                String replyId = a.size() >= 8 ? Json.str(a.get(7)) : null;
                p.onEnd(replyId);
            } else if ("sinkEnd".equals(cmd)) {
                p.onSinkEnd();
            } else {
                Log.w("неизвестная команда " + cmd);
            }
        }

        private String key(String uri, String portId) { return uri + "|" + portId; }

        private void onOpen(RpcService svc, StreamService stream, String openId, Map<String, Object> meta,
                            String clientUri, String serverUri, String clientPortId) {
            Port p;
            boolean created = false;
            synchronized (Conn.this) {
                String k = key(clientUri, clientPortId);
                p = ports.get(k);
                if (p == null) {
                    p = new Port(this, svc, stream, serverUri, clientUri, clientPortId, uid4());
                    created = true;
                    ports.put(k, p);
                    Log.i("открыт порт " + clientUri + "/" + clientPortId + " → " + serverUri + "/" + p.portId);
                }
            }
            p.processMeta(meta);
            // open клиента — это одновременно его первое чтение
            p.addPeerRead(openId);
            // Первым делом отвечаем con: клиент узнаёт наш portId только из res/con/end/sinkEnd,
            // после чего начнёт принимать наши req.
            p.sendContinue(openId);
            p.startPullingRequests();
            if (created) p.notifyStreamOpen();
        }
    }

    // ================= порт =================

    private final class Port implements RpcService.Emitter, StreamService.Peer {
        final Conn conn;
        final RpcService svc;
        final StreamService stream;
        final String selfUri;
        final String peerUri;
        final String peerPortId;
        final String portId;

        private int peerContinueInterval = DEFAULT_PEER_CONTINUE;
        /** Идентификаторы чтений клиента, ждущие данных (в порядке поступления). */
        private final LinkedList<String> peerReads = new LinkedList<String>();
        private final Map<String, ScheduledFuture<?>> continueTimers = new HashMap<String, ScheduledFuture<?>>();
        /** Готовые RPC-ответы, ждущие отправки. */
        private final LinkedList<Object> outbox = new LinkedList<Object>();
        /** Наш висящий req к клиенту. */
        private String ourReadId;
        private boolean closed;
        /** Активные подписки: reqId клиента → имя. */
        private final Map<String, String> subs = new ConcurrentHashMap<String, String>();

        Port(Conn conn, RpcService svc, StreamService stream, String selfUri, String peerUri, String peerPortId, String portId) {
            this.conn = conn;
            this.svc = svc;
            this.stream = stream;
            this.selfUri = selfUri;
            this.peerUri = peerUri;
            this.peerPortId = peerPortId;
            this.portId = portId;
        }

        void processMeta(Map<String, Object> meta) {
            Object cont = meta.get("cont");
            if (cont instanceof Number) {
                int v = ((Number) cont).intValue();
                if (v > 0) peerContinueInterval = v;
            }
        }

        // ---- отправка команд ----

        private List<Object> head(String id, Map<String, Object> meta, String cmd) {
            List<Object> a = Json.list();
            a.add(id);
            a.add(meta == null ? Json.map() : meta);
            a.add(cmd);
            a.add(selfUri);
            a.add(peerUri);
            a.add(portId);
            a.add(peerPortId);
            return a;
        }

        void sendContinue(String replyId) {
            List<Object> a = head(shortUuid(), Json.map(), "con");
            a.add(replyId);
            conn.send(a);
        }

        void sendRes(String replyId, List<Object> dataList) {
            List<Object> a = head(shortUuid(), Json.map(), "res");
            a.add(replyId);
            a.add(dataList);
            conn.send(a);
        }

        void sendEnd(String replyId) {
            List<Object> a = head(shortUuid(), Json.map(), "end");
            a.add(replyId);
            a.add(Boolean.TRUE);
            conn.send(a);
        }

        /** Наше чтение из клиента: тянем его RPC-запросы. */
        void startPullingRequests() {
            synchronized (this) {
                if (closed || ourReadId != null) return;
                ourReadId = shortUuid();
            }
            Map<String, Object> meta = Json.map();
            meta.put("cont", Integer.valueOf(OUR_CONTINUE_INTERVAL));
            List<Object> a = head(ourReadId, meta, "req");
            a.add(null);   // abort: явное поле, иначе нативный клиент рвёт соединение
            conn.send(a);
        }

        // ---- чтения клиента ----

        void addPeerRead(String readId) {
            synchronized (this) {
                if (closed) return;
                peerReads.add(readId);
            }
            // Таймер con ставим всегда: если данные уедут прямо сейчас, flush его снимет,
            // а иначе чтение не должно молча протухнуть.
            armContinue(readId);
            flush();
        }

        void peerReadAborted(String readId, Object abort) {
            Log.i("клиент прервал чтение " + readId + " (" + Json.write(abort) + ")");
            synchronized (this) { peerReads.remove(readId); }
            cancelContinue(readId);
            sendEnd(readId);
        }

        private void armContinue(final String readId) {
            if (peerContinueInterval <= 0) return;
            ScheduledFuture<?> f = timers.scheduleAtFixedRate(new Runnable() {
                public void run() {
                    boolean still;
                    synchronized (Port.this) { still = !closed && peerReads.contains(readId); }
                    if (still) sendContinue(readId);
                    else cancelContinue(readId);
                }
            }, peerContinueInterval, peerContinueInterval, TimeUnit.MILLISECONDS);
            ScheduledFuture<?> old;
            synchronized (this) { old = continueTimers.put(readId, f); }
            if (old != null) old.cancel(false);
        }

        private void cancelContinue(String readId) {
            ScheduledFuture<?> f;
            synchronized (this) { f = continueTimers.remove(readId); }
            if (f != null) f.cancel(false);
        }

        /** Отдать накопленные ответы первому висящему чтению. */
        void flush() {
            String readId;
            List<Object> batch;
            synchronized (this) {
                if (closed || peerReads.isEmpty() || outbox.isEmpty()) return;
                readId = peerReads.removeFirst();
                batch = new ArrayList<Object>(outbox);
                outbox.clear();
            }
            cancelContinue(readId);
            sendRes(readId, batch);
        }

        void enqueue(Object responseJson) {
            synchronized (this) {
                if (closed) return;
                outbox.add(responseJson);
            }
            flush();
        }

        // ---- ответы клиента на наш req ----

        void onRes(String replyId, List<Object> dataList) {
            synchronized (this) {
                if (replyId == null || !replyId.equals(ourReadId)) {
                    Log.w("res на чужое чтение " + replyId + " (ждали " + ourReadId + ")");
                    return;
                }
                ourReadId = null;
            }
            for (Object item : dataList) {
                if (stream != null) {
                    try { stream.onData(this, item); }
                    catch (Exception e) { Log.e("потоковый сервис упал", e); }
                } else if (item instanceof Map) {
                    dispatchRpc(Json.asMap(item));
                } else {
                    Log.w("не понял элемент dataList: " + Json.write(item));
                }
            }
            startPullingRequests();
        }

        void onEnd(String replyId) {
            synchronized (this) {
                if (replyId != null && replyId.equals(ourReadId)) ourReadId = null;
            }
            Log.i("клиент завершил свой источник (" + peerUri + "/" + peerPortId + ")");
            destroy();
        }

        void onSinkEnd() {
            Log.i("клиент закрыл приём (" + peerUri + "/" + peerPortId + ")");
            destroy();
        }

        void destroy() {
            List<String> subIds;
            synchronized (this) {
                if (closed) return;
                closed = true;
                subIds = new ArrayList<String>(subs.keySet());
                subs.clear();
                for (ScheduledFuture<?> f : continueTimers.values()) f.cancel(false);
                continueTimers.clear();
                peerReads.clear();
                outbox.clear();
            }
            if (stream != null) {
                try { stream.onClose(this); } catch (Exception e) { Log.e("закрытие потока", e); }
            }
            for (String id : subIds) {
                try { svc.unsubscribe(id); } catch (Exception e) { Log.e("unsubscribe " + id, e); }
            }
        }

        // ---- RPC ----

        private void dispatchRpc(Map<String, Object> req) {
            final String reqId = Json.str(req.get("reqId"));
            String name = Json.str(req.get("name"));
            String type = req.get("type") == null ? "req" : Json.str(req.get("type"));
            List<Object> args = req.get("args") instanceof List ? Json.asList(req.get("args")) : Json.list();
            String subscribeReqId = Json.str(req.get("subscribeReqId"));

            if (Log.level <= Log.DEBUG) Log.d("rpc " + type + " " + name + " " + Json.write(args));

            try {
                if ("unsub".equals(type)) {
                    String key = (subscribeReqId != null && subscribeReqId.length() > 0) ? subscribeReqId : reqId;
                    subs.remove(key);
                    svc.unsubscribe(key);
                    return; // на unsub ответ не нужен
                }
                if ("sub".equals(type)) {
                    subs.put(reqId, name);
                    List<Object> first = svc.subscribe(name, args, new SubEmitter(reqId));
                    if (first != null) reply(reqId, first, null);
                    return;
                }
                List<Object> result = svc.call(name, args);
                reply(reqId, result == null ? Json.list() : result, null);
            } catch (Exception e) {
                Log.e("rpc " + name + " упал", e);
                reply(reqId, Json.list(), e.getMessage() == null ? e.toString() : e.getMessage());
            }
        }

        private void reply(String replyTo, List<Object> result, String error) {
            Map<String, Object> r = Json.map();
            r.put("replyTo", replyTo);
            r.put("replyAt", Long.valueOf(System.currentTimeMillis()));
            r.put("result", result);
            r.put("isPing", Boolean.FALSE);
            if (error != null) {
                List<Object> err = Json.list();
                err.add("__ERROR__");
                err.add(error);
                r.put("error", err);
            }
            enqueue(r);
        }

        void notifyStreamOpen() {
            if (stream == null) return;
            try { stream.onOpen(this); } catch (Exception e) { Log.e("открытие потока", e); }
        }

        // StreamService.Peer
        public void send(Object item) { enqueue(item); }
        public String selfUri() { return selfUri; }
        public String peerUri() { return peerUri; }
        public String key() { return peerUri + "|" + peerPortId; }

        // Emitter одного порта (используется, если сервис зовёт emit напрямую)
        public void emit(List<Object> result) { }
        public String id() { return portId; }

        private final class SubEmitter implements RpcService.Emitter {
            private final String reqId;
            SubEmitter(String reqId) { this.reqId = reqId; }
            public void emit(List<Object> result) {
                synchronized (Port.this) { if (closed || !subs.containsKey(reqId)) return; }
                reply(reqId, result, null);
            }
            public String id() { return reqId; }
        }
    }
}
