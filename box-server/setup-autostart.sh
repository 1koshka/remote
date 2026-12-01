#!/data/data/com.termux/files/usr/bin/sh
# Настройка автозапуска пульта. Запуск:  sh remote/box-server/setup-autostart.sh
DIR="$(cd "$(dirname "$0")" && pwd)"

# 1) При каждом открытии Termux пульт запускается сам (если ещё не запущен).
#    Это работает на любой прошивке, даже если Termux:Boot не срабатывает.
mkdir -p "$PREFIX/etc/profile.d"
cat > "$PREFIX/etc/profile.d/remote-autostart.sh" <<HOOK
# Автозапуск пульта для телевизора (remote/box-server/setup-autostart.sh)
sh "$DIR/run.sh" -q
HOOK

# 2) Termux:Boot — запуск при включении приставки (если прошивка это позволяет).
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/start-remote.sh" <<BOOT
#!/data/data/com.termux/files/usr/bin/sh
echo "\$(date '+%d.%m %H:%M:%S') Termux:Boot: автозапуск сработал" >> "\$HOME/remote.log"
termux-wake-lock
sleep 3   # Wi‑Fi ждать не нужно: ADB идёт через 127.0.0.1, а сервер слушает все адреса
exec sh "$DIR/run.sh" --fg
BOOT
chmod +x "$HOME/.termux/boot/start-remote.sh"

echo "Автозапуск настроен:"
echo " • пульт стартует сам при каждом открытии Termux;"
echo " • и при включении приставки, если на прошивке работает Termux:Boot."
