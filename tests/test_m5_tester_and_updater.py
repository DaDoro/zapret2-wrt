"""Tests for zapret2-wrt Stage M5 (strategy tester, updater, security checks, cron sync, RPCD methods)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PKG_FILES_DIR = REPO_ROOT / "packages" / "zapret2-wrt" / "files"
SHARE_DIR = PKG_FILES_DIR / "usr" / "share" / "zapret2-wrt"
LIB_DIR = SHARE_DIR / "lib"
CTL_PATH = PKG_FILES_DIR / "usr" / "bin" / "zapret2-ctl"
RPCD_PATH = REPO_ROOT / "luci-app-zapret2-wrt" / "root" / "usr" / "libexec" / "rpcd" / "zapret2"
DOCKER_TEST_IMAGE = "nginx:1.27-alpine"


def _docker_available() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        proc = subprocess.run(
            ["docker", "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _docker_image_present(image: str) -> bool:
    if not _docker_available():
        return False
    try:
        proc = subprocess.run(
            ["docker", "image", "inspect", image],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _run_sh_script(
    script_text: str,
    *,
    mounts: dict[Path, tuple[str, str]] | None = None,
    env: dict[str, str] | None = None,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    """Run a BusyBox ash script in Docker nginx:1.27-alpine using binary UTF-8 stdin bytes."""
    payload = script_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    if not _docker_image_present(DOCKER_TEST_IMAGE):
        pytest.skip(f"Docker image {DOCKER_TEST_IMAGE} not available")

    cmd: list[str] = ["docker", "run", "--rm", "-i"]
    if mounts:
        for host_path, (container_path, mode) in mounts.items():
            cmd.extend(["-v", f"{host_path.resolve().as_posix()}:{container_path}:{mode}"])
    if env:
        for key, value in env.items():
            cmd.extend(["-e", f"{key}={value}"])
    cmd.extend([DOCKER_TEST_IMAGE, "sh"])

    proc = subprocess.run(cmd, input=payload, capture_output=True, timeout=timeout)
    return subprocess.CompletedProcess(
        proc.args,
        proc.returncode,
        proc.stdout.decode("utf-8", errors="replace"),
        proc.stderr.decode("utf-8", errors="replace"),
    )


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace("\r\n", "\n").replace("\r", "\n"))


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _extract_sections(stdout: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current: str | None = None
    buf: list[str] = []
    for line in stdout.splitlines():
        if line.startswith("@@") and line.endswith("@@") and len(line) > 4:
            if current is not None:
                sections[current] = "\n".join(buf)
            current = line[2:-2]
            buf = []
        elif current is not None:
            buf.append(line)
    if current is not None:
        sections[current] = "\n".join(buf)
    return sections


def _make_uci_config(
    *,
    enabled: int = 1,
    mode: str = "preset",
    preset: str = "general",
    youtube_ws: str = "disabled",
    presets_repo: str = "USER/zapret2-wrt",
    auto_update_lists: int = 0,
    auto_update_interval: int = 24,
) -> str:
    return (
        "config main 'main'\n"
        f"\toption enabled '{enabled}'\n"
        f"\toption mode '{mode}'\n"
        f"\toption preset '{preset}'\n"
        "\toption autohostlist '0'\n"
        "\toption debug_log '0'\n"
        "\n"
        "config flowseal 'flowseal'\n"
        "\toption game_filter 'disabled'\n"
        "\toption game_ports_tcp '1024-65535'\n"
        "\toption game_ports_udp '1024-65535'\n"
        "\toption ipset_mode 'none'\n"
        f"\toption youtube_ws '{youtube_ws}'\n"
        "\toption active_fake_discord 'ACTIVE_DISCORD_UDP'\n"
        "\toption active_fake_game 'ACTIVE_GAME_UDP'\n"
        "\n"
        "config network 'network'\n"
        "\toption flowoffload 'hardware'\n"
        "\toption auto_ports '1'\n"
        "\toption extra_ports_tcp ''\n"
        "\toption extra_ports_udp ''\n"
        "\n"
        "config hooks 'hooks'\n"
        "\toption enabled '1'\n"
        "\toption ubus_events '0'\n"
        "\toption watchdog '0'\n"
        "\toption watchdog_interval '5'\n"
        "\n"
        "config updates 'updates'\n"
        f"\toption presets_repo '{presets_repo}'\n"
        f"\toption auto_update_lists '{auto_update_lists}'\n"
        f"\toption auto_update_interval '{auto_update_interval}'\n"
    )


def _make_preset(preset_id: str, name: str, comment: str = "fixture", supports_ws: bool = True) -> str:
    ws_val = "true" if supports_ws else "false"
    return (
        f"# id: {preset_id}\n"
        f"# name: {name}\n"
        "# ports_tcp: 80,443\n"
        "# ports_udp: 443\n"
        "# tags: general\n"
        f"# supports_youtube_ws: {ws_val}\n"
        "\n"
        "[global]\n"
        f"--comment={comment}\n"
        "\n"
        "[profile: tcp_443]\n"
        "--filter-tcp=80,443\n"
        "--lua-desync=multisplit:pos=1\n"
    )


def _make_tar_gz_bytes(builder: Any) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.GNU_FORMAT) as tf:
        builder(tf)
    return buf.getvalue()


def _add_tar_file(tf: tarfile.TarFile, name: str, data: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name=name)
    info.size = len(data)
    info.mode = mode
    info.type = tarfile.REGTYPE
    tf.addfile(info, io.BytesIO(data))


def _add_tar_symlink(tf: tarfile.TarFile, name: str, linkname: str) -> None:
    info = tarfile.TarInfo(name=name)
    info.type = tarfile.SYMTYPE
    info.linkname = linkname
    info.mode = 0o777
    tf.addfile(info)


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sandbox_bootstrap_lines(work_dir: str = "/tmp/z2_m5") -> list[str]:
    return [
        f'WORK="{work_dir}"',
        'rm -rf "$WORK"',
        'mkdir -p "$WORK/bin" "$WORK/share/lib" "$WORK/share/presets" "$WORK/share/lists" "$WORK/share/fakes" "$WORK/share/lua" "$WORK/etc/lists" "$WORK/etc/fakes" "$WORK/etc/presets" "$WORK/etc/hooks.d" "$WORK/run/jobs" "$WORK/mockbin" "$WORK/init.d"',
        'cp /ro/lib/*.sh "$WORK/share/lib/"',
        'cp /ro/ctl "$WORK/bin/zapret2-ctl"',
        'chmod +x "$WORK/bin/zapret2-ctl"',
        'cp /ro/rpcd "$WORK/bin/rpcd-zapret2"',
        'chmod +x "$WORK/bin/rpcd-zapret2"',
        'printf "0.5.0\\n" > "$WORK/share/VERSION"',
        'touch "$WORK/share/lists/list-general.txt" "$WORK/share/lists/list-google.txt" "$WORK/share/lists/list-exclude.txt" "$WORK/share/lists/ipset-all.txt" "$WORK/share/lists/ipset-exclude.txt"',
        'export Z2_SHARE_DIR="$WORK/share"',
        'export Z2_ETC_DIR="$WORK/etc"',
        'export Z2_RUN_DIR="$WORK/run"',
        'export Z2_JOBS_DIR="$WORK/run/jobs"',
        'export Z2_UCI_FILE="$WORK/etc/zapret2.uci"',
        'export Z2_CTL="$WORK/bin/zapret2-ctl"',
        'export Z2_INIT_SCRIPT="$WORK/init.d/zapret2-wrt"',
        'export Z2_NFQWS2="$WORK/mockbin/nfqws2"',
        'export Z2_CRONTAB_FILE="$WORK/etc/crontabs/root"',
        'export Z2_CRON_INIT="$WORK/init.d/cron"',
        'export Z2_TEST_SETTLE_SEC=0',
        'export Z2_HOOKS_SYNC=1',
        'export PATH="$WORK/mockbin:$PATH"',
    ]


def _tester_service() -> list[str]:
    """Model init, pidof, NFQUEUE and actual nft output as one running state."""
    return [
        'export Z2_NFQUEUE_PROC="$WORK/queue"',
        'export Z2_TEST_GGC_DISCOVER=0',
        'touch "$Z2_NFQUEUE_PROC"',
        """cat > "$WORK/mockbin/pidof" <<'EOF'
#!/bin/sh
[ "$1" = nfqws2 ] && cat "$WORK/service.pid"
EOF
cat > "$WORK/mockbin/nft" <<'EOF'
#!/bin/sh
test -e "$WORK/service.pid" || exit 1
test ! -e "$WORK/no_rules" || exit 0
echo 'tcp dport 443 ct original packets 1 counter packets 12 bytes 800 queue flags bypass to 200 comment "z2_tcp_out"'
echo 'udp dport 443 ct original packets 1 counter packets 8 bytes 200 queue num 200 bypass comment "z2_udp_out"'
EOF
cat > "$Z2_INIT_SCRIPT" <<'EOF'
#!/bin/sh
echo "$1" >> "$WORK/service.log"
if [ "$1" = stop ] && [ -f "$WORK/fail_stop" ]; then exit 1; fi
if [ "$1" = restart ] && [ -f "$WORK/fail_restart" ]; then exit 1; fi
if [ -f "$WORK/service.pid" ]; then kill "$(cat "$WORK/service.pid")"; fi
rm -f "$WORK/service.pid"
: > "$Z2_NFQUEUE_PROC"
if [ "$1" = restart ]; then
    sleep 120 </dev/null >/dev/null 2>&1 &
    echo "$!" > "$WORK/service.pid"
    echo '200 1234 0 2 65535 0 0 1 1' > "$Z2_NFQUEUE_PROC"
fi
exit 0
EOF
export WORK
chmod +x "$WORK/mockbin/pidof" "$WORK/mockbin/nft" "$Z2_INIT_SCRIPT" """,
    ]


def test_m5_syntax_check() -> None:
    """All M5 shell scripts pass BusyBox ash sh -n syntax checks."""
    mounts = {
        LIB_DIR: ("/ro/lib", "ro"),
        CTL_PATH: ("/ro/ctl", "ro"),
        RPCD_PATH: ("/ro/rpcd", "ro"),
    }
    script = "\n".join(
        [
            "set -eu",
            "sh -n /ro/lib/tester.sh",
            "sh -n /ro/lib/updater.sh",
            "sh -n /ro/lib/status.sh",
            "sh -n /ro/ctl",
            "sh -n /ro/rpcd",
            "echo OK",
        ]
    )
    proc = _run_sh_script(script, mounts=mounts)
    assert proc.returncode == 0, f"syntax check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert proc.stdout.strip() == "OK"


def test_strategy_tester_sync_restore_and_hooks() -> None:
    """Sync quick test scores strategies, sorts results, writes report, restores UCI, and emits only test_finished."""
    with tempfile.TemporaryDirectory(prefix="z2_m5_sync_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(
            tmp_dir / "uci",
            _make_uci_config(mode="preset", preset="general", youtube_ws="ws-disorder"),
        )
        _write_lf(tmp_dir / "general.preset", _make_preset("general", "General"))
        _write_lf(tmp_dir / "general_ALT13.preset", _make_preset("general_ALT13", "General ALT13"))
        _write_lf(
            tmp_dir / "targets.txt",
            (
                'T1 = "https://t1.example.com"\n'
                'T2 = "https://t2.example.com"\n'
                'T3 = "https://t3.example.com"\n'
                'T4 = "https://t4.example.com"\n'
            ),
        )
        # Mock probe: baseline=1/4, general=2/4, general_ALT13=4/4
        mock_probe = (
            "#!/bin/sh\n"
            'url="$1"\n'
            'cand="${3:-}"\n'
            'case "$cand:$url" in\n'
            '  baseline:https://t1.example.com) echo "ok 200 120 ok" ;;\n'
            '  general:https://t1.example.com|general:https://t2.example.com) echo "ok 200 80 ok" ;;\n'
            '  general_ALT13:*) echo "ok 200 40 ok" ;;\n'
            '  *) echo "fail 0 300 timeout" ;;\n'
            'esac\n'
        )
        mock_nfqws2 = "#!/bin/sh\nexit 0\n"
        mock_hook = (
            "#!/bin/sh\n"
            'printf "%s|%s\\n" "${Z2_EVENT:-}" "${Z2_REASON:-}" >> "$Z2_RUN_DIR/events.log"\n'
        )
        _write_lf(tmp_dir / "probe", mock_probe)
        _write_lf(tmp_dir / "nfqws2", mock_nfqws2)
        _write_lf(tmp_dir / "10-events.sh", mock_hook)

        mounts = {
            LIB_DIR: ("/ro/lib", "ro"),
            CTL_PATH: ("/ro/ctl", "ro"),
            RPCD_PATH: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines("/tmp/z2_m5_sync"),
                'cp /ro/tmp/uci "$Z2_UCI_FILE"',
                'cp /ro/tmp/general.preset "$Z2_ETC_DIR/presets/general.preset"',
                'cp /ro/tmp/general_ALT13.preset "$Z2_ETC_DIR/presets/general_ALT13.preset"',
                'cp /ro/tmp/targets.txt "$Z2_ETC_DIR/targets.txt"',
                'cp /ro/tmp/probe "$WORK/mockbin/probe"',
                'cp /ro/tmp/nfqws2 "$Z2_NFQWS2"',
                'cp /ro/tmp/10-events.sh "$Z2_ETC_DIR/hooks.d/10-events.sh"',
                'chmod +x "$WORK/mockbin/probe" "$Z2_NFQWS2" "$Z2_ETC_DIR/hooks.d/10-events.sh"',
                'export Z2_TEST_PROBE_CMD="$WORK/mockbin/probe"',
                *_tester_service(),
                'echo "@@TEST_RESULT@@"',
                'sh "$Z2_CTL" test start --mode quick --timeout 3 --json',
                'echo "@@REPORT@@"',
                'cat "$Z2_JOBS_DIR/test.report.txt"',
                'echo "@@UCI_AFTER@@"',
                'cat "$Z2_UCI_FILE"',
                'echo "@@EVENTS@@"',
                'cat "$Z2_RUN_DIR/events.log"',
                'echo "@@LOCK_EXISTS@@"',
                'test -e "$Z2_JOBS_DIR/test.lock" && echo YES || echo NO',
                'echo "@@APPLIED@@"',
                'if sh "$Z2_CTL" test apply general; then exit 1; fi',
                'if sh "$Z2_CTL" test apply general_ALT13 disabled; then exit 1; fi',
                'sh "$Z2_CTL" test apply general_ALT13',
                'cat "$Z2_UCI_FILE"',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"sync tester failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)
        res = json.loads(sec["TEST_RESULT"])
        assert res["state"] == "completed"
        assert res["is_running"] is False
        assert res["baseline_score"] == 1
        assert res["total_targets"] == 4
        assert res["best_strategy"] == "general_ALT13"
        assert res["best_score"] == 4
        assert res["best_delta"] == 3
        assert res["restored"] is True

        rows = res["results"]
        assert [(r["id"], r["passed"]) for r in rows] == [
            ("general_ALT13", 4),
            ("general", 2),
            ("baseline", 1),
        ]

        assert sec["REPORT"].strip() != ""
        assert "general_ALT13" in sec["REPORT"]
        assert "4/4" in sec["REPORT"]

        uci_after = sec["UCI_AFTER"]
        assert "option mode 'preset'" in uci_after
        assert "option preset 'general'" in uci_after
        assert "option youtube_ws 'ws-disorder'" in uci_after

        events = [ln.split("|", 1)[0] for ln in sec["EVENTS"].splitlines() if ln.strip()]
        assert "test_finished" in events
        for forbidden in ("started", "stopped", "reloaded"):
            assert forbidden not in events, f"unexpected intermediate event emitted: {events}"

        assert sec["LOCK_EXISTS"].strip() == "NO"
        assert "option preset 'general_ALT13'" in sec["APPLIED"]
        assert "option youtube_ws 'ws-disorder'" in sec["APPLIED"]


def test_strategy_tester_locking_and_cancel() -> None:
    """Background test holds lock, blocks concurrent test start & apply, cancels cleanly and restores UCI."""
    with tempfile.TemporaryDirectory(prefix="z2_m5_lock_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(
            tmp_dir / "uci",
            _make_uci_config(mode="preset", preset="general", youtube_ws="ws-fake"),
        )
        _write_lf(tmp_dir / "general.preset", _make_preset("general", "General"))
        _write_lf(tmp_dir / "general_ALT13.preset", _make_preset("general_ALT13", "General ALT13"))
        _write_lf(
            tmp_dir / "targets.txt",
            (
                'T1 = "https://t1.example.com"\n'
                'T2 = "https://t2.example.com"\n'
                'T3 = "https://t3.example.com"\n'
                'T4 = "https://t4.example.com"\n'
            ),
        )
        slow_probe = "#!/bin/sh\nsleep 1\necho 'ok 200 100 ok'\n"
        mock_nfqws2 = "#!/bin/sh\nexit 0\n"
        _write_lf(tmp_dir / "probe", slow_probe)
        _write_lf(tmp_dir / "nfqws2", mock_nfqws2)

        mounts = {
            LIB_DIR: ("/ro/lib", "ro"),
            CTL_PATH: ("/ro/ctl", "ro"),
            RPCD_PATH: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines("/tmp/z2_m5_lock"),
                'cp /ro/tmp/uci "$Z2_UCI_FILE"',
                'cp /ro/tmp/general.preset "$Z2_ETC_DIR/presets/general.preset"',
                'cp /ro/tmp/general_ALT13.preset "$Z2_ETC_DIR/presets/general_ALT13.preset"',
                'cp /ro/tmp/targets.txt "$Z2_ETC_DIR/targets.txt"',
                'cp /ro/tmp/probe "$WORK/mockbin/probe"',
                'cp /ro/tmp/nfqws2 "$Z2_NFQWS2"',
                'chmod +x "$WORK/mockbin/probe" "$Z2_NFQWS2"',
                'export Z2_TEST_PROBE_CMD="$WORK/mockbin/probe"',
                *_tester_service(),
                'echo "@@BG_START@@"',
                'sh "$Z2_CTL" test start --mode quick --timeout 3 --bg --json',
                # Cancel during measurement, after the first actual stop. When
                # cancelled before this point no restoration is necessary.
                'until [ -s "$WORK/service.log" ]; do sleep 0.1; done',
                'echo "@@SECOND_START_RC@@"',
                'second_rc=0',
                'second_out="$(sh "$Z2_CTL" test start --mode quick --timeout 3 --json 2>&1)" || second_rc=$?',
                'echo "$second_rc"',
                'echo "@@SECOND_START_OUT@@"',
                'printf "%s\\n" "$second_out"',
                'echo "@@APPLY_RC@@"',
                'apply_rc=0',
                'apply_out="$(sh "$Z2_CTL" apply 2>&1)" || apply_rc=$?',
                'echo "$apply_rc"',
                'echo "@@APPLY_OUT@@"',
                'printf "%s\\n" "$apply_out"',
                'echo "@@STOP_OUT@@"',
                'sh "$Z2_CTL" test stop --json',
                'echo "@@STATUS_AFTER_STOP@@"',
                'sh "$Z2_CTL" test status --json',
                'echo "@@UCI_AFTER@@"',
                'cat "$Z2_UCI_FILE"',
                'echo "@@LOCK_EXISTS@@"',
                'test -e "$Z2_JOBS_DIR/test.lock" && echo YES || echo NO',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts, timeout=60)
        assert proc.returncode == 0, f"lock/cancel test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)
        bg = json.loads(sec["BG_START"])
        assert bg["ok"] is True
        assert bg["started"] is True

        assert int(sec["SECOND_START_RC"].strip()) != 0
        second_err = json.loads(sec["SECOND_START_OUT"])
        assert second_err["ok"] is False
        assert "running" in second_err["error"].lower()

        assert int(sec["APPLY_RC"].strip()) != 0
        assert "strategy test is running" in sec["APPLY_OUT"]

        stop_res = json.loads(sec["STOP_OUT"])
        assert stop_res == {"ok": True, "stopped": True}

        st_after = json.loads(sec["STATUS_AFTER_STOP"])
        assert st_after["state"] == "cancelled"
        assert st_after["is_running"] is False
        assert st_after["restored"] is True

        uci_after = sec["UCI_AFTER"]
        assert "option mode 'preset'" in uci_after
        assert "option preset 'general'" in uci_after
        assert "option youtube_ws 'ws-fake'" in uci_after

        assert sec["LOCK_EXISTS"].strip() == "NO"


def test_strategy_tester_youtube_and_custom_modes() -> None:
    """youtube mode tests all 4 youtube_ws variants; custom mode caps at 30 and rejects unsafe URLs."""
    with tempfile.TemporaryDirectory(prefix="z2_m5_modes_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(
            tmp_dir / "uci",
            _make_uci_config(mode="preset", preset="general", youtube_ws="disabled"),
        )
        _write_lf(tmp_dir / "general.preset", _make_preset("general", "General", supports_ws=True))

        # Include unsafe entries before 35 valid URLs so both rejection and cap are verified.
        custom_lines = [
            "javascript:alert(1)",
            "https://evil.example/a;b",
            "https://evil.example/c|d",
        ] + [f"https://t{i:02d}.example.com" for i in range(1, 36)]
        _write_lf(tmp_dir / "custom_targets.txt", "\n".join(custom_lines) + "\n")

        # Also check standalone `; rm -rf /` tokenization behavior through tester.sh helper.
        _write_lf(tmp_dir / "bad_semi_space.txt", "; rm -rf /\njavascript:alert(1)\n")

        mock_probe = "#!/bin/sh\necho 'ok 200 50 ok'\n"
        mock_nfqws2 = "#!/bin/sh\nexit 0\n"
        _write_lf(tmp_dir / "probe", mock_probe)
        _write_lf(tmp_dir / "nfqws2", mock_nfqws2)

        mounts = {
            LIB_DIR: ("/ro/lib", "ro"),
            CTL_PATH: ("/ro/ctl", "ro"),
            RPCD_PATH: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines("/tmp/z2_m5_modes"),
                'cp /ro/tmp/uci "$Z2_UCI_FILE"',
                'cp /ro/tmp/general.preset "$Z2_ETC_DIR/presets/general.preset"',
                'cp /ro/tmp/probe "$WORK/mockbin/probe"',
                'cp /ro/tmp/nfqws2 "$Z2_NFQWS2"',
                'chmod +x "$WORK/mockbin/probe" "$Z2_NFQWS2"',
                'export Z2_TEST_PROBE_CMD="$WORK/mockbin/probe"',
                *_tester_service(),
                'echo "@@YOUTUBE_RES@@"',
                'sh "$Z2_CTL" test start --mode youtube --timeout 3 --json',
                '"$Z2_INIT_SCRIPT" restart',
                'echo "@@CUSTOM_RES@@"',
                'sh "$Z2_CTL" test start --mode custom --scope current --targets-file /ro/tmp/custom_targets.txt --timeout 3 --json',
                'echo "@@CUSTOM_ONLY_BAD_RC@@"',
                'bad_rc=0',
                'bad_out="$(sh "$Z2_CTL" test start --mode custom --scope current --targets "javascript:alert(1)" --timeout 3 --json 2>&1)" || bad_rc=$?',
                'echo "$bad_rc"',
                'echo "@@CUSTOM_ONLY_BAD_OUT@@"',
                'printf "%s\\n" "$bad_out"',
                'echo "@@CUSTOM_SEMI_SPACE_OUT@@"',
                'sh -c \'. "$Z2_SHARE_DIR/lib/common.sh"; . "$Z2_SHARE_DIR/lib/tester.sh"; _zt_normalize_custom_targets_stream < /ro/tmp/bad_semi_space.txt\'',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"modes test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        yt = json.loads(sec["YOUTUBE_RES"])
        assert yt["state"] == "completed"
        assert yt["best_strategy"] == ""  # tied with unfiltered baseline
        ws_variants = {r["youtube_ws"] for r in yt["results"] if not r["is_baseline"]}
        assert {"disabled", "ws-disorder", "ws-disorder2", "ws-fake"}.issubset(ws_variants)

        cust = json.loads(sec["CUSTOM_RES"])
        assert cust["state"] == "completed"
        assert cust["total_targets"] == 30
        assert cust["restored"] is None
        assert cust["initial_score"] == 30
        assert len(cust["results"]) == 1
        base_row = cust["results"][0]
        assert not base_row["is_baseline"]
        assert len(base_row["targets"]) == 30
        urls = [t["url"] for t in base_row["targets"]]
        assert all(u.startswith("https://t") and u.endswith(".example.com") for u in urls)
        assert not any("javascript:" in u or ";" in u or "|" in u for u in urls)

        assert int(sec["CUSTOM_ONLY_BAD_RC"].strip()) != 0
        bad_res = json.loads(sec["CUSTOM_ONLY_BAD_OUT"])
        assert bad_res["ok"] is False

        # Ensure javascript:alert(1) is never emitted; record note if bare tokens slip through.
        assert "javascript:" not in sec["CUSTOM_SEMI_SPACE_OUT"]


def test_updater_check_install_security_and_cron() -> None:
    """Updater checks remote versions, verifies SHA-256 & tar safety, rolls back on validation failure, and syncs cron."""
    with tempfile.TemporaryDirectory(prefix="z2_m5_upd_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(
            tmp_dir / "uci_default",
            _make_uci_config(preset="general", presets_repo="USER/zapret2-wrt", auto_update_lists=0),
        )
        _write_lf(
            tmp_dir / "uci_cron_on",
            _make_uci_config(preset="general", presets_repo="USER/zapret2-wrt", auto_update_lists=1, auto_update_interval=12),
        )
        _write_lf(
            tmp_dir / "uci_cron_off",
            _make_uci_config(preset="general", presets_repo="USER/zapret2-wrt", auto_update_lists=0, auto_update_interval=12),
        )
        _write_lf(tmp_dir / "orig_general.preset", _make_preset("general", "Original General", comment="orig"))
        _write_lf(tmp_dir / "orig_manifest.json", json.dumps({"version": "2026.01.01", "presets_count": 1}) + "\n")
        _write_lf(tmp_dir / "user_list.txt", "my-custom.example.com\n")
        _write_lf(tmp_dir / "crontab_base", "0 4 * * * /usr/bin/other\n")

        # 1. Valid remote bundle
        remote_manifest = (json.dumps({"version": "2026.12.20", "presets_count": 2}) + "\n").encode("utf-8")
        good_bundle = _make_tar_gz_bytes(
            lambda tf: (
                _add_tar_file(tf, "manifest.json", remote_manifest),
                _add_tar_file(
                    tf,
                    "presets/general.preset",
                    _make_preset("general", "Updated General", comment="updated").encode("utf-8"),
                ),
                _add_tar_file(
                    tf,
                    "presets/general_ALT13.preset",
                    _make_preset("general_ALT13", "Updated ALT13", comment="alt13").encode("utf-8"),
                ),
            )
        )
        good_hash = _sha256_hex(good_bundle)
        good_sums = f"{good_hash}  presets-bundle.tar.gz\n".encode("utf-8")
        wrong_sums = f"{'0' * 64}  presets-bundle.tar.gz\n".encode("utf-8")

        # 2. Traversal bundle with valid SHA-256
        trav_bundle = _make_tar_gz_bytes(
            lambda tf: (
                _add_tar_file(tf, "manifest.json", remote_manifest),
                _add_tar_file(tf, "../etc/passwd", b"root:x:0:0:::\n"),
            )
        )
        trav_sums = f"{_sha256_hex(trav_bundle)}  presets-bundle.tar.gz\n".encode("utf-8")

        # 3. Symlink bundle with valid SHA-256
        sym_bundle = _make_tar_gz_bytes(
            lambda tf: (
                _add_tar_file(tf, "manifest.json", remote_manifest),
                _add_tar_symlink(tf, "presets/evil.preset", "/etc/passwd"),
            )
        )
        sym_sums = f"{_sha256_hex(sym_bundle)}  presets-bundle.tar.gz\n".encode("utf-8")

        _write_bytes(tmp_dir / "repo_good" / "manifest.json", remote_manifest)
        _write_bytes(tmp_dir / "repo_good" / "presets-bundle.tar.gz", good_bundle)
        _write_bytes(tmp_dir / "repo_good" / "SHA256SUMS", good_sums)

        _write_bytes(tmp_dir / "repo_badhash" / "presets-bundle.tar.gz", good_bundle)
        _write_bytes(tmp_dir / "repo_badhash" / "SHA256SUMS", wrong_sums)

        _write_bytes(tmp_dir / "repo_trav" / "presets-bundle.tar.gz", trav_bundle)
        _write_bytes(tmp_dir / "repo_trav" / "SHA256SUMS", trav_sums)

        _write_bytes(tmp_dir / "repo_sym" / "presets-bundle.tar.gz", sym_bundle)
        _write_bytes(tmp_dir / "repo_sym" / "SHA256SUMS", sym_sums)

        # Stub fetch reads from $MOCK_REPO_DIR/<basename>
        stub_fetch = (
            "#!/bin/sh\n"
            'url="$1"\n'
            'out="$2"\n'
            'name="${url##*/}"\n'
            'src="$MOCK_REPO_DIR/$name"\n'
            '[ -f "$src" ] || exit 1\n'
            'cp "$src" "$out"\n'
        )
        # Mock nfqws2 fails on --dry-run when $FAIL_DRY_RUN=1
        mock_nfqws2 = (
            "#!/bin/sh\n"
            'if [ "${1:-}" = "--version" ]; then echo "nfqws2 v1.0.9"; exit 0; fi\n'
            'arg="${1:-}"\n'
            'case "$arg" in\n'
            '  @*)\n'
            '    f="${arg#@}"\n'
            '    if [ "${FAIL_DRY_RUN:-0}" = "1" ] && [ -f "$f" ] && grep -q "^--dry-run$" "$f"; then\n'
            '      echo "mock dry-run failure" >&2\n'
            '      exit 1\n'
            '    fi\n'
            '    ;;\n'
            'esac\n'
            "exit 0\n"
        )
        _write_lf(tmp_dir / "stub_fetch", stub_fetch)
        _write_lf(tmp_dir / "nfqws2", mock_nfqws2)

        mounts = {
            LIB_DIR: ("/ro/lib", "ro"),
            CTL_PATH: ("/ro/ctl", "ro"),
            RPCD_PATH: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines("/tmp/z2_m5_upd"),
                'cp /ro/tmp/uci_default "$Z2_UCI_FILE"',
                'cp /ro/tmp/orig_general.preset "$Z2_ETC_DIR/presets/general.preset"',
                'cp /ro/tmp/orig_manifest.json "$Z2_ETC_DIR/presets/manifest.json"',
                'cp /ro/tmp/user_list.txt "$Z2_ETC_DIR/lists/list-general-user.txt"',
                'cp /ro/tmp/stub_fetch "$WORK/mockbin/stub_fetch"',
                'cp /ro/tmp/nfqws2 "$Z2_NFQWS2"',
                'chmod +x "$WORK/mockbin/stub_fetch" "$Z2_NFQWS2"',
                'export Z2_FETCH_CMD="$WORK/mockbin/stub_fetch"',
                # 1. Default unconfigured check
                'echo "@@CHECK_UNCONFIG@@"',
                'MOCK_REPO_DIR=/ro/tmp/repo_good sh "$Z2_CTL" update check --json',
                # 2. Configured remote check
                'echo "@@CHECK_CONFIG@@"',
                'MOCK_REPO_DIR=/ro/tmp/repo_good sh "$Z2_CTL" update check --url https://mock.local --json',
                # 3. Wrong SHA-256 rejection
                'echo "@@BAD_HASH@@"',
                'rc=0; MOCK_REPO_DIR=/ro/tmp/repo_badhash sh "$Z2_CTL" update presets --url https://mock.local --no-apply --json || rc=$?; test "$rc" = 1',
                'echo "@@PRESET_AFTER_BAD_HASH@@"',
                'grep "^--comment=" "$Z2_ETC_DIR/presets/general.preset"',
                # 4. Path traversal rejection
                'echo "@@BAD_TRAV@@"',
                'rc=0; MOCK_REPO_DIR=/ro/tmp/repo_trav sh "$Z2_CTL" update presets --url https://mock.local --no-apply --json || rc=$?; test "$rc" = 1',
                # 5. Symlink rejection
                'echo "@@BAD_SYM@@"',
                'rc=0; MOCK_REPO_DIR=/ro/tmp/repo_sym sh "$Z2_CTL" update presets --url https://mock.local --no-apply --json || rc=$?; test "$rc" = 1',
                # 6. Validation failure -> rollback
                'echo "@@VAL_FAIL_ROLLBACK@@"',
                'FAIL_DRY_RUN=1 MOCK_REPO_DIR=/ro/tmp/repo_good sh "$Z2_CTL" update presets --url https://mock.local --no-apply --json || test $? = 1',
                'echo "@@PRESET_AFTER_ROLLBACK@@"',
                'grep "^--comment=" "$Z2_ETC_DIR/presets/general.preset"',
                # 7. Valid update installs and preserves user list
                'echo "@@GOOD_UPDATE@@"',
                'FAIL_DRY_RUN=0 MOCK_REPO_DIR=/ro/tmp/repo_good sh "$Z2_CTL" update presets --url https://mock.local --no-apply --json',
                'echo "@@MANIFEST_AFTER_GOOD@@"',
                'cat "$Z2_ETC_DIR/presets/manifest.json"',
                'echo "@@PRESET_AFTER_GOOD@@"',
                'grep "^--comment=" "$Z2_ETC_DIR/presets/presets/general.preset"',
                'echo "@@ALT13_EXISTS@@"',
                'test -f "$Z2_ETC_DIR/presets/presets/general_ALT13.preset" && echo YES || echo NO',
                'echo "@@USER_LIST_AFTER@@"',
                'cat "$Z2_ETC_DIR/lists/list-general-user.txt"',
                # 8. Cron auto-update sync
                'mkdir -p "$(dirname "$Z2_CRONTAB_FILE")"',
                'cp /ro/tmp/crontab_base "$Z2_CRONTAB_FILE"',
                'cp /ro/tmp/uci_cron_on "$Z2_UCI_FILE"',
                'sh "$Z2_CTL" update sync-cron',
                'echo "@@CRON_ON@@"',
                'cat "$Z2_CRONTAB_FILE"',
                'cp /ro/tmp/uci_cron_off "$Z2_UCI_FILE"',
                'sh "$Z2_CTL" update sync-cron',
                'echo "@@CRON_OFF@@"',
                'cat "$Z2_CRONTAB_FILE"',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"updater test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        unconf = json.loads(sec["CHECK_UNCONFIG"])
        assert unconf["ok"] is True
        assert unconf["configured"] is False

        conf = json.loads(sec["CHECK_CONFIG"])
        assert conf["ok"] is True
        assert conf["configured"] is True
        assert conf["presets_update_available"] is True
        assert conf["remote"]["presets"] == "2026.12.20"

        bad_hash = json.loads(sec["BAD_HASH"])
        assert bad_hash["ok"] is False
        assert "sha256" in bad_hash["error"].lower()
        assert sec["PRESET_AFTER_BAD_HASH"].strip() == "--comment=orig"

        bad_trav = json.loads(sec["BAD_TRAV"])
        assert bad_trav["ok"] is False
        assert "traversal" in bad_trav["error"].lower() or "unsafe" in bad_trav["error"].lower()

        bad_sym = json.loads(sec["BAD_SYM"])
        assert bad_sym["ok"] is False
        assert "link" in bad_sym["error"].lower() or "unsafe" in bad_sym["error"].lower()

        rb = json.loads(sec["VAL_FAIL_ROLLBACK"])
        assert rb["ok"] is False
        assert rb["rolled_back"] is False
        assert rb["state"] == "rejected"
        assert sec["PRESET_AFTER_ROLLBACK"].strip() == "--comment=orig"

        good = json.loads(sec["GOOD_UPDATE"])
        assert good["ok"] is True
        assert good["version"] == "2026.12.20"
        assert good["presets_count"] == 2
        assert good["sha256"] == good_hash
        assert good["applied"] is False
        assert json.loads(sec["MANIFEST_AFTER_GOOD"])["version"] == "2026.12.20"
        assert sec["PRESET_AFTER_GOOD"].strip() == "--comment=updated"
        assert sec["ALT13_EXISTS"].strip() == "YES"
        assert sec["USER_LIST_AFTER"].strip() == "my-custom.example.com"

        cron_on = sec["CRON_ON"].splitlines()
        assert "0 4 * * * /usr/bin/other" in cron_on
        upd_lines = [ln for ln in cron_on if "# zapret2-wrt-autoupdate" in ln]
        assert len(upd_lines) == 1
        assert "update due" in upd_lines[0]

        cron_off = sec["CRON_OFF"].splitlines()
        assert cron_off == ["0 4 * * * /usr/bin/other"]


def test_rpcd_m5_methods() -> None:
    """RPCD M5 methods forward exact arguments (incl. --targets-file, --url, --bg) and return JSON."""
    with tempfile.TemporaryDirectory(prefix="z2_m5_rpcd_") as tmp_str:
        tmp_dir = Path(tmp_str)
        stub_ctl = (
            "#!/bin/sh\n"
            'printf "ARGS=%s\\n" "$*" > "$STUB_LOG"\n'
            'if [ "${1:-}" = "test" ] && [ "${2:-}" = "report" ]; then\n'
            '  printf "Report line 1\\nReport line 2\\n"\n'
            '  exit 0\n'
            "fi\n"
            'prev=""\n'
            'for a in "$@"; do\n'
            '  if [ "$prev" = "--targets-file" ] && [ -f "$a" ]; then\n'
            '    printf "TARGETS=%s\\n" "$(tr "\\n" "," < "$a")" >> "$STUB_LOG"\n'
            "  fi\n"
            '  prev="$a"\n'
            "done\n"
            'printf \'{"ok":true,"stub":"%s"}\\n\' "${1:-}_${2:-}"\n'
            "exit 0\n"
        )
        _write_lf(tmp_dir / "stub_ctl", stub_ctl)

        payloads = {
            "empty": {},
            "test_start": {
                "mode": "custom",
                "timeout": 5,
                "targets": "https://a.example.com\nhttps://b.example.com\n",
            },
            "upd_url": {"url": "https://mock.local/releases"},
        }
        for key, obj in payloads.items():
            _write_lf(tmp_dir / f"req_{key}.json", json.dumps(obj))

        mounts = {
            RPCD_PATH: ("/ro/rpcd-zapret2", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                'WORK="/tmp/z2_m5_rpcd"',
                'rm -rf "$WORK"',
                'mkdir -p "$WORK/run"',
                'cp /ro/tmp/stub_ctl "$WORK/stub_ctl"',
                'cp /ro/rpcd-zapret2 "$WORK/rpcd-zapret2"',
                'chmod +x "$WORK/stub_ctl" "$WORK/rpcd-zapret2"',
                'export Z2_CTL="$WORK/stub_ctl"',
                'export Z2_RUN_DIR="$WORK/run"',
                'export STUB_LOG="$WORK/run/stub.log"',
                'run_call() { echo "@@$1@@"; sh "$WORK/rpcd-zapret2" call "$2" < "/ro/tmp/req_${3}.json"; echo "@@${1}_LOG@@"; cat "$STUB_LOG"; }',
                "run_call TEST_STATUS test_status empty",
                "run_call TEST_REPORT test_report empty",
                "run_call TEST_START test_start test_start",
                "run_call TEST_STOP test_stop empty",
                "run_call UPD_CHECK_NO_URL update_check empty",
                "run_call UPD_CHECK_URL update_check upd_url",
                "run_call UPD_PRESETS_NO_URL update_presets empty",
                "run_call UPD_PRESETS_URL update_presets upd_url",
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"rpcd M5 test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        assert json.loads(sec["TEST_STATUS"]) == {"ok": True, "stub": "test_status"}
        assert sec["TEST_STATUS_LOG"].strip() == "ARGS=test status --json"

        rep = json.loads(sec["TEST_REPORT"])
        assert rep["ok"] is True
        assert rep["exists"] is True
        assert rep["content"] == "Report line 1\nReport line 2\n"
        assert sec["TEST_REPORT_LOG"].strip() == "ARGS=test report"

        assert json.loads(sec["TEST_START"]) == {"ok": True, "stub": "test_start"}
        ts_log = sec["TEST_START_LOG"]
        assert "ARGS=test start --bg --json --mode custom --timeout 5 --targets-file " in ts_log
        assert "TARGETS=https://a.example.com,https://b.example.com," in ts_log

        assert json.loads(sec["TEST_STOP"]) == {"ok": True, "stub": "test_stop"}
        assert sec["TEST_STOP_LOG"].strip() == "ARGS=test stop --json"

        assert json.loads(sec["UPD_CHECK_NO_URL"]) == {"ok": True, "stub": "update_check"}
        assert sec["UPD_CHECK_NO_URL_LOG"].strip() == "ARGS=update check --json"

        assert json.loads(sec["UPD_CHECK_URL"]) == {"ok": True, "stub": "update_check"}
        assert sec["UPD_CHECK_URL_LOG"].strip() == "ARGS=update check --url https://mock.local/releases --json"

        assert json.loads(sec["UPD_PRESETS_NO_URL"]) == {"ok": True, "stub": "update_presets"}
        assert sec["UPD_PRESETS_NO_URL_LOG"].strip() == "ARGS=update presets --json"

        assert json.loads(sec["UPD_PRESETS_URL"]) == {"ok": True, "stub": "update_presets"}
        assert sec["UPD_PRESETS_URL_LOG"].strip() == "ARGS=update presets --url https://mock.local/releases --json"


def _make_preset_with_googlevideo(preset_id: str, name: str) -> str:
    return (
        f"# id: {preset_id}\n"
        f"# name: {name}\n"
        "# ports_tcp: 80,443\n"
        "# ports_udp: 443\n"
        "# tags: tcp_ts\n"
        "# supports_youtube_ws: true\n"
        "\n"
        "[global]\n"
        "--comment=gv-preset\n"
        "\n"
        "[profile:Googlevideo]\n"
        "--name=Googlevideo\n"
        "--filter-tcp=443\n"
        "--hostlist-domains=googlevideo.com\n"
        "--lua-desync=multisplit:pos=1\n"
        "\n"
        "[profile:Youtube]\n"
        "--name=Youtube\n"
        "--filter-tcp=443\n"
        "--lua-desync=multisplit:pos=1\n"
    )


def test_strategy_tester_ggc_discovery_and_targets() -> None:
    """GGC cluster parsing/cipher, dynamic discovery, fallback, dedup, and custom-mode exclusion."""
    with tempfile.TemporaryDirectory(prefix="z2_m5_ggc_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(
            tmp_dir / "targets_no_rr.txt",
            (
                'YouTubeWeb = "https://www.youtube.com"\n'
                'YouTubeVideoRedirect = "https://redirector.googlevideo.com"\n'
            ),
        )
        _write_lf(
            tmp_dir / "targets_with_rr.txt",
            (
                'YouTubeWeb = "https://www.youtube.com"\n'
                'YouTubeVideoRedirect = "https://redirector.googlevideo.com"\n'
                'YouTubeVideoGGC = "https://rr3---sn-custom01.googlevideo.com"\n'
            ),
        )
        _write_lf(
            tmp_dir / "custom_targets.txt",
            "redirector.googlevideo.com|https://redirector.googlevideo.com\n",
        )
        _write_lf(
            tmp_dir / "fetch_ok",
            "#!/bin/sh\necho '109.174.126.97 => comstar-ikt1 (109.174.126.0/24) [u]'\n",
        )
        _write_lf(
            tmp_dir / "fetch_fail",
            "#!/bin/sh\nexit 1\n",
        )
        _write_lf(
            tmp_dir / "dns_ok",
            "#!/bin/sh\n"
            'case "${1:-}" in\n'
            "  rr1---sn-jvhnu5g-p3ue.googlevideo.com) exit 0 ;;\n"
            "  rr1---sn-4g5e6nsz.googlevideo.com) exit 0 ;;\n"
            "  *) exit 1 ;;\n"
            "esac\n",
        )

        mounts = {
            LIB_DIR: ("/ro/lib", "ro"),
            CTL_PATH: ("/ro/ctl", "ro"),
            RPCD_PATH: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines("/tmp/z2_m5_ggc"),
                'cp /ro/tmp/fetch_ok "$WORK/mockbin/fetch_ok"',
                'cp /ro/tmp/fetch_fail "$WORK/mockbin/fetch_fail"',
                'cp /ro/tmp/dns_ok "$WORK/mockbin/dns_ok"',
                'chmod +x "$WORK/mockbin/fetch_ok" "$WORK/mockbin/fetch_fail" "$WORK/mockbin/dns_ok"',
                '. "$Z2_SHARE_DIR/lib/common.sh"',
                '. "$Z2_SHARE_DIR/lib/tester.sh"',
                'echo "@@CIPHER@@"',
                '_zt_ggc_encode_cluster "comstar-ikt1"',
                '_zt_ggc_encode_cluster "ertelecom-ufa1"',
                '_zt_ggc_encode_cluster "rostelecom-kzn1"',
                'echo "@@PARSE@@"',
                'printf "109.174.126.97 => comstar-ikt1 (109.174.126.0/24) [u]\\n" | _zt_parse_ggc_cluster',
                # Dynamic discovery in default (quick) mode
                'export Z2_TEST_GGC_DISCOVER=1',
                'export Z2_TEST_GGC_FETCH_CMD="$WORK/mockbin/fetch_ok"',
                'export Z2_TEST_DNS_CMD="$WORK/mockbin/dns_ok"',
                'cp /ro/tmp/targets_no_rr.txt "$Z2_ETC_DIR/targets.txt"',
                'echo "@@TARGETS_DEFAULT@@"',
                '_zt_build_targets quick "" "$WORK/out_default.txt"',
                'cat "$WORK/out_default.txt"',
                # Dynamic discovery in youtube mode
                'echo "@@TARGETS_YOUTUBE@@"',
                '_zt_build_targets youtube "" "$WORK/out_yt.txt"',
                'cat "$WORK/out_yt.txt"',
                # Fallback when report_mapping fails (rr1---sn-4g5ednsz fails DNS, rr1---sn-4g5e6nsz passes)
                'export Z2_TEST_GGC_FETCH_CMD="$WORK/mockbin/fetch_fail"',
                'echo "@@TARGETS_FALLBACK@@"',
                '_zt_build_targets quick "" "$WORK/out_fb.txt"',
                'cat "$WORK/out_fb.txt"',
                # No duplicate when targets.txt already has an rr*---sn-*.googlevideo.com entry
                'export Z2_TEST_GGC_FETCH_CMD="$WORK/mockbin/fetch_ok"',
                'cp /ro/tmp/targets_with_rr.txt "$Z2_ETC_DIR/targets.txt"',
                'echo "@@TARGETS_DEDUP@@"',
                '_zt_build_targets quick "" "$WORK/out_dedup.txt"',
                'cat "$WORK/out_dedup.txt"',
                # No GGC appended in custom mode
                'echo "@@TARGETS_CUSTOM@@"',
                '_zt_build_targets custom /ro/tmp/custom_targets.txt "$WORK/out_custom.txt"',
                'cat "$WORK/out_custom.txt"',
                # Ensure general_ALT9 is included in youtube mode candidates
                'printf "%s\\n" "# id: general_ALT9" "# name: general (ALT9)" "[profile:Googlevideo]" > "$Z2_ETC_DIR/presets/general_ALT9.preset"',
                'echo "@@YT_CANDS@@"',
                '_zt_build_candidates youtube quick preset general_ALT9 disabled "$WORK/cands_yt.txt"',
                'cat "$WORK/cands_yt.txt"',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"GGC discovery test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)
        assert sec["CIPHER"].splitlines() == [
            "jvhnu5g-p3ue",
            "xguxaxjvh-045e",
            "gvnuxaxjvh-31oe",
        ]
        assert sec["PARSE"].strip() == "comstar-ikt1"
        assert "YouTubeVideoGGC|https://rr1---sn-jvhnu5g-p3ue.googlevideo.com" in sec["TARGETS_DEFAULT"].splitlines()
        assert "YouTubeVideoGGC|https://rr1---sn-jvhnu5g-p3ue.googlevideo.com" in sec["TARGETS_YOUTUBE"].splitlines()
        assert "YouTubeVideoGGC|https://rr1---sn-4g5e6nsz.googlevideo.com" in sec["TARGETS_FALLBACK"].splitlines()

        dedup_lines = sec["TARGETS_DEDUP"].splitlines()
        assert "YouTubeVideoGGC|https://rr3---sn-custom01.googlevideo.com" in dedup_lines
        assert sum(1 for ln in dedup_lines if "YouTubeVideoGGC|" in ln) == 1

        assert sec["TARGETS_CUSTOM"].splitlines() == [
            "redirector.googlevideo.com|https://redirector.googlevideo.com"
        ]
        assert any("|general_ALT9|ws-disorder2|" in ln for ln in sec["YT_CANDS"].splitlines())


def test_strategy_tester_googlevideo_tiebreak() -> None:
    """Equal-score tie prefers [profile:Googlevideo] on YouTube targets, avg_ms on non-YouTube custom, and higher score always wins."""
    with tempfile.TemporaryDirectory(prefix="z2_m5_tie_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(
            tmp_dir / "uci",
            _make_uci_config(mode="preset", preset="general_FAKE_TLS_AUTO_ALT4", youtube_ws="disabled"),
        )
        _write_lf(
            tmp_dir / "general_ALT13.preset",
            _make_preset_with_googlevideo("general_ALT13", "general (ALT13)"),
        )
        _write_lf(
            tmp_dir / "general_FAKE_TLS_AUTO_ALT4.preset",
            _make_preset("general_FAKE_TLS_AUTO_ALT4", "general (FAKE TLS AUTO ALT4)"),
        )
        _write_lf(
            tmp_dir / "targets_yt.txt",
            (
                'YouTubeWeb = "https://www.youtube.com"\n'
                'YouTubeVideoRedirect = "https://redirector.googlevideo.com"\n'
                'YouTubeVideoGGC = "https://rr1---sn-jvhnu5g-p3ue.googlevideo.com"\n'
            ),
        )
        _write_lf(
            tmp_dir / "targets_non_yt.txt",
            "https://example.org\nhttps://example.net\n",
        )
        # Tie probe: both pass all targets; ALT4 is slightly faster (740ms vs 743ms).
        _write_lf(
            tmp_dir / "probe_tie",
            "#!/bin/sh\n"
            'cand="${3:-}"\n'
            'case "$cand" in\n'
            '  baseline) echo "fail 0 900 timeout" ;;\n'
            '  general_FAKE_TLS_AUTO_ALT4) echo "ok 200 740 ok" ;;\n'
            '  general_ALT13) echo "ok 200 743 ok" ;;\n'
            '  *) echo "fail 0 900 timeout" ;;\n'
            "esac\n",
        )
        # Score probe: ALT4 passes 3/3, ALT13 passes 2/3 -> ALT4 must win despite no Googlevideo profile.
        _write_lf(
            tmp_dir / "probe_score",
            "#!/bin/sh\n"
            'url="${1:-}"\n'
            'cand="${3:-}"\n'
            'case "$cand:$url" in\n'
            '  baseline:*) echo "fail 0 900 timeout" ;;\n'
            '  general_FAKE_TLS_AUTO_ALT4:*) echo "ok 200 740 ok" ;;\n'
            '  general_ALT13:*rr1---sn-*) echo "fail 0 900 timeout" ;;\n'
            '  general_ALT13:*) echo "ok 200 500 ok" ;;\n'
            '  *) echo "fail 0 900 timeout" ;;\n'
            "esac\n",
        )
        _write_lf(tmp_dir / "nfqws2", "#!/bin/sh\nexit 0\n")

        mounts = {
            LIB_DIR: ("/ro/lib", "ro"),
            CTL_PATH: ("/ro/ctl", "ro"),
            RPCD_PATH: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines("/tmp/z2_m5_tie"),
                'cp /ro/tmp/uci "$Z2_UCI_FILE"',
                'cp /ro/tmp/general_ALT13.preset "$Z2_ETC_DIR/presets/general_ALT13.preset"',
                'cp /ro/tmp/general_FAKE_TLS_AUTO_ALT4.preset "$Z2_ETC_DIR/presets/general_FAKE_TLS_AUTO_ALT4.preset"',
                'cp /ro/tmp/targets_yt.txt "$Z2_ETC_DIR/targets.txt"',
                'cp /ro/tmp/probe_tie "$WORK/mockbin/probe_tie"',
                'cp /ro/tmp/probe_score "$WORK/mockbin/probe_score"',
                'cp /ro/tmp/nfqws2 "$Z2_NFQWS2"',
                'chmod +x "$WORK/mockbin/probe_tie" "$WORK/mockbin/probe_score" "$Z2_NFQWS2"',
                # Case 1: Tie on YouTube targets -> ALT13 (has [profile:Googlevideo]) beats faster ALT4
                *_tester_service(),
                'echo "@@YT_TIE@@"',
                'Z2_TEST_PROBE_CMD="$WORK/mockbin/probe_tie" sh "$Z2_CTL" test start --mode quick --timeout 3 --json',
                # Case 2: Tie on non-YouTube custom targets -> faster ALT4 wins
                'echo "@@NON_YT_TIE@@"',
                'Z2_TEST_PROBE_CMD="$WORK/mockbin/probe_tie" sh "$Z2_CTL" test start --mode custom --scope quick --targets-file /ro/tmp/targets_non_yt.txt --timeout 3 --json',
                # Case 3: Higher score on YouTube targets -> ALT4 (3/3) beats ALT13 (2/3)
                'echo "@@YT_SCORE@@"',
                'Z2_TEST_PROBE_CMD="$WORK/mockbin/probe_score" sh "$Z2_CTL" test start --mode quick --timeout 3 --json',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"tie-break test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        yt_tie = json.loads(sec["YT_TIE"])
        assert yt_tie["best_strategy"] == "general_ALT13"
        assert [(r["id"], r["passed"], r["avg_ms"]) for r in yt_tie["results"]] == [
            ("general_ALT13", 3, 743),
            ("general_FAKE_TLS_AUTO_ALT4", 3, 740),
            ("baseline", 0, 900),
        ]

        non_yt_tie = json.loads(sec["NON_YT_TIE"])
        assert non_yt_tie["best_strategy"] == "general_FAKE_TLS_AUTO_ALT4"
        assert [(r["id"], r["passed"], r["avg_ms"]) for r in non_yt_tie["results"]] == [
            ("general_FAKE_TLS_AUTO_ALT4", 2, 740),
            ("general_ALT13", 2, 743),
            ("baseline", 0, 900),
        ]

        yt_score = json.loads(sec["YT_SCORE"])
        assert yt_score["best_strategy"] == "general_FAKE_TLS_AUTO_ALT4"
        assert yt_score["best_score"] == 3
        assert [(r["id"], r["passed"]) for r in yt_score["results"]] == [
            ("general_FAKE_TLS_AUTO_ALT4", 3),
            ("general_ALT13", 2),
            ("baseline", 0),
        ]


def _run_tester_scenario(script: str) -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="z2_test_failure_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "uci", _make_uci_config(mode="preset", preset="general"))
        _write_lf(tmp_dir / "general.preset", _make_preset("general", "General"))
        _write_lf(tmp_dir / "general_ALT13.preset", _make_preset("general_ALT13", "General ALT13"))
        mounts = {
            LIB_DIR: ("/ro/lib", "ro"),
            CTL_PATH: ("/ro/ctl", "ro"),
            RPCD_PATH: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        prepare = "\n".join(["set -eu", *_sandbox_bootstrap_lines(), *_tester_service()])
        proc = _run_sh_script(prepare + r"""
cp /ro/tmp/uci "$Z2_UCI_FILE"
cp /ro/tmp/*.preset "$WORK/share/presets/"
echo 'T1 = "https://t1.example.test"' > "$Z2_ETC_DIR/targets.txt"
printf '#!/bin/sh\nexit 0\n' > "$Z2_NFQWS2"
chmod +x "$Z2_NFQWS2"
export Z2_TEST_PROBE_CMD="$WORK/probe"
cat > "$WORK/probe" <<'EOF'
#!/bin/sh
echo "$3" >> "$WORK/probed"
if [ "$3" = baseline ]; then echo "fail 0 40 timeout"; else echo "ok 200 30 ok"; fi
EOF
chmod +x "$WORK/probe"
ctl() { sh "$Z2_CTL" "$@"; }
ctl render
cp "$Z2_RUN_DIR/ports.env" "$WORK/original"
""" + script + r"""
cmp "$Z2_RUN_DIR/ports.env" "$WORK/original"
cmp "$Z2_UCI_FILE" /ro/tmp/uci
""", mounts=mounts)
        assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
        return _extract_sections(proc.stdout)


def test_tester_rejects_failed_launch_and_restoration() -> None:
    results = _run_tester_scenario("""
touch "$WORK/fail_stop"
echo "@@STOP@@"
if ctl test start --json; then exit 1; fi
test ! -f "$WORK/probed"
rm "$WORK/fail_stop"
touch "$WORK/fail_restart"
echo "@@LAUNCH@@"
if ctl test start --json; then exit 1; fi
test "$(cat "$WORK/probed")" = baseline
rm "$WORK/fail_restart"
"$Z2_INIT_SCRIPT" restart
touch "$WORK/fail_restart"
echo "@@RESTORE@@"
if ctl test start --json; then exit 1; fi
""")
    stop = json.loads(results["STOP"])
    assert stop["error"] == "stop_failed" and stop["restored"] is False
    launch = json.loads(results["LAUNCH"])
    assert launch["error"] == "restart_failed" and launch["restored"] is True
    assert launch["best_strategy"] == ""
    assert not any(row["valid"] and not row["is_baseline"] for row in launch["results"])
    restore = json.loads(results["RESTORE"])
    assert restore["state"] == "error" and restore["restore_error"] == "restart_failed"
    assert restore["restored"] is False and restore["best_strategy"] == ""


def test_tester_isolation_and_killed_worker_recovery() -> None:
    results = _run_tester_scenario(r"""
"$Z2_INIT_SCRIPT" restart
cat > "$WORK/probe" <<'EOF'
#!/bin/sh
if [ "$3" = general_ALT13 ]; then touch "$WORK/measuring"; sleep 3; fi
echo "ok 200 30 ok"
EOF
ctl test start --bg --json > /dev/null
i=0
while [ ! -f "$WORK/measuring" ]; do
    i=$((i + 1))
    test "$i" -lt 100
    sleep 0.1
done
cmp "$Z2_UCI_FILE" /ro/tmp/uci
cmp "$Z2_RUN_DIR/ports.env" "$WORK/original"
ctl watchdog run
if ctl stop; then exit 1; fi
if ctl set-toggle preset general_ALT13; then exit 1; fi
test "$(wc -l < "$WORK/service.log")" -eq 3
kill -KILL "$(cat "$Z2_JOBS_DIR/test.pid")"
# No CLI call, watchdog, or LuCI poll to help recovery. The supervisor must
# restore the original process and publish the failure result by itself.
i=0
while [ -d "$Z2_JOBS_DIR/test.lock" ]; do
    i=$((i + 1))
    test "$i" -lt 100
    sleep 0.1
done
grep -q worker_lost "$Z2_JOBS_DIR/test.state.json"
echo "@@STATUS@@"
ctl test status --json
test "$(wc -l < "$WORK/service.log")" -eq 4
test ! -f "$Z2_JOBS_DIR/test.recover"
test ! -d "$Z2_JOBS_DIR/test.lock"
""")
    status = json.loads(results["STATUS"])
    assert status["state"] == "error" and status["error"] == "worker_lost"
    assert status["restored"] is True and status["best_strategy"] == ""


@pytest.mark.parametrize("phase", ["stop", "candidate"])
def test_killed_worker_waits_for_inflight_init(phase: str) -> None:
    """Orphaned init must finish before the supervisor restores the original service."""
    results = _run_tester_scenario('export SLOW_PHASE=' + phase + '\n' + r"""
"$Z2_INIT_SCRIPT" restart
mv "$Z2_INIT_SCRIPT" "$WORK/orig.init"
cat > "$Z2_INIT_SCRIPT" <<'EOF'
#!/bin/sh
case "$1:$Z2_RUN_DIR" in
    stop:*) phase=stop ;;
    restart:*/runtime) phase=candidate ;;
    *) phase=original ;;
esac
if [ "$phase" = "$SLOW_PHASE" ]; then
    touch "$WORK/measuring"
    sleep 2
fi
echo "$phase" >>"$WORK/order"
exec "$WORK/orig.init" "$1"
EOF
chmod +x "$Z2_INIT_SCRIPT"
ctl test start --bg --json >/dev/null
i=0
while [ ! -f "$WORK/measuring" ]; do
    i=$((i + 1))
    test "$i" -lt 100
    sleep 0.1
done
kill -KILL "$(cat "$Z2_JOBS_DIR/test.pid")"
i=0
while [ -d "$Z2_JOBS_DIR/test.lock" ]; do
    i=$((i + 1))
    test "$i" -lt 100
    sleep 0.1
done
echo "@@ORDER@@"
cat "$WORK/order"
echo "@@STATUS@@"
cat "$Z2_JOBS_DIR/test.state.json"
""")
    assert results["ORDER"].splitlines()[-2:] == [phase, "original"]
    status = json.loads(results["STATUS"])
    assert status["error"] == "worker_lost" and status["restored"] is True


def test_current_and_http_transport_criteria() -> None:
    results = _run_tester_scenario(r"""
"$Z2_INIT_SCRIPT" restart
unset Z2_TEST_PROBE_CMD
echo 'T2 = "https://t2.example.test"' >> "$Z2_ETC_DIR/targets.txt"
echo 'T3 = "https://t3.example.test"' >> "$Z2_ETC_DIR/targets.txt"
echo 'T4 = "https://t4.example.test"' >> "$Z2_ETC_DIR/targets.txt"
cat > "$WORK/mockbin/curl" <<'EOF'
#!/bin/sh
case "$*" in
    *t1.example.test*) echo '200 0.01'; exit 28 ;;
    *t2.example.test*) echo '403 0.01' ;;
    *t3.example.test*) echo '404 0.01' ;;
    *t4.example.test*) echo '200 0.01' ;;
esac
EOF
chmod +x "$WORK/mockbin/curl"
echo "@@CURRENT@@"
ctl test start --mode current --json
test "$(wc -l < "$WORK/service.log")" -eq 1
# Also verify uclient-fetch treats HTTP 404/403 responses as completed OK
rm -f "$WORK/mockbin/curl"
cat > "$WORK/mockbin/uclient-fetch" <<'EOF'
#!/bin/sh
case "$*" in
    *t1.example.test*) echo 'Connection timed out' >&2; exit 1 ;;
    *t2.example.test*) echo 'HTTP error 403' >&2; exit 1 ;;
    *t3.example.test*) echo 'HTTP error 404' >&2; exit 1 ;;
    *t4.example.test*) exit 0 ;;
esac
EOF
chmod +x "$WORK/mockbin/uclient-fetch"
echo "@@UCLIENT@@"
PATH="$WORK/mockbin:/bin:/usr/bin" sh -c '
    # Hide system curl if present so uclient-fetch branch runs
    if command -v curl >/dev/null 2>&1; then
        mkdir -p "$WORK/nocurl"
        for d in /bin /usr/bin; do
            for b in "$d"/*; do
                [ -e "$b" ] || continue
                [ "${b##*/}" = curl ] && continue
                ln -sf "$b" "$WORK/nocurl/${b##*/}" 2>/dev/null || true
            done
        done
        export PATH="$WORK/mockbin:$WORK/nocurl"
    fi
    sh "$Z2_CTL" test start --mode current --json
'
""")
    cur = json.loads(results["CURRENT"])
    assert cur["state"] == "completed" and cur["restored"] is None
    assert cur["initial_score"] == 3 and cur["best_strategy"] == ""
    probes = cur["results"][0]["targets"]
    assert [(t["code"], t["responded"], t["completed"], t["ok"]) for t in probes] == [
        (200, True, False, False),
        (403, True, True, True),
        (404, True, True, True),
        (200, True, True, True),
    ]
    uc = json.loads(results["UCLIENT"])
    assert uc["state"] == "completed" and uc["initial_score"] == 3
    uc_probes = uc["results"][0]["targets"]
    assert [(t["code"], t["responded"], t["completed"], t["ok"]) for t in uc_probes] == [
        (0, False, False, False),
        (403, True, True, True),
        (404, True, True, True),
        (0, True, True, True),
    ]


def test_runtime_diagnostics_for_queue_rules_and_pending_uci() -> None:
    results = _run_tester_scenario(r"""
"$Z2_INIT_SCRIPT" restart
cp "$Z2_UCI_FILE" "$WORK/before"
sed -i 's/general/general_ALT13/g' "$Z2_UCI_FILE"
echo "@@ACTIVE@@"
ctl status --json
mv "$WORK/before" "$Z2_UCI_FILE"
touch "$WORK/no_rules"
echo "@@RULES@@"
ctl status --json
: > "$Z2_NFQUEUE_PROC"
echo "@@QUEUE@@"
ctl status --json
rm "$Z2_NFQUEUE_PROC"
echo "@@UNKNOWN@@"
ctl status --json
""")
    active = json.loads(results["ACTIVE"])
    assert active["strategy"]["id"] == "general" and active["saved"]["pending"]
    assert active["saved"]["id"] == "general_ALT13"
    assert active["nfqueue"]["packets_tcp"] == 12 and active["nfqueue"]["packets_udp"] == 8
    assert active["service"]["respawn_count"] is None
    rules = json.loads(results["RULES"])
    assert rules["health"] == "down" and "nft_rules_missing" in rules["issues"]
    queue = json.loads(results["QUEUE"])
    assert queue["health"] == "down" and "nfqueue_missing" in queue["issues"]
    unknown = json.loads(results["UNKNOWN"])
    assert unknown["health"] == "unknown" and "nfqueue_unavailable" in unknown["issues"]
    assert unknown["nfqueue"]["queue_dropped"] is None


def test_tester_recommendation_requires_successful_comparison() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node binary not installed")
    view_path = REPO_ROOT / "luci-app-zapret2-wrt/htdocs/luci-static/resources/view/zapret2/tester.js"
    script = r"""
const assert = require('node:assert/strict');
const source = require('node:fs').readFileSync(process.argv[1], 'utf8');
String.prototype.format = function() { return String(this); };
const E = (tag, attrs, content) => ({
    tag, attrs, content, style:{}, classList:{add(){}, remove(){}, toggle(){}}
});
const view = new Function('view', 'E', '_', 'dom', source)(
    {extend: obj => obj}, E, key => key, {content: (el, children) => el.content = children}
);
view.refs = new Proxy({modeBtns: []}, {
    get: (obj, key) => (obj[key] ??= E('div'))
});
view.expanded = {};
function buttonCount(node) {
    if (Array.isArray(node)) return node.reduce((n, it) => n + buttonCount(it), 0);
    if (!node || !node.tag) return 0;
    return node.tag === 'button' && /apply/.test(node.attrs.class) ? 1 : buttonCount(node.content);
}
function recommend(st, row) {
    view.updateView({...st, best_strategy: row.id, best_score: row.passed, best_delta: row.delta, results:[row]});
    const winner = buttonCount(view.refs.winnerBar.content);
    const rows = buttonCount(view.refs.resultsWrap.content);
    assert.equal(winner, rows);
    return winner === 1;
}
const state = {state:'completed', mode:'quick', restored:true, baseline_score:1, initial_score:2};
const row = {mode:'preset', id:'general', valid:true, passed:3, delta:2};
assert.equal(recommend(state, row), true);
for (const patch of [{state:'error'}, {state:'cancelled'}, {restored:false}, {mode:'current'},
                     {initial_score:3}, {initial_score:4}, {baseline_score:3}]) {
    assert.ok(!recommend({...state, ...patch}, row));
}
for (const patch of [{valid:false}, {passed:0}, {delta:-1}, {delta:0}, {mode:'expert', id:'custom'}]) {
    assert.ok(!recommend(state, {...row, ...patch}));
}
"""
    subprocess.run([node, "-e", script, str(view_path)], check=True)
