# Resolve the user-supplied image without modifying it.
system_image_dir_from_avd() {
    local rel
    [ -f "$AVD_CONFIG" ] || return 1
    rel=$(sed -n 's/^image\.sysdir\.1[[:space:]]*=[[:space:]]*//p' "$AVD_CONFIG" | head -1)
    rel=${rel%$'\r'}
    [ -n "$rel" ] || return 1
    case "$rel" in
        /*) printf '%s\n' "${rel%/}" ;;
        *) printf '%s\n' "$SDK/${rel%/}" ;;
    esac
}
