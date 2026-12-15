# Чек-лист проверки на Linux Mint / Ubuntu (amd64)

Выполнить на реальной машине/ВМ с Linux; на машине разработки (Windows) эти
пункты проверить нельзя.

## 1. Установка

```bash
sudo apt install ./astral-linux_0.2.0_amd64.deb
# или
tar -xzf astral-linux-0.2.0-amd64.tar.gz
cd astral-linux-0.2.0-amd64 && ./install.sh --user
```

Ожидается: команда `astral` в PATH, пункт меню «Астрал».

## 2. Запуск GUI

```bash
astral
```

Ожидается: тёмное окно, 5 вкладок (Главная/Профили/VK-туннель/Настройки/Логи),
значок в трее. Закрытие окна сворачивает в трей; выход — через меню трея.

## 3. Ядро и локальный прокси

```bash
cd <repo>/astral-linux
python3 -m unittest discover -s tests -v
python3 tests/e2e_core.py
```

Ожидается: юнит-тесты OK; `E2E OK` (mihomo слушает mixed-port, HTTP и SOCKS5
отвечают, `allow-lan=false`).

В GUI: добавить подписку, подключить профиль, проверить:

```bash
curl -x socks5h://127.0.0.1:7890 https://api.ipify.org
curl -x http://127.0.0.1:7890 https://api.ipify.org
ss -ltnp | grep -E '7890|9090'      # слушают 127.0.0.1, не 0.0.0.0
```

## 4. VK-туннель (нужен аккаунт VK)

1. Открыть VK в Firefox, войти в аккаунт (и подписаться на lazar).
2. «Взять cookies из Firefox» → «Cookies VK: получены ✓».
3. «Подключить VK-туннель» → дождаться «Туннель подключён ✓» и «Защищено».
4. `curl -x socks5h://127.0.0.1:7890 https://api.ipify.org` — IP звонка VK.
5. Отключить — ядро и джойнер завершаются (`pgrep -a mihomo`, `pgrep -a astral-relay` пусто).

## 5. Если что-то не так

- Логи: вкладка «Логи» и `journalctl --user` (не используется) — всё в GUI.
- `~/.config/astral-linux/settings.json`, `~/.config/astral-linux/profiles/`,
  `~/.local/share/astral-linux/runtime/config.yaml` (рабочий конфиг ядра),
  `~/.local/share/astral-linux/mihomo/` (данные ядра, geoip.metadb).
- Проверить бинари: `file /opt/astral-linux/bin/mihomo` → ELF 64-bit LSB
  executable, x86-64.
