"""VK-джойнер (whitelist-bypass relay) как дочерний процесс.

Протокол (как в Android WlbJoiner.kt):
  stdin:  AUTH:{json}          — старт: ссылка на звонок, cookies, параметры
          <ip>                 — ответ на RESOLVE:<host>
  stdout: STATUS:<status>, CAPTCHA:<url>, RESOLVE:<host>, логи
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
from typing import Callable

from . import util

try:  # Qt нужен только в GUI; модуль можно тестировать и без него
    from PyQt5.QtCore import QObject, pyqtSignal
except Exception:  # pragma: no cover - fallback для headless-тестов

    class QObject:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

    class _Signal:
        def __init__(self, *types):
            self._slots: list[Callable] = []

        def connect(self, slot):
            self._slots.append(slot)

        def emit(self, *args):
            for slot in list(self._slots):
                try:
                    slot(*args)
                except Exception:
                    pass

    def pyqtSignal(*types):  # type: ignore
        return _Signal()


class Joiner(QObject):
    statusChanged = pyqtSignal(str, str)  # status, detail
    logLine = pyqtSignal(str)
    captcha = pyqtSignal(str)

    def __init__(self, binary: str | None = None) -> None:
        super().__init__()
        self.binary = str(binary) if binary else str(util.relay_binary())
        self.process: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._write_lock = threading.Lock()
        self._running = False
        self.last_status = ""

    # -- состояние ----------------------------------------------------------
    def is_running(self) -> bool:
        proc = self.process
        return proc is not None and proc.poll() is None and self._running

    # -- запуск/остановка ---------------------------------------------------
    def start(self, link: str, cookies: str = "") -> None:
        self.stop()
        if not os.path.exists(self.binary):
            self.statusChanged.emit("ERROR", f"Джойнер не найден: {self.binary}")
            return
        try:
            os.chmod(self.binary, os.stat(self.binary).st_mode | 0o111)
        except OSError:
            pass

        args = [
            self.binary,
            "--mode",
            "vk-headless-joiner",
            "--ws-port",
            str(util.JOINER_WS_PORT),
            "--socks-host",
            util.LOCAL_HOST,
            "--socks-port",
            str(util.JOINER_SOCKS_PORT),
            "--socks-user",
            util.JOINER_SOCKS_USER,
            "--socks-pass",
            util.JOINER_SOCKS_PASS,
        ]
        try:
            self.process = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                start_new_session=True,
            )
        except OSError as exc:
            self.statusChanged.emit("ERROR", f"Не удалось запустить джойнер: {exc}")
            return
        self._running = True
        self.last_status = "READY"
        self._write(self._auth_line(link, cookies))
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def stop(self) -> None:
        self._running = False
        proc, self.process = self.process, None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        pass
        except OSError:
            pass
        try:
            if proc.stdout is not None:
                proc.stdout.close()
        except OSError:
            pass

    # -- протокол -----------------------------------------------------------
    @staticmethod
    def _auth_line(link: str, cookies: str) -> str:
        payload: dict[str, object] = {
            "joinLink": link,
            "displayName": "astral",
            "tunnelMode": "dc",
            "vp8Fps": 30,
            "vp8Batch": 1,
            "dualTrack": False,
            "reliable": False,
        }
        if cookies.strip():
            payload["cookies"] = cookies.strip()
        return "AUTH:" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    def _write(self, line: str) -> None:
        proc = self.process
        if proc is None or proc.stdin is None:
            return
        with self._write_lock:
            try:
                proc.stdin.write(line + "\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                pass

    def _read_loop(self) -> None:
        proc = self.process
        if proc is None or proc.stdout is None:
            return
        try:
            for raw in proc.stdout:
                line = str(raw).rstrip("\r\n")
                if line.startswith("RESOLVE:"):
                    self._resolve_and_reply(line[len("RESOLVE:") :])
                elif line.startswith("STATUS:"):
                    self._handle_status(line[len("STATUS:") :])
                else:
                    self.logLine.emit(line)
        except (OSError, ValueError):
            pass
        finally:
            was_running = self._running
            self._running = False
            if was_running:
                code = None
                if self.process is not None:
                    code = self.process.poll()
                self.statusChanged.emit("ERROR", f"джойнер завершился (код {code})")

    def _handle_status(self, status: str) -> None:
        self.last_status = status
        if status == "CAPTCHA:" or status.startswith("CAPTCHA:"):
            url = status[len("CAPTCHA:") :]
            self.captcha.emit(url)
            self.statusChanged.emit("CAPTCHA", url)
        elif status.startswith("ERROR:"):
            self.statusChanged.emit("ERROR", status[len("ERROR:") :])
        elif status in ("READY", "TUNNEL_CONNECTED", "TUNNEL_LOST", "CONNECTING", "RECONNECTING"):
            self.statusChanged.emit(
                "CONNECTING" if status in ("CONNECTING", "RECONNECTING") else status, ""
            )
        else:
            self.statusChanged.emit(status, "")

    def _resolve_and_reply(self, host: str) -> None:
        ip = ""
        try:
            infos = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
            if infos:
                ip = str(infos[0][4][0])
        except OSError:
            pass
        self._write(ip)
