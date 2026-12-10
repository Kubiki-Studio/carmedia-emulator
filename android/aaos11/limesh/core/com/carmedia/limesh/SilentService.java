package com.carmedia.limesh;

/**
 * Молчаливая заглушка для незнакомых адресов шины: порт открывается и живёт на con,
 * но данных мы не шлём. Нативные клиенты считают пустой RPC-ответ ошибкой
 * (["__ERROR__","false"]) и переподключаются в цикле, а тишину принимают спокойно.
 */
public class SilentService implements StreamService {

    public void onOpen(Peer peer) {
        Log.i("тишина: открыт " + peer.selfUri() + " для " + peer.peerUri());
    }

    public void onData(Peer peer, Object item) {
        if (Log.level <= Log.DEBUG) Log.d("тишина: пришло на " + peer.selfUri() + ": " + Json.write(item));
    }

    public void onClose(Peer peer) { }
}
