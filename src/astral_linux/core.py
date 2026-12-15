"""Запуск ядра mihomo и клиент его REST API (только 127.0.0.1)."""

from __future__ import annotations

import http.client
import json
import subprocess
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable

from . import runtime_config, util


class ApiError(Exception):
    pass


class MihomoApi:
    """Клиент external-controller mihomo (HTTP, localhost)."""

    def __init__(self, port: int, secret: str = "", host: str = util.LOCAL_HOST) -> None:
        self.host = host
        self.port = int(port)
        self.secret = secret or ""

    def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 6.0
    ) -> Any:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            headers = {"Accept": "application/json"}
            payload: bytes | None = None
            if body is not None:
                payload = json.dumps(body).encode("utf-8")
                headers["Content-Type"] = "application/json"
            if self.secret:
                headers["Authorization"] = f"Bearer {self.secret}"
            connection.request(method, path, body=payload, headers=headers)
            response = connection.getresponse()
            raw = response.read()
            text = raw.decode("utf-8", errors="replace")
            if response.status not in (200, 201, 204):
                raise ApiError(f"HTTP {response.status}: {text[:200]}")
            if not text.strip():
                return None
            try:
                return json.loads(text)
            except ValueError:
                return text
        except (OSError, http.client.HTTPException) as exc:
            raise ApiError(str(exc)) from exc
        finally:
            connection.close()

    def version(self) -> dict[str, Any]:
        data = self._request("GET", "/version")
        return data if isinstance(data, dict) else {}

    def configs(self) -> dict[str, Any]:
        data = self._request("GET", "/configs")
        return data if isinstance(data, dict) else {}

    def proxies(self) -> dict[str, Any]:
        data = self._request("GET", "/proxies")
        return data if isinstance(data, dict) else {}

    def select(self, group: str, name: str) -> None:
        quoted = urllib.parse.quote(group, safe="")
        self._request("PUT", f"/proxies/{quoted}", {"name": name})

    def delay(self, name: str, url: str = util.TEST_URL, timeout_ms: int = 5000) -> int:
        quoted = urllib.parse.quote(name, safe="")
        query = urllib.parse.urlencode({"timeout": timeout_ms, "url": url})
        try:
            data = self._request("GET", f"/proxies/{quoted}/delay?{query}", timeout=timeout_ms / 1000 + 4)
        except ApiError:
            return -1
        if isinstance(data, dict):
            try:
                return int(data.get("delay", -1))
            except (TypeError, ValueError):
                return -1
        return -1

    def group_now(self, group: str) -> str:
        data = self.proxies()
        item = data.get("proxies", {}).get(group, {}) if isinstance(data, dict) else {}
        return str(item.get("now", "")) if isinstance(item, dict) else ""


class MihomoCore:
    """Процесс mihomo с локальным прокси-сервером."""

    def __init__(self, settings, log_callback: Callable[[str], None] | None = None) -> None:
        self.settings = settings
        self.log_callback = log_callback or (lambda line: None)
        self.process: subprocess.Popen[str] | None = None
        self.api: MihomoApi | None = None
        self._reader: threading.Thread | None = None
        self._last_lines: list[str] = []
        self._lock = threading.Lock()

    # -- состояние ----------------------------------------------------------
    def is_running(self) -> bool:
        proc = self.process
        return proc is not None and proc.poll() is None

    def _emit(self, line: str) -> None:
        line = line.rstrip()
        if line:
            self._last_lines.append(line)
            del self._last_lines[:-30]
            self.log_callback(line)

    # -- запуск/остановка ---------------------------------------------------
    def start(self, config_path: Path, wait_seconds: float = 12.0) -> MihomoApi:
        self.stop()
        binary = util.mihomo_binary()
        if not binary.exists():
            raise RuntimeError(f"Ядро mihomo не найдено: {binary}")
        try:
            binary.chmod(binary.stat().st_mode | 0o111)
        except OSError:
            pass
        runtime_config.install_bundled_geodata()
        self._last_lines = []

        cmd = [str(binary), "-d", str(util.mihomo_home()), "-f", str(config_path)]
        try:
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                start_new_session=True,
            )
        except OSError as exc:
            raise RuntimeError(f"Не удалось запустить mihomo: {exc}") from exc

        self._reader = threading.Thread(target=self._read_logs, daemon=True)
        self._reader.start()

        port = int(self.settings.get("controller_port", util.DEFAULT_CONTROLLER_PORT))
        secret = str(self.settings.get("controller_secret", ""))
        api = MihomoApi(port, secret)
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            proc = self.process
            if proc is not None and proc.poll() is not None:
                raise RuntimeError(
                    "mihomo завершился при запуске: " + " | ".join(self._last_lines[-3:])
                )
            try:
                api.version()
                self.api = api
                return api
            except ApiError:
                time.sleep(0.25)
        tail = " | ".join(self._last_lines[-3:])
        self.stop()
        raise RuntimeError("mihomo не ответил на 127.0.0.1:{} {}".format(port, tail).strip())

    def _read_logs(self) -> None:
        proc = self.process
        if proc is None or proc.stdout is None:
            return
        try:
            for line in proc.stdout:
                self._emit(str(line).rstrip())
        except (OSError, ValueError):
            pass

    def stop(self) -> None:
        proc, self.process = self.process, None
        self.api = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        pass
        except OSError:
            pass
        try:
            if proc.stdout is not None:
                proc.stdout.close()
        except OSError:
            pass
