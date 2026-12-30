#!/usr/bin/env python3
"""Build a zapret2-wrt APK v3 package for OpenWrt 25.12+ via Docker apk mkpkg.

Python 3.10+ stdlib only.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PKG_FILES_DIR = REPO_ROOT / "packages" / "zapret2-wrt" / "files"
LUCI_APP_DIR = REPO_ROOT / "luci-app-zapret2-wrt"

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
from po2lmo import compile_po_to_lmo

UPSTREAM_LUA_FILES: tuple[str, ...] = (
    "zapret-lib.lua",
    "zapret-antidpi.lua",
    "zapret-auto.lua",
)

EXECUTABLE_RELPATHS: tuple[str, ...] = (
    "usr/bin/nfqws2",
    "usr/bin/zapret2-ctl",
    "etc/init.d/zapret2-wrt",
    "etc/hotplug.d/iface/90-zapret2-wrt",
    "etc/uci-defaults/90-zapret2-wrt",
)

LUCI_EXEC_GLOBS: tuple[str, ...] = (
    "usr/libexec/rpcd/*",
    "etc/init.d/*",
    "usr/bin/*",
)

TEXT_SUFFIXES: frozenset[str] = frozenset(
    {".sh", ".lua", ".preset", ".txt", ".json", ".js", ".css", ".html"}
)

TEXT_EXACT_RELPATHS: frozenset[str] = frozenset(
    {
        "usr/bin/zapret2-ctl",
        "usr/share/zapret2-wrt/VERSION",
    }
)

TEXT_PREFIXES: tuple[str, ...] = (
    "etc/init.d/",
    "etc/hotplug.d/",
    "etc/uci-defaults/",
    "etc/config/",
    "usr/libexec/rpcd/",
)

EXACT_ARCH_MAP: dict[str, str] = {
    "mipsel_24kc": "linux-mipsel",
    "mips_24kc": "linux-mips",
    "x86_64": "linux-x86_64",
    "aarch64_cortex-a53": "linux-arm64",
    "aarch64_cortex-a72": "linux-arm64",
    "aarch64_cortex-a76": "linux-arm64",
    "aarch64_generic": "linux-arm64",
    "arm_cortex-a7": "linux-arm",
    "arm_cortex-a9": "linux-arm",
    "arm_cortex-a15_neon-vfpv4": "linux-arm",
    "arm_arm1176jzf-s_vfp": "linux-arm",
    "riscv64_generic": "linux-riscv64",
}

MIPSEL_BUDGET_BYTES = 700 * 1024  # 700 KiB flash budget target
LUCI_BUDGET_BYTES = 70 * 1024  # 70 KiB flash budget target
SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9._+-]+$")


def resolve_bin_subdir(arch: str) -> str:
    """Map an OpenWrt architecture name to bol-van/zapret2 binaries/<subdir>."""
    if arch in EXACT_ARCH_MAP:
        return EXACT_ARCH_MAP[arch]
    if arch.startswith("aarch64_"):
        return "linux-arm64"
    if arch.startswith("arm_"):
        return "linux-arm"
    if arch.startswith("riscv64"):
        return "linux-riscv64"
    supported = ", ".join(sorted(EXACT_ARCH_MAP.keys()))
    raise ValueError(
        f"Unsupported OpenWrt architecture {arch!r}. "
        f"Supported: {supported} (and prefixes aarch64_*, arm_*, riscv64*)."
    )


def normalize_lf_bytes(data: bytes) -> bytes:
    """Convert CRLF and lone CR line endings to LF."""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def is_text_relpath(rel_posix: str) -> bool:
    """Return True if a staged relative POSIX path should be LF-normalized."""
    if rel_posix in TEXT_EXACT_RELPATHS:
        return True
    if any(rel_posix.startswith(prefix) for prefix in TEXT_PREFIXES):
        return True
    return Path(rel_posix).suffix.lower() in TEXT_SUFFIXES


def write_lf_file(path: Path, text: str) -> None:
    """Write UTF-8 text strictly with LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace("\r\n", "\n").replace("\r", "\n"))


def copy_package_files(src_root: Path, dst_root: Path) -> int:
    """Copy packages/zapret2-wrt/files/ into staging, preserving dirs, skipping .gitkeep."""
    if not src_root.is_dir():
        raise FileNotFoundError(f"Package files directory not found: {src_root}")

    copied = 0
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames.sort()
        rel_dir = Path(dirpath).relative_to(src_root)
        target_dir = dst_root / rel_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        for name in sorted(filenames):
            if name == ".gitkeep":
                continue
            src = Path(dirpath) / name
            dst = target_dir / name
            shutil.copy2(src, dst)
            copied += 1
    return copied


def _find_tar_member(
    tf: tarfile.TarFile, suffix: str, *, description: str
) -> tarfile.TarInfo:
    """Find a unique regular file member ending with '/<suffix>' or equal to '<suffix>'."""
    normalized_suffix = suffix.lstrip("/")
    matches: list[tarfile.TarInfo] = []
    for member in tf.getmembers():
        if not member.isfile():
            continue
        mname = member.name.lstrip("./").replace("\\", "/")
        if mname == normalized_suffix or mname.endswith(f"/{normalized_suffix}"):
            matches.append(member)
    if not matches:
        raise FileNotFoundError(
            f"{description} ({suffix}) not found inside zapret2 tarball"
        )
    if len(matches) > 1:
        names = ", ".join(m.name for m in matches)
        raise ValueError(
            f"Ambiguous matches for {description} ({suffix}) in tarball: {names}"
        )
    return matches[0]


def extract_upstream_artifacts(
    tarball_path: Path, dst_root: Path, bin_subdir: str
) -> dict[str, int]:
    """Extract nfqws2 binary and upstream Lua libraries from zapret2 tarball."""
    if not tarball_path.is_file():
        raise FileNotFoundError(f"zapret2 tarball not found: {tarball_path}")

    sizes: dict[str, int] = {}
    with tarfile.open(tarball_path, mode="r:*") as tf:
        nfqws2_member = _find_tar_member(
            tf, f"binaries/{bin_subdir}/nfqws2", description=f"nfqws2 ({bin_subdir})"
        )
        raw_nfqws2 = tf.extractfile(nfqws2_member)
        if raw_nfqws2 is None:
            raise RuntimeError(f"Could not read {nfqws2_member.name} from tarball")
        bin_data = raw_nfqws2.read()
        if not bin_data:
            raise RuntimeError(f"Extracted nfqws2 ({nfqws2_member.name}) is empty")

        dst_bin = dst_root / "usr" / "bin" / "nfqws2"
        dst_bin.parent.mkdir(parents=True, exist_ok=True)
        dst_bin.write_bytes(bin_data)
        sizes["usr/bin/nfqws2"] = len(bin_data)

        dst_lua_dir = dst_root / "usr" / "share" / "zapret2-wrt" / "lua"
        dst_lua_dir.mkdir(parents=True, exist_ok=True)
        for lua_name in UPSTREAM_LUA_FILES:
            gz_member = _find_tar_member(
                tf, f"lua/{lua_name}.gz", description=f"upstream Lua {lua_name}.gz"
            )
            raw_gz = tf.extractfile(gz_member)
            if raw_gz is None:
                raise RuntimeError(f"Could not read {gz_member.name} from tarball")
            lua_bytes = gzip.decompress(raw_gz.read())
            if not lua_bytes:
                raise RuntimeError(
                    f"Decompressed upstream Lua {lua_name} ({gz_member.name}) is empty"
                )
            lua_bytes = normalize_lf_bytes(lua_bytes)
            dst_lua = dst_lua_dir / lua_name
            dst_lua.write_bytes(lua_bytes)
            sizes[f"usr/share/zapret2-wrt/lua/{lua_name}"] = len(lua_bytes)

    return sizes


def copy_bundle_artifacts(bundle_dir: Path, dst_root: Path) -> dict[str, int]:
    """Copy converted Flowseal presets bundle into staging directory."""
    if not bundle_dir.is_dir():
        raise FileNotFoundError(f"Bundle directory not found: {bundle_dir}")

    share_root = dst_root / "usr" / "share" / "zapret2-wrt"
    presets_dst = share_root / "presets"
    fakes_dst = share_root / "fakes"
    lists_dst = share_root / "lists"
    lua_dst = share_root / "lua"
    for d in (presets_dst, fakes_dst, lists_dst, lua_dst):
        d.mkdir(parents=True, exist_ok=True)

    counts = {"presets": 0, "fakes": 0, "lists": 0, "lua": 0}

    manifest_src = bundle_dir / "manifest.json"
    if not manifest_src.is_file():
        raise FileNotFoundError(f"Bundle manifest.json not found: {manifest_src}")
    shutil.copy2(manifest_src, presets_dst / "manifest.json")

    presets_src = bundle_dir / "presets"
    if not presets_src.is_dir():
        raise FileNotFoundError(f"Bundle presets/ directory not found: {presets_src}")
    for src in sorted(presets_src.glob("*.preset")):
        shutil.copy2(src, presets_dst / src.name)
        counts["presets"] += 1
    if counts["presets"] == 0:
        raise ValueError(f"No .preset files found in {presets_src}")

    fakes_src = bundle_dir / "fakes"
    if fakes_src.is_dir():
        for src in sorted(fakes_src.glob("*.bin")):
            shutil.copy2(src, fakes_dst / src.name)
            counts["fakes"] += 1

    lists_src = bundle_dir / "lists"
    if lists_src.is_dir():
        for src in sorted(lists_src.glob("*.txt")):
            shutil.copy2(src, lists_dst / src.name)
            counts["lists"] += 1

    protected_lua = set(UPSTREAM_LUA_FILES)
    lua_src = bundle_dir / "lua"
    if lua_src.is_dir():
        for src in sorted(lua_src.glob("*.lua")):
            if src.name in protected_lua:
                print(
                    f"NOTE: Skipping bundle lua/{src.name} to preserve upstream file",
                    file=sys.stderr,
                )
                continue
            shutil.copy2(src, lua_dst / src.name)
            counts["lua"] += 1

    return counts


def normalize_staged_text_files(dst_root: Path) -> int:
    """Normalize line endings to LF for all staged text files."""
    normalized = 0
    for path in sorted(dst_root.rglob("*")):
        if not path.is_file():
            continue
        rel_posix = path.relative_to(dst_root).as_posix()
        if not is_text_relpath(rel_posix):
            continue
        raw = path.read_bytes()
        fixed = normalize_lf_bytes(raw)
        # Preserve line breaks (including JS automatic semicolon insertion).
        # Leave template literals and multiline strings untouched.
        if rel_posix.startswith("www/luci-static/") and path.suffix in {".js", ".css"}:
            if b"\x60" not in fixed and b"\\\n" not in fixed:
                fixed = b"".join(
                    line.strip() + b"\n" for line in fixed.splitlines()
                    if line.strip() and not line.lstrip().startswith(b"//")
                )
        if fixed != raw:
            path.write_bytes(fixed)
            normalized += 1
    return normalized


# Shared with opkg. Upgrades leave the enable symlinks untouched and restart
# only a running service. Image assembly must not start a host service.
CORE_SETUP = """#!/bin/sh
[ -n "${IPKG_INSTROOT:-}" ] && exit 0
sh /etc/uci-defaults/90-zapret2-wrt || exit 1
svc=/etc/init.d/zapret2-wrt
if [ "${PKG_UPGRADE:-0}" = 1 ]; then
    if pidof nfqws2 >/dev/null 2>&1; then
        "$svc" restart || exit 1
    fi
else
    "$svc" enable || exit 1
    [ ! -S /var/run/ubus/ubus.sock ] || "$svc" start || exit 1
fi
exit 0
"""

CORE_REMOVE = """#!/bin/sh
[ -n "${IPKG_INSTROOT:-}" ] && exit 0
[ "${PKG_UPGRADE:-0}" = 1 ] && exit 0
[ "${1:-}" = upgrade ] && exit 0
. /usr/share/zapret2-wrt/lib/common.sh
z2_lock_acquire || exit 1
trap z2_lock_release EXIT
/etc/init.d/zapret2-wrt stop >/dev/null 2>&1 || true
/etc/init.d/zapret2-wrt disable || exit 1
nft delete table inet zapret2_wrt >/dev/null 2>&1 || true
cron=/etc/crontabs/root
if [ -f "$cron" ] && grep -Eq '# zapret2-wrt-(watchdog|autoupdate)$' "$cron"; then
    sed -i -e '/# zapret2-wrt-watchdog$/d' -e '/# zapret2-wrt-autoupdate$/d' "$cron" || exit 1
    /etc/init.d/cron reload >/dev/null 2>&1 || true
fi
exit 0
"""


def write_lifecycle_scripts(scripts_dir: Path) -> tuple[Path, Path, Path]:
    """Generate package scripts and use the same upgrade flag as opkg."""
    scripts_dir.mkdir(parents=True, exist_ok=True)
    post_install = scripts_dir / "post-install"
    post_upgrade = scripts_dir / "post-upgrade"
    pre_deinstall = scripts_dir / "pre-deinstall"
    write_lf_file(post_install, CORE_SETUP)
    write_lf_file(post_upgrade, CORE_SETUP.replace("#!/bin/sh", "#!/bin/sh\nPKG_UPGRADE=1"))
    write_lf_file(pre_deinstall, CORE_REMOVE)
    return post_install, post_upgrade, pre_deinstall


def compile_luci_translations(po_root: Path, dst_root: Path) -> int:
    """Compile po/<lang>/*.po catalogs into usr/lib/lua/luci/i18n/<name>.<lang>.lmo."""
    if not po_root.is_dir():
        return 0
    i18n_dst = dst_root / "usr" / "lib" / "lua" / "luci" / "i18n"
    compiled = 0
    for lang_dir in sorted(po_root.iterdir()):
        if not lang_dir.is_dir() or lang_dir.name == "templates":
            continue
        lang = lang_dir.name
        for po_file in sorted(lang_dir.glob("*.po")):
            out_path = i18n_dst / f"{po_file.stem}.{lang}.lmo"
            compile_po_to_lmo(po_file, out_path)
            compiled += 1
    return compiled


def write_luci_lifecycle_scripts(scripts_dir: Path) -> tuple[Path, Path, Path]:
    """Generate APK post-install, post-upgrade, and post-deinstall scripts for luci-app-zapret2-wrt."""
    scripts_dir.mkdir(parents=True, exist_ok=True)
    post_install = scripts_dir / "post-install"
    post_upgrade = scripts_dir / "post-upgrade"
    post_deinstall = scripts_dir / "post-deinstall"

    setup_script = (
        "#!/bin/sh\n"
        "if command -v uci >/dev/null 2>&1; then\n"
        '    if [ -z "$(uci -q get luci.languages.ru)" ]; then\n'
        "        uci set luci.languages.ru='Русский (Russian)' >/dev/null 2>&1 && uci commit luci >/dev/null 2>&1 || true\n"
        "    fi\n"
        "fi\n"
        "rm -f /tmp/luci-indexcache* >/dev/null 2>&1 || true\n"
        "rm -rf /tmp/luci-modulecache/* >/dev/null 2>&1 || true\n"
        "[ -x /etc/init.d/rpcd ] && /etc/init.d/rpcd restart >/dev/null 2>&1 || true\n"
        "exit 0\n"
    )
    write_lf_file(post_install, setup_script)
    write_lf_file(post_upgrade, setup_script)
    write_lf_file(
        post_deinstall,
        "#!/bin/sh\n"
        "rm -f /tmp/luci-indexcache* >/dev/null 2>&1 || true\n"
        "rm -rf /tmp/luci-modulecache/* >/dev/null 2>&1 || true\n"
        "[ -x /etc/init.d/rpcd ] && /etc/init.d/rpcd restart >/dev/null 2>&1 || true\n"
        "exit 0\n",
    )
    return post_install, post_upgrade, post_deinstall


def build_docker_script(
    *,
    package: str = "zapret2-wrt",
    version: str,
    arch: str,
    description: str = "OpenWrt zapret2 (nfqws2 + Lua) engine with Flowseal 2.0+ presets",
    depends: str,
    out_filename: str,
    exec_relpaths: tuple[str, ...] = EXECUTABLE_RELPATHS,
    exec_globs: tuple[str, ...] = (),
    script_names: tuple[str, ...] = ("post-install", "post-upgrade", "pre-deinstall"),
    sign_key: str | None = None,
) -> str:
    """Build POSIX sh script executed inside Alpine Docker to invoke apk mkpkg."""
    lines = [
        "#!/bin/sh",
        "set -eu",
        "",
        'APK_VER="$(apk --version 2>&1 || true)"',
        'echo "Container apk: $APK_VER"',
        'case "$APK_VER" in',
        '    apk-tools\\ 3.*|*" 3."*) ;;',
        "    *)",
        '        echo "ERROR: apk-tools v3 is required (got: $APK_VER)" >&2',
        "        exit 1",
        "        ;;",
        "esac",
        "",
        'apk mkpkg --help 2>&1 | grep -q "Usage: apk mkpkg" || {',
        '    echo "ERROR: apk mkpkg command not available in container" >&2',
        "    exit 1",
        "}",
        "",
        "rm -rf /tmp/pkgroot /tmp/scripts",
        "mkdir -p /tmp/pkgroot /tmp/scripts",
        "cp -a /stage/. /tmp/pkgroot/",
    ]

    for sname in script_names:
        lines.append(f"cp /scripts/{sname} /tmp/scripts/{sname}")
    if script_names:
        script_paths = " ".join(f"/tmp/scripts/{sname}" for sname in script_names)
        lines.append(f"chmod 0755 {script_paths}")

    lines.extend(
        [
            "",
            "chown -R root:root /tmp/pkgroot",
            "find /tmp/pkgroot -type d -exec chmod 0755 {} +",
            "find /tmp/pkgroot -type f -exec chmod 0644 {} +",
            "",
        ]
    )

    if exec_relpaths:
        exec_list = " ".join(shlex.quote(p) for p in exec_relpaths)
        lines.extend(
            [
                f"for rel in {exec_list}; do",
                '    if [ -f "/tmp/pkgroot/$rel" ]; then',
                '        chmod 0755 "/tmp/pkgroot/$rel"',
                "    fi",
                "done",
                "",
            ]
        )

    if exec_globs:
        glob_list = " ".join(shlex.quote(g) for g in exec_globs)
        lines.extend(
            [
                f"for pattern in {glob_list}; do",
                "    for p in /tmp/pkgroot/$pattern; do",
                '        if [ -f "$p" ]; then',
                '            chmod 0755 "$p"',
                "        fi",
                "    done",
                "done",
                "",
            ]
        )

    lines.extend(
        [
            f"OUT_FILE={shlex.quote('/out/' + out_filename)}",
            'rm -f "$OUT_FILE"',
            "",
            "apk mkpkg --compression deflate:9 \\",
            f"    --info {shlex.quote('name:' + package)} \\",
            f"    --info {shlex.quote('version:' + version)} \\",
            f"    --info {shlex.quote('arch:' + arch)} \\",
            f"    --info {shlex.quote('description:' + description)} \\",
            '    --info "url:https://github.com/bol-van/zapret2" \\',
            '    --info "license:MIT" \\',
            f"    --info {shlex.quote('depends:' + depends)} \\",
        ]
    )
    for sname in script_names:
        lines.append(f"    --script {shlex.quote(sname + ':/tmp/scripts/' + sname)} \\")
    if sign_key:
        lines.append(f"    --sign-key {shlex.quote(sign_key)} \\")
    lines.extend(
        [
            "    --files /tmp/pkgroot \\",
            '    --output "$OUT_FILE"',
            "",
            'test -s "$OUT_FILE" || {',
            '    echo "ERROR: generated APK is missing or empty: $OUT_FILE" >&2',
            "    exit 1",
            "}",
            "",
            'echo "=== APK ADB metadata summary ==="',
            'apk adbdump "$OUT_FILE" | sed -n "1,25p"',
            "",
        ]
    )
    return "\n".join(lines)


def summarize_staging(
    stage_dir: Path, expected_exec: tuple[str, ...] = EXECUTABLE_RELPATHS
) -> dict[str, Any]:
    """Compute summary stats for staged package root."""
    file_count = 0
    total_bytes = 0
    for p in stage_dir.rglob("*"):
        if p.is_file():
            file_count += 1
            total_bytes += p.stat().st_size
    missing_exec = [
        rel for rel in expected_exec if not (stage_dir / rel).is_file()
    ]
    return {
        "file_count": file_count,
        "total_bytes": total_bytes,
        "missing_exec": missing_exec,
    }


def sha256_file(path: Path) -> str:
    """Calculate SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build zapret2-wrt or luci-app-zapret2-wrt APK v3 package using Docker alpine apk mkpkg."
    )
    parser.add_argument(
        "--package",
        choices=["zapret2-wrt", "luci-app-zapret2-wrt"],
        default="zapret2-wrt",
        help="Package to build (default: zapret2-wrt).",
    )
    parser.add_argument(
        "--arch",
        default=None,
        help="Target OpenWrt architecture (default: mipsel_24kc for zapret2-wrt, noarch for luci-app-zapret2-wrt).",
    )
    parser.add_argument(
        "--version",
        default="0.1.0-r1",
        help="APK package version (default: 0.1.0-r1).",
    )
    parser.add_argument(
        "--zapret2-tarball",
        default=None,
        type=Path,
        help="Path to zapret2-*-openwrt-embedded.tar.gz (required for zapret2-wrt).",
    )
    parser.add_argument(
        "--bundle",
        default=None,
        type=Path,
        help="Path to converted Flowseal presets bundle directory (required for zapret2-wrt).",
    )
    parser.add_argument(
        "--output-dir",
        default=Path("dist"),
        type=Path,
        help="Output directory for generated .apk file (default: dist).",
    )
    parser.add_argument(
        "--conflicts",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Add '!zapret !zapret2' conflict dependencies for zapret2-wrt (default: enabled).",
    )
    parser.add_argument(
        "--docker-image",
        default="alpine:edge",
        help="Docker image providing apk-tools v3 mkpkg (default: alpine:edge).",
    )
    parser.add_argument(
        "--sign-key",
        default=None,
        type=Path,
        help="Optional private key PEM file to sign the generated APK package.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Validate and inspect staging tree without invoking Docker.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    package = args.package
    arch = args.arch
    if arch is None:
        arch = "noarch" if package == "luci-app-zapret2-wrt" else "mipsel_24kc"

    if not SAFE_TOKEN_RE.match(arch):
        print(f"ERROR: Invalid --arch value: {arch!r}", file=sys.stderr)
        return 2
    if not SAFE_TOKEN_RE.match(args.version):
        print(f"ERROR: Invalid --version value: {args.version!r}", file=sys.stderr)
        return 2

    sign_key_path: Path | None = None
    if args.sign_key is not None:
        sign_key_path = args.sign_key.resolve()
        if not sign_key_path.is_file():
            print(f"ERROR: --sign-key file not found: {sign_key_path}", file=sys.stderr)
            return 2

    bin_subdir: str | None = None
    if package == "zapret2-wrt":
        if args.zapret2_tarball is None or args.bundle is None:
            parser.error(
                "--zapret2-tarball and --bundle are required when --package zapret2-wrt"
            )
        try:
            bin_subdir = resolve_bin_subdir(arch)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        depends_items = ["kmod-nft-queue"]
        if args.conflicts:
            depends_items.extend(["!zapret", "!zapret2"])
        depends = " ".join(depends_items)
        description = (
            "OpenWrt zapret2 (nfqws2 + Lua) engine with Flowseal 2.0+ presets"
        )
        exec_relpaths = EXECUTABLE_RELPATHS
        exec_globs: tuple[str, ...] = ()
        script_names = ("post-install", "post-upgrade", "pre-deinstall")
    else:
        depends = "zapret2-wrt luci-base rpcd"
        description = (
            "LuCI web interface for zapret2-wrt (Flowseal presets, lists, diagnostics)"
        )
        exec_relpaths = ()
        exec_globs = LUCI_EXEC_GLOBS
        script_names = ("post-install", "post-upgrade", "post-deinstall")

    out_filename = f"{package}-{args.version}.apk"
    output_dir = args.output_dir.resolve()

    with tempfile.TemporaryDirectory(prefix="zapret2_apk_build_") as tmp_str:
        tmp_dir = Path(tmp_str).resolve()
        stage_dir = tmp_dir / "stage"
        scripts_dir = tmp_dir / "_scripts"
        stage_dir.mkdir(parents=True, exist_ok=True)

        if package == "zapret2-wrt":
            assert args.zapret2_tarball is not None and args.bundle is not None and bin_subdir is not None
            tarball_path = args.zapret2_tarball.resolve()
            bundle_dir = args.bundle.resolve()

            pkg_file_count = copy_package_files(PKG_FILES_DIR, stage_dir)
            upstream_sizes = extract_upstream_artifacts(
                tarball_path, stage_dir, bin_subdir
            )
            bundle_counts = copy_bundle_artifacts(bundle_dir, stage_dir)
            write_lf_file(
                stage_dir / "usr" / "share" / "zapret2-wrt" / "VERSION",
                f"{args.version}\n",
            )
            normalized_count = normalize_staged_text_files(stage_dir)
            write_lifecycle_scripts(scripts_dir)

            summary = summarize_staging(stage_dir, exec_relpaths)
            print(
                f"Staged zapret2-wrt {args.version} ({arch} -> {bin_subdir}): "
                f"{summary['file_count']} files, {summary['total_bytes']} bytes "
                f"(repo files: {pkg_file_count}, presets: {bundle_counts['presets']}, "
                f"fakes: {bundle_counts['fakes']}, lists: {bundle_counts['lists']}, "
                f"bundle lua: {bundle_counts['lua']}, LF-normalized: {normalized_count})"
            )
            print(
                "Upstream artifacts: "
                + ", ".join(f"{k}={v}B" for k, v in upstream_sizes.items())
            )
        else:
            root_src = LUCI_APP_DIR / "root"
            htdocs_src = LUCI_APP_DIR / "htdocs"
            po_src = LUCI_APP_DIR / "po"
            root_count = copy_package_files(root_src, stage_dir) if root_src.is_dir() else 0
            htdocs_count = (
                copy_package_files(htdocs_src, stage_dir / "www")
                if htdocs_src.is_dir()
                else 0
            )
            lmo_count = compile_luci_translations(po_src, stage_dir)
            normalized_count = normalize_staged_text_files(stage_dir)
            write_luci_lifecycle_scripts(scripts_dir)

            summary = summarize_staging(stage_dir, ("usr/libexec/rpcd/zapret2",))
            print(
                f"Staged luci-app-zapret2-wrt {args.version} ({arch}): "
                f"{summary['file_count']} files, {summary['total_bytes']} bytes "
                f"(root files: {root_count}, htdocs files: {htdocs_count}, "
                f"lmo catalogs: {lmo_count}, LF-normalized: {normalized_count})"
            )

        print(f"APK depends: {depends}")
        if summary["missing_exec"]:
            print(
                "WARNING: Expected executables missing from staging: "
                + ", ".join(summary["missing_exec"]),
                file=sys.stderr,
            )

        if args.check_only:
            print("Check-only mode complete (Docker not invoked).")
            return 0

        docker_bin = shutil.which("docker")
        if not docker_bin:
            print("ERROR: Docker executable not found in PATH.", file=sys.stderr)
            return 2

        output_dir.mkdir(parents=True, exist_ok=True)
        docker_script = scripts_dir / "_build_in_docker.sh"
        write_lf_file(
            docker_script,
            build_docker_script(
                package=package,
                version=args.version,
                arch=arch,
                description=description,
                depends=depends,
                out_filename=out_filename,
                exec_relpaths=exec_relpaths,
                exec_globs=exec_globs,
                script_names=script_names,
                sign_key="/sign/key.pem" if sign_key_path is not None else None,
            ),
        )

        cmd = [
            docker_bin,
            "run",
            "--rm",
            "-v",
            f"{stage_dir.as_posix()}:/stage:ro",
            "-v",
            f"{scripts_dir.as_posix()}:/scripts:ro",
            "-v",
            f"{output_dir.as_posix()}:/out",
        ]
        if sign_key_path is not None:
            cmd.extend(["-v", f"{sign_key_path.as_posix()}:/sign/key.pem:ro"])
        cmd.extend(
            [
                args.docker_image,
                "sh",
                "/scripts/_build_in_docker.sh",
            ]
        )
        proc = subprocess.run(cmd, check=False)
        if proc.returncode != 0:
            print(
                f"ERROR: Docker apk mkpkg failed with exit code {proc.returncode}.",
                file=sys.stderr,
            )
            return proc.returncode

    apk_path = output_dir / out_filename
    if not apk_path.is_file() or apk_path.stat().st_size == 0:
        print(f"ERROR: Expected APK not produced: {apk_path}", file=sys.stderr)
        return 1

    size_bytes = apk_path.stat().st_size
    size_kb = size_bytes / 1024.0
    digest = sha256_file(apk_path)

    print(f"Built APK: {apk_path}")
    print(f"Size: {size_bytes} bytes ({size_kb:.1f} KiB)")
    print(f"SHA-256: {digest}")
    if package == "zapret2-wrt" and arch == "mipsel_24kc":
        budget_kb = MIPSEL_BUDGET_BYTES / 1024.0
        if size_bytes > MIPSEL_BUDGET_BYTES:
            print(
                f"WARNING: mipsel_24kc APK exceeds flash budget! "
                f"({size_kb:.1f} KiB > {budget_kb:.0f} KiB)",
                file=sys.stderr,
            )
        else:
            print(
                f"Flash budget OK: {size_kb:.1f} KiB / {budget_kb:.0f} KiB "
                f"({size_bytes * 100.0 / MIPSEL_BUDGET_BYTES:.1f}%)"
            )
    elif package == "luci-app-zapret2-wrt":
        budget_kb = LUCI_BUDGET_BYTES / 1024.0
        if size_bytes > LUCI_BUDGET_BYTES:
            print(
                f"WARNING: luci-app-zapret2-wrt APK exceeds flash budget! "
                f"({size_kb:.1f} KiB > {budget_kb:.0f} KiB)",
                file=sys.stderr,
            )
        else:
            print(
                f"Flash budget OK: {size_kb:.1f} KiB / {budget_kb:.0f} KiB "
                f"({size_bytes * 100.0 / LUCI_BUDGET_BYTES:.1f}%)"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
