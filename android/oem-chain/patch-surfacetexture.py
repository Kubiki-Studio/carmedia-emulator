import sys
root = sys.argv[1] if len(sys.argv) > 1 else '/build/aosp'
H = root + '/frameworks/native/libs/nativedisplay/include/surfacetexture/SurfaceTexture.h'
C = root + '/frameworks/native/libs/nativedisplay/surfacetexture/SurfaceTexture.cpp'

s = open(H).read()
if 'carmedia' in s:
    print('заголовок уже')
else:
    a = "    void releaseConsumerOwnership();\n"
    assert s.count(a) == 1
    add = a + """
    // carmedia: методы, дописанные Lixiang в SurfaceTexture; их требует libligraphic.so головы
    // (движок отрисовки RustUI сам управляет очередью буферов, забрав ownership у HWUI).
    status_t acquireBuffer(BufferItem* item, nsecs_t presentWhen, uint64_t maxFrameNumber = 0);
    status_t releaseBuffer(int slot, const sp<GraphicBuffer> graphicBuffer, EGLDisplay display,
                           EGLSyncKHR eglFence);
    void setCurrentTexture(const BufferItem& item);
    status_t getCurrentTexture(BufferItem* item) const;
"""
    open(H, 'w').write(s.replace(a, add, 1)); print('заголовок пропатчен')

s = open(C).read()
if 'carmedia' in s:
    print('исходник уже')
else:
    a = "void SurfaceTexture::takeConsumerOwnership() {"
    assert s.count(a) == 1
    add = """// carmedia: методы Lixiang (см. SurfaceTexture.h). Публичные обёртки над Locked-версиями плюс
// хранение текущего буфера: libligraphic вызывает их из своего потока отрисовки.
status_t SurfaceTexture::acquireBuffer(BufferItem* item, nsecs_t presentWhen,
                                       uint64_t maxFrameNumber) {
    Mutex::Autolock _l(mMutex);
    if (mAbandoned) {
        SFT_LOGE("acquireBuffer: abandoned SurfaceTexture");
        return NO_INIT;
    }
    return acquireBufferLocked(item, presentWhen, maxFrameNumber);
}

status_t SurfaceTexture::releaseBuffer(int slot, const sp<GraphicBuffer> graphicBuffer,
                                       EGLDisplay display, EGLSyncKHR eglFence) {
    Mutex::Autolock _l(mMutex);
    if (mAbandoned) {
        SFT_LOGE("releaseBuffer: abandoned SurfaceTexture");
        return NO_INIT;
    }
    return releaseBufferLocked(slot, graphicBuffer, display, eglFence);
}

void SurfaceTexture::setCurrentTexture(const BufferItem& item) {
    Mutex::Autolock _l(mMutex);
    mCurrentTexture = item.mSlot;
    mCurrentCrop = item.mCrop;
    mCurrentTransform = item.mTransform;
    mCurrentScalingMode = item.mScalingMode;
    mCurrentTimestamp = item.mTimestamp;
    mCurrentDataSpace = static_cast<android_dataspace>(item.mDataSpace);
    mCurrentFrameNumber = item.mFrameNumber;
    mCurrentFence = item.mFence;
    mCurrentFenceTime = item.mFenceTime;
}

status_t SurfaceTexture::getCurrentTexture(BufferItem* item) const {
    if (item == nullptr) {
        return BAD_VALUE;
    }
    Mutex::Autolock _l(mMutex);
    item->mSlot = mCurrentTexture;
    item->mCrop = mCurrentCrop;
    item->mTransform = mCurrentTransform;
    item->mScalingMode = mCurrentScalingMode;
    item->mTimestamp = mCurrentTimestamp;
    item->mDataSpace = mCurrentDataSpace;
    item->mFrameNumber = mCurrentFrameNumber;
    item->mFence = mCurrentFence;
    item->mFenceTime = mCurrentFenceTime;
    if (mCurrentTexture != BufferQueue::INVALID_BUFFER_SLOT) {
        item->mGraphicBuffer = mSlots[mCurrentTexture].mGraphicBuffer;
    }
    return NO_ERROR;
}

""" + a
    open(C, 'w').write(s.replace(a, add, 1)); print('исходник пропатчен')
