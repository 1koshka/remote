#!/data/data/com.termux/files/usr/bin/sh
# Запуск сервера пульта, если он ещё не запущен.
#   sh run.sh            — запустить в фоне (терминал можно закрыть)
#   sh run.sh -q         — то же, но молча (для автозапуска при открытии Termux)
#   sh run.sh --fg       — запустить на переднем плане (для Termux:Boot)
# Остальные параметры передаются серверу, например: sh run.sh --port 9000
DIR="$(cd "$(dirname "$0")" && pwd)"
LOG="$HOME/remote.log"
QUIET=0; FG=0
while [ $# -gt 0 ]; do
  case "$1" in
    -q) QUIET=1; shift ;;
    --fg) FG=1; shift ;;
    *) break ;;
  esac
done

# Пульт уже работает? (проверяем и процесс, и порт: процесс, запущенный системой
# от root, Termux не видит)
PORT=${REMOTE_PORT:-8080}
if pgrep -f remote_server.py >/dev/null 2>&1 || \
   curl -s -m 2 -o /dev/null "http://127.0.0.1:$PORT/api/info" 2>/dev/null; then
  [ $QUIET = 1 ] || echo "Пульт уже работает. Остановить: pkill -f remote_server.py"
  exit 0
fi

termux-wake-lock >/dev/null 2>&1   # не даём Android усыпить Termux
# Не даём логу расти бесконечно
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 1000000 ]; then mv "$LOG" "$LOG.old"; fi

if [ $FG = 1 ]; then
  exec python "$DIR/remote_server.py" "$@" >> "$LOG" 2>&1
fi
nohup python "$DIR/remote_server.py" "$@" >> "$LOG" 2>&1 &
if [ $QUIET = 0 ]; then
  sleep 4
  tail -n 4 "$LOG"
  echo "Пульт работает в фоне. Лог: $LOG"
fi
