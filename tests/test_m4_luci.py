"""Tests for zapret2-wrt Stage M4 (LuCI views, ACL/rpcd parity, M4 RPC methods, po2lmo/RU i18n, APK check)."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PKG_FILES_DIR = REPO_ROOT / "packages" / "zapret2-wrt" / "files"
LIB_DIR = PKG_FILES_DIR / "usr" / "share" / "zapret2-wrt" / "lib"
LUCI_DIR = REPO_ROOT / "luci-app-zapret2-wrt"
HTDOCS_DIR = LUCI_DIR / "htdocs"
API_JS_PATH = HTDOCS_DIR / "luci-static" / "resources" / "zapret2" / "api.js"
RPCD_PATH = LUCI_DIR / "root" / "usr" / "libexec" / "rpcd" / "zapret2"
MENU_PATH = LUCI_DIR / "root" / "usr" / "share" / "luci" / "menu.d" / "luci-app-zapret2-wrt.json"
ACL_PATH = LUCI_DIR / "root" / "usr" / "share" / "rpcd" / "acl.d" / "luci-app-zapret2-wrt.json"
PO_RU_PATH = LUCI_DIR / "po" / "ru" / "zapret2-wrt.po"
TOOLS_DIR = REPO_ROOT / "tools"
BUILD_APK_PATH = TOOLS_DIR / "build-apk.py"
DOCKER_TEST_IMAGE = "nginx:1.27-alpine"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from po2lmo import _unquote_po_string, compile_po_to_lmo, read_lmo, sfh_hash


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
    timeout: int = 90,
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


def _make_minimal_uci() -> str:
    return (
        "config main 'main'\n"
        "\toption enabled '1'\n"
        "\toption mode 'preset'\n"
        "\toption preset 'fixture_preset'\n"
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
        "\toption flowoffload 'hardware'\n"
        "\toption auto_ports '1'\n"
        "\toption extra_ports_tcp ''\n"
        "\toption extra_ports_udp ''\n"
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


def _parse_po_raw_entries(po_path: Path) -> list[dict[str, Any]]:
    """Parse all non-header .po entries, preserving empty msgstr for validation."""
    text = po_path.read_text(encoding="utf-8-sig")
    entries: list[dict[str, Any]] = []

    msgctxt: str | None = None
    msgid: str | None = None
    msgstr: str | None = None
    fuzzy = False
    active_field: str | None = None

    def flush() -> None:
        nonlocal msgctxt, msgid, msgstr, fuzzy, active_field
        if msgid is not None and not (msgid == "" and not msgctxt):
            entries.append(
                {
                    "msgctxt": msgctxt,
                    "msgid": msgid,
                    "msgstr": "" if msgstr is None else msgstr,
                    "fuzzy": fuzzy,
                }
            )
        msgctxt = None
        msgid = None
        msgstr = None
        fuzzy = False
        active_field = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if line.startswith("#"):
            if line.startswith("#,"):
                flags = {f.strip() for f in line[2:].split(",")}
                if "fuzzy" in flags:
                    fuzzy = True
            continue
        if line.startswith('"'):
            piece = _unquote_po_string(line)
            if active_field == "msgctxt":
                msgctxt = (msgctxt or "") + piece
            elif active_field == "msgid":
                msgid = (msgid or "") + piece
            elif active_field == "msgstr":
                msgstr = (msgstr or "") + piece
            continue
        if line.startswith("msgctxt "):
            if msgid is not None or msgstr is not None:
                flush()
            msgctxt = _unquote_po_string(line[len("msgctxt ") :])
            active_field = "msgctxt"
        elif line.startswith("msgid "):
            if msgid is not None or msgstr is not None:
                flush()
            msgid = _unquote_po_string(line[len("msgid ") :])
            active_field = "msgid"
        elif line.startswith("msgstr "):
            msgstr = _unquote_po_string(line[len("msgstr ") :])
            active_field = "msgstr"
        else:
            active_field = None

    flush()
    return entries


def _unescape_js_string(raw: str, quote: str) -> str:
    simple = {
        "n": "\n",
        "t": "\t",
        "r": "\r",
        "\\": "\\",
        "'": "'",
        '"': '"',
    }
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in simple:
                out.append(simple[nxt])
                i += 2
                continue
            if nxt == quote:
                out.append(quote)
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_js_translation_strings(js_path: Path) -> set[str]:
    """Extract string literals passed directly as _('...') or _(\"...\") in JS."""
    text = js_path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"""(?<![A-Za-z0-9_$])_\(\s*(?:'((?:\\.|[^'\\])*)'|"((?:\\.|[^"\\])*)")\s*[,)]"""
    )
    found: set[str] = set()
    for match in pattern.finditer(text):
        if match.group(1) is not None:
            found.add(_unescape_js_string(match.group(1), "'"))
        elif match.group(2) is not None:
            found.add(_unescape_js_string(match.group(2), '"'))
    return found


def test_js_syntax_line_endings_and_no_innerhtml() -> None:
    """All LuCI JS files pass node --check, and all JS/CSS files use LF only with zero innerHTML."""
    js_files = sorted(HTDOCS_DIR.rglob("*.js"))
    css_files = sorted(HTDOCS_DIR.rglob("*.css"))
    js_names = {p.name for p in js_files}
    required = {"api.js", "overview.js", "strategies.js", "tester.js", "lists.js", "settings.js"}
    assert len(js_files) >= 6, f"expected at least 6 JS files under {HTDOCS_DIR}, got {len(js_files)}"
    assert required.issubset(js_names), f"missing required JS files: {sorted(required - js_names)}"

    for path in js_files + css_files:
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"CRLF line ending found in {path}"
        assert b"\r" not in raw, f"CR byte found in {path}"
        text = raw.decode("utf-8")
        assert "innerHTML" not in text, f"forbidden innerHTML usage found in {path}"

    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed")

    for js_file in js_files:
        proc = subprocess.run(
            [node_bin, "--check", str(js_file)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, (
            f"node --check failed for {js_file}:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )


def test_menu_acl_rpcd_and_api_parity() -> None:
    """Menu paths, ACL read/write sets, rpcd list (37 methods), and api.js rpc.declare parity."""
    menu_data = json.loads(MENU_PATH.read_text(encoding="utf-8"))
    assert "admin/services/zapret2" in menu_data
    view_paths = {
        entry.get("action", {}).get("path")
        for entry in menu_data.values()
        if isinstance(entry, dict) and entry.get("action", {}).get("type") == "view"
    }
    expected_views = {
        "zapret2/overview",
        "zapret2/strategies",
        "zapret2/tester",
        "zapret2/lists",
        "zapret2/settings",
    }
    assert expected_views.issubset(view_paths), (
        f"missing menu views: {sorted(expected_views - view_paths)}"
    )

    acl_data = json.loads(ACL_PATH.read_text(encoding="utf-8"))
    app_acl = acl_data["luci-app-zapret2-wrt"]
    read_methods = set(app_acl["read"]["ubus"]["zapret2"])
    write_methods = set(app_acl["write"]["ubus"]["zapret2"])

    overlap = read_methods & write_methods
    assert not overlap, f"ACL methods duplicated in read and write: {sorted(overlap)}"
    admin = acl_data["luci-app-zapret2-wrt-backup"]
    assert "read" not in admin and "uci" not in app_acl["write"]
    backup = set(admin["write"]["ubus"]["zapret2"])
    assert backup == {"backup_export", "backup_restore"}
    assert backup.isdisjoint(read_methods | write_methods)
    acl_methods = read_methods | write_methods | backup

    mounts = {RPCD_PATH: ("/ro/rpcd-zapret2", "ro")}
    script = "\n".join(
        [
            "set -eu",
            "sh -n /ro/rpcd-zapret2",
            'echo "@@RPCD_LIST@@"',
            "sh /ro/rpcd-zapret2 list",
        ]
    )
    proc = _run_sh_script(script, mounts=mounts)
    assert proc.returncode == 0, f"rpcd syntax/list failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    sec = _extract_sections(proc.stdout)
    rpcd_methods = set(json.loads(sec["RPCD_LIST"]).keys())
    assert len(rpcd_methods) == 37, f"expected 37 rpcd methods, got {len(rpcd_methods)}: {sorted(rpcd_methods)}"
    assert rpcd_methods == acl_methods, (
        f"rpcd/ACL mismatch: missing_from_acl={sorted(rpcd_methods - acl_methods)}, "
        f"orphan_in_acl={sorted(acl_methods - rpcd_methods)}"
    )

    api_text = API_JS_PATH.read_text(encoding="utf-8")
    declared = set(
        re.findall(
            r"""rpc\.declare\s*\(\s*\{[^}]*object\s*:\s*['"]zapret2['"][^}]*method\s*:\s*['"]([A-Za-z0-9_]+)['"]""",
            api_text,
            flags=re.DOTALL,
        )
    )
    assert declared, "no zapret2 rpc.declare calls found in api.js"
    missing_from_rpcd = sorted(declared - rpcd_methods)
    assert not missing_from_rpcd, f"api.js declares unknown rpcd methods: {missing_from_rpcd}"


def test_rpcd_m4_custom_profile_and_fake_upload() -> None:
    """Test custom_profile_get, custom_profile_set, and fake_upload in BusyBox ash."""
    with tempfile.TemporaryDirectory(prefix="z2_m4_cp_") as tmp_str:
        tmp_dir = Path(tmp_str)
        _write_lf(tmp_dir / "uci", _make_minimal_uci())

        fixture_preset = (
            "# id: fixture_preset\n"
            "# name: Fixture Preset\n"
            "# ports_tcp: 80,443\n"
            "# ports_udp: 443\n"
            "# tags: general\n"
            "# supports_youtube_ws: false\n"
            "\n"
            "[global]\n"
            "--lua-init=@{{LUA_DIR}}/zapret-lib.lua\n"
            "\n"
            "[profile: tcp_443]\n"
            "--filter-tcp=80,443\n"
            "--hostlist={{LIST_GENERAL}}\n"
            "--hostlist-exclude={{LIST_EXCLUDE}}\n"
            "--lua-desync=fake:blob=tls_google:repeats=2\n"
        )
        _write_lf(tmp_dir / "fixture_preset.preset", fixture_preset)
        existing_custom = "--filter-tcp=443\n--lua-desync=multisplit:pos=1\n"
        _write_lf(tmp_dir / "existing_custom.profile", existing_custom)

        # Stub zapret2-ctl that records argv, Z2_ETC_DIR, custom.profile, and UCI mode
        stub_ctl = (
            "#!/bin/sh\n"
            'printf "ARGS=%s\\n" "$*" > "$STUB_LOG"\n'
            'printf "ETC=%s\\n" "${Z2_ETC_DIR:-}" >> "$STUB_LOG"\n'
            'printf "UCI=%s\\n" "${Z2_UCI_FILE:-}" >> "$STUB_LOG"\n'
            'if [ -n "${Z2_UCI_FILE:-}" ] && [ -f "$Z2_UCI_FILE" ]; then\n'
            '  grep "option mode" "$Z2_UCI_FILE" >> "$STUB_LOG" || true\n'
            "fi\n"
            'if [ -f "${Z2_ETC_DIR:-}/custom.profile" ]; then\n'
            '  printf "STAGED_PROFILE=%s\\n" "$(cat "$Z2_ETC_DIR/custom.profile")" >> "$STUB_LOG"\n'
            "fi\n"
            'if [ "${STUB_RC:-0}" -ne 0 ]; then\n'
            '  echo "stub validate failed" >&2\n'
            "fi\n"
            'exit "${STUB_RC:-0}"\n'
        )
        _write_lf(tmp_dir / "stub_ctl", stub_ctl)

        valid_bin = bytes(range(32)) + b"zapret2-fake-payload"
        oversized_bin = b"\xab" * 16385

        payloads = {
            "cp_get_empty": {},
            "cp_get_preset": {"from_preset": "fixture_preset"},
            "cp_get_bad_preset": {"from_preset": "../evil"},
            "cp_set_empty": {"content": "   \n\t \n", "validate_only": 0},
            "cp_set_val_empty": {"content": "   \n\t \n", "validate_only": 1},
            "cp_set_val_ok": {
                "content": "--filter-tcp=80,443\n--lua-desync=fake:blob=tls_google\n",
                "validate_only": 1,
            },
            "cp_set_val_fail": {
                "content": "--bad-option=123\n",
                "validate_only": 1,
            },
            "cp_set_save": {
                "content": "--filter-tcp=443\r\n--lua-desync=split2\r\n",
                "validate_only": 0,
            },
            "fake_ok": {
                "name": "my_custom_fake.bin",
                "data_b64": base64.b64encode(valid_bin).decode("ascii"),
            },
            "fake_traversal": {
                "name": "../evil.bin",
                "data_b64": base64.b64encode(b"1234").decode("ascii"),
            },
            "fake_slash": {
                "name": "bad/name.bin",
                "data_b64": base64.b64encode(b"1234").decode("ascii"),
            },
            "fake_ext": {
                "name": "notbin.txt",
                "data_b64": base64.b64encode(b"1234").decode("ascii"),
            },
            "fake_bad_b64": {
                "name": "good_name.bin",
                "data_b64": "!!!not-valid-base64!!!",
            },
            "fake_oversized": {
                "name": "too_big.bin",
                "data_b64": base64.b64encode(oversized_bin).decode("ascii"),
            },
        }
        for key, obj in payloads.items():
            _write_lf(tmp_dir / f"req_{key}.json", json.dumps(obj))

        mounts = {
            LIB_DIR: ("/ro/lib", "ro"),
            RPCD_PATH: ("/ro/rpcd-zapret2", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                'WORK="/tmp/z2_m4_cp"',
                'rm -rf "$WORK"',
                'mkdir -p "$WORK/share/lib" "$WORK/share/presets" "$WORK/share/lua" "$WORK/share/fakes" "$WORK/etc/lists" "$WORK/etc/fakes" "$WORK/run"',
                'cp /ro/lib/*.sh "$WORK/share/lib/"',
                'cp /ro/tmp/fixture_preset.preset "$WORK/share/presets/fixture_preset.preset"',
                'cp /ro/tmp/uci "$WORK/etc/zapret2.uci"',
                'cp /ro/tmp/stub_ctl "$WORK/stub_ctl"',
                'chmod +x "$WORK/stub_ctl"',
                'cp /ro/rpcd-zapret2 "$WORK/rpcd-zapret2"',
                'chmod +x "$WORK/rpcd-zapret2"',
                'export Z2_SHARE_DIR="$WORK/share"',
                'export Z2_ETC_DIR="$WORK/etc"',
                'export Z2_RUN_DIR="$WORK/run"',
                'export Z2_UCI_FILE="$WORK/etc/zapret2.uci"',
                'export Z2_CTL="$WORK/stub_ctl"',
                'export STUB_LOG="$WORK/run/stub.log"',
                'call() { echo "@@$1@@"; sh "$WORK/rpcd-zapret2" call "$2" < "/ro/tmp/req_${3}.json"; }',
                # custom_profile_get
                "call CP_GET_MISSING custom_profile_get cp_get_empty",
                'cp /ro/tmp/existing_custom.profile "$Z2_ETC_DIR/custom.profile"',
                "call CP_GET_EXISTING custom_profile_get cp_get_empty",
                "call CP_GET_PRESET custom_profile_get cp_get_preset",
                "call CP_GET_BAD_PRESET custom_profile_get cp_get_bad_preset",
                # custom_profile_set
                "call CP_SET_EMPTY custom_profile_set cp_set_empty",
                "call CP_SET_VAL_EMPTY custom_profile_set cp_set_val_empty",
                'STUB_RC=0 call CP_SET_VAL_OK custom_profile_set cp_set_val_ok',
                'echo "@@STUB_LOG_OK@@"',
                'cat "$STUB_LOG"',
                'echo "@@REAL_PROFILE_AFTER_VAL@@"',
                'cat "$Z2_ETC_DIR/custom.profile"',
                'echo "@@REAL_UCI_MODE_AFTER_VAL@@"',
                'grep "option mode" "$Z2_UCI_FILE"',
                'STUB_RC=1 call CP_SET_VAL_FAIL custom_profile_set cp_set_val_fail',
                "call CP_SET_SAVE custom_profile_set cp_set_save",
                'echo "@@SAVED_PROFILE@@"',
                'cat "$Z2_ETC_DIR/custom.profile"',
                # fake_upload
                "call FAKE_OK fake_upload fake_ok",
                'echo "@@FAKE_OK_B64@@"',
                'base64 < "$Z2_ETC_DIR/fakes/my_custom_fake.bin" | tr -d " \\t\\r\\n"',
                'echo ""',
                "call FAKE_TRAVERSAL fake_upload fake_traversal",
                "call FAKE_SLASH fake_upload fake_slash",
                "call FAKE_EXT fake_upload fake_ext",
                "call FAKE_BAD_B64 fake_upload fake_bad_b64",
                "call FAKE_OVERSIZED fake_upload fake_oversized",
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"m4 cp/fake test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        def j(name: str) -> dict[str, Any]:
            assert name in sec, f"missing section {name}"
            return json.loads(sec[name])

        cp_missing = j("CP_GET_MISSING")
        assert cp_missing == {"ok": True, "exists": False, "source": "custom", "content": ""}

        cp_existing = j("CP_GET_EXISTING")
        assert cp_existing["ok"] is True
        assert cp_existing["exists"] is True
        assert cp_existing["source"] == "custom"
        assert cp_existing["content"] == existing_custom

        cp_preset = j("CP_GET_PRESET")
        assert cp_preset["ok"] is True
        assert cp_preset["source"] == "preset"
        assert "{{LUA_DIR}}" in cp_preset["content"]
        assert "{{LIST_GENERAL}}" in cp_preset["content"]
        assert "{{LIST_EXCLUDE}}" in cp_preset["content"]
        assert "--qnum=" not in cp_preset["content"]
        assert "--fwmark=" not in cp_preset["content"]
        assert "--uid=" not in cp_preset["content"]

        assert j("CP_GET_BAD_PRESET")["ok"] is False

        assert j("CP_SET_EMPTY")["ok"] is False
        assert j("CP_SET_VAL_EMPTY")["ok"] is False

        cp_val_ok = j("CP_SET_VAL_OK")
        assert cp_val_ok["ok"] is True
        assert cp_val_ok["validated"] is True
        assert cp_val_ok["code"] == 0

        stub_log = sec["STUB_LOG_OK"]
        assert "ARGS=validate" in stub_log
        assert "option mode 'expert'" in stub_log
        assert "--filter-tcp=80,443" in stub_log

        assert sec["REAL_PROFILE_AFTER_VAL"] + "\n" == existing_custom
        assert "option mode 'preset'" in sec["REAL_UCI_MODE_AFTER_VAL"]

        cp_val_fail = j("CP_SET_VAL_FAIL")
        assert cp_val_fail["ok"] is False
        assert cp_val_fail["validated"] is False
        assert cp_val_fail["code"] == 1
        assert "stub validate failed" in cp_val_fail["output"]

        cp_save = j("CP_SET_SAVE")
        assert cp_save["ok"] is True
        expected_saved = "--filter-tcp=443\n--lua-desync=split2\n"
        assert cp_save["bytes"] == len(expected_saved.encode("utf-8"))
        assert cp_save["lines"] == 2
        assert sec["SAVED_PROFILE"] + "\n" == expected_saved

        fake_ok = j("FAKE_OK")
        assert fake_ok["ok"] is True
        assert fake_ok["name"] == "my_custom_fake"
        assert fake_ok["size"] == len(valid_bin)
        assert base64.b64decode(sec["FAKE_OK_B64"].strip()) == valid_bin

        assert j("FAKE_TRAVERSAL")["ok"] is False
        assert j("FAKE_SLASH")["ok"] is False
        assert j("FAKE_EXT")["ok"] is False
        assert j("FAKE_BAD_B64")["ok"] is False
        assert j("FAKE_OVERSIZED")["ok"] is False


def test_rpcd_m4_debug_temp_and_backup_roundtrip_and_security() -> None:
    """Test debug_temp timer/clamp/cancel, backup_export/restore round-trip, and tar security checks."""
    with tempfile.TemporaryDirectory(prefix="z2_m4_bk_") as tmp_str:
        tmp_dir = Path(tmp_str)
        uci_text = _make_minimal_uci()
        _write_lf(tmp_dir / "uci", uci_text)

        stub_ctl = (
            "#!/bin/sh\n"
            'printf "%s\\n" "$*" >> "$STUB_CALLS"\n'
            'if [ "$1" = restore-dir ]; then cp -a "$2/etc" "$Z2_RESTORE_ROOT/"; fi\n'
            'exit "${STUB_RC:-0}"\n'
        )
        _write_lf(tmp_dir / "stub_ctl", stub_ctl)

        # Build malicious tar.gz archives
        evil_traversal = _make_tar_gz_bytes(
            lambda tf: _add_tar_file(tf, "../etc/passwd", b"root:x:0:0:::\n")
        )
        evil_disallowed = _make_tar_gz_bytes(
            lambda tf: _add_tar_file(tf, "etc/shadow", b"root:*:0:0:::\n")
        )
        evil_symlink = _make_tar_gz_bytes(
            lambda tf: _add_tar_symlink(tf, "etc/zapret2-wrt/evil_link", "/etc/passwd")
        )

        payloads = {
            "debug_on_5": {"enabled": 1, "minutes": 5},
            "debug_on_99": {"enabled": 1, "minutes": 99},
            "debug_off": {"enabled": 0},
            "empty": {},
            "restore_traversal": {"data_b64": base64.b64encode(evil_traversal).decode("ascii")},
            "restore_disallowed": {"data_b64": base64.b64encode(evil_disallowed).decode("ascii")},
            "restore_symlink": {"data_b64": base64.b64encode(evil_symlink).decode("ascii")},
        }
        for key, obj in payloads.items():
            _write_lf(tmp_dir / f"req_{key}.json", json.dumps(obj))

        mounts = {
            LIB_DIR: ("/usr/share/zapret2-wrt/lib", "ro"),
            RPCD_PATH: ("/ro/rpcd-zapret2", "ro"),
            tmp_dir: ("/ro/tmp", "ro"),
        }
        script = "\n".join(
            [
                "set -eu",
                'WORK="/tmp/z2_m4_bk"',
                'rm -rf "$WORK"',
                'mkdir -p "$WORK/etc/lists" "$WORK/etc/fakes" "$WORK/etc/last-good" "$WORK/run" "$WORK/restore_root"',
                'cp /ro/tmp/uci "$WORK/etc/zapret2.uci"',
                'printf "example.com\\n" > "$WORK/etc/lists/list-general-user.txt"',
                'printf "custom-arg\\n" > "$WORK/etc/custom.profile"',
                'printf "FAKEBIN" > "$WORK/etc/fakes/test.bin"',
                'printf "should-be-excluded\\n" > "$WORK/etc/last-good/args.conf"',
                'cp /ro/tmp/stub_ctl "$WORK/stub_ctl"',
                'chmod +x "$WORK/stub_ctl"',
                'cp /ro/rpcd-zapret2 "$WORK/rpcd-zapret2"',
                'chmod +x "$WORK/rpcd-zapret2"',
                'export Z2_ETC_DIR="$WORK/etc"',
                'export Z2_RUN_DIR="$WORK/run"',
                'export Z2_UCI_FILE="$WORK/etc/zapret2.uci"',
                'export Z2_CTL="$WORK/stub_ctl"',
                'export Z2_RESTORE_ROOT="$WORK/restore_root"',
                'export STUB_CALLS="$WORK/run/calls.log"',
                'cleanup_timer() { [ -f "$Z2_RUN_DIR/debug_timer.pid" ] && kill "$(cat "$Z2_RUN_DIR/debug_timer.pid")" 2>/dev/null || true; }',
                "trap cleanup_timer EXIT",
                'call() { echo "@@$1@@"; sh "$WORK/rpcd-zapret2" call "$2" < "/ro/tmp/req_${3}.json"; }',
                # debug_temp enable 5
                ': > "$STUB_CALLS"',
                "call DEBUG_ON_5 debug_temp debug_on_5",
                'test "$(cat "$Z2_RUN_DIR/debug_until")" -gt "$(date +%s)"',
                'echo "@@PID_ON_5@@"',
                'test -f "$Z2_RUN_DIR/debug_timer.pid" && cat "$Z2_RUN_DIR/debug_timer.pid" || echo MISSING',
                'echo "@@CALLS_ON_5@@"',
                'cat "$STUB_CALLS"',
                # debug_temp clamp 99 -> 30
                ': > "$STUB_CALLS"',
                "call DEBUG_ON_99 debug_temp debug_on_99",
                'echo "@@PID_ON_99@@"',
                'cat "$Z2_RUN_DIR/debug_timer.pid"',
                # debug_temp disable
                ': > "$STUB_CALLS"',
                "call DEBUG_OFF debug_temp debug_off",
                'echo "@@PID_AFTER_OFF@@"',
                'test -e "$Z2_RUN_DIR/debug_timer.pid" && echo EXISTS || echo REMOVED',
                'echo "@@CALLS_OFF@@"',
                'cat "$STUB_CALLS"',
                'test ! -e "$Z2_RUN_DIR/debug_until"',
                'STUB_RC=1 call DEBUG_FAIL debug_temp debug_on_5',
                'test ! -e "$Z2_RUN_DIR/debug_until"',
                'test ! -e "$Z2_RUN_DIR/debug_timer.pid"',
                # backup_export
                "call BK_EXPORT backup_export empty",
                # backup_restore round-trip using exported data_b64 via awk extraction
                'sh "$WORK/rpcd-zapret2" call backup_export < /ro/tmp/req_empty.json > "$WORK/run/export.json"',
                'awk \'{ if (match($0, /"data_b64":"[^"]*"/)) { s = substr($0, RSTART + 12, RLENGTH - 13); printf "{\\"data_b64\\":\\"%s\\"}\\n", s } }\' "$WORK/run/export.json" > "$WORK/run/req_restore_ok.json"',
                ': > "$STUB_CALLS"',
                'echo "@@BK_RESTORE_OK@@"',
                'sh "$WORK/rpcd-zapret2" call backup_restore < "$WORK/run/req_restore_ok.json"',
                'echo "@@RESTORE_CALLS@@"',
                'cat "$STUB_CALLS"',
                'echo "@@RESTORED_CONFIG@@"',
                'cat "$Z2_RESTORE_ROOT/etc/config/zapret2"',
                'echo "@@RESTORED_CUSTOM@@"',
                'cat "$Z2_RESTORE_ROOT/etc/zapret2-wrt/custom.profile"',
                'echo "@@RESTORED_LIST@@"',
                'cat "$Z2_RESTORE_ROOT/etc/zapret2-wrt/lists/list-general-user.txt"',
                'echo "@@RESTORED_LAST_GOOD@@"',
                'test -e "$Z2_RESTORE_ROOT/etc/zapret2-wrt/last-good" && echo EXISTS || echo ABSENT',
                # Security rejection tests
                'rm -rf "$WORK/restore_root_sec" && mkdir -p "$WORK/restore_root_sec"',
                'Z2_RESTORE_ROOT="$WORK/restore_root_sec" sh "$WORK/rpcd-zapret2" call backup_restore < /ro/tmp/req_restore_traversal.json > "$WORK/run/res_trav.json"',
                'Z2_RESTORE_ROOT="$WORK/restore_root_sec" sh "$WORK/rpcd-zapret2" call backup_restore < /ro/tmp/req_restore_disallowed.json > "$WORK/run/res_dis.json"',
                'Z2_RESTORE_ROOT="$WORK/restore_root_sec" sh "$WORK/rpcd-zapret2" call backup_restore < /ro/tmp/req_restore_symlink.json > "$WORK/run/res_sym.json"',
                'echo "@@SEC_TRAVERSAL@@"',
                'cat "$WORK/run/res_trav.json"',
                'echo "@@SEC_DISALLOWED@@"',
                'cat "$WORK/run/res_dis.json"',
                'echo "@@SEC_SYMLINK@@"',
                'cat "$WORK/run/res_sym.json"',
                'echo "@@SEC_ROOT_FILES@@"',
                'find "$WORK/restore_root_sec" -mindepth 1 | wc -l | awk "{ print \\$1 + 0 }"',
            ]
        )
        proc = _run_sh_script(script, mounts=mounts)
        assert proc.returncode == 0, f"m4 debug/backup test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

        sec = _extract_sections(proc.stdout)

        def j(name: str) -> dict[str, Any]:
            assert name in sec, f"missing section {name}"
            return json.loads(sec[name])

        dbg5 = j("DEBUG_ON_5")
        assert dbg5 == {"ok": True, "enabled": True, "minutes": 5}
        assert sec["PID_ON_5"].strip().isdigit()
        calls_on_5 = sec["CALLS_ON_5"].splitlines()
        assert calls_on_5 == ["apply --reason debug_temp"]

        dbg99 = j("DEBUG_ON_99")
        assert dbg99 == {"ok": True, "enabled": True, "minutes": 30}
        assert sec["PID_ON_99"].strip().isdigit()

        dbg_off = j("DEBUG_OFF")
        assert dbg_off == {"ok": True, "enabled": False}
        assert sec["PID_AFTER_OFF"].strip() == "REMOVED"
        calls_off = sec["CALLS_OFF"].splitlines()
        assert calls_off == ["apply --reason debug_off"]
        assert j("DEBUG_FAIL")["ok"] is False

        bk_exp = j("BK_EXPORT")
        assert bk_exp["ok"] is True
        assert bk_exp["filename"].endswith(".tar.gz")
        raw_tar = base64.b64decode(bk_exp["data_b64"])
        assert len(raw_tar) == bk_exp["size"]
        with tarfile.open(fileobj=io.BytesIO(raw_tar), mode="r:gz") as tf:
            names = tf.getnames()
        assert "etc/config/zapret2" in names
        assert any(n.startswith("etc/zapret2-wrt/") for n in names)
        assert not any("last-good" in n for n in names)

        bk_res = j("BK_RESTORE_OK")
        assert bk_res["ok"] is True
        assert bk_res["restored"] is True
        assert bk_res["applied"] is True
        assert sec["RESTORE_CALLS"].strip().startswith("restore-dir /tmp/")
        assert sec["RESTORED_CONFIG"] + "\n" == uci_text
        assert sec["RESTORED_CUSTOM"].strip() == "custom-arg"
        assert sec["RESTORED_LIST"].strip() == "example.com"
        assert sec["RESTORED_LAST_GOOD"].strip() == "ABSENT"

        assert j("SEC_TRAVERSAL")["ok"] is False
        assert j("SEC_DISALLOWED")["ok"] is False
        assert j("SEC_SYMLINK")["ok"] is False
        assert sec["SEC_ROOT_FILES"].strip() == "0"


def test_po2lmo_golden_hashes_and_ru_localization(tmp_path: Path) -> None:
    """Verify SuperFastHash golden vectors, .lmo compilation, and full RU .po coverage/parity."""
    assert sfh_hash(b"Overview") == 0xADBAAE97
    assert sfh_hash(b"Zapret2") == 0xD52CB714
    assert sfh_hash(b"Strategy") == 0xEB280836

    assert PO_RU_PATH.is_file(), f"missing Russian translation catalog: {PO_RU_PATH}"

    lmo_path = tmp_path / "zapret2-wrt.ru.lmo"
    count = compile_po_to_lmo(PO_RU_PATH, lmo_path)
    assert count > 0
    catalog = read_lmo(lmo_path)
    assert catalog[sfh_hash(b"Overview")] == "Обзор"
    assert catalog[sfh_hash(b"Strategies")] == "Стратегии"
    assert catalog[sfh_hash(b"Strategy Tester")] == "Тест стратегий"
    assert catalog[sfh_hash(b"Lists & Devices")] == "Списки и устройства"
    assert catalog[sfh_hash(b"Settings & Diagnostics")] == "Настройки и диагностика"

    raw_entries = _parse_po_raw_entries(PO_RU_PATH)
    assert raw_entries, "no entries found in RU .po catalog"

    empty_entries = [e["msgid"] for e in raw_entries if not e["msgstr"]]
    assert not empty_entries, f"empty msgstr entries found in {PO_RU_PATH}: {empty_entries}"

    placeholder_re = re.compile(r"%[sd]")
    bad_placeholders = []
    for entry in raw_entries:
        src_ph = Counter(placeholder_re.findall(entry["msgid"]))
        dst_ph = Counter(placeholder_re.findall(entry["msgstr"]))
        if src_ph != dst_ph:
            bad_placeholders.append((entry["msgid"], dict(src_ph), dict(dst_ph)))
    assert not bad_placeholders, f"placeholder mismatch in RU .po: {bad_placeholders}"

    po_msgids = {e["msgid"] for e in raw_entries}

    expected_strings: set[str] = set()
    js_files = sorted(HTDOCS_DIR.rglob("*.js"))
    assert len(js_files) >= 6
    for js_file in js_files:
        expected_strings |= _extract_js_translation_strings(js_file)

    menu_data = json.loads(MENU_PATH.read_text(encoding="utf-8"))
    for entry in menu_data.values():
        if isinstance(entry, dict) and isinstance(entry.get("title"), str):
            expected_strings.add(entry["title"])

    missing_msgids = sorted(expected_strings - po_msgids)
    assert not missing_msgids, f"strings missing from {PO_RU_PATH}: {missing_msgids}"


def test_build_apk_luci_check_only() -> None:
    """build-apk.py --package luci-app-zapret2-wrt --check-only succeeds and reports lmo catalogs."""
    proc = subprocess.run(
        [
            sys.executable,
            str(BUILD_APK_PATH),
            "--package",
            "luci-app-zapret2-wrt",
            "--version",
            "0.4.0-r1",
            "--check-only",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, (
        f"build-apk.py --check-only failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    assert "lmo catalogs:" in proc.stdout, f"expected 'lmo catalogs:' in stdout:\n{proc.stdout}"


def test_luci_drafts_and_chunk_transport() -> None:
    subprocess.run(["node", "tests/luci_behaviour.js"], cwd=REPO_ROOT, check=True, timeout=15)
