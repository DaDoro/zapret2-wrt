#!/usr/bin/env python3
"""Build a zapret2-wrt or luci-app-zapret2-wrt IPK package for OpenWrt 23.05/24.10.

Pure-Python 3.10+ stdlib only (no Docker required).
"""

from __future__ import annotations

import argparse
import fnmatch
import gzip
import importlib.util
import io
import os
import sys
import tarfile
import tempfile
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parent.parent
_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))


def _load_build_apk_module() -> ModuleType:
    """Load tools/build-apk.py to reuse shared staging constants and helpers."""
    mod_path = _TOOLS_DIR / "build-apk.py"
    spec = importlib.util.spec_from_file_location("zapret2_build_apk", mod_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module spec from {mod_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["zapret2_build_apk"] = module
    spec.loader.exec_module(module)
    return module


_apk = _load_build_apk_module()

PKG_FILES_DIR: Path = _apk.PKG_FILES_DIR
LUCI_APP_DIR: Path = _apk.LUCI_APP_DIR
EXECUTABLE_RELPATHS: tuple[str, ...] = _apk.EXECUTABLE_RELPATHS
LUCI_EXEC_GLOBS: tuple[str, ...] = _apk.LUCI_EXEC_GLOBS
MIPSEL_BUDGET_BYTES: int = _apk.MIPSEL_BUDGET_BYTES
LUCI_BUDGET_BYTES: int = _apk.LUCI_BUDGET_BYTES
SAFE_TOKEN_RE = _apk.SAFE_TOKEN_RE

resolve_bin_subdir = _apk.resolve_bin_subdir
copy_package_files = _apk.copy_package_files
extract_upstream_artifacts = _apk.extract_upstream_artifacts
copy_bundle_artifacts = _apk.copy_bundle_artifacts
compile_luci_translations = _apk.compile_luci_translations
normalize_staged_text_files = _apk.normalize_staged_text_files
write_lf_file = _apk.write_lf_file
sha256_file = _apk.sha256_file
summarize_staging = _apk.summarize_staging

CORE_POSTINST = (
    "#!/bin/sh\n"
    '[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
    "[ -x /etc/uci-defaults/90-zapret2-wrt ] && sh /etc/uci-defaults/90-zapret2-wrt\n"
    "exit 0\n"
)

CORE_PRERM = (
    "#!/bin/sh\n"
    '[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
    "if [ -x /etc/init.d/zapret2-wrt ]; then\n"
    "    /etc/init.d/zapret2-wrt stop >/dev/null 2>&1 || true\n"
    "    /etc/init.d/zapret2-wrt disable >/dev/null 2>&1 || true\n"
    "fi\n"
    "if command -v nft >/dev/null 2>&1; then\n"
    "    nft delete table inet zapret2_wrt >/dev/null 2>&1 || true\n"
    "fi\n"
    "exit 0\n"
)

CORE_CONFFILES = "/etc/config/zapret2\n"

LUCI_POSTINST = (
    "#!/bin/sh\n"
    '[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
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

LUCI_POSTRM = (
    "#!/bin/sh\n"
    '[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
    "rm -f /tmp/luci-indexcache* >/dev/null 2>&1 || true\n"
    "rm -rf /tmp/luci-modulecache/* >/dev/null 2>&1 || true\n"
    "[ -x /etc/init.d/rpcd ] && /etc/init.d/rpcd restart >/dev/null 2>&1 || true\n"
    "exit 0\n"
)


def _normalize_lf(text: str) -> bytes:
    """Encode text as UTF-8 with strictly LF line endings."""
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def _new_tarinfo(name: str, *, mode: int, is_dir: bool = False, size: int = 0) -> tarfile.TarInfo:
    """Create a deterministic root-owned TarInfo entry with mtime=0."""
    ti = tarfile.TarInfo(name=name)
    ti.type = tarfile.DIRTYPE if is_dir else tarfile.REGTYPE
    ti.mode = mode
    ti.uid = 0
    ti.gid = 0
    ti.uname = "root"
    ti.gname = "root"
    ti.mtime = 0
    ti.size = 0 if is_dir else size
    return ti


def _gzip_bytes(raw: bytes) -> bytes:
    """Compress raw bytes deterministically with gzip mtime=0 and empty filename."""
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        gz.write(raw)
    return buf.getvalue()


def _is_executable(
    rel_posix: str,
    exec_relpaths: tuple[str, ...],
    exec_globs: tuple[str, ...],
) -> bool:
    """Return True if a staged file should receive mode 0755."""
    if rel_posix in exec_relpaths:
        return True
    return any(fnmatch.fnmatchcase(rel_posix, pattern) for pattern in exec_globs)


def build_control_text(
    *,
    package: str,
    version: str,
    arch: str,
    installed_size_kib: int,
    conflicts: bool,
) -> str:
    """Render opkg control metadata with LF endings and trailing newline."""
    if package == "zapret2-wrt":
        lines = [
            "Package: zapret2-wrt",
            f"Version: {version}",
            "Depends: kmod-nft-queue",
        ]
        if conflicts:
            lines.append("Conflicts: zapret, zapret2")
        lines.extend(
            [
                "Section: net",
                f"Architecture: {arch}",
                "Maintainer: zapret2-wrt contributors",
                "License: MIT",
                "URL: https://github.com/bol-van/zapret2",
                f"Installed-Size: {installed_size_kib}",
                "Description: OpenWrt zapret2 (nfqws2 + Lua) engine with Flowseal 2.0+ presets",
            ]
        )
    else:
        lines = [
            "Package: luci-app-zapret2-wrt",
            f"Version: {version}",
            "Depends: zapret2-wrt, luci-base, rpcd",
            "Section: luci",
            f"Architecture: {arch}",
            "Maintainer: zapret2-wrt contributors",
            "License: MIT",
            "URL: https://github.com/bol-van/zapret2",
            f"Installed-Size: {installed_size_kib}",
            "Description: LuCI web interface for zapret2-wrt (Flowseal presets, lists, diagnostics)",
        ]
    return "\n".join(lines) + "\n"


def build_control_tar_gz(entries: dict[str, tuple[bytes, int]]) -> bytes:
    """Build deterministic control.tar.gz from {rel_name: (content_bytes, mode)}."""
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
        for name in sorted(entries.keys()):
            data, mode = entries[name]
            ti = _new_tarinfo(name, mode=mode, is_dir=False, size=len(data))
            tf.addfile(ti, io.BytesIO(data))
    return _gzip_bytes(tar_buf.getvalue())


def build_data_tar_gz(
    stage_dir: Path,
    *,
    exec_relpaths: tuple[str, ...],
    exec_globs: tuple[str, ...],
) -> bytes:
    """Build deterministic data.tar.gz with ./-prefixed sorted entries."""
    items: list[tuple[str, Path, bool]] = []
    for dirpath, dirnames, filenames in os.walk(stage_dir):
        dirnames.sort()
        cur_dir = Path(dirpath)
        if cur_dir != stage_dir:
            rel_posix = cur_dir.relative_to(stage_dir).as_posix()
            items.append((f"./{rel_posix}", cur_dir, True))
        for name in sorted(filenames):
            file_path = cur_dir / name
            if file_path.is_symlink():
                raise ValueError(f"Unexpected symlink in staging directory: {file_path}")
            rel_posix = file_path.relative_to(stage_dir).as_posix()
            items.append((f"./{rel_posix}", file_path, False))

    items.sort(key=lambda item: item[0])

    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
        for arcname, fs_path, is_dir in items:
            if is_dir:
                ti = _new_tarinfo(arcname, mode=0o755, is_dir=True)
                tf.addfile(ti)
            else:
                rel_posix = arcname[2:]  # strip leading './'
                mode = (
                    0o755
                    if _is_executable(rel_posix, exec_relpaths, exec_globs)
                    else 0o644
                )
                data = fs_path.read_bytes()
                ti = _new_tarinfo(arcname, mode=mode, is_dir=False, size=len(data))
                tf.addfile(ti, io.BytesIO(data))
    return _gzip_bytes(tar_buf.getvalue())


def write_ipk(output_path: Path, control_tgz: bytes, data_tgz: bytes) -> None:
    """Write deterministic OpenWrt .ipk (gzipped GNU tar of debian-binary, control, data)."""
    debian_binary = b"2.0\n"
    members = (
        ("./debian-binary", debian_binary),
        ("./control.tar.gz", control_tgz),
        ("./data.tar.gz", data_tgz),
    )

    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
        for name, payload in members:
            ti = _new_tarinfo(name, mode=0o644, is_dir=False, size=len(payload))
            tf.addfile(ti, io.BytesIO(payload))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as raw_fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0) as gz:
            gz.write(tar_buf.getvalue())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build zapret2-wrt or luci-app-zapret2-wrt IPK package (pure Python)."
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
        help="Target OpenWrt architecture (default: mipsel_24kc for zapret2-wrt, all for luci-app-zapret2-wrt).",
    )
    parser.add_argument(
        "--version",
        default="1.0.0-r1",
        help="IPK package version (default: 1.0.0-r1).",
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
        help="Output directory for generated .ipk file (default: dist).",
    )
    parser.add_argument(
        "--conflicts",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Add 'Conflicts: zapret, zapret2' for zapret2-wrt (default: enabled).",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Validate and inspect staging tree without writing the .ipk archive.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    package = args.package
    arch = args.arch
    if arch is None:
        arch = "all" if package == "luci-app-zapret2-wrt" else "mipsel_24kc"

    if not SAFE_TOKEN_RE.match(arch):
        print(f"ERROR: Invalid --arch value: {arch!r}", file=sys.stderr)
        return 2
    if not SAFE_TOKEN_RE.match(args.version):
        print(f"ERROR: Invalid --version value: {args.version!r}", file=sys.stderr)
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
        exec_relpaths = EXECUTABLE_RELPATHS
        exec_globs: tuple[str, ...] = ()
    else:
        exec_relpaths = ()
        exec_globs = LUCI_EXEC_GLOBS

    out_filename = f"{package}_{args.version}_{arch}.ipk"
    output_dir = args.output_dir.resolve()
    ipk_path = output_dir / out_filename

    with tempfile.TemporaryDirectory(prefix="zapret2_ipk_build_") as tmp_str:
        stage_dir = Path(tmp_str).resolve() / "stage"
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

            summary = summarize_staging(stage_dir, ("usr/libexec/rpcd/zapret2",))
            print(
                f"Staged luci-app-zapret2-wrt {args.version} ({arch}): "
                f"{summary['file_count']} files, {summary['total_bytes']} bytes "
                f"(root files: {root_count}, htdocs files: {htdocs_count}, "
                f"lmo catalogs: {lmo_count}, LF-normalized: {normalized_count})"
            )

        if summary["missing_exec"]:
            print(
                "WARNING: Expected executables missing from staging: "
                + ", ".join(summary["missing_exec"]),
                file=sys.stderr,
            )

        if args.check_only:
            print("Check-only mode complete (.ipk archive not written).")
            return 0

        installed_size_kib = (
            (summary["total_bytes"] + 1023) // 1024 if summary["total_bytes"] > 0 else 0
        )
        control_text = build_control_text(
            package=package,
            version=args.version,
            arch=arch,
            installed_size_kib=installed_size_kib,
            conflicts=args.conflicts,
        )

        if package == "zapret2-wrt":
            control_entries = {
                "./control": (_normalize_lf(control_text), 0o644),
                "./conffiles": (_normalize_lf(CORE_CONFFILES), 0o644),
                "./postinst": (_normalize_lf(CORE_POSTINST), 0o755),
                "./prerm": (_normalize_lf(CORE_PRERM), 0o755),
            }
        else:
            control_entries = {
                "./control": (_normalize_lf(control_text), 0o644),
                "./postinst": (_normalize_lf(LUCI_POSTINST), 0o755),
                "./postrm": (_normalize_lf(LUCI_POSTRM), 0o755),
            }

        control_tgz = build_control_tar_gz(control_entries)
        data_tgz = build_data_tar_gz(
            stage_dir,
            exec_relpaths=exec_relpaths,
            exec_globs=exec_globs,
        )
        write_ipk(ipk_path, control_tgz, data_tgz)

    if not ipk_path.is_file() or ipk_path.stat().st_size == 0:
        print(f"ERROR: Expected IPK not produced: {ipk_path}", file=sys.stderr)
        return 1

    size_bytes = ipk_path.stat().st_size
    size_kb = size_bytes / 1024.0
    digest = sha256_file(ipk_path)

    print(f"Built IPK: {ipk_path}")
    print(f"Size: {size_bytes} bytes ({size_kb:.1f} KiB)")
    print(f"SHA-256: {digest}")
    if package == "zapret2-wrt" and arch == "mipsel_24kc":
        budget_kb = MIPSEL_BUDGET_BYTES / 1024.0
        if size_bytes > MIPSEL_BUDGET_BYTES:
            print(
                f"WARNING: mipsel_24kc IPK exceeds flash budget! "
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
                f"WARNING: luci-app-zapret2-wrt IPK exceeds flash budget! "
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
