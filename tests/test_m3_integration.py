"""BusyBox ash integration tests for zapret2-wrt Stage M3 (hooks, watchdog, rpcd, ACL)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PKG_FILES_DIR = REPO_ROOT / "packages" / "zapret2-wrt" / "files"
SHARE_DIR = PKG_FILES_DIR / "usr" / "share" / "zapret2-wrt"
LIB_DIR = SHARE_DIR / "lib"
CTL_PATH = PKG_FILES_DIR / "usr" / "bin" / "zapret2-ctl"
INIT_PATH = PKG_FILES_DIR / "etc" / "init.d" / "zapret2-wrt"
RPCD_PATH = REPO_ROOT / "luci-app-zapret2-wrt" / "root" / "usr" / "libexec" / "rpcd" / "zapret2"
ACL_PATH = REPO_ROOT / "luci-app-zapret2-wrt" / "root" / "usr" / "share" / "rpcd" / "acl.d" / "luci-app-zapret2-wrt.json"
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


def _use_docker_for_sh() -> bool:
    """Use Docker BusyBox ash on Windows, native sh on Linux/POSIX."""
    if os.name == "nt":
        return True
    return shutil.which("sh") is None


def _run_sh_script(
    script_text: str,
    *,
    mounts: dict[Path, tuple[str, str]] | None = None,
    env: dict[str, str] | None = None,
    timeout: int = 120,
    force_docker: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run a POSIX/BusyBox ash script using binary UTF-8 stdin bytes."""
    use_docker = force_docker or bool(mounts) or _use_docker_for_sh()
    payload = script_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")

    if use_docker:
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

    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    proc = subprocess.run(["sh"], input=payload, env=run_env, capture_output=True, timeout=timeout)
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


def _make_uci_config(
    *,
    enabled: int = 1,
    mode: str = "preset",
    preset: str = "general_ALT13",
    hooks_enabled: int = 1,
    ubus_events: int = 1,
    watchdog: int = 0,
    watchdog_interval: int = 5,
    flowoffload: str = "hardware",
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
        "\toption youtube_ws 'disabled'\n"
        "\toption active_fake_discord 'ACTIVE_DISCORD_UDP'\n"
        "\toption active_fake_game 'ACTIVE_GAME_UDP'\n"
        "\n"
        "config network 'network'\n"
        f"\toption flowoffload '{flowoffload}'\n"
        "\toption auto_ports '1'\n"
        "\toption extra_ports_tcp ''\n"
        "\toption extra_ports_udp ''\n"
        "\n"
        "config devices 'devices'\n"
        "\tlist excluded_ips ''\n"
        "\tlist excluded_macs ''\n"
        "\n"
        "config hooks 'hooks'\n"
        f"\toption enabled '{hooks_enabled}'\n"
        f"\toption ubus_events '{ubus_events}'\n"
        f"\toption watchdog '{watchdog}'\n"
        f"\toption watchdog_interval '{watchdog_interval}'\n"
    )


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


def _sandbox_bootstrap_lines() -> list[str]:
    """Copy repo files into a writable BusyBox ash sandbox under /tmp/z2_m3."""
    return [
        'WORK="/tmp/z2_m3"',
        'rm -rf "$WORK"',
        'mkdir -p "$WORK/bin" "$WORK/share/lib" "$WORK/share/presets" "$WORK/share/lists" "$WORK/share/fakes" "$WORK/etc/lists" "$WORK/etc/fakes" "$WORK/etc/presets" "$WORK/etc/hooks.d" "$WORK/run" "$WORK/mockbin" "$WORK/init.d"',
        'cp /ro/pkg/usr/share/zapret2-wrt/lib/*.sh "$WORK/share/lib/"',
        'cp /ro/pkg/usr/bin/zapret2-ctl "$WORK/bin/zapret2-ctl"',
        'chmod +x "$WORK/bin/zapret2-ctl"',
        'cp /ro/rpcd/zapret2 "$WORK/bin/rpcd-zapret2"',
        'chmod +x "$WORK/bin/rpcd-zapret2"',
        'printf "0.1.0\\n" > "$WORK/share/VERSION"',
        'export Z2_SHARE_DIR="$WORK/share"',
        'export Z2_ETC_DIR="$WORK/etc"',
        'export Z2_RUN_DIR="$WORK/run"',
        'export Z2_UCI_FILE="$WORK/etc/zapret2.uci"',
        'export Z2_CTL="$WORK/bin/zapret2-ctl"',
        'export Z2_INIT_SCRIPT="$WORK/init.d/zapret2-wrt"',
        'export Z2_NFQUEUE_PROC="$WORK/run/nfnetlink_queue"',
        'export Z2_NFQWS2="$WORK/mockbin/nfqws2"',
        'export Z2_PROC_UPTIME="$WORK/run/proc_uptime"',
        'export Z2_CRONTAB_FILE="$WORK/etc/crontabs/root"',
        'export Z2_CRON_INIT="$WORK/init.d/cron"',
        'export Z2_DHCP_LEASES="$WORK/run/dhcp.leases"',
        'export Z2_NEIGH_FILE="$WORK/run/neigh"',
        'export Z2_UBUS_BIN="$WORK/mockbin/ubus"',
        'export PATH="$WORK/mockbin:$PATH"',
    ]


def test_m3_syntax_and_acl_schema() -> None:
    """All M3 shell scripts pass sh -n and ACL matches rpcd list with no missing or orphan methods."""
    mounts = {
        LIB_DIR: ("/ro/lib", "ro"),
        CTL_PATH: ("/ro/zapret2-ctl", "ro"),
        INIT_PATH: ("/ro/init-zapret2-wrt", "ro"),
        RPCD_PATH: ("/ro/rpcd-zapret2", "ro"),
    }
    script = "\n".join(
        [
            "set -eu",
            "sh -n /ro/lib/hooks.sh",
            "sh -n /ro/lib/watchdog.sh",
            "sh -n /ro/zapret2-ctl",
            "sh -n /ro/init-zapret2-wrt",
            "sh -n /ro/rpcd-zapret2",
            'echo "@@RPCD_LIST@@"',
            "sh /ro/rpcd-zapret2 list",
        ]
    )
    proc = _run_sh_script(script, mounts=mounts)
    assert proc.returncode == 0, f"syntax/list failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    sections = _extract_sections(proc.stdout)
    rpcd_methods = set(json.loads(sections["RPCD_LIST"]).keys())
    assert rpcd_methods, "rpcd list returned no methods"

    acl_data = json.loads(ACL_PATH.read_text(encoding="utf-8"))
    app_acl = acl_data["luci-app-zapret2-wrt"]
    read_methods = set(app_acl["read"]["ubus"]["zapret2"])
    write_methods = set(app_acl["write"]["ubus"]["zapret2"])

    overlap = read_methods & write_methods
    assert not overlap, f"ACL methods duplicated in both read and write: {sorted(overlap)}"

    acl_methods = read_methods | write_methods | set(acl_data["luci-app-zapret2-wrt-backup"]["write"]["ubus"]["zapret2"])
    missing_from_acl = sorted(rpcd_methods - acl_methods)
    orphan_in_acl = sorted(acl_methods - rpcd_methods)
    assert not missing_from_acl, f"rpcd methods missing from ACL: {missing_from_acl}"
    assert not orphan_in_acl, f"stale orphan methods in ACL: {orphan_in_acl}"


def test_hooks_env_stdin_ubus_and_timeout() -> None:
    """Hooks fast-path, env/stdin capture, non-exec skip, ubus gating, timeout kill, and hook-test."""
    with tempfile.TemporaryDirectory(prefix="z2_m3_hooks_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "uci_ubus_on", _make_uci_config(hooks_enabled=1, ubus_events=1))
        _write_lf(tmp_dir / "uci_ubus_off", _make_uci_config(hooks_enabled=1, ubus_events=0))

        capture_hook = (
            "#!/bin/sh\n"
            'out="$Z2_RUN_DIR/hook_capture.log"\n'
            "{\n"
            '  printf "Z2_EVENT=%s\\n" "${Z2_EVENT:-}"\n'
            '  printf "Z2_HEALTH=%s\\n" "${Z2_HEALTH:-}"\n'
            '  printf "Z2_STRATEGY=%s\\n" "${Z2_STRATEGY:-}"\n'
            '  printf "Z2_PREV_STRATEGY=%s\\n" "${Z2_PREV_STRATEGY:-}"\n'
            '  printf "Z2_REASON=%s\\n" "${Z2_REASON:-}"\n'
            '  printf "Z2_TIMESTAMP=%s\\n" "${Z2_TIMESTAMP:-}"\n'
            '  printf "Z2_ISSUES=%s\\n" "${Z2_ISSUES:-}"\n'
            '  printf "---STDIN---\\n"\n'
            "  cat\n"
            '} > "$out"\n'
        )
        disabled_hook = '#!/bin/sh\necho "should-not-run" > "$Z2_RUN_DIR/disabled_ran"\n'
        hang_hook = (
            "#!/bin/sh\n"
            "(trap '' TERM; exec sleep 30) &\n"
            'echo "$!" > "$Z2_RUN_DIR/child.pid"\n'
            "wait\n"
        )
        mock_ubus = (
            "#!/bin/sh\n"
            'printf "%s\\n" "$*" >> "$Z2_RUN_DIR/ubus_calls.log"\n'
        )
        _write_lf(tmp_dir / "10-capture.sh", capture_hook)
        _write_lf(tmp_dir / "20-disabled.sh", disabled_hook)
        _write_lf(tmp_dir / "30-hang.sh", hang_hook)
        _write_lf(tmp_dir / "ubus", mock_ubus)

        mounts = {
            PKG_FILES_DIR: ("/ro/pkg", "ro"),
            RPCD_PATH.parent: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines(),
                'cp /ro/tmp/uci_ubus_on "$Z2_UCI_FILE"',
                'cp /ro/tmp/ubus "$WORK/mockbin/ubus"',
                'chmod +x "$WORK/mockbin/ubus"',
                'printf "PRESET_ID=%s\\nPRESET_NAME=%s\\nPORTS_TCP=%s\\nPORTS_UDP=%s\\n" "\'general_ALT13\'" "\'General ALT13\'" "\'80,443\'" "\'443\'" > "$Z2_RUN_DIR/ports.env"',
                'export Z2_HOOKS_SYNC=1',
                'export Z2_HOOK_TIMEOUT=1',
                'echo "@@EMPTY_TEST@@"',
                'sh "$Z2_CTL" hook-test --json "empty_check"',
                'echo "@@HOOKS_LIST_EMPTY@@"',
                'sh "$Z2_CTL" hooks list --json',
                'cp /ro/tmp/10-capture.sh "$Z2_ETC_DIR/hooks.d/10-capture.sh"',
                'chmod +x "$Z2_ETC_DIR/hooks.d/10-capture.sh"',
                'cp /ro/tmp/20-disabled.sh "$Z2_ETC_DIR/hooks.d/20-disabled.sh"',
                'chmod -x "$Z2_ETC_DIR/hooks.d/20-disabled.sh"',
                'rm -f "$Z2_RUN_DIR/ubus_calls.log" "$Z2_RUN_DIR/hook_capture.log" "$Z2_RUN_DIR/disabled_ran"',
                'echo "@@HOOKS_LIST_POPULATED@@"',
                'sh "$Z2_CTL" hooks list --json',
                'echo "@@CI_CHECK_TEST@@"',
                'sh "$Z2_CTL" hook-test --json "ci_check"',
                'echo "@@CAPTURE_CI@@"',
                'cat "$Z2_RUN_DIR/hook_capture.log"',
                'echo "@@DISABLED_RAN@@"',
                'test -e "$Z2_RUN_DIR/disabled_ran" && echo YES || echo NO',
                'echo "@@UBUS_ON@@"',
                'cat "$Z2_RUN_DIR/ubus_calls.log"',
                'rm -f "$Z2_RUN_DIR/ubus_calls.log" "$Z2_RUN_DIR/hook_capture.log"',
                'cp /ro/tmp/uci_ubus_off "$Z2_UCI_FILE"',
                'sh -c \'. "$Z2_SHARE_DIR/lib/common.sh"; . "$Z2_SHARE_DIR/lib/status.sh"; . "$Z2_SHARE_DIR/lib/hooks.sh"; z2_emit_event strategy_changed "unit_switch" "old_preset_id"\'',
                'echo "@@CAPTURE_PREV@@"',
                'cat "$Z2_RUN_DIR/hook_capture.log"',
                'echo "@@UBUS_OFF@@"',
                'test -e "$Z2_RUN_DIR/ubus_calls.log" && echo CALLED || echo SKIPPED',
                'cp /ro/tmp/30-hang.sh "$Z2_ETC_DIR/hooks.d/30-hang.sh"',
                'chmod +x "$Z2_ETC_DIR/hooks.d/30-hang.sh"',
                't0="$(date +%s)"',
                'sh "$Z2_CTL" hook-test --json "timeout_check" >/dev/null',
                't1="$(date +%s)"',
                'echo "@@TIMEOUT_ELAPSED@@"',
                'echo "$((t1 - t0))"',
                'pid="$(cat "$Z2_RUN_DIR/child.pid")"',
                'if [ -r "/proc/$pid/status" ]; then grep -q "^State:.*Z" "/proc/$pid/status"; fi',
                'test -z "$(find "$Z2_RUN_DIR" -name "event.*.json")"',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts, timeout=60)
        assert proc.returncode == 0, f"hooks test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        empty_res = json.loads(sec["EMPTY_TEST"])
        assert empty_res["ok"] is True
        assert empty_res["event"] == "test"
        assert empty_res["reason"] == "empty_check"
        assert empty_res["hooks_dispatched"] == 0

        list_empty = json.loads(sec["HOOKS_LIST_EMPTY"])
        assert list_empty["hooks"] == []

        list_pop = json.loads(sec["HOOKS_LIST_POPULATED"])
        names = {item["name"]: item["executable"] for item in list_pop["hooks"]}
        assert names["10-capture.sh"] is True
        assert names["20-disabled.sh"] is False

        ci_res = json.loads(sec["CI_CHECK_TEST"])
        assert ci_res["ok"] is True
        assert ci_res["event"] == "test"
        assert ci_res["reason"] == "ci_check"
        assert ci_res["hooks_dispatched"] == 1
        assert ci_res["ubus_sent"] is True

        cap_env_raw, cap_stdin_raw = sec["CAPTURE_CI"].split("---STDIN---\n", 1)
        cap_env = dict(line.split("=", 1) for line in cap_env_raw.splitlines() if "=" in line)
        assert cap_env["Z2_EVENT"] == "test"
        assert cap_env["Z2_REASON"] == "ci_check"
        assert cap_env["Z2_STRATEGY"] == "general_ALT13"
        assert cap_env["Z2_HEALTH"] != ""
        assert cap_env["Z2_TIMESTAMP"].isdigit()
        cap_payload = json.loads(cap_stdin_raw)
        assert cap_payload["schema"] == 1
        assert cap_payload["event"] == "test"
        assert cap_payload["reason"] == "ci_check"
        assert cap_payload["strategy"] == "general_ALT13"
        assert isinstance(cap_payload["status"], dict)

        assert sec["DISABLED_RAN"].strip() == "NO"

        ubus_line = sec["UBUS_ON"].strip()
        assert ubus_line.startswith("send zapret2.event ")
        ubus_json = json.loads(ubus_line[len("send zapret2.event "):])
        assert ubus_json["event"] == "test"
        assert ubus_json["reason"] == "ci_check"

        prev_env_raw, prev_stdin_raw = sec["CAPTURE_PREV"].split("---STDIN---\n", 1)
        prev_env = dict(line.split("=", 1) for line in prev_env_raw.splitlines() if "=" in line)
        assert prev_env["Z2_EVENT"] == "strategy_changed"
        assert prev_env["Z2_PREV_STRATEGY"] == "old_preset_id"
        assert prev_env["Z2_REASON"] == "unit_switch"
        prev_payload = json.loads(prev_stdin_raw)
        assert prev_payload["prev_strategy"] == "old_preset_id"

        assert sec["UBUS_OFF"].strip() == "SKIPPED"

        elapsed = int(sec["TIMEOUT_ELAPSED"].strip())
        assert elapsed < 10, f"hung hook was not killed promptly (elapsed={elapsed}s)"


def test_watchdog_cron_and_recovery() -> None:
    """Watchdog cron sync preserves unrelated lines, skips early boot, recovers crashes, and dedups degraded alerts."""
    with tempfile.TemporaryDirectory(prefix="z2_m3_wd_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "uci", _make_uci_config(enabled=1, watchdog=0, watchdog_interval=5))
        _write_lf(tmp_dir / "crontab", "0 4 * * * /usr/bin/other\n")

        mock_hook = (
            "#!/bin/sh\n"
            'printf "%s|%s\\n" "${Z2_EVENT:-}" "${Z2_REASON:-}" >> "$Z2_RUN_DIR/events.log"\n'
        )
        mock_cron_init = (
            "#!/bin/sh\n"
            'printf "%s\\n" "$*" >> "$Z2_RUN_DIR/cron_init.log"\n'
        )
        # Mock init script spawns a dummy process named nfqws2 on restart
        mock_init = (
            "#!/bin/sh\n"
            'if [ "${1:-}" = "restart" ]; then\n'
            '  printf "restart:%s\\n" "${Z2_SUPPRESS_INIT_EVENT:-0}" >> "$Z2_RUN_DIR/init_calls.log"\n'
            '  "$Z2_NFQWS2" </dev/null >/dev/null 2>&1 &\n'
            '  echo $! > "$Z2_RUN_DIR/mock_nfqws2.pid"\n'
            "fi\n"
            "exit 0\n"
        )
        # Mock uci only answers firewall.@defaults[0].flow_offloading when toggled via flag file
        mock_uci = (
            "#!/bin/sh\n"
            'if [ "${1:-}" = "-q" ] && [ "${2:-}" = "get" ] && [ "${3:-}" = "firewall.@defaults[0].flow_offloading" ]; then\n'
            '  if [ -f "$Z2_RUN_DIR/fw4_conflict" ]; then echo 1; else echo 0; fi\n'
            "  exit 0\n"
            "fi\n"
            "exit 1\n"
        )
        _write_lf(tmp_dir / "10-events.sh", mock_hook)
        _write_lf(tmp_dir / "cron_init", mock_cron_init)
        _write_lf(tmp_dir / "init_script", mock_init)
        _write_lf(tmp_dir / "uci_bin", mock_uci)

        mounts = {
            PKG_FILES_DIR: ("/ro/pkg", "ro"),
            RPCD_PATH.parent: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines(),
                'cp /ro/tmp/uci "$Z2_UCI_FILE"',
                'mkdir -p "$(dirname "$Z2_CRONTAB_FILE")"',
                'cp /ro/tmp/crontab "$Z2_CRONTAB_FILE"',
                'cp /ro/tmp/10-events.sh "$Z2_ETC_DIR/hooks.d/10-events.sh"',
                'chmod +x "$Z2_ETC_DIR/hooks.d/10-events.sh"',
                'cp /ro/tmp/cron_init "$Z2_CRON_INIT"',
                'chmod +x "$Z2_CRON_INIT"',
                'cp /ro/tmp/init_script "$Z2_INIT_SCRIPT"',
                'chmod +x "$Z2_INIT_SCRIPT"',
                'cp /ro/tmp/uci_bin "$WORK/mockbin/uci"',
                'chmod +x "$WORK/mockbin/uci"',
                'printf "#!/bin/sh\\nexit 0\\n" > "$WORK/mockbin/nft"',
                'chmod +x "$WORK/mockbin/nft"',
                'printf \'#!/bin/sh\\n[ "${1:-}" = "--version" ] && { echo "nfqws2 v1.0.9"; exit 0; }\\nsleep 60 </dev/null >/dev/null 2>&1\\n\' > "$Z2_NFQWS2"',
                'chmod +x "$Z2_NFQWS2"',
                'printf "200 1234 0 2 65535 0 0 1 1\\n" > "$Z2_NFQUEUE_PROC"',
                'export Z2_HOOKS_SYNC=1',
                'export Z2_UPTIME_MIN=90',
                'export Z2_WATCHDOG_SLEEP=0',
                'cleanup_dummy() { [ -f "$Z2_RUN_DIR/mock_nfqws2.pid" ] && kill "$(cat "$Z2_RUN_DIR/mock_nfqws2.pid")" 2>/dev/null || true; }',
                "trap cleanup_dummy EXIT",
                # 1. Cron enable/disable preserves unrelated entries
                'sh "$Z2_CTL" watchdog enable 5',
                'echo "@@CRON_ENABLED@@"',
                'cat "$Z2_CRONTAB_FILE"',
                'echo "@@WD_STATUS_ENABLED@@"',
                'sh "$Z2_CTL" watchdog status --json',
                'sh "$Z2_CTL" watchdog disable',
                'echo "@@CRON_DISABLED@@"',
                'cat "$Z2_CRONTAB_FILE"',
                'echo "@@WD_STATUS_DISABLED@@"',
                'sh "$Z2_CTL" watchdog status --json',
                # 2. Early boot (uptime=10 < 90): no crash event, no restart
                'printf "10.5 20.0\\n" > "$Z2_PROC_UPTIME"',
                'rm -f "$Z2_RUN_DIR/events.log" "$Z2_RUN_DIR/init_calls.log"',
                'sh "$Z2_CTL" watchdog run',
                'echo "@@EARLY_BOOT_EVENTS@@"',
                'test -f "$Z2_RUN_DIR/events.log" && cat "$Z2_RUN_DIR/events.log" || echo NONE',
                # 3. Crash recovery (uptime=120 > 90, no PID initially)
                'printf "120.0 240.0\\n" > "$Z2_PROC_UPTIME"',
                'sh "$Z2_CTL" watchdog run',
                'echo "@@RECOVERY_EVENTS@@"',
                'cat "$Z2_RUN_DIR/events.log"',
                'echo "@@RECOVERY_INIT@@"',
                'cat "$Z2_RUN_DIR/init_calls.log"',
                # 4. fw4_offload_conflict emits health_degraded once, not on second run
                ': > "$Z2_RUN_DIR/fw4_conflict"',
                'rm -f "$Z2_RUN_DIR/events.log"',
                'sh "$Z2_CTL" watchdog run',
                'sh "$Z2_CTL" watchdog run',
                'echo "@@DEGRADED_EVENTS@@"',
                'cat "$Z2_RUN_DIR/events.log"',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts, timeout=60)
        assert proc.returncode == 0, f"watchdog test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        cron_en = sec["CRON_ENABLED"].splitlines()
        assert "0 4 * * * /usr/bin/other" in cron_en
        tagged_en = [ln for ln in cron_en if "# zapret2-wrt-watchdog" in ln]
        assert len(tagged_en) == 1
        assert tagged_en[0].startswith("*/5 * * * * ")

        st_en = json.loads(sec["WD_STATUS_ENABLED"])
        assert st_en["enabled"] is True
        assert st_en["interval"] == 5
        assert st_en["cron_installed"] is True

        cron_dis = sec["CRON_DISABLED"].splitlines()
        assert cron_dis == ["0 4 * * * /usr/bin/other"]

        st_dis = json.loads(sec["WD_STATUS_DISABLED"])
        assert st_dis["enabled"] is False
        assert st_dis["cron_installed"] is False

        assert sec["EARLY_BOOT_EVENTS"].strip() == "NONE"

        rec_events = [ln.split("|", 1)[0] for ln in sec["RECOVERY_EVENTS"].splitlines() if ln.strip()]
        assert rec_events == ["crashed", "recovered"], f"unexpected recovery events: {sec['RECOVERY_EVENTS']}"
        assert sec["RECOVERY_INIT"].strip() == "restart:1"

        deg_events = [ln for ln in sec["DEGRADED_EVENTS"].splitlines() if ln.strip()]
        assert len(deg_events) == 1, f"expected single health_degraded alert, got: {deg_events}"
        assert deg_events[0].startswith("health_degraded|fw4_offload_conflict")


def test_rpcd_plugin_methods() -> None:
    """rpcd/zapret2 handles all read/write methods, truncation, URL cleaning, bat import, and unknown methods."""
    with tempfile.TemporaryDirectory(prefix="z2_m3_rpcd_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "uci", _make_uci_config(enabled=1, preset="general_ALT13"))

        preset_content = (
            "PRESET_ID=general_ALT13\n"
            "PRESET_NAME=General ALT13\n"
            "TCP_TS_REQUIRED=0\n"
            "---PROFILES---\n"
            "--filter-tcp=80,443 --hostlist=list-general.txt --lua-desync=multisplit:pos=1\n"
        )
        sys_general = "youtube.com\ndiscord.com\n"
        dhcp_leases = "1700000000 aa:bb:cc:dd:ee:01 192.168.1.50 laptop *\n"
        neigh = "192.168.1.50 dev br-lan lladdr aa:bb:cc:dd:ee:01 REACHABLE\n"
        mock_nfqws2 = "#!/bin/sh\necho 'nfqws2 v1.0.9'\n"
        _write_lf(tmp_dir / "general_ALT13.preset", preset_content)
        _write_lf(tmp_dir / "list-general.txt", sys_general)
        _write_lf(tmp_dir / "dhcp.leases", dhcp_leases)
        _write_lf(tmp_dir / "neigh", neigh)
        _write_lf(tmp_dir / "nfqws2", mock_nfqws2)
        _write_lf(tmp_dir / "fake_tls.bin", "fake-payload\n")

        # Huge >128KB user list file to verify truncation with Z2_MAX_LIST_BYTES=256
        huge_lines = "".join(f"sub{i:05d}.example.com\n" for i in range(7000))
        assert len(huge_lines.encode("utf-8")) > 131072
        _write_lf(tmp_dir / "huge_user.txt", huge_lines)

        synthetic_bat = (
            "@echo off\n"
            'set "BIN=%~dp0bin\\"\n'
            'set "LISTS=%~dp0lists\\"\n'
            'start "zapret: general" /min "%BIN%winws2.exe" ^\n'
            "--wf-tcp-out=80,443 --wf-udp-out=443 ^\n"
            "--filter-tcp=443 ^\n"
            '--hostlist="%LISTS%list-general.txt" ^\n'
            "--lua-desync=fake:blob=tls_google:repeats=2 ^\n"
            "--new ^\n"
            "--filter-udp=443 ^\n"
            '--hostlist="%LISTS%list-general.txt" ^\n'
            "--lua-desync=fake:blob=quic_google:repeats=2\n"
        )

        # Write JSON request payloads as binary UTF-8 files
        payloads = {
            "empty": {},
            "list_show_sys": {"name": "general", "scope": "system"},
            "list_show_user": {"name": "general", "scope": "user"},
            "check_domain": {"domain": "https://www.youtube.com/watch?v=123"},
            "toggle_valid": {"key": "game_filter", "value": "tcp"},
            "toggle_invalid": {"key": "game_filter", "value": "bogus"},
            "list_add": {"name": "general", "action": "add", "entries": "https://Example.ORG/path\ntest-one.com\n"},
            "list_remove": {"name": "general", "action": "remove", "entries": "test-one.com\n"},
            "list_replace": {
                "name": "general",
                "action": "replace",
                "revision": hashlib.sha256(huge_lines.encode()).hexdigest(),
                "entries": "https://Alpha.Test/foo?x=1\n# comment\nhttp://beta.test/\n",
            },
            "dev_exclude": {"action": "exclude", "target": "192.168.1.50"},
            "dev_include": {"action": "include", "target": "192.168.1.50"},
            "import_bat": {"content": synthetic_bat, "mode": "json", "id": "syn_rpcd", "name": "Synthetic RPCD"},
            "hook_test": {"reason": "rpcd_check"},
            "wd_enable": {"enabled": 1, "interval": 7},
            "wd_invalid": {"enabled": 1, "interval": 99},
            "wd_disable": {"enabled": 0},
        }
        for key, obj in payloads.items():
            _write_lf(tmp_dir / f"req_{key}.json", json.dumps(obj))

        mounts = {
            PKG_FILES_DIR: ("/ro/pkg", "ro"),
            RPCD_PATH.parent: ("/ro/rpcd", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                *_sandbox_bootstrap_lines(),
                'cp /ro/tmp/uci "$Z2_UCI_FILE"',
                'cp /ro/tmp/general_ALT13.preset "$WORK/share/presets/general_ALT13.preset"',
                'cp /ro/tmp/list-general.txt "$WORK/share/lists/list-general.txt"',
                'cp /ro/tmp/dhcp.leases "$Z2_DHCP_LEASES"',
                'cp /ro/tmp/neigh "$Z2_NEIGH_FILE"',
                'cp /ro/tmp/nfqws2 "$Z2_NFQWS2"',
                'chmod +x "$Z2_NFQWS2"',
                'cp /ro/tmp/fake_tls.bin "$WORK/share/fakes/tls_clienthello_www_google_com.bin"',
                'mkdir -p "$(dirname "$Z2_CRONTAB_FILE")"',
                'printf "0 4 * * * /usr/bin/keep\\n" > "$Z2_CRONTAB_FILE"',
                'export Z2_HOOKS_SYNC=1',
                'call() { echo "@@$1@@"; sh "$WORK/bin/rpcd-zapret2" call "$2" < "/ro/tmp/req_${3}.json"; }',
                'echo "@@LIST@@"',
                'sh "$WORK/bin/rpcd-zapret2" list',
                "call STATUS status empty",
                "call PRESETS presets empty",
                "call FAKES fakes empty",
                "call LIST_STATS list_stats empty",
                "call LIST_SHOW_SYS list_show list_show_sys",
                # Huge >128KB list truncation check with Z2_MAX_LIST_BYTES=256
                'cp /ro/tmp/huge_user.txt "$WORK/etc/lists/list-general-user.txt"',
                'echo "@@LIST_SHOW_HUGE@@"',
                'Z2_MAX_LIST_BYTES=256 sh "$WORK/bin/rpcd-zapret2" call list_show < /ro/tmp/req_list_show_user.json',
                "call CHECK_DOMAIN check_domain check_domain",
                "call DEVICES devices empty",
                "call HOOKS_LIST hooks_list empty",
                "call WD_STATUS_INIT watchdog_status empty",
                "call TOGGLE_OK set_toggle toggle_valid",
                "call TOGGLE_BAD set_toggle toggle_invalid",
                "call LIST_REPLACE list_update list_replace",
                "call LIST_SHOW_AFTER_REPLACE list_show list_show_user",
                "call LIST_ADD list_update list_add",
                "call LIST_REMOVE list_update list_remove",
                "call LIST_SHOW_FINAL list_show list_show_user",
                "call DEV_EXCLUDE device_action dev_exclude",
                "call DEVICES_EXCLUDED devices empty",
                "call DEV_INCLUDE device_action dev_include",
                "call IMPORT_BAT import_bat import_bat",
                "call HOOK_TEST hook_test hook_test",
                "call WD_ENABLE watchdog_set wd_enable",
                "call WD_STATUS_ON watchdog_status empty",
                "call WD_INVALID watchdog_set wd_invalid",
                "call WD_DISABLE watchdog_set wd_disable",
                "call UNKNOWN_METHOD no_such_method empty",
            ]
        )
        proc = _run_sh_script(script, mounts=mounts, timeout=90)
        assert proc.returncode == 0, f"rpcd test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        def j(name: str) -> dict:
            assert name in sec, f"missing section {name}"
            return json.loads(sec[name])

        assert "status" in j("LIST")
        assert j("STATUS")["schema"] == 1
        assert "presets" in j("PRESETS")
        fakes_res = j("FAKES")
        assert isinstance(fakes_res, (dict, list))
        assert isinstance(j("LIST_STATS"), (dict, list))

        ls_sys = j("LIST_SHOW_SYS")
        assert ls_sys["ok"] is True
        assert "youtube.com" in ls_sys["content"]

        ls_huge = j("LIST_SHOW_HUGE")
        assert ls_huge["ok"] is True
        assert ls_huge["truncated"] is True
        assert ls_huge["bytes"] > 131072
        assert len(ls_huge["content"].encode("utf-8")) <= 256

        cd = j("CHECK_DOMAIN")
        assert isinstance(cd, dict)
        assert "youtube.com" in json.dumps(cd)

        devs = j("DEVICES")
        assert "192.168.1.50" in json.dumps(devs)

        assert j("HOOKS_LIST")["enabled"] is True
        assert j("WD_STATUS_INIT")["enabled"] is False

        assert j("TOGGLE_OK")["ok"] is True
        assert j("TOGGLE_BAD")["ok"] is False

        assert j("LIST_REPLACE")["ok"] is True
        after_rep = j("LIST_SHOW_AFTER_REPLACE")
        assert after_rep["ok"] is True
        assert set(after_rep["content"].splitlines()) == {"alpha.test", "beta.test"}

        assert j("LIST_ADD")["ok"] is True
        assert j("LIST_REMOVE")["ok"] is True
        final_list = j("LIST_SHOW_FINAL")
        final_lines = set(final_list["content"].splitlines())
        assert "example.org" in final_lines
        assert "test-one.com" not in final_lines

        assert j("DEV_EXCLUDE")["ok"] is True
        devs_ex = j("DEVICES_EXCLUDED")
        assert any(
            d.get("ip") == "192.168.1.50" and d.get("excluded") is True
            for d in devs_ex.get("devices", [])
        )
        assert j("DEV_INCLUDE")["ok"] is True

        bat_res = j("IMPORT_BAT")
        assert isinstance(bat_res, dict)
        assert bat_res.get("ok") is not False

        ht = j("HOOK_TEST")
        assert ht["ok"] is True
        assert ht["event"] == "test"
        assert ht["reason"] == "rpcd_check"

        assert j("WD_ENABLE")["ok"] is True
        wd_on = j("WD_STATUS_ON")
        assert wd_on["enabled"] is True
        assert wd_on["interval"] == 7
        assert wd_on["cron_installed"] is True

        assert j("WD_INVALID")["ok"] is False
        assert j("WD_DISABLE")["ok"] is True

        unk = j("UNKNOWN_METHOD")
        assert unk["ok"] is False
