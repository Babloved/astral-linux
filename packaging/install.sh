#!/bin/sh
# Установка Астрала для Linux Mint / Ubuntu (amd64).
#
#   ./install.sh            — в /opt (если root) или в ~/.local (если обычный пользователь)
#   ./install.sh --system   — в /opt/astral-linux (через sudo)
#   ./install.sh --user     — в ~/.local/opt/astral-linux
#
# Зависимости: python3 (>= 3.8), python3-pyqt5, python3-yaml.
set -eu

here="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
mode="auto"
for arg in "$@"; do
    case "$arg" in
        --system) mode="system" ;;
        --user) mode="user" ;;
        -y|--yes) : ;;
        -h|--help)
            sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            echo "Неизвестный аргумент: $arg" >&2
            exit 2
            ;;
    esac
done

if [ "$mode" = "auto" ]; then
    if [ "$(id -u)" -eq 0 ]; then mode="system"; else mode="user"; fi
fi

if [ "$mode" = "system" ] && [ "$(id -u)" -ne 0 ]; then
    if command -v sudo >/dev/null 2>&1; then
        exec sudo sh "$0" --system "$@"
    fi
    echo "Для установки в /opt нужны права root (sudo)." >&2
    exit 1
fi

if [ "$mode" = "system" ]; then
    prefix="/opt/astral-linux"
    apps="/usr/share/applications"
    icons="/usr/share/icons/hicolor"
    binlink="/usr/local/bin/astral"
    sudo_cmd=""
else
    prefix="$HOME/.local/opt/astral-linux"
    apps="$HOME/.local/share/applications"
    icons="$HOME/.local/share/icons/hicolor"
    binlink="$HOME/.local/bin/astral"
    sudo_cmd=""
fi
if [ "$(id -u)" -ne 0 ]; then
    if command -v sudo >/dev/null 2>&1; then apt_cmd="sudo apt-get"; else apt_cmd="apt-get"; fi
else
    apt_cmd="apt-get"
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "Не найден python3. Установите: sudo apt-get install -y python3" >&2
    exit 1
fi

deps_ok() {
    python3 - <<'PY' >/dev/null 2>&1
import yaml  # noqa: F401
import PyQt5  # noqa: F401
PY
}

if ! deps_ok; then
    echo "Не хватает python3-pyqt5 и/или python3-yaml. Пробую установить..."
    if [ -z "${ASTRAL_NO_APT:-}" ] && command -v apt-get >/dev/null 2>&1; then
        $apt_cmd install -y python3-pyqt5 python3-yaml || true
    fi
    if ! deps_ok; then
        echo "Установите зависимости вручную: sudo apt-get install -y python3-pyqt5 python3-yaml" >&2
        exit 1
    fi
fi

echo "Устанавливаю Астрал в $prefix ..."
$sudo_cmd mkdir -p "$prefix" "$apps" "$icons/256x256/apps" "$(dirname "$binlink")"
$sudo_cmd rm -rf "$prefix/bin" "$prefix/lib" "$prefix/share"
$sudo_cmd cp -a "$here/bin" "$here/lib" "$here/share" "$prefix/"
$sudo_cmd chmod 755 "$prefix/bin/astral" "$prefix/bin/mihomo" "$prefix/bin/astral-relay"

icon_tmp="$(mktemp --suffix=.png)"
if python3 - "$prefix/share/astral.png" "$icon_tmp" <<'PY' 2>/dev/null
import sys
src, dst = sys.argv[1], sys.argv[2]
from PIL import Image
Image.open(src).convert("RGBA").resize((256, 256), Image.LANCZOS).save(dst)
PY
then
    $sudo_cmd install -m 644 "$icon_tmp" "$icons/256x256/apps/astral-linux.png"
else
    $sudo_cmd install -m 644 "$prefix/share/astral.png" "$icons/256x256/apps/astral-linux.png"
fi
rm -f "$icon_tmp"

$sudo_cmd ln -sf "$prefix/bin/astral" "$binlink"

desktop="$apps/astral-linux.desktop"
tmp_desktop="$(mktemp)"
cat > "$tmp_desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Астрал
Name[en]=Astral
Comment=Локальный SOCKS5/HTTP прокси (mihomo) с VK-туннелем
Comment[en]=Local SOCKS5/HTTP proxy (mihomo) with a VK tunnel
Exec=$binlink
Icon=astral-linux
Terminal=false
Categories=Network;Utility;
StartupNotify=true
EOF
$sudo_cmd mv "$tmp_desktop" "$desktop"
$sudo_cmd chmod 644 "$desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    $sudo_cmd update-desktop-database "$apps" >/dev/null 2>&1 || true
fi

cat <<EOF

Готово: Астрал установлен в $prefix
Запуск:  astral            (или через меню приложений «Астрал»)
Прокси:  SOCKS5/HTTP 127.0.0.1:7890 (порт меняется в настройках приложения)
Удалить: sh "$here/uninstall.sh" $( [ "$mode" = "system" ] && echo "--system" || echo "--user" )

Примечание: если каталог $(dirname "$binlink") не входит в PATH, добавьте его в
~/.profile или запускайте $binlink напрямую.
EOF
