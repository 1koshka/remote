#!/data/data/com.termux/files/usr/bin/sh
# Диагностика автозапуска. Запускать вскоре после включения приставки:
#   sh remote/box-server/diag-boot.sh
OUT="$HOME/diag.txt"
P=$(getprop service.adb.tcp.port)
[ -z "$P" ] || [ "$P" = 0 ] && P=$(getprop persist.adb.tcp.port)
[ -z "$P" ] || [ "$P" = 0 ] && P=5555
T=127.0.0.1:$P
adb connect "$T" >/dev/null 2>&1
A="timeout 15 adb -s $T shell"
{
echo "== 1. Приставка работает (минут):"
awk '{printf "%d\n", $1/60}' /proc/uptime
echo "== 2. Отметка Termux:Boot в логе:"
grep -a Boot "$HOME/remote.log" | tail -n 2
echo "== 3. Состояние Termux:Boot:"
$A dumpsys package com.termux.boot | grep -o -E "stopped=[a-z]+|enabled=[0-9]+|versionName=[^ ]+" | sort -u | tr '\n' ' '
echo
echo "== 4. Журнал загрузки (termux / boot):"
$A logcat -d -b main -b system 2>/dev/null | grep -i -E "com\.termux|BOOT_COMPLETED" | cut -c1-170 | tail -n 8
echo "== 5. Быстрая загрузка (instaboot):"
getprop | grep -i -E "instaboot|quickboot" | head -n 3
echo "== 6. Root через ADB:"
$A "su -c id" 2>&1 | head -n 1
$A "su 0 id" 2>&1 | head -n 1
} 2>&1 | tee "$OUT"
echo "(сохранено в $OUT)"
