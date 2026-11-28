#!/usr/bin/env python3
"""Сжимает web/index.html и встраивает в прошивку ИК-модуля (ir-blaster/web_ui.h).
Запускать после любых изменений web/index.html:  python3 tools/embed_ui.py"""
import gzip
import os

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = os.path.join(root, "web", "index.html")
dst = os.path.join(root, "ir-blaster", "web_ui.h")

with open(src, "rb") as f:
    data = gzip.compress(f.read(), compresslevel=9, mtime=0)

lines = []
for i in range(0, len(data), 20):
    lines.append("  " + ", ".join("0x%02x" % b for b in data[i:i + 20]) + ",")

with open(dst, "w", encoding="utf-8") as f:
    f.write("// Сгенерировано tools/embed_ui.py из web/index.html — не редактируйте вручную.\n")
    f.write("#pragma once\n#include <Arduino.h>\n\n")
    f.write("const size_t INDEX_HTML_GZ_LEN = %d;\n" % len(data))
    f.write("const uint8_t INDEX_HTML_GZ[] PROGMEM = {\n")
    f.write("\n".join(lines))
    f.write("\n};\n")
print("OK: %s (%d байт gzip)" % (os.path.relpath(dst, root), len(data)))
