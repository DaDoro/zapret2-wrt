"""Tests for zapret2-wrt Stage M6 (IPK/APK packaging, feeds, presets bundle e2e, installer, CI workflows, docs)."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
BUILD_IPK = TOOLS_DIR / "build-ipk.py"
BUILD_APK = TOOLS_DIR / "build-apk.py"
BUILD_FEEDS = TOOLS_DIR / "build-feeds.py"
INSTALL_SH = REPO_ROOT / "scripts" / "install.sh"
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
PKG_FILES_DIR = REPO_ROOT / "packages" / "zapret2-wrt" / "files"
LIB_DIR = PKG_FILES_DIR / "usr" / "share" / "zapret2-wrt" / "lib"
CTL_PATH = PKG_FILES_DIR / "usr" / "bin" / "zapret2-ctl"
CACHE_TARBALL = REPO_ROOT / ".cache" / "zapret2-v1.0.9-openwrt-embedded.tar.gz"
CACHE_BUNDLE = REPO_ROOT / ".cache" / "bundle"

MIPSEL_BUDGET_BYTES = 700 * 1024  # 716800
LUCI_BUDGET_BYTES = 70 * 1024  # 71680

DOCKER_SH_IMAGE = "nginx:1.27-alpine"
DOCKER_APK_IMAGE = "alpine:edge"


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
    image: str = DOCKER_SH_IMAGE,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    """Run a BusyBox ash script in Docker using binary UTF-8 stdin bytes."""
    payload = script_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    if not _docker_image_present(image):
        pytest.skip(f"Docker image {image} not available")

    cmd: list[str] = ["docker", "run", "--rm", "-i"]
    if mounts:
        for host_path, (container_path, mode) in mounts.items():
            cmd.extend(["-v", f"{host_path.resolve().as_posix()}:{container_path}:{mode}"])
    if env:
        for key, value in env.items():
            cmd.extend(["-e", f"{key}={value}"])
    cmd.extend([image, "sh"])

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


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run_py(script: Path, *args: str, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _parse_control_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()
    return fields


def _read_ipk_parts(ipk_path: Path) -> tuple[bytes, dict[str, tuple[bytes, int]], dict[str, tuple[bytes | None, int, bool]]]:
    """Read debian-binary, control.tar.gz entries, and data.tar.gz entries from an .ipk."""
    with tarfile.open(ipk_path, mode="r:gz") as outer_tf:
        outer_names = outer_tf.getnames()
        assert "./debian-binary" in outer_names, f"missing ./debian-binary: {outer_names}"
        assert "./control.tar.gz" in outer_names, f"missing ./control.tar.gz: {outer_names}"
        assert "./data.tar.gz" in outer_names, f"missing ./data.tar.gz: {outer_names}"

        deb_f = outer_tf.extractfile("./debian-binary")
        ctl_f = outer_tf.extractfile("./control.tar.gz")
        data_f = outer_tf.extractfile("./data.tar.gz")
        assert deb_f is not None and ctl_f is not None and data_f is not None
        debian_binary = deb_f.read()
        ctl_bytes = ctl_f.read()
        data_bytes = data_f.read()

    control_entries: dict[str, tuple[bytes, int]] = {}
    with tarfile.open(fileobj=io.BytesIO(ctl_bytes), mode="r:gz") as ctl_tf:
        for member in ctl_tf.getmembers():
            if member.isfile():
                fh = ctl_tf.extractfile(member)
                assert fh is not None
                control_entries[member.name] = (fh.read(), member.mode & 0o777)

    data_entries: dict[str, tuple[bytes | None, int, bool]] = {}
    with tarfile.open(fileobj=io.BytesIO(data_bytes), mode="r:gz") as data_tf:
        for member in data_tf.getmembers():
            if member.isfile():
                fh = data_tf.extractfile(member)
                content = fh.read() if fh is not None else b""
                data_entries[member.name] = (content, member.mode & 0o777, False)
            else:
                data_entries[member.name] = (None, member.mode & 0o777, member.isdir())

    return debian_binary, control_entries, data_entries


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


def _parse_sha256sums(text: str) -> dict[str, str]:
    sums: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        assert len(parts) == 2, f"malformed SHA256SUMS line: {raw!r}"
        digest, name = parts
        name = name.lstrip("*").lstrip("./")
        sums[name] = digest.lower()
    return sums


def _make_synthetic_bundle(bundle_dir: Path) -> Path:
    """Create a minimal valid Flowseal-style bundle for environments without .cache/bundle."""
    manifest = {
        "schema": 1,
        "version": "2.0.0-20260101",
        "upstream_version": "2.0.0",
        "upstream_commit": "0000000",
        "presets_count": 1,
        "youtube_ws_modes": {
            "disabled": {"global_args": [], "profile_name": None, "profile_args": []},
        },
    }
    _write_lf(bundle_dir / "manifest.json", json.dumps(manifest, indent=2) + "\n")
    _write_lf(
        bundle_dir / "presets" / "general.preset",
        (
            "# id: general\n"
            "# name: General\n"
            "# ports_tcp: 80,443\n"
            "# ports_udp: 443\n"
            "# tags: general\n"
            "# supports_youtube_ws: false\n"
            "\n"
            "[global]\n"
            "--comment=synthetic\n"
            "\n"
            "[profile: tcp_443]\n"
            "--filter-tcp=80,443\n"
            "--lua-desync=multisplit:pos=1\n"
        ),
    )
    _write_lf(bundle_dir / "lists" / "list-general.txt", "example.com\n")
    return bundle_dir


def _make_minimal_uci() -> str:
    return (
        "config main 'main'\n"
        "\toption enabled '1'\n"
        "\toption mode 'preset'\n"
        "\toption preset 'general'\n"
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
        "\n"
        "config hooks 'hooks'\n"
        "\toption enabled '1'\n"
        "\toption ubus_events '0'\n"
        "\toption watchdog '0'\n"
        "\toption watchdog_interval '5'\n"
        "\n"
        "config updates 'updates'\n"
        "\toption presets_repo 'example/zapret2-wrt'\n"
        "\toption auto_update_lists '0'\n"
        "\toption auto_update_interval '24'\n"
    )


def test_build_ipk_core_and_luci_within_budgets(tmp_path: Path) -> None:
    """Build luci-app-zapret2-wrt and (when cached) zapret2-wrt IPKs and verify structure & budgets."""
    ipk_dir = tmp_path / "ipk"
    proc = _run_py(
        BUILD_IPK,
        "--package",
        "luci-app-zapret2-wrt",
        "--arch",
        "all",
        "--version",
        "1.0.0-r1",
        "--output-dir",
        str(ipk_dir),
    )
    assert proc.returncode == 0, f"luci build-ipk failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    luci_ipk = ipk_dir / "luci-app-zapret2-wrt_1.0.0-r1_all.ipk"
    assert luci_ipk.is_file()
    assert 0 < luci_ipk.stat().st_size <= LUCI_BUDGET_BYTES, (
        f"luci IPK exceeds 70 KiB budget: {luci_ipk.stat().st_size} > {LUCI_BUDGET_BYTES}"
    )

    deb_bin, ctl_entries, data_entries = _read_ipk_parts(luci_ipk)
    assert deb_bin == b"2.0\n"

    assert "./control" in ctl_entries
    ctl_text = ctl_entries["./control"][0].decode("utf-8")
    assert "\r" not in ctl_text
    ctl_fields = _parse_control_fields(ctl_text)
    assert ctl_fields.get("Package") == "luci-app-zapret2-wrt"
    assert ctl_fields.get("Version") == "1.0.0-r1"
    assert ctl_fields.get("Architecture") == "all"
    assert ctl_fields.get("Depends")
    assert int(ctl_fields.get("Installed-Size", "0")) > 0

    for script_name in ("./postinst", "./postrm"):
        assert script_name in ctl_entries, f"missing {script_name} in control.tar.gz"
        script_bytes, script_mode = ctl_entries[script_name]
        assert script_mode & 0o111, f"{script_name} is not executable: mode={oct(script_mode)}"
        assert b"IPKG_INSTROOT" in script_bytes
        assert b"\r" not in script_bytes

    assert "./usr/libexec/rpcd/zapret2" in data_entries
    assert data_entries["./usr/libexec/rpcd/zapret2"][1] == 0o755
    assert "./usr/lib/lua/luci/i18n/zapret2-wrt.ru.lmo" in data_entries
    assert "./www/luci-static/resources/zapret2/api.js" in data_entries
    for view_name in ("overview.js", "strategies.js", "tester.js", "lists.js", "settings.js"):
        view_path = f"./www/luci-static/resources/view/zapret2/{view_name}"
        assert view_path in data_entries, f"missing view {view_path} in luci data.tar.gz"

    if CACHE_TARBALL.is_file() and CACHE_BUNDLE.is_dir():
        proc_core = _run_py(
            BUILD_IPK,
            "--package",
            "zapret2-wrt",
            "--arch",
            "mipsel_24kc",
            "--version",
            "1.0.0-r1",
            "--zapret2-tarball",
            str(CACHE_TARBALL),
            "--bundle",
            str(CACHE_BUNDLE),
            "--output-dir",
            str(ipk_dir),
        )
        assert proc_core.returncode == 0, (
            f"core build-ipk failed:\nSTDOUT:\n{proc_core.stdout}\nSTDERR:\n{proc_core.stderr}"
        )

        core_ipk = ipk_dir / "zapret2-wrt_1.0.0-r1_mipsel_24kc.ipk"
        assert core_ipk.is_file()
        assert 0 < core_ipk.stat().st_size <= MIPSEL_BUDGET_BYTES, (
            f"core IPK exceeds 700 KiB budget: {core_ipk.stat().st_size} > {MIPSEL_BUDGET_BYTES}"
        )

        c_deb, c_ctl, c_data = _read_ipk_parts(core_ipk)
        assert c_deb == b"2.0\n"

        c_ctl_text = c_ctl["./control"][0].decode("utf-8")
        assert "\r" not in c_ctl_text
        c_fields = _parse_control_fields(c_ctl_text)
        assert c_fields.get("Package") == "zapret2-wrt"
        assert c_fields.get("Version") == "1.0.0-r1"
        assert c_fields.get("Architecture") == "mipsel_24kc"
        assert c_fields.get("Conflicts") == "zapret, zapret2"
        assert c_fields.get("Depends") == "kmod-nft-queue"

        assert "./conffiles" in c_ctl
        conffiles_text = c_ctl["./conffiles"][0].decode("utf-8")
        assert "/etc/config/zapret2" in conffiles_text.splitlines()

        for script_name in ("./postinst", "./prerm"):
            assert script_name in c_ctl, f"missing {script_name} in core control.tar.gz"
            script_bytes, script_mode = c_ctl[script_name]
            assert script_mode & 0o111, f"{script_name} is not executable: mode={oct(script_mode)}"
            assert b"IPKG_INSTROOT" in script_bytes
            assert b"\r" not in script_bytes

        assert "./usr/bin/nfqws2" in c_data
        assert c_data["./usr/bin/nfqws2"][1] == 0o755
        assert "./usr/bin/zapret2-ctl" in c_data
        assert c_data["./usr/bin/zapret2-ctl"][1] == 0o755
        assert "./usr/share/zapret2-wrt/targets.txt" in c_data


def test_build_feeds_ipk_and_apk_indexes(tmp_path: Path) -> None:
    """Generate opkg Packages/Packages.gz and APK v3 packages.adb indexes and verify digests & metadata."""
    ipk_feed = tmp_path / "ipk_feed"
    all_dir = ipk_feed / "all"
    mipsel_dir = ipk_feed / "mipsel_24kc"
    all_dir.mkdir(parents=True)

    proc_luci = _run_py(
        BUILD_IPK,
        "--package",
        "luci-app-zapret2-wrt",
        "--arch",
        "all",
        "--version",
        "1.0.0-r1",
        "--output-dir",
        str(all_dir),
    )
    assert proc_luci.returncode == 0, proc_luci.stderr
    expected_dirs = [all_dir]

    if CACHE_TARBALL.is_file() and CACHE_BUNDLE.is_dir():
        mipsel_dir.mkdir(parents=True)
        proc_core = _run_py(
            BUILD_IPK,
            "--package",
            "zapret2-wrt",
            "--arch",
            "mipsel_24kc",
            "--version",
            "1.0.0-r1",
            "--zapret2-tarball",
            str(CACHE_TARBALL),
            "--bundle",
            str(CACHE_BUNDLE),
            "--output-dir",
            str(mipsel_dir),
        )
        assert proc_core.returncode == 0, proc_core.stderr
        expected_dirs.append(mipsel_dir)

    proc_idx = _run_py(BUILD_FEEDS, "ipk-index", "--feed-dir", str(ipk_feed))
    assert proc_idx.returncode == 0, f"ipk-index failed:\nSTDOUT:\n{proc_idx.stdout}\nSTDERR:\n{proc_idx.stderr}"

    for arch_dir in expected_dirs:
        packages_path = arch_dir / "Packages"
        packages_gz_path = arch_dir / "Packages.gz"
        assert packages_path.is_file()
        assert packages_gz_path.is_file()

        packages_raw = packages_path.read_bytes()
        assert b"\r" not in packages_raw
        assert gzip.decompress(packages_gz_path.read_bytes()) == packages_raw

        stanzas = [s for s in packages_raw.decode("utf-8").strip().split("\n\n") if s.strip()]
        ipks = sorted(arch_dir.glob("*.ipk"))
        assert len(stanzas) == len(ipks)

        indexed_by_name = {}
        for stanza in stanzas:
            fields = _parse_control_fields(stanza)
            indexed_by_name[fields["Filename"]] = fields

        for ipk_path in ipks:
            assert ipk_path.name in indexed_by_name
            meta = indexed_by_name[ipk_path.name]
            assert meta["Size"] == str(ipk_path.stat().st_size)
            assert meta["SHA256sum"] == _sha256_file(ipk_path)

    if not _docker_image_present(DOCKER_APK_IMAGE):
        pytest.skip(f"Docker image {DOCKER_APK_IMAGE} not available for APK index test")

    apk_feed = tmp_path / "apk_feed"
    noarch_dir = apk_feed / "noarch"
    noarch_dir.mkdir(parents=True)

    proc_apk = _run_py(
        BUILD_APK,
        "--package",
        "luci-app-zapret2-wrt",
        "--arch",
        "noarch",
        "--version",
        "1.0.0-r1",
        "--output-dir",
        str(noarch_dir),
    )
    assert proc_apk.returncode == 0, f"build-apk failed:\nSTDOUT:\n{proc_apk.stdout}\nSTDERR:\n{proc_apk.stderr}"

    proc_apk_idx = _run_py(BUILD_FEEDS, "apk-index", "--feed-dir", str(apk_feed))
    assert proc_apk_idx.returncode == 0, (
        f"apk-index failed:\nSTDOUT:\n{proc_apk_idx.stdout}\nSTDERR:\n{proc_apk_idx.stderr}"
    )

    adb_path = noarch_dir / "packages.adb"
    assert adb_path.is_file() and adb_path.stat().st_size > 0

    dump_proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{noarch_dir.resolve().as_posix()}:/feed:ro",
            DOCKER_APK_IMAGE,
            "apk",
            "adbdump",
            "/feed/packages.adb",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert dump_proc.returncode == 0, f"apk adbdump failed:\nSTDOUT:\n{dump_proc.stdout}\nSTDERR:\n{dump_proc.stderr}"
    assert "luci-app-zapret2-wrt" in dump_proc.stdout


def test_presets_bundle_e2e_with_updater_sh(tmp_path: Path) -> None:
    """Build presets-bundle.tar.gz + SHA256SUMS and install it via real updater.sh in Docker."""
    if CACHE_BUNDLE.is_dir():
        bundle_src = CACHE_BUNDLE
    else:
        bundle_src = _make_synthetic_bundle(tmp_path / "synthetic_bundle")

    src_manifest = json.loads((bundle_src / "manifest.json").read_text(encoding="utf-8"))
    expected_version = src_manifest["version"]
    expected_preset_count = len(list((bundle_src / "presets").glob("*.preset")))
    assert expected_preset_count > 0

    release_dir = tmp_path / "release"
    proc = _run_py(
        BUILD_FEEDS,
        "presets-bundle",
        "--bundle-dir",
        str(bundle_src),
        "--output-dir",
        str(release_dir),
    )
    assert proc.returncode == 0, f"presets-bundle failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"

    tarball_path = release_dir / "presets-bundle.tar.gz"
    manifest_path = release_dir / "manifest.json"
    sums_path = release_dir / "SHA256SUMS"
    assert tarball_path.is_file() and tarball_path.stat().st_size > 0
    assert manifest_path.is_file()
    assert sums_path.is_file()

    assert b"\r" not in manifest_path.read_bytes()
    assert b"\r" not in sums_path.read_bytes()

    sums = _parse_sha256sums(sums_path.read_text(encoding="utf-8"))
    expected_tar_sha = _sha256_file(tarball_path)
    assert sums.get("presets-bundle.tar.gz") == expected_tar_sha
    assert sums.get("manifest.json") == _sha256_file(manifest_path)

    fixtures_dir = tmp_path / "fixtures"
    fixtures_dir.mkdir()
    _write_lf(fixtures_dir / "uci", _make_minimal_uci())
    _write_lf(
        fixtures_dir / "stub_fetch",
        (
            "#!/bin/sh\n"
            'url="$1"\n'
            'out="$2"\n'
            'name="${url##*/}"\n'
            'src="/ro/release/$name"\n'
            '[ -f "$src" ] || exit 1\n'
            'cp "$src" "$out"\n'
        ),
    )
    _write_lf(
        fixtures_dir / "nfqws2",
        (
            "#!/bin/sh\n"
            'if [ "${1:-}" = "--version" ]; then echo "nfqws2 v1.0.9"; exit 0; fi\n'
            "exit 0\n"
        ),
    )

    mounts = {
        LIB_DIR: ("/ro/lib", "ro"),
        CTL_PATH: ("/ro/ctl", "ro"),
        release_dir: ("/ro/release", "ro"),
        bundle_src: ("/ro/bundle", "ro"),
        fixtures_dir: ("/ro/fix", "ro"),
    }
    script = "\n".join(
        [
            "set -eu",
            'WORK="/tmp/z2_m6_upd"',
            'rm -rf "$WORK"',
            'mkdir -p "$WORK/bin" "$WORK/share/lib" "$WORK/share/presets" "$WORK/share/lists" "$WORK/share/fakes" "$WORK/share/lua" "$WORK/etc/lists" "$WORK/etc/fakes" "$WORK/etc/presets" "$WORK/run" "$WORK/mockbin"',
            'cp /ro/lib/*.sh "$WORK/share/lib/"',
            'cp /ro/ctl "$WORK/bin/zapret2-ctl"',
            'cp /ro/fix/uci "$WORK/etc/zapret2.uci"',
            '[ ! -d /ro/bundle/lua ] || cp /ro/bundle/lua/*.lua "$WORK/share/lua/"',
            'cp /ro/fix/stub_fetch "$WORK/mockbin/stub_fetch"',
            'cp /ro/fix/nfqws2 "$WORK/mockbin/nfqws2"',
            'chmod +x "$WORK/bin/zapret2-ctl" "$WORK/mockbin/stub_fetch" "$WORK/mockbin/nfqws2"',
            'printf "1.0.0-r1\\n" > "$WORK/share/VERSION"',
            'touch "$WORK/share/lists/list-general.txt" "$WORK/share/lists/list-google.txt" "$WORK/share/lists/list-exclude.txt" "$WORK/share/lists/ipset-all.txt" "$WORK/share/lists/ipset-exclude.txt"',
            'export Z2_SHARE_DIR="$WORK/share"',
            'export Z2_ETC_DIR="$WORK/etc"',
            'export Z2_RUN_DIR="$WORK/run"',
            'export Z2_UCI_FILE="$WORK/etc/zapret2.uci"',
            'export Z2_CTL="$WORK/bin/zapret2-ctl"',
            'export Z2_NFQWS2="$WORK/mockbin/nfqws2"',
            'export Z2_FETCH_CMD="$WORK/mockbin/stub_fetch"',
            'export PATH="$WORK/mockbin:$PATH"',
            '. "$Z2_SHARE_DIR/lib/common.sh"',
            '. "$Z2_SHARE_DIR/lib/updater.sh"',
            'echo "@@UPDATE_JSON@@"',
            '"$Z2_CTL" update presets --url https://mock.local --no-apply --json',
            'echo "@@INSTALLED_MANIFEST@@"',
            'cat "$Z2_ETC_DIR/presets/manifest.json"',
            'echo "@@INSTALLED_PRESET_COUNT@@"',
            'find "$Z2_ETC_DIR/presets/presets" -maxdepth 1 -type f -name "*.preset" | wc -l',
        ]
    )
    sh_proc = _run_sh_script(script, mounts=mounts)
    assert sh_proc.returncode == 0, f"updater e2e failed:\nSTDOUT:\n{sh_proc.stdout}\nSTDERR:\n{sh_proc.stderr}"

    sec = _extract_sections(sh_proc.stdout)
    res = json.loads(sec["UPDATE_JSON"])
    assert res["ok"] is True
    assert res["version"] == expected_version
    assert res["presets_count"] == expected_preset_count
    assert res["sha256"] == expected_tar_sha
    assert res["applied"] is False

    installed_manifest = json.loads(sec["INSTALLED_MANIFEST"])
    assert installed_manifest["version"] == expected_version
    assert int(sec["INSTALLED_PRESET_COUNT"].strip()) == expected_preset_count


def test_installer_workflows_and_docs(tmp_path: Path) -> None:
    """Validate install.sh syntax and dry-run modes, GitHub workflow YAMLs, and render-index-html."""
    assert INSTALL_SH.is_file()
    assert b"\r" not in INSTALL_SH.read_bytes()

    # BusyBox sh -n + dry-run tests with mocked apk and opkg
    script = "\n".join(
        [
            "set -eu",
            "sh -n /ro/install.sh",
            'MOCK_APK="/tmp/z2_m6_mock_apk"',
            'MOCK_OPKG="/tmp/z2_m6_mock_opkg"',
            'rm -rf "$MOCK_APK" "$MOCK_OPKG"',
            'mkdir -p "$MOCK_APK" "$MOCK_OPKG"',
            'cat > "$MOCK_APK/apk" <<\'EOF\'\n#!/bin/sh\nif [ "${1:-}" = "--print-arch" ]; then echo "mipsel_24kc"; exit 0; fi\nif [ "${1:-}" = "info" ]; then exit 1; fi\nexit 0\nEOF',
            'cat > "$MOCK_OPKG/opkg" <<\'EOF\'\n#!/bin/sh\nif [ "${1:-}" = "print-architecture" ]; then printf "arch all 1\\narch mipsel_24kc 10\\n"; exit 0; fi\nif [ "${1:-}" = "list-installed" ]; then exit 0; fi\nexit 0\nEOF',
            'chmod +x "$MOCK_APK/apk" "$MOCK_OPKG/opkg"',
            'echo "@@DRY_APK@@"',
            'PATH="$MOCK_APK:/usr/bin:/bin" sh /ro/install.sh --dry-run --repo example/zapret2-wrt --add-feed',
            'echo "@@DRY_APK_NO_FEED@@"',
            'PATH="$MOCK_APK:/usr/bin:/bin" sh /ro/install.sh --dry-run --repo example/zapret2-wrt',
            'echo "@@DRY_OPKG@@"',
            'PATH="$MOCK_OPKG:/usr/bin:/bin" sh /ro/install.sh --dry-run --repo example/zapret2-wrt --add-feed',
        ]
    )
    sh_proc = _run_sh_script(script, mounts={INSTALL_SH: ("/ro/install.sh", "ro")})
    assert sh_proc.returncode == 0, f"install.sh test failed:\nSTDOUT:\n{sh_proc.stdout}\nSTDERR:\n{sh_proc.stderr}"

    sec = _extract_sections(sh_proc.stdout)
    dry_apk = sec["DRY_APK"]
    assert "Package manager: apk" in dry_apk
    assert "Architecture:    mipsel_24kc" in dry_apk
    assert "example/zapret2-wrt" in dry_apk
    assert "/apk/mipsel_24kc/packages.adb" in dry_apk
    assert "/apk/noarch/packages.adb" in dry_apk
    assert "/etc/apk/keys/zapret2-wrt.rsa.pub" in dry_apk
    assert "apk add zapret2-wrt" in dry_apk
    assert "--allow-untrusted" not in dry_apk
    assert "/etc/apk/repositories.d/zapret2-wrt.list" in dry_apk

    dry_apk_no_feed = sec["DRY_APK_NO_FEED"]
    assert "Package manager: apk" in dry_apk_no_feed
    assert "--allow-untrusted" not in dry_apk_no_feed
    assert "SHA256SUMS" in dry_apk_no_feed
    assert "-> /etc/apk/keys/zapret2-wrt.rsa.pub" not in dry_apk_no_feed

    dry_opkg = sec["DRY_OPKG"]
    assert "Package manager: opkg" in dry_opkg
    assert "Architecture:    mipsel_24kc" in dry_opkg
    assert "example/zapret2-wrt" in dry_opkg
    assert "Packages.sig" in dry_opkg
    assert "opkg update" in dry_opkg
    assert "opkg install" in dry_opkg
    assert "/etc/opkg/customfeeds.conf" in dry_opkg

    # GitHub Actions workflows
    yaml_mod: Any = None
    try:
        import yaml  # type: ignore[import-untyped]

        yaml_mod = yaml
    except ImportError:
        yaml_mod = None

    expected_workflows = {
        "ci-test.yml": ("push", "pull_request", "test"),
        "upstream-sync.yml": ("schedule", "workflow_dispatch", "sync"),
        "presets-sync.yml": ("schedule", "workflow_dispatch", "sync-presets"),
    }
    for filename, (trig_a, trig_b, job_name) in expected_workflows.items():
        wf_path = WORKFLOWS_DIR / filename
        assert wf_path.is_file(), f"missing workflow: {wf_path}"
        raw = wf_path.read_bytes()
        assert b"\r" not in raw, f"CRLF/CR found in {wf_path}"
        if filename == "upstream-sync.yml":
            assert b"release_assets/zapret2-wrt*" not in raw, (
                "upstream-sync.yml must not delete zapret2-wrt.rsa.pub from release_assets/"
            )

        if yaml_mod is not None:
            data = yaml_mod.safe_load(raw.decode("utf-8"))
            assert isinstance(data, dict), f"{filename} did not parse as mapping"
            assert data.get("name"), f"{filename} missing name"
            # YAML 1.1 (PyYAML) parses bare 'on:' key as boolean True.
            triggers = data.get(True) if True in data else data.get("on")
            assert isinstance(triggers, dict), f"{filename} missing 'on' triggers mapping"
            assert trig_a in triggers, f"{filename} missing trigger {trig_a!r}"
            assert trig_b in triggers, f"{filename} missing trigger {trig_b!r}"
            jobs = data.get("jobs")
            assert isinstance(jobs, dict) and job_name in jobs, f"{filename} missing job {job_name!r}"

    # render-index-html
    html_out = tmp_path / "index.html"
    proc_html = _run_py(
        BUILD_FEEDS,
        "render-index-html",
        "--output",
        str(html_out),
        "--repo",
        "example/zapret2-wrt",
        "--version",
        "1.0.0-r1",
    )
    assert proc_html.returncode == 0, f"render-index-html failed:\nSTDOUT:\n{proc_html.stdout}\nSTDERR:\n{proc_html.stderr}"
    html_bytes = html_out.read_bytes()
    assert b"\r" not in html_bytes
    html_text = html_bytes.decode("utf-8")
    assert "<!DOCTYPE html>" in html_text
    for needle in ("scripts/install.sh", "apk/", "ipk/", "presets-latest", "example/zapret2-wrt", "1.0.0-r1"):
        assert needle in html_text, f"missing {needle!r} in rendered index.html"

    if yaml_mod is None:
        pytest.skip("PyYAML not installed; skipped workflow YAML parsing after existence/LF checks")


def test_docs_exist_and_lf() -> None:
    """Verify README.md, README.en.md, and docs/*.md exist, are non-empty, and use LF endings."""
    for doc_path in (REPO_ROOT / "README.md", REPO_ROOT / "README.en.md"):
        assert doc_path.is_file(), f"missing doc: {doc_path}"
        raw = doc_path.read_bytes()
        assert len(raw) > 0, f"empty doc: {doc_path}"
        assert b"\r" not in raw, f"CRLF/CR found in {doc_path}"

    docs_dir = REPO_ROOT / "docs"
    assert docs_dir.is_dir(), f"missing docs directory: {docs_dir}"
    md_files = sorted(docs_dir.glob("*.md"))
    assert len(md_files) > 0, "no markdown files found in docs/"
    for md_path in md_files:
        raw = md_path.read_bytes()
        assert len(raw) > 0, f"empty doc: {md_path}"
        assert b"\r" not in raw, f"CRLF/CR found in {md_path}"


def test_seo_mkdocs_banner_and_jsonld() -> None:
    """Verify social preview banner, MkDocs Material config, SEO files, frontmatter, and JSON-LD."""
    import re

    # Social preview banner (1280x640 PNG, < 500 KiB)
    banner = REPO_ROOT / "docs" / "assets" / "social-preview.png"
    assert banner.is_file(), f"missing banner: {banner}"
    assert banner.stat().st_size < 500 * 1024, f"banner too large: {banner.stat().st_size}"
    raw_png = banner.read_bytes()
    assert raw_png[:8] == b"\x89PNG\r\n\x1a\n", "social-preview.png is not a valid PNG"
    width, height = int.from_bytes(raw_png[16:20], "big"), int.from_bytes(raw_png[20:24], "big")
    assert (width, height) == (1280, 640), f"expected 1280x640 PNG, got {width}x{height}"

    # Required SEO/docs files (all LF)
    required_files = (
        REPO_ROOT / "mkdocs.yml",
        REPO_ROOT / "overrides" / "main.html",
        REPO_ROOT / "docs" / "stylesheets" / "extra.css",
        REPO_ROOT / "docs" / "robots.txt",
        REPO_ROOT / "docs" / "llms.txt",
        REPO_ROOT / "CHANGELOG.md",
        WORKFLOWS_DIR / "docs.yml",
    )
    for path in required_files:
        assert path.is_file(), f"missing SEO/MkDocs file: {path}"
        assert b"\r" not in path.read_bytes(), f"CRLF/CR found in {path}"

    # robots.txt & llms.txt
    robots = (REPO_ROOT / "docs" / "robots.txt").read_text("utf-8")
    assert "https://dadoro.github.io/zapret2-wrt/sitemap.xml" in robots
    llms = (REPO_ROOT / "docs" / "llms.txt").read_text("utf-8")
    assert "https://github.com/DaDoro/zapret2-wrt" in llms
    assert "https://dadoro.github.io/zapret2-wrt/" in llms

    # overrides/main.html: {{ super() }} inside site_meta + valid JSON-LD blocks
    override = (REPO_ROOT / "overrides" / "main.html").read_text("utf-8")
    m_site_meta = re.search(r"\{%\s*block\s+site_meta\s*%\}(.*?)\{%\s*endblock\s*%\}", override, re.S)
    assert m_site_meta is not None, "overrides/main.html missing site_meta block"
    assert "{{ super() }}" in m_site_meta.group(1), "site_meta MUST call {{ super() }}"
    assert "og:image" in m_site_meta.group(1)
    assert "twitter:card" in m_site_meta.group(1)

    jsonld_blocks = re.findall(
        r'<script\s+type="application/ld\+json">\s*(.*?)\s*</script>', override, re.S
    )
    assert len(jsonld_blocks) >= 2, f"expected >=2 JSON-LD blocks, found {len(jsonld_blocks)}"
    types_seen: set[str] = set()
    for blk in jsonld_blocks:
        parsed = json.loads(blk)
        types_seen.add(parsed.get("@type", ""))
        if parsed.get("@type") == "FAQPage":
            entities = parsed.get("mainEntity", [])
            assert len(entities) >= 5, f"expected >=5 FAQPage Q&As, got {len(entities)}"
    assert {"SoftwareSourceCode", "FAQPage"}.issubset(types_seen), f"JSON-LD types: {types_seen}"

    # All nav docs must have double-quoted title & description frontmatter
    import yaml  # type: ignore[import-untyped]

    mkdocs_cfg = yaml.safe_load((REPO_ROOT / "mkdocs.yml").read_text("utf-8"))
    assert mkdocs_cfg["site_url"] == "https://dadoro.github.io/zapret2-wrt/"
    nav = mkdocs_cfg["nav"]
    assert isinstance(nav, list)
    expected_pages = {
        "index.md", "install.md", "luci.md", "MIGRATION.md", "INTEGRATION.md",
        "cli.md", "FAQ.md", "releases/1.0.9-r3.md",
    }
    linked = [next(iter(entry.values())) for entry in nav]
    assert len(linked) == len(set(linked)), "duplicate navigation entry"
    assert expected_pages.issubset(linked), expected_pages.difference(linked)
    for entry in nav:
        rel_md = next(iter(entry.values()))
        md_text = (REPO_ROOT / "docs" / rel_md).read_text("utf-8")
        assert md_text.startswith("---\n"), f"{rel_md} missing YAML frontmatter"
        fm_raw = md_text.split("---\n", 2)[1]
        assert re.search(r'^title:\s*".+"$', fm_raw, re.M), f"{rel_md} title must be double-quoted"
        assert re.search(r'^description:\s*".+"$', fm_raw, re.M), f"{rel_md} description must be double-quoted"
        fm = yaml.safe_load(fm_raw)
        assert fm.get("title") and fm.get("description")

    # docs.yml workflow
    docs_wf = yaml.safe_load((WORKFLOWS_DIR / "docs.yml").read_text("utf-8"))
    assert "mkdocs build --strict" in (WORKFLOWS_DIR / "docs.yml").read_text("utf-8")
    assert isinstance(docs_wf.get("jobs"), dict) and "build" in docs_wf["jobs"]


def test_installer_release_channels_and_downgrade_guard() -> None:
    script = r"""
set -eu
sed '/^while \[ "\$#" -gt 0 \]; do/,$d' /ro/install.sh >/tmp/install-lib.sh
. /tmp/install-lib.sh
TMPDIR_Z2="$(mktemp -d)"
fetch_file() {
    case "$1" in
      */latest) echo '{"tag_name":"presets-latest"}' >"$2" ;;
      *) cat >"$2" <<'JSON'
[
  { "url": "a", "tag_name": "presets-latest" },
  { "url": "b", "tag_name": "v1.0.9-r8" },
  { "url": "c", "tag_name": "v1.0.9-r10" },
  { "url": "d", "tag_name": "draft-v9" }
]
JSON
      ;;
    esac
}
resolve_release_tag
[ "$TAG" = v1.0.9-r10 ]
mkdir -p /usr/share/zapret2-wrt
echo 1.0.9-r11 > /usr/share/zapret2-wrt/VERSION
if (resolve_release_tag); then exit 1; fi
"""
    result = _run_sh_script(script, mounts={INSTALL_SH: ("/ro/install.sh", "ro")})
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "downgrade" in result.stderr
