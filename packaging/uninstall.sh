#!/bin/sh
# Удаление Астрала для Linux.
#   ./uninstall.sh --system | --user
set -eu

mode="auto"
for arg in "$@"; do
    case "$arg" in
        --system) mode="system" ;;
        --user) mode="user" ;;
        -h|--help)
            sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "Неизвестный аргумент: $arg" >&2; exit 2 ;;
    esac
done

if [ "$mode" = "auto" ]; then
    if [ -d /opt/astral-linux ]; then mode="system"; else mode="user"; fi
fi

sudo_cmd=""
if [ "$mode" = "system" ]; then
    if [ "$(id -u)" -ne 0 ]; then
        if command -v sudo >/dev/null 2>&1; then
            exec sudo sh "$0" --system
        fi
        echo "Нужны права root (sudo)." >&2
        exit 1
    fi
    prefix="/opt/astral-linux"
    apps="/usr/share/applications"
    icons="/usr/share/icons/hicolor"
    binlink="/usr/local/bin/astral"
else
    prefix="$HOME/.local/opt/astral-linux"
    apps="$HOME/.local/share/applications"
    icons="$HOME/.local/share/icons/hicolor"
    binlink="$HOME/.local/bin/astral"
fi

$sudo_cmd rm -rf "$prefix"
$sudo_cmd rm -f "$apps/astral-linux.desktop"
$sudo_cmd rm -f "$icons/256x256/apps/astral-linux.png"
$sudo_cmd rm -f "$binlink"
if command -v update-desktop-database >/dev/null 2>&1; then
    $sudo_cmd update-desktop-database "$apps" >/dev/null 2>&1 || true
fi
echo "Астрал удалён (настройки и профили в ~/.config/astral-linux и ~/.local/share/astral-linux оставлены)."
