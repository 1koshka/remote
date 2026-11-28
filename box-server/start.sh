#!/data/data/com.termux/files/usr/bin/sh
# Запуск пульта вручную (в Termux):  sh start.sh
cd "$(dirname "$0")"
termux-wake-lock 2>/dev/null || true
exec python remote_server.py "$@"
