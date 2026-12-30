#!/usr/bin/env python3
"""Convert upstream Flowseal 2.0+ .bat strategies into zapret2-wrt presets and bundles."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from .render_preview import YOUTUBE_WS_MODES
except ImportError:
    from render_preview import YOUTUBE_WS_MODES

# Upstream Lua libraries provided by bol-van/zapret2 (or replaced by blobs-loader.lua).
_EXCLUDED_LUA_FILES = frozenset(
    {
        "blobs.lua",
        "zapret-lib.lua",
        "zapret-antidpi.lua",
        "zapret-auto.lua",
    }
)

_GAME_FILTER_VARS = frozenset({"%gamefiltertcp%", "%gamefilterudp%", "%gamefilter%"})

# Mapping from (flag_lower, list_filename_lower) -> (replacement_line, dedup_key)
_PAIRED_LIST_RULES: dict[tuple[str, str], tuple[str, str]] = {
    ("--hostlist", "list-general.txt"): (
        "--hostlist={{LIST_GENERAL}}",
        "hostlist:general",
    ),
    ("--hostlist", "list-general-user.txt"): (
        "--hostlist={{LIST_GENERAL}}",
        "hostlist:general",
    ),
    ("--hostlist", "list-google.txt"): (
        "--hostlist={{LIST_GOOGLE}}",
        "hostlist:google",
    ),
    ("--hostlist", "list-google-user.txt"): (
        "--hostlist={{LIST_GOOGLE}}",
        "hostlist:google",
    ),
    ("--hostlist-exclude", "list-exclude.txt"): (
        "--hostlist-exclude={{LIST_EXCLUDE}}",
        "hostlist-exclude:exclude",
    ),
    ("--hostlist-exclude", "list-exclude-user.txt"): (
        "--hostlist-exclude={{LIST_EXCLUDE}}",
        "hostlist-exclude:exclude",
    ),
    ("--ipset-exclude", "ipset-exclude.txt"): (
        "--ipset-exclude={{IPSET_EXCLUDE}}",
        "ipset-exclude:exclude",
    ),
    ("--ipset-exclude", "ipset-exclude-user.txt"): (
        "--ipset-exclude={{IPSET_EXCLUDE}}",
        "ipset-exclude:exclude",
    ),
    ("--ipset", "ipset-all.txt"): (
        "#ipset_loaded:--ipset={{IPSET_ALL}}",
        "ipset:all",
    ),
}

_WINWS_RE = re.compile(r'winws2\.exe"?', re.IGNORECASE)
_LISTS_VAR_RE = re.compile(r"%LISTS%", re.IGNORECASE)
_LUA_VAR_RE = re.compile(r"%LUA%", re.IGNORECASE)
_BIN_VAR_RE = re.compile(r"%BIN%", re.IGNORECASE)
_GF_TCP_RE = re.compile(r"%GameFilterTCP%", re.IGNORECASE)
_GF_UDP_RE = re.compile(r"%GameFilterUDP%", re.IGNORECASE)
_GF_ANY_RE = re.compile(r"%GameFilter%", re.IGNORECASE)


def _normalize_stem(filename: str) -> str:
    name = Path(filename).name
    if name.lower().endswith(".bat"):
        return name[:-4]
    return Path(name).stem


def _make_preset_id(stem: str) -> str:
    preset_id = re.sub(r"[^A-Za-z0-9]+", "_", stem).strip("_")
    if not preset_id:
        raise ValueError(f"Cannot derive valid preset ID from filename: {stem!r}")
    return preset_id


def _extract_invocation_text(bat_text: str) -> str:
    """Extract the full winws2.exe argument string handling ^ continuations and blank lines."""
    text = bat_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")

    start_idx: int | None = None
    for idx, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith("::") or stripped.lower().startswith("rem "):
            continue
        if _WINWS_RE.search(line):
            start_idx = idx
            break

    if start_idx is None:
        raise ValueError("No winws2.exe invocation found in .bat file")

    first_line = lines[start_idx]
    match = _WINWS_RE.search(first_line)
    assert match is not None
    after_exe = first_line[match.end() :]

    chunks: list[str] = []
    need_continuation = False

    for line_idx, raw_line in enumerate([after_exe, *lines[start_idx + 1 :]]):
        stripped_right = raw_line.rstrip()
        if not stripped_right.strip():
            if line_idx == 0:
                # First line might just invoke winws2.exe with ^ on the next? No, check trailing ^.
                need_continuation = True
                continue
            if need_continuation:
                # Real Flowseal .bat files place blank lines between ^ continuations.
                continue
            break

        if stripped_right.endswith("^"):
            chunks.append(stripped_right[:-1].strip())
            need_continuation = True
        else:
            chunks.append(stripped_right.strip())
            need_continuation = False
            break

    return " ".join(c for c in chunks if c)


def _tokenize_windows_args(cmdline: str) -> list[str]:
    """Tokenize a Windows cmd.exe argument string while preserving embedded quotes."""
    tokens: list[str] = []
    buf: list[str] = []
    in_quote = False

    for ch in cmdline:
        if ch == '"':
            in_quote = not in_quote
            buf.append(ch)
        elif ch.isspace() and not in_quote:
            if buf:
                tokens.append("".join(buf))
                buf.clear()
        else:
            buf.append(ch)

    if buf:
        tokens.append("".join(buf))
    return tokens


def _strip_quotes(value: str) -> str:
    return value.replace('"', "")


def _split_flag_value(token: str) -> tuple[str, str | None, bool]:
    """Return (flag, unquoted_value_or_None, value_had_quotes)."""
    if "=" in token and token.startswith("--"):
        flag, raw_val = token.split("=", 1)
        had_quotes = '"' in raw_val
        return flag, _strip_quotes(raw_val), had_quotes
    return token, None, False


def _format_flag_value(flag: str, value: str, *, force_quote: bool = False) -> str:
    if force_quote or any(ch.isspace() for ch in value):
        escaped = value.replace('"', '\\"')
        return f'{flag}="{escaped}"'
    return f"{flag}={value}"


def _extract_ports(value: str, target: list[str], seen: set[str]) -> None:
    for item in value.split(","):
        port = item.strip()
        if not port:
            continue
        if port.lower() in _GAME_FILTER_VARS:
            continue
        if port not in seen:
            seen.add(port)
            target.append(port)


def _rewrite_var_paths(value: str) -> str:
    """Rewrite %BIN%, %LISTS%, and %LUA% prefixes to zapret2-wrt placeholders."""

    def _replace_prefix(regex: re.Pattern[str], placeholder: str, text: str) -> str:
        result_parts: list[str] = []
        pos = 0
        for m in regex.finditer(text):
            result_parts.append(text[pos : m.start()])
            result_parts.append(placeholder + "/")
            pos = m.end()
            while pos < len(text) and text[pos] in ("\\", "/"):
                pos += 1
        result_parts.append(text[pos:])
        return "".join(result_parts).replace("\\", "/")

    if _BIN_VAR_RE.search(value):
        value = _replace_prefix(_BIN_VAR_RE, "{{FAKES_DIR}}", value)
    if _LISTS_VAR_RE.search(value):
        value = _replace_prefix(_LISTS_VAR_RE, "{{LISTS_DIR}}", value)
    if _LUA_VAR_RE.search(value):
        value = _replace_prefix(_LUA_VAR_RE, "{{LUA_DIR}}", value)
    return value


def _rewrite_token(token: str, seen_dedup: set[str]) -> str | None:
    """Rewrite a single Flowseal token into a preset line, or None to drop duplicates."""
    flag, value, _had_quotes = _split_flag_value(token)
    flag_lower = flag.lower()

    if value is None:
        return token

    # --lua-init handling
    if flag_lower == "--lua-init":
        if value.startswith("@"):
            ref = value[1:]
            m = _LUA_VAR_RE.match(ref)
            if m:
                rel = ref[m.end() :].lstrip("\\/").replace("\\", "/")
                if rel.lower() == "blobs.lua":
                    return "--lua-init=@{{LUA_DIR}}/blobs-loader.lua"
                return f"--lua-init=@{{{{LUA_DIR}}}}/{rel}"
            return f"--lua-init=@{ref.replace(chr(92), '/')}"
        # Inline Lua code: preserve double quotes so nfqws2 @args.conf parses as one arg.
        return _format_flag_value(flag, value, force_quote=True)

    # Paired system + user list files
    if flag_lower in ("--hostlist", "--hostlist-exclude", "--ipset", "--ipset-exclude"):
        m = _LISTS_VAR_RE.match(value)
        if m:
            rel = value[m.end() :].lstrip("\\/").replace("\\", "/")
            rule = _PAIRED_LIST_RULES.get((flag_lower, rel.lower()))
            if rule is not None:
                replacement, dedup_key = rule
                if dedup_key in seen_dedup:
                    return None
                seen_dedup.add(dedup_key)
                return replacement
            raise ValueError(f"unsupported list reference: {rel}")

    # GameFilter variables
    value = _GF_TCP_RE.sub("{{GAME_FILTER_TCP}}", value)
    value = _GF_UDP_RE.sub("{{GAME_FILTER_UDP}}", value)
    if _GF_ANY_RE.search(value):
        replacement_gf = (
            "{{GAME_FILTER_TCP}}"
            if flag_lower == "--filter-tcp"
            else "{{GAME_FILTER_UDP}}"
        )
        value = _GF_ANY_RE.sub(replacement_gf, value)

    # Other %BIN% / %LISTS% / %LUA% references
    value = _rewrite_var_paths(value)

    return _format_flag_value(flag, value)


def _rewrite_block(raw_tokens: list[str]) -> list[str]:
    seen_dedup: set[str] = set()
    lines: list[str] = []
    for tok in raw_tokens:
        rewritten = _rewrite_token(tok, seen_dedup)
        if rewritten is not None:
            lines.append(rewritten)
    return lines


def _classify_when(lines: list[str]) -> str | None:
    joined = "\n".join(lines)
    if "{{GAME_FILTER_TCP}}" in joined:
        return "game_tcp"
    if "{{GAME_FILTER_UDP}}" in joined:
        return "game_udp"
    if "#ipset_loaded:--ipset={{IPSET_ALL}}" in joined:
        return "ipset!=none"
    return None


def _compute_tags(all_text: str, stem: str) -> list[str]:
    lower = all_text.lower()
    tags: set[str] = set()
    if "tcp_ts=" in lower:
        tags.add("tcp_ts")
    if "quic_upgrade" in lower:
        tags.add("quic_upgrade")
    if "tcp_seq=" in lower or "tcp_ack=" in lower or "badseq" in lower:
        tags.add("badseq")
    if "badsum" in lower:
        tags.add("badsum")
    if "hostfakesplit" in lower:
        tags.add("hostfakesplit")
    if "multisplit" in lower:
        tags.add("multisplit")
    if "multidisorder" in lower:
        tags.add("multidisorder")
    if "fakedsplit" in lower:
        tags.add("fakedsplit")
    if "seqovl=" in lower:
        tags.add("seqovl")
    if "udplen" in lower:
        tags.add("udplen")
    if "ip_id=zero" in lower:
        tags.add("ip_id_zero")
    if "exp" in stem.lower():
        tags.add("experimental")
    return sorted(tags)


def _format_preset_text(
    *,
    preset_id: str,
    name: str,
    source: str,
    ports_tcp: list[str],
    ports_udp: list[str],
    tags: list[str],
    supports_youtube_ws: bool,
    global_args: list[str],
    templates: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
) -> str:
    parts: list[str] = [
        "# zapret2-wrt preset v1",
        f"# id: {preset_id}",
        f"# name: {name}",
        f"# source: {source}",
        f"# ports_tcp: {','.join(ports_tcp)}",
        f"# ports_udp: {','.join(ports_udp)}",
        f"# tags: {','.join(tags)}",
        f"# supports_youtube_ws: {'true' if supports_youtube_ws else 'false'}",
    ]

    if global_args:
        parts.append("")
        parts.append("[global]")
        parts.extend(global_args)

    for tmpl in templates:
        parts.append("")
        parts.append(f"[template:{tmpl['name']}]")
        parts.extend(tmpl["lines"])

    for prof in profiles:
        parts.append("")
        if prof["when"]:
            parts.append(f"[profile:{prof['name']} | when={prof['when']}]")
        else:
            parts.append(f"[profile:{prof['name']}]")
        parts.extend(prof["lines"])

    return "\n".join(parts) + "\n"


def convert_bat_text(bat_text: str, filename: str) -> dict[str, Any]:
    """Convert a Flowseal 2.0+ .bat strategy text into a structured dict and preset text."""
    source_name = Path(filename).name
    stem = _normalize_stem(source_name)
    preset_id = _make_preset_id(stem)

    cmdline = _extract_invocation_text(bat_text)
    raw_tokens = _tokenize_windows_args(cmdline)

    ports_tcp: list[str] = []
    ports_udp: list[str] = []
    seen_tcp: set[str] = set()
    seen_udp: set[str] = set()
    supports_youtube_ws = False

    filtered_tokens: list[str] = []
    for tok in raw_tokens:
        tok_lower = tok.lower()
        if tok_lower in ("%youtubewsoptions%", "%youtubewsprofile%"):
            supports_youtube_ws = True
            continue

        flag, value, _ = _split_flag_value(tok)
        flag_lower = flag.lower()
        if flag_lower.startswith("--wf-"):
            if value is not None:
                if flag_lower == "--wf-tcp-out":
                    _extract_ports(value, ports_tcp, seen_tcp)
                elif flag_lower == "--wf-udp-out":
                    _extract_ports(value, ports_udp, seen_udp)
            continue

        filtered_tokens.append(tok)

    # Split remaining tokens by --new
    chunks: list[list[str]] = []
    current: list[str] = []
    for tok in filtered_tokens:
        if tok.lower() == "--new":
            if current:
                chunks.append(current)
                current = []
        else:
            current.append(tok)
    if current:
        chunks.append(current)

    # In Flowseal .bat files, global flags are immediately followed by --template= or --name=
    # with NO --new separator between them.
    global_raw: list[str] = []
    block_chunks: list[list[str]] = []
    if chunks:
        first_chunk = chunks[0]
        split_idx: int | None = None
        for idx, tok in enumerate(first_chunk):
            flag, _, _ = _split_flag_value(tok)
            if flag.lower() in ("--template", "--name"):
                split_idx = idx
                break
        if split_idx is not None:
            global_raw = first_chunk[:split_idx]
            if first_chunk[split_idx:]:
                block_chunks.append(first_chunk[split_idx:])
            block_chunks.extend(chunks[1:])
        else:
            global_raw = first_chunk
            block_chunks.extend(chunks[1:])

    global_args = _rewrite_block(global_raw)
    templates: list[dict[str, Any]] = []
    profiles: list[dict[str, Any]] = []

    profile_fallback_idx = 0
    for block_raw in block_chunks:
        tmpl_name: str | None = None
        prof_name: str | None = None
        for tok in block_raw:
            flag, value, _ = _split_flag_value(tok)
            flag_lower = flag.lower()
            if flag_lower == "--template" and value is not None:
                tmpl_name = value
                break
            if flag_lower == "--name" and value is not None:
                prof_name = value

        lines = _rewrite_block(block_raw)
        if not lines:
            continue

        if tmpl_name is not None:
            templates.append({"name": tmpl_name, "lines": lines})
        else:
            if prof_name is None:
                profile_fallback_idx += 1
                prof_name = f"profile_{profile_fallback_idx}"
            when = _classify_when(lines)
            profiles.append({"name": prof_name, "when": when, "lines": lines})

    if not profiles:
        raise ValueError("no profiles produced from .bat input")

    all_text_parts = list(global_args)
    for tmpl in templates:
        all_text_parts.extend(tmpl["lines"])
    for prof in profiles:
        all_text_parts.extend(prof["lines"])
    tags = _compute_tags("\n".join(all_text_parts), stem)
    tcp_ts_required = "tcp_ts" in tags

    preset_text = _format_preset_text(
        preset_id=preset_id,
        name=stem,
        source=source_name,
        ports_tcp=ports_tcp,
        ports_udp=ports_udp,
        tags=tags,
        supports_youtube_ws=supports_youtube_ws,
        global_args=global_args,
        templates=templates,
        profiles=profiles,
    )

    check = re.sub(
        r"\{\{(?:LUA_DIR|FAKES_DIR|LIST_GENERAL|LIST_GOOGLE|LIST_EXCLUDE|IPSET_ALL|"
        r"IPSET_EXCLUDE|AUTOHOSTLIST|GAME_FILTER_TCP|GAME_FILTER_UDP)\}\}", "", preset_text
    )
    if re.search(r"\{\{\w+\}\}|%[a-zA-Z_]\w*%", check):
        raise ValueError("unsupported placeholder")

    return {
        "id": preset_id,
        "name": stem,
        "source": source_name,
        "ports_tcp": ports_tcp,
        "ports_udp": ports_udp,
        "tags": tags,
        "tcp_ts_required": tcp_ts_required,
        "supports_youtube_ws": supports_youtube_ws,
        "global_args": global_args,
        "templates": templates,
        "profiles": profiles,
        "preset_text": preset_text,
    }


def _copy_text_lf(src: Path, dst: Path) -> None:
    content = src.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    dst.write_text(content, encoding="utf-8", newline="\n")


def _get_git_short_commit(repo_dir: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def convert_bundle(
    input_dir: Path, output_dir: Path, version: str | None = None
) -> dict[str, Any]:
    """Convert an upstream Flowseal directory into a zapret2-wrt presets bundle."""
    in_path = Path(input_dir)
    out_path = Path(output_dir)

    bat_files = sorted(in_path.glob("general*.bat"), key=lambda p: p.name)
    if not bat_files:
        raise ValueError(f"No general*.bat files found in {in_path}")

    presets_dir = out_path / "presets"
    lists_dir = out_path / "lists"
    fakes_dir = out_path / "fakes"
    lua_dir = out_path / "lua"
    for d in (presets_dir, lists_dir, fakes_dir, lua_dir):
        d.mkdir(parents=True, exist_ok=True)

    seen_ids: dict[str, str] = {}
    preset_entries: list[dict[str, Any]] = []

    for bat_file in bat_files:
        bat_text = bat_file.read_text(encoding="utf-8-sig")
        converted = convert_bat_text(bat_text, bat_file.name)
        pid = converted["id"]
        if pid in seen_ids:
            raise ValueError(
                f"Preset ID collision for {pid!r}: {seen_ids[pid]!r} and {bat_file.name!r}"
            )
        seen_ids[pid] = bat_file.name

        rel_file = f"presets/{pid}.preset"
        preset_path = out_path / rel_file
        preset_bytes = converted["preset_text"].encode("utf-8")
        preset_path.write_bytes(preset_bytes)
        sha256 = hashlib.sha256(preset_bytes).hexdigest()

        preset_entries.append(
            {
                "id": pid,
                "name": converted["name"],
                "source": converted["source"],
                "file": rel_file,
                "sha256": sha256,
                "ports_tcp": converted["ports_tcp"],
                "ports_udp": converted["ports_udp"],
                "tags": converted["tags"],
                "tcp_ts_required": converted["tcp_ts_required"],
                "supports_youtube_ws": converted["supports_youtube_ws"],
            }
        )

    preset_entries.sort(key=lambda e: e["id"])

    # Copy lists/*.txt (excluding *.backup)
    src_lists = in_path / "lists"
    if src_lists.is_dir():
        for item in sorted(src_lists.glob("*.txt"), key=lambda p: p.name):
            if item.name.endswith(".backup"):
                continue
            _copy_text_lf(item, lists_dir / item.name)

    # Copy utils/targets.txt if present
    targets_file = in_path / "utils" / "targets.txt"
    if targets_file.is_file():
        _copy_text_lf(targets_file, lists_dir / "targets.txt")

    # Copy bin/*.bin -> fakes/
    fake_names: list[str] = []
    src_bin = in_path / "bin"
    if src_bin.is_dir():
        for item in sorted(src_bin.glob("*.bin"), key=lambda p: p.name):
            shutil.copy2(item, fakes_dir / item.name)
            fake_names.append(item.name)

    # Copy custom Lua scripts -> lua/
    lua_names: list[str] = []
    src_lua = in_path / "lua"
    if src_lua.is_dir():
        for item in sorted(src_lua.glob("*.lua"), key=lambda p: p.name):
            if item.name.lower() in _EXCLUDED_LUA_FILES:
                continue
            _copy_text_lf(item, lua_dir / item.name)
            lua_names.append(item.name)

    version_file = in_path / ".service" / "version.txt"
    upstream_version = (
        version_file.read_text(encoding="utf-8-sig").strip()
        if version_file.is_file()
        else ""
    )
    upstream_commit = _get_git_short_commit(in_path)
    now = datetime.now(timezone.utc)
    bundle_version = version or (
        f"{upstream_version}-{now.strftime('%Y%m%d')}"
        if upstream_version
        else now.strftime("%Y%m%d")
    )

    manifest: dict[str, Any] = {
        "schema": 1,
        "version": bundle_version,
        "upstream_version": upstream_version,
        "upstream_commit": upstream_commit,
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "youtube_ws_modes": YOUTUBE_WS_MODES,
        "fakes": sorted(fake_names),
        "lua_files": sorted(lua_names),
        # A preset update never installs executable Lua. This pins the exact
        # revision of the Flowseal scripts required from the core package.
        "required_lua_sha256": {
            name: hashlib.sha256((lua_dir / name).read_bytes()).hexdigest()
            for name in sorted(lua_names)
        },
        "presets": preset_entries,
    }

    manifest_path = out_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert Flowseal 2.0+ .bat files into a zapret2-wrt presets bundle."
    )
    parser.add_argument(
        "--input", required=True, type=Path, help="Path to Flowseal repository directory"
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="Output directory for generated bundle"
    )
    parser.add_argument(
        "--version", default=None, help="Optional explicit bundle version string"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)
    manifest = convert_bundle(args.input, args.output, version=args.version)
    sys.stdout.write(
        f"Converted {len(manifest['presets'])} presets, "
        f"{len(manifest['fakes'])} fakes, "
        f"{len(manifest['lua_files'])} lua files "
        f"(version {manifest['version']}).\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
