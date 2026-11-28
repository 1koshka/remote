#!/data/data/com.termux/files/usr/bin/bash
# Установка пульта на Android-приставку. Запускать в Termux:
#   bash install-termux.sh
set -e

echo "== Обновляю Termux и устанавливаю пакеты (python, adb, git) =="
# Именно upgrade, а не update: иначе новые программы (adb) не запускаются
# со старыми системными библиотеками (ошибка CANNOT LINK EXECUTABLE).
yes | pkg upgrade -y
pkg install -y python android-tools git

if ! adb version >/dev/null 2>&1; then
  echo
  echo "!! adb не запускается:"
  adb version 2>&1 | head -3
  echo "!! Выполните:  pkg upgrade  — и запустите этот скрипт ещё раз."
  exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"

echo "== Настраиваю автозапуск (нужно приложение Termux:Boot) =="
mkdir -p ~/.termux/boot
cat > ~/.termux/boot/start-remote.sh <<BOOT
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
sleep 15
cd "$HERE"
exec python remote_server.py >> "$HOME/remote.log" 2>&1
BOOT
chmod +x ~/.termux/boot/start-remote.sh

echo "== Подключаюсь к ADB самой приставки =="
adb start-server >/dev/null 2>&1 || true
adb connect 127.0.0.1:5555 || true
echo
echo "Если на экране телевизора появилось окно «Разрешить отладку по USB?» —"
echo "отметьте «Всегда разрешать с этого компьютера» и нажмите ОК пультом."
echo
echo "Готово. Запуск вручную:   python $HERE/remote_server.py"
echo "Автозапуск после перезагрузки сработает, если установлен Termux:Boot"
echo "и он был хотя бы раз открыт."
