#!/data/data/com.termux/files/usr/bin/sh
# Проверка вариантов автозапуска через root (только чтение, ничего не меняет,
# кроме пробного запуска Termux:Boot).   sh remote/box-server/diag-root.sh
OUT="$HOME/diag-root.txt"
P=$(getprop service.adb.tcp.port)
[ -z "$P" ] || [ "$P" = 0 ] && P=$(getprop persist.adb.tcp.port)
[ -z "$P" ] || [ "$P" = 0 ] && P=5555
T=127.0.0.1:$P
adb connect "$T" >/dev/null 2>&1
{
echo "== 1. Пробный запуск Termux:Boot от root:"
B=$(grep -ac "Termux:Boot" "$HOME/remote.log" 2>/dev/null)
timeout 20 adb -s "$T" shell "su 0 am broadcast -a android.intent.action.BOOT_COMPLETED -p com.termux.boot" 2>&1 | tail -n 1
sleep 8
A=$(grep -ac "Termux:Boot" "$HOME/remote.log" 2>/dev/null)
echo "отметок в логе было ${B:-0}, стало ${A:-0}"
timeout 30 adb -s "$T" shell "su 0 sh" <<'ROOT'
echo "== 2. Скрипты, которые система запускает при загрузке:"
cat /init*.rc /system/etc/init/*.rc /vendor/etc/init/*.rc 2>/dev/null \
  | grep -o -E "/(system|vendor|data)/[^ ]+\.sh" | sort -u | head -n 12
echo "== 3. init.d / install-recovery:"
for f in /system/etc/init.d /system/etc/install-recovery.sh /system/bin/install-recovery.sh; do
  [ -e "$f" ] && echo "есть: $f"
done
echo "== 4. Раздел /system:"
mount | grep -E " /system " | cut -c1-90
echo "== 5. Прошивка:"
getprop ro.product.model; getprop ro.build.version.release; getprop ro.hardware
ROOT
} 2>&1 | tee "$OUT"
echo "(сохранено в $OUT)"
