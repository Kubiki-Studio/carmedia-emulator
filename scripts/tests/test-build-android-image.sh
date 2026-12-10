#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
script=$root/scripts/build-android-image.sh
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
product="$tmp/product out"
archive="$tmp/output image.zip"
mkdir -p "$product/system"

for file in system-qemu.img vendor-qemu.img ramdisk-qemu.img userdata.img kernel-ranchu \
    system/build.prop advancedFeatures.ini VerifiedBootParams.textproto; do
  printf '%s\n' "$file" > "$product/$file"
done
printf 'incorrect raw ramdisk\n' > "$product/ramdisk.img"
printf 'do not package signing files\n' > "$product/platform.pk8"

"$script" package "$product" "$archive"
unzip -tq "$archive"
for spec in system-qemu.img:system.img vendor-qemu.img:vendor.img ramdisk-qemu.img:ramdisk.img \
    userdata.img:userdata.img kernel-ranchu:kernel-ranchu system/build.prop:build.prop \
    advancedFeatures.ini:advancedFeatures.ini VerifiedBootParams.textproto:VerifiedBootParams.textproto; do
  [[ $(unzip -p "$archive" "arm64-v8a/${spec#*:}") == "${spec%:*}" ]]
done
unzip -p "$archive" arm64-v8a/encryptionkey.img > "$tmp/encryptionkey.img"
gzip -dc "$root/tools/encryptionkey.img.gz" | cmp - "$tmp/encryptionkey.img"
if unzip -Z1 "$archive" | grep -q 'platform\.pk8'; then
  printf 'Signing file unexpectedly packaged\n' >&2
  exit 1
fi
if "$script" package "$product" "$archive"; then
  printf 'Existing ZIP unexpectedly accepted\n' >&2
  exit 1
fi
(cd "$tmp" && shasum -a 256 -c "$(basename "$archive").sha256")

mv "$product/ramdisk-qemu.img" "$product/ramdisk-qemu.img.bak"
if "$script" package "$product" "$tmp/incomplete.zip"; then
  printf 'Incomplete product unexpectedly accepted\n' >&2
  exit 1
fi
[[ ! -e $tmp/incomplete.zip && ! -e $tmp/incomplete.zip.sha256 ]]

# Exercise orchestration on macOS too, without Repo, a network, or a full AOSP tree.
mkdir "$tmp/bin"
cat > "$tmp/bin/uname" <<'EOF'
#!/usr/bin/env bash
case "$1" in -s) echo Linux ;; -m) echo x86_64 ;; *) exit 1 ;; esac
EOF
cat > "$tmp/bin/repo" <<'EOF'
#!/usr/bin/env bash
case "$*" in
  'init -u https://android.googlesource.com/platform/manifest -b android-11.0.0_r48') touch .test-init ;;
  'sync -c -j3 --fail-fast') test -f .test-init ;;
  *) exit 1 ;;
esac
EOF
chmod +x "$tmp/bin/uname" "$tmp/bin/repo"
export PATH="$tmp/bin:$PATH" JOBS=3
checkout="$tmp/aosp"
"$script" sync "$checkout"

# Reconstruct the unmodified hunk context for offline git-apply testing.
# Only revision lookup is mocked; apply, failure and reverse checks use real git.
TEST_GIT=$(command -v git)
export TEST_GIT
cat > "$tmp/bin/git" <<'EOF'
#!/usr/bin/env bash
if [[ ${3:-} == rev-parse && ${4:-} == HEAD ]]; then
  case "$2" in
    hardware/interfaces) echo e7cb492bb835010b3d35496676200250b3b4697e ;;
    packages/services/Car) echo 3bb8f40b0caf65a6b03cf50f40dd979b2d53388e ;;
    *) exit 1 ;;
  esac
else
  exec "$TEST_GIT" "$@"
fi
EOF
chmod +x "$tmp/bin/git"
for spec in hardware/interfaces:vhal-deduplicate-events.patch packages/services/Car:car-vendor-property-groups.patch; do
  patch=$root/android/patches/${spec#*:}
  repo=$checkout/${spec%:*}
  file=$(awk '/^--- a\//{print substr($2,3);exit}' "$patch")
  mkdir -p "$repo/$(dirname "$file")"
  git -C "$repo" init -q
  awk '/^@@ /{h=1; next} h && /^[ -]/{print substr($0,2)}' "$patch" > "$repo/$file"
done
cp "$repo/$file" "$tmp/car.before"
printf 'mismatched context\n' > "$repo/$file"
if "$root/scripts/apply-aaos11-patches.sh" "$checkout"; then
  printf 'Mismatched patch unexpectedly accepted\n' >&2
  exit 1
fi
git -C "$checkout/hardware/interfaces" apply --check "$root/android/patches/vhal-deduplicate-events.patch"
cp "$tmp/car.before" "$repo/$file"

mkdir "$checkout/build"
cat > "$checkout/build/envsetup.sh" <<'EOF'
lunch() {
  [[ $1 == carmedia_aaos11_arm64-userdebug && -f device/kubiki/aaos11/BoardConfig.mk &&
     -s device/kubiki/aaos11/limesh/assets/test-signals.json ]]
}
m() { [[ $1 == -j3 ]]; }
get_build_var() { [[ $1 == PRODUCT_OUT ]] && printf '%s\n' "$TEST_PRODUCT_OUT"; }
EOF
mv "$product/ramdisk-qemu.img.bak" "$product/ramdisk-qemu.img"
export TEST_PRODUCT_OUT="$product"
"$script" build "$checkout" "$tmp/open.zip"
[[ -s $tmp/open.zip && -s $tmp/open.zip.sha256 ]]
"$root/scripts/apply-aaos11-patches.sh" "$checkout"
