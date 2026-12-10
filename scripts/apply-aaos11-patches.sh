#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail

if [[ $# != 1 ]]; then
  printf 'Usage: %s <dedicated-open-aosp-dir>\n' "${0##*/}" >&2
  exit 2
fi

die() { printf '%s\n' "$*" >&2; exit 1; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd -- "$1"
marker=.carmedia-aosp-tag
[[ -f $marker && $(< "$marker") == android-11.0.0_r48 ]] ||
  die 'Use sync first in a dedicated open AOSP checkout.'

projects=(hardware/interfaces packages/services/Car)
revisions=(e7cb492bb835010b3d35496676200250b3b4697e 3bb8f40b0caf65a6b03cf50f40dd979b2d53388e)
patches=(vhal-deduplicate-events.patch car-vendor-property-groups.patch)
pending=()

# Check both projects before changing either. An already-applied patch is fine.
for i in "${!projects[@]}"; do
  project=${projects[i]}
  patch=$root/android/patches/${patches[i]}
  [[ $(git -C "$project" rev-parse --show-prefix) == '' &&
     $(git -C "$project" rev-parse HEAD) == "${revisions[i]}" ]] ||
    die "Unexpected AOSP revision in $project (expected ${revisions[i]})"
  if git -C "$project" apply --check "$patch" 2>/dev/null; then
    pending+=("$i")
  elif git -C "$project" apply --reverse --check "$patch" 2>/dev/null; then
    printf 'Already applied: %s\n' "${patches[i]}"
  else
    die "Patch does not match $project: ${patches[i]}. Review local changes."
  fi
done

# Use the count-safe form for Bash 3 / 4.3 with nounset enabled.
for i in ${pending[@]+"${pending[@]}"}; do
  git -C "${projects[i]}" apply "$root/android/patches/${patches[i]}"
  printf 'Applied: %s\n' "${patches[i]}"
done
