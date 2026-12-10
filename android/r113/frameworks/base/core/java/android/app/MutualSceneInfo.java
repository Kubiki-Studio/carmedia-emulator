// SPDX-License-Identifier: Apache-2.0
/* carmedia: описание сцены совместной работы приложений, см. AppStateManager. */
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
