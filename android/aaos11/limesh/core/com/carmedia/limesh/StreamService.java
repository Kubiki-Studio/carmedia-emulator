package com.carmedia.limesh;

/**
 * Сервис, который получает элементы порт-стрима как есть, без разбора в RPC.
 * Так устроен канал карты значений vssMap: поверх него не RPC, а репликация scuttlebutt.
 */
public interface StreamService {

    /** Куда слать элементы обратно клиенту. */
    interface Peer {
        void send(Object item);
        /** Наш адрес на этом порту. */
        String selfUri();
        /** Адрес клиента. */
        String peerUri();
        /** Уникальный ключ порта. */
        String key();
    }

    void onOpen(Peer peer);

    void onData(Peer peer, Object item);

    void onClose(Peer peer);
}
