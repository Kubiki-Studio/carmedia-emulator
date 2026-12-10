#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise the local OEM import with synthetic inputs only."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        script = root / "scripts/check-r113-inputs.py"
        script.parent.mkdir()
        shutil.copyfile(ROOT / "scripts/check-r113-inputs.py", script)
        manifests = root / "android/r113"
        manifests.mkdir(parents=True)
        source = root / "inputs"
        aosp = root / "aosp"
        dest = aosp / "device/carmedia/lixiang"
        (aosp / "build").mkdir(parents=True)
        (aosp / "build/envsetup.sh").touch()
        apk = "apps/PackageInstaller.apk"
        voice = "etc/voice/a/model.bin"
        data = {apk: b"fake APK", voice: b"fake voice model"}
        for name, contents in data.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
        (source / "etc/voice/.DS_Store").touch()
        (source / "other-private-file").touch()
        (manifests / "external-binaries.tsv").write_text(f"{len(data[apk])}\t{sha(data[apk])}\t{apk}\n")
        inventory = f"{sha(data[voice])}\t{len(data[voice])}\t{voice}\n".encode()
        (manifests / "external-resource-groups.tsv").write_text(f"1\t{sha(inventory)}\tetc/voice/\n")

        def run(*args, expected=0):
            result = subprocess.run([sys.executable, str(script), str(aosp), *args], capture_output=True, text=True)
            assert result.returncode == expected, result.stdout + result.stderr
            return result.stdout + result.stderr

        args = ("--resources", "--from-product", str(source))
        assert "Missing" in run(expected=1)
        (source / voice).write_bytes(b"incorrect")
        assert "Resource group mismatch" in run(*args, expected=1)
        assert not dest.exists()
        (source / voice).write_bytes(data[voice])
        (dest / voice).parent.mkdir(parents=True)
        (dest / voice).write_bytes(b"existing change")
        assert "Destination differs" in run(*args, expected=1)
        assert not (dest / apk).exists()
        (dest / voice).unlink()
        (dest / voice).symlink_to(source / voice)
        assert "Symbolic link" in run(*args, expected=1)
        assert not (dest / apk).exists()
        (dest / voice).unlink()
        assert "Imported 2 files" in run(*args)
        assert "Imported 0 files" in run(*args)
        assert "2 match" in run("--resources")
        assert "Missing OEM source or config: device/carmedia/emulator64_arm64/BoardConfig.mk" in run("--layout", expected=1)
        assert {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()} == set(data)
        (dest / "etc/voice/extra").touch()
        assert "Resource group mismatch" in run("--resources", expected=1)
    print("r113 local input tests passed")


if __name__ == "__main__":
    main()
