#!/usr/bin/env python3
# carmedia, круг 44:
#  1) Build.PRODUCT = HU_SS2MAXF — иначе BuildExtra.getSystemId() из lass-фреймворка считает голову
#     задней (SECOND_SYSTEM) и половина сервисов уходит на несуществующую вторую систему.
#  2) com.lixiang.car.input.CarKeyManager — класса нет ни в одном дампе, а LassServer без него падает
#     в цикле (KaraokeManagerMaster), унося за собой все службы lass.
import os, sys, io
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'

def read(p):
    with io.open(os.path.join(ROOT, p), encoding='utf-8') as f: return f.read()
def write(p, s):
    with io.open(os.path.join(ROOT, p), 'w', encoding='utf-8') as f: f.write(s)

MK = 'build/make/core/Makefile'
src = read(MK)
old = '\tPRODUCT_NAME="$(TARGET_PRODUCT)" \\'
new = '\tPRODUCT_NAME="HU_SS2MAXF" \\'
if new in src:
    print('Makefile: уже пропатчен')
elif old in src:
    write(MK, src.replace(old, new, 1))
    print('Makefile: PRODUCT_NAME -> HU_SS2MAXF')
else:
    raise SystemExit('Makefile: не нашёл строку PRODUCT_NAME')

CK = 'frameworks/base/core/java/com/lixiang/car/input/CarKeyManager.java'
os.makedirs(os.path.dirname(os.path.join(ROOT, CK)), exist_ok=True)
write(CK, '''/*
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
''')
print('CarKeyManager.java записан')
