// SPDX-License-Identifier: Apache-2.0
/*
 * carmedia: у Lixiang в AOSP добавлен менеджер «сцен» — какие приложения могут работать вместе.
 * Настройки машины обращаются к нему при старте и без класса не поднимаются вовсе. Службы
 * app_state в эмуляторе нет, поэтому методы отвечают пустыми значениями.
 */
package android.app;

import java.util.ArrayList;
import java.util.List;

/** @hide */
public class AppStateManager {

    /** @hide */
    public interface OnMutualSceneListener {
        /** @hide */
        void onActionStateChange(MutualSceneInfo info);
    }

    /** @hide */
    public AppStateManager() {
    }

    /** @hide */
    public static void addMutualSceneListener(List<String> actions, OnMutualSceneListener listener) {
    }

    /** @hide */
    public static void removeMutualSceneListener() {
    }

    /** @hide */
    public static boolean isMutualSceneActionRunning(String action) {
        return false;
    }

    /** @hide */
    public static void setMutualSceneState(String action, boolean running) {
    }

    /** @hide */
    public static List<MutualSceneInfo> getMutualSceneActionInfos(String action) {
        return new ArrayList<>();
    }

    /** @hide */
    public static List<String> getMutualSceneRules(String pkg) {
        return new ArrayList<>();
    }

    /** @hide */
    public static boolean isProcessRunning(String pkg, String process, int userId) {
        return false;
    }

    /** @hide */
    public static void reportNavigationStateChange(boolean naving) {
    }

    /** @hide */
    public static void reportScenarioEvent(int type, String value, boolean state) {
    }
}
