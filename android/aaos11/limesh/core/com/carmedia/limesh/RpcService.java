package com.carmedia.limesh;

import java.util.List;

/** Обработчик RPC-вызовов одного mesh-сервиса (например veh.hu-f.vss.rpc.server). */
public interface RpcService {

    /** Куда сервис шлёт события подписки. */
    interface Emitter {
        /** Отправить очередной результат подписчику. */
        void emit(List<Object> result);
        /** Ключ подписки (reqId клиента). */
        String id();
    }

    /**
     * Обычный вызов (type=req).
     * @return список result для ответа; пустой список, если результата нет.
     */
    List<Object> call(String name, List<Object> args) throws Exception;

    /**
     * Подписка (type=sub).
     * @return первый результат, который надо отдать сразу, либо null.
     */
    List<Object> subscribe(String name, List<Object> args, Emitter emitter) throws Exception;

    /** Отписка (type=unsub либо разрыв соединения). */
    void unsubscribe(String id);
}
