"""Сквозная проверка ядра: runtime-конфиг → mihomo → локальный HTTP/SOCKS5 прокси.

Запуск:
    python3 tests/e2e_core.py

Бинарь mihomo берётся из bin/mihomo (Linux) или из ASTRAL_MIHOMO_BIN.
На Windows-машине разработки можно указать Windows-сборку того же ядра:
    ASTRAL_MIHOMO_BIN=../.toolchain/mihomo-test/mihomo-windows-amd64-compatible.exe
Проверка не требует интернета: запросы идут на локальный HTTP-сервер.
"""

from __future__ import annotations

import http.server
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

HOME = tempfile.mkdtemp(prefix="astral-e2e-")
os.environ["ASTRAL_HOME"] = HOME

WINDOWS_MIHOMO = ROOT.parent / ".toolchain" / "mihomo-test" / "mihomo-windows-amd64-compatible.exe"
if not os.environ.get("ASTRAL_MIHOMO_BIN") and sys.platform.startswith("win") and WINDOWS_MIHOMO.exists():
    os.environ["ASTRAL_MIHOMO_BIN"] = str(WINDOWS_MIHOMO)

from astral_linux import util  # noqa: E402
from astral_linux.core import MihomoCore  # noqa: E402
from astral_linux.profiles import ProfileStore  # noqa: E402
from astral_linux.runtime_config import write_runtime_config  # noqa: E402
from astral_linux.settings import Settings  # noqa: E402

MIXED_PORT = 17890
CONTROLLER_PORT = 19090


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = b"astral-ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # noqa: D401
        pass


def start_local_http() -> tuple[http.server.HTTPServer, int]:
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def http_via_proxy(proxy_port: int, url: str) -> bytes:
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{proxy_port}"})
    )
    with opener.open(url, timeout=8) as response:
        return response.read()


def socks5_http(proxy_port: int, host: str, port: int) -> bytes:
    sock = socket.create_connection(("127.0.0.1", proxy_port), timeout=8)
    try:
        sock.sendall(b"\x05\x01\x00")
        reply = sock.recv(2)
        assert reply == b"\x05\x00", f"SOCKS greeting failed: {reply!r}"
        host_bytes = host.encode("ascii")
        request = b"\x05\x01\x00\x03" + bytes([len(host_bytes)]) + host_bytes + struct.pack("!H", port)
        sock.sendall(request)
        header = sock.recv(4)
        assert header[:2] == b"\x05\x00", f"SOCKS connect failed: {header!r}"
        atyp = header[3]
        if atyp == 1:
            sock.recv(4 + 2)
        elif atyp == 3:
            length = sock.recv(1)[0]
            sock.recv(length + 2)
        elif atyp == 4:
            sock.recv(16 + 2)
        sock.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
        data = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
        return data
    finally:
        sock.close()


def main() -> int:
    util.ensure_dirs()
    settings = Settings()
    settings.set("mixed_port", MIXED_PORT)
    settings.set("controller_port", CONTROLLER_PORT)
    settings.set("geoip_enabled", True)
    settings.save()
    store = ProfileStore()
    profile_yaml = (
        "mixed-port: 9999\n"
        "allow-lan: true\n"
        "socks-port: 9998\n"
        "bind-address: 0.0.0.0\n"
        "proxies:\n"
        "  - name: dummy\n"
        "    type: socks5\n"
        "    server: 127.0.0.1\n"
        "    port: 1\n"
        "rules:\n"
        "  - MATCH,DIRECT\n"
    )
    profile = store.add_text(profile_yaml, "e2e")
    info = write_runtime_config(Path(profile.path), "file", settings)
    print("main group:", info.main_group, "| proxies:", [p["name"] for p in info.proxies])

    # Проверяем, что runtime-конфиг вычистил лишние порты и LAN.
    import yaml

    data = yaml.safe_load(util.runtime_config_path().read_text(encoding="utf-8"))
    assert data["allow-lan"] is False, data.get("allow-lan")
    assert data["bind-address"] == "127.0.0.1"
    assert data["mixed-port"] == MIXED_PORT
    assert "socks-port" not in data and "port" not in data
    assert data["external-controller"] == f"127.0.0.1:{CONTROLLER_PORT}"
    print("runtime config ok (allow-lan=false, bind=127.0.0.1, extra ports removed)")

    server, http_port = start_local_http()
    core = MihomoCore(settings, log_callback=lambda line: print("  [mihomo]", line))
    try:
        api = core.start(util.runtime_config_path(), wait_seconds=15)
        version = api.version()
        print("mihomo version:", version.get("version"))
        proxies = api.proxies()
        assert isinstance(proxies, dict) and "proxies" in proxies
        target = f"http://127.0.0.1:{http_port}/"
        body = http_via_proxy(MIXED_PORT, target)
        assert body == b"astral-ok", body
        print("HTTP proxy via 127.0.0.1:%d -> ok" % MIXED_PORT)
        body = socks5_http(MIXED_PORT, "127.0.0.1", http_port)
        assert b"astral-ok" in body, body[:200]
        print("SOCKS5 proxy via 127.0.0.1:%d -> ok" % MIXED_PORT)
    finally:
        core.stop()
        server.shutdown()
        shutil.rmtree(HOME, ignore_errors=True)
    print("E2E OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
