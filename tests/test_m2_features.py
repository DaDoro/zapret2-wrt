"""BusyBox ash and real nfqws2 tests for zapret2-wrt Stage M2 features."""

from __future__ import annotations

import gzip
import json
import os
import re
import shlex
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
BUNDLE_DIR = REPO_ROOT / ".cache" / "bundle"
FLOWSEAL_DIR = REPO_ROOT / ".cache" / "flowseal"
TARBALL_PATH = REPO_ROOT / ".cache" / "zapret2-v1.0.9-openwrt-embedded.tar.gz"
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
    user: str | None = None,
    env: dict[str, str] | None = None,
    force_docker: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run a POSIX/BusyBox ash script either natively or inside Docker.

    Always passes binary UTF-8 bytes to subprocess.run(input=...) so Windows
    never corrupts stdin with CRLF or legacy codepage encoding.
    """
    use_docker = force_docker or _use_docker_for_sh()
    payload = script_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")

    if use_docker:
        if not _docker_image_present(DOCKER_TEST_IMAGE):
            pytest.skip(f"Docker image {DOCKER_TEST_IMAGE} not available")
        cmd: list[str] = ["docker", "run", "--rm", "-i"]
        if user:
            cmd.extend(["-u", user])
        if mounts:
            for host_path, (container_path, mode) in mounts.items():
                cmd.extend(["-v", f"{host_path.resolve().as_posix()}:{container_path}:{mode}"])
        if env:
            for key, value in env.items():
                cmd.extend(["-e", f"{key}={value}"])
        cmd.extend([DOCKER_TEST_IMAGE, "sh"])
        proc = subprocess.run(cmd, input=payload, capture_output=True, timeout=120)
        return subprocess.CompletedProcess(
            proc.args,
            proc.returncode,
            proc.stdout.decode("utf-8", errors="replace"),
            proc.stderr.decode("utf-8", errors="replace"),
        )

    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    proc = subprocess.run(["sh"], input=payload, env=run_env, capture_output=True, timeout=120)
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


def _write_crlf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    path.write_bytes(normalized.encode("utf-8"))


def _make_uci_config(
    *,
    mode: str = "preset",
    preset: str = "general_ALT13",
    autohostlist: int = 0,
    debug_log: int = 0,
    game_filter: str = "disabled",
    game_ports_tcp: str = "1024-65535",
    game_ports_udp: str = "1024-65535",
    ipset_mode: str = "none",
    youtube_ws: str = "disabled",
    active_fake_discord: str = "ACTIVE_DISCORD_UDP",
    active_fake_game: str = "ACTIVE_GAME_UDP",
    flowoffload: str = "hardware",
    extra_ports_tcp: str = "",
    extra_ports_udp: str = "",
    disable_ipv6: int = 0,
    filter_ttl_expired_icmp: int = 1,
    excluded_ips: list[str] | None = None,
    excluded_macs: list[str] | None = None,
    enabled: int = 1,
) -> str:
    lines = [
        "config main 'main'",
        f"\toption enabled '{enabled}'",
        f"\toption mode '{mode}'",
        f"\toption preset '{preset}'",
        f"\toption autohostlist '{autohostlist}'",
        f"\toption debug_log '{debug_log}'",
        "",
        "config flowseal 'flowseal'",
        f"\toption game_filter '{game_filter}'",
        f"\toption game_ports_tcp '{game_ports_tcp}'",
        f"\toption game_ports_udp '{game_ports_udp}'",
        f"\toption ipset_mode '{ipset_mode}'",
        f"\toption youtube_ws '{youtube_ws}'",
        f"\toption active_fake_discord '{active_fake_discord}'",
        f"\toption active_fake_game '{active_fake_game}'",
        "",
        "config network 'network'",
        f"\toption flowoffload '{flowoffload}'",
        "\toption auto_ports '1'",
        f"\toption extra_ports_tcp '{extra_ports_tcp}'",
        f"\toption extra_ports_udp '{extra_ports_udp}'",
        "\toption pkt_out_tcp '20'",
        "\toption pkt_in_tcp '10'",
        "\toption pkt_out_udp '5'",
        "\toption pkt_in_udp '3'",
        f"\toption disable_ipv6 '{disable_ipv6}'",
        f"\toption filter_ttl_expired_icmp '{filter_ttl_expired_icmp}'",
        "\tlist lan_ifaces 'lan'",
        "\tlist wan_ifaces ''",
        "",
        "config devices 'devices'",
    ]
    for ip in excluded_ips or []:
        lines.append(f"\tlist excluded_ips '{ip}'")
    if not excluded_ips:
        lines.append("\tlist excluded_ips ''")
    for mac in excluded_macs or []:
        lines.append(f"\tlist excluded_macs '{mac}'")
    if not excluded_macs:
        lines.append("\tlist excluded_macs ''")
    lines.append("")
    return "\n".join(lines)


def _extract_x86_64_nfqws2_and_lua(dst_dir: Path) -> tuple[Path, Path]:
    """Extract linux-x86_64/nfqws2 and uncompressed upstream Lua files from tarball."""
    bin_dst = dst_dir / "nfqws2"
    # TemporaryDirectory defaults to 0700 on Linux. The read-only bind
    # mount must be searchable by the engine's unprivileged container UID.
    if os.name != "nt":
        dst_dir.chmod(0o711)
    lua_dst = dst_dir / "lua"
    lua_dst.mkdir(parents=True, exist_ok=True)
    with tarfile.open(TARBALL_PATH, mode="r:*") as tf:
        members = tf.getmembers()
        bin_member = next(
            (m for m in members if m.isfile() and m.name.endswith("binaries/linux-x86_64/nfqws2")),
            None,
        )
        if bin_member is None:
            raise FileNotFoundError("linux-x86_64/nfqws2 not found in tarball")
        bin_fp = tf.extractfile(bin_member)
        assert bin_fp is not None
        bin_dst.write_bytes(bin_fp.read())
        if os.name != "nt":
            os.chmod(bin_dst, 0o755)

        for lua_name in ("zapret-lib.lua", "zapret-antidpi.lua", "zapret-auto.lua"):
            gz_member = next(
                (m for m in members if m.isfile() and m.name.endswith(f"lua/{lua_name}.gz")),
                None,
            )
            if gz_member is None:
                raise FileNotFoundError(f"lua/{lua_name}.gz not found in tarball")
            gz_fp = tf.extractfile(gz_member)
            assert gz_fp is not None
            data = gzip.decompress(gz_fp.read()).replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            (lua_dst / lua_name).write_bytes(data)
    return bin_dst, lua_dst


def _parse_ports_env(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
            v = v[1:-1].replace("'\\''", "'")
        parsed[k.strip()] = v
    return parsed


def _parse_sections(stdout_text: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    cur: str | None = None
    buf: list[str] = []
    for ln in stdout_text.splitlines():
        if ln.startswith("@@") and ln.endswith("@@"):
            if cur is not None:
                sections[cur] = "\n".join(buf)
            cur = ln[2:-2]
            buf = []
        else:
            buf.append(ln)
    if cur is not None:
        sections[cur] = "\n".join(buf)
    return sections


def _extract_profile_names(payload: dict[str, Any]) -> list[str]:
    for key in ("matches", "matched", "profiles"):
        val = payload.get(key)
        if isinstance(val, list):
            names: list[str] = []
            for item in val:
                if isinstance(item, str):
                    names.append(item)
                elif isinstance(item, dict):
                    for nk in ("name", "profile", "id"):
                        if isinstance(item.get(nk), str):
                            names.append(item[nk])
                            break
            return names
    raise AssertionError(f"Could not locate matched profiles list in check-domain JSON: {payload!r}")


def _extract_items_list(payload: Any, *candidate_keys: str) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in candidate_keys:
            val = payload.get(key)
            if isinstance(val, list):
                return val
    raise AssertionError(f"Could not locate list ({candidate_keys}) in JSON: {payload!r}")


def _sandbox_bootstrap_lines(
    *,
    pkg_mount: str,
    bundle_mount: str | None = None,
    tmp_mount: str | None = None,
    with_nfqws2: bool = False,
) -> list[str]:
    lines = [
        'WORK=$(mktemp -d /tmp/z2m2.XXXXXX)',
        'trap \'rm -rf "$WORK"\' EXIT',
        'mkdir -p "$WORK/bin" "$WORK/share/lib" "$WORK/share/presets" "$WORK/share/fakes" "$WORK/share/lists" "$WORK/share/lua" "$WORK/etc/lists" "$WORK/etc/presets" "$WORK/etc/config" "$WORK/run"',
        f'cp -f {shlex.quote(pkg_mount + "/usr/bin/zapret2-ctl")} "$WORK/bin/zapret2-ctl"',
        'chmod 0755 "$WORK/bin/zapret2-ctl"',
        f'cp -f {shlex.quote(pkg_mount + "/usr/share/zapret2-wrt/lib/")}*.sh "$WORK/share/lib/"',
        f'cp -f {shlex.quote(pkg_mount + "/usr/share/zapret2-wrt/lua/blobs-loader.lua")} "$WORK/share/lua/" 2>/dev/null || true',
    ]
    if bundle_mount is not None:
        lines.extend(
            [
                f'cp -f {shlex.quote(bundle_mount + "/presets/")}*.preset "$WORK/share/presets/"',
                f'cp -f {shlex.quote(bundle_mount + "/manifest.json")} "$WORK/share/presets/manifest.json"',
                f'cp -f {shlex.quote(bundle_mount + "/fakes/")}*.bin "$WORK/share/fakes/"',
                f'cp -f {shlex.quote(bundle_mount + "/lists/")}*.txt "$WORK/share/lists/"',
                f'cp -f {shlex.quote(bundle_mount + "/lua/")}*.lua "$WORK/share/lua/" 2>/dev/null || true',
            ]
        )
    if with_nfqws2 and tmp_mount is not None:
        lines.extend(
            [
                f'cp -f {shlex.quote(tmp_mount + "/nfqws2")} "$WORK/bin/nfqws2"',
                'chmod 0755 "$WORK/bin/nfqws2"',
                f'cp -f {shlex.quote(tmp_mount + "/lua/")}*.lua "$WORK/share/lua/"',
                'export Z2_NFQWS2="$WORK/bin/nfqws2"',
            ]
        )
    lines.extend(
        [
            'export Z2_SHARE_DIR="$WORK/share"',
            'export Z2_ETC_DIR="$WORK/etc"',
            'export Z2_RUN_DIR="$WORK/run"',
            'export Z2_UCI_FILE="$WORK/etc/config/zapret2"',
            'export Z2_SKIP_RUNTIME_CHECKS=1',
        ]
    )
    return lines


def test_m2_busybox_ash_syntax() -> None:
    """All M2 shell modules and zapret2-ctl pass BusyBox ash -n."""
    targets = [
        LIB_DIR / "common.sh",
        LIB_DIR / "lists.sh",
        LIB_DIR / "fakes.sh",
        LIB_DIR / "bat_import.sh",
        LIB_DIR / "devices.sh",
        CTL_PATH,
    ]
    for path in targets:
        assert path.is_file(), f"Missing expected M2 shell script: {path}"

    use_docker = _use_docker_for_sh()
    base = "/ro/pkgfiles" if use_docker else PKG_FILES_DIR.resolve().as_posix()
    lines = ["set -u", "rc=0"]
    for path in targets:
        rel = path.relative_to(PKG_FILES_DIR).as_posix()
        cpath = f"{base}/{rel}"
        lines.append(
            f'if ! sh -n {shlex.quote(cpath)}; then echo "SYNTAX_FAIL: {rel}" >&2; rc=1; fi'
        )
    lines.append("exit $rc")

    proc = _run_sh_script(
        "\n".join(lines) + "\n",
        mounts={PKG_FILES_DIR: ("/ro/pkgfiles", "ro")} if use_docker else None,
    )
    assert proc.returncode == 0, f"ash -n failures:\n{proc.stderr}\n{proc.stdout}"


def test_url_cleaning_and_list_crud() -> None:
    """URL normalization, CRLF stripping, dedup, junk filtering, list CRUD, and stats JSON."""
    with tempfile.TemporaryDirectory(prefix="z2_m2_lists_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "uci", _make_uci_config())
        _write_lf(tmp_dir / "list-general.txt", "example.org\ndiscord.com\n")
        _write_lf(tmp_dir / "list-exclude.txt", "local.lan\n")
        _write_lf(tmp_dir / "list-google.txt", "youtube.com\n")
        _write_lf(tmp_dir / "ipset-all.txt", "1.1.1.1/32\n")
        _write_lf(tmp_dir / "ipset-exclude.txt", "192.168.0.0/16\n")
        _write_crlf(
            tmp_dir / "dirty.txt",
            "\n".join(
                [
                    "# Header comment",
                    "   ",
                    "https://www.RuTracker.org:443/forum/?f=1",
                    "rutracker.org",
                    "http://WWW.Example.COM:80/path?x=1#frag",
                    "not a domain!!!",
                    "://bad-url",
                    "  ntc.party  # inline comment",
                    "NTC.PARTY",
                ]
            )
            + "\n",
        )

        use_docker = _use_docker_for_sh()
        if use_docker:
            pkg_m, tmp_m = "/ro/pkg", "/ro/tmp"
            mounts = {PKG_FILES_DIR: (pkg_m, "ro"), tmp_dir: (tmp_m, "ro")}
        else:
            pkg_m = PKG_FILES_DIR.resolve().as_posix()
            tmp_m = tmp_dir.resolve().as_posix()
            mounts = None

        script_lines = [
            "set -eu",
            *_sandbox_bootstrap_lines(pkg_mount=pkg_m),
            f'cp -f {shlex.quote(tmp_m + "/uci")} "$Z2_UCI_FILE"',
            f'cp -f {shlex.quote(tmp_m + "/list-general.txt")} "$WORK/share/lists/list-general.txt"',
            f'cp -f {shlex.quote(tmp_m + "/list-exclude.txt")} "$WORK/share/lists/list-exclude.txt"',
            f'cp -f {shlex.quote(tmp_m + "/list-google.txt")} "$WORK/share/lists/list-google.txt"',
            f'cp -f {shlex.quote(tmp_m + "/ipset-all.txt")} "$WORK/share/lists/ipset-all.txt"',
            f'cp -f {shlex.quote(tmp_m + "/ipset-exclude.txt")} "$WORK/share/lists/ipset-exclude.txt"',
            f'cp -f {shlex.quote(tmp_m + "/dirty.txt")} "$WORK/dirty.txt"',
            'sh "$WORK/bin/zapret2-ctl" list clean "$WORK/dirty.txt"',
            'echo "@@CLEAN@@"',
            'cat "$WORK/dirty.txt"',
            'echo "@@ADD_OUT@@"',
            'sh "$WORK/bin/zapret2-ctl" list add general "https://www.RuTracker.org:443/forum/?f=1" "ntc.party"',
            'sh "$WORK/bin/zapret2-ctl" list add general "rutracker.org"',
            'echo "@@SHOW_AFTER_ADD@@"',
            'sh "$WORK/bin/zapret2-ctl" list show general',
            'sh "$WORK/bin/zapret2-ctl" list remove general rutracker.org',
            'echo "@@SHOW_AFTER_REMOVE@@"',
            'sh "$WORK/bin/zapret2-ctl" list show general',
            'echo "@@STATS_JSON@@"',
            'sh "$WORK/bin/zapret2-ctl" list stats --json',
            "",
        ]
        proc = _run_sh_script("\n".join(script_lines), mounts=mounts)
        assert proc.returncode == 0, f"list CRUD failed:\nstderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
        assert "\r" not in proc.stdout

        sec = _parse_sections(proc.stdout)
        cleaned = [ln.strip() for ln in sec["CLEAN"].splitlines() if ln.strip()]
        assert "rutracker.org" in cleaned
        assert "example.com" in cleaned
        assert "ntc.party" in cleaned
        assert cleaned.count("rutracker.org") == 1
        assert cleaned.count("ntc.party") == 1
        for entry in cleaned:
            assert "://" not in entry
            assert not entry.startswith("www.")
            assert ":443" not in entry and ":80" not in entry
            assert "/" not in entry and "?" not in entry and "#" not in entry
            assert " " not in entry

        after_add = [ln.strip() for ln in sec["SHOW_AFTER_ADD"].splitlines() if ln.strip()]
        assert after_add.count("rutracker.org") == 1
        assert "ntc.party" in after_add

        after_remove = [ln.strip() for ln in sec["SHOW_AFTER_REMOVE"].splitlines() if ln.strip()]
        assert "rutracker.org" not in after_remove
        assert "ntc.party" in after_remove

        stats = json.loads(sec["STATS_JSON"])
        assert isinstance(stats, (dict, list))
        stats_dump = json.dumps(stats)
        assert "general" in stats_dump


def test_check_domain_matching_and_exclusions() -> None:
    """check-domain matches googlevideo WS/TLS/QUIC, tracks list add, and respects exclusions."""
    if not BUNDLE_DIR.is_dir():
        pytest.skip(f"Converted bundle not present: {BUNDLE_DIR}")

    with tempfile.TemporaryDirectory(prefix="z2_m2_check_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(
            tmp_dir / "uci",
            _make_uci_config(mode="preset", preset="general_ALT13", youtube_ws="ws-disorder"),
        )

        use_docker = _use_docker_for_sh()
        if use_docker:
            pkg_m, bundle_m, tmp_m = "/ro/pkg", "/ro/bundle", "/ro/tmp"
            mounts = {
                PKG_FILES_DIR: (pkg_m, "ro"),
                BUNDLE_DIR: (bundle_m, "ro"),
                tmp_dir: (tmp_m, "ro"),
            }
        else:
            pkg_m = PKG_FILES_DIR.resolve().as_posix()
            bundle_m = BUNDLE_DIR.resolve().as_posix()
            tmp_m = tmp_dir.resolve().as_posix()
            mounts = None

        script_lines = [
            "set -eu",
            *_sandbox_bootstrap_lines(pkg_mount=pkg_m, bundle_mount=bundle_m),
            f'cp -f {shlex.quote(tmp_m + "/uci")} "$Z2_UCI_FILE"',
            'sh "$WORK/bin/zapret2-ctl" render',
            'echo "@@GOOGLEVIDEO@@"',
            'sh "$WORK/bin/zapret2-ctl" check-domain "https://rr3---sn-4g5e6nze.googlevideo.com/videoplayback" --json',
            'echo "@@RUTRACKER_BEFORE@@"',
            'sh "$WORK/bin/zapret2-ctl" check-domain "https://www.rutracker.org/forum/" --json',
            'echo "@@ADD_GENERAL@@"',
            'sh "$WORK/bin/zapret2-ctl" list add general "https://www.rutracker.org/forum/"',
            'sh "$WORK/bin/zapret2-ctl" render',
            'echo "@@RUTRACKER_AFTER@@"',
            'sh "$WORK/bin/zapret2-ctl" check-domain "https://www.rutracker.org/forum/" --json',
            'echo "@@ADD_EXCLUDE@@"',
            'sh "$WORK/bin/zapret2-ctl" list add exclude "rutracker.org"',
            'sh "$WORK/bin/zapret2-ctl" render',
            'echo "@@RUTRACKER_EXCLUDED@@"',
            'sh "$WORK/bin/zapret2-ctl" check-domain "https://www.rutracker.org/forum/" --json',
            "",
        ]
        proc = _run_sh_script("\n".join(script_lines), mounts=mounts)
        assert proc.returncode == 0, f"check-domain failed:\nstderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"

        sec = _parse_sections(proc.stdout)

        gv = json.loads(sec["GOOGLEVIDEO"])
        assert gv.get("excluded") is not True
        gv_names = set(_extract_profile_names(gv))
        for expected in ("GooglevideoWS", "Googlevideo", "Youtube", "Domain Quic"):
            assert expected in gv_names, f"Missing {expected} in googlevideo matches: {sorted(gv_names)}"

        rt_before = json.loads(sec["RUTRACKER_BEFORE"])
        rt_before_names = set(_extract_profile_names(rt_before))
        assert "Domain TLS" not in rt_before_names
        assert "Domain Quic" not in rt_before_names

        rt_after = json.loads(sec["RUTRACKER_AFTER"])
        assert rt_after.get("excluded") is not True
        rt_after_names = set(_extract_profile_names(rt_after))
        assert "Domain TLS" in rt_after_names, f"Expected Domain TLS after add, got {sorted(rt_after_names)}"
        assert "Domain Quic" in rt_after_names, f"Expected Domain Quic after add, got {sorted(rt_after_names)}"

        rt_excl = json.loads(sec["RUTRACKER_EXCLUDED"])
        assert rt_excl.get("excluded") is True, f"Expected excluded=true, got {rt_excl!r}"
        rt_excl_names = set(_extract_profile_names(rt_excl))
        assert "Domain TLS" not in rt_excl_names, f"Excluded domain matched Domain TLS: {sorted(rt_excl_names)}"


def _synthetic_bat_fixtures() -> dict[str, str]:
    header = (
        "@echo off\n"
        "chcp 65001 > nul\n"
        'set "BIN=%~dp0bin\\"\n'
        'set "LISTS=%~dp0lists\\"\n'
        'set "LUA=%~dp0lua\\"\n'
        "call service.bat load_game_filter\n"
        "call service.bat load_youtube_ws\n"
    )
    return {
        "general.bat": header
        + (
            'start "zapret: %~n0" /min "%BIN%winws2.exe" --wf-tcp-out=80,443,%GameFilterTCP% --wf-udp-out=443,50000-50100,%GameFilterUDP% %YoutubeWSOptions% ^\n'
            '--lua-init=@"%LUA%blobs.lua" ^\n'
            '--lua-init=@"%LUA%zapret-lib.lua" ^\n'
            '--lua-init=@"%LUA%zapret-antidpi.lua" ^\n'
            "--template=i ^\n"
            '--ipset-exclude="%LISTS%ipset-exclude.txt" --ipset-exclude="%LISTS%ipset-exclude-user.txt" ^\n'
            "--new ^\n"
            "--template=h ^\n"
            '--hostlist-exclude="%LISTS%list-exclude.txt" --hostlist-exclude="%LISTS%list-exclude-user.txt" ^\n'
            "--import=i ^\n"
            "--new ^\n"
            "%YoutubeWSProfile% ^\n"
            '--name="Domain Quic" ^\n'
            "--filter-udp=443 ^\n"
            '--hostlist="%LISTS%list-general.txt" --hostlist="%LISTS%list-general-user.txt" ^\n'
            "--import=h ^\n"
            "--payload=quic_initial ^\n"
            "--lua-desync=fake:blob=quic_google:repeats=5 ^\n"
            "--new ^\n"
            '--name="Discord Voice" ^\n'
            "--filter-udp=50000-50100 ^\n"
            "--filter-l7=discord,stun ^\n"
            "--payload=discord_ip_discovery,stun ^\n"
            "--lua-desync=fake:blob=ACTIVE_DISCORD:repeats=5 ^\n"
            "--new ^\n"
            '--name="Domain TLS" ^\n'
            "--filter-tcp=80,443 ^\n"
            '--hostlist="%LISTS%list-general.txt" --hostlist="%LISTS%list-general-user.txt" ^\n'
            "--import=h ^\n"
            "--payload=tls_client_hello ^\n"
            "--lua-desync=multisplit:pos=1,midsld ^\n"
            "--new ^\n"
            '--name="GameFilter TCP" ^\n'
            "--filter-tcp=%GameFilterTCP% ^\n"
            '--ipset="%LISTS%ipset-all.txt" ^\n'
            "--import=i ^\n"
            "--payload=tls_client_hello ^\n"
            "--lua-desync=multisplit:pos=1\n"
        ),
        "general (ALT13).bat": header
        + (
            'start "zapret: %~n0" /min "%BIN%winws2.exe" --wf-tcp-out=80,443,2053,8443,%GameFilterTCP% --wf-udp-out=443,19294-19344,50000-50100,%GameFilterUDP% %YoutubeWSOptions% ^\n'
            "--blob=zero4:0x00000000 ^\n"
            '--lua-init=@"%LUA%blobs.lua" ^\n'
            '--lua-init=@"%LUA%zapret-lib.lua" ^\n'
            '--lua-init=@"%LUA%zapret-antidpi.lua" ^\n'
            "%YoutubeWSProfile% ^\n"
            '--name="Googlevideo" ^\n'
            "--filter-tcp=443 ^\n"
            "--hostlist-domains=googlevideo.com ^\n"
            "--payload=tls_client_hello ^\n"
            "--lua-desync=fake:blob=zero4:tcp_ts=-600000:ip_id=zero:repeats=6 ^\n"
            "--lua-desync=multisplit:pos=1,midsld:seqovl=681:seqovl_pattern=tls_google ^\n"
            "--new ^\n"
            '--name="Domain TLS" ^\n'
            "--filter-tcp=80,443 ^\n"
            '--hostlist="%LISTS%list-general.txt" ^\n'
            "--payload=tls_client_hello ^\n"
            "--lua-desync=hostfakesplit:host=mail.ru:tcp_ts=-600000:repeats=4 ^\n"
            "--new ^\n"
            '--name="Discord Voice" ^\n'
            "--filter-udp=19294-19344,50000-50100 ^\n"
            "--filter-l7=discord,stun ^\n"
            "--payload=discord_ip_discovery,stun ^\n"
            "--lua-desync=fake:blob=ACTIVE_DISCORD:repeats=5 ^\n"
            "--new ^\n"
            '--name="GameFilter UDP" ^\n'
            "--filter-udp=%GameFilterUDP% ^\n"
            '--ipset="%LISTS%ipset-all.txt" ^\n'
            "--out-range=-n4 ^\n"
            "--payload=all ^\n"
            "--lua-desync=fake:blob=ACTIVE_GAME:repeats=10:payload=all\n"
        ),
        "general (EXP).bat": header
        + (
            'start "zapret: %~n0" /min "%BIN%winws2.exe" --wf-tcp-out=80,443,2053,2083,8443,%GameFilterTCP% --wf-udp-out=443,%GameFilterUDP% %YoutubeWSOptions% ^\n'
            '--lua-init=@"%LUA%blobs.lua" ^\n'
            '--lua-init=@"%LUA%zapret-lib.lua" ^\n'
            '--lua-init=@"%LUA%zapret-antidpi.lua" ^\n'
            '--name="IP TLS" ^\n'
            "--filter-tcp=80,443,2053,2083,8443 ^\n"
            '--ipset="%LISTS%ipset-all.txt" ^\n'
            "--payload=tls_client_hello ^\n"
            "--lua-desync=fake:blob=tls_sochi_park:repeats=5 ^\n"
            "--payload=http_req ^\n"
            "--lua-desync=multisplit:pos=1,midsld ^\n"
            "--new ^\n"
            '--name="Domain Quic" ^\n'
            "--filter-udp=443 ^\n"
            '--hostlist="%LISTS%list-general.txt" ^\n'
            "--payload=quic_initial ^\n"
            "--lua-desync=fake:blob=quic_google:repeats=8\n"
        ),
        "general (FAKE TLS AUTO).bat": header
        + (
            'start "zapret: %~n0" /min "%BIN%winws2.exe" --wf-tcp-out=80,443,%GameFilterTCP% --wf-udp-out=443,%GameFilterUDP% %YoutubeWSOptions% ^\n'
            '--lua-init=@"%LUA%blobs.lua" ^\n'
            '--lua-init=@"%LUA%zapret-lib.lua" ^\n'
            '--lua-init=@"%LUA%zapret-antidpi.lua" ^\n'
            '--name="Domain TLS" ^\n'
            "--filter-tcp=80,443 ^\n"
            '--hostlist="%LISTS%list-general.txt" ^\n'
            "--payload=tls_client_hello ^\n"
            "--lua-desync=fake:blob=tls_google:tls_mod=rnd,dupsid,sni=www.google.com:repeats=6 ^\n"
            "--lua-desync=multisplit:pos=1,midsld ^\n"
            "--new ^\n"
            '--name="Domain Quic" ^\n'
            "--filter-udp=443 ^\n"
            '--hostlist="%LISTS%list-general.txt" ^\n'
            "--payload=quic_initial ^\n"
            "--lua-desync=fake:blob=quic_google:repeats=6\n"
        ),
    }


def test_on_router_bat_importer_and_real_nfqws2() -> None:
    """bat_import.sh converts synthetic & real .bat files and validates via real nfqws2."""
    real_bat = FLOWSEAL_DIR / "general (ALT13).bat"
    if not TARBALL_PATH.is_file():
        pytest.skip(f"Upstream tarball missing: {TARBALL_PATH}")
    if not BUNDLE_DIR.is_dir():
        pytest.skip(f"Converted bundle missing: {BUNDLE_DIR}")
    if not real_bat.is_file():
        pytest.skip(f"Real flowseal bat missing: {real_bat}")
    if not _docker_image_present(DOCKER_TEST_IMAGE):
        pytest.skip(f"Docker image {DOCKER_TEST_IMAGE} not available")

    with tempfile.TemporaryDirectory(prefix="z2_m2_bat_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _extract_x86_64_nfqws2_and_lua(tmp_dir)
        _write_lf(tmp_dir / "uci", _make_uci_config(mode="preset", preset="general_ALT13"))

        fixtures = _synthetic_bat_fixtures()
        bats_dir = tmp_dir / "bats"
        for fname, content in fixtures.items():
            _write_crlf(bats_dir / fname, content)
        # Copy real ALT13 bat into tmp_dir so mount list stays simple
        (bats_dir / "real_ALT13.bat").write_bytes(real_bat.read_bytes())

        cases = [
            ("syn_general", "general.bat"),
            ("syn_alt13", "general (ALT13).bat"),
            ("syn_exp", "general (EXP).bat"),
            ("syn_fake_tls", "general (FAKE TLS AUTO).bat"),
            ("real_alt13", "real_ALT13.bat"),
        ]

        script_lines = [
            "set -eu",
            *_sandbox_bootstrap_lines(
                pkg_mount="/ro/pkg",
                bundle_mount="/ro/bundle",
                tmp_mount="/ro/tmp",
                with_nfqws2=True,
            ),
            'cp -f /ro/tmp/uci "$Z2_UCI_FILE"',
        ]
        for label, fname in cases:
            cpath = f"/ro/tmp/bats/{fname}"
            script_lines.append(f'echo "@@JSON_{label}@@"')
            script_lines.append(f'sh "$WORK/bin/zapret2-ctl" import-bat {shlex.quote(cpath)} --json')
        script_lines.extend(
            [
                'echo "@@SAVE_PATH@@"',
                'sh "$WORK/bin/zapret2-ctl" import-bat /ro/tmp/bats/real_ALT13.bat --save-preset custom_alt13 --name "Custom ALT13"',
                'echo "@@PRESET_EXISTS@@"',
                'test -f "$WORK/etc/imports/custom_alt13.preset" && echo "YES" || echo "NO"',
                'echo "@@PRESET_BODY@@"',
                'cat "$WORK/etc/imports/custom_alt13.preset"',
                'sh "$WORK/bin/zapret2-ctl" set-toggle preset custom_alt13',
                'sh "$WORK/bin/zapret2-ctl" render',
                'echo "@@VALIDATE_START@@"',
                'sh "$WORK/bin/zapret2-ctl" validate',
                'echo "@@VALIDATE_OK@@"',
                "",
            ]
        )

        proc = _run_sh_script(
            "\n".join(script_lines),
            mounts={
                PKG_FILES_DIR: ("/ro/pkg", "ro"),
                BUNDLE_DIR: ("/ro/bundle", "ro"),
                tmp_dir: ("/ro/tmp", "ro"),
            },
            user="65534:65534",
            force_docker=True,
        )
        assert proc.returncode == 0, f"bat_import/validate failed:\nstderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"

        sec = _parse_sections(proc.stdout)
        var_re = re.compile(r"%[A-Za-z_][A-Za-z0-9_]*%")
        for label, _ in cases:
            raw = sec[f"JSON_{label}"]
            assert not var_re.search(raw), f"Leftover %VAR% in {label} JSON output: {raw}"
            assert "--wf-" not in raw, f"Leftover --wf-* flag in {label} JSON output: {raw}"
            data = json.loads(raw)
            assert isinstance(data, dict)
            assert "ports_tcp" in data, f"Missing ports_tcp in {label}: {data!r}"
            assert "ports_udp" in data, f"Missing ports_udp in {label}: {data!r}"
            assert "tags" in data and isinstance(data["tags"], list), f"Missing tags list in {label}: {data!r}"
            tcp_str = str(data["ports_tcp"])
            udp_str = str(data["ports_udp"])
            assert "80" in tcp_str and "443" in tcp_str, f"Unexpected ports_tcp in {label}: {tcp_str!r}"
            assert "443" in udp_str, f"Unexpected ports_udp in {label}: {udp_str!r}"

        assert sec["PRESET_EXISTS"].strip() == "YES"
        preset_body = sec["PRESET_BODY"]
        assert not var_re.search(preset_body), f"Leftover %VAR% in saved preset:\n{preset_body}"
        assert "--wf-" not in preset_body, f"Leftover --wf-* in saved preset:\n{preset_body}"
        assert "VALIDATE_OK" in sec


def test_flowseal_toggles_and_fakes() -> None:
    """set-toggle validates/persists UCI, fakes/presets JSON work, combo validates via real nfqws2."""
    if not TARBALL_PATH.is_file():
        pytest.skip(f"Upstream tarball missing: {TARBALL_PATH}")
    if not BUNDLE_DIR.is_dir():
        pytest.skip(f"Converted bundle missing: {BUNDLE_DIR}")
    if not _docker_image_present(DOCKER_TEST_IMAGE):
        pytest.skip(f"Docker image {DOCKER_TEST_IMAGE} not available")

    with tempfile.TemporaryDirectory(prefix="z2_m2_toggles_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _extract_x86_64_nfqws2_and_lua(tmp_dir)
        _write_lf(tmp_dir / "uci", _make_uci_config(mode="preset", preset="general_ALT13"))

        invalid_cases = [
            ("unknown_key", "foo"),
            ("preset", "does_not_exist_xyz"),
            ("mode", "bogus"),
            ("game_filter", "both"),
            ("game_ports_tcp", "99999-1"),
            ("game_ports_tcp", ""),
            ("ipset_mode", "invalid"),
            ("youtube_ws", "ws-bogus"),
            ("autohostlist", "2"),
            ("flowoffload", "turbo"),
            ("debug_log", "yes"),
            ("extra_ports_tcp", "notaport"),
            ("active_fake_discord", "nonexistent_fake_xyz"),
        ]

        script_lines = [
            "set -eu",
            *_sandbox_bootstrap_lines(
                pkg_mount="/ro/pkg",
                bundle_mount="/ro/bundle",
                tmp_mount="/ro/tmp",
                with_nfqws2=True,
            ),
            'cp -f /ro/tmp/uci "$Z2_UCI_FILE"',
            'echo "@@FAKES_JSON@@"',
            'sh "$WORK/bin/zapret2-ctl" fakes list --json',
            'echo "@@PRESETS_JSON@@"',
            'sh "$WORK/bin/zapret2-ctl" presets --json',
            'sh "$WORK/bin/zapret2-ctl" fakes set discord stun2',
            'sh "$WORK/bin/zapret2-ctl" set-toggle mode preset',
            'sh "$WORK/bin/zapret2-ctl" set-toggle preset general_ALT13',
            'sh "$WORK/bin/zapret2-ctl" set-toggle game_filter tcp',
            'sh "$WORK/bin/zapret2-ctl" set-toggle game_ports_tcp 20000-20010',
            'sh "$WORK/bin/zapret2-ctl" set-toggle game_ports_udp 30000-30020',
            'sh "$WORK/bin/zapret2-ctl" set-toggle ipset_mode any',
            'sh "$WORK/bin/zapret2-ctl" set-toggle youtube_ws ws-fake',
            'sh "$WORK/bin/zapret2-ctl" set-toggle autohostlist 1',
            'sh "$WORK/bin/zapret2-ctl" set-toggle flowoffload software',
            'sh "$WORK/bin/zapret2-ctl" set-toggle debug_log 1',
            'sh "$WORK/bin/zapret2-ctl" set-toggle extra_ports_tcp 8080,8443',
            'sh "$WORK/bin/zapret2-ctl" set-toggle extra_ports_tcp ""',
            'sh "$WORK/bin/zapret2-ctl" set-toggle extra_ports_udp ""',
            'sh "$WORK/bin/zapret2-ctl" set-toggle active_fake_discord stun2',
            'echo "@@INVALID_CHECK@@"',
            "bad_ok=0",
        ]
        for key, val in invalid_cases:
            script_lines.append(
                f'if sh "$WORK/bin/zapret2-ctl" set-toggle {shlex.quote(key)} {shlex.quote(val)} >/dev/null 2>&1; then '
                f'echo "BAD_ACCEPTED:{key}={val}"; bad_ok=1; fi'
            )
        script_lines.extend(
            [
                'test "$bad_ok" -eq 0',
                'echo "ALL_INVALID_REJECTED"',
                'sh "$WORK/bin/zapret2-ctl" render',
                'echo "@@PORTS_ENV@@"',
                'cat "$WORK/run/ports.env"',
                'echo "@@UCI_AFTER@@"',
                'cat "$Z2_UCI_FILE"',
                'echo "@@VALIDATE_START@@"',
                'sh "$WORK/bin/zapret2-ctl" validate',
                'echo "@@VALIDATE_OK@@"',
                "",
            ]
        )

        proc = _run_sh_script(
            "\n".join(script_lines),
            mounts={
                PKG_FILES_DIR: ("/ro/pkg", "ro"),
                BUNDLE_DIR: ("/ro/bundle", "ro"),
                tmp_dir: ("/ro/tmp", "ro"),
            },
            user="65534:65534",
            force_docker=True,
        )
        assert proc.returncode == 0, f"toggles/fakes failed:\nstderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"

        sec = _parse_sections(proc.stdout)
        fakes_data = json.loads(sec["FAKES_JSON"])
        assert "stun2" in json.dumps(fakes_data), f"stun2 missing in fakes JSON: {fakes_data!r}"

        presets_data = json.loads(sec["PRESETS_JSON"])
        assert "general_ALT13" in json.dumps(presets_data), f"general_ALT13 missing in presets JSON: {presets_data!r}"

        assert "ALL_INVALID_REJECTED" in sec["INVALID_CHECK"]

        ports = _parse_ports_env(sec["PORTS_ENV"])
        assert "20000-20010" in ports.get("PORTS_TCP", ""), f"Expected game_ports_tcp in PORTS_TCP: {ports!r}"
        assert "stun2" in sec["UCI_AFTER"]
        assert "VALIDATE_OK" in sec


def test_devices_discovery_and_exclusions() -> None:
    """devices list/exclude/include integrates with dhcp.leases, ip neigh, UCI, and nft.sh."""
    with tempfile.TemporaryDirectory(prefix="z2_m2_devices_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "uci", _make_uci_config(flowoffload="hardware"))
        _write_lf(tmp_dir / "ports.env", "PORTS_TCP='80,443'\nPORTS_UDP='443,50000-50099'\n")
        _write_lf(
            tmp_dir / "dhcp.leases",
            "\n".join(
                [
                    "1766230000 aa:bb:cc:dd:ee:11 192.168.1.212 Gaming-PC 01:aa:bb:cc:dd:ee:11",
                    "1766230100 11:22:33:44:55:66 192.168.1.105 Smart-TV *",
                    "1766230200 aa:bb:cc:dd:ee:ff 192.168.1.150 Work-Laptop 01:aa:bb:cc:dd:ee:ff",
                ]
            )
            + "\n",
        )
        _write_lf(
            tmp_dir / "neigh.txt",
            "\n".join(
                [
                    "192.168.1.212 dev br-lan lladdr aa:bb:cc:dd:ee:11 REACHABLE",
                    "192.168.1.105 dev br-lan lladdr 11:22:33:44:55:66 STALE",
                    "192.168.1.150 dev br-lan lladdr aa:bb:cc:dd:ee:ff DELAY",
                    "192.168.1.199 dev br-lan lladdr de:ad:be:ef:00:01 REACHABLE",
                ]
            )
            + "\n",
        )

        use_docker = _use_docker_for_sh()
        if use_docker:
            pkg_m, tmp_m = "/ro/pkg", "/ro/tmp"
            mounts = {PKG_FILES_DIR: (pkg_m, "ro"), tmp_dir: (tmp_m, "ro")}
        else:
            pkg_m = PKG_FILES_DIR.resolve().as_posix()
            tmp_m = tmp_dir.resolve().as_posix()
            mounts = None

        script_lines = [
            "set -eu",
            *_sandbox_bootstrap_lines(pkg_mount=pkg_m),
            f'cp -f {shlex.quote(tmp_m + "/uci")} "$Z2_UCI_FILE"',
            f'export Z2_DHCP_LEASES={shlex.quote(tmp_m + "/dhcp.leases")}',
            f'export Z2_NEIGH_FILE={shlex.quote(tmp_m + "/neigh.txt")}',
            'export Z2_LAN_DEV="br-lan"',
            'export Z2_WAN_IFACES="wan"',
            'export Z2_WAN6_IFACES=""',
            'export Z2_LAN_IFACES="br-lan"',
            'export Z2_FLOW_DEVS="lan1 lan2 wan"',
            'echo "@@DEVICES_INITIAL@@"',
            'sh "$WORK/bin/zapret2-ctl" devices list --json',
            'echo "@@DEVICES_SAVE@@"',
            'sh "$WORK/bin/zapret2-ctl" devices exclude 192.168.1.212',
            'sh "$WORK/bin/zapret2-ctl" devices exclude AA:BB:CC:DD:EE:FF',
            'echo "@@INVALID_EXCL@@"',
            "bad_ok=0",
            'if sh "$WORK/bin/zapret2-ctl" devices exclude "not-an-ip" >/dev/null 2>&1; then bad_ok=1; fi',
            'if sh "$WORK/bin/zapret2-ctl" devices exclude "999.999.999.999" >/dev/null 2>&1; then bad_ok=1; fi',
            'if sh "$WORK/bin/zapret2-ctl" devices exclude "ZZ:ZZ:ZZ:ZZ:ZZ:ZZ" >/dev/null 2>&1; then bad_ok=1; fi',
            'test "$bad_ok" -eq 0',
            'echo "INVALID_REJECTED"',
            'echo "@@UCI_EXCLUDED@@"',
            'cat "$Z2_UCI_FILE"',
            'echo "@@NFT_EXCLUDED@@"',
            '. "$WORK/share/lib/common.sh"',
            '. "$WORK/share/lib/nft.sh"',
            f'z2_nft_generate {shlex.quote(tmp_m + "/ports.env")}',
            'sh "$WORK/bin/zapret2-ctl" devices include 192.168.1.212',
            'sh "$WORK/bin/zapret2-ctl" devices include AA:BB:CC:DD:EE:FF',
            'echo "@@UCI_INCLUDED@@"',
            'cat "$Z2_UCI_FILE"',
            "",
        ]
        proc = _run_sh_script("\n".join(script_lines), mounts=mounts)
        assert proc.returncode == 0, f"devices test failed:\nstderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"

        sec = _parse_sections(proc.stdout)
        devices_payload = json.loads(sec["DEVICES_INITIAL"])
        devices_list = _extract_items_list(devices_payload, "devices", "items")
        devices_dump = json.dumps(devices_list)
        for ip in ("192.168.1.212", "192.168.1.105", "192.168.1.150", "192.168.1.199"):
            assert ip in devices_dump, f"Expected discovered IP {ip} in devices list: {devices_list!r}"

        assert sec["DEVICES_SAVE"].splitlines() == ["deferred", "deferred"]
        assert sec["INVALID_EXCL"].strip() == "INVALID_REJECTED"

        uci_excl = sec["UCI_EXCLUDED"]
        assert "192.168.1.212" in uci_excl
        assert "aa:bb:cc:dd:ee:ff" in uci_excl
        assert "AA:BB:CC:DD:EE:FF" not in uci_excl

        nft_out = sec["NFT_EXCLUDED"]
        assert "excluded_ipv4" in nft_out
        assert "excluded_mac" in nft_out
        assert "192.168.1.212" in nft_out
        assert "aa:bb:cc:dd:ee:ff" in nft_out
        assert "0x10000000" in nft_out

        uci_incl = sec["UCI_INCLUDED"]
        assert "192.168.1.212" not in uci_incl
        assert "aa:bb:cc:dd:ee:ff" not in uci_incl
