#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Complete the board, VHAL and installer inputs in a dedicated OEM checkout."""

import argparse
import hashlib
from pathlib import Path
import re


REFERENCE = Path(__file__).resolve().parents[1] / "android/r113"
PRODUCT = Path("device/carmedia/lixiang")
BOARD = Path("device/carmedia/emulator64_arm64/BoardConfig.mk")
VHAL = Path("hardware/interfaces/automotive/vehicle/2.0/default/impl/vhal_v2_0")
MODULE = "PackageInstallerLixiang"
INSTALLER = PRODUCT / "apps/PackageInstaller.apk"
TAG = "android-11.0.0_r48"


def path_in(root, relative):
    for part in relative.parts:
        root /= part
        if root.is_symlink():
            raise ValueError(f"Symbolic link in checkout: {relative}")
    return root


def module_suffix(original, declaration, fragment):
    matches = list(re.finditer(declaration, original, re.MULTILINE))
    if len(matches) > 1:
        raise ValueError(f"Duplicate {MODULE} declaration; resolve it manually")
    if matches:
        return ""
    separator = "\n" if original.endswith("\n") else "\n\n"
    return separator + fragment + "\n"


def write_new(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def prepare(aosp, matrix, board_file):
    marker = path_in(aosp, Path(".carmedia-aosp-tag"))
    if (not marker.is_file() or marker.read_text().strip() != TAG
            or not (aosp / "build/envsetup.sh").is_file()):
        raise ValueError("Use a dedicated checkout created by build-android-image.sh sync")
    if (aosp / "device/kubiki/aaos11").exists():
        raise ValueError("Use a separate OEM checkout, not the prepared open AAOS tree")
    matrix = matrix.resolve(strict=True)
    if board_file:
        board_file = board_file.resolve(strict=True)
    for source in (matrix, board_file):
        if source and (source == aosp or aosp in source.parents):
            raise ValueError("Supply source configs from outside the destination checkout")
    board = path_in(aosp, BOARD)
    vhal = path_in(aosp, VHAL / "LixiangConfig.inc")
    default_config = path_in(aosp, VHAL / "DefaultConfig.h")
    if not re.search(r'^\s*#\s*include\s+"LixiangConfig\.inc"', default_config.read_text(), re.M):
        raise ValueError("Apply the OEM VHAL config include change before running this command")
    apk = path_in(aosp, INSTALLER)
    expected = next(row.split("\t")[:2] for row in
                    (REFERENCE / "external-binaries.tsv").read_text().splitlines()
                    if row.endswith("\tapps/PackageInstaller.apk"))
    if (not apk.is_file() or apk.stat().st_size != int(expected[0])
            or hashlib.sha256(apk.read_bytes()).hexdigest() != expected[1]):
        raise ValueError("Import the original r113 apps/PackageInstaller.apk before preparing configs")

    board_data = (board_file or REFERENCE / "device/emulator64_arm64/BoardConfig.mk.reference").read_bytes()
    matrix_data = matrix.read_bytes()
    if not board_data.strip() or not matrix_data.strip():
        raise ValueError("Board and VHAL configs must not be empty")
    for dest, data in ((board, board_data), (vhal, matrix_data)):
        if dest.exists() and dest.read_bytes() != data:
            raise ValueError(f"Destination differs; not overwriting {dest.relative_to(aosp)}")

    bp = path_in(aosp, PRODUCT / "Android.bp")
    mk = path_in(aosp, PRODUCT / "carmedia_car_arm64.mk")
    bp_reference = (REFERENCE / "device/lixiang/Android.bp.reference").read_text()
    mk_reference = (REFERENCE / "device/lixiang/carmedia_car_arm64.mk.reference").read_text()
    bp_original, mk_original = bp.read_text(), mk.read_text()
    name = rf'^[ \t]*name:[ \t]*"{MODULE}"[ \t]*,'
    package = rf'^[ \t]*PRODUCT_PACKAGES[ \t]*\+=[ \t]*{MODULE}[ \t]*$'
    bp_fragment = re.search(rf'^android_app_import \{{\n[ \t]*name: "{MODULE}",\n.*?^\}}',
                            bp_reference, re.MULTILINE | re.DOTALL)
    mk_fragment = re.search(package, mk_reference, re.MULTILINE)
    if not bp_fragment or not mk_fragment:
        raise ValueError("Missing r113 installer module in repository references")
    bp_suffix = module_suffix(bp_original, name, bp_fragment.group())
    mk_suffix = module_suffix(mk_original, package, mk_fragment.group())

    for dest, data in ((board, board_data), (vhal, matrix_data)):
        if not dest.exists():
            write_new(dest, data)
    for dest, suffix in ((bp, bp_suffix), (mk, mk_suffix)):
        if suffix:
            with dest.open("a", encoding="utf-8") as stream:
                stream.write(suffix)
    print("Board and VHAL configs staged; missing r113 installer declarations added.")
    if not board_file:
        print("BoardConfig is reconstructed, not a byte-for-byte r113 snapshot.")
    print("This step does not apply the remaining OEM changes or verify compilation.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aosp", type=Path)
    parser.add_argument("--vhal-config", required=True, type=Path)
    parser.add_argument("--board-config", type=Path,
                        help="use your own board config instead of the reconstructed one")
    args = parser.parse_args()
    try:
        prepare(args.aosp.resolve(strict=True), args.vhal_config, args.board_config)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
