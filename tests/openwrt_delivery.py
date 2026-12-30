"""Run signed install/upgrade and ubus tests on stock x86_64 OpenWrt rootfs.

Run after integration cache setup with python tests/openwrt_delivery.py.
Only the fixtures are fetched online. Each package manager runs offline with
its own stock verification and a local mirror of the matching kernel feed.
"""
import base64
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
DIST = CACHE / "openwrt"
VERSIONS = {
    "23.05.5": ("383311300e1fd796f5a39bf09ad87bcedec61a7f09263f79cd1352757a3573a9",
                "packages", "_5.15.167-1_x86_64.ipk"),
    "24.10.5": ("fb3245bce37575f1fc9cc467909c37c5b12e49bf7993a34cd19893511bccf40e",
                "kmods/6.6.119-1-484466e2719a743506c36b4bb2103582", "_6.6.119-r1_x86_64.ipk"),
    "25.12.5": ("2dae4250b1b742062ed5787adcdc9dd6d26c7f69f94ced46548eb512d5957e8a",
                "kmods/6.12.94-1-a7bc15f451f9652701ba04af9cfb0b95", "-6.12.94-r1.apk"),
}


def download(url, dest):
    if not dest.is_file():
        with urlopen(url, timeout=60) as source:
            data = source.read()
        dest.write_bytes(data)


def fixtures():
    DIST.mkdir(exist_ok=True)
    for version, (digest, directory, suffix) in VERSIONS.items():
        base = f"https://downloads.openwrt.org/releases/{version}/targets/x86/64"
        rootfs = DIST / f"{version}.tar.gz"
        download(f"{base}/openwrt-{version}-x86-64-rootfs.tar.gz", rootfs)
        assert hashlib.sha256(rootfs.read_bytes()).hexdigest() == digest, rootfs
        modules = DIST / version
        modules.mkdir(exist_ok=True)
        indexes = ["packages.adb"] if suffix.endswith(".apk") else ["Packages.gz", "Packages.sig"]
        for name in indexes + ["kmod-nft-queue" + suffix, "kmod-nfnetlink-queue" + suffix]:
            download(f"{base}/{directory}/{name}", modules / name)


def run(*cmd):
    subprocess.run(cmd, check=True, cwd=ROOT, timeout=180)


def build(out):
    key = out / "test.pem"
    openssl = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
    run(openssl, "genrsa", "-out", key, "2048")
    run(openssl, "rsa", "-in", key, "-pubout", "-out", out / "zapret2-wrt.rsa.pub")
    for rev in (1, 2):
        for fmt, arch in (("apk", "noarch"), ("ipk", "all")):
            feed = out / f"r{rev}" / fmt
            signing = ["--sign-key", key] if fmt == "apk" else []
            common = ["--version", f"1.0.9-r{rev}", *signing]
            script = f"tools/build-{fmt}.py"
            run(sys.executable, script, "--package", "zapret2-wrt", "--arch", "x86_64",
                "--zapret2-tarball", CACHE / "zapret2-v1.0.9-openwrt-embedded.tar.gz",
                "--bundle", CACHE / "bundle", "--output-dir", feed / "x86_64", *common)
            run(sys.executable, script, "--package", "luci-app-zapret2-wrt", "--arch", arch,
                "--output-dir", feed / arch, *common)
            run(sys.executable, "tools/build-feeds.py", fmt + "-index", "--feed-dir", feed, *signing)
    key.unlink()


# Rootfs lacks a booted kernel, procd and actual firewall hardware. Test
# service enablement but do not attempt to load modules or start nfqws2.
SCENARIO = r"""set -eu
for v in 23.05.5 24.10.5 25.12.5; do
    echo "Testing OpenWrt $v"
    mkdir /tmp/root$v && cd /tmp/root$v
    tar xzf /dist/$v.tar.gz
    mkdir -p tmp dev tmp/run tmp/lock tmp/log tmp/etc tmp/.uci tmp/ubus tmp/run/ubus
    touch dev/null
    head -c 65536 /dev/urandom >dev/urandom
    cp -r /dist/$v tmp/kmods
    cp -r /data/r1 /data/r2 /data/zapret2-wrt.rsa.pub /data/lists /data/verify.sh tmp/
    sed 's|^_pages_base=.*|_pages_base=file:///tmp/feeds|' /repo/scripts/install.sh >tmp/install.sh
    chroot . /bin/sh -e <<'INSIDE'
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mkdir /tmp/mock
cat >/tmp/mock/uclient-fetch <<'FETCH'
#!/bin/sh
[ "$3" = "-O" ] && cp "${5#file://}" "$4"
FETCH
chmod +x /tmp/mock/uclient-fetch
export PATH=/tmp/mock:$PATH
if command -v apk; then
    rm -f /etc/apk/repositories.d/*.list
    echo file:///tmp/kmods/packages.adb > /etc/apk/repositories.d/kmods.list
    for rev in r1 r2; do cp /tmp/zapret2-wrt.rsa.pub /tmp/$rev/apk/; done
    get_version() { apk list --installed "$1"; }
    src=/etc/apk/repositories.d/zapret2-wrt.list
    signed=apk/noarch/packages.adb
else
    echo 'src/gz kmods file:///tmp/kmods' >/etc/opkg/distfeeds.conf
    usign -G -p /tmp/key.pub -s /tmp/key
    for rev in r1 r2; do
        cp /tmp/key.pub /tmp/$rev/ipk/zapret2-wrt.pub
        for index in /tmp/$rev/ipk/*/Packages; do usign -S -s /tmp/key -m "$index"; done
    done
    get_version() { opkg list-installed "$1"; }
    src=/etc/opkg/customfeeds.conf
    signed=ipk/all/Packages.sig
fi
cd /tmp
ln -s r1 feeds
if sh install.sh --add-feed </dev/null; then exit 1; fi
mv feeds tmp-feeds
if sh install.sh --add-feed --yes; then exit 1; fi
mv tmp-feeds feeds
cp feeds/$signed /tmp/good
echo broken >feeds/$signed
if sh install.sh --add-feed --yes; then exit 1; fi
! grep -q 'file:///tmp/feeds' "$src" 2>/dev/null || exit 1
cp /tmp/good feeds/$signed
# Run the verification commands directly from the user manual.
if command -v apk; then
    cp feeds/apk/x86_64/*.apk zapret2-wrt-1.0.9-r1-x86_64.apk
    cp feeds/apk/noarch/*.apk .
    sha256sum ./*.apk | sed 's|  \./|  |' >SHA256SUMS
else
    cp feeds/ipk/*/*.ipk .
    sha256sum ./*.ipk | sed 's|  \./|  |' >SHA256SUMS
fi
sh verify.sh
sed -i '1d' SHA256SUMS
if sh verify.sh; then echo "Missing checksum not detected"; exit 1; fi
sh install.sh --add-feed --yes
for pkg in zapret2-wrt luci-app-zapret2-wrt; do get_version "$pkg" | grep '1.0.9-r1'; done
/etc/init.d/zapret2-wrt enabled
if command -v apk; then
    # Recreate an earlier file install with its checksum constraints.
    apk add ./zapret2-wrt-*.apk ./luci-app-zapret2-wrt-*.apk
    grep '^zapret2-wrt><' /etc/apk/world
    sh install.sh --add-feed --yes
    grep -Fx zapret2-wrt /etc/apk/world
fi
/etc/init.d/zapret2-wrt disable
uci set zapret2.main.preset=general
uci commit zapret2
rm feeds
ln -s r2 feeds
if command -v apk; then
    apk update
    apk upgrade zapret2-wrt luci-app-zapret2-wrt
else
    opkg update
    opkg upgrade zapret2-wrt luci-app-zapret2-wrt
fi
for pkg in zapret2-wrt luci-app-zapret2-wrt; do get_version "$pkg" | grep '1.0.9-r2'; done
if /etc/init.d/zapret2-wrt enabled; then echo "disabled service re-enabled"; exit 1; fi
[ "$(uci get zapret2.main.preset)" = general ]
ubusd >/tmp/ubusd.log 2>&1 & bus=$!
sleep 1
rpcd >/tmp/rpcd.log 2>&1 & rpc=$!
sleep 1
ubus list zapret2 | grep -Fx zapret2
revision() {
    ubus call zapret2 list_show '{"name":"general","scope":"user"}' | jsonfilter -e '@.revision'
}
rev="$(revision)"
[ -n "$rev" ]
ubus call zapret2 list_update "{\"name\":\"general\",\"action\":\"replace\",\"revision\":\"$rev\",\"entries\":\"before.example\"}" | grep '"ok": true'
file=/etc/zapret2-wrt/lists/list-general-user.txt
grep -Fx before.example "$file"
if ubus call zapret2 list_update "{\"name\":\"general\",\"action\":\"replace\",\"revision\":\"$rev\",\"entries\":\"stale.example\"}" | grep '"ok": true'; then exit 1; fi
grep -Fx before.example "$file"
for f in /tmp/lists/*; do
    rev="$(revision)"
    upload=""
    offset=0
    for part in "$f"/part*; do
        ubus call zapret2 upload "{\"upload\":\"$upload\",\"offset\":$offset,\"data_b64\":\"$(cat "$part")\"}" >/tmp/reply
        grep -q '"ok": true' /tmp/reply || { cat /tmp/reply; exit 1; }
        upload="$(jsonfilter -i /tmp/reply -e '@.upload')"
        offset="$(jsonfilter -i /tmp/reply -e '@.offset')"
    done
    size="$(wc -c < "$f/list")"
    sum="$(cat "$f/checksum")"
    ubus call zapret2 list_update "{\"name\":\"general\",\"action\":\"replace\",\"revision\":\"$rev\",\"upload\":\"$upload\",\"size\":$size,\"checksum\":\"$sum\"}" | grep '"ok": true'
    sha256sum "$file" "$f/list"
    [ "$(sha256sum "$file" | cut -d' ' -f1)" = "$(sha256sum "$f/list" | cut -d' ' -f1)" ]
done
kill "$rpc" "$bus"
mkdir -p /etc/crontabs
printf '%s\n' '0 1 * * * echo keep' '* * * * * true # zapret2-wrt-watchdog' \
  '* * * * * true # zapret2-wrt-autoupdate' >/etc/crontabs/root
if command -v apk; then
    apk del luci-app-zapret2-wrt zapret2-wrt
else
    opkg remove luci-app-zapret2-wrt zapret2-wrt
fi
[ "$(cat /etc/crontabs/root)" = '0 1 * * * echo keep' ]
echo "OpenWrt passed"
INSIDE
done
"""


def check(out):
    manual = (ROOT / "docs/install.md").read_text(encoding="utf-8")
    commands = manual.split("```sh\n(\n", 1)[1].split("    rm -f z2-check", 1)[0]
    (out / "verify.sh").write_text(commands, encoding="utf-8", newline="\n")
    for count in (1024, 4096, 6000):
        dest = out / "lists" / str(count)
        dest.mkdir(exist_ok=True, parents=True)
        lines = "".join(f"a{i:05}.test.com\n" for i in range(count)).encode("ascii")
        (dest / "list").write_bytes(lines)
        encoded = base64.b64encode(lines)
        (dest / "checksum").write_text(str(zlib.adler32(encoded)))
        for i in range(0, len(encoded), 16384):
            (dest / f"part{i:08}").write_bytes(encoded[i:i + 16384])

    subprocess.run(["docker", "run", "--rm", "-i", "--network", "none",
                    "-v", f"{ROOT.as_posix()}:/repo:ro", "-v", f"{DIST.as_posix()}:/dist:ro",
                    "-v", f"{out.as_posix()}:/data:ro", "alpine:edge", "sh"],
                   input=SCENARIO.encode("utf-8"), check=True, timeout=240)


if __name__ == "__main__":
    fixtures()
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp))
        check(Path(tmp))
