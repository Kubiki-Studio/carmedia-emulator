package com.carmedia.limesh.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

import com.carmedia.limesh.VssStore;

import java.util.List;

/**
 * Ручное управление сигналами с консоли:
 *   adb shell am broadcast -a com.carmedia.limesh.SET --es path Vehicle.XCU.VehSpd --es value 88
 *   adb shell am broadcast -a com.carmedia.limesh.GET --es path Vehicle.XCU.VehSpd
 *   adb shell am broadcast -a com.carmedia.limesh.DUMP --es filter Speed
 */
public class ControlReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        VssStore store = MeshService.store();
        if (store == null) {
            android.util.Log.w(MeshService.TAG, "сервис ещё не поднят");
            return;
        }
        String action = intent.getAction();
        String path = intent.getStringExtra("path");
        if ("com.carmedia.limesh.SET".equals(action)) {
            if (path == null) { android.util.Log.w(MeshService.TAG, "нужен --es path"); return; }
            String value = intent.getStringExtra("value");
            store.set(path, value == null ? "" : value, true);
            android.util.Log.i(MeshService.TAG, "SET " + path + " = " + value);
        } else if ("com.carmedia.limesh.GET".equals(action)) {
            android.util.Log.i(MeshService.TAG, "GET " + path + " = " + store.get(path));
        } else if ("com.carmedia.limesh.VHALSET".equals(action)) {
            // Запись прямо в свойство машины:
            //   am broadcast -f 0x01000000 -a com.carmedia.limesh.VHALSET --es prop 61600a5d --es value 31
            String prop = intent.getStringExtra("prop");
            String value = intent.getStringExtra("value");
            if (prop == null || value == null) {
                android.util.Log.w(MeshService.TAG, "нужны --es prop и --es value");
                return;
            }
            try {
                int id = (int) Long.parseLong(prop.replaceFirst("^0[xX]", ""), 16);
                boolean ok = MeshService.writeVhal(id, value);
                android.util.Log.i(MeshService.TAG, "VHALSET 0x" + Integer.toHexString(id) + " = " + value + (ok ? "" : " (не прошло)"));
            } catch (NumberFormatException e) {
                android.util.Log.w(MeshService.TAG, "не понял номер свойства: " + prop);
            }
        } else if ("com.carmedia.limesh.DUMP".equals(action)) {
            String filter = intent.getStringExtra("filter");
            int shown = 0;
            List<String> paths = store.paths();
            for (String p : paths) {
                if (filter != null && !p.toLowerCase().contains(filter.toLowerCase())) continue;
                android.util.Log.i(MeshService.TAG, p + " = " + store.get(p));
                if (++shown >= 200) { android.util.Log.i(MeshService.TAG, "…обрезано"); break; }
            }
            android.util.Log.i(MeshService.TAG, "всего сигналов " + paths.size() + ", показано " + shown);
        }
    }
}
