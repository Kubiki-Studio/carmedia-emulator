#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check or import known r113 inputs from an authorized local product directory."""

import argparse
import hashlib
from pathlib import Path
import shutil
import sys


MANIFESTS = Path(__file__).resolve().parents[1] / "android/r113"
PRODUCT = Path("device/carmedia/lixiang")
OEM_LAYOUT = (
    PRODUCT / "AndroidProducts.mk",
    PRODUCT / "Android.bp",
    PRODUCT / "carmedia_car_arm64.mk",
    PRODUCT / "init/carmedia-timezone.rc",
    PRODUCT / "stubproviders/AndroidManifest.xml",
    PRODUCT / "limesh/Android.bp",
    PRODUCT / "limesh/AndroidManifest.xml",
    PRODUCT / "limesh/assets/LiAutoXSignal.json",
    PRODUCT / "limesh/assets/seed.json",
    PRODUCT / "limesh/assets/bus-signals-seed.json",
    PRODUCT / "limesh/assets/vhal-preset.tsv",
    PRODUCT / "etc/lass/com.lixiang.lass.api.xml",
    *(PRODUCT / "permissions" / name for name in (
        "lixiang-libraries.xml",
        "privapp-permissions-lixiang-common.xml",
        "privapp-permissions-lixiang-hu.xml",
        "privapp-permissions-lixiang-systemui.xml",
        "privapp-permissions-lixiang-launcher3.xml",
        "default-permissions-lixiang.xml",
        "carmedia-managed-users.xml",
        "copilotSytemApp.xml",
    )),
    Path("device/carmedia/emulator64_arm64/BoardConfig.mk"),
    Path("hardware/interfaces/automotive/vehicle/2.0/default/impl/vhal_v2_0/LixiangConfig.inc"),
)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rows(filename):
    for line in (MANIFESTS / filename).read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            yield line.split("\t")


def local_path(root, relative):
    path = root
    for part in Path(relative).parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"Symbolic link in input or destination: {relative}")
    return path


def check(root, resources):
    valid = True
    files = {}
    for size, expected, name in rows("external-binaries.tsv"):
        path = local_path(root, name)
        if not path.is_file():
            print(f"Missing: {name}")
        elif path.stat().st_size != int(size) or sha256(path) != expected:
            print(f"Mismatch: {name}")
        else:
            files[name] = expected
            continue
        valid = False
    if resources:
        for count, expected, pattern in rows("external-resource-groups.tsv"):
            if pattern.endswith("/"):
                directory = local_path(root, pattern)
                candidates = directory.rglob("*")
            else:
                directory, mask = pattern.rsplit("/", 1)
                candidates = local_path(root, directory).glob(mask)
            group = {}
            inventory = hashlib.sha256()
            for path in sorted(candidates, key=lambda p: p.relative_to(root).as_posix()):
                relative = path.relative_to(root)
                if any(part.startswith(".") for part in relative.parts):
                    continue
                name = relative.as_posix()
                local_path(root, name)
                if path.is_file():
                    digest = sha256(path)
                    inventory.update(f"{digest}\t{path.stat().st_size}\t{name}\n".encode("utf-8"))
                    group[name] = digest
            if len(group) != int(count) or inventory.hexdigest() != expected:
                print(f"Resource group mismatch: {pattern} ({len(group)}/{count} files)")
                valid = False
            else:
                files.update(group)
    return files if valid else None


def import_files(source, aosp, files):
    if not (aosp / "build/envsetup.sh").is_file():
        raise ValueError("Destination must be a dedicated AOSP checkout with build/envsetup.sh")
    dest_root = local_path(aosp, PRODUCT)
    pending = []
    for name, digest in files.items():
        dest = local_path(dest_root, name)
        if dest.exists():
            if not dest.is_file() or sha256(dest) != digest:
                raise ValueError(f"Destination differs; no files imported: {name}")
        else:
            pending.append((name, digest, dest))
    created = []
    try:
        for name, digest, dest in pending:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with local_path(source, name).open("rb") as src, dest.open("xb") as out:
                created.append(dest)
                shutil.copyfileobj(src, out)
            if sha256(dest) != digest:
                raise ValueError(f"Source changed during import: {name}")
    except (OSError, ValueError):
        for dest in reversed(created):
            dest.unlink()
        raise
    print(f"Imported {len(created)} files; {len(files) - len(created)} already matched.")


def check_layout(aosp):
    missing = []
    for relative in OEM_LAYOUT:
        path = local_path(aosp, relative)
        if not path.is_file() or path.stat().st_size == 0:
            missing.append(relative)
    for relative in missing:
        print(f"Missing OEM source or config: {relative}")
    print(f"Known OEM paths present: {len(OEM_LAYOUT) - len(missing)}/{len(OEM_LAYOUT)}.")
    return not missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aosp", type=Path)
    parser.add_argument("--resources", action="store_true", help="also check the four r112 resource inventories")
    parser.add_argument("--from-product", type=Path, help="import from this local device/carmedia/lixiang directory")
    parser.add_argument("--layout", action="store_true", help="also check that known OEM source/config paths exist")
    args = parser.parse_args()
    if args.from_product and args.layout:
        parser.error("--layout checks an existing checkout; run it separately after import")
    aosp = args.aosp.resolve()
    try:
        root = args.from_product.resolve(strict=True) if args.from_product else local_path(aosp, PRODUCT)
        if args.from_product and (root == aosp or root in aosp.parents or aosp in root.parents):
            raise ValueError("Keep the local input directory separate from the destination checkout")
        files = check(root, args.resources)
        layout_ok = not args.layout or check_layout(aosp)
        if files is None or not layout_ok:
            return 1
        print(f"Known inputs: {len(files)} match (not a full tree check).")
        if args.from_product:
            import_files(root, aosp, files)
    except (OSError, ValueError) as exc:
        print(exc.strerror if isinstance(exc, OSError) else str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
