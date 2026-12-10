#!/usr/bin/env python3
# carmedia, круг 47: методы, которые Lixiang добавила в AOSP и которых у нас не было.
# Сравнение framework.jar машины с нашим дало 1293 таких метода; реально приложения головы
# вызывают 83, из них 59 — косметика android.view.View (ореолы, тени, маски, анимация наведения).
# Без них лаунчер com.lixiang.sidebar падает на setMaskRoundRect и главный экран остаётся чёрным.
# Здесь заглушки: сигнатуры совпадают, эффекты не рисуются.
# Плюс android.app.AppStateManager — без него не стартуют настройки машины.
import io, os, sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'

V = os.path.join(ROOT, 'frameworks/base/core/java/android/view/View.java')
src = io.open(V, encoding='utf-8').read()
if 'carmedia: визуальный эффект' in src:
    print('View: уже пропатчен')
else:
    i = src.rstrip().rfind('}')
    assert i > 0
    io.open(V, 'w', encoding='utf-8').write(src[:i] + '    /** @hide carmedia: слушатель анимации наведения из оболочки Lixiang. */\n    public interface OnHoverAnimListener {\n        /** @hide */\n        void onHoverAnimStart(View view);\n        /** @hide */\n        void onHoverAnimEnd(View view);\n    }\n\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public boolean isDefaultHoverAnimEnabled() { return false; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public boolean isDisableHalo() { return false; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public boolean isHoverAnimRotationEnabled() { return false; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public boolean isHoverAnimTranslationEnabled() { return false; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public boolean isShadowEnabled() { return false; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public float getClickAnimScale() { return 0f; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public float getHoverAnimScaleMinPadding() { return 0f; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public float getHoverAnimScaleX() { return 0f; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public float getHoverAnimScaleY() { return 0f; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public float getHoverElevation() { return 0f; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public int getHoverExtendBottom() { return 0; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public int getHoverExtendLeft() { return 0; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public int getHoverExtendRight() { return 0; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public int getHoverExtendTop() { return 0; }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void clearMaskBlur() { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setDefaultHoverAnimEnabled(boolean a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloCircle(float a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloCircle(float a0, float a1, float a2) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloDisabled(boolean a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloDrawable(android.graphics.drawable.BitmapDrawable a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloRoundRect(android.graphics.RectF a0, float a1, float a2) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloRoundRect(android.graphics.RectF a0, float[] a1) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloRoundRect(float a0, float a1) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloRoundRect(float a0, float a1, float a2, float a3, float a4, float a5) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloRoundRect(float a0, float a1, float a2, float a3, float[] a4) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloRoundRect(float[] a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloRoundRect(int a0, int a1, float a2, float a3) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHaloRoundRect(int a0, int a1, float[] a2) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverAnimRotationEnabled(boolean a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverAnimScale(float a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverAnimScaleMinPadding(float a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverAnimScaleX(float a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverAnimScaleY(float a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverAnimTranslationEnabled(boolean a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverElevation(float a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverExtendArea(int a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setHoverExtendArea(int a0, int a1, int a2, int a3) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskBlur(android.view.View a0, float a1, float a2, float a3, float a4) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskBlurRadius(float a0, float a1) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskCircle(float a0, float a1, float a2) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskColors(int a0, int a1) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskForceUiMode(int a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskRoundRect(float a0, float a1, float a2, float a3, float a4, float a5) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskRoundRect(float a0, float a1, float a2, float a3, float[] a4) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskRoundRect(int a0, int a1, float a2, float a3) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskRoundRect(int a0, int a1, float[] a2) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setMaskSaturation(float a0, float a1) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setOnHoverAnimListener(android.view.View.OnHoverAnimListener a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowCircle(float a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowCircle(float a0, float a1, float a2) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowEnabled(boolean a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowRoundRect(android.graphics.RectF a0, float a1, float a2) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowRoundRect(android.graphics.RectF a0, float[] a1) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowRoundRect(float a0, float a1) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowRoundRect(float a0, float a1, float a2, float a3, float a4, float a5) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowRoundRect(float a0, float a1, float a2, float a3, float[] a4) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowRoundRect(float[] a0) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowRoundRect(int a0, int a1, float a2, float a3) { }\n    /** @hide carmedia: визуальный эффект оболочки Lixiang, в эмуляторе не рисуется. */\n    public void setShadowRoundRect(int a0, int a1, float[] a2) { }\n' + '\n' + src[i:])
    print('View: добавлены заглушки эффектов')

APPDIR = os.path.join(ROOT, 'frameworks/base/core/java/android/app')
io.open(os.path.join(APPDIR, 'MutualSceneInfo.java'), 'w', encoding='utf-8').write("""/* carmedia: описание сцены совместной работы приложений, см. AppStateManager. */
package android.app;

import android.os.Parcel;
import android.os.Parcelable;

/** @hide */
public class MutualSceneInfo implements Parcelable {
    /** @hide */
    public String action;
    /** @hide */
    public boolean running;

    /** @hide */
    public MutualSceneInfo() {
    }

    /** @hide */
    protected MutualSceneInfo(Parcel in) {
        action = in.readString();
        running = in.readByte() != 0;
    }

    /** @hide */
    public String getAction() {
        return action;
    }

    /** @hide */
    public boolean isRunning() {
        return running;
    }

    @Override
    public int describeContents() {
        return 0;
    }

    @Override
    public void writeToParcel(Parcel dest, int flags) {
        dest.writeString(action);
        dest.writeByte((byte) (running ? 1 : 0));
    }

    /** @hide */
    public static final Creator<MutualSceneInfo> CREATOR = new Creator<MutualSceneInfo>() {
        @Override
        public MutualSceneInfo createFromParcel(Parcel in) {
            return new MutualSceneInfo(in);
        }

        @Override
        public MutualSceneInfo[] newArray(int size) {
            return new MutualSceneInfo[size];
        }
    };
}
""")

io.open(os.path.join(APPDIR, 'AppStateManager.java'), 'w', encoding='utf-8').write("""/*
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
    public void addMutualSceneListener(List<String> actions, OnMutualSceneListener listener) {
    }

    /** @hide */
    public void removeMutualSceneListener() {
    }

    /** @hide */
    public boolean isMutualSceneActionRunning(String action) {
        return false;
    }

    /** @hide */
    public void setMutualSceneState(String action, boolean running) {
    }

    /** @hide */
    public List<MutualSceneInfo> getMutualSceneActionInfos(String action) {
        return new ArrayList<>();
    }

    /** @hide */
    public List<String> getMutualSceneRules(String pkg) {
        return new ArrayList<>();
    }

    /** @hide */
    public boolean isProcessRunning(String pkg, String process, int userId) {
        return false;
    }

    /** @hide */
    public void reportNavigationStateChange(boolean naving) {
    }

    /** @hide */
    public void reportScenarioEvent(int type, String value, boolean state) {
    }
}
""")
print('AppStateManager и MutualSceneInfo записаны')

