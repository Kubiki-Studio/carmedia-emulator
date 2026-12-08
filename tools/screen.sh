#!/bin/bash
# Открывает экран головы Lixiang в отдельном окне.
#
# Запускать можно из любой папки:
#   ./screen.sh 1     центральный, 2880x1620
#   ./screen.sh 2     пассажирский, 2880x1620
#   ./screen.sh 3     HUD, 800x320 (машина, скорость, передача)
#   ./screen.sh all   все три сразу
#   ./screen.sh cockpit     водительский + пассажирский в общей рамке Lixiang
#   ./screen.sh cockpit-hud то же самое, HUD отдельной панелью сверху
#   ./screen.sh cockpit-stop закрыть кокпит, не останавливая Android
#   ./screen.sh data  заполнить систему данными (пресет + сигналы шины)
#   ./screen.sh start запустить сам эмулятор (если он ещё не работает)
#   ./screen.sh stop  полностью остановить именно lixiang-a11
#   ./screen.sh restart остановить и заново запустить с видимым окном
#   LIXIANG_HEADLESS=1 ./screen.sh start  запустить без стандартного окна QEMU
#   ./screen.sh displays  вернуть пассажирский экран и HUD после сбоя фреймворка Android
#                     (без перезапуска Android и без перезаписи данных машины)
#   ./screen.sh       показать, что сейчас есть
#
# Нумерация человеческая (1, 2, 3), внутри Android они зовутся 0, 1, 2.
#
# Зачем скрипт: у эмулятора все экраны сидят в ОДНОМ окне и раскладывает он их сам,
# повлиять на расположение нельзя (смещения hw.displayN.xOffset он игнорирует, проверено).
# Режим cockpit собирает два экрана в общую рамку напрямую через ADB, а HUD делает
# отдельной включаемой панелью. Старые команды 1/2/3/all используют scrcpy.
#
# ВАЖНО: запускать надо из СВОЕГО терминала. Если запустить из фонового процесса, окна
# создаются, значки в доке появляются, а на экране их не видно.

set -u

SDK="${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}"
# Android Emulator may prefer ANDROID_HOME to ANDROID_SDK_ROOT. Both must
# point to the selected SDK, especially in the standalone app.
export ANDROID_HOME="$SDK" ANDROID_SDK_ROOT="$SDK"
ADB="$SDK/platform-tools/adb"
export PATH="$SDK/platform-tools:$PATH"
# Если запущено несколько эмуляторов, голый adb отвечает "more than one device".
# Работаем с нашим lixiang-a11, по умолчанию он emulator-5554; можно переопределить снаружи.
export ANDROID_SERIAL="${ANDROID_SERIAL:-emulator-5554}"
EMU="$SDK/emulator/emulator"
AVD="lixiang-a11"
AVD_CONFIG="$HOME/.android/avd/$AVD.avd/config.ini"
AVD_USER_CONFIG="$HOME/.android/avd/$AVD.avd/emulator-user.ini"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=system-image.sh
source "$TOOLS_DIR/system-image.sh"
# shellcheck source=encryptionkey.sh
source "$TOOLS_DIR/encryptionkey.sh"
COCKPIT_SOURCE="$TOOLS_DIR/LixiangCockpit.swift"
COCKPIT_PLIST_SOURCE="$TOOLS_DIR/LixiangCockpit-Info.plist"
COCKPIT_APP="/private/tmp/LixiangCockpit-$UID.app"
COCKPIT_BIN="$COCKPIT_APP/Contents/MacOS/LixiangCockpit"
COCKPIT_CACHE="/private/tmp/lixiang-cockpit-swift-cache-$UID"
COCKPIT_LOG="/tmp/lixiang-cockpit.log"
# Автомасштаб QEMU рассчитывается до появления пассажирского экрана и HUD, поэтому
# после их добавления общая мозаика не помещается в окно. 0.35 вмещает три дисплея
# на основном мониторе 3440x1440; при необходимости можно переопределить снаружи.
WINDOW_SCALE="${LIXIANG_WINDOW_SCALE:-0.35}"
EMU_CORES="${LIXIANG_CORES:-8}"
HEADLESS="${LIXIANG_HEADLESS:-0}"

err() { if [ -t 2 ]; then printf '\033[31m%s\033[0m\n' "$1" >&2; else printf '%s\n' "$1" >&2; fi; }
ok() { if [ -t 1 ]; then printf '\033[32m%s\033[0m\n' "$1"; else printf '%s\n' "$1"; fi; }

emulator_pids() {
    pgrep -f "qemu-system-aarch64.*-avd $AVD( |$)" 2>/dev/null || true
}

emulator_is_headless() {
    local pids
    pids="$(emulator_pids)"
    [ -n "$pids" ] || return 1
    ps -p $(printf '%s\n' "$pids" | tr '\n' ' ') -o command= 2>/dev/null | \
        grep -Eq 'qemu-system-aarch64-headless|(^| )-no-window( |$)'
}

stop_emulator() {
    local pids pid
    stop_cockpit >/dev/null 2>&1 || true
    pids="$(emulator_pids)"
    if [ -z "$pids" ]; then
        ok "Эмулятор уже остановлен."
        return 0
    fi

    echo "Останавливаю эмулятор..."
    "$ADB" emu kill >/dev/null 2>&1 || true
    for _ in $(seq 1 12); do
        [ -z "$(emulator_pids)" ] && { ok "Остановлен."; return 0; }
        sleep 1
    done

    # Консоль headless-QEMU иногда отвечает OK, но сам процесс не завершает.
    # Посылаем SIGTERM только PID нашего AVD, не затрагивая другие эмуляторы.
    pids="$(emulator_pids)"
    for pid in $pids; do
        kill "$pid" 2>/dev/null || true
    done
    for _ in $(seq 1 12); do
        [ -z "$(emulator_pids)" ] && { ok "Остановлен."; return 0; }
        sleep 1
    done

    # Зависший headless-процесс может игнорировать и консольную команду, и SIGTERM.
    # PID снова получаем строго по имени этого AVD перед принудительным завершением.
    pids="$(emulator_pids)"
    for pid in $pids; do
        kill -KILL "$pid" 2>/dev/null || true
    done
    for _ in $(seq 1 5); do
        [ -z "$(emulator_pids)" ] && { ok "Остановлен принудительно."; return 0; }
        sleep 1
    done

    err "Процесс lixiang-a11 не завершился даже после SIGKILL."
    return 1
}

# Android Studio иногда обнуляет дополнительные дисплеи в config.ini. Тогда служба
# MultiDisplay запускается, но QEMU не передаёт ей ни пассажирский экран, ни HUD.
# Перед стартом возвращаем проверенную конфигурацию головы; исходник сохраняем один раз.
ensure_display_config() {
    [ -f "$AVD_CONFIG" ] || { err "Не найден конфиг AVD: $AVD_CONFIG"; return 1; }
    if grep -qFx "hw.display1.width = 2880" "$AVD_CONFIG" && \
       grep -qFx "hw.display1.height = 1620" "$AVD_CONFIG" && \
       grep -qFx "hw.display1.density = 160" "$AVD_CONFIG" && \
       grep -qFx "hw.display1.flag = 1737" "$AVD_CONFIG" && \
       grep -qFx "hw.display2.width = 800" "$AVD_CONFIG" && \
       grep -qFx "hw.display2.height = 320" "$AVD_CONFIG" && \
       grep -qFx "hw.display2.density = 160" "$AVD_CONFIG" && \
       grep -qFx "hw.display2.flag = 1737" "$AVD_CONFIG"; then
        return 0
    fi

    [ -f "$AVD_CONFIG.bak-screen" ] || cp -p "$AVD_CONFIG" "$AVD_CONFIG.bak-screen"
    sed -E -i '' \
        -e 's/^hw\.display1\.width = .*/hw.display1.width = 2880/' \
        -e 's/^hw\.display1\.height = .*/hw.display1.height = 1620/' \
        -e 's/^hw\.display1\.density = .*/hw.display1.density = 160/' \
        -e 's/^hw\.display1\.flag = .*/hw.display1.flag = 1737/' \
        -e 's/^hw\.display2\.width = .*/hw.display2.width = 800/' \
        -e 's/^hw\.display2\.height = .*/hw.display2.height = 320/' \
        -e 's/^hw\.display2\.density = .*/hw.display2.density = 160/' \
        -e 's/^hw\.display2\.flag = .*/hw.display2.flag = 1737/' \
        "$AVD_CONFIG"
    ok "Конфигурация пассажирского экрана и HUD восстановлена."
}

# Гость рисует 3D-карточку машины (com.lixiang.eid, Unity) непрерывно на ~20 fps. Дефолтный
# транспорт GLES гость→хост — pipe, самый медленный: почти вся его стоимость уходит в накладные
# расходы канала (kernel-время потока UnityGfxDeviceW). Быстрый путь эмулятора — asg
# (address space graphics); устройство /dev/goldfish_address_space в образе есть. На нашем образе
# asg снижает CPU хоста примерно на четверть без потери качества и без пересборки. Ставим его до
# запуска, если ещё не стоит; исходник конфига сохраняем один раз.
ensure_gltransport() {
    [ -f "$AVD_CONFIG" ] || { err "Не найден конфиг AVD: $AVD_CONFIG"; return 1; }
    if grep -qFx "hw.gltransport = asg" "$AVD_CONFIG"; then
        return 0
    fi
    [ -f "$AVD_CONFIG.bak-gltransport" ] || cp -p "$AVD_CONFIG" "$AVD_CONFIG.bak-gltransport"
    if grep -q '^hw\.gltransport[[:space:]]*=' "$AVD_CONFIG"; then
        sed -E -i '' 's/^hw\.gltransport[[:space:]]*=.*/hw.gltransport = asg/' "$AVD_CONFIG"
    else
        printf 'hw.gltransport = asg\n' >> "$AVD_CONFIG"
    fi
    ok "Транспорт графики переключён на asg (быстрый путь GLES)."
}

ensure_window_scale() {
    [ -f "$AVD_USER_CONFIG" ] || return 0
    [ -f "$AVD_USER_CONFIG.bak-screen" ] || cp -p "$AVD_USER_CONFIG" "$AVD_USER_CONFIG.bak-screen"
    if grep -q '^window\.scale[[:space:]]*=' "$AVD_USER_CONFIG"; then
        sed -E -i '' "s/^window\.scale[[:space:]]*=.*/window.scale = $WINDOW_SCALE/" \
            "$AVD_USER_CONFIG"
    else
        printf 'window.scale = %s\n' "$WINDOW_SCALE" >> "$AVD_USER_CONFIG"
    fi
}

android_framework_ready() {
    [ "$("$ADB" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ] || return 1
    "$ADB" shell service check activity 2>/dev/null | grep -q 'found' || return 1
    "$ADB" shell service check display 2>/dev/null | grep -q 'found' || return 1
    "$ADB" shell pm path com.android.launcher3 2>/dev/null | grep -q '^package:' || return 1
}

display_count() {
    "$ADB" shell "dumpsys display 2>/dev/null | grep -c 'mDisplayId='" 2>/dev/null | tr -d '\r'
}

check_emulator() {
    if ! pgrep -f qemu-system-aarch64 >/dev/null 2>&1; then
        err "Эмулятор не запущен."
        echo
        echo "  ./screen.sh start"
        echo
        echo "Эта команда поднимет эмулятор, дождётся загрузки и включит дополнительные экраны."
        echo "Займёт пару минут. После неё открывай окна: ./screen.sh 1, 2, 3 или all."
        exit 1
    fi
    if [ "$("$ADB" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" != "1" ]; then
        err "Эмулятор ещё грузится, подожди."
        exit 1
    fi
}

# Дополнительные экраны эмулятор поднимает не сам: он шлёт команду службе ДО окончания
# загрузки и промахивается. Поэтому досылаем сами, иногда с нескольких попыток.
raise_displays() {
    local n
    n="$(display_count)"
    [ "${n:-1}" -ge 3 ] 2>/dev/null && return 0
    echo "Поднимаю дополнительные экраны..."
    for _ in 1 2 3 4; do
        "$ADB" shell "am broadcast -a com.android.emulator.multidisplay.START \
            -n com.android.emulator.multidisplay/.MultiDisplayServiceReceiver" >/dev/null 2>&1
        # Обычно дисплеи готовы через 1–3 секунды; не досиживаем фиксированные 12.
        for _ in $(seq 1 12); do
            sleep 1
            n="$(display_count)"
            [ "${n:-1}" -ge 3 ] 2>/dev/null && { ok "Готово, экранов: $n"; return 0; }
        done
    done
    err "Дополнительные экраны поднять не удалось, доступен только центральный."
    return 1
}

show_list() {
    echo "Экраны сейчас:"
    "$ADB" shell "dumpsys display 2>/dev/null | grep -oE '\"[^\"]*\": uniqueId=\"[^\"]*\", [0-9]+ x [0-9]+'" \
        2>/dev/null | tr -d '\r' | nl -w3 -s'. '
    echo
    echo "Открыть:  ./screen.sh 1   (центральный)"
    echo "          ./screen.sh 2   (пассажирский)"
    echo "          ./screen.sh 3   (HUD)"
    echo "          ./screen.sh all"
    echo "          ./screen.sh cockpit      (два экрана в рамке Lixiang)"
    echo "          ./screen.sh cockpit-hud  (рамка + HUD сверху)"
    echo "Заполнить данными заново:  ./screen.sh data"
}

open_display() {
    local num="$1" id title width
    command -v scrcpy >/dev/null 2>&1 || {
        err "Для отдельных окон нужен scrcpy: brew install scrcpy"
        return 1
    }
    case "$num" in
        1) id=0; title="Lixiang центральный"; width=1700 ;;
        2) id=1; title="Lixiang пассажирский"; width=1300 ;;
        3) id=2; title="Lixiang HUD"; width=900 ;;
        *) err "Не знаю экран «$num». Бывают 1, 2, 3."; exit 1 ;;
    esac

    if pgrep -f "scrcpy.*--serial=$ANDROID_SERIAL.*--display-id=$id" >/dev/null 2>&1; then
        ok "Экран $num уже открыт."
        return 0
    fi

    ok "Открываю экран $num ($title)..."
    scrcpy --serial="$ANDROID_SERIAL" --display-id="$id" --window-title="$title" --window-width="$width" \
           --no-audio --stay-awake &
    sleep 2
}

stop_scrcpy_displays() {
    local pids pid
    pids="$(pgrep -f "scrcpy.*--serial=$ANDROID_SERIAL.*--display-id=[012]" 2>/dev/null || true)"
    for pid in $pids; do
        kill "$pid" 2>/dev/null || true
    done
}

stop_cockpit() {
    local pids pid
    stop_scrcpy_displays
    pids="$(pgrep -f "$COCKPIT_BIN.*--serial $ANDROID_SERIAL" 2>/dev/null || true)"
    for pid in $pids; do
        kill "$pid" 2>/dev/null || true
    done
    "$ADB" shell "pkill -f com.genymobile.scrcpy" >/dev/null 2>&1 || true
}

build_cockpit() {
    [ -f "$COCKPIT_SOURCE" ] || { err "Не найден $COCKPIT_SOURCE"; return 1; }
    [ -f "$COCKPIT_PLIST_SOURCE" ] || { err "Не найден $COCKPIT_PLIST_SOURCE"; return 1; }
    command -v swiftc >/dev/null 2>&1 || {
        err "Для режима кокпита нужны Xcode Command Line Tools: xcode-select --install"
        return 1
    }
    if [ ! -x "$COCKPIT_BIN" ] || [ "$COCKPIT_SOURCE" -nt "$COCKPIT_BIN" ] || \
       [ "$COCKPIT_PLIST_SOURCE" -nt "$COCKPIT_BIN" ] || \
       [ ! -f "$COCKPIT_APP/Contents/Info.plist" ]; then
        echo "Собираю рамку кокпита (только при первом запуске)..."
        mkdir -p "$COCKPIT_CACHE" "$COCKPIT_APP/Contents/MacOS"
        cp "$COCKPIT_PLIST_SOURCE" "$COCKPIT_APP/Contents/Info.plist"
        swiftc -module-cache-path "$COCKPIT_CACHE" "$COCKPIT_SOURCE" \
            -o "$COCKPIT_BIN" -framework AppKit >"$COCKPIT_LOG" 2>&1 || {
            err "Не удалось собрать рамку, смотри $COCKPIT_LOG"
            return 1
        }
    fi
}

open_cockpit() {
    local with_hud="${1:-0}" pids args=""
    build_cockpit || return 1

    stop_cockpit
    sleep 1
    [ "$with_hud" = "1" ] && args="--hud"

    /usr/bin/open -n "$COCKPIT_APP" --args \
        --adb "$ADB" --serial "$ANDROID_SERIAL" \
        --log "$COCKPIT_LOG" $args >/dev/null 2>&1 || {
        err "Не удалось запустить приложение кокпита."
        return 1
    }
    for _ in $(seq 1 20); do
        sleep 0.25
        pids="$(pgrep -f "$COCKPIT_BIN.*--serial $ANDROID_SERIAL" 2>/dev/null || true)"
        if [ -n "$pids" ]; then
            if [ "$with_hud" = "1" ]; then
                ok "Кокпит Lixiang открыт, HUD включён."
            else
                ok "Кокпит Lixiang открыт. HUD: ./screen.sh cockpit-hud"
            fi
            return 0
        fi
    done
    err "Кокпит не открылся, смотри $COCKPIT_LOG"
    return 1
}

# Предзаполнение данными. Без него оболочка показывает нули и прочерки: свойства машины
# в эмуляторе никто не выставляет, а часть значений идёт не через VHAL, а через шину данных.
# Два источника:
#   preset-driving.tsv  - свойства VHAL (скорость, передача, пробег, шины, климат и прочее)
#   bus-signals.txt     - необязательный локальный список дополнительных сигналов.
fill_data() {
    local dir n=0 commands="" prop value note path
    dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

    if [ -f "$dir/preset-driving.tsv" ]; then
        ok "Заполняю свойства машины..."
        while IFS=$'\t' read -r prop value note; do
            [ -z "$prop" ] && continue
            case "$prop" in \#*) continue ;; esac
            prop="${prop#0x}"
            commands="${commands}am broadcast -f 0x01000000 -a com.carmedia.limesh.VHALSET --es prop '$prop' --es value '$value' >/dev/null\n"
            n=$((n+1))
        done < "$dir/preset-driving.tsv"
        printf '%b' "$commands" | "$ADB" shell sh
        sleep 2
        ok "Свойств применено: $n"
    else
        err "Не нашёл preset-driving.tsv рядом со скриптом"
    fi

    if [ -f "$dir/bus-signals.txt" ]; then
        ok "Заполняю сигналы шины данных..."
        n=0
        commands=""
        while read -r path; do
            [ -z "$path" ] && continue
            commands="${commands}am broadcast -f 0x01000000 -a com.carmedia.limesh.SET --es path '$path' --es value 0 >/dev/null\n"
            n=$((n+1))
        done < "$dir/bus-signals.txt"
        printf '%b' "$commands" | "$ADB" shell sh
        ok "Сигналов задано: $n"
    fi
}

# Запуск самого эмулятора. Отдельной командой, потому что грузится он пару минут.
# Док пассажирского экрана (RustFunAppPanel) ставит лаунчер. Он стартует раньше, чем эмулятор
# поднимает пассажирский экран, запоминает менеджер окон центрального экрана и потом, получив
# «экран готов», ставит док не туда. На машине экраны есть с загрузки, там этого не бывает.
# Лечится перезапуском лаунчера, когда экран уже есть: его тут же поднимает система, данные целы.
# Строку состояния StatusBar-D1 оболочка с круга 86 ставит сама. Если док уже есть, ничего не делаем.
restart_ui() {
    # На холодной загрузке лаунчер может создать RustFunAppPanel ещё до появления display 1 и
    # ошибочно привязать его к центральному display 0. Проверять одно имя окна недостаточно:
    # готовым считаем только пассажирский док, реально зарегистрированный на display 1.
    local passenger_ok=0 central_ok=0
    "$ADB" shell dumpsys window windows 2>/dev/null | \
        grep -A3 "RustFunAppPanel}:" | grep -q "mDisplayId=1 " && passenger_ok=1
    "$ADB" shell dumpsys window windows 2>/dev/null | \
        grep -A3 "CarNavigationBarBottom}:" | grep -q "mDisplayId=0 " && central_ok=1
    [ "$passenger_ok" -eq 1 ] && [ "$central_ok" -eq 1 ] && return 0

    if [ "$("$ADB" shell id -u 2>/dev/null | tr -d '\r')" != "0" ]; then
        "$ADB" root >/dev/null 2>&1; "$ADB" wait-for-device
        [ "$("$ADB" shell id -u 2>/dev/null | tr -d '\r')" = "0" ] || \
            { err "Нужен adb root, без него доки экранов не восстановить."; return 1; }
    fi

    if [ "$passenger_ok" -ne 1 ]; then
        echo "Поднимаю док на пассажирском экране..."
        "$ADB" shell 'p=$(pidof com.android.launcher3); [ -n "$p" ] && kill $p; \
            for i in $(seq 1 40); do pidof com.android.launcher3 >/dev/null && break; usleep 500000; done; \
            for i in $(seq 1 40); do dumpsys window windows | grep -A3 "RustFunAppPanel}:" | grep -q "mDisplayId=1 " && break; usleep 500000; done' \
            >/dev/null 2>&1
    fi

    # Ошибочный пассажирский NAVIGATION_BAR на display 0 мог занять единственное место раньше
    # NavigationBar.apk. После переноса RustFunAppPanel перезапускаем только процесс дока, если
    # его центральное окно так и не появилось.
    if ! "$ADB" shell dumpsys window windows 2>/dev/null | \
            grep -A3 "CarNavigationBarBottom}:" | grep -q "mDisplayId=0 "; then
        echo "Восстанавливаю центральный док..."
        "$ADB" shell 'p=$(pidof com.lixiang.car.navi); [ -n "$p" ] && kill $p; \
            for i in $(seq 1 40); do dumpsys window windows | grep -A3 "CarNavigationBarBottom}:" | grep -q "mDisplayId=0 " && break; usleep 500000; done' \
            >/dev/null 2>&1
    fi

    if "$ADB" shell dumpsys window windows 2>/dev/null | \
            grep -A3 "RustFunAppPanel}:" | grep -q "mDisplayId=1 " && \
       "$ADB" shell dumpsys window windows 2>/dev/null | \
            grep -A3 "CarNavigationBarBottom}:" | grep -q "mDisplayId=0 "; then
        ok "Центральный и пассажирский доки на своих экранах."
    else
        err "Не удалось восстановить оба дока, смотри dumpsys window."
        return 1
    fi
}

start_emulator() {
    local pids current_headless=0 window_args=() sysdir emu_pid fatal
    local log=/tmp/lixiang-emulator.log
    ensure_display_config || return 1
    ensure_gltransport || return 1
    ensure_window_scale || return 1
    sysdir=$(system_image_dir_from_avd) || { err "Не задан путь к системному образу в config.ini."; return 1; }
    [ -f "$sysdir/system.img" ] || { err "Не найден system.img: $sysdir"; return 1; }
    ensure_encryptionkey || return 1
    # Ищем именно наш AVD: рядом может работать другой эмулятор, его не трогаем.
    pids="$(emulator_pids)"
    if [ -n "$pids" ]; then
        emulator_is_headless && current_headless=1
        if [ "$HEADLESS" = "1" ] && [ "$current_headless" -ne 1 ]; then
            echo "Найден экземпляр с окном; заменяю его на фоновый..."
            stop_emulator || return 1
        elif [ "$HEADLESS" != "1" ] && [ "$current_headless" -eq 1 ]; then
            echo "Найден фоновый экземпляр без окна; заменяю его на видимый..."
            stop_emulator || return 1
        else
            # adb emu kill асинхронный: даём уже завершающемуся QEMU исчезнуть,
            # чтобы не принять его за исправно работающий экземпляр.
            sleep 2
            if [ -n "$(emulator_pids)" ]; then
                # A direct headless launch without -gpu host can select SwiftShader
                # even when config.ini says host. Inspect the effective renderer.
                if "$ADB" shell dumpsys SurfaceFlinger 2>/dev/null | \
                        grep '^GLES:' | grep -qi 'SwiftShader'; then
                    err "Эмулятор использует CPU для графики (SwiftShader)."
                    echo "Вернуть GPU Mac: LIXIANG_HEADLESS=$HEADLESS ./tools/screen.sh restart"
                    return 1
                fi
                ok "Эмулятор уже работает."
                return 0
            fi
        fi
    fi
    if [ "$HEADLESS" = "1" ]; then
        window_args=(-no-window)
        ok "Запускаю эмулятор в фоне, это пара минут..."
    else
        ok "Запускаю эмулятор, это пара минут..."
    fi
    # Чистим временную папку эмулятора (иначе следующий запуск виснет в окне отчёта о сбое),
    # но только если других эмуляторов нет: у работающего там лежат его файлы.
    if ! pgrep -f qemu-system-aarch64 >/dev/null 2>&1; then
        rm -rf "/private/tmp/android-$USER"
    fi
    ANDROID_EMU_ENABLE_CRASH_REPORTING=0 nohup "$EMU" -avd "$AVD" \
        -sysdir "$sysdir" \
        -no-snapshot -no-boot-anim -no-metrics -allow-host-audio -gpu host -memory 6144 -cores "$EMU_CORES" \
        ${window_args[@]+"${window_args[@]}"} \
        </dev/null >"$log" 2>&1 &
    emu_pid=$!
    for _ in $(seq 1 135); do
        if ! kill -0 "$emu_pid" 2>/dev/null; then
            fatal=$(grep -m1 -E 'PANIC:|^(ERROR|FATAL)[[:space:]]*\|' "$log" || true)
            err "${fatal:-Android Emulator завершился до загрузки. Лог: $log}"
            return 1
        fi
        # sys.boot_completed иногда остаётся равен 1 от предыдущего запуска.
        # Ждём реальные системные службы вместо безусловной паузы ещё на 30 секунд.
        android_framework_ready && { ok "Загрузился."; return 0; }
        sleep 2
    done
    err "Не дождался загрузки, смотри $log"
    return 1
}

if [ "${1:-}" = "stop" ] || [ "${1:-}" = "стоп" ]; then
    stop_emulator
    exit $?
fi

if [ "${1:-}" = "restart" ] || [ "${1:-}" = "перезапуск" ]; then
    stop_emulator || exit 1
fi

if [ "${1:-}" = "start" ] || [ "${1:-}" = "пуск" ] || \
   [ "${1:-}" = "restart" ] || [ "${1:-}" = "перезапуск" ]; then
    start_emulator || exit 1
    raise_displays || true
    fill_data
    restart_ui || true
    show_list
    exit 0
fi

# Проверку живости делаем ПОСЛЕ обработки «пуск»: иначе команда запуска упиралась бы
# в собственную проверку «эмулятор не запущен».
check_emulator

case "${1:-}" in
    "")        raise_displays || true; restart_ui || true; show_list ;;
    all|все)   raise_displays || true; restart_ui || true; open_display 1; open_display 2; open_display 3
               ok "Все три открыты. Окна двигаются и растягиваются мышкой." ;;
    cockpit|кокпит)
               raise_displays || true; restart_ui || true; open_cockpit 0 ;;
    cockpit-hud|кокпит-hud)
               raise_displays || true; restart_ui || true; open_cockpit 1 ;;
    cockpit-stop|кокпит-стоп)
               stop_cockpit; ok "Кокпит закрыт, Android продолжает работать." ;;
    data|данные) fill_data ;;
    1)         open_display 1 ;;
    2|3)       raise_displays || exit 1; restart_ui || true; open_display "$1" ;;
    ui)        restart_ui ;;
    # Перезапуск system_server внутри гостя удаляет виртуальные дисплеи 1 и 2; эмулятор при этом
    # продолжает отдавать их последний кадр, и окна выглядят зависшими. Команда идемпотентна:
    # при трёх дисплеях и доках на местах ничего не делает и завершается за доли секунды.
    displays|дисплеи)
               raise_displays || exit 1; restart_ui || true ;;
    *)         err "Не понял «$1»."; show_list; exit 1 ;;
esac
