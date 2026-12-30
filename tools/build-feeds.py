#!/usr/bin/env python3
"""Build APK/IPK feed indexes, presets release bundles, and GitHub Pages index.html.

Python 3.10+ stdlib only.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import html
import io
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

TEXT_BUNDLE_SUFFIXES: frozenset[str] = frozenset({".json", ".preset", ".txt", ".lua"})


def normalize_lf_bytes(data: bytes) -> bytes:
    """Convert CRLF and lone CR line endings to LF."""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def write_lf_file(path: Path, text: str) -> None:
    """Write UTF-8 text strictly with LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace("\r\n", "\n").replace("\r", "\n"))


def sha256_file(path: Path) -> str:
    """Calculate lowercase SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _find_package_dirs(feed_dir: Path, glob_pattern: str) -> list[Path]:
    """Return feed_dir and/or immediate subdirectories containing matching packages."""
    dirs: list[Path] = []
    if any(p.is_file() for p in feed_dir.glob(glob_pattern)):
        dirs.append(feed_dir)
    for child in sorted(feed_dir.iterdir()):
        if child.is_dir() and any(p.is_file() for p in child.glob(glob_pattern)):
            dirs.append(child)
    return dirs


def _extract_ipk_control(ipk_path: Path) -> str:
    """Extract and LF-normalize the control file from an .ipk archive."""
    with tarfile.open(ipk_path, mode="r:*") as outer_tf:
        control_tar_member = None
        for member in outer_tf.getmembers():
            norm = member.name.lstrip("./").replace("\\", "/")
            if norm == "control.tar.gz":
                control_tar_member = member
                break
        if control_tar_member is None:
            raise ValueError(f"control.tar.gz not found in {ipk_path}")
        raw_ctl_tgz = outer_tf.extractfile(control_tar_member)
        if raw_ctl_tgz is None:
            raise ValueError(f"Could not read control.tar.gz from {ipk_path}")
        ctl_tgz_bytes = raw_ctl_tgz.read()

    with tarfile.open(fileobj=io.BytesIO(ctl_tgz_bytes), mode="r:*") as ctl_tf:
        control_member = None
        for member in ctl_tf.getmembers():
            norm = member.name.lstrip("./").replace("\\", "/")
            if norm == "control":
                control_member = member
                break
        if control_member is None:
            raise ValueError(f"control file not found inside control.tar.gz of {ipk_path}")
        raw_control = ctl_tf.extractfile(control_member)
        if raw_control is None:
            raise ValueError(f"Could not read control file from {ipk_path}")
        control_bytes = normalize_lf_bytes(raw_control.read())

    return control_bytes.decode("utf-8")


def _write_gzip_file(output_path: Path, raw: bytes) -> None:
    """Write deterministic gzip file (mtime=0, empty filename)."""
    with output_path.open("wb") as raw_fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, compresslevel=9, mtime=0) as gz:
            gz.write(raw)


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


def cmd_ipk_index(args: argparse.Namespace) -> int:
    feed_dir = args.feed_dir.resolve()
    if not feed_dir.is_dir():
        print(f"ERROR: --feed-dir does not exist: {feed_dir}", file=sys.stderr)
        return 2

    usign_key: Path | None = None
    usign_bin: str | None = None
    if args.usign_key is not None:
        usign_key = args.usign_key.resolve()
        if not usign_key.is_file():
            print(f"ERROR: --usign-key file not found: {usign_key}", file=sys.stderr)
            return 2
        usign_bin = shutil.which("usign")
        if usign_bin is None:
            print(
                "ERROR: signing requested but usign was not found.",
                file=sys.stderr,
            )
            return 2

    pkg_dirs = _find_package_dirs(feed_dir, "*.ipk")
    if not pkg_dirs:
        print(f"ERROR: No .ipk files found in {feed_dir} or its subdirectories.", file=sys.stderr)
        return 1

    for pkg_dir in pkg_dirs:
        ipks = sorted(p for p in pkg_dir.glob("*.ipk") if p.is_file())
        stanzas: list[str] = []
        for ipk_path in ipks:
            raw_control = _extract_ipk_control(ipk_path).rstrip("\n")
            kept_lines = [
                line
                for line in raw_control.split("\n")
                if not line.startswith(("Filename:", "Size:", "SHA256sum:"))
            ]
            kept_lines.append(f"Filename: {ipk_path.name}")
            kept_lines.append(f"Size: {ipk_path.stat().st_size}")
            kept_lines.append(f"SHA256sum: {sha256_file(ipk_path)}")
            stanzas.append("\n".join(kept_lines))

        packages_text = "\n\n".join(stanzas) + "\n"
        packages_path = pkg_dir / "Packages"
        packages_gz_path = pkg_dir / "Packages.gz"
        write_lf_file(packages_path, packages_text)
        _write_gzip_file(packages_gz_path, packages_text.encode("utf-8"))

        msg = (
            f"Indexed {len(ipks)} IPK(s) in {pkg_dir}: "
            f"Packages ({packages_path.stat().st_size} B), "
            f"Packages.gz ({packages_gz_path.stat().st_size} B)"
        )
        if usign_key is not None and usign_bin is not None:
            sig_path = pkg_dir / "Packages.sig"
            proc = subprocess.run(
                [usign_bin, "-S", "-m", "Packages", "-s", str(usign_key), "-x", "Packages.sig"],
                cwd=pkg_dir,
                check=False,
            )
            if proc.returncode != 0:
                print(f"ERROR: usign failed in {pkg_dir} with exit code {proc.returncode}.", file=sys.stderr)
                return proc.returncode
            msg += f", Packages.sig ({sig_path.stat().st_size} B)"
        print(msg)

    return 0


def cmd_apk_index(args: argparse.Namespace) -> int:
    feed_dir = args.feed_dir.resolve()
    if not feed_dir.is_dir():
        print(f"ERROR: --feed-dir does not exist: {feed_dir}", file=sys.stderr)
        return 2

    sign_key: Path | None = None
    if args.sign_key is not None:
        sign_key = args.sign_key.resolve()
        if not sign_key.is_file():
            print(f"ERROR: --sign-key file not found: {sign_key}", file=sys.stderr)
            return 2

    pkg_dirs = _find_package_dirs(feed_dir, "*.apk")
    if not pkg_dirs:
        print(f"ERROR: No .apk files found in {feed_dir} or its subdirectories.", file=sys.stderr)
        return 1

    host_apk = shutil.which("apk") if args.use_host_apk else None
    docker_bin = None if host_apk else shutil.which("docker")
    if host_apk is None and docker_bin is None:
        print(
            "ERROR: Neither host 'apk' (--use-host-apk) nor 'docker' is available in PATH.",
            file=sys.stderr,
        )
        return 2

    for pkg_dir in pkg_dirs:
        apks = sorted(p.name for p in pkg_dir.glob("*.apk") if p.is_file())
        out_index = pkg_dir / "packages.adb"
        if out_index.exists():
            out_index.unlink()

        if host_apk is not None:
            cmd = [host_apk, "mkndx", "--allow-untrusted", "--output", "packages.adb"]
            if sign_key is not None:
                cmd.extend(["--sign-key", str(sign_key)])
            cmd.extend(apks)
            proc = subprocess.run(cmd, cwd=pkg_dir, check=False)
        else:
            assert docker_bin is not None
            cmd = [
                docker_bin,
                "run",
                "--rm",
                "-w",
                "/feed",
                "-v",
                f"{pkg_dir.as_posix()}:/feed",
            ]
            if sign_key is not None:
                cmd.extend(["-v", f"{sign_key.as_posix()}:/sign/key.pem:ro"])
            cmd.extend([args.docker_image, "apk", "mkndx", "--allow-untrusted", "--output", "packages.adb"])
            if sign_key is not None:
                cmd.extend(["--sign-key", "/sign/key.pem"])
            cmd.extend(apks)
            proc = subprocess.run(cmd, check=False)

        if proc.returncode != 0:
            print(f"ERROR: apk mkndx failed in {pkg_dir} with exit code {proc.returncode}.", file=sys.stderr)
            return proc.returncode
        if not out_index.is_file() or out_index.stat().st_size == 0:
            print(f"ERROR: packages.adb missing or empty in {pkg_dir}.", file=sys.stderr)
            return 1

        print(
            f"Indexed {len(apks)} APK(s) in {pkg_dir}: "
            f"packages.adb ({out_index.stat().st_size} B, SHA-256 {sha256_file(out_index)})"
        )

    return 0


def _validate_safe_rel_posix(rel_posix: str) -> None:
    """Reject absolute paths or parent traversals for strict tarball compatibility."""
    if not rel_posix or rel_posix.startswith("/") or "\\" in rel_posix:
        raise ValueError(f"Unsafe archive path: {rel_posix!r}")
    parts = rel_posix.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Unsafe archive path component in: {rel_posix!r}")


def cmd_presets_bundle(args: argparse.Namespace) -> int:
    bundle_dir = args.bundle_dir.resolve()
    output_dir = args.output_dir.resolve()

    if not bundle_dir.is_dir():
        print(f"ERROR: --bundle-dir does not exist: {bundle_dir}", file=sys.stderr)
        return 2

    manifest_src = bundle_dir / "manifest.json"
    if not manifest_src.is_file() or manifest_src.is_symlink():
        print(f"ERROR: Missing valid manifest.json in {bundle_dir}", file=sys.stderr)
        return 2

    presets_dir = bundle_dir / "presets"
    if not presets_dir.is_dir():
        print(f"ERROR: Missing presets/ directory in {bundle_dir}", file=sys.stderr)
        return 2

    preset_files = sorted(p for p in presets_dir.glob("*.preset") if not p.is_dir())
    if not preset_files:
        print(f"ERROR: No *.preset files found in {presets_dir}", file=sys.stderr)
        return 2

    # Strictly collect only allowlisted bundle members.
    file_entries: list[tuple[str, Path]] = [("manifest.json", manifest_src)]
    dir_entries: set[str] = set()

    spec_groups: tuple[tuple[str, str], ...] = (
        ("presets", "*.preset"),
        ("lists", "*.txt"),
        ("fakes", "*.bin"),
        ("lua", "*.lua"),
    )
    counts: dict[str, int] = {}
    for subdir_name, pattern in spec_groups:
        sub_dir = bundle_dir / subdir_name
        counts[subdir_name] = 0
        if not sub_dir.is_dir():
            continue
        if sub_dir.is_symlink():
            print(f"ERROR: Refusing symlink directory in bundle: {sub_dir}", file=sys.stderr)
            return 2
        matched = sorted(sub_dir.glob(pattern))
        for src in matched:
            if src.is_symlink():
                print(f"ERROR: Refusing symlink file in bundle: {src}", file=sys.stderr)
                return 2
            if not src.is_file():
                continue
            rel_posix = f"{subdir_name}/{src.name}"
            _validate_safe_rel_posix(rel_posix)
            file_entries.append((rel_posix, src))
            dir_entries.add(subdir_name)
            counts[subdir_name] += 1

    # Combine directories and files sorted deterministically.
    all_entries: list[tuple[str, Path | None]] = [(d, None) for d in sorted(dir_entries)]
    all_entries.extend(file_entries)
    all_entries.sort(key=lambda item: item[0])

    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
        for rel_posix, src_path in all_entries:
            _validate_safe_rel_posix(rel_posix)
            if src_path is None:
                ti = _new_tarinfo(rel_posix, mode=0o755, is_dir=True)
                tf.addfile(ti)
            else:
                raw = src_path.read_bytes()
                if src_path.suffix.lower() in TEXT_BUNDLE_SUFFIXES:
                    raw = normalize_lf_bytes(raw)
                ti = _new_tarinfo(rel_posix, mode=0o644, is_dir=False, size=len(raw))
                tf.addfile(ti, io.BytesIO(raw))

    output_dir.mkdir(parents=True, exist_ok=True)
    tarball_path = output_dir / "presets-bundle.tar.gz"
    manifest_out = output_dir / "manifest.json"
    sums_out = output_dir / "SHA256SUMS"

    _write_gzip_file(tarball_path, tar_buf.getvalue())
    manifest_bytes = normalize_lf_bytes(manifest_src.read_bytes())
    manifest_out.write_bytes(manifest_bytes)

    tarball_sha = sha256_file(tarball_path)
    manifest_sha = sha256_file(manifest_out)
    write_lf_file(
        sums_out,
        f"{tarball_sha}  presets-bundle.tar.gz\n"
        f"{manifest_sha}  manifest.json\n",
    )

    print(
        f"Built presets-bundle.tar.gz: {tarball_path} ({tarball_path.stat().st_size} B, "
        f"presets: {counts['presets']}, lists: {counts['lists']}, "
        f"fakes: {counts['fakes']}, lua: {counts['lua']})"
    )
    print(f"Copied manifest.json: {manifest_out}")
    print(f"Wrote SHA256SUMS: {sums_out}")
    return 0


def cmd_render_index_html(args: argparse.Namespace) -> int:
    repo = args.repo.strip().strip("/")
    version = args.version.strip()
    if not repo or "/" not in repo:
        print(f"ERROR: --repo must look like 'owner/repo' (got {args.repo!r})", file=sys.stderr)
        return 2
    if not version:
        print("ERROR: --version must not be empty.", file=sys.stderr)
        return 2

    repo_esc = html.escape(repo, quote=True)
    ver_esc = html.escape(version, quote=True)
    owner, name = repo.split("/", 1)
    pages_base = html.escape(f"https://{owner.lower()}.github.io/{name}", quote=True)
    gh_base = html.escape(f"https://github.com/{repo}", quote=True)
    raw_install = html.escape(f"https://raw.githubusercontent.com/{repo}/main/scripts/install.sh", quote=True)

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>zapret2-wrt Package Feeds ({ver_esc})</title>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f6f8fa;
      --card: #ffffff;
      --fg: #1f2328;
      --muted: #656d76;
      --border: #d0d7de;
      --accent: #0969da;
      --code-bg: #eff1f3;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #0d1117;
        --card: #161b22;
        --fg: #e6edf3;
        --muted: #8b949e;
        --border: #30363d;
        --accent: #58a6ff;
        --code-bg: #21262d;
      }}
    }}
    body {{
      margin: 0;
      padding: 2rem 1rem;
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--fg);
      line-height: 1.5;
    }}
    main {{
      max-width: 760px;
      margin: 0 auto;
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 1.25rem 1.5rem;
      margin-bottom: 1rem;
    }}
    h1 {{
      margin: 0 0 0.25rem;
      font-size: 1.6rem;
    }}
    h2 {{
      margin: 0 0 0.5rem;
      font-size: 1.15rem;
    }}
    .muted {{
      color: var(--muted);
      margin-top: 0;
    }}
    .badge {{
      display: inline-block;
      padding: 0.1rem 0.5rem;
      border-radius: 999px;
      border: 1px solid var(--border);
      font-size: 0.85rem;
      vertical-align: middle;
      margin-left: 0.4rem;
      color: var(--muted);
    }}
    a {{
      color: var(--accent);
      text-decoration: none;
    }}
    a:hover {{
      text-decoration: underline;
    }}
    pre {{
      margin: 0.5rem 0 0;
      padding: 0.85rem 1rem;
      background: var(--code-bg);
      border-radius: 6px;
      overflow-x: auto;
      font-size: 0.9rem;
    }}
    ul {{
      margin: 0.4rem 0 0;
      padding-left: 1.25rem;
    }}
  </style>
</head>
<body>
  <main>
    <div class="card">
      <h1>zapret2-wrt <span class="badge">{ver_esc}</span></h1>
      <p class="muted">OpenWrt zapret2 (nfqws2 + Lua) package feeds and Flowseal presets.</p>
    </div>

    <div class="card">
      <h2>One-command install</h2>
      <p class="muted">Run on OpenWrt 23.05, 24.10, or 25.12+. This adds a trusted third-party repository. To pin the signing key, verify its SHA-256 independently and append <code>--key-sha256 HASH</code>.</p>
      <pre><code>uclient-fetch -qO /tmp/install.sh {raw_install} &amp;&amp; sh /tmp/install.sh --add-feed</code></pre>
    </div>

    <div class="card">
      <h2>Package Feeds</h2>
      <ul>
        <li>APK v3 (OpenWrt 25.12+) &mdash; <a href="apk/zapret2-wrt.rsa.pub">public key</a>
          <pre><code>{pages_base}/apk/&lt;arch&gt;/packages.adb
{pages_base}/apk/noarch/packages.adb</code></pre></li>
        <li>IPK / opkg (OpenWrt 23.05 / 24.10) &mdash; <a href="ipk/zapret2-wrt.pub">public key</a>
          <pre><code>src/gz zapret2_wrt {pages_base}/ipk/&lt;arch&gt;
src/gz zapret2_wrt_luci {pages_base}/ipk/all</code></pre></li>
      </ul>
      <p class="muted">Replace &lt;arch&gt; with your OpenWrt package architecture. See the <a href="install/">installation guide</a> for key verification and upgrade instructions.</p>
    </div>

    <div class="card">
      <h2>Presets Bundle</h2>
      <ul>
        <li><a href="{gh_base}/releases/tag/presets-latest">presets-latest release</a> (<code>presets-bundle.tar.gz</code>, <code>manifest.json</code>, <code>SHA256SUMS</code>)</li>
      </ul>
    </div>

    <p class="muted">Repository: <a href="{gh_base}">{repo_esc}</a></p>
  </main>
</body>
</html>
"""
    output_path = args.output.resolve()
    write_lf_file(output_path, page)
    print(f"Wrote HTML index: {output_path} ({output_path.stat().st_size} B)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build OpenWrt IPK/APK feeds, presets bundles, and static Pages index."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ipk = sub.add_parser(
        "ipk-index",
        help="Generate opkg Packages, Packages.gz, and optional Packages.sig for .ipk feeds.",
    )
    p_ipk.add_argument("--feed-dir", type=Path, required=True, help="Feed directory containing .ipk files or arch subdirectories.")
    p_ipk.add_argument("--usign-key", type=Path, default=None, help="Optional usign secret key for Packages.sig.")
    p_ipk.set_defaults(func=cmd_ipk_index)

    p_apk = sub.add_parser(
        "apk-index",
        help="Generate APK v3 packages.adb index using apk mkndx.",
    )
    p_apk.add_argument("--feed-dir", type=Path, required=True, help="Feed directory containing .apk files or arch subdirectories.")
    p_apk.add_argument("--sign-key", type=Path, default=None, help="Optional private key PEM file for signing packages.adb.")
    p_apk.add_argument("--docker-image", default="alpine:edge", help="Docker image providing apk-tools v3 mkndx (default: alpine:edge).")
    p_apk.add_argument("--use-host-apk", action="store_true", help="Prefer host 'apk' binary instead of Docker when available.")
    p_apk.set_defaults(func=cmd_apk_index)

    p_bundle = sub.add_parser(
        "presets-bundle",
        help="Create deterministic presets-bundle.tar.gz, manifest.json, and SHA256SUMS.",
    )
    p_bundle.add_argument("--bundle-dir", type=Path, required=True, help="Source converted Flowseal bundle directory.")
    p_bundle.add_argument("--output-dir", type=Path, required=True, help="Output directory for release artifacts.")
    p_bundle.set_defaults(func=cmd_presets_bundle)

    p_html = sub.add_parser(
        "render-index-html",
        help="Render static GitHub Pages index.html listing feeds, presets-latest, and install.sh.",
    )
    p_html.add_argument("--output", type=Path, required=True, help="Output path for index.html.")
    p_html.add_argument("--repo", required=True, help="GitHub repository slug (owner/repo).")
    p_html.add_argument("--version", required=True, help="Release version string to display.")
    p_html.set_defaults(func=cmd_render_index_html)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
