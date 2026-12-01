#!/data/data/com.termux/files/usr/bin/sh
# Автозапуск пульта при загрузке через root — для прошивок, где не работает Termux:Boot.
#   sh remote/box-server/setup-root-autostart.sh           — включить
#   sh remote/box-server/setup-root-autostart.sh --remove  — выключить и вернуть как было
# Прошивка при загрузке запускает от root /system/bin/install-recovery.sh, если он есть
# (служба flash_recovery). У вас его нет — создаём файл из двух строк, который
# вызывает box-server/boot-root.sh. Ничего существующего не перезаписывается.
P=$(getprop service.adb.tcp.port)
[ -z "$P" ] || [ "$P" = 0 ] && P=$(getprop persist.adb.tcp.port)
[ -z "$P" ] || [ "$P" = 0 ] && P=5555
T=127.0.0.1:$P
adb connect "$T" >/dev/null 2>&1
ACTION=install
[ "$1" = "--remove" ] && ACTION=remove
chmod 755 "$(cd "$(dirname "$0")" && pwd)/boot-root.sh"

timeout 60 adb -s "$T" shell "su 0 sh -s $ACTION" <<'ROOT'
F=/system/bin/install-recovery.sh
MARK="# remote-autostart"
say() { echo ">> $*"; }
remount() { mount -o "$1,remount" / 2>/dev/null || mount -o "$1,remount" /dev/root / 2>/dev/null || mount -o "$1,remount" /system 2>/dev/null; }

if [ "$1" = remove ]; then
  if [ -e $F ] && grep -q "$MARK" $F; then
    remount rw && rm -f $F && sync; remount ro
    [ -e $F ] && say "Не удалось удалить $F" || say "Автозапуск от root выключен."
  else
    say "Нечего удалять: автозапуск от root не был установлен."
  fi
  exit 0
fi

[ "$(id -u)" = 0 ] || { say "Нет root через ADB — остановлено."; exit 1; }
SEL=$(getenforce 2>/dev/null)
say "SELinux: ${SEL:-нет}"
if [ "$SEL" = Enforcing ]; then
  say "SELinux в строгом режиме — такой автозапуск не сработает. Ничего не изменено."
  exit 1
fi
if [ -e $F ] && ! grep -q "$MARK" $F; then
  say "$F уже существует и принадлежит прошивке — не трогаю. Ничего не изменено."
  exit 1
fi
remount rw || { say "Не удалось открыть системный раздел на запись. Ничего не изменено."; exit 1; }
cat > $F <<'SH'
#!/system/bin/sh
# remote-autostart: пульт для телевизора (remote/box-server/boot-root.sh). Удалите файл, чтобы отключить.
B=/data/data/com.termux/files/home/remote/box-server/boot-root.sh
[ -f $B ] && exec /system/bin/sh $B
SH
chmod 0755 $F
chcon u:object_r:install_recovery_exec:s0 $F 2>/dev/null
sync
remount ro
if [ -x $F ] && grep -q "$MARK" $F; then
  say "Готово: автозапуск от root установлен ($F)."
else
  say "Не получилось записать $F."
  exit 1
fi
ROOT
