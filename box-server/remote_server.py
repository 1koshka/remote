#!/usr/bin/env python3
"""
Сервер пульта для Android-приставки (X96mini и подобных).

Запускается на самой приставке в Termux. Отдаёт веб-пульт для iPhone
и принимает команды по HTTP, а нажатия кнопок передаёт в Android через ADB
(подключение к самой себе: adb connect 127.0.0.1:5555) или через root (su).

Только стандартная библиотека Python 3 — никаких pip install.

    python remote_server.py                 # порт 8080, всё по умолчанию
    python remote_server.py --port 8080
    python remote_server.py --mode su       # если на приставке есть root
    python remote_server.py --no-monkey     # без быстрого режима monkey

API (все команды можно дёргать простым GET — удобно для «Быстрых команд» iOS):
    GET  /api/info
    GET  /api/box/key?key=HOME[&long=1]
    GET  /api/box/key/HOME
    POST /api/box/text            тело: текст (text/plain) или {"text": "..."}
    GET  /api/box/text?text=hello
    GET  /api/box/apps
    GET  /api/box/launch?package=com.google.android.youtube.tv
"""

import argparse
import base64
import json
import mimetypes
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

VERSION = "1.0"

# Коды клавиш Android (KeyEvent.KEYCODE_*)
KEYCODES = {
    "HOME": 3, "BACK": 4, "CALL": 5,
    "0": 7, "1": 8, "2": 9, "3": 10, "4": 11, "5": 12, "6": 13, "7": 14, "8": 15, "9": 16,
    "DPAD_UP": 19, "DPAD_DOWN": 20, "DPAD_LEFT": 21, "DPAD_RIGHT": 22, "DPAD_CENTER": 23,
    "UP": 19, "DOWN": 20, "LEFT": 21, "RIGHT": 22, "OK": 23, "CENTER": 23,
    "VOLUME_UP": 24, "VOLUME_DOWN": 25, "POWER": 26,
    "TAB": 61, "SPACE": 62, "ENTER": 66, "DEL": 67, "BACKSPACE": 67,
    "MENU": 82, "SEARCH": 84,
    "MEDIA_PLAY_PAUSE": 85, "PLAY_PAUSE": 85, "MEDIA_STOP": 86, "MEDIA_NEXT": 87,
    "MEDIA_PREVIOUS": 88, "MEDIA_REWIND": 89, "MEDIA_FAST_FORWARD": 90,
    "PAGE_UP": 92, "PAGE_DOWN": 93, "ESCAPE": 111, "FORWARD_DEL": 112,
    "MOVE_HOME": 122, "MOVE_END": 123,
    "MEDIA_PLAY": 126, "MEDIA_PAUSE": 127,
    "VOLUME_MUTE": 164, "MUTE": 164, "INFO": 165,
    "CHANNEL_UP": 166, "CHANNEL_DOWN": 167,
    "SETTINGS": 176, "APP_SWITCH": 187, "RECENTS": 187,
    "SLEEP": 223, "WAKEUP": 224,
}

# Приложения, которые полезно показывать, даже если они системные
EXTRA_PACKAGES = [
    "com.android.settings",
    "com.android.vending",
    "com.google.android.youtube.tv",
    "com.google.android.youtube",
    "com.android.chrome",
    "com.android.browser",
    "com.droidlogic.mediacenter",
    "com.droidlogic.FileBrower",
    "com.android.gallery3d",
    "com.android.music",
]

PACKAGE_RE = re.compile(r"^[A-Za-z0-9_.]+$")


_log_lock = threading.Lock()


def log(*args):
    with _log_lock:
        print(time.strftime("%H:%M:%S"), *args, flush=True)


class Device:
    """Выполнение команд на Android: через adb к самой себе или через su."""

    def __init__(self, mode, adb_target, use_monkey, monkey_port):
        self.requested_mode = mode
        self.mode = None            # "adb" | "su" | None
        self.auto_target = adb_target in ("", "auto")
        self.adb_target = "127.0.0.1:5555" if self.auto_target else adb_target
        self.use_monkey = use_monkey
        self.monkey_port = monkey_port
        self.monkey_proc = None
        self.monkey_sock = None
        self.monkey_file = None
        self.monkey_lock = threading.Lock()
        self.setup_lock = threading.Lock()
        self.last_error = ""
        self._apps_cache = None
        self._has_adb_keyboard = None
        self._last_probe = 0.0
        self._monkey_failed_at = 0.0

    # ---------- подключение ----------

    def ensure(self):
        """Проверить/установить способ выполнения команд. Возвращает True, если готово."""
        with self.setup_lock:
            if self.mode and time.time() - self._last_probe < 20:
                return True
            if self.mode and self._probe(self.mode):
                self._last_probe = time.time()
                return True
            self.mode = None
            if self.requested_mode != "auto":
                modes = [self.requested_mode]
            elif hasattr(os, "geteuid") and os.geteuid() == 0:
                modes = ["root"]          # запущены от root автозапуском — ADB не нужен
            else:
                modes = ["su", "adb"]
            for m in modes:
                if m == "adb":
                    self._adb_connect()
                if self._probe(m):
                    self.mode = m
                    self._last_probe = time.time()
                    self.last_error = ""
                    log("Режим управления:", m)
                    return True
            if not self.last_error:
                self.last_error = "Нет доступа к Android: включите отладку по сети (ADB) или root"
            return False

    def _adb_ports(self):
        """Порты ADB по сети: прошивки бывают с нестандартным портом (например, 3222)."""
        ports = []
        for prop in ("service.adb.tcp.port", "persist.adb.tcp.port"):
            try:
                val = subprocess.run(["getprop", prop], capture_output=True, text=True,
                                     timeout=5).stdout.strip()
            except Exception:  # noqa: BLE001
                val = ""
            if val.isdigit() and int(val) > 0 and val not in ports:
                ports.append(val)
        if "5555" not in ports:
            ports.append("5555")
        return ports

    def _adb_connect(self):
        if not shutil.which("adb"):
            self.last_error = "adb не найден. В Termux: pkg install android-tools"
            return
        if self.auto_target:
            targets = ["127.0.0.1:" + p for p in self._adb_ports()]
        else:
            targets = [self.adb_target]
        for target in targets:
            try:
                out = subprocess.run(["adb", "connect", target],
                                     capture_output=True, text=True, timeout=10)
            except Exception as e:  # noqa: BLE001
                self.last_error = "adb connect: %s" % e
                continue
            text = (out.stdout + out.stderr).strip()
            if "unauthorized" in text or "authenticate" in text:
                self.adb_target = target
                self.last_error = "Подтвердите «Разрешить отладку» на экране телевизора"
                return
            if "connected to" in text and "failed" not in text and "unable" not in text:
                if self.adb_target != target:
                    log("ADB подключён:", target)
                self.adb_target = target
                return
            self.last_error = ("adb: " + text +
                               " — включите «Отладка по USB/по сети» в настройках приставки")

    def _probe(self, mode):
        try:
            out = subprocess.run(self._wrap(mode, "echo ok"), capture_output=True,
                                 text=True, timeout=8)
            if out.stdout.strip().endswith("ok"):
                return True
            err = (out.stdout + out.stderr).strip()
            if mode == "adb" and "unauthorized" in err:
                self.last_error = "Подтвердите «Разрешить отладку» на экране телевизора"
            return False
        except Exception:  # noqa: BLE001
            return False

    def _wrap(self, mode, cmd):
        if mode == "root":
            # системные am/input/pm важнее одноимённых программ Termux
            return ["/system/bin/sh", "-c", "PATH=/system/bin:/system/xbin:$PATH; " + cmd]
        if mode == "su":
            return ["su", "-c", cmd]
        return ["adb", "-s", self.adb_target, "shell", cmd]

    def shell(self, cmd, timeout=15):
        if not self.ensure():
            raise RuntimeError(self.last_error)
        out = subprocess.run(self._wrap(self.mode, cmd), capture_output=True,
                             text=True, timeout=timeout)
        if self.mode == "adb" and out.returncode != 0 and "error:" in out.stderr:
            self._last_probe = 0   # adb отвалился — при следующей команде переподключимся
            raise RuntimeError(out.stderr.strip())
        return out.stdout

    def shell_bg(self, cmd):
        """Запустить долгоживущую команду в фоне (для monkey)."""
        return subprocess.Popen(self._wrap(self.mode, cmd), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ---------- быстрые нажатия через monkey ----------
    # `monkey --port N` держит открытый TCP-порт и вводит нажатия мгновенно,
    # в отличие от `input keyevent`, который на слабых приставках тратит ~0.5 с
    # на запуск Java-процесса при каждом нажатии.

    def _monkey_connect(self):
        s = socket.create_connection(("127.0.0.1", self.monkey_port), timeout=2)
        s.settimeout(3)
        self.monkey_sock = s
        self.monkey_file = s.makefile("rwb", buffering=0)

    def _monkey_close(self):
        for obj in (self.monkey_file, self.monkey_sock):
            try:
                if obj:
                    obj.close()
            except Exception:  # noqa: BLE001
                pass
        self.monkey_file = self.monkey_sock = None

    def _monkey_start(self):
        try:
            self._monkey_connect()   # уже запущен (например, с прошлого раза)
            return True
        except OSError:
            pass
        if time.time() - self._monkey_failed_at < 60 or not self.ensure():
            return False
        log("Запускаю monkey на порту", self.monkey_port)
        self.monkey_proc = self.shell_bg("monkey --port %d" % self.monkey_port)
        for _ in range(30):
            time.sleep(0.3)
            if self.monkey_proc.poll() is not None:
                break
            try:
                self._monkey_connect()
                return True
            except OSError:
                continue
        log("monkey не запустился, пока использую input keyevent")
        self._monkey_failed_at = time.time()
        return False

    def _monkey_cmd(self, line):
        with self.monkey_lock:
            for attempt in range(2):
                if self.monkey_file is None and not self._monkey_start():
                    return False
                try:
                    self.monkey_file.write((line + "\n").encode())
                    resp = self.monkey_file.readline().decode(errors="replace").strip()
                    if resp.startswith("OK"):
                        return True
                    log("monkey ответил:", resp or "(пусто)")
                except OSError as e:
                    log("monkey соединение потеряно:", e)
                self._monkey_close()
            return False

    def stop_monkey(self):
        if self.monkey_file is not None:
            try:
                self.monkey_file.write(b"quit\n")
            except OSError:
                pass
        self._monkey_close()
        if self.monkey_proc and self.monkey_proc.poll() is None:
            self.monkey_proc.terminate()

    # ---------- действия ----------

    def key(self, code, long_press=False):
        if self.use_monkey:
            if long_press:
                if self._monkey_cmd("key down %d" % code):
                    time.sleep(0.9)
                    if self._monkey_cmd("key up %d" % code):
                        return "monkey"
            elif self._monkey_cmd("press %d" % code):
                return "monkey"
        flag = "--longpress " if long_press else ""
        self.shell("input keyevent %s%d" % (flag, code))
        return "input"

    def has_adb_keyboard(self):
        if self._has_adb_keyboard is None:
            try:
                out = self.shell("pm list packages com.android.adbkeyboard")
                self._has_adb_keyboard = "com.android.adbkeyboard" in out
            except Exception:  # noqa: BLE001
                return False
        return self._has_adb_keyboard

    def text(self, text):
        if not text:
            return "empty"
        if not text.isascii():
            if self.has_adb_keyboard():
                b64 = base64.b64encode(text.encode("utf-8")).decode()
                self.shell("am broadcast -a ADB_INPUT_B64 --es msg %s" % b64)
                return "adbkeyboard"
            raise ValueError("Кириллица и эмодзи вводятся только с установленной "
                             "ADBKeyBoard (см. README). Латиница работает и без неё.")
        # `input text` не понимает пробелы — их кодируют как %s
        safe = text.replace("%", "\\%").replace(" ", "%s")
        self.shell("input text %s" % shlex.quote(safe))
        return "input"

    def apps(self, refresh=False):
        if self._apps_cache is not None and not refresh:
            return self._apps_cache
        third = self.shell("pm list packages -3")
        allp = self.shell("pm list packages")
        launchable = None
        try:
            # Пакеты, у которых есть иконка в лаунчере (Android 7+)
            out = self.shell("cmd package query-activities --brief "
                             "-a android.intent.action.MAIN "
                             "-c android.intent.category.LEANBACK_LAUNCHER; "
                             "cmd package query-activities --brief "
                             "-a android.intent.action.MAIN "
                             "-c android.intent.category.LAUNCHER", timeout=25)
            launchable = set(re.findall(r"^\s*([A-Za-z0-9_.]+)/", out, re.M))
        except Exception:  # noqa: BLE001
            pass

        def parse(out):
            return {line.split(":", 1)[1].strip() for line in out.splitlines()
                    if line.startswith("package:")}

        third_set, all_set = parse(third), parse(allp)
        result = set(third_set) | {p for p in EXTRA_PACKAGES if p in all_set}
        if launchable:
            result = {p for p in result if p in launchable} | \
                     {p for p in EXTRA_PACKAGES if p in all_set and p in launchable}
        self._apps_cache = sorted(result)
        return self._apps_cache

    def launch(self, package):
        if not PACKAGE_RE.match(package):
            raise ValueError("Некорректное имя пакета")
        # Находим стартовый экран: сначала TV-лаунчер (Leanback), потом обычный
        for cat in ("android.intent.category.LEANBACK_LAUNCHER",
                    "android.intent.category.LAUNCHER"):
            out = self.shell("cmd package resolve-activity --brief "
                             "-a android.intent.action.MAIN -c %s %s" % (cat, package))
            comp = next((ln.strip() for ln in out.splitlines()
                         if ln.strip().startswith(package + "/")), None)
            if comp:
                self.shell("am start -a android.intent.action.MAIN -c %s -n %s"
                           % (cat, shlex.quote(comp)))
                return "ok"
        # Запасной вариант для старых прошивок
        out = self.shell("monkey -p %s -c android.intent.category.LAUNCHER 1 2>&1" % package)
        if "No activities found" in out:
            raise RuntimeError("У приложения нет экрана запуска")
        return "ok"


class Handler(BaseHTTPRequestHandler):
    server_version = "BoxRemote/" + VERSION
    device = None       # type: Device
    web_root = None

    def log_message(self, fmt, *args):  # тише стандартного лога
        if "/api/info" not in self.path:
            log(self.address_string(), fmt % args)

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self._route(None)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(min(length, 64 * 1024)) if length else b""
        self._route(raw)

    def _params(self, raw):
        url = urlparse(self.path)
        params = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if raw:
            text = raw.decode("utf-8", errors="replace")
            try:
                data = json.loads(text)
                if isinstance(data, dict):
                    params.update({k: str(v) for k, v in data.items()})
                else:
                    params.setdefault("text", text)
            except ValueError:
                params.setdefault("text", text)
        return url.path, params

    def _route(self, raw):
        path, p = self._params(raw)
        dev = self.device
        try:
            if path == "/api/info":
                ready = dev.ensure()
                return self._send(200, {
                    "role": "box", "version": VERSION, "ready": ready,
                    "mode": dev.mode, "error": "" if ready else dev.last_error,
                    "monkey": dev.use_monkey,
                })
            if path.startswith("/api/box/key"):
                name = p.get("key") or unquote(path[len("/api/box/key/"):])
                code = resolve_key(name)
                via = dev.key(code, p.get("long") in ("1", "true", "yes"))
                return self._send(200, {"ok": True, "key": code, "via": via})
            if path == "/api/box/text":
                via = dev.text(p.get("text", ""))
                return self._send(200, {"ok": True, "via": via})
            if path == "/api/box/apps":
                return self._send(200, {"ok": True,
                                        "apps": dev.apps(p.get("refresh") == "1")})
            if path == "/api/box/launch":
                dev.launch(p.get("package", ""))
                return self._send(200, {"ok": True})
            if path.startswith("/api/"):
                return self._send(404, {"ok": False, "error": "Неизвестная команда"})
            return self._static(path)
        except (ValueError, KeyError) as e:
            return self._send(400, {"ok": False, "error": str(e)})
        except Exception as e:  # noqa: BLE001
            log("Ошибка:", repr(e))
            return self._send(500, {"ok": False, "error": str(e) or e.__class__.__name__})

    def _static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        full = os.path.realpath(os.path.join(self.web_root, path.lstrip("/")))
        if not full.startswith(os.path.realpath(self.web_root) + os.sep) or \
                not os.path.isfile(full):
            return self._send(404, "Not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            return self._send(200, f.read(), ctype)


def resolve_key(name):
    name = (name or "").strip().upper()
    if name.startswith("KEYCODE_"):
        name = name[8:]
    if name in KEYCODES:
        return KEYCODES[name]
    if name.isdigit() and 0 < int(name) < 400 and len(name) > 1:
        return int(name)  # числовой код (одиночные цифры — это клавиши 0-9)
    raise ValueError("Неизвестная клавиша: %s" % name)


def local_ips():
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ips) or ["<IP-приставки>"]


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Пульт для Android-приставки")
    ap.add_argument("--port", type=int, default=int(os.environ.get("REMOTE_PORT", 8080)))
    ap.add_argument("--mode", choices=["auto", "adb", "su", "root"], default="auto",
                    help="как выполнять команды на приставке (по умолчанию auto)")
    ap.add_argument("--adb-target", default="auto",
                    help="адрес ADB, например 127.0.0.1:5555 (по умолчанию ищется сам)")
    ap.add_argument("--no-monkey", action="store_true",
                    help="не использовать быстрый режим monkey, только input keyevent")
    ap.add_argument("--monkey-port", type=int, default=1080)
    ap.add_argument("--web", default=os.path.join(here, "..", "web"),
                    help="папка с веб-интерфейсом")
    args = ap.parse_args()

    dev = Device(args.mode, args.adb_target, not args.no_monkey, args.monkey_port)
    Handler.device = dev
    Handler.web_root = os.path.realpath(args.web)

    try:
        httpd = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    except OSError as e:
        if e.errno in (98, 48):  # EADDRINUSE
            log("Порт %d занят: сервер пульта уже запущен (например, автозапуском)." % args.port)
            log("Остановите старый:  pkill -f remote_server.py   — и запустите снова.")
            return 1
        raise

    def connect():
        if dev.ensure():
            if dev.use_monkey:
                dev._monkey_cmd("wake")
        else:
            log("Внимание:", dev.last_error)
            log("Сервер всё равно работает — переподключусь при первой команде.")
    threading.Thread(target=connect, daemon=True).start()

    httpd.daemon_threads = True
    for ip in local_ips():
        log("Пульт доступен: http://%s:%d" % (ip, args.port))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        dev.stop_monkey()
        httpd.server_close()


if __name__ == "__main__":
    sys.exit(main())
