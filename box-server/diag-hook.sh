#!/data/data/com.termux/files/usr/bin/sh
# Только чтение: что за скрипты запускаются при загрузке.
#   sh remote/box-server/diag-hook.sh        (полный вывод — в ~/diag-hook.txt)
OUT="$HOME/diag-hook.txt"
P=$(getprop service.adb.tcp.port)
[ -z "$P" ] || [ "$P" = 0 ] && P=$(getprop persist.adb.tcp.port)
[ -z "$P" ] || [ "$P" = 0 ] && P=5555
T=127.0.0.1:$P
adb connect "$T" >/dev/null 2>&1
timeout 40 adb -s "$T" shell "su 0 sh" > "$OUT" 2>&1 <<'ROOT'
for s in /data/user_de/0/com.android.sh /system/bin/install-recovery.sh; do
  echo "######## $s"
  ls -l "$s" 2>&1
  echo "--- кто запускает:"
  for rc in /init*.rc /system/etc/init/*.rc /vendor/etc/init/*.rc; do
    grep -n -B2 -A4 "$s" "$rc" 2>/dev/null | sed "s|^|$rc: |"
  done
  echo "--- содержимое:"
  head -c 1500 "$s" 2>&1
  echo
done
echo "######## подозрительные файлы"
for f in /system/xbin/vo1d /system/xbin/wd /system/bin/debuggerd_real /system/xbin/daemonsu \
         /system/bin/daemonsu /data/system/shared_prefs.xml /data/local/tmp/.sh; do
  [ -e "$f" ] && ls -l "$f"
done
ls -la /data/user_de/0/ 2>/dev/null | grep -v -E " (com|android|org|tv|ru|me|net)\.[A-Za-z0-9_.]+$" | head -n 15
echo "######## точка монтирования system"
mount | grep -E " / | /system " | cut -c1-100
ROOT
echo "Готово. Короткая сводка:"
grep -c "" "$OUT" | sed 's/^/строк в отчёте: /'
grep -A3 "кто запускает" "$OUT" | grep -E "service|exec|start|on " | cut -c1-140 | head -n 8
echo "Полный отчёт: $OUT"
