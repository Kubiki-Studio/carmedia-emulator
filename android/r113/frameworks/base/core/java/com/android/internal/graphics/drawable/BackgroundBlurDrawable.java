// SPDX-License-Identifier: Apache-2.0
package com.android.internal.graphics.drawable;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.view.ViewRootImpl;

/**
 * carmedia: заглушка BackgroundBlurDrawable из Android 12 для библиотек головы Lixiang (mindui-effect-lib,
 * Materials). Размытия фона в Android 11 нет, рисуем полупрозрачный цвет с теми же скруглениями.
 * @hide
 */
public final class BackgroundBlurDrawable extends Drawable {
    /** @hide */
    public interface BlurUpdateListener {
        void onBlurUpdate(BackgroundBlurDrawable drawable);
    }
    /** @hide */
    public static final class Aggregator {
        public Aggregator(ViewRootImpl viewRoot) {}
        public BackgroundBlurDrawable createBackgroundBlurDrawable(android.content.Context context) {
            return new BackgroundBlurDrawable();
        }
        public boolean hasRegions() { return false; }
        public boolean hasUpdates() { return false; }
    }
    private final Paint mPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float[] mRadii = new float[8];
    private final RectF mRectF = new RectF();
    private int mBlurRadius;
    private BlurUpdateListener mListener;

    public BackgroundBlurDrawable() {
        mPaint.setColor(0x00000000);
    }
    public void setBlurRadius(int radius) { mBlurRadius = radius; invalidateSelf(); }
    public void setCornerRadius(float radius) { setCornerRadius(radius, radius, radius, radius); }
    public void setCornerRadius(float tl, float tr, float bl, float br) {
        mRadii[0] = mRadii[1] = tl; mRadii[2] = mRadii[3] = tr; mRadii[4] = mRadii[5] = br; mRadii[6] = mRadii[7] = bl;
        invalidateSelf();
    }
    public void setColor(int color) { mPaint.setColor(color); invalidateSelf(); }
    public void setBlurUpdateListener(BlurUpdateListener listener) { mListener = listener; }
    public void setUseCustomBlurDispatcher(boolean use) {}
    @Override public void draw(Canvas canvas) {
        if (mPaint.getColor() == 0) return;
        mRectF.set(getBounds());
        android.graphics.Path path = new android.graphics.Path();
        path.addRoundRect(mRectF, mRadii, android.graphics.Path.Direction.CW);
        canvas.drawPath(path, mPaint);
    }
    @Override public void setAlpha(int alpha) { mPaint.setAlpha(alpha); invalidateSelf(); }
    @Override public void setColorFilter(ColorFilter colorFilter) { mPaint.setColorFilter(colorFilter); }
    @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    @Override public String toString() { return "BackgroundBlurDrawable{blurRadius=" + mBlurRadius + "}"; }
}
