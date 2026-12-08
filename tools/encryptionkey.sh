# Шаблон раздела ключа шифрования эмулятора.
# Образ Lixiang не включает encryptionkey.img: продукт не копирует prebuilt
# goldfish в PRODUCT_OUT, а упаковка молча пропускает отсутствующий файл.
# Эмулятор при первом запуске ищет этот файл рядом с system.img. Если его нет
# и в каталоге AVD ещё нет своей копии, процесс завершается:
#   no init encryptionkey.img
#   Encryption is requested but failed to create encrypt partition.
# Файл — стандартный 18 МиБ образ из SDK (SHA-256 ниже), не ключ пользователя.

ENCRYPTIONKEY_BYTES=18874368
ENCRYPTIONKEY_SHA256=522bd0b6a2c92e37de465059bb9487bb9597a9aae032b469a8ebe0b38146d8c3

encryptionkey_template() {
    local here
    here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    printf '%s\n' "$here/encryptionkey.img.gz"
}

encryptionkey_file_ok() {
    local path="$1" size
    [ -f "$path" ] || return 1
    size=$(stat -f%z "$path" 2>/dev/null || stat -c%s "$path")
    [ "$size" = "$ENCRYPTIONKEY_BYTES" ]
}

# Кладёт шаблон в dest, если файла нет или размер неверный.
# Уже существующий файл нужного размера не перезаписывается: эмулятор хранит
# изменения в encryptionkey.img.qcow2, а сырой образ должен остаться на месте.
install_encryptionkey() {
    local dest="$1" template tmp size sum
    encryptionkey_file_ok "$dest" && return 0
    template="$(encryptionkey_template)"
    if [ ! -f "$template" ]; then
        printf '\033[31m%s\033[0m\n' "Нет шаблона раздела шифрования: $template" >&2
        return 1
    fi
    mkdir -p "$(dirname "$dest")"
    tmp="$(mktemp "${dest}.XXXXXX")"
    if ! gzip -dc "$template" > "$tmp"; then
        rm -f "$tmp"
        printf '\033[31m%s\033[0m\n' "Не удалось распаковать encryptionkey.img" >&2
        return 1
    fi
    size=$(stat -f%z "$tmp" 2>/dev/null || stat -c%s "$tmp")
    sum=$(shasum -a 256 "$tmp" | awk '{print $1}')
    if [ "$size" != "$ENCRYPTIONKEY_BYTES" ] || [ "$sum" != "$ENCRYPTIONKEY_SHA256" ]; then
        rm -f "$tmp"
        printf '\033[31m%s\033[0m\n' "Шаблон encryptionkey.img повреждён" >&2
        return 1
    fi
    mv "$tmp" "$dest"
    printf '\033[32m%s\033[0m\n' "Добавлен encryptionkey.img: $dest"
}

# Каталог system image из config.ini AVD. Ожидает переменные AVD_CONFIG и SDK.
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

# fstab образа просит раздел encrypt. Эмулятор копирует encryptionkey.img из
# каталога system image в AVD только если исходный файл уже лежит рядом с
# system.img. В архиве образа его нет, поэтому свежая установка падает до
# загрузки. Кладём стандартный шаблон и в образ, и в AVD.
ensure_encryptionkey() {
    local sysdir avd_dir
    sysdir=$(system_image_dir_from_avd) || return 0
    if [ ! -d "$sysdir" ]; then
        printf '\033[31m%s\033[0m\n' "Нет каталога системного образа: $sysdir" >&2
        return 1
    fi
    [ -f "$sysdir/system.img" ] || return 0
    install_encryptionkey "$sysdir/encryptionkey.img" || return 1
    avd_dir="$(dirname "$AVD_CONFIG")"
    if [ -d "$avd_dir" ]; then
        install_encryptionkey "$avd_dir/encryptionkey.img" || return 1
    fi
}
