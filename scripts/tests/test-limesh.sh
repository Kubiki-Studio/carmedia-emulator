#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
bridge=$root/android/aaos11/limesh
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cat > "$tmp/MeshSmoke.java" <<'EOF'
import com.carmedia.limesh.VssStore;
import java.io.File;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

public class MeshSmoke {
    public static void main(String[] args) throws Exception {
        VssStore store = new VssStore();
        String path = "Vehicle.XCU.VehSpd";
        if (store.loadSpec(new File(args[0])) != 3 || !"0".equals(store.get(path))) {
            throw new AssertionError("Signal specification did not load");
        }
        if (store.loadSeed(new File(args[1])) == 0) {
            throw new AssertionError("No seed values loaded");
        }
        LinkedBlockingQueue<String> changes = new LinkedBlockingQueue<>();
        store.subscribeAll((changed, value, time) -> changes.add(changed + "=" + value));
        store.set(path, "41");
        if (!(path + "=41").equals(changes.poll(3, TimeUnit.SECONDS))) {
            throw new AssertionError("No notification for changed speed");
        }
        store.set(path, "41");
        store.set(path, "42");
        if (!(path + "=42").equals(changes.poll(3, TimeUnit.SECONDS))) {
            throw new AssertionError("Unexpected notification after duplicate write");
        }
    }
}
EOF
javac --release 11 -encoding UTF-8 -d "$tmp" "$bridge"/core/com/carmedia/limesh/*.java "$tmp/MeshSmoke.java"
java -cp "$tmp" MeshSmoke "$bridge/assets/test-signals.json" "$bridge/assets/seed.json"
printf 'LiMesh VSS smoke test passed\n'
