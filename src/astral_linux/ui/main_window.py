"""Главное окно Астрала для Linux."""

from __future__ import annotations

import time
from pathlib import Path

from PyQt5.QtCore import QSize, Qt, QTimer, QUrl
from PyQt5.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__, autostart, util
from ..profiles import VK_PROFILE_ID, VK_PROFILE_NAME, Profile
from ..settings import clamp_port
from . import theme
from .widgets import Card, Chip, PowerButton, StatusPill


def make_icon() -> QIcon:
    """Иконка приложения из ресурсов или нарисованная запасная."""
    for name in ("astral.png", "astral-96.png", "icon.png"):
        path = util.resource_dir() / name
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    pixmap = QPixmap(128, 128)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(theme.ACCENT))
    painter.drawEllipse(4, 4, 120, 120)
    painter.setPen(QColor("white"))
    font = QFont()
    font.setBold(True)
    font.setPixelSize(76)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignCenter, "А")
    painter.end()
    return QIcon(pixmap)


class MainWindow(QMainWindow):
    NAV_TITLES = ("Главная", "Профили", "VK-туннель", "Настройки", "Логи")

    def __init__(self, controller) -> None:
        super().__init__()
        self.c = controller
        self._probe_results: dict[str, int] = {}
        self._tray: QSystemTrayIcon | None = None
        self._tray_toggle: QAction | None = None
        self._force_quit = False

        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(make_icon())
        self.resize(1000, 760)
        self.setMinimumSize(880, 660)

        self._build_ui()
        self._build_tray()
        self._wire()
        self._load_settings_into_form()
        self._rebuild_profiles()
        self._rebuild_chips()
        self._refresh_vk_labels()
        self._on_state()

        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick)
        self._clock.start()

    # ================================================================== #
    # Построение интерфейса
    # ================================================================== #
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # верхняя панель
        topbar = QWidget()
        topbar.setStyleSheet(
            f"background: {theme.BG2}; border-bottom: 1px solid {theme.BORDER};"
        )
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(24, 12, 24, 12)
        logo = QLabel("✦  Астрал")
        logo.setObjectName("h2")
        top_layout.addWidget(logo)
        version_label = QLabel(f"Linux · v{__version__}")
        version_label.setObjectName("small")
        top_layout.addWidget(version_label)
        top_layout.addStretch(1)
        self.top_pill = StatusPill("прокси выключен")
        top_layout.addWidget(self.top_pill)
        root.addWidget(topbar)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.pages = [
            self._build_home_page(),
            self._build_profiles_page(),
            self._build_vk_page(),
            self._build_settings_page(),
            self._build_logs_page(),
        ]
        for page in self.pages:
            self.stack.addWidget(page)

        # нижняя навигация
        nav = QWidget()
        nav.setStyleSheet(
            f"background: {theme.BG2}; border-top: 1px solid {theme.BORDER};"
        )
        nav_layout = QHBoxLayout(nav)
        nav_layout.setContentsMargins(10, 2, 10, 2)
        nav_layout.setSpacing(2)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for index, title in enumerate(self.NAV_TITLES):
            button = QPushButton(title)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            self.nav_group.addButton(button, index)
            nav_layout.addWidget(button, 1)
            button.clicked.connect(lambda _checked=False, i=index: self._show_page(i))
        root.addWidget(nav)
        self.nav_group.button(0).setChecked(True)

    def _show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        button = self.nav_group.button(index)
        if button is not None:
            button.setChecked(True)

    @staticmethod
    def _centered_page() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("page")
        outer = QHBoxLayout(page)
        outer.setContentsMargins(24, 20, 24, 20)
        content = QWidget()
        content.setMaximumWidth(820)
        box = QVBoxLayout(content)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        outer.addStretch(1)
        outer.addWidget(content, 12)
        outer.addStretch(1)
        return page, box

    @staticmethod
    def _scroll_page() -> tuple[QWidget, QVBoxLayout]:
        """Страница с вертикальной прокруткой; возвращает (page, layout контента)."""
        page = QWidget()
        page.setObjectName("page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        inner = QHBoxLayout(holder)
        inner.setContentsMargins(24, 20, 24, 20)
        content = QWidget()
        content.setMaximumWidth(820)
        box = QVBoxLayout(content)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        inner.addStretch(1)
        inner.addWidget(content, 12)
        inner.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll)
        return page, box

    # ------------------------------------------------------------------ #
    def _build_home_page(self) -> QWidget:
        page, box = self._centered_page()

        self.power = PowerButton(size=186)
        box.addWidget(self.power, 0, Qt.AlignHCenter)

        self.status_title = QLabel("Отключено")
        self.status_title.setObjectName("statusTitle")
        self.status_title.setAlignment(Qt.AlignCenter)
        box.addWidget(self.status_title)

        self.status_sub = QLabel("Выберите профиль и нажмите на кнопку")
        self.status_sub.setObjectName("muted")
        self.status_sub.setAlignment(Qt.AlignCenter)
        self.status_sub.setWordWrap(True)
        box.addWidget(self.status_sub)

        self.timer_label = QLabel("")
        self.timer_label.setObjectName("timer")
        self.timer_label.setAlignment(Qt.AlignCenter)
        box.addWidget(self.timer_label)

        # выбор сервера
        server_card = Card()
        server_row = QHBoxLayout()
        server_row.setSpacing(8)
        server_label = QLabel("Сервер:")
        server_label.setObjectName("muted")
        server_row.addWidget(server_label)
        self.server_combo = QComboBox()
        self.server_combo.setMinimumWidth(220)
        server_row.addWidget(self.server_combo, 1)
        self.probe_btn = QPushButton("Проверить")
        server_row.addWidget(self.probe_btn)
        server_card.layout.addLayout(server_row)
        self.probe_label = QLabel("")
        self.probe_label.setObjectName("small")
        self.probe_label.setWordWrap(True)
        server_card.layout.addWidget(self.probe_label)
        box.addWidget(server_card)

        # адрес локального прокси
        endpoint_card = Card()
        self.endpoint_title = QLabel("Локальный прокси (только этот ПК)")
        self.endpoint_title.setObjectName("small")
        endpoint_card.layout.addWidget(self.endpoint_title)
        endpoint_row = QHBoxLayout()
        self.endpoint_label = QLabel("")
        self.endpoint_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        endpoint_font = QFont(self.endpoint_label.font())
        endpoint_font.setBold(True)
        endpoint_font.setPointSize(max(11, endpoint_font.pointSize() + 1))
        self.endpoint_label.setFont(endpoint_font)
        endpoint_row.addWidget(self.endpoint_label, 1)
        self.copy_btn = QPushButton("Копировать")
        endpoint_row.addWidget(self.copy_btn)
        endpoint_card.layout.addLayout(endpoint_row)
        self.endpoint_hint = QLabel(
            "Укажите этот SOCKS5/HTTP-прокси в браузере или системных настройках сети. "
            "Доступ из локальной сети отключён: прокси слушает только 127.0.0.1."
        )
        self.endpoint_hint.setObjectName("small")
        self.endpoint_hint.setWordWrap(True)
        endpoint_card.layout.addWidget(self.endpoint_hint)
        box.addWidget(endpoint_card)

        box.addStretch(1)

        # чипы профилей
        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        self.chips_widget = QWidget()
        self.chips_layout = QHBoxLayout(self.chips_widget)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(8)
        chips_row.addWidget(self.chips_widget, 1)
        self.add_chip_btn = Chip("＋ Профиль")
        self.add_chip_btn.setCheckable(False)
        chips_row.addWidget(self.add_chip_btn, 0, Qt.AlignRight)
        box.addLayout(chips_row)
        return page

    # ------------------------------------------------------------------ #
    def _build_profiles_page(self) -> QWidget:
        page, box = self._scroll_page()
        header = QHBoxLayout()
        title = QLabel("Профили")
        title.setObjectName("h1")
        header.addWidget(title)
        header.addStretch(1)
        self.add_profile_btn = QPushButton("Добавить")
        self.add_profile_btn.setObjectName("primary")
        header.addWidget(self.add_profile_btn)
        box.addLayout(header)
        info = QLabel(
            "Подписка (3x-ui: /sub или /clash) конвертируется в Clash YAML с RU-правилами. "
            "Можно добавить готовый YAML-файл. Профиль VK-туннеля создаётся автоматически."
        )
        info.setObjectName("small")
        info.setWordWrap(True)
        box.addWidget(info)
        self.profiles_box = QVBoxLayout()
        self.profiles_box.setSpacing(10)
        box.addLayout(self.profiles_box)
        box.addStretch(1)
        return page

    # ------------------------------------------------------------------ #
    def _build_vk_page(self) -> QWidget:
        page, box = self._scroll_page()
        title = QLabel("VK-туннель")
        title.setObjectName("h1")
        box.addWidget(title)
        intro = QLabel(
            "Трафик идёт через звонок VK. Нужен аккаунт VK, подписанный на сообщество lazar. "
            "Войдите на vk.ru в Firefox, затем возьмите cookies — приложение само попросит у бота "
            "ссылку на звонок (/connect), поднимет соединение и включит локальный прокси."
        )
        intro.setObjectName("small")
        intro.setWordWrap(True)
        box.addWidget(intro)

        cookies_card = Card()
        ctitle = QLabel("Аккаунт VK")
        ctitle.setObjectName("h2")
        cookies_card.layout.addWidget(ctitle)
        self.vk_cookies_label = QLabel("Cookies VK: не заданы")
        self.vk_cookies_label.setWordWrap(True)
        cookies_card.layout.addWidget(self.vk_cookies_label)
        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.vk_open_btn = QPushButton("Открыть VK")
        self.vk_firefox_btn = QPushButton("Взять cookies из Firefox")
        self.vk_paste_btn = QPushButton("Вставить cookies…")
        row1.addWidget(self.vk_open_btn)
        row1.addWidget(self.vk_firefox_btn)
        row1.addWidget(self.vk_paste_btn)
        row1.addStretch(1)
        cookies_card.layout.addLayout(row1)
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.vk_check_btn = QPushButton("Проверить cookies")
        self.vk_clear_btn = QPushButton("Удалить cookies")
        self.vk_clear_btn.setObjectName("danger")
        row2.addWidget(self.vk_check_btn)
        row2.addWidget(self.vk_clear_btn)
        row2.addStretch(1)
        cookies_card.layout.addLayout(row2)
        vk_hint = QLabel(
            "Если Firefox не используется: в браузере откройте vk.ru, экспортируйте cookies "
            "(Cookie-Editor → Export → Header String или JSON) и вставьте сюда."
        )
        vk_hint.setObjectName("small")
        vk_hint.setWordWrap(True)
        cookies_card.layout.addWidget(vk_hint)
        box.addWidget(cookies_card)

        link_card = Card()
        ltitle = QLabel("Звонок")
        ltitle.setObjectName("h2")
        link_card.layout.addWidget(ltitle)
        self.vk_manual_check = QCheckBox("Использовать ссылку на звонок вручную")
        link_card.layout.addWidget(self.vk_manual_check)
        self.vk_manual_edit = QLineEdit()
        self.vk_manual_edit.setPlaceholderText("https://vk.ru/call/join/…")
        link_card.layout.addWidget(self.vk_manual_edit)
        link_hint = QLabel(
            "Без галочки при подключении приложение отправит боту /connect и дождётся ссылки. "
            "Галочка — если ссылку вы получили в чате сами (/link у бота)."
        )
        link_hint.setObjectName("small")
        link_hint.setWordWrap(True)
        link_card.layout.addWidget(link_hint)
        box.addWidget(link_card)

        connect_row = QHBoxLayout()
        self.vk_connect_btn = QPushButton("Подключить VK-туннель")
        self.vk_connect_btn.setObjectName("primary")
        self.vk_connect_btn.setMinimumHeight(40)
        connect_row.addWidget(self.vk_connect_btn)
        connect_row.addStretch(1)
        box.addLayout(connect_row)
        self.vk_status_label = QLabel("Джойнер не запущен")
        self.vk_status_label.setObjectName("muted")
        self.vk_status_label.setWordWrap(True)
        box.addWidget(self.vk_status_label)
        box.addStretch(1)
        return page

    # ------------------------------------------------------------------ #
    def _build_settings_page(self) -> QWidget:
        page, box = self._scroll_page()
        title = QLabel("Настройки")
        title.setObjectName("h1")
        box.addWidget(title)

        card = Card()
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft)

        self.mixed_spin = QSpinBox()
        self.mixed_spin.setRange(1024, 65535)
        form.addRow(self._form_label("Порт локального прокси (SOCKS5/HTTP)"), self.mixed_spin)

        self.controller_spin = QSpinBox()
        self.controller_spin.setRange(1024, 65535)
        form.addRow(self._form_label("Порт API управления mihomo"), self.controller_spin)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("rule — по правилам", "rule")
        self.mode_combo.addItem("global — всё через выбранный сервер", "global")
        form.addRow(self._form_label("Режим"), self.mode_combo)

        self.log_combo = QComboBox()
        for level in ("info", "debug", "warning", "error", "silent"):
            self.log_combo.addItem(level, level)
        form.addRow(self._form_label("Уровень логов ядра"), self.log_combo)

        self.exclude_edit = QLineEdit()
        form.addRow(self._form_label("Исключения из туннеля"), self.exclude_edit)

        self.geoip_check = QCheckBox("Российские IP (GEOIP,RU) — напрямую")
        form.addRow("", self.geoip_check)

        self.tray_check = QCheckBox("Сворачивать в трей при закрытии окна")
        form.addRow("", self.tray_check)

        self.autostart_check = QCheckBox("Запускать при входе в систему (автозапуск)")
        form.addRow("", self.autostart_check)

        self.auto_connect_check = QCheckBox("Автоматически подключаться при запуске приложения")
        form.addRow("", self.auto_connect_check)

        self.allow_lan_check = QCheckBox(
            "Разрешить подключение других устройств через прокси (локальная сеть)"
        )
        form.addRow("", self.allow_lan_check)
        self.allow_lan_hint = QLabel(
            "Прокси будет слушать все интерфейсы (0.0.0.0:<порт>) без пароля — любое "
            "устройство в вашей сети сможет через него ходить в интернет. API управления "
            "mihomo остаётся только на 127.0.0.1."
        )
        self.allow_lan_hint.setObjectName("small")
        self.allow_lan_hint.setWordWrap(True)
        form.addRow("", self.allow_lan_hint)

        card.layout.addLayout(form)
        box.addWidget(card)

        save_row = QHBoxLayout()
        self.settings_save_btn = QPushButton("Сохранить и применить")
        self.settings_save_btn.setObjectName("primary")
        save_row.addWidget(self.settings_save_btn)
        save_row.addStretch(1)
        box.addLayout(save_row)

        info_card = Card()
        note = QLabel(
            "По умолчанию прокси-сервер доступен только на 127.0.0.1: allow-lan выключен, "
            "а остальные входящие порты из профиля удаляются при запуске ядра. Пункт "
            "«Разрешить подключение других устройств…» включает allow-lan и открывает "
            "прокси в локальной сети. Автозапуск создаёт "
            "~/.config/autostart/astral-linux.desktop."
        )
        note.setObjectName("small")
        note.setWordWrap(True)
        info_card.layout.addWidget(note)
        paths = QLabel(
            "Настройки: {}\nПрофили: {}\nЯдро: {}".format(
                util.config_dir(), util.profiles_dir(), util.mihomo_home()
            )
        )
        paths.setObjectName("small")
        paths.setWordWrap(True)
        paths.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info_card.layout.addWidget(paths)
        box.addWidget(info_card)
        box.addStretch(1)
        return page

    @staticmethod
    def _form_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("muted")
        return label

    # ------------------------------------------------------------------ #
    def _build_logs_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("Логи")
        title.setObjectName("h1")
        header.addWidget(title)
        header.addStretch(1)
        self.clear_log_btn = QPushButton("Очистить")
        header.addWidget(self.clear_log_btn)
        outer.addLayout(header)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(2500)
        self.log_view.setStyleSheet(
            "QPlainTextEdit { font-family: 'DejaVu Sans Mono', 'JetBrains Mono', monospace; "
            "font-size: 12px; background: #0a0e13; color: #c7d2de; }"
        )
        outer.addWidget(self.log_view, 1)
        return page

    # ================================================================== #
    # Сигналы
    # ================================================================== #
    def _wire(self) -> None:
        self.power.clicked.connect(self._on_power)
        self.copy_btn.clicked.connect(self._copy_endpoint)
        self.probe_btn.clicked.connect(self._on_probe_clicked)
        self.server_combo.activated.connect(self._on_server_chosen)
        self.add_chip_btn.clicked.connect(lambda: self._show_page(1))
        self.add_profile_btn.clicked.connect(self._open_add_menu)
        self.settings_save_btn.clicked.connect(self._save_settings)
        self.autostart_check.clicked.connect(self._on_autostart_toggled)
        self.clear_log_btn.clicked.connect(lambda: self.log_view.clear())

        self.vk_open_btn.clicked.connect(self._vk_open)
        self.vk_firefox_btn.clicked.connect(self.c.import_cookies_from_firefox)
        self.vk_paste_btn.clicked.connect(self._vk_paste)
        self.vk_check_btn.clicked.connect(self.c.check_cookies_async)
        self.vk_clear_btn.clicked.connect(self.c.clear_cookies)
        self.vk_connect_btn.clicked.connect(self._vk_connect)
        self.vk_manual_check.toggled.connect(self._vk_manual_toggled)
        self.vk_manual_edit.editingFinished.connect(self._vk_manual_saved)

        self.c.stateChanged.connect(self._on_state)
        self.c.profilesChanged.connect(self._rebuild_profiles)
        self.c.profilesChanged.connect(self._rebuild_chips)
        self.c.profilesChanged.connect(self._refresh_vk_labels)
        self.c.logMessage.connect(self._append_log)
        self.c.joinerStatus.connect(self._on_joiner_status)
        self.c.vkCookiesChanged.connect(self._on_vk_cookies)
        self.c.captchaUrl.connect(self._on_captcha)
        self.c.probeFinished.connect(self._on_probe_finished)
        self.c.proxiesUpdated.connect(self._refresh_server_combo)

    # ================================================================== #
    # Трей
    # ================================================================== #
    def _build_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(make_icon(), self)
        tray.setToolTip("Астрал")
        menu = QMenu(self)
        show_action = QAction("Показать окно", self)
        show_action.triggered.connect(self._show_from_tray)
        menu.addAction(show_action)
        self._tray_toggle = QAction("Подключить", self)
        self._tray_toggle.triggered.connect(self.c.toggle)
        menu.addAction(self._tray_toggle)
        menu.addSeparator()
        quit_action = QAction("Выход", self)
        quit_action.triggered.connect(self._quit)
        menu.addAction(quit_action)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit(self) -> None:
        self._force_quit = True
        self.c.shutdown()
        QApplication.quit()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if (
            not self._force_quit
            and self._tray is not None
            and self.c.settings.get("minimize_to_tray", True)
        ):
            self.hide()
            event.ignore()
            return
        self.c.shutdown()
        event.accept()

    # ================================================================== #
    # Обновление состояния
    # ================================================================== #
    def _on_state(self) -> None:
        state = self.c.state
        port = self.c.settings.get("mixed_port")
        power_state = {
            "idle": "off",
            "connecting": "connecting",
            "connected": "connected",
            "disconnecting": "connecting",
            "error": "error",
        }.get(state, "off")
        self.power.set_state(power_state)
        self.power.set_enabled(state in ("idle", "connected", "error"))

        profile = self.c.store.get(self.c.active_id)
        profile_name = profile.name if profile else "—"

        if state == "connected":
            self.status_title.setText("Защищено")
            self.status_title.setStyleSheet(f"color: {theme.GREEN};")
            server = self.c.selected_proxy or ""
            sub = profile_name + (f" · {server}" if server else "")
            self.status_sub.setText(sub)
            self.status_sub.setStyleSheet("")
            host = self._proxy_host()
            self.top_pill.set_tone("ok", f"прокси {host}:{port}")
        elif state == "connecting":
            self.status_title.setText("Подключение…")
            self.status_title.setStyleSheet(f"color: {theme.CYAN};")
            self.status_sub.setText(self.c.phase or "Ждите…")
            self.status_sub.setStyleSheet("")
            self.top_pill.set_tone("warn", "подключение…")
        elif state == "disconnecting":
            self.status_title.setText("Отключение…")
            self.status_title.setStyleSheet(f"color: {theme.CYAN};")
            self.status_sub.setText(self.c.phase or "")
            self.top_pill.set_tone("warn", "отключение…")
        elif state == "error":
            self.status_title.setText("Ошибка")
            self.status_title.setStyleSheet(f"color: {theme.RED};")
            self.status_sub.setText(self.c.error or "Неизвестная ошибка")
            self.status_sub.setStyleSheet(f"color: {theme.RED};")
            self.top_pill.set_tone("err", "прокси выключен")
        else:
            self.status_title.setText("Отключено")
            self.status_title.setStyleSheet("")
            self.status_sub.setText("Локальный прокси выключен")
            self.status_sub.setStyleSheet("")
            self.top_pill.set_tone("muted", "прокси выключен")

        allow_lan = bool(self.c.settings.get("allow_lan", False))
        host = self._proxy_host()
        endpoint = f"SOCKS5 {host}:{port}  |  HTTP {host}:{port}"
        self.endpoint_label.setText(endpoint)
        if allow_lan:
            self.endpoint_title.setText("Прокси для этого ПК и локальной сети")
            self.endpoint_hint.setText(
                "Доступ из локальной сети включён: на других устройствах укажите "
                f"SOCKS5/HTTP {host}:{port} (без пароля)."
            )
        else:
            self.endpoint_title.setText("Локальный прокси (только этот ПК)")
            self.endpoint_hint.setText(
                "Укажите этот SOCKS5/HTTP-прокси в браузере или системных настройках сети. "
                "Доступ из локальной сети отключён: прокси слушает только 127.0.0.1."
            )

        self.timer_label.setText("")
        self._tick()
        self._refresh_server_combo()
        self._rebuild_chips()
        self._refresh_vk_labels()
        if self._tray_toggle is not None:
            self._tray_toggle.setText("Отключить" if state == "connected" else "Подключить")
        if self._tray is not None:
            self._tray.setToolTip(
                "Астрал — защищено" if state == "connected" else f"Астрал — {self.status_title.text()}"
            )

    def _tick(self) -> None:
        if self.c.state == "connected" and self.c.started_at:
            total = max(0, int(time.time() - self.c.started_at))
            hours, rest = divmod(total, 3600)
            minutes, seconds = divmod(rest, 60)
            if hours:
                self.timer_label.setText(f"{hours:02d}:{minutes:02d}:{seconds:02d}")
            else:
                self.timer_label.setText(f"{minutes:02d}:{seconds:02d}")
        elif self.timer_label.text():
            self.timer_label.setText("")

    # ================================================================== #
    # Главная: кнопка, серверы, копирование
    # ================================================================== #
    def _on_power(self) -> None:
        state = self.c.state
        if state == "connected":
            self.c.disconnect()
        elif state in ("idle", "error"):
            self.c.connect()

    def _proxy_host(self) -> str:
        if self.c.settings.get("allow_lan", False):
            return util.local_ip()
        return util.LOCAL_HOST

    def _copy_endpoint(self) -> None:
        port = self.c.settings.get("mixed_port")
        text = f"{self._proxy_host()}:{port}"
        QApplication.clipboard().setText(text)
        self._append_log("app", f"Адрес прокси скопирован: {text}")

    def _refresh_server_combo(self) -> None:
        info = self.c.runtime_info
        self.server_combo.blockSignals(True)
        self.server_combo.clear()
        enabled = self.c.state == "connected" and info is not None and bool(info.main_group)
        self.server_combo.setEnabled(enabled)
        self.probe_btn.setEnabled(enabled)
        if enabled and info is not None:
            group = next((g for g in info.groups if g.get("name") == info.main_group), None)
            members = group.get("proxies", []) if group else []
            group_names = {g.get("name") for g in info.groups}
            current = self.c.selected_proxy
            if not current and self.c.api is not None and info.main_group:
                try:
                    current = self.c.api.group_now(info.main_group)
                except Exception:
                    current = ""
            for member in members:
                member = str(member)
                if member in ("DIRECT", "REJECT", "PASS"):
                    continue
                label = "Авто (AUTO)" if member in group_names else member
                self.server_combo.addItem(label, member)
                delay = self._probe_results.get(member)
                if delay is not None:
                    self.server_combo.setItemText(
                        self.server_combo.count() - 1,
                        f"{label} — {'недоступен' if delay <= 0 else str(delay) + ' мс'}",
                    )
            index = self.server_combo.findData(current)
            if index >= 0:
                self.server_combo.setCurrentIndex(index)
        self.server_combo.blockSignals(False)

    def _on_server_chosen(self, index: int) -> None:
        name = self.server_combo.itemData(index)
        if name:
            self.probe_label.setText("Выбираю сервер…")
            self.c.select_proxy(str(name))

    def _on_probe_clicked(self) -> None:
        if self.c.state != "connected":
            return
        self.probe_label.setText("Проверяю серверы…")
        self.c.probe_proxies()

    def _on_probe_finished(self, results: dict) -> None:
        self._probe_results = dict(results or {})
        if not results:
            self.probe_label.setText("Нет доступных серверов для проверки")
            return
        parts = []
        for name, delay in results.items():
            parts.append(f"{name}: {'недоступен' if delay <= 0 else str(delay) + ' мс'}")
        self.probe_label.setText("  ·  ".join(parts))
        self._refresh_server_combo()

    # ================================================================== #
    # Профили
    # ================================================================== #
    def _rebuild_profiles(self) -> None:
        while self.profiles_box.count():
            item = self.profiles_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        profiles = self.c.store.all()
        if not profiles:
            empty = QLabel("Профилей пока нет. Нажмите «Добавить».")
            empty.setObjectName("muted")
            self.profiles_box.addWidget(empty)
            return
        for profile in profiles:
            self.profiles_box.addWidget(self._profile_card(profile))

    def _profile_card(self, profile: Profile) -> QWidget:
        card = Card()
        top = QHBoxLayout()
        name = QLabel(profile.name)
        name.setObjectName("h2")
        top.addWidget(name)
        if profile.id == self.c.active_id:
            pill = QLabel("активен")
            pill.setObjectName("pill")
            top.addWidget(pill)
        top.addStretch(1)
        kind = QLabel(profile.kind_title)
        kind.setObjectName("small")
        top.addWidget(kind)
        card.layout.addLayout(top)

        types = ", ".join(profile.proxy_types) if profile.proxy_types else "—"
        meta_text = f"Серверов: {profile.proxies_count} · типы: {types}"
        if profile.kind == "vk" and profile.source:
            meta_text += " · ссылка сохранена"
        meta = QLabel(meta_text)
        meta.setObjectName("small")
        meta.setWordWrap(True)
        card.layout.addWidget(meta)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        active_connected = self.c.state == "connected" and self.c.active_id == profile.id
        connect_btn = QPushButton(
            "Отключить" if active_connected else ("Подключить" if profile.kind != "vk" else "Подключить VK")
        )
        if not active_connected:
            connect_btn.setObjectName("primary")
        connect_btn.clicked.connect(lambda _=False, p=profile: self._profile_connect(p))
        buttons.addWidget(connect_btn)

        if profile.kind != "vk":
            update_btn = QPushButton("Обновить")
            update_btn.clicked.connect(lambda _=False, p=profile: self._profile_update(p))
            buttons.addWidget(update_btn)
        delete_btn = QPushButton("Удалить")
        delete_btn.setObjectName("danger")
        delete_btn.clicked.connect(lambda _=False, p=profile: self._profile_delete(p))
        buttons.addWidget(delete_btn)
        buttons.addStretch(1)
        card.layout.addLayout(buttons)
        return card

    def _profile_connect(self, profile: Profile) -> None:
        if self.c.state == "connected" and self.c.active_id == profile.id:
            self.c.disconnect()
        else:
            self.c.connect(profile.id)

    def _profile_update(self, profile: Profile) -> None:
        self._append_log("app", f"Обновляю профиль «{profile.name}»…")

        def done(_result) -> None:
            self._append_log("app", f"Профиль «{profile.name}» обновлён")
            self._rebuild_profiles()
            self._rebuild_chips()
            if self.c.state == "connected" and self.c.active_id == profile.id:
                self._append_log("app", "Переподключите профиль, чтобы применить изменения")

        def failed(message: str) -> None:
            self._append_log("app", f"Не удалось обновить «{profile.name}»: {message}")
            QMessageBox.warning(self, "Астрал", f"Не удалось обновить профиль:\n{message}")

        self.c._run_task(lambda: self.c.store.update(profile.id), done, failed)

    def _profile_delete(self, profile: Profile) -> None:
        answer = QMessageBox.question(
            self,
            "Удалить профиль?",
            f"Удалить профиль «{profile.name}»?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        if self.c.state == "connected" and self.c.active_id == profile.id:
            self.c.disconnect()
        self.c.store.delete(profile.id)
        if self.c.settings.get("active_profile") == profile.id:
            self.c.settings.set("active_profile", "")
            self.c.settings.save()
            self.c.active_id = ""
        self._rebuild_profiles()
        self._rebuild_chips()
        self.c.profilesChanged.emit()

    def _open_add_menu(self) -> None:
        menu = QMenu(self)
        sub_action = menu.addAction("Подписка по ссылке…")
        file_action = menu.addAction("Из файла…")
        vk_action = menu.addAction("VK-туннель")
        chosen = menu.exec_(self.add_profile_btn.mapToGlobal(self.add_profile_btn.rect().bottomLeft()))
        if chosen is None:
            return
        if chosen == sub_action:
            self._add_subscription()
        elif chosen == file_action:
            self._add_file()
        elif chosen == vk_action:
            self.c.store.ensure_vk_profile()
            self.c.profilesChanged.emit()
            self._show_page(2)

    def _add_subscription(self) -> None:
        url, ok = QInputDialog.getText(
            self, "Новая подписка", "Ссылка на подписку (3x-ui /sub или /clash):"
        )
        url = url.strip()
        if not ok or not url:
            return
        name, ok = QInputDialog.getText(
            self, "Новая подписка", "Название профиля:", text="Подписка"
        )
        if not ok:
            return
        name = name.strip() or "Подписка"
        self._append_log("app", f"Загружаю подписку «{name}»…")

        def done(profile: Profile) -> None:
            self._append_log(
                "app", f"Подписка «{profile.name}» добавлена: серверов {profile.proxies_count}"
            )
            self.c.profilesChanged.emit()

        def failed(message: str) -> None:
            self._append_log("app", f"Подписка не добавлена: {message}")
            QMessageBox.warning(self, "Астрал", f"Не удалось добавить подписку:\n{message}")

        self.c._run_task(lambda: self.c.store.add_subscription(name, url), done, failed)

    def _add_file(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "Выберите файл профиля", str(Path.home()), "Clash/подписка (*.yaml *.yml *.txt);;Все файлы (*)"
        )
        if not path:
            return
        self._append_log("app", f"Читаю профиль из файла {path}…")

        def done(profile: Profile) -> None:
            self._append_log("app", f"Профиль «{profile.name}» добавлен: серверов {profile.proxies_count}")
            self.c.profilesChanged.emit()

        def failed(message: str) -> None:
            self._append_log("app", f"Файл не добавлен: {message}")
            QMessageBox.warning(self, "Астрал", f"Не удалось добавить профиль:\n{message}")

        self.c._run_task(lambda: self.c.store.add_file(path), done, failed)

    def _rebuild_chips(self) -> None:
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        profiles = self.c.store.all()
        for profile in profiles:
            chip = Chip(profile.name)
            chip.setChecked(profile.id == self.c.active_id)
            chip.clicked.connect(lambda _=False, pid=profile.id: self._on_chip(pid))
            self.chips_layout.addWidget(chip)
        self.chips_layout.addStretch(1)

    def _on_chip(self, profile_id: str) -> None:
        if self.c.state == "connected":
            if self.c.active_id != profile_id:
                self.c.connect(profile_id)
            else:
                self._rebuild_chips()
            return
        if self.c.state in ("connecting", "disconnecting"):
            self._rebuild_chips()
            return
        self.c.active_id = profile_id
        self.c.settings.set("active_profile", profile_id)
        self.c.settings.save()
        self._on_state()
        self._rebuild_profiles()

    # ================================================================== #
    # VK-туннель
    # ================================================================== #
    def _vk_open(self) -> None:
        QDesktopServices.openUrl(QUrl(util.VK_LOGIN_URL))
        self._append_log(
            "app", "Открыт vk.ru в браузере. Войдите в аккаунт, затем нажмите «Взять cookies из Firefox»."
        )

    def _vk_paste(self) -> None:
        text, ok = QInputDialog.getMultiLineText(
            self,
            "Cookies VK",
            "Вставьте cookies (Header String или JSON из Cookie-Editor):",
            "",
        )
        if ok and text.strip():
            self.c.set_cookies_text(text)

    def _vk_connect(self) -> None:
        profile = self.c.store.ensure_vk_profile()
        if self.c.state == "connected" and self.c.active_id == profile.id:
            self.c.disconnect()
        else:
            self.c.connect(profile.id)

    def _vk_manual_toggled(self, checked: bool) -> None:
        self.c.settings.set("vk_use_manual_link", bool(checked))
        self.c.settings.save()
        self.vk_manual_edit.setEnabled(bool(checked))

    def _vk_manual_saved(self) -> None:
        self.c.settings.set("vk_manual_link", self.vk_manual_edit.text().strip())
        self.c.settings.save()

    def _refresh_vk_labels(self) -> None:
        has_cookies = bool(str(self.c.settings.get("vk_cookies", "") or "").strip())
        if has_cookies:
            self.vk_cookies_label.setText("Cookies VK: получены ✓")
            self.vk_cookies_label.setStyleSheet(f"color: {theme.GREEN};")
        else:
            self.vk_cookies_label.setText("Cookies VK: не заданы")
            self.vk_cookies_label.setStyleSheet(f"color: {theme.MUTED};")
        self.vk_clear_btn.setEnabled(has_cookies)
        self.vk_check_btn.setEnabled(has_cookies)

        active_vk = self.c.state == "connected" and self.c.active_id == VK_PROFILE_ID
        self.vk_connect_btn.setText("Отключить VK-туннель" if active_vk else "Подключить VK-туннель")
        self.vk_connect_btn.setEnabled(self.c.state not in ("connecting", "disconnecting"))

    def _on_vk_cookies(self, ok: bool, message: str) -> None:
        self._refresh_vk_labels()
        self._append_log("app", f"Cookies VK: {message}")
        if not ok and message:
            QMessageBox.warning(self, "Астрал", message)

    def _on_joiner_status(self, status: str, detail: str) -> None:
        text = {
            "READY": "Джойнер готов",
            "CONNECTING": "Подключаюсь к звонку…",
            "TUNNEL_CONNECTED": "Туннель подключён ✓",
            "TUNNEL_LOST": "Туннель потерян, переподключаюсь…",
            "CAPTCHA": f"Нужна капча VK: {detail}",
            "ERROR": f"Ошибка джойнера: {detail}",
        }.get(status, f"{status} {detail}".strip())
        self.vk_status_label.setText(text)
        color = {
            "TUNNEL_CONNECTED": theme.GREEN,
            "ERROR": theme.RED,
            "CAPTCHA": theme.AMBER,
        }.get(status, theme.MUTED)
        self.vk_status_label.setStyleSheet(f"color: {color};")

    def _on_captcha(self, url: str) -> None:
        if url.startswith("http"):
            QDesktopServices.openUrl(QUrl(url))
        self._append_log("app", f"Откройте капчу VK: {url}")

    # ================================================================== #
    # Настройки
    # ================================================================== #
    def _load_settings_into_form(self) -> None:
        s = self.c.settings
        self.mixed_spin.setValue(clamp_port(s.get("mixed_port"), util.DEFAULT_MIXED_PORT))
        self.controller_spin.setValue(
            clamp_port(s.get("controller_port"), util.DEFAULT_CONTROLLER_PORT)
        )
        mode_index = self.mode_combo.findData(s.get("mode", "rule"))
        self.mode_combo.setCurrentIndex(max(0, mode_index))
        level_index = self.log_combo.findData(s.get("log_level", "info"))
        self.log_combo.setCurrentIndex(max(0, level_index))
        self.exclude_edit.setText(str(s.get("exclude_patterns", "")))
        self.geoip_check.setChecked(bool(s.get("geoip_enabled", True)))
        self.tray_check.setChecked(bool(s.get("minimize_to_tray", True)))
        self.autostart_check.setChecked(autostart.is_enabled())
        self.auto_connect_check.setChecked(bool(s.get("auto_connect", False)))
        self.allow_lan_check.setChecked(bool(s.get("allow_lan", False)))
        self.vk_manual_check.setChecked(bool(s.get("vk_use_manual_link", False)))
        self.vk_manual_edit.setText(str(s.get("vk_manual_link", "") or ""))
        self.vk_manual_edit.setEnabled(self.vk_manual_check.isChecked())

    def _on_autostart_toggled(self, checked: bool) -> None:
        if checked:
            self.auto_connect_check.setChecked(True)

    def _save_settings(self) -> None:
        s = self.c.settings
        mixed = clamp_port(self.mixed_spin.value(), util.DEFAULT_MIXED_PORT)
        controller = clamp_port(self.controller_spin.value(), util.DEFAULT_CONTROLLER_PORT)
        if mixed == controller:
            QMessageBox.warning(
                self, "Астрал", "Порты локального прокси и API управления должны различаться."
            )
            return
        allow_lan = self.allow_lan_check.isChecked()
        if allow_lan and not bool(s.get("allow_lan", False)):
            answer = QMessageBox.warning(
                self,
                "Астрал",
                "Прокси станет доступен всем устройствам в локальной сети без пароля — "
                "любой в сети сможет использовать ваше подключение.\n\nВключить?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self.allow_lan_check.setChecked(False)
                allow_lan = False
        s.set("mixed_port", mixed)
        s.set("controller_port", controller)
        s.set("mode", self.mode_combo.currentData() or "rule")
        s.set("log_level", self.log_combo.currentData() or "info")
        s.set("exclude_patterns", self.exclude_edit.text().strip())
        s.set("geoip_enabled", self.geoip_check.isChecked())
        s.set("minimize_to_tray", self.tray_check.isChecked())
        s.set("auto_connect", self.auto_connect_check.isChecked())
        s.set("allow_lan", allow_lan)
        want_autostart = self.autostart_check.isChecked()
        try:
            autostart.sync(want_autostart)
        except OSError as exc:
            QMessageBox.warning(self, "Астрал", f"Не удалось изменить автозапуск:\n{exc}")
            want_autostart = autostart.is_enabled()
            self.autostart_check.setChecked(want_autostart)
        s.set("autostart", want_autostart)
        s.save()
        self._append_log("app", "Настройки сохранены")
        self._on_state()
        if self.c.state == "connected":
            self._append_log("app", "Перезапускаю ядро с новыми настройками…")
            self.c.apply_settings()

    # ================================================================== #
    # Логи
    # ================================================================== #
    def _append_log(self, source: str, text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        for line in str(text).splitlines() or [""]:
            self.log_view.appendPlainText(f"[{stamp}] {source}: {line}")
