"""Failure injection for the lifecycle controller and shared BAT grammar."""

import pytest

import convert
from test_m2_features import PKG_FILES_DIR, _run_sh_script


def run_busybox(script, extra=None):
    mounts = {PKG_FILES_DIR: ("/pkg", "ro")}
    if extra:
        mounts.update(extra)
    result = _run_sh_script(
        """set -eu
export Z2_SHARE_DIR=/pkg/usr/share/zapret2-wrt
export Z2_RUN_DIR=/tmp/run Z2_ETC_DIR=/tmp/etc Z2_UCI_FILE=/tmp/config
export Z2_NFQWS2=/bin/true Z2_INIT_SCRIPT=/tmp/init Z2_SKIP_RUNTIME_CHECKS=1
export Z2_CRONTAB_FILE=/tmp/cron Z2_CRON_INIT=/bin/true
mkdir -p /tmp/run /tmp/etc/lists /tmp/etc/imports /tmp/bin
cp /pkg/etc/config/zapret2 /tmp/config
export PATH=/tmp/bin:$PATH
ctl() { sh /pkg/usr/bin/zapret2-ctl "$@"; }
""" + script,
        mounts=mounts, force_docker=True,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    return result.stdout


def test_confirmed_generation_and_restore(fixtures_dir):
    run_busybox(r"""
cat > /tmp/init <<'EOF'
#!/bin/sh
echo "$1" >> /tmp/restarts
if [ -f /tmp/fail-once ]; then rm /tmp/fail-once; exit 1; fi
[ ! -f /tmp/fail ]
EOF
chmod +x /tmp/init
ctl set-toggle hooks_enabled 0
ctl set-toggle ubus_events 0
ctl import-bat /bat/general.bat --save-preset general_ALT13
ctl import-bat /bat/general.bat --save-preset general
ctl import-bat /bat/general.bat --save-custom
sha256sum /tmp/etc/imports/*.preset /tmp/etc/custom.profile > /tmp/before
export Z2_NFQWS2=/bin/false
! ctl import-bat /bat/general.bat --save-preset general_ALT13 || exit 1
! ctl import-bat /bat/general.bat --save-custom || exit 1
sha256sum -c /tmp/before
export Z2_NFQWS2=/bin/true
echo a.example >/tmp/etc/lists/list-general-user.txt
touch /tmp/fail
rc=0
ctl apply || rc=$?
test "$rc" = 3
test ! -f /tmp/etc/last-good/SHA256SUMS
rm /tmp/fail
ctl apply
cp /tmp/config /tmp/confirmed
sha256sum /tmp/run/args.conf /tmp/run/ports.env /tmp/run/lists/* > /tmp/runtime
ctl set-toggle mode expert
rm /tmp/etc/custom.profile
echo b.example >/tmp/etc/lists/list-general-user.txt
! ctl validate || exit 1
sha256sum -c /tmp/runtime
ctl set-toggle preset general
touch /tmp/fail-once
rc=0
ctl apply || rc=$?
test "$rc" = 2
cmp /tmp/confirmed /tmp/config
sha256sum -c /tmp/before
ctl render
sha256sum -c /tmp/runtime
ctl set-toggle preset general
echo b.example >/tmp/etc/lists/list-general-user.txt
ctl apply
grep -q b.example /tmp/run/lists/list-general.txt
ctl rollback
cmp /tmp/confirmed /tmp/config
sha256sum -c /tmp/runtime
touch /tmp/fail
rc=0
ctl rollback || rc=$?
test "$rc" = 3
cmp /tmp/confirmed /tmp/config
sha256sum -c /tmp/runtime
rm /tmp/fail

mkdir -p /tmp/backup/etc/config
cp /tmp/config /tmp/backup/etc/config/zapret2
cp -a /tmp/etc /tmp/backup/etc/zapret2-wrt
rm -rf /tmp/backup/etc/zapret2-wrt/last-good /tmp/backup/etc/zapret2-wrt/previous
echo c.example > /tmp/backup/etc/zapret2-wrt/lists/list-general-user.txt
echo extra.example > /tmp/etc/lists/extra.txt
Z2_NFQWS2=/bin/false ctl restore-dir /tmp/backup && exit 1
test -s /tmp/etc/lists/extra.txt
sha256sum -c /tmp/runtime
touch /tmp/fail-once
rc=0
ctl restore-dir /tmp/backup || rc=$?
test "$rc" = 2
test -s /tmp/etc/lists/extra.txt
grep -q a.example /tmp/etc/lists/list-general-user.txt
ctl restore-dir /tmp/backup
test ! -e /tmp/etc/lists/extra.txt
grep -q c.example /tmp/run/lists/list-general.txt

# Simulate a full overlay while staging the next snapshot.
cat >/tmp/bin/cp <<'EOF'
#!/bin/sh
case "$*" in */pending) exit 1 ;; esac
exec /bin/cp "$@"
EOF
chmod +x /tmp/bin/cp
ctl set-toggle preset general
cp /tmp/restarts /tmp/restarts.old
rc=0
ctl apply || rc=$?
test "$rc" = 1
cmp /tmp/restarts /tmp/restarts.old
grep -q general_ALT13 /tmp/run/ports.env
(cd /tmp/etc/last-good && sha256sum -c SHA256SUMS)
""", {fixtures_dir: ("/bat", "ro")})


def test_update_recovery_and_interval(fixtures_dir):
    run_busybox(r"""
cat >/tmp/init <<'EOF'
#!/bin/sh
echo "$1" >>/tmp/log
if [ -f /tmp/fail ]; then rm /tmp/fail; exit 1; fi
EOF
cat >/tmp/fetch <<'EOF'
#!/bin/sh
cp "/tmp/repo/${1##*/}" "$2"
EOF
printf '#!/bin/sh\necho 1\n' > /tmp/bin/pidof
chmod +x /tmp/init /tmp/fetch /tmp/bin/pidof
export Z2_FETCH_CMD=/tmp/fetch
ctl set-toggle hooks_enabled 0
ctl set-toggle ubus_events 0
mkdir -p /tmp/etc/presets /tmp/repo /tmp/source/presets /tmp/source/lua
ctl import-bat /bat/general.bat --save-preset general_ALT13
mv /tmp/etc/imports/general_ALT13.preset /tmp/etc/presets/
echo '{"version":"2.0.0-20260101"}' >/tmp/etc/presets/manifest.json
echo '{"version":"2.0.0-20260102"}' >/tmp/source/manifest.json
cp /tmp/etc/presets/general_ALT13.preset /tmp/source/presets/general_ALT13.preset
echo '# downloaded' >>/tmp/source/presets/general_ALT13.preset
build() {
  tar -czf /tmp/repo/presets-bundle.tar.gz -C /tmp/source .
  (cd /tmp/repo && sha256sum presets-bundle.tar.gz >SHA256SUMS)
}
ctl apply
sha256sum /tmp/etc/presets/* > /tmp/old
echo incompatible >/tmp/source/lua/blobs-loader.lua
build
ctl update presets --no-apply && exit 1
sha256sum -c /tmp/old
rm /tmp/source/lua/blobs-loader.lua
build
touch /tmp/fail
rc=0
ctl update presets --json >/tmp/out || rc=$?
cat /tmp/out
test "$rc" = 2
grep -q '"state":"rolled_back"' /tmp/out
sha256sum -c /tmp/old
ctl update presets --json >/tmp/out
grep -q '"state":"applied"' /tmp/out
test -f /tmp/etc/imports/general_ALT13.preset
! grep -q downloaded /tmp/etc/imports/general_ALT13.preset || exit 1
cp /tmp/log /tmp/log.old
ctl update presets --json >/tmp/out
grep -q unchanged /tmp/out
cmp /tmp/log.old /tmp/log
. "$Z2_SHARE_DIR/lib/common.sh"
. "$Z2_SHARE_DIR/lib/updater.sh"
_zu_newer 1.0.9-r10 1.0.9-r2 pkg
! _zu_newer 1.0.9-r1 1.0.9-r2 pkg || exit 1
! _zu_newer presets-latest 1.0.9-r2 pkg || exit 1
ctl set-toggle auto_update_lists 1
for interval in 7 24 48 168; do
  ctl set-toggle auto_update_interval "$interval"
  now="$(date +%s)"
  echo $((now - interval*3600 + 300)) >/tmp/run/update.last
  cp /tmp/run/update.last /tmp/orig
  ctl update due
  cmp /tmp/orig /tmp/run/update.last
  echo $((now - interval*3600)) >/tmp/run/update.last
  ctl update due
  test "$(cat /tmp/run/update.last)" -ge "$now"
done
""", {fixtures_dir: ("/bat", "ro")})


def test_bat_rejections_are_shared(tmp_path):
    cases = {
        "unknown_list": ('--name="A" --filter-tcp=443 --hostlist="%LISTS%other.txt"', "unsupported list reference"),
        "missing_profiles": ("--wf-tcp-out=443", "no profiles produced"),
        "template_only": ("--template=T --filter-udp=443", "no profiles produced"),
        "unresolved": ("--name=A --filter-udp={{UNKNOWN}}", "unsupported placeholder"),
        "variable": ("--name=A --filter-udp=%Mystery%", "unsupported placeholder"),
    }
    for key, (flags, reason) in cases.items():
        bat = 'start "zapret" /min "%BIN%winws2.exe" ' + flags + "\n"
        with pytest.raises(ValueError, match=reason):
            convert.convert_bat_text(bat, key + ".bat")
        (tmp_path / (key + ".bat")).write_text(bat, encoding="utf-8")
    errors = run_busybox(r"""
for f in /negative/*.bat; do
  if ctl import-bat "$f" --json >/tmp/out 2>/tmp/err; then exit 1; fi
  test ! -s /tmp/out
  echo "$(basename "$f" .bat):$(cat /tmp/err)"
done
""", {tmp_path: ("/negative", "ro")})
    results = dict(line.split(":", 1) for line in errors.splitlines())
    for key, (_, reason) in cases.items():
        assert reason in results[key]


def test_live_device_rules_and_counters():
    run_busybox(r"""
export Z2_LAN_IFACES=br-lan Z2_WAN_IFACES=wan Z2_WAN6_IFACES=
cat >/tmp/bin/nft <<'EOF'
#!/bin/sh
case "$1 $2" in
  "-f "*) test ! -f /tmp/nft-fail && cp "$2" /tmp/rules ;;
  "list table") cat /tmp/rules ;;
  "list chain")
    echo 'tcp dport 443 ct original packets 1 counter packets 37 bytes 900 queue flags bypass to 200 comment "z2_tcp_out"'
    echo 'udp dport 443 ct original packets 1 counter packets 0 bytes 0 queue flags bypass to 200 comment "z2_udp_out"'
    ;;
  *) exit 1 ;;
esac
EOF
printf '#!/bin/sh\necho 1\n' >/tmp/bin/pidof
chmod +x /tmp/bin/nft /tmp/bin/pidof
cp /tmp/config /tmp/run/active.uci
printf "PORTS_TCP='443'\nPORTS_UDP='443'\n" >/tmp/run/ports.env
echo '100 aa:bb:cc:dd:ee:ff 192.168.3.8 test *' > /tmp/dhcp.leases
test "$(ctl devices exclude 192.168.3.0/24)" = applied
grep -q 'ip saddr @excluded_ipv4' /tmp/rules
ctl devices list --json | grep -q '"ip":"192.168.3.8".*"ip_rule":"192.168.3.0/24"'
test "$(ctl devices exclude aa:bb:cc:dd:ee:ff)" = applied
grep -q 'ether saddr @excluded_mac' /tmp/rules
test "$(ctl devices include 192.168.3.0/24)" = applied
! grep -q 'ip saddr @excluded_ipv4' /tmp/rules || exit 1
test "$(ctl devices include aa:bb:cc:dd:ee:ff)" = applied
! grep -q 'ether saddr @excluded_mac' /tmp/rules || exit 1
cp /tmp/config /tmp/before
touch /tmp/nft-fail
if ctl devices exclude 192.168.3.8; then exit 1; fi
cmp /tmp/before /tmp/config
cmp /tmp/config /tmp/run/active.uci
. "$Z2_SHARE_DIR/lib/nft.sh"
test "$(z2_nft_packets_counters)" = '37 0'
""")


def test_direct_init_obeys_the_test_reservation():
    run_busybox(r"""
mkdir -p "$Z2_RUN_DIR/jobs/test.lock"
echo "$$" > "$Z2_RUN_DIR/jobs/test.lock/pid"
for action in start stop restart reload; do
    if ( . /pkg/etc/init.d/zapret2-wrt ); then exit 1; fi
    if ctl "$action"; then exit 1; fi
done
if ctl set-toggle mode expert; then exit 1; fi
cmp "$Z2_UCI_FILE" /pkg/etc/config/zapret2
ctl watchdog run
test ! -e "$Z2_RUN_DIR/manual-stop"
# An internal init call may still restore the service.
( Z2_TESTER_INTERNAL=1; . /pkg/etc/init.d/zapret2-wrt )
rm "$Z2_RUN_DIR/jobs/test.lock/pid"
# An external init call holds the controller lock until rc.common exits.
( action=stop; . /pkg/etc/init.d/zapret2-wrt; test -s "$Z2_RUN_DIR/lock/pid" )
test ! -d "$Z2_RUN_DIR/lock"
""")


def test_autohostlist_access_after_privilege_drop():
    """Model the access check made after nfqws2 changes UID on OpenWrt."""
    run_busybox(r"""
export Z2_UID="$(id -u daemon):$(id -g daemon)"
export Z2_NFQWS2=/tmp/bin/check
cat >/tmp/bin/check <<'EOF'
#!/bin/sh
set -eu
file="${1#@}"
grep -q '^--dry-run' "$file" || exit 0
auto="$(sed -n 's/^--hostlist-auto=//p' "$file")"
test -n "$auto"
export auto
su -s /bin/sh daemon -c 'test -r "$auto" && test -w "$auto" && echo temporary.example >>"$auto"'
touch /tmp/checked
EOF
chmod +x /tmp/bin/check
cat > /tmp/etc/imports/general_ALT13.preset <<'EOF'
# id: general_ALT13
# ports_tcp: 443
[profile:Domain TLS]
--filter-tcp=443
--hostlist={{LIST_GENERAL}}
EOF
echo original.example > /tmp/etc/lists/autohostlist.txt
chmod 0700 /tmp/etc /tmp/run
ctl set-toggle autohostlist 1
ctl validate
test -e /tmp/checked
test "$(cat /tmp/etc/lists/autohostlist.txt)" = original.example
test ! -e /tmp/run/lists
test -z "$(find /tmp -maxdepth 1 -name 'z2-lists.*')"
""")


def test_tester_and_apply_access_under_rpcd_umask():
    """rpcd runs with umask 077; nfqws2 must still access lists after droproot."""
    run_busybox(r"""
export Z2_UID="$(id -u daemon):$(id -g daemon)"
export Z2_NFQWS2=/tmp/bin/check
export Z2_NFQUEUE_PROC=/tmp/nfqueue
export Z2_TEST_SETTLE_SEC=0
export Z2_TEST_PROBE_CMD=/tmp/bin/probe
cat >/tmp/bin/check <<'EOF'
#!/bin/sh
set -eu
file="${1#@}"
grep -q '^--dry-run' "$file" || exit 0
hl="$(sed -n 's/^--hostlist=//p' "$file" | head -n1)"
auto="$(sed -n 's/^--hostlist-auto=//p' "$file" | head -n1)"
test -n "$hl" && test -n "$auto"
export hl auto
su -s /bin/sh daemon -c 'test -r "$hl" && test -r "$auto" && test -w "$auto"'
touch /tmp/checked-dryrun
EOF
cat >/tmp/bin/probe <<'EOF'
#!/bin/sh
echo "ok 200 10 ok"
EOF
cat >/tmp/bin/pidof <<'EOF'
#!/bin/sh
[ -s /tmp/mock.pid ] && cat /tmp/mock.pid
EOF
cat >/tmp/bin/nft <<'EOF'
#!/bin/sh
[ -s /tmp/mock.pid ] || exit 1
echo 'tcp dport 443 queue flags bypass to 200'
EOF
cat >/tmp/init <<'EOF'
#!/bin/sh
set -eu
case "$1" in
  stop)
    rm -f /tmp/mock.pid /tmp/nfqueue
    ;;
  restart|start)
    hl="$(sed -n 's/^--hostlist=//p' "$Z2_RUN_DIR/args.conf" | head -n1)"
    auto="$(sed -n 's/^--hostlist-auto=//p' "$Z2_RUN_DIR/args.conf" | head -n1)"
    test -n "$hl" && test -n "$auto"
    export hl auto
    su -s /bin/sh daemon -c 'test -r "$hl" && test -r "$auto" && test -w "$auto"'
    touch /tmp/checked-runtime
    n=1
    [ -s /tmp/mock.seq ] && n=$(( $(cat /tmp/mock.seq) + 1 ))
    echo "$n" > /tmp/mock.seq
    # Use a real live PID distinct per restart by spawning a tiny sleep
    if [ -s /tmp/mock.pid ]; then kill "$(cat /tmp/mock.pid)" 2>/dev/null || true; fi
    sleep 60 </dev/null >/dev/null 2>&1 &
    echo "$!" > /tmp/mock.pid
    printf '200 0 0 0 0 0 0 0 0\n' > /tmp/nfqueue
    ;;
esac
EOF
chmod +x /tmp/bin/check /tmp/bin/probe /tmp/bin/pidof /tmp/bin/nft /tmp/init
cat > /tmp/etc/imports/general.preset <<'EOF'
# id: general
# ports_tcp: 443
[profile:Domain TLS]
--filter-tcp=443
--hostlist={{LIST_GENERAL}}
EOF
echo original.example > /tmp/etc/lists/autohostlist.txt
ctl set-toggle preset general
ctl set-toggle autohostlist 1
ctl set-toggle hooks_enabled 0
ctl set-toggle ubus_events 0

# Simulate rpcd (umask 077) with a brand-new Z2_RUN_DIR
rm -rf /tmp/rpcd-run
export Z2_RUN_DIR=/tmp/rpcd-run
umask 077

# 1) Apply must leave Z2_RUN_DIR traversable and lists readable by daemon
ctl apply
su -s /bin/sh daemon -c 'test -r /tmp/rpcd-run/lists/list-general.txt'

# 2) Strategy tester must validate and run candidates cleanly under umask 077
ctl test start --mode custom --targets https://example.com --scope quick --timeout 2 --json > /tmp/test.out
if [ -s /tmp/mock.pid ]; then kill "$(cat /tmp/mock.pid)" 2>/dev/null || true; fi
grep -q '"state":"completed"' /tmp/rpcd-run/jobs/test.state.json
! grep -q 'validation_failed' /tmp/rpcd-run/jobs/test.state.json || exit 1
test -e /tmp/checked-dryrun
test -e /tmp/checked-runtime
test "$(cat /tmp/etc/lists/autohostlist.txt)" = original.example
""")
