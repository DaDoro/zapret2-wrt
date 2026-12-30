"""Verify service restoration around package-manager lifecycle scripts."""

from test_m6_packaging_and_ci import INSTALL_SH, _run_sh_script


def test_legacy_service_state_after_success_and_failure() -> None:
    # Older IPKs stopped and disabled the service from prerm on upgrade.
    # Run a fresh shell each time so set -e and the EXIT trap are exercised.
    scenario = r"""
set -eu
cd /tmp
sed '/^while \[ "\$#" -gt 0 \]; do/,$d' /ro/install.sh >installer-lib
cat >svc <<'EOF'
#!/bin/sh
case "$1" in
    enabled) test -f enabled ;;
    running) test -f running ;;
    enable) touch enabled ;;
    disable) rm -f enabled ;;
    start) touch running ;;
    stop) rm -f running ;;
    *) exit 99 ;;
esac
EOF
cat >upgrade <<'EOF'
#!/bin/sh
. ./installer-lib
svc=/tmp/svc
TMPDIR_Z2="$(mktemp -d)"
feed_file=/tmp/feed
key_file=/tmp/key
cp feed "$TMPDIR_Z2/old.feed"
cp key "$TMPDIR_Z2/old.key"
restore_feed=1
echo changed >feed
echo changed >key
install_packages sh -ec './svc stop; ./svc disable; exit "$1"' package-manager "$1"
restore_feed=0
EOF
chmod +x svc
for enabled in 0 1; do
    for running in 0 1; do
        for failure in 0 42; do
            ./svc disable
            ./svc stop
            [ "$enabled" = 0 ] || ./svc enable
            [ "$running" = 0 ] || ./svc start
            echo original >feed
            echo original >key
            rc=0
            sh upgrade "$failure" || rc=$?
            [ "$rc" = "$failure" ]
            if ./svc enabled; then actual=1; else actual=0; fi
            [ "$enabled" = "$actual" ]
            if ./svc running; then actual=1; else actual=0; fi
            [ "$running" = "$actual" ]
            if [ "$failure" = 0 ]; then expected=changed; else expected=original; fi
            [ "$(cat feed)" = "$expected" ] && [ "$(cat key)" = "$expected" ] || exit 1
        done
    done
done
"""
    result = _run_sh_script(scenario, mounts={INSTALL_SH: ("/ro/install.sh", "ro")})
    assert result.returncode == 0, (result.stdout, result.stderr)
