#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: build-android-image.sh <sync|prepare|build|build-oem|build-r113|package> <path> [output.zip]
  sync <aosp-dir>                     Fetch pinned AOSP revisions into a dedicated checkout.
  prepare <aosp-dir>                  Apply public patches and stage the open product without building.
  build <aosp-dir> <output.zip>       Build and package the open AAOS 11 ARM64 image.
  build-oem <prepared-dir> <zip>     Build an already prepared r113-based Li Auto tree (r114+).
  build-r113 <prepared-dir> <zip>    Alias for build-oem; does not verify a release revision.
  package <product-out> <zip>        Package existing QEMU images without building AOSP.
Set JOBS to override the default concurrency (8).
EOF
}

die() { printf '%s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null || die "Required command not found: $1"; }

case ${1:-} in -h|--help) usage; exit 0 ;; esac
case ${1:-} in
  sync|prepare) [[ $# == 2 ]] || { usage >&2; exit 2; } ;;
  build|build-oem|build-r113|package) [[ $# == 3 ]] || { usage >&2; exit 2; } ;;
  *) usage >&2; exit 2 ;;
esac

action=$1
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
jobs=${JOBS:-8}
tag=android-11.0.0_r48
manifest_url=https://android.googlesource.com/platform/manifest

if [[ $# == 3 ]]; then
  [[ $3 == *.zip ]] || die 'Output path must end in .zip'
  mkdir -p -- "$(dirname -- "$3")"
  output=$(cd -- "$(dirname -- "$3")" && pwd -P)/$(basename -- "$3")
  [[ ! -e $output && ! -L $output && ! -e $output.sha256 && ! -L $output.sha256 ]] ||
    die "Output or checksum already exists: $output"
  need zip
  if command -v sha256sum >/dev/null; then
    hash=(sha256sum)
  else
    need shasum
    hash=(shasum -a 256)
  fi
fi

package() {
  local product=$1 spec source dest
  for spec in system-qemu.img vendor-qemu.img ramdisk-qemu.img userdata.img kernel-ranchu system/build.prop; do
    [[ -s $product/$spec && -f $product/$spec ]] || die "Missing product file: $product/$spec"
  done
  stage=$(mktemp -d "$(dirname -- "$output")/.aaos-package.XXXXXXXX")
  # The only directory removed is the private staging directory created above.
  trap 'rm -rf -- "$stage"' EXIT
  mkdir -- "$stage/arm64-v8a"
  for spec in system-qemu.img:system.img vendor-qemu.img:vendor.img ramdisk-qemu.img:ramdisk.img \
      userdata.img:userdata.img kernel-ranchu:kernel-ranchu system/build.prop:build.prop; do
    source=${spec%:*}
    dest=${spec#*:}
    cp -L -- "$product/$source" "$stage/arm64-v8a/$dest"
  done
  for dest in VerifiedBootParams.textproto advancedFeatures.ini; do
    if [[ -s $product/$dest ]]; then
      cp -L -- "$product/$dest" "$stage/arm64-v8a/$dest"
    elif [[ $dest == advancedFeatures.ini && -n ${goldfish:-} && -s $goldfish/$dest ]]; then
      cp -L -- "$goldfish/$dest" "$stage/arm64-v8a/$dest"
    fi
  done
  gzip -dc -- "$root/tools/encryptionkey.img.gz" > "$stage/arm64-v8a/encryptionkey.img"
  (cd -- "$stage" && zip -q -1 -r image.zip arm64-v8a && zip -T image.zip >/dev/null)
  (cd -- "$stage" && "${hash[@]}" image.zip | awk -v file="$(basename -- "$output")" '{print $1 "  " file}' > image.sha256)
  # Hard links publish complete files and refuse to overwrite existing files.
  ln -- "$stage/image.zip" "$output"
  ln -- "$stage/image.sha256" "$output.sha256"
  printf 'Image: %s\nSHA-256: %s\n' "$output" "$output.sha256"
}

if [[ $action == package ]]; then
  package "$(cd -- "$2" && pwd -P)"
  exit
fi

[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || die 'AOSP needs an x86_64 Linux build host. Run package only to zip existing outputs.'
[[ $jobs =~ ^[1-9][0-9]*$ ]] || die 'JOBS must be a positive integer'

if [[ $action != build-r113 && $action != build-oem ]]; then
  # Only sync checkouts created for this script, never an existing production tree.
  if [[ $action == sync ]]; then mkdir -p -- "$2"; fi
  cd -- "$2"
  marker=.carmedia-aosp-tag
  if [[ $action == sync && ! -f $marker ]]; then
    [[ -z $(find . -mindepth 1 -maxdepth 1 -print -quit) ]] || die 'Choose an empty directory for the open AOSP checkout.'
    printf '%s\n' "$tag" > "$marker"
  fi
  [[ -f $marker && $(< "$marker") == "$tag" ]] || die 'Use sync first in a dedicated AOSP directory.'
  if [[ $action == sync ]]; then
    need repo
    repo init -u "$manifest_url" -b "$tag"
    # Keep the upstream manifest origin (fetch=".." resolves relative to it).
    # Use an alternate manifest so no upstream tracked manifest is overwritten.
    manifest=carmedia-pinned-aaos11.xml
    cp -- "$root/android/r113/aosp-manifest-r112.xml" ".repo/manifests/$manifest"
    repo sync --no-manifest-update -m "$manifest" -c -j"$jobs" --fail-fast
    exit
  fi

  [[ -f build/envsetup.sh ]] || die 'AOSP checkout incomplete. Run sync first.'
  product_dir=device/kubiki/aaos11
  if [[ -e $product_dir || -L $product_dir ]]; then
    if [[ ! -d $product_dir || -L $product_dir ]] || ! diff -qr "$root/android/aaos11" "$product_dir"; then
      die "Local product files differ: $product_dir. Review and update them before building."
    fi
  fi
  "$root/scripts/apply-aaos11-patches.sh" "$PWD"
  if [[ ! -d $product_dir ]]; then
    mkdir -p -- "$product_dir"
    cp -R -- "$root/android/aaos11/." "$product_dir/"
  fi
  if [[ $action == prepare ]]; then
    printf 'Open product is ready: %s\n' "$PWD/$product_dir"
    exit
  fi
  target=carmedia_aaos11_arm64-userdebug
else
  cd -- "$2"
  private_device=device/carmedia/lixiang
  [[ -f build/envsetup.sh && -f $private_device/carmedia_car_arm64.mk && -f $private_device/Android.bp ]] ||
    die 'Expected a prepared private AOSP tree with the carmedia_car_arm64 product.'
  if [[ ! -s $private_device/apps/PackageInstaller.apk ]] ||
    ! grep -Eq '^[[:space:]]*name:[[:space:]]*"PackageInstallerLixiang"' "$private_device/Android.bp" ||
    ! grep -Eq '^[[:space:]]*PRODUCT_PACKAGES[[:space:]]*\+=[[:space:]]*PackageInstallerLixiang([[:space:]]|$)' "$private_device/carmedia_car_arm64.mk"; then
    die 'The r113 installer module or its source APK is missing. Prepare the r113 tree first.'
  fi
  target=carmedia_car_arm64-userdebug
fi

goldfish=$PWD/device/generic/goldfish/data/etc
# envsetup/lunch are not nounset/errexit-safe on Android 11.
set +eu
# shellcheck disable=SC1091
source build/envsetup.sh || die 'Failed to load AOSP envsetup'
lunch "$target" || die "Failed to select $target"
set -e
m -j"$jobs"
product_out=$(get_build_var PRODUCT_OUT)
[[ -n $product_out ]] || die 'AOSP did not return PRODUCT_OUT'
package "$product_out"
