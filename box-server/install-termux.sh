#!/data/data/com.termux/files/usr/bin/bash
# Установка пульта на Android-приставку. Запускать в Termux:
#   bash install-termux.sh
set -e

FREE_MB=$(df -Pm "$PREFIX" | awk 'NR==2{print $4}')
if [ -n "$FREE_MB" ] && [ "$FREE_MB" -lt 150 ]; then
  echo "!! Мало места: свободно ${FREE_MB} МБ, нужно хотя бы 150 МБ."
  echo "!! Освободите место (удалите ненужные приложения) или выполните:"
  echo "!!   pkg uninstall clang llvm libllvm lld; apt autoremove; apt clean"
  exit 1
fi

echo "== Обновляю Termux и устанавливаю пакеты (python, adb, git) =="
# Именно upgrade, а не update: иначе новые программы (adb) не запускаются
# со старыми системными библиотеками (ошибка CANNOT LINK EXECUTABLE).
# --no-install-recommends: не тянуть компилятор clang (~300 МБ), он не нужен.
yes | pkg upgrade -y
pkg install -y --no-install-recommends python android-tools git

if ! adb version >/dev/null 2>&1; then
  echo
  echo "!! adb не запускается:"
  adb version 2>&1 | head -3
  echo "!! Выполните:  pkg upgrade  — и запустите этот скрипт ещё раз."
  exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"

echo "== Настраиваю автозапуск =="
sh "$HERE/setup-autostart.sh"

echo "== Подключаюсь к ADB самой приставки =="
adb start-server >/dev/null 2>&1 || true
# Порт ADB по сети на разных прошивках разный (5555, 3222, ...)
PORT=$(getprop service.adb.tcp.port)
[ -z "$PORT" ] || [ "$PORT" = "0" ] && PORT=$(getprop persist.adb.tcp.port)
[ -z "$PORT" ] || [ "$PORT" = "0" ] && PORT=5555
echo "Порт ADB: $PORT"
adb connect 127.0.0.1:$PORT || true
echo
echo "Если на экране телевизора появилось окно «Разрешить отладку по USB?» —"
echo "отметьте «Всегда разрешать с этого компьютера» и нажмите ОК пультом."
echo
echo "== Запускаю пульт =="
sh "$HERE/run.sh"
