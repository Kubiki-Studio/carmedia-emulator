package com.carmedia.limesh;

import java.util.List;

/**
 * Заглушка для облачных сервисов шины (topic, configurator): отвечает пустым результатом,
 * чтобы клиенты не висели по 15 секунд на каждом вызове и не переподключались бесконечно.
 */
public class QuietService implements RpcService {

    private final String name;

    public QuietService(String name) { this.name = name; }

    public List<Object> call(String method, List<Object> args) {
        Log.d(name + ": " + method + " " + Json.write(args) + " → пусто");
        return Json.list();
    }

    public List<Object> subscribe(String method, List<Object> args, Emitter emitter) {
        Log.d(name + ": подписка " + method + " принята вхолостую");
        return null;
    }

    public void unsubscribe(String id) { }
}
