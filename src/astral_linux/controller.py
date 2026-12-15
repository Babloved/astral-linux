"""Управление подключением: ядро mihomo + джойнер VK + состояние для GUI."""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from PyQt5.QtCore import QObject, QThread, pyqtSignal

from . import runtime_config, util, vk
from .core import ApiError, MihomoApi, MihomoCore
from .joiner import Joiner
from .profiles import Profile, ProfileStore
from .settings import Settings


class Cancelled(Exception):
    pass


class AsyncTask(QThread):
    """Выполняет функцию в фоне и сообщает результат в главный поток."""

    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn: Callable[[], Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._fn = fn
        self._result: Any = None
        self._error: str | None = None
        self.finished.connect(self.deliver)

    def run(self) -> None:  # noqa: D401 - Qt API
        try:
            self._result = self._fn()
        except Exception as exc:  # noqa: BLE001 - сообщаем текст в UI
            self._error = str(exc) or exc.__class__.__name__

    def deliver(self) -> None:
        if self._error is not None:
            self.failed.emit(self._error)
        else:
            self.done.emit(self._result)


class Controller(QObject):
    stateChanged = pyqtSignal()
    logMessage = pyqtSignal(str, str)  # источник, строка
    profilesChanged = pyqtSignal()
    joinerStatus = pyqtSignal(str, str)
    vkCookiesChanged = pyqtSignal(bool, str)
    captchaUrl = pyqtSignal(str)
    probeFinished = pyqtSignal(dict)
    proxiesUpdated = pyqtSignal()

    STAGE_TEXT = {
        "token": "Получаю токен VK…",
        "send": "Отправляю /connect боту…",
        "wait": "Жду ссылку от бота…",
        "link": "Ссылка получена",
    }

    def __init__(self, settings: Settings, store: ProfileStore) -> None:
        super().__init__()
        self.settings = settings
        self.store = store
        self.core = MihomoCore(settings, log_callback=lambda line: self.logMessage.emit("mihomo", line))
        self.joiner = Joiner()
        self.state = "idle"  # idle | connecting | connected | disconnecting | error
        self.error = ""
        self.phase = ""
        self.active_id = str(settings.get("active_profile", "") or "")
        if not self.active_id or self.store.get(self.active_id) is None:
            candidates = [p for p in store.all() if p.kind != "vk"] or store.all()
            self.active_id = candidates[0].id if candidates else ""
            if self.active_id:
                settings.set("active_profile", self.active_id)
                settings.save()
        self.started_at = 0.0
        self.runtime_info: runtime_config.RuntimeInfo | None = None
        self.api: MihomoApi | None = None
        self.joiner_status = ""
        self.joiner_detail = ""
        self.selected_proxy = ""

        self._op_lock = threading.RLock()
        self._cancel = threading.Event()
        self._tunnel_event = threading.Event()
        self._error_event = threading.Event()
        self._tunnel_error = ""
        self._worker: threading.Thread | None = None
        self._tasks: list[AsyncTask] = []

        self.joiner.statusChanged.connect(self._on_joiner_status)
        self.joiner.logLine.connect(lambda line: self.logMessage.emit("joiner", line))
        self.joiner.captcha.connect(self._on_captcha)

    # ------------------------------------------------------------------ #
    # Вспомогательное
    # ------------------------------------------------------------------ #
    def log(self, message: str, source: str = "app") -> None:
        self.logMessage.emit(source, message)

    def _set_state(self, state: str, *, error: str = "", phase: str = "") -> None:
        self.state = state
        self.error = error
        self.phase = phase
        if state != "connected":
            self.started_at = 0.0
        self.stateChanged.emit()

    def _active_profile(self, profile_id: str | None = None) -> Profile | None:
        pid = profile_id or self.settings.get("active_profile", "") or ""
        profile = self.store.get(pid) if pid else None
        if profile is none_or_missing(profile):
            profile = None
        if profile is None:
            candidates = [p for p in self.store.all() if p.kind != "vk"]
            profile = candidates[0] if candidates else (self.store.all()[0] if self.store.all() else None)
        return profile

    # ------------------------------------------------------------------ #
    # Подключение / отключение
    # ------------------------------------------------------------------ #
    def connect(self, profile_id: str | None = None) -> None:
        if self.state in ("connecting", "disconnecting"):
            return
        profile = self._active_profile(profile_id)
        if profile is None:
            self._set_state("error", error="Нет профилей: добавьте подписку, файл или VK-туннель")
            return
        if profile.kind == "vk":
            profile = self.store.ensure_vk_profile()
        self.active_id = profile.id
        self.settings.set("active_profile", profile.id)
        self.settings.save()
        self._cancel = threading.Event()
        self._set_state("connecting", phase="Подготовка профиля…")
        self.profilesChanged.emit()
        self._worker = threading.Thread(
            target=self._connect_worker, args=(profile, self._cancel), daemon=True, name="astral-connect"
        )
        self._worker.start()

    def disconnect(self) -> None:
        if self.state == "idle":
            return
        self._cancel.set()
        if self.state in ("connecting", "disconnecting"):
            self._set_state("disconnecting", phase="Отключение…")
        else:
            self._set_state("disconnecting", phase="Отключение…")
        threading.Thread(target=self._disconnect_worker, daemon=True, name="astral-disconnect").start()

    def toggle(self) -> None:
        if self.state == "connected":
            self.disconnect()
        elif self.state in ("idle", "error"):
            self.connect()

    def _disconnect_worker(self) -> None:
        self._stop_runtime()
        # дождаться, пока рабочий поток подключения увидит отмену
        worker = self._worker
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=5)
        if self.state != "idle":
            self._set_state("idle")
            self.log("Отключено", "app")

    def _stop_runtime(self) -> None:
        with self._op_lock:
            try:
                self.core.stop()
            except Exception as exc:  # noqa: BLE001
                self.log(f"mihomo stop: {exc}", "app")
            try:
                self.joiner.stop()
            except Exception as exc:  # noqa: BLE001
                self.log(f"joiner stop: {exc}", "app")
            self.api = None
            self.runtime_info = None
            self.selected_proxy = ""

    def _check_cancel(self, cancel: threading.Event) -> None:
        if cancel.is_set():
            raise Cancelled()

    def _connect_worker(self, profile: Profile, cancel: threading.Event) -> None:
        try:
            with self._op_lock:
                self._check_cancel(cancel)
                self._stop_runtime()
            if profile.kind == "vk":
                self._connect_vk(profile, cancel)
            else:
                self._connect_normal(profile, cancel)
        except Cancelled:
            if not cancel.is_set():
                pass
            self.log("Подключение отменено", "app")
        except Exception as exc:  # noqa: BLE001
            if cancel.is_set():
                self.log("Подключение отменено", "app")
                return
            message = str(exc) or exc.__class__.__name__
            self.log(f"Ошибка подключения: {message}", "app")
            with self._op_lock:
                self._stop_runtime()
            self._set_state("error", error=message)

    def _connect_normal(self, profile: Profile, cancel: threading.Event) -> None:
        self._check_cancel(cancel)
        info = runtime_config.write_runtime_config(Path(profile.path), profile.kind, self.settings)
        self.runtime_info = info
        self.phase = "Запускаю ядро…"
        self.stateChanged.emit()
        self._check_cancel(cancel)
        with self._op_lock:
            self._check_cancel(cancel)
            api = self.core.start(util.runtime_config_path())
        self.api = api
        self.phase = ""
        self.selected_proxy = info.main_group and api.group_now(info.main_group) or ""
        self.started_at = time.time()
        self._set_state("connected")
        host = util.local_ip() if self.settings.get("allow_lan", False) else util.LOCAL_HOST
        self.log(f"Подключён профиль «{profile.name}»; прокси SOCKS5/HTTP {host}:{self.settings.get('mixed_port')}", "app")

    def _connect_vk(self, profile: Profile, cancel: threading.Event) -> None:
        cookies = str(self.settings.get("vk_cookies", "") or "").strip()
        if not cookies:
            self.phase = "Беру cookies из Firefox…"
            self.stateChanged.emit()
            try:
                cookies = vk.import_firefox_cookies()
            except vk.VkError as exc:
                raise vk.VkError(
                    f"{exc}. Откройте VK в браузере, войдите в аккаунт, затем нажмите «Взять cookies из Firefox» или вставьте cookies вручную."
                ) from exc
            self.settings.set("vk_cookies", cookies)
            self.settings.save()
            self.vkCookiesChanged.emit(True, "Cookies VK получены из Firefox")

        device_id = str(self.settings.get("vk_device_id", "") or "")
        if not device_id:
            device_id = uuid.uuid4().hex[:16]
            self.settings.set("vk_device_id", device_id)
            self.settings.save()

        self._check_cancel(cancel)
        manual = bool(self.settings.get("vk_use_manual_link", False))
        manual_link = str(self.settings.get("vk_manual_link", "") or "").strip()
        link = ""
        if manual and manual_link:
            if not manual_link.startswith("https://vk."):
                raise vk.VkError("Ссылка на звонок должна начинаться с https://vk.ru/call/join/…")
            link = manual_link
        else:
            def on_stage(stage: str) -> None:
                self.phase = self.STAGE_TEXT.get(stage, "Подготовка…")
                self.stateChanged.emit()

            try:
                link, _token = vk.request_link(cookies, device_id, on_stage)
            except vk.VkError as exc:
                raise vk.VkError(str(exc)) from exc

        self._check_cancel(cancel)
        self.log(f"Ссылка на звонок: {link}", "app")
        yaml_text = runtime_config.build_vk_profile(self.settings, link)
        profile = self.store.replace_yaml(profile.id, yaml_text)
        profile.source = link
        self.store.save()

        self.phase = "Подключаюсь к звонку…"
        self.stateChanged.emit()
        self._tunnel_event.clear()
        self._error_event.clear()
        self._tunnel_error = ""
        with self._op_lock:
            self._check_cancel(cancel)
            self.joiner.start(link, cookies)

        deadline = time.time() + 40
        while time.time() < deadline:
            self._check_cancel(cancel)
            if self._tunnel_event.wait(0.2):
                break
            if self._error_event.is_set():
                raise vk.VkError(self._tunnel_error or "Джойнер не смог подключиться к звонку")
            if not self.joiner.is_running() and self._error_event.is_set():
                break
        else:
            raise vk.VkError("Таймаут звонка: джойнер не подключился к VK за 40 секунд")
        self._check_cancel(cancel)

        self.phase = "Запускаю ядро…"
        self.stateChanged.emit()
        info = runtime_config.write_runtime_config(Path(profile.path), "vk", self.settings)
        self.runtime_info = info
        with self._op_lock:
            self._check_cancel(cancel)
            api = self.core.start(util.runtime_config_path())
        self.api = api
        self.phase = ""
        self.started_at = time.time()
        self._set_state("connected")
        host = util.local_ip() if self.settings.get("allow_lan", False) else util.LOCAL_HOST
        self.log(
            f"VK-туннель подключён; прокси SOCKS5/HTTP {host}:{self.settings.get('mixed_port')}",
            "app",
        )

    # ------------------------------------------------------------------ #
    # Сигналы джойнера
    # ------------------------------------------------------------------ #
    def _on_joiner_status(self, status: str, detail: str) -> None:
        self.joiner_status = status
        self.joiner_detail = detail
        self.joinerStatus.emit(status, detail)
        if status == "TUNNEL_CONNECTED":
            self._tunnel_event.set()
            if self.state == "connected" and self.phase:
                self.phase = ""
                self.stateChanged.emit()
        elif status in ("CONNECTING", "READY"):
            if self.state == "connected":
                self.phase = "VK: переподключение…"
                self.stateChanged.emit()
        elif status == "TUNNEL_LOST":
            self._tunnel_event.clear()
            if self.state == "connected":
                self.phase = "VK: туннель потерян, переподключаюсь…"
                self.stateChanged.emit()
        elif status == "CAPTCHA":
            self.phase = "Нужна капча VK"
            self.stateChanged.emit()
        elif status == "ERROR":
            self._tunnel_error = detail
            self._error_event.set()
            self._tunnel_event.clear()
            if self.state == "connected":
                self.log(f"VK-туннель: {detail}", "app")
                with self._op_lock:
                    self._stop_runtime()
                self._set_state("error", error=f"VK-туннель: {detail}")

    def _on_captcha(self, url: str) -> None:
        self.log(f"VK просит капчу: {url}", "app")
        self.captchaUrl.emit(url)

    # ------------------------------------------------------------------ #
    # Cookies VK
    # ------------------------------------------------------------------ #
    def _run_task(self, fn: Callable[[], Any], on_done: Callable[[Any], None], on_error: Callable[[str], None]) -> None:
        task = AsyncTask(fn, self)
        task.done.connect(on_done)
        task.failed.connect(on_error)
        task.finished.connect(lambda: self._forget_task(task))
        self._tasks.append(task)
        task.start()

    def _forget_task(self, task: AsyncTask) -> None:
        try:
            self._tasks.remove(task)
        except ValueError:
            pass
        task.deleteLater()

    def import_cookies_from_firefox(self) -> None:
        def work() -> str:
            cookies = vk.import_firefox_cookies()
            ok, message = vk.check_cookies(cookies)
            if not ok:
                raise vk.VkError(message)
            return cookies

        def done(cookies: str) -> None:
            self.settings.set("vk_cookies", cookies)
            self.settings.save()
            self.vkCookiesChanged.emit(True, "Cookies VK получены и приняты")
            self.log("Cookies VK получены из Firefox и приняты", "app")

        def failed(message: str) -> None:
            self.vkCookiesChanged.emit(False, message)
            self.log(f"Cookies VK: {message}", "app")

        self._run_task(work, done, failed)

    def set_cookies_text(self, text: str) -> None:
        cookies = vk.normalize_cookies(text)
        if not cookies:
            self.vkCookiesChanged.emit(False, "Пустая строка cookies")
            return

        def work() -> str:
            ok, message = vk.check_cookies(cookies)
            if not ok:
                raise vk.VkError(message)
            return cookies

        def done(checked: str) -> None:
            self.settings.set("vk_cookies", checked)
            self.settings.save()
            self.vkCookiesChanged.emit(True, "Cookies VK приняты")
            self.log("Cookies VK установлены вручную и приняты", "app")

        def failed(message: str) -> None:
            self.vkCookiesChanged.emit(False, message)
            self.log(f"Cookies VK: {message}", "app")

        self._run_task(work, done, failed)

    def check_cookies_async(self) -> None:
        cookies = str(self.settings.get("vk_cookies", "") or "")

        def work() -> tuple[bool, str]:
            if not cookies:
                return False, "Cookies не заданы"
            return vk.check_cookies(cookies)

        def done(result: tuple[bool, str]) -> None:
            ok, message = result
            self.vkCookiesChanged.emit(ok, "Cookies действительны" if ok else (message or "Cookies недействительны"))
            self.log("Проверка cookies VK: " + ("ок" if ok else (message or "недействительны")), "app")

        def failed(message: str) -> None:
            self.vkCookiesChanged.emit(False, message)

        self._run_task(work, done, failed)

    def clear_cookies(self) -> None:
        self.settings.set("vk_cookies", "")
        self.settings.save()
        self.vkCookiesChanged.emit(True, "Cookies VK удалены")

    # ------------------------------------------------------------------ #
    # Прокси: проверка и выбор
    # ------------------------------------------------------------------ #
    def probe_proxies(self) -> None:
        info = self.runtime_info
        api = self.api
        if info is None or api is None or self.state != "connected":
            self.probeFinished.emit({})
            return

        names = info.proxy_names()
        group = info.main_group

        def work() -> dict[str, int]:
            results: dict[str, int] = {}
            for name in names:
                results[name] = api.delay(name)
            return results

        def done(results: dict[str, int]) -> None:
            self.selected_proxy = api.group_now(group) if group else ""
            self.probeFinished.emit(results)
            self.proxiesUpdated.emit()

        def failed(message: str) -> None:
            self.log(f"Проверка серверов: {message}", "app")
            self.probeFinished.emit({})

        self._run_task(work, done, failed)

    def select_proxy(self, name: str) -> None:
        info = self.runtime_info
        api = self.api
        if info is None or api is None or not info.main_group:
            return

        def work() -> str:
            api.select(info.main_group, name)
            return name

        def done(selected: str) -> None:
            self.selected_proxy = selected
            self.proxiesUpdated.emit()
            self.log(f"Выбран сервер: {selected}", "app")

        def failed(message: str) -> None:
            self.log(f"Выбор сервера: {message}", "app")

        self._run_task(work, done, failed)

    # ------------------------------------------------------------------ #
    # Настройки
    # ------------------------------------------------------------------ #
    def apply_settings(self) -> None:
        self.settings.save()
        if self.state == "connected":
            profile_id = self.active_id
            self.disconnect()
            # подключение перезапустится после остановки

            def reconnect() -> None:
                while self.state == "disconnecting":
                    time.sleep(0.1)
                self.connect(profile_id)

            threading.Thread(target=reconnect, daemon=True).start()

    def shutdown(self) -> None:
        self._cancel.set()
        self._stop_runtime()


def none_or_missing(profile: Profile | None) -> bool:
    if profile is None:
        return True
    return profile.kind != "vk" and not Path(profile.path).exists()
