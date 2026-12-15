"""Сборка установочного комплекта Астрала для Linux (amd64).

Запуск из каталога astral-linux:
    python3 tools/package.py

Создаёт в dist/:
    astral-linux-<version>-amd64.tar.gz   — распаковать и запустить install.sh
    astral-linux_<version>_amd64.deb      — sudo apt install ./astral-linux_*.deb
"""

from __future__ import annotations

import gzip
import io
import shutil
import stat
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
DIST = ROOT / "dist"
SHARE = ROOT / "share"
PACK = ROOT / "packaging"
BIN = ROOT / "bin"
VERSION = "0.2.0"
PACKAGE = "astral-linux"
ARCH = "amd64"
MAINTAINER = "Astral <astral@localhost>"


def read_version() -> str:
    text = (SRC / "astral_linux" / "__init__.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"\'')
    return VERSION


def is_executable(rel: str) -> bool:
    return rel.startswith("bin/") or rel.endswith(".sh")


def tree_files(base: Path) -> list[Path]:
    result: list[Path] = []
    for path in sorted(base.rglob("*")):
        if path.is_dir():
            continue
        if "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
            continue
        result.append(path)
    return result


def add_file(tar: tarfile.TarFile, path: Path, arcname: str, executable: bool = False, mtime: float = 0.0) -> None:
    data = path.read_bytes()
    info = tarfile.TarInfo(arcname)
    info.size = len(data)
    info.mtime = int(mtime or time.time())
    info.mode = 0o755 if executable else 0o644
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    tar.addfile(info, io.BytesIO(data))


def add_bytes(tar: tarfile.TarFile, arcname: str, data: bytes, mode: int, mtime: float = 0.0) -> None:
    info = tarfile.TarInfo(arcname)
    info.size = len(data)
    info.mtime = int(mtime or time.time())
    info.mode = mode
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    tar.addfile(info, io.BytesIO(data))


def add_dir(tar: tarfile.TarFile, arcname: str, mtime: float = 0.0) -> None:
    info = tarfile.TarInfo(arcname.rstrip("/") + "/")
    info.type = tarfile.DIRTYPE
    info.mtime = int(mtime or time.time())
    info.mode = 0o755
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    tar.addfile(info)


def add_symlink(tar: tarfile.TarFile, arcname: str, target: str, mtime: float = 0.0) -> None:
    info = tarfile.TarInfo(arcname)
    info.type = tarfile.SYMTYPE
    info.linkname = target
    info.mtime = int(mtime or time.time())
    info.mode = 0o777
    info.uid = 0
    info.gid = 0
    info.uname = "root"
    info.gname = "root"
    tar.addfile(info)


DESKTOP = """[Desktop Entry]
Type=Application
Version=1.0
Name=Астрал
Name[en]=Astral
Comment=Локальный SOCKS5/HTTP прокси (mihomo) с VK-туннелем
Comment[en]=Local SOCKS5/HTTP proxy (mihomo) with a VK tunnel
Exec={exec_path}
Icon=astral-linux
Terminal=false
Categories=Network;Utility;
StartupNotify=true
"""


def copy_tree(src: Path, dst: Path) -> None:
    for path in tree_files(src):
        rel = path.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        if is_executable(rel.as_posix()):
            target.chmod(0o755)


def build_stage() -> Path:
    stage = DIST / "stage" / f"{PACKAGE}-{VERSION}-{ARCH}"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    copy_tree(SRC / "astral_linux", stage / "lib" / "astral_linux")
    (stage / "bin").mkdir()
    for name in ("mihomo", "astral-relay"):
        source = BIN / name
        if not source.exists():
            raise SystemExit(f"Нет бинаря {source}. Сначала соберите ядро и джойнер.")
        shutil.copyfile(source, stage / "bin" / name)
        (stage / "bin" / name).chmod(0o755)
    shutil.copyfile(PACK / "astral", stage / "bin" / "astral")
    (stage / "bin" / "astral").chmod(0o755)
    copy_tree(SHARE, stage / "share")
    for name in ("install.sh", "uninstall.sh"):
        shutil.copyfile(PACK / name, stage / name)
        (stage / name).chmod(0o755)
    for name in ("README.md", "LICENSE"):
        source = ROOT / name
        if source.exists():
            shutil.copyfile(source, stage / name)
    return stage


def build_tarball(stage: Path) -> Path:
    out = DIST / f"{PACKAGE}-{VERSION}-{ARCH}.tar.gz"
    base = stage.name
    mtime = time.time()
    with tarfile.open(out, "w:gz") as tar:
        add_dir(tar, base, mtime)
        for path in sorted(stage.rglob("*")):
            rel = path.relative_to(stage).as_posix()
            arcname = f"{base}/{rel}"
            if path.is_dir():
                add_dir(tar, arcname, mtime)
            else:
                add_file(tar, path, arcname, is_executable(rel), mtime)
    return out


def _ar_member(name: str, data: bytes, mtime: int) -> bytes:
    header = (
        f"{name:<16}{mtime:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n"
    ).encode("ascii")
    assert len(header) == 60, len(header)
    member = header + data
    if len(data) % 2:
        member += b"\n"
    return member


def _tar_gz(files: list[tuple[str, str, object]], mtime: int) -> bytes:
    """files: (arcname, kind, payload) — kind: file|exec|dir|symlink."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for arcname, kind, payload in files:
            if kind == "dir":
                add_dir(tar, arcname, mtime)
            elif kind == "symlink":
                add_symlink(tar, arcname, str(payload), mtime)
            elif kind == "exec":
                assert isinstance(payload, bytes)
                add_bytes(tar, arcname, payload, 0o755, mtime)
            else:
                assert isinstance(payload, bytes)
                add_bytes(tar, arcname, payload, 0o644, mtime)
    return gzip.compress(buf.getvalue(), mtime=int(mtime))


def _deb_entry(arcname: str, kind: str, payload: object, files: list, sizes: list) -> None:
    files.append((arcname, kind, payload))
    if kind in ("file", "exec"):
        sizes.append(len(payload))  # type: ignore[arg-type]


def build_deb(stage: Path) -> Path:
    mtime = time.time()
    control_data: list[tuple[str, str, object]] = []
    data: list[tuple[str, str, object]] = []
    sizes: list[int] = []

    for path in sorted((stage / "lib").rglob("*")):
        if path.is_dir():
            continue
        rel = path.relative_to(stage).as_posix()
        _deb_entry("./usr/lib/astral-linux/" + rel, "exec" if is_executable(rel) else "file",
                   path.read_bytes(), data, sizes)
    for path in sorted((stage / "share").rglob("*")):
        if path.is_dir():
            continue
        rel = path.relative_to(stage).as_posix()
        _deb_entry("./usr/lib/astral-linux/" + rel, "file", path.read_bytes(), data, sizes)
    for name in ("install.sh", "uninstall.sh"):
        _deb_entry(f"./usr/lib/astral-linux/{name}", "exec", (stage / name).read_bytes(), data, sizes)
    for path in sorted((stage / "bin").iterdir()):
        if path.is_file():
            _deb_entry(
                f"./usr/lib/astral-linux/bin/{path.name}",
                "exec",
                path.read_bytes(),
                data,
                sizes,
            )
    dedup: dict[str, tuple[str, str, object]] = {}
    for arcname, kind, payload in data:
        dedup[arcname] = (arcname, kind, payload)
    data = list(dedup.values())
    sizes = [len(p[2]) for p in data if isinstance(p[2], bytes)]

    desktop = DESKTOP.format(exec_path="/usr/bin/astral").encode("utf-8")
    _deb_entry("./usr/share/applications/astral-linux.desktop", "file", desktop, data, sizes)
    png = (stage / "share" / "astral.png").read_bytes()
    _deb_entry("./usr/share/icons/hicolor/512x512/apps/astral-linux.png", "file", png, data, sizes)
    _deb_entry("./usr/bin/astral", "symlink", "../lib/astral-linux/bin/astral", data, sizes)

    dirs: set[str] = set()
    for arcname, _kind, _payload in data:
        parts = arcname.strip("./").split("/")[:-1]
        for i in range(1, len(parts) + 1):
            dirs.add("./" + "/".join(parts[:i]) + "/")
    dir_entries = [(name, "dir", None) for name in sorted(dirs)]
    all_data = dir_entries + data

    installed_kb = max(1, sum(sizes) // 1024)
    control = (
        f"Package: {PACKAGE}\n"
        f"Version: {VERSION}\n"
        f"Architecture: {ARCH}\n"
        f"Maintainer: {MAINTAINER}\n"
        "Depends: python3 (>= 3.8), python3-pyqt5, python3-yaml\n"
        "Section: net\n"
        "Priority: optional\n"
        f"Installed-Size: {installed_kb}\n"
        "Description: Астрал — локальный SOCKS5/HTTP прокси (mihomo) с VK-туннелем\n"
        " Десктоп-приложение: профили подписок и VK-туннель (whitelist-bypass),\n"
        " локальный прокси-сервер только на 127.0.0.1.\n"
    ).encode("utf-8")
    md5sums_lines = []
    import hashlib

    for arcname, kind, payload in sorted(data):
        if kind in ("file", "exec") and isinstance(payload, bytes):
            md5 = hashlib.md5(payload).hexdigest()
            md5sums_lines.append(f"{md5}  {arcname.lstrip('./')}")
    md5sums = ("\n".join(md5sums_lines) + "\n").encode("utf-8")
    postinst = (
        "#!/bin/sh\n"
        "set -e\n"
        "if command -v update-desktop-database >/dev/null 2>&1; then\n"
        "    update-desktop-database -q /usr/share/applications || true\n"
        "fi\n"
        "if command -v gtk-update-icon-cache >/dev/null 2>&1; then\n"
        "    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true\n"
        "fi\n"
        "exit 0\n"
    ).encode("utf-8")
    control_data = [
        ("./control", "file", control),
        ("./md5sums", "file", md5sums),
        ("./postinst", "exec", postinst),
    ]
    control_tar = _tar_gz(control_data, int(mtime))
    data_tar = _tar_gz(all_data, int(mtime))
    debian_binary = b"2.0\n"

    out = DIST / f"{PACKAGE}_{VERSION}_{ARCH}.deb"
    with open(out, "wb") as handle:
        handle.write(b"!<arch>\n")
        handle.write(_ar_member("debian-binary", debian_binary, int(mtime)))
        handle.write(_ar_member("control.tar.gz", control_tar, int(mtime)))
        handle.write(_ar_member("data.tar.gz", data_tar, int(mtime)))
    return out


def main() -> int:
    global VERSION
    VERSION = read_version()
    DIST.mkdir(parents=True, exist_ok=True)
    stage = build_stage()
    tarball = build_tarball(stage)
    deb = build_deb(stage)
    print("Собрано:")
    print(f"  {tarball} ({tarball.stat().st_size} байт)")
    print(f"  {deb} ({deb.stat().st_size} байт)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
