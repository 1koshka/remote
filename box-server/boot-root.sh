#!/system/bin/sh
# Запускается системой от root при каждой загрузке приставки — через
# /system/bin/install-recovery.sh (его создаёт setup-root-autostart.sh).
# Здесь нельзя использовать Termux-окружение: задаём его сами.
T=/data/data/com.termux/files
LOG=$T/home/remote.log
while [ "$(getprop sys.boot_completed)" != "1" ]; do sleep 2; done
sleep 2
echo "$(date '+%d.%m %H:%M:%S') автозапуск от root при загрузке" >> "$LOG"
export PREFIX=$T/usr HOME=$T/home TMPDIR=$T/usr/tmp LANG=en_US.UTF-8 PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1
export PATH=$T/usr/bin:/system/bin:/system/xbin
cd "$T/home/remote/box-server" || exit 1
# exec: сервер остаётся основным процессом системной службы и живёт, пока работает приставка
exec "$T/usr/bin/python" remote_server.py >> "$LOG" 2>&1
