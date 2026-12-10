#!/usr/bin/env python3
"""Дополнения car-lib под API головы Lixiang: CarPropertyEventCallback.onErrorEvent(4 int), CarPropertyManager.get/setPropertyBatch,
заглушки CarAudioManager. Идемпотентно. Запуск: python3 patch-carlib-lixiang.py /build/aosp"""
import sys, os
root = sys.argv[1]
def ins(rel, anchor, text, marker, after=False):
    p=os.path.join(root, rel); s=open(p).read()
    if marker in s: print('уже', rel); return
    assert s.count(anchor)==1, rel+': '+anchor
    s = s.replace(anchor, (anchor+text) if after else (text+anchor), 1); open(p,'w').write(s); print('ok', rel)
CPM='packages/services/Car/car-lib/src/android/car/hardware/property/CarPropertyManager.java'
ins(CPM, "        void onErrorEvent(int propId, int zone);\n", """
        /** @hide */ default void onErrorEvent(int propId, int areaId, int errorCode, int extra) { // carmedia: car-lib Lixiang
            onErrorEvent(propId, areaId);
        }
""", "int errorCode, int extra) { // carmedia", after=True)
ins(CPM, "    public boolean registerCallback(@NonNull CarPropertyEventCallback callback,", """    // carmedia: пакетные операции из car-lib головы Lixiang (CarControlService, LiAutoTripService)
    /** @hide */
    public List<CarPropertyValue> getPropertyBatch(ArraySet<Integer> propIds, int areaId) {
        List<CarPropertyValue> out = new ArrayList<>();
        if (propIds == null) return out;
        for (Integer id : propIds) {
            if (id == null) continue;
            try {
                CarPropertyValue v = getProperty(id, areaId);
                if (v != null) out.add(v);
            } catch (Exception e) {
                Log.w(TAG, "carmedia getPropertyBatch: " + id, e);
            }
        }
        return out;
    }
    /** @hide */
    @SuppressWarnings({"unchecked", "rawtypes"})
    public void setPropertyBatch(List<CarPropertyValue> values) {
        if (values == null) return;
        for (CarPropertyValue v : values) {
            if (v == null || v.getValue() == null) continue;
            try {
                setProperty((Class) v.getValue().getClass(), v.getPropertyId(), v.getAreaId(), v.getValue());
            } catch (Exception e) {
                Log.w(TAG, "carmedia setPropertyBatch: " + v.getPropertyId(), e);
            }
        }
    }
""", "carmedia: пакетные операции")
CAM='packages/services/Car/car-lib/src/android/car/media/CarAudioManager.java'
ins(CAM, "        return getGroupVolume(PRIMARY_AUDIO_ZONE, groupId);\n", """    }

    // carmedia: заглушки методов CarAudioManager головы Lixiang (закрывающая скобка ниже — от исходного метода)
    /** @hide */ public int getGroupDefaultVolume(int groupId) { return getGroupVolume(groupId); }
    /** @hide */ public boolean isGroupMute(int groupId) { return false; }
    /** @hide */ public boolean isVolumeProcessorActive(int zoneId) { return false; }
    /** @hide */ public int setGroupMute(int groupId, boolean mute) { return 0; }
    /** @hide */ public int setSeatVibrationEnable(boolean enable) { return 0; }
    /** @hide */ public int setSoundFxZone(int zone) { return 0; }
    /** @hide */ public void setVolumeProcessorActive(int zoneId, boolean active) {
""", "carmedia: заглушки методов CarAudioManager", after=True)
