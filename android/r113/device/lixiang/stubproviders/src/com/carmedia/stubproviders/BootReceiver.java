package com.carmedia.stubproviders;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

/** После загрузки сайдбар запускает карточку OneMap в TaskView, и в AOSP 11 она перекрывает home (центр чёрный).
 *  Через 20 с повторно поднимаем HOME, как нажатие кнопки «дом». */
public class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        final Context app = context.getApplicationContext();
        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            try {
                Intent home = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
                app.startActivity(home);
                Log.i("CarmediaStub", "home nudged after boot");
            } catch (Exception e) {
                Log.w("CarmediaStub", "home nudge failed", e);
            }
        }, 20000);
    }
}
