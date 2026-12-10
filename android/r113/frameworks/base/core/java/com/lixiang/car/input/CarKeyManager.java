// SPDX-License-Identifier: Apache-2.0
/*
 * carmedia: менеджер аппаратных кнопок головы Lixiang.
 *
 * Настоящий класс лежит в lixiang-framework прошивки, ни в одном нашем дампе его нет. Приложения
 * головы только вешают слушателей и просят слушать конкретные коды кнопок, поэтому здесь ровно тот
 * минимум, который они вызывают. Внутренние классы CarKeyManager$H, $ListenerToService и
 * $KeyEventCallback уже лежат в lixiang-compat, дублировать их в boot classpath нельзя, поэтому
 * здесь их нет; из них остаются нужными только статические аксессоры access$000/access$100.
 */
package com.lixiang.car.input;

import android.util.Log;
import android.view.KeyEvent;

/** @hide */
public class CarKeyManager {
    private static final String TAG = "CarKeyManager";

    /** @hide */
    public interface OnKeyClickListener {
        void onKeyClick(int keyCode, KeyEvent event);
    }

    /** @hide */
    public interface OnKeyLongClickListener {
        boolean onKeyLongClick(int keyCode, KeyEvent event);
    }

    /** @hide */
    public interface OnKeyEventListener {
        boolean onKeyEvent(KeyEvent event);
    }

    private OnKeyClickListener mOnKeyClickListener;
    private OnKeyLongClickListener mOnKeyLongClickListener;
    private OnKeyEventListener mOnKeyEventListener;
    private boolean mEnabled = true;

    /** @hide */
    // carmedia (круг 55): поток обратных вызовов, см. setCallbackLooper
    private volatile android.os.Looper mCallbackLooper;

    public CarKeyManager() {
    }

    /** @hide */
    public void setOnKeyClickListener(OnKeyClickListener listener) {
        mOnKeyClickListener = listener;
    }

    /** @hide */
    public void setOnKeyLongClickListener(OnKeyLongClickListener listener) {
        mOnKeyLongClickListener = listener;
    }

    /** @hide */
    public void setOnKeyEventListener(OnKeyEventListener listener) {
        mOnKeyEventListener = listener;
    }

    /** @hide */
    public void setCallbackLooper(android.os.Looper looper) {
        // carmedia (круг 55): на машине задаёт поток обратных вызовов клавиш руля. В эмуляторе
        // источника таких событий нет, поэтому просто запоминаем, чтобы геттер отдавал заданное.
        // Без этого метода com.lixiang.eid (рендерер трёхмерной машины) падает в цикле на
        // CarKeyRepo.onStart и карточка в левой панели вечно показывает Loading.
        mCallbackLooper = looper;
    }

    /** @hide */
    public android.os.Looper getCallbackLooper() {
        return mCallbackLooper != null ? mCallbackLooper : android.os.Looper.getMainLooper();
    }

    /** @hide */
    public void setCarKeyEnabled(boolean enabled) {
        mEnabled = enabled;
    }

    /** @hide */
    public boolean isCarKeyEnabled() {
        return mEnabled;
    }

    /** @hide */
    public void listenCarKey(int keyCode) {
        Log.i(TAG, "listenCarKey: keyCode = " + keyCode);
    }

    /** @hide */
    public void unlistenCarKey(int keyCode) {
        Log.i(TAG, "unlistenCarKey: keyCode = " + keyCode);
    }

    /** @hide */
    public void processKeyEvent(KeyEvent event) {
        if (event == null || !mEnabled) {
            return;
        }
        final OnKeyEventListener onKeyEvent = mOnKeyEventListener;
        if (onKeyEvent != null && onKeyEvent.onKeyEvent(event)) {
            return;
        }
        if (event.getAction() == KeyEvent.ACTION_UP && !event.isCanceled()) {
            final OnKeyClickListener onKeyClick = mOnKeyClickListener;
            if (onKeyClick != null) {
                onKeyClick.onKeyClick(event.getKeyCode(), event);
            }
        }
    }

    // Вызывают внутренние классы из lixiang-compat, скомпилированные против настоящего класса.
    static OnKeyLongClickListener access$000(CarKeyManager manager) {
        return manager.mOnKeyLongClickListener;
    }

    static OnKeyClickListener access$100(CarKeyManager manager) {
        return manager.mOnKeyClickListener;
    }
}
