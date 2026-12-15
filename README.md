# Астрал для Linux Mint / Ubuntu

Десктоп-порт приложения **«Астрал»** (форк Clash Meta for Android) — локальный
**прокси-сервер SOCKS5/HTTP** на `127.0.0.1` с профилями подписок и VK-туннелем.

- Ядро — **mihomo** (Clash Meta), собран под `linux/amd64` (`bin/mihomo`).
- VK-туннель — headless-джойнер **whitelist-bypass** (`bin/astral-relay`),
  который поднимает локальный SOCKS5 на `127.0.0.1:10808`, а mihomo ходит в него
  как в обычный прокси.
- Интерфейс — Python 3 + PyQt5 (тёмная тема, круглая кнопка подключения, трей,
  профили, выбор и проверка серверов, VK-туннель, логи).
- **Прокси-сервер работает только для этого ПК:** `allow-lan: false`,
  `bind-address: 127.0.0.1`, остальные входящие порты из профиля удаляются.
  VPN/TUN-режима нет — приложения ходят через прокси явно.

## Требования

- Linux Mint 21/22 или Ubuntu 22.04/24.04, архитектура **amd64**.
- `python3` (3.8+), `python3-pyqt5`, `python3-yaml`:
  ```bash
  sudo apt-get install -y python3-pyqt5 python3-yaml
  ```
  Установщик попробует доставить их сам (если есть `apt-get`; можно запретить
  переменной `ASTRAL_NO_APT=1`).
- Графическая сессия (X11/XWayland) и системный трей — по желанию.
- Для AppImage системные `python3-pyqt5`/`python3-yaml` не нужны — Python и
  зависимости уже внутри; нужен только FUSE (см. «Вариант 3» ниже).

## Установка

### Вариант 1: .deb (рекомендуется)

```bash
sudo apt install ./astral-linux_0.2.0_amd64.deb
```

Появятся команда `astral` и пункт меню «Астрал». Файлы ставятся в
`/usr/lib/astral-linux`, бинарь-ссылка — `/usr/bin/astral`. Удаление:
`sudo apt remove astral-linux`.

### Вариант 2: tar.gz

```bash
tar -xzf astral-linux-0.2.0-amd64.tar.gz
cd astral-linux-0.2.0-amd64
./install.sh            # в /opt (через sudo) или в ~/.local (без root)
# ./install.sh --user   # принудительно в ~/.local/opt/astral-linux
# ./install.sh --system # принудительно в /opt/astral-linux
```

Запуск: `astral` или «Астрал» в меню приложений. Удаление:
`./uninstall.sh` (или `./uninstall.sh --user` / `--system`).
Настройки и профили при удалении сохраняются.

Запуск без установки (из распакованного архива):
```bash
./bin/astral
```

### Вариант 3: AppImage (без установки)

Готовый файл —
[Astral-0.2.0-x86_64.AppImage](https://github.com/Babloved/astral-linux/releases/download/v0.2.0/Astral-0.2.0-x86_64.AppImage)
(см. [Releases](https://github.com/Babloved/astral-linux/releases/tag/v0.2.0)).
Внутри уже есть Python 3.11, PyQt5, PyYAML, `mihomo`, `astral-relay` и
`geoip.metadb` — ставить Python и системные пакеты не нужно.

```bash
chmod +x Astral-0.2.0-x86_64.AppImage
./Astral-0.2.0-x86_64.AppImage
```

Нужен FUSE: на Ubuntu 22.04 / Mint 21 — `sudo apt install libfuse2`
(на Ubuntu 24.04 пакет называется `libfuse2t64`). Если FUSE поставить нельзя,
запустите AppImage в режиме распаковки:
```bash
./Astral-0.2.0-x86_64.AppImage --appimage-extract-and-run
```

Проверить версию: `./Astral-0.2.0-x86_64.AppImage --version`.
Настройки и профили хранятся там же, в `~/.config/astral-linux`, и не
удаляются вместе с AppImage.

## Как пользоваться

1. Вкладка **«Профили» → «Добавить»**:
   - **Подписка по ссылке** — `/sub/…` или `/clash/…` от 3x-ui. Base64-список
     `vless://`, `trojan://`, `hysteria2://`, `tuic://`, `vmess://`, `ss://`
     конвертируется в Clash YAML; к правилам добавляются исключения RU и
     `GEOIP,RU,DIRECT`.
   - **Из файла** — готовый Clash/Mihomo YAML (или base64-список ссылок).
2. На главной выберите профиль (чипы внизу), нажмите круглую кнопку.
   - Пока горит «Подключение…», ядро запускается и проверяется API.
   - После подключения появится адрес: **SOCKS5 127.0.0.1:7890** и
     **HTTP 127.0.0.1:7890** (порт меняется в настройках).
3. Пропишите этот прокси в браузере (SwitchyOmega / FoxyProxy) или в
   системных настройках сети. Пример для терминала:
   ```bash
   export https_proxy=http://127.0.0.1:7890 http_proxy=http://127.0.0.1:7890
   curl https://api.ipify.org
   ```
4. **Сервер:** выпадающий список на главной — выбор сервера в основной группе
   профиля (обычно `ASTRAL`/`PROXY`, в Auto-профиле — `Авто (AUTO)`).
   Кнопка **«Проверить»** делает health-check всех серверов и показывает задержку.
5. **Настройки:** порт прокси, порт API, режим (`rule`/`global`), уровень логов,
   шаблоны исключений (например `*.ru, 192.168.*.*, *ozon*`), `GEOIP RU`,
   сворачивание в трей, **автозапуск при входе в систему** (создаёт
   `~/.config/autostart/astral-linux.desktop`, запуск идёт с `--minimized`),
   **автоматическое подключение при запуске приложения** и **разрешение
   подключения других устройств через прокси** (`allow-lan`, прокси начинает
   слушать все интерфейсы; по умолчанию выключено). После сохранения при
   подключённом ядре оно перезапускается.
6. **Логи:** строки ядра mihomo, джойнера и приложения (последние 2500).

## VK-туннель

Нужен аккаунт VK, подписанный на сообщество **lazar** (`vk.ru/club243555972`).
Бот в VK только выдаёт ссылку на звонок по команде `/connect`.

1. Вкладка **«VK-туннель» → «Открыть VK»** — в браузере (по умолчанию Firefox)
   войдите в аккаунт VK.
2. Нажмите **«Взять cookies из Firefox»**. Приложение читает `cookies.sqlite`
   последнего профиля Firefox (включая `-wal`), собирает cookies VK и проверяет
   их через `web_token`. Если Firefox не используется — **«Вставить cookies…»**
   (Header String или JSON из Cookie-Editor).
3. Нажмите **«Подключить VK-туннель»**. Без галочки «вручную» приложение:
   - получит `web_token` по cookies и подпишет аккаунт на lazar (`groups.join`);
   - отправит боту `/connect <id>` и дождётся ссылки
     `https://vk.ru/call/join/…` в истории сообщений (до 90 с);
   - запустит джойнер (`astral-relay --mode vk-headless-joiner`), дождётся
     `TUNNEL_CONNECTED`, сгенерирует профиль `WLB` (SOCKS5 127.0.0.1:10808);
   - запустит mihomo с этим профилем — локальный прокси `127.0.0.1:7890`
     начнёт работать через VK-звонок.
4. Галочка **«Использовать ссылку на звонок вручную»** — если ссылку вы
   получили в чате сами (`/link` у бота). Cookies всё равно нужны.
5. Если VK просит капчу, ссылка откроется в браузере; после прохождения
   джойнер продолжит сам.

Как и на Android: **один звонок = один клиент**, ссылка из бота живёт до
закрытия звонка, аккаунт светится звонками с IP вашего ПК.

## Как это работает

```
приложение/браузер на этом ПК
        │ SOCKS5 / HTTP  127.0.0.1:7890
        ▼
      mihomo (bin/mihomo) ──► профиль (VLESS/Reality, Hysteria2, TUIC, …)
        │
        └─(VK-профиль)──► SOCKS5 127.0.0.1:10808 ──► astral-relay ──► звонок VK
```

- `mixed-port: <порт>` (SOCKS5 + HTTP), `external-controller:
  127.0.0.1:<порт API>` + случайный `secret` (генерируется при первом запуске,
  лежит в `settings.json`).
- `allow-lan: false`, `bind-address: 127.0.0.1` по умолчанию; при включённой
  настройке «Разрешить подключение других устройств через прокси» —
  `allow-lan: true`, `bind-address: *`. Ключи `port`, `socks-port`,
  `http-port`, `redir-port`, `tproxy-port` и `listeners` из профиля удаляются.
  `external-controller` всегда остаётся на `127.0.0.1` с секретом.
- `geoip.metadb` из комплекта копируется в `~/.local/share/astral-linux/mihomo/`
  при первом запуске — правило `GEOIP,RU,DIRECT` работает без скачивания.
- Профиль `VK-туннель` пересоздаётся при каждом подключении (новая ссылка,
  новый звонок); его YAML лежит в `~/.config/astral-linux/profiles/`.
- DNS: как в Android-версии, `fake-ip`; системный DNS не меняется.

## Безопасность

- Cookies VK и `controller_secret` хранятся в
  `~/.config/astral-linux/settings.json` с правами `600`. Пароль VK приложение
  не получает и не хранит.
- По умолчанию прокси и API управления слушают только `127.0.0.1`. Пункт
  настроек «Разрешить подключение других устройств через прокси» включает
  `allow-lan` (прокси на всех интерфейсах, без пароля) — включайте только в
  доверенной сети; API управления mihomo всегда остаётся на `127.0.0.1` с
  секретом.
- Автозапуск создаёт `~/.config/autostart/astral-linux.desktop` (запуск с
  `--minimized`). При включённом автоподключении приложение само поднимает
  ядро и подключает активный профиль после входа в систему.
- При закрытии окна приложение по умолчанию сворачивается в трей; при выходе
  через меню трея/«Выход» ядро и джойнер останавливаются. `SIGTERM`/`Ctrl+C`
  также останавливают их.

## Ограничения

- **Нет TUN/VPN-режима** и раздельного туннелирования по приложениям — только
  прокси. Приложения без поддержки прокси (часть игр, системные утилиты) в
  туннель не попадут.
- VK-вход — через cookies из браузера (Firefox автоматически или вставка
  вручную), встроенного WebView-логина как на Android нет.
- Не поддерживаются профили с `proxy-providers`/относительными путями
  провайдеров, рассчитанные на другой `-d` (в профиле ищите абсолютные пути).
- Автообновлений приложения нет. Обновление — скачать новый `.deb`/архив/AppImage.
- GUI рассчитан на обычный десктоп Mint (Cinnamon) / Ubuntu (GNOME);
  Wayland-сессия работает через XWayland.

## Изменения

### 0.2.0

- Добавлены настройки автозапуска при входе в систему и автоматического
  подключения при запуске приложения (автозапуск создаёт XDG-файл
  `~/.config/autostart/astral-linux.desktop`, запуск с `--minimized`).
- Добавлена настройка «Разрешить подключение других устройств через прокси»:
  `allow-lan: true`, `bind-address: *`, прокси слушает все интерфейсы (API
  управления остаётся на `127.0.0.1`). На главной и в настройках показывается
  адрес в локальной сети; при включении выводится предупреждение о
  безопасности.
- Добавлены тесты на `allow_lan` и модуль автозапуска.

### 0.1.1

- Исправлена доставка результата фоновых задач в GUI: у `AsyncTask` метод
  `deliver()` теперь подключён к сигналу `finished`. Раньше добавление
  подписки/файла, обновление профиля, проверка серверов и работа с cookies
  выполнялись, но список профилей и ошибки не обновлялись в окне.
- Добавлен регрессионный тест `tests/test_async.py`.

### 0.1.0

- Первый выпуск для Linux: `.deb`, `tar.gz`, AppImage (Python 3.11 + PyQt5
  внутри), профили подписок, VK-туннель, локальный SOCKS5/HTTP-прокси.

## Исходники и сборка

```
astral-linux/
  src/astral_linux/        Python-код (GUI + логика)
    converter.py           подписки 3x-ui → Clash YAML (порт SubscriptionConverter.kt)
    rules.py               исключения/RU-правила (порт AstralRules.kt)
    runtime_config.py      сборка безопасного runtime-конфига mihomo
    core.py                запуск mihomo + REST API
    joiner.py              VK-джойнер (протокол AUTH/STATUS/RESOLVE)
    vk.py                  cookies Firefox, web_token, /connect у бота
    controller.py          состояние подключения для GUI
    ui/                    главное окно, виджеты, тема
  bin/mihomo               ядро, linux/amd64
  bin/astral-relay         VK-джойнер, linux/amd64
  share/geoip.metadb       база GeoIP
  share/astral.png         иконка
  packaging/               install.sh, uninstall.sh, launcher
  tools/package.py         сборка tar.gz и .deb
  .github/workflows/       сборка AppImage (GitHub Actions)
  tests/                   unittest + offscreen UI smoke
  dist/                    готовые пакеты
```

Пересобрать бинари (кросс-компиляция Go под Linux возможна с любой ОС):

```sh
# mihomo из astral/core/src/foss/golang/clash
cd astral/core/src/foss/golang/clash
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -tags with_gvisor -trimpath \
  -ldflags "-s -w -X github.com/metacubex/mihomo/constant.Version=v0.1.0-astral" \
  -o <...>/astral-linux/bin/mihomo .

# джойнер из .toolchain/wlb-src/relay
cd .toolchain/wlb-src/relay
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags "-s -w" \
  -o <...>/astral-linux/bin/astral-relay .
```

Сборка пакетов:

```sh
cd astral-linux
python3 tools/package.py
```

AppImage собирается в GitHub Actions (`.github/workflows/appimage.yml`):
workflow берёт `mihomo`/`astral-relay` из tar.gz-ассета релиза, кладёт внутрь
Python 3.11 (python-build-standalone) с PyQt5 и PyYAML, собирает
`Astral-<версия>-x86_64.AppImage` и прикрепляет его к релизу с обновлением
`SHA256SUMS.txt`. Локально на Windows AppImage не собрать — нужны
`mksquashfs`/`appimagetool` (есть в Ubuntu-раннере Actions).

Тесты:

```sh
python3 -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen python3 tests/ui_smoke.py dist/screenshots
```

## Проверка

Выполнено на машине разработки (Windows, Python 3.10, PyQt5 5.15):

- `python3 -m unittest discover -s tests` — 15/15 OK (правила, конвертер
  vless/trojan/hysteria2/tuic/ss/vmess, сборка runtime-конфига с проверкой
  `allow-lan`/`bind-address`, VK-профиль, хранилище, автозапуск).
- `tests/ui_smoke.py` с `QT_QPA_PLATFORM=offscreen` — окно строится, все 5
  страниц отрисованы (снимки в `dist/screenshots/linux-*.png`).
- Ядро mihomo запускается с конфигом, который строит `runtime_config.py`
  (проверено на Windows-сборке того же mihomo): API `version`/`proxies`,
  HTTP-прокси и SOCKS5 на локальном порту отвечают. См. `tests/e2e_core.py`.
- Linux-бинари проверены как ELF x86-64.
- `python3 tools/package.py` + `python3 tools/check_packages.py` — tar.gz и
  .deb собраны и разобраны: структура, права, симлинки, control/md5sums OK.
- `bash -n` для `install.sh`, `uninstall.sh`, `bin/astral` — синтаксис OK.

AppImage (x86_64) собирается и проверяется в GitHub Actions на ubuntu-22.04:
`Astral-0.2.0-x86_64.AppImage --version`, offscreen-запуск GUI (10 с без
падений), распаковка `--appimage-extract` и `mihomo -v` из комплекта.

Проверено на реальном Linux (Linux Mint 22 «Wilma», Cinnamon, Xorg, amd64):
скачанный из релиза `Astral-0.2.0-x86_64.AppImage` совпал по sha256; запуск
через FUSE (`--version` → «Астрал 0.2.0 (Linux)») и через
`--appimage-extract-and-run`; GUI открылось на дисплее (окно «Астрал 0.2.0 —
Астрал», трей, тёмная тема); `tests/e2e_core.py` с Python и бинарями из
AppImage — HTTP- и SOCKS5-прокси через mihomo отвечают (E2E OK).

На той же VM проверены новые функции 0.2.0 (AppImage, временный `ASTRAL_HOME`):
- в «Настройках» три новых пункта; включение автозапуска автоматически
  включает автоподключение; сохранение создаёт
  `~/.config/autostart/astral-linux.desktop` с `Exec=<AppImage> --minimized`
  (снятие галочки файл удаляет); главная показывает LAN-IP (`192.168.1.2:<порт>`);
  runtime-конфиг: `allow-lan: true`, `bind-address: '*'`,
  `external-controller: 127.0.0.1:<порт>`;
- запуск командой `Exec` из `.desktop` с `auto_connect: true` и `allow_lan: true`
  подключился сам: mihomo слушает `*:17890`, API — только `127.0.0.1:19090`
  (с секретом отвечает, по LAN-IP недоступен); HTTP- и SOCKS5-прокси через
  `192.168.1.2:17890` отвечают (200/204) с самой VM и с Windows-хоста.

**Ещё не проверено:** VK-туннель с живым аккаунтом и установка `.deb` на
реальном Linux (чек-лист — `tests/e2e_linux.md`). На машине разработки шла
Windows, WSL/Docker не запустились; Linux-ELF на ней выполнить нельзя, поэтому
формат/структура пакетов и shell-скрипты проверены статически
(`tools/check_packages.py`, `bash -n`).

## Лицензии

GPL-3.0 (производная Clash Meta for Android / mihomo), whitelist-bypass — MIT.
Подробности в `LICENSE`.
