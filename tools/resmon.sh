#!/bin/bash
# Монитор ресурсов: мак и эмулятор Lixiang в одном окне.
# Запуск:  ./resmon.sh          обновление раз в 2 секунды
#          ./resmon.sh 5        обновление раз в 5 секунд
#          ./resmon.sh 2 log    писать в ~/Desktop/resmon.log вместо экрана
# Выход: Ctrl+C

INTERVAL="${1:-2}"
MODE="${2:-screen}"
ADB="$HOME/Library/Android/sdk/platform-tools/adb"
LOGFILE="$HOME/Desktop/resmon.log"
NCPU=$(sysctl -n hw.ncpu)
MEMGB=$(echo "$(sysctl -n hw.memsize) / 1073741824" | bc)

bar() { # bar <процент> <ширина>
  local p=${1%.*}; local w=${2:-24}
  [ "$p" -gt 100 ] 2>/dev/null && p=100
  [ -z "$p" ] && p=0
  local f=$(( p * w / 100 ))
  printf "["
  for ((i=0;i<w;i++)); do [ $i -lt $f ] && printf "#" || printf "."; done
  printf "] %3d%%" "$p"
}

snapshot() {
  local now; now=$(date "+%H:%M:%S")
  echo "════════════════════════════════════════════════════════════════════"
  echo "  РЕСУРСЫ  $now      мак: ${NCPU} ядер, ${MEMGB} ГБ"
  echo "════════════════════════════════════════════════════════════════════"

  # процессор
  local cpu idle load
  cpu=$(top -l 1 -n 0 2>/dev/null | grep "^CPU usage")
  idle=$(echo "$cpu" | sed -n 's/.*, \([0-9.]*\)% idle.*/\1/p')
  load=$(sysctl -n vm.loadavg | tr -d '{}' | awk '{print $1}')
  local busy; busy=$(echo "100 - ${idle:-100}" | bc 2>/dev/null | cut -d. -f1)
  printf "  Процессор  %s   очередь %s\n" "$(bar "${busy:-0}" 28)" "$load"

  # память
  local free_gb pressure
  free_gb=$(vm_stat | awk '/Pages free/{printf "%.1f", $3*16384/1073741824}')
  pressure=$(memory_pressure 2>/dev/null | sed -n 's/.*percentage: \([0-9]*\).*/\1/p')
  local used_pct=$(( 100 - ${pressure:-50} ))
  printf "  Память     %s   свободно %s ГБ\n" "$(bar "$used_pct" 28)" "$free_gb"

  # своп
  local sw
  sw=$(sysctl -n vm.swapusage)
  local sw_used sw_total
  sw_used=$(echo "$sw" | sed -n 's/.*used = \([0-9.]*\)M.*/\1/p')
  sw_total=$(echo "$sw" | sed -n 's/total = \([0-9.]*\)M.*/\1/p')
  local sw_pct=0
  [ -n "$sw_total" ] && [ "${sw_total%.*}" -gt 0 ] && sw_pct=$(echo "$sw_used * 100 / $sw_total" | bc)
  printf "  Своп       %s   %s из %s МБ\n" "$(bar "$sw_pct" 28)" "${sw_used%.*}" "${sw_total%.*}"

  # диск
  local disk_pct disk_free
  disk_pct=$(df -H /System/Volumes/Data | awk 'NR==2{gsub("%","",$5); print $5}')
  disk_free=$(df -h /System/Volumes/Data | awk 'NR==2{print $4}')
  printf "  Диск       %s   свободно %s\n" "$(bar "$disk_pct" 28)" "$disk_free"

  echo
  echo "  ── кто ест процессор ────────────────────────────────────────────"
  ps aux | sort -k3 -rn | head -6 | awk '{n=$11; sub(/.*\//,"",n); if(length(n)>26) n=substr(n,1,26); printf "    %6.1f%%  %6.2f ГБ  %s\n", $3, $6/1048576, n}'

  echo
  echo "  ── эмулятор ─────────────────────────────────────────────────────"
  local qpid
  qpid=$(pgrep -f qemu-system-aarch64 | head -1)
  if [ -z "$qpid" ]; then
    echo "    не запущен"
  else
    ps -p "$qpid" -o %cpu=,rss=,etime= | awk '{printf "    процессор %s%%   память %.2f ГБ   работает %s\n", $1, $2/1048576, $3}'
    local dev
    dev=$("$ADB" devices 2>/dev/null | awk 'NR==2{print $2}')
    if [ "$dev" = "device" ]; then
      local boot lines
      boot=$(timeout 5 "$ADB" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')
      echo "    adb: на связи, загрузка завершена: ${boot:-нет}"
      lines=$(timeout 4 "$ADB" logcat -c 2>/dev/null; timeout 3 "$ADB" logcat 2>/dev/null | wc -l)
      printf "    поток лога гостя: %s строк за 3 с\n" "$(echo "$lines" | tr -d ' ')"
    else
      echo "    adb: не отвечает (гость завис или ещё грузится)"
    fi
  fi
  echo
}

if [ "$MODE" = "log" ]; then
  echo "пишу в $LOGFILE, Ctrl+C чтобы остановить"
  while true; do snapshot >> "$LOGFILE"; sleep "$INTERVAL"; done
else
  trap 'printf "\033[?25h\n"; exit 0' INT TERM
  printf "\033[?25l"
  while true; do
    out=$(snapshot)
    clear
    echo "$out"
    echo "  обновление раз в ${INTERVAL} с, Ctrl+C чтобы выйти"
    sleep "$INTERVAL"
  done
fi
