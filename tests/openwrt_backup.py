"""Verify backup limits and whole-tree restores on the stock ubus/rpcd transport.

Run after tests/openwrt_delivery.py. The engine and init are stubs. UCI, rpcd,
the controller and archive utilities run inside the actual offline rootfs.
"""

import base64
import gzip
import hashlib
import io
from pathlib import Path
import random
import subprocess
import tarfile
import tempfile
import zlib

from openwrt_delivery import DIST, ROOT, VERSIONS


def build_payloads(out: Path) -> None:
    config = (ROOT / "packages/zapret2-wrt/files/etc/config/zapret2").read_bytes()
    payload = random.Random(7).randbytes(260000)
    (out / "payload").write_bytes(payload)
    for name in ("limit", "missing"):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as archive:
            for path, data in (
                ("etc/config/zapret2", config if name == "limit" else config.replace(b"general_ALT13", b"missing")),
                ("etc/zapret2-wrt/payload", payload if name == "limit" else b"unusable"),
            ):
                info = tarfile.TarInfo(path)
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        data = gzip.compress(buf.getvalue(), mtime=0)
        if name == "limit":
            # Use a valid gzip header comment to make the compressed size exact.
            comment = b"x" * (262144 - len(data) - 1) + b"\0"
            data = data[:3] + b"\x10" + data[4:10] + comment + data[10:]
            assert len(data) == 262144
            assert gzip.decompress(data) == buf.getvalue()
        encoded = base64.b64encode(data)
        (out / name).write_bytes(encoded)
        (out / (name + ".size")).write_text(str(len(data)))
        (out / (name + ".checksum")).write_text(str(zlib.adler32(encoded)))


SCENARIO = r"""set -eu
for v in "$@"; do
    echo "Backup on OpenWrt $v"
    mkdir /tmp/root$v && cd /tmp/root$v
    tar xzf /dist/$v.tar.gz
    mkdir -p tmp dev tmp/run tmp/lock tmp/log tmp/etc tmp/.uci tmp/ubus tmp/run/ubus
    touch dev/null
    head -c 65536 /dev/urandom >dev/urandom
    cp -r /data/. tmp/
    cp -r /repo/packages/zapret2-wrt/files/. .
    cp -r /repo/luci-app-zapret2-wrt/root/. .
    mkdir -p usr/share/zapret2-wrt/presets
    cp /repo/.cache/bundle/presets/general_ALT13.preset usr/share/zapret2-wrt/presets/
    chmod +x usr/libexec/rpcd/zapret2 usr/bin/zapret2-ctl
    chroot . /bin/sh -e <<'INSIDE'
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
export Z2_NFQWS2=/bin/true Z2_INIT_SCRIPT=/bin/true Z2_SKIP_RUNTIME_CHECKS=1
sh /etc/uci-defaults/90-zapret2-wrt
ubusd >/tmp/ubus.log 2>&1 & bus=$!
sleep 1
rpcd >/tmp/rpcd.log 2>&1 & rpc=$!
sleep 1
ubus list zapret2 | grep -Fx zapret2
cd /tmp
call() { ubus -t 20 call zapret2 "$@" >response; }
get() { jsonfilter -i response -e "@.$1"; }
expect() {
    [ "$(get "$1")" = "$2" ] || { head -c 250 response; exit 1; }
}
upload() {
    id=
    offset=0
    length="$(wc -c <"$1")"
    while [ "$offset" -lt "$length" ]; do
        chunk="$(dd if="$1" bs=16384 skip=$((offset / 16384)) count=1 2>/dev/null)"
        call upload "{\"upload\":\"$id\",\"offset\":$offset,\"data_b64\":\"$chunk\"}"
        expect ok true
        id="$(get upload)"
        offset=$((offset + ${#chunk}))
        expect offset "$offset"
    done
    call backup_restore "{\"upload\":\"$id\",\"size\":$2,\"checksum\":\"$3\"}"
}
dest=/etc/zapret2-wrt
cp payload "$dest/payload"
call backup_export
expect ok true
size="$(get size)"
echo "Export: $size bytes"
[ "$size" -gt 259000 ] && [ "$size" -le 262144 ] || exit 1
get data_b64 | tr -d '\n' > exported
sum="$(awk '
    BEGIN { a=1; for(i=43;i<=122;i++) ord[sprintf("%c",i)]=i }
    {
        n=length($0)
        for(i=1;i<=n;i+=512) {
            chunk=substr($0,i,512)
            for(j=1;j<=length(chunk);j++) { a=(a+ord[substr(chunk,j,1)])%65521; b=(b+a)%65521 }
        }
    }
    END { printf "%.0f", b*65536+a }
' exported)"
cp payload "$dest/extra"
call backup_export
expect ok false
echo changed >"$dest/payload"
upload missing "$(cat missing.size)" "$(cat missing.checksum)"
expect ok false
expect restored false
grep -Fx changed "$dest/payload"
cmp payload "$dest/extra"
upload exported "$size" "$sum"
expect ok true
expect restored true
cmp payload "$dest/payload"
test ! -e "$dest/extra"
echo changed >"$dest/payload"
upload limit 262144 "$(cat limit.checksum)"
expect ok true
expect applied true
cmp payload "$dest/payload"
kill "$rpc" "$bus"
echo "Round trip, missing preset and exact 256 KiB boundary passed"
INSIDE
done
"""


def main() -> None:
    for version, (digest, *_) in VERSIONS.items():
        archive = DIST / f"{version}.tar.gz"
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == digest, archive
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        build_payloads(out)
        subprocess.run(["docker", "run", "--rm", "-i", "--network", "none",
                        "-v", f"{ROOT.as_posix()}:/repo:ro", "-v", f"{DIST.as_posix()}:/dist:ro",
                        "-v", f"{out.as_posix()}:/data:ro", "alpine:edge", "sh", "-s", "--", *VERSIONS],
                       input=SCENARIO.encode("utf-8"), check=True, timeout=240)


if __name__ == "__main__":
    main()
