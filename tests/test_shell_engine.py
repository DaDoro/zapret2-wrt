"""BusyBox ash and real nfqws2 tests for the zapret2-wrt shell engine."""

from __future__ import annotations

import gzip
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PKG_FILES_DIR = REPO_ROOT / "packages" / "zapret2-wrt" / "files"
SHARE_DIR = PKG_FILES_DIR / "usr" / "share" / "zapret2-wrt"
LIB_DIR = SHARE_DIR / "lib"
BUNDLE_DIR = REPO_ROOT / ".cache" / "bundle"
TARBALL_PATH = REPO_ROOT / ".cache" / "zapret2-v1.0.9-openwrt-embedded.tar.gz"
DOCKER_TEST_IMAGE = "nginx:1.27-alpine"

CONVERTER_DIR = REPO_ROOT / "tools" / "flowseal-converter"
if str(CONVERTER_DIR) not in sys.path:
    sys.path.insert(0, str(CONVERTER_DIR))

import render_preview  # type: ignore[import-not-found]


def _docker_available() -> bool:
    if os.name != "nt":
        return bool(shutil.which("docker"))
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
) -> subprocess.CompletedProcess[str]:
    """Run a POSIX/BusyBox ash script either natively or inside Docker."""
    use_docker = user is not None or _use_docker_for_sh()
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
        proc = subprocess.run(
            cmd,
            input=script_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"),
            capture_output=True,
            timeout=120,
        )
        return subprocess.CompletedProcess(
            proc.args,
            proc.returncode,
            proc.stdout.decode("utf-8", errors="replace"),
            proc.stderr.decode("utf-8", errors="replace"),
        )

    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    proc = subprocess.run(
        ["sh"],
        input=script_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8"),
        env=run_env,
        capture_output=True,
        timeout=120,
    )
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
    mode: str = "preset",
    preset: str = "general_ALT13",
    autohostlist: int = 0,
    debug_log: int = 0,
    game_filter: str = "disabled",
    game_ports_tcp: str = "1024-65535",
    game_ports_udp: str = "1024-65535",
    ipset_mode: str = "none",
    youtube_ws: str = "disabled",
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
        "\toption active_fake_discord 'ACTIVE_DISCORD_UDP'",
        "\toption active_fake_game 'ACTIVE_GAME_UDP'",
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


def test_busybox_ash_syntax() -> None:
    """All shell scripts under packages/zapret2-wrt/files pass BusyBox ash -n."""
    targets: list[Path] = sorted(PKG_FILES_DIR.rglob("*.sh"))
    extra_scripts = [
        PKG_FILES_DIR / "usr" / "bin" / "zapret2-ctl",
        PKG_FILES_DIR / "etc" / "init.d" / "zapret2-wrt",
        PKG_FILES_DIR / "etc" / "hotplug.d" / "iface" / "90-zapret2-wrt",
        PKG_FILES_DIR / "etc" / "uci-defaults" / "90-zapret2-wrt",
    ]
    for path in extra_scripts:
        assert path.is_file(), f"Missing expected shell script: {path}"
        if path not in targets:
            targets.append(path)

    assert targets, "No shell scripts found to check"

    use_docker = _use_docker_for_sh()
    base = "/ro/pkgfiles" if use_docker else PKG_FILES_DIR.resolve().as_posix()
    lines = ["set -u", "rc=0"]
    for path in targets:
        rel = path.relative_to(PKG_FILES_DIR).as_posix()
        cpath = f"{base}/{rel}"
        lines.append(f'if ! sh -n {shlex.quote(cpath)}; then echo "SYNTAX_FAIL: {rel}" >&2; rc=1; fi')
    lines.append("exit $rc")

    proc = _run_sh_script(
        "\n".join(lines) + "\n",
        mounts={PKG_FILES_DIR: ("/ro/pkgfiles", "ro")} if use_docker else None,
    )
    assert proc.returncode == 0, f"ash -n failures:\n{proc.stderr}\n{proc.stdout}"


@pytest.mark.parametrize(
    "preset_id",
    ["general", "general_ALT13", "general_ALT5", "general_EXP"],
)
@pytest.mark.parametrize(
    ("game_filter", "ipset_mode", "youtube_ws", "autohostlist"),
    [
        ("disabled", "none", "disabled", 0),
        ("all", "loaded", "ws-disorder", 0),
        ("tcp", "any", "ws-disorder2", 0),
        ("udp", "loaded", "ws-fake", 1),
    ],
)
def test_render_sh_parity_with_python(
    preset_id: str,
    game_filter: str,
    ipset_mode: str,
    youtube_ws: str,
    autohostlist: int,
) -> None:
    """render.sh matches render_preview.py output for args.conf and ports.env."""
    if not BUNDLE_DIR.is_dir():
        pytest.skip(f"Converted bundle not present: {BUNDLE_DIR}")
    preset_path = BUNDLE_DIR / "presets" / f"{preset_id}.preset"
    if not preset_path.is_file():
        pytest.skip(f"Preset not found in bundle: {preset_path}")

    preset_text = preset_path.read_text(encoding="utf-8")
    py_rendered = render_preview.render_preset(
        preset_text,
        game_filter=game_filter,
        ipset_mode=ipset_mode,
        youtube_ws=youtube_ws,
        autohostlist=bool(autohostlist),
        lua_dir="/usr/share/zapret2-wrt/lua",
        lists_dir="/var/run/zapret2/lists",
        fakes_dir="/usr/share/zapret2-wrt/fakes",
        autohostlist_file="/etc/zapret2-wrt/lists/autohostlist.txt",
        qnum=None,
        dry_run=False,
    )

    with tempfile.TemporaryDirectory(prefix="z2_render_parity_") as tmp_str:
        tmp_dir = Path(tmp_str)
        uci_path = tmp_dir / "zapret2"
        _write_lf(
            uci_path,
            _make_uci_config(
                preset=preset_id,
                game_filter=game_filter,
                ipset_mode=ipset_mode,
                youtube_ws=youtube_ws,
                autohostlist=autohostlist,
            ),
        )

        use_docker = _use_docker_for_sh()
        if use_docker:
            lib_root = "/ro/lib"
            bundle_root = "/ro/bundle"
            uci_root = "/ro/tmp/zapret2"
            mounts = {
                LIB_DIR: (lib_root, "ro"),
                BUNDLE_DIR: (bundle_root, "ro"),
                tmp_dir: ("/ro/tmp", "ro"),
            }
        else:
            lib_root = LIB_DIR.resolve().as_posix()
            bundle_root = BUNDLE_DIR.resolve().as_posix()
            uci_root = uci_path.resolve().as_posix()
            mounts = None

        script = "\n".join(
            [
                "set -eu",
                "WORK=$(mktemp -d)",
                'trap \'rm -rf "$WORK"\' EXIT',
                'mkdir -p "$WORK/share/presets" "$WORK/etc" "$WORK/run"',
                f'cp -f {shlex.quote(bundle_root + "/presets/" + preset_id + ".preset")} "$WORK/share/presets/"',
                'export Z2_SHARE_DIR=/usr/share/zapret2-wrt',
                'export Z2_ETC_DIR=/etc/zapret2-wrt',
                'export Z2_RUN_DIR=/var/run/zapret2',
                f'export Z2_UCI_FILE={shlex.quote(uci_root)}',
                'export Z2_SKIP_RUNTIME_CHECKS=1',
                f'. {shlex.quote(lib_root + "/common.sh")}',
                f'. {shlex.quote(lib_root + "/render.sh")}',
                'Z2_SHARE_DIR="$WORK/share"',
                'Z2_ETC_DIR="$WORK/etc"',
                'Z2_RUN_DIR="$WORK/run"',
                'Z2_LISTS_DIR=/var/run/zapret2/lists',
                'Z2_FAKES_DIR=/usr/share/zapret2-wrt/fakes',
                'Z2_AUTOHOSTLIST_FILE=/etc/zapret2-wrt/lists/autohostlist.txt',
                'z2_find_lua_dir() { printf "%s\\n" "/usr/share/zapret2-wrt/lua"; }',
                'z2_render "$WORK/run/args.conf" "$WORK/run/ports.env"',
                'echo "@@ARGS_BEGIN@@"',
                'cat "$WORK/run/args.conf"',
                'echo "@@PORTS_BEGIN@@"',
                'cat "$WORK/run/ports.env"',
                "",
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"render.sh failed:\n{proc.stderr}\n{proc.stdout}"

    _, rest = proc.stdout.split("@@ARGS_BEGIN@@\n", 1)
    sh_args_raw, sh_ports_raw = rest.split("@@PORTS_BEGIN@@\n", 1)

    sh_args_lines = [
        ln
        for ln in sh_args_raw.splitlines()
        if ln not in ("--qnum=200", "--fwmark=0x40000000", "--uid=1:1")
    ]
    py_args_lines = py_rendered["args_conf"].splitlines()
    assert sh_args_lines == py_args_lines, (
        f"args.conf mismatch for {preset_id} "
        f"(gf={game_filter}, ip={ipset_mode}, yt={youtube_ws}, auto={autohostlist})"
    )

    sh_ports = _parse_ports_env(sh_ports_raw)
    assert sh_ports.get("PORTS_TCP") == py_rendered["ports_tcp"]
    assert sh_ports.get("PORTS_UDP") == py_rendered["ports_udp"]


def test_lists_sh_priority_and_empty_files() -> None:
    """lists.sh normalizes CRLF/comments/case, handles empty files, and enforces priority."""
    with tempfile.TemporaryDirectory(prefix="z2_lists_test_") as tmp_str:
        tmp_dir = Path(tmp_str)
        sys_lists = tmp_dir / "share" / "lists"
        usr_lists = tmp_dir / "etc" / "lists"
        sys_lists.mkdir(parents=True)
        usr_lists.mkdir(parents=True)

        # System exclude contains live-video.net (to be overridden by user include) and bank.example
        (sys_lists / "list-exclude.txt").write_bytes(
            b"# system exclude\r\n"
            b"LIVE-VIDEO.NET # inline comment\r\n"
            b"bank.example\r\n"
            b"LOCAL.LAN\r\n"
            b"local.lan\r\n"
            b"\r\n"
        )
        # Empty system files to test awk/cat safety
        (sys_lists / "list-general.txt").write_bytes(b"")
        (sys_lists / "list-google.txt").write_bytes(b"")
        (sys_lists / "ipset-all.txt").write_bytes(b"")
        (sys_lists / "ipset-exclude.txt").write_bytes(b"")

        # User include adds live-video.net AND bank.example (user exclude must still win for bank.example)
        (usr_lists / "list-general-user.txt").write_bytes(
            b"Live-Video.Net\r\nBANK.EXAMPLE\r\nexample.org\r\nexample.org\r\n"
        )
        (usr_lists / "list-google-user.txt").write_bytes(b"")
        (usr_lists / "list-exclude-user.txt").write_bytes(
            b"# user exclude beats user include\r\nBank.Example\r\n"
        )
        (usr_lists / "ipset-all-user.txt").write_bytes(b"1.1.1.1/32\r\n1.1.1.1/32\r\n")
        (usr_lists / "ipset-exclude-user.txt").write_bytes(b"")

        uci_file = tmp_dir / "zapret2"
        _write_lf(uci_file, _make_uci_config(autohostlist=1))

        use_docker = _use_docker_for_sh()
        if use_docker:
            lib_root = "/ro/lib"
            data_root = "/ro/data"
            mounts = {LIB_DIR: (lib_root, "ro"), tmp_dir: (data_root, "ro")}
        else:
            lib_root = LIB_DIR.resolve().as_posix()
            data_root = tmp_dir.resolve().as_posix()
            mounts = None

        script = "\n".join(
            [
                "set -eu",
                "WORK=$(mktemp -d)",
                'trap \'rm -rf "$WORK"\' EXIT',
                f'cp -a {shlex.quote(data_root + "/share")} "$WORK/share"',
                f'cp -a {shlex.quote(data_root + "/etc")} "$WORK/etc"',
                'mkdir -p "$WORK/run"',
                'export Z2_SHARE_DIR="$WORK/share"',
                'export Z2_ETC_DIR="$WORK/etc"',
                'export Z2_RUN_DIR="$WORK/run"',
                f'export Z2_UCI_FILE={shlex.quote(data_root + "/zapret2")}',
                f'. {shlex.quote(lib_root + "/common.sh")}',
                f'. {shlex.quote(lib_root + "/lists.sh")}',
                'z2_prepare_lists "$WORK/run/lists"',
                'for f in list-general.txt list-google.txt list-exclude.txt ipset-all.txt ipset-exclude.txt; do',
                '    printf "@@FILE:%s@@\\n" "$f"',
                '    cat "$WORK/run/lists/$f"',
                'done',
                'test -f "$WORK/etc/lists/autohostlist.txt"',
                "",
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"lists.sh failed:\n{proc.stderr}\n{proc.stdout}"
        assert "\r" not in proc.stdout

        sections: dict[str, list[str]] = {}
        cur: str | None = None
        for ln in proc.stdout.splitlines():
            if ln.startswith("@@FILE:") and ln.endswith("@@"):
                cur = ln[len("@@FILE:") : -2]
                sections[cur] = []
            elif cur is not None:
                sections[cur].append(ln)

        assert sections["list-general.txt"] == ["live-video.net", "bank.example", "example.org"]
        assert sections["list-google.txt"] == []
        # live-video.net removed by user include; bank.example preserved by user exclude; local.lan deduped
        assert sections["list-exclude.txt"] == ["local.lan", "bank.example"]
        assert sections["ipset-all.txt"] == ["1.1.1.1/32"]
        assert sections["ipset-exclude.txt"] == []


def test_nft_sh_generation() -> None:
    """z2_nft_generate renders valid nftables rules for offload, exclusions, IPv6, and empty UDP."""
    with tempfile.TemporaryDirectory(prefix="z2_nft_test_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "uci_hw", _make_uci_config(flowoffload="hardware"))
        _write_lf(tmp_dir / "uci_sw", _make_uci_config(flowoffload="software"))
        _write_lf(tmp_dir / "uci_none", _make_uci_config(flowoffload="none"))
        _write_lf(
            tmp_dir / "uci_excl",
            _make_uci_config(
                flowoffload="hardware",
                excluded_ips=["192.168.1.50", "192.168.1.51"],
                excluded_macs=["aa:bb:cc:dd:ee:ff"],
            ),
        )
        _write_lf(tmp_dir / "uci_no6", _make_uci_config(flowoffload="none", disable_ipv6=1))

        _write_lf(tmp_dir / "ports_both", "PORTS_TCP='80,443'\nPORTS_UDP='443,50000-50099'\n")
        _write_lf(tmp_dir / "ports_no_udp", "PORTS_TCP='80,443'\nPORTS_UDP=''\n")

        use_docker = _use_docker_for_sh()
        if use_docker:
            lib_root = "/ro/lib"
            data_root = "/ro/data"
            mounts = {LIB_DIR: (lib_root, "ro"), tmp_dir: (data_root, "ro")}
        else:
            lib_root = LIB_DIR.resolve().as_posix()
            data_root = tmp_dir.resolve().as_posix()
            mounts = None

        script = "\n".join(
            [
                "set -eu",
                f'. {shlex.quote(lib_root + "/common.sh")}',
                f'. {shlex.quote(lib_root + "/nft.sh")}',
                'export Z2_WAN_IFACES="wan"',
                'export Z2_WAN6_IFACES=""',
                'export Z2_LAN_IFACES="br-lan"',
                'export Z2_FLOW_DEVS="lan1 lan2 wan"',
                'run_case() {',
                '    label="$1"; uci_f="$2"; ports_f="$3"',
                '    printf "@@CASE:%s@@\\n" "$label"',
                '    Z2_UCI_FILE="$uci_f" z2_nft_generate "$ports_f"',
                '}',
                f'run_case hw {shlex.quote(data_root + "/uci_hw")} {shlex.quote(data_root + "/ports_both")}',
                f'run_case sw {shlex.quote(data_root + "/uci_sw")} {shlex.quote(data_root + "/ports_both")}',
                f'run_case none {shlex.quote(data_root + "/uci_none")} {shlex.quote(data_root + "/ports_both")}',
                f'run_case excl {shlex.quote(data_root + "/uci_excl")} {shlex.quote(data_root + "/ports_both")}',
                f'run_case no6 {shlex.quote(data_root + "/uci_no6")} {shlex.quote(data_root + "/ports_both")}',
                f'run_case noudp {shlex.quote(data_root + "/uci_none")} {shlex.quote(data_root + "/ports_no_udp")}',
                "",
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"nft.sh failed:\n{proc.stderr}\n{proc.stdout}"

        cases: dict[str, str] = {}
        cur_name: str | None = None
        buf: list[str] = []
        for ln in proc.stdout.splitlines():
            if ln.startswith("@@CASE:") and ln.endswith("@@"):
                if cur_name is not None:
                    cases[cur_name] = "\n".join(buf)
                cur_name = ln[len("@@CASE:") : -2]
                buf = []
            else:
                buf.append(ln)
        if cur_name is not None:
            cases[cur_name] = "\n".join(buf)

        hw = cases["hw"]
        assert "flowtable ft" in hw
        assert "flags offload;" in hw
        assert 'devices = { "lan1", "lan2", "wan" };' in hw
        assert "z2_tcp_out" in hw
        assert "z2_udp_out" in hw
        assert "queue flags bypass to 200" in hw
        assert "predefrag_nfqws" in hw

        sw = cases["sw"]
        assert "flowtable ft" in sw
        assert "flags offload" not in sw

        none_out = cases["none"]
        assert "flowtable ft" not in none_out

        excl = cases["excl"]
        assert "excluded_ipv4" in excl
        assert "excluded_mac" in excl
        assert "0x10000000" in excl

        no6 = cases["no6"]
        assert "icmpv6" not in no6
        assert "@wanif6" not in no6

        noudp = cases["noudp"]
        assert "udp dport {  }" not in noudp
        assert "udp dport {" not in noudp
        assert "z2_tcp_out" in noudp


def test_validate_with_real_nfqws2() -> None:
    """zapret2-ctl validate passes general_ALT13 and rejects broken custom.profile."""
    if not TARBALL_PATH.is_file():
        pytest.skip(f"Upstream tarball missing: {TARBALL_PATH}")
    if not BUNDLE_DIR.is_dir():
        pytest.skip(f"Converted bundle missing: {BUNDLE_DIR}")
    if not _docker_image_present(DOCKER_TEST_IMAGE):
        pytest.skip(f"Docker image {DOCKER_TEST_IMAGE} not available")

    with tempfile.TemporaryDirectory(prefix="z2_validate_real_") as tmp_str:
        tmp_dir = Path(tmp_str)
        nfqws2_bin, up_lua_dir = _extract_x86_64_nfqws2_and_lua(tmp_dir)
        _write_lf(tmp_dir / "uci_valid", _make_uci_config(mode="preset", preset="general_ALT13"))
        _write_lf(tmp_dir / "uci_broken", _make_uci_config(mode="expert"))
        _write_lf(
            tmp_dir / "custom_broken.profile",
            "--nonexistent-flag-xyz=123\n--lua-desync=totally_missing_fn\n",
        )

        script = "\n".join(
            [
                "set -u",
                'WORK=$(mktemp -d /tmp/z2val.XXXXXX)',
                'trap \'rm -rf "$WORK"\' EXIT',
                'mkdir -p "$WORK/bin" "$WORK/share/lib" "$WORK/share/presets" "$WORK/share/fakes" "$WORK/share/lists" "$WORK/share/lua" "$WORK/etc/lists" "$WORK/run"',
                'cp -f /ro/tmp/nfqws2 "$WORK/bin/nfqws2"',
                'chmod 0755 "$WORK/bin/nfqws2"',
                'cp -f /ro/pkg/usr/bin/zapret2-ctl "$WORK/bin/zapret2-ctl"',
                'chmod 0755 "$WORK/bin/zapret2-ctl"',
                'cp -f /ro/pkg/usr/share/zapret2-wrt/lib/*.sh "$WORK/share/lib/"',
                'cp -f /ro/pkg/usr/share/zapret2-wrt/lua/blobs-loader.lua "$WORK/share/lua/"',
                'cp -f /ro/tmp/lua/*.lua "$WORK/share/lua/"',
                'cp -f /ro/bundle/lua/*.lua "$WORK/share/lua/" 2>/dev/null || true',
                'cp -f /ro/bundle/presets/*.preset "$WORK/share/presets/"',
                'cp -f /ro/bundle/manifest.json "$WORK/share/presets/manifest.json"',
                'cp -f /ro/bundle/fakes/*.bin "$WORK/share/fakes/"',
                'cp -f /ro/bundle/lists/*.txt "$WORK/share/lists/"',
                'cp -f /ro/tmp/custom_broken.profile "$WORK/etc/custom.profile"',
                'export Z2_SHARE_DIR="$WORK/share"',
                'export Z2_ETC_DIR="$WORK/etc"',
                'export Z2_RUN_DIR="$WORK/run"',
                'export Z2_NFQWS2="$WORK/bin/nfqws2"',
                'export Z2_SKIP_RUNTIME_CHECKS=1',
                'Z2_UCI_FILE=/ro/tmp/uci_valid sh "$WORK/bin/zapret2-ctl" validate',
                'VALID_RC=$?',
                'Z2_UCI_FILE=/ro/tmp/uci_broken sh "$WORK/bin/zapret2-ctl" validate',
                'BROKEN_RC=$?',
                'printf "VALID_RC=%d\\nBROKEN_RC=%d\\n" "$VALID_RC" "$BROKEN_RC"',
                "",
            ]
        )
        # Always run in Docker nginx:1.27-alpine as non-root UID 65534:65534
        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "-u",
            "65534:65534",
            "-v",
            f"{PKG_FILES_DIR.resolve().as_posix()}:/ro/pkg:ro",
            "-v",
            f"{BUNDLE_DIR.resolve().as_posix()}:/ro/bundle:ro",
            "-v",
            f"{tmp_dir.resolve().as_posix()}:/ro/tmp:ro",
            DOCKER_TEST_IMAGE,
            "sh",
        ]
        proc = subprocess.run(
            cmd,
            input=script.replace("\r\n", "\n").encode("utf-8"),
            capture_output=True,
            timeout=120,
        )
        stdout_text = proc.stdout.decode("utf-8", errors="replace")
        stderr_text = proc.stderr.decode("utf-8", errors="replace")
        kv = {}
        for ln in stdout_text.splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                kv[k.strip()] = v.strip()
        assert kv.get("VALID_RC") == "0", (
            f"Expected general_ALT13 validate rc=0, got {kv!r}\n"
            f"stdout:\n{stdout_text}\nstderr:\n{stderr_text}"
        )
        assert kv.get("BROKEN_RC") not in (None, "0"), (
            f"Expected broken custom.profile validate rc!=0, got {kv!r}\n"
            f"stdout:\n{stdout_text}\nstderr:\n{stderr_text}"
        )


def test_status_sh_json_schema() -> None:
    """z2_status_json emits valid schema 1 JSON containing all required top-level keys."""
    with tempfile.TemporaryDirectory(prefix="z2_status_test_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "zapret2", _make_uci_config(preset="general_ALT13", enabled=1))
        _write_lf(tmp_dir / "VERSION", "0.1.0-r1\n")
        _write_lf(
            tmp_dir / "manifest.json",
            json.dumps({"presets_version": "2026-12-20", "presets": []}),
        )
        _write_lf(
            tmp_dir / "ports.env",
            "PORTS_TCP='80,443'\nPORTS_UDP='443,50000-50099'\n"
            "PRESET_ID='general_ALT13'\nPRESET_NAME='general (ALT13)'\n"
            "TCP_TS_REQUIRED='0'\n",
        )
        _write_lf(
            tmp_dir / "last_event.env",
            "EVENT_TYPE='strategy_changed'\nEVENT_TS='1700000000'\nEVENT_REASON='unit-test'\n",
        )
        _write_lf(
            tmp_dir / "nfnetlink_queue",
            "  200  12345     0 2 65531     0     0        42  1\n",
        )

        use_docker = _use_docker_for_sh()
        if use_docker:
            lib_root = "/ro/lib"
            data_root = "/ro/data"
            mounts = {LIB_DIR: (lib_root, "ro"), tmp_dir: (data_root, "ro")}
        else:
            lib_root = LIB_DIR.resolve().as_posix()
            data_root = tmp_dir.resolve().as_posix()
            mounts = None

        script = "\n".join(
            [
                "set -eu",
                "WORK=$(mktemp -d)",
                'trap \'rm -rf "$WORK"\' EXIT',
                'mkdir -p "$WORK/share/presets" "$WORK/etc" "$WORK/run"',
                f'cp -f {shlex.quote(data_root + "/VERSION")} "$WORK/share/VERSION"',
                f'cp -f {shlex.quote(data_root + "/manifest.json")} "$WORK/share/presets/manifest.json"',
                f'cp -f {shlex.quote(data_root + "/ports.env")} "$WORK/run/ports.env"',
                f'cp -f {shlex.quote(data_root + "/last_event.env")} "$WORK/run/last_event.env"',
                'export Z2_SHARE_DIR="$WORK/share"',
                'export Z2_ETC_DIR="$WORK/etc"',
                'export Z2_RUN_DIR="$WORK/run"',
                f'export Z2_UCI_FILE={shlex.quote(data_root + "/zapret2")}',
                f'export Z2_NFQUEUE_PROC={shlex.quote(data_root + "/nfnetlink_queue")}',
                'export Z2_NFQWS2=/nonexistent/nfqws2',
                f'. {shlex.quote(lib_root + "/common.sh")}',
                f'. {shlex.quote(lib_root + "/status.sh")}',
                "z2_status_json",
                "",
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"status.sh failed:\n{proc.stderr}\n{proc.stdout}"

        payload: dict[str, Any] = json.loads(proc.stdout)
        assert payload["schema"] == 1
        required_keys = {
            "timestamp",
            "health",
            "issues",
            "service",
            "versions",
            "strategy",
            "network",
            "nfqueue",
            "last_event",
        }
        missing = required_keys - set(payload.keys())
        assert not missing, f"Missing top-level status.json keys: {sorted(missing)}"
        assert isinstance(payload["issues"], list)
        assert payload["strategy"]["id"] == "general_ALT13"
        assert payload["nfqueue"]["qnum"] == 200
        assert payload["last_event"]["type"] == "strategy_changed"


def test_uid_injection_and_autohostlist_ownership() -> None:
    """render.sh injects --uid=1:1 unless overridden; validate works as non-root with autohostlist; lists.sh keeps 1:1 644."""
    if not TARBALL_PATH.is_file():
        pytest.skip(f"Upstream tarball missing: {TARBALL_PATH}")
    if not BUNDLE_DIR.is_dir():
        pytest.skip(f"Converted bundle missing: {BUNDLE_DIR}")
    if not _docker_image_present(DOCKER_TEST_IMAGE):
        pytest.skip(f"Docker image {DOCKER_TEST_IMAGE} not available")

    with tempfile.TemporaryDirectory(prefix="z2_uid_autohost_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _extract_x86_64_nfqws2_and_lua(tmp_dir)
        _write_lf(tmp_dir / "uci_preset", _make_uci_config(mode="preset", preset="general_ALT13", autohostlist=1))
        _write_lf(tmp_dir / "uci_expert", _make_uci_config(mode="expert", autohostlist=1))
        _write_lf(tmp_dir / "custom_default.profile", "--filter-tcp=443\n--lua-desync=multisplit:pos=1\n")
        _write_lf(tmp_dir / "custom_user.profile", "--user=nobody\n--filter-tcp=443\n--lua-desync=multisplit:pos=1\n")
        _write_lf(tmp_dir / "custom_uid.profile", "--uid=65534:65534\n--filter-tcp=443\n--lua-desync=multisplit:pos=1\n")

        # Part 1: Run as root (0:0) to verify render injection and chown/chmod 1:1 644 across prepare/add/remove/clean.
        root_script = "\n".join(
            [
                "set -eu",
                'WORK=$(mktemp -d /tmp/z2uid.XXXXXX)',
                'trap \'rm -rf "$WORK"\' EXIT',
                'mkdir -p "$WORK/share/lib" "$WORK/share/presets" "$WORK/share/fakes" "$WORK/share/lists" "$WORK/share/lua" "$WORK/etc/lists" "$WORK/run"',
                'cp -f /ro/pkg/usr/share/zapret2-wrt/lib/*.sh "$WORK/share/lib/"',
                'cp -f /ro/bundle/presets/*.preset "$WORK/share/presets/"',
                'cp -f /ro/bundle/lists/*.txt "$WORK/share/lists/"',
                'export Z2_SHARE_DIR="$WORK/share"',
                'export Z2_ETC_DIR="$WORK/etc"',
                'export Z2_RUN_DIR="$WORK/run"',
                '. "$WORK/share/lib/common.sh"',
                '. "$WORK/share/lib/render.sh"',
                '. "$WORK/share/lib/lists.sh"',
                # Preset mode injects --uid=1:1
                'Z2_UCI_FILE=/ro/tmp/uci_preset z2_render "$WORK/run/p.conf" "$WORK/run/p.env"',
                'echo "@@PRESET_UID@@"',
                'grep "^--uid=" "$WORK/run/p.conf"',
                # Expert mode without --uid/--user injects --uid=1:1
                'cp -f /ro/tmp/custom_default.profile "$WORK/etc/custom.profile"',
                'Z2_UCI_FILE=/ro/tmp/uci_expert z2_render "$WORK/run/e1.conf" "$WORK/run/e1.env"',
                'echo "@@EXPERT_DEF_UID@@"',
                'grep "^--uid=" "$WORK/run/e1.conf"',
                # Expert mode with --user=nobody does NOT inject --uid=
                'cp -f /ro/tmp/custom_user.profile "$WORK/etc/custom.profile"',
                'Z2_UCI_FILE=/ro/tmp/uci_expert z2_render "$WORK/run/e2.conf" "$WORK/run/e2.env"',
                'echo "@@EXPERT_USER_FLAG@@"',
                'grep -E "^--(uid|user)=" "$WORK/run/e2.conf"',
                # Expert mode with --uid=65534:65534 does NOT inject duplicate --uid=
                'cp -f /ro/tmp/custom_uid.profile "$WORK/etc/custom.profile"',
                'Z2_UCI_FILE=/ro/tmp/uci_expert z2_render "$WORK/run/e3.conf" "$WORK/run/e3.env"',
                'echo "@@EXPERT_UID_FLAG@@"',
                'grep -E "^--(uid|user)=" "$WORK/run/e3.conf"',
                # Ownership preserved as 1:1 644 across prepare/add/clean/remove
                'Z2_UCI_FILE=/ro/tmp/uci_preset z2_prepare_lists "$WORK/run/lists"',
                'echo "@@STAT_PREPARE@@"',
                'stat -c "%u:%g %a" "$WORK/etc/lists/autohostlist.txt"',
                'z2_list_add autohostlist example.com blocked.example >/dev/null',
                'echo "@@STAT_ADD@@"',
                'stat -c "%u:%g %a" "$WORK/etc/lists/autohostlist.txt"',
                'z2_list_clean "$WORK/etc/lists/autohostlist.txt"',
                'echo "@@STAT_CLEAN@@"',
                'stat -c "%u:%g %a" "$WORK/etc/lists/autohostlist.txt"',
                'z2_list_remove autohostlist blocked.example >/dev/null',
                'echo "@@STAT_REMOVE@@"',
                'stat -c "%u:%g %a" "$WORK/etc/lists/autohostlist.txt"',
            ]
        )
        root_proc = _run_sh_script(
            root_script,
            user="0:0",
            mounts={
                PKG_FILES_DIR: ("/ro/pkg", "ro"),
                BUNDLE_DIR: ("/ro/bundle", "ro"),
                tmp_dir: ("/ro/tmp", "ro"),
            },
        )
        assert root_proc.returncode == 0, f"root uid test failed:\nSTDOUT:\n{root_proc.stdout}\nSTDERR:\n{root_proc.stderr}"

        sections: dict[str, list[str]] = {}
        cur: str | None = None
        for ln in root_proc.stdout.splitlines():
            if ln.startswith("@@") and ln.endswith("@@"):
                cur = ln[2:-2]
                sections[cur] = []
            elif cur is not None:
                sections[cur].append(ln)

        assert sections["PRESET_UID"] == ["--uid=1:1"]
        assert sections["EXPERT_DEF_UID"] == ["--uid=1:1"]
        assert sections["EXPERT_USER_FLAG"] == ["--user=nobody"]
        assert sections["EXPERT_UID_FLAG"] == ["--uid=65534:65534"]
        assert sections["STAT_PREPARE"] == ["1:1 644"]
        assert sections["STAT_ADD"] == ["1:1 644"]
        assert sections["STAT_CLEAN"] == ["1:1 644"]
        assert sections["STAT_REMOVE"] == ["1:1 644"]

        # Part 2: Run real nfqws2 validate as non-root 65534:65534 with autohostlist=1.
        nonroot_script = "\n".join(
            [
                "set -eu",
                'WORK=$(mktemp -d /tmp/z2val_ah.XXXXXX)',
                'trap \'rm -rf "$WORK"\' EXIT',
                'mkdir -p "$WORK/bin" "$WORK/share/lib" "$WORK/share/presets" "$WORK/share/fakes" "$WORK/share/lists" "$WORK/share/lua" "$WORK/etc/lists" "$WORK/run"',
                'cp -f /ro/tmp/nfqws2 "$WORK/bin/nfqws2"',
                'chmod 0755 "$WORK/bin/nfqws2"',
                'cp -f /ro/pkg/usr/bin/zapret2-ctl "$WORK/bin/zapret2-ctl"',
                'chmod 0755 "$WORK/bin/zapret2-ctl"',
                'cp -f /ro/pkg/usr/share/zapret2-wrt/lib/*.sh "$WORK/share/lib/"',
                'cp -f /ro/pkg/usr/share/zapret2-wrt/lua/blobs-loader.lua "$WORK/share/lua/"',
                'cp -f /ro/tmp/lua/*.lua "$WORK/share/lua/"',
                'cp -f /ro/bundle/lua/*.lua "$WORK/share/lua/" 2>/dev/null || true',
                'cp -f /ro/bundle/presets/*.preset "$WORK/share/presets/"',
                'cp -f /ro/bundle/manifest.json "$WORK/share/presets/manifest.json"',
                'cp -f /ro/bundle/fakes/*.bin "$WORK/share/fakes/"',
                'cp -f /ro/bundle/lists/*.txt "$WORK/share/lists/"',
                'export Z2_SHARE_DIR="$WORK/share"',
                'export Z2_ETC_DIR="$WORK/etc"',
                'export Z2_RUN_DIR="$WORK/run"',
                'export Z2_NFQWS2="$WORK/bin/nfqws2"',
                'export Z2_UCI_FILE=/ro/tmp/uci_preset',
                'sh "$WORK/bin/zapret2-ctl" render',
                'grep -q "^--uid=1:1$" "$WORK/run/args.conf"',
                'grep -q "^--hostlist-auto=" "$WORK/run/args.conf"',
                'sh "$WORK/bin/zapret2-ctl" validate',
                'echo OK',
            ]
        )
        nonroot_proc = _run_sh_script(
            nonroot_script,
            user="65534:65534",
            mounts={
                PKG_FILES_DIR: ("/ro/pkg", "ro"),
                BUNDLE_DIR: ("/ro/bundle", "ro"),
                tmp_dir: ("/ro/tmp", "ro"),
            },
        )
        assert nonroot_proc.returncode == 0, f"non-root validate with autohostlist failed:\nSTDOUT:\n{nonroot_proc.stdout}\nSTDERR:\n{nonroot_proc.stderr}"
        assert nonroot_proc.stdout.strip().endswith("OK")
