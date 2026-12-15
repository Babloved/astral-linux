import io, tarfile, gzip, sys
from pathlib import Path
root = Path(r"astral-linux/dist")
tgz = root / "astral-linux-0.1.0-amd64.tar.gz"
with tarfile.open(tgz, "r:gz") as t:
    names = t.getnames()
    print("tar entries:", len(names))
    for n in names:
        if n.count("/") <= 2 and not n.endswith("/"):
            m = t.getmember(n)
            print(" ", oct(m.mode), n)
    assert "astral-linux-0.1.0-amd64/bin/mihomo" in names
    assert "astral-linux-0.1.0-amd64/lib/astral_linux/__main__.py" in names
    assert "astral-linux-0.1.0-amd64/share/geoip.metadb" in names
    assert "astral-linux-0.1.0-amd64/install.sh" in names
    modes = {m.name: m.mode for m in t.getmembers()}
    assert modes["astral-linux-0.1.0-amd64/bin/astral"] & 0o111
    assert modes["astral-linux-0.1.0-amd64/install.sh"] & 0o111

deb = root / "astral-linux_0.1.0_amd64.deb"
raw = deb.read_bytes()
assert raw[:8] == b"!<arch>\n"
pos = 8
members = {}
while pos < len(raw):
    header = raw[pos:pos+60]; pos += 60
    name = header[:16].decode().strip()
    size = int(header[48:58].decode().strip())
    data = raw[pos:pos+size]; pos += size + (size % 2)
    members[name] = data
print("deb members:", list(members))
assert set(members) >= {"debian-binary", "control.tar.gz", "data.tar.gz"}
with tarfile.open(fileobj=io.BytesIO(members["control.tar.gz"]), mode="r:gz") as t:
    print("control files:", t.getnames())
    print(t.extractfile("./control").read().decode())
with tarfile.open(fileobj=io.BytesIO(members["control.tar.gz"]), mode="r:gz") as t:
    print(t.extractfile("./md5sums").read().decode()[:300])
with tarfile.open(fileobj=io.BytesIO(members["data.tar.gz"]), mode="r:gz") as t:
    for m in t.getmembers():
        if m.isfile() and not m.name.endswith(".py"):
            print(" ", oct(m.mode), m.name, m.size)
    names = t.getnames()
    assert "./usr/lib/astral-linux/bin/mihomo" in names
    assert "./usr/lib/astral-linux/bin/astral-relay" in names
    assert "./usr/lib/astral-linux/bin/astral" in names
    assert "./usr/share/applications/astral-linux.desktop" in names
    link = t.getmember("./usr/bin/astral")
    assert link.issym(), link.type
    print("symlink:", link.linkname)
print("PACKAGE CHECK OK")
