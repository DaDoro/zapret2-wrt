#!/usr/bin/env python3
"""Render zapret2-wrt .preset files into nfqws2 @args.conf previews."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

YOUTUBE_WS_MODES: dict[str, dict[str, Any]] = {
    "disabled": {
        "global_args": [],
        "profile_name": None,
        "profile_args": [],
    },
    "ws-disorder": {
        "global_args": [
            "--ipcache-hostname=1",
            "--lua-init=@{{LUA_DIR}}/wssize-retry.lua",
        ],
        "profile_name": "GooglevideoWS",
        "profile_args": [
            "--name=GooglevideoWS",
            "--filter-tcp=443",
            "--hostlist-domains=googlevideo.com",
            "--payload=all",
            "--lua-desync=wssize_first_retry",
            "--lua-desync=wssize_fixer:wsize=1:scale=1",
            "--payload=tls_client_hello",
            "--lua-desync=multidisorder:pos=1,midsld-1:ip_id=zero",
        ],
    },
    "ws-disorder2": {
        "global_args": [
            "--ipcache-hostname=1",
            "--lua-init=@{{LUA_DIR}}/wssize-retry.lua",
        ],
        "profile_name": "GooglevideoWS",
        "profile_args": [
            "--name=GooglevideoWS",
            "--filter-tcp=443",
            "--hostlist-domains=googlevideo.com",
            "--payload=all",
            "--lua-desync=wssize_first_retry",
            "--lua-desync=wssize_fixer:wsize=1:scale=1",
            "--payload=tls_client_hello",
            "--lua-desync=multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero",
        ],
    },
    "ws-fake": {
        "global_args": [
            "--ipcache-hostname=1",
            "--lua-init=@{{LUA_DIR}}/wssize-retry.lua",
            "--blob=gz:0x00000000",
        ],
        "profile_name": "GooglevideoWS",
        "profile_args": [
            "--name=GooglevideoWS",
            "--filter-tcp=443",
            "--hostlist-domains=googlevideo.com",
            "--payload=all",
            "--lua-desync=wssize_first_retry",
            "--lua-desync=wssize_fixer:wsize=1:scale=1",
            "--payload=tls_client_hello",
            "--lua-desync=fake:blob=gz:tcp_seq=-10000:tcp_ack=-66000:ip_id=zero:repeats=5",
            "--lua-desync=multidisorder:pos=1,midsld:ip_id=zero",
        ],
    },
}

VALID_GAME_FILTERS = ("disabled", "tcp", "udp", "all")
VALID_IPSET_MODES = ("none", "loaded", "any")
VALID_YOUTUBE_WS_MODES = tuple(YOUTUBE_WS_MODES.keys())

IPSET_LOADED_PREFIX = "#ipset_loaded:"


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _dedup_ports(*sources: str | list[str]) -> str:
    result: list[str] = []
    seen: set[str] = set()
    for src in sources:
        items = _split_csv(src) if isinstance(src, str) else src
        for item in items:
            token = item.strip()
            if token and token not in seen:
                seen.add(token)
                result.append(token)
    return ",".join(result)


def _apply_replacements(line: str, replacements: dict[str, str]) -> str:
    out = line
    for placeholder, value in replacements.items():
        if placeholder in out:
            out = out.replace(placeholder, value)
    return out


def parse_preset_text(preset_text: str) -> dict[str, Any]:
    """Parse a zapret2-wrt .preset v1 text file into a structured dict."""
    text = preset_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")

    meta: dict[str, Any] = {
        "id": "",
        "name": "",
        "source": "",
        "ports_tcp": [],
        "ports_udp": [],
        "tags": [],
        "supports_youtube_ws": False,
    }
    global_lines: list[str] = []
    templates: list[dict[str, Any]] = []
    profiles: list[dict[str, Any]] = []

    current_kind: str | None = None
    current_entry: dict[str, Any] | None = None
    in_header = True

    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("[") and line.endswith("]"):
            in_header = False
            header = line[1:-1].strip()
            if header == "global":
                current_kind = "global"
                current_entry = None
            elif header.startswith("template:"):
                name = header[len("template:") :].strip()
                current_kind = "template"
                current_entry = {"name": name, "lines": []}
                templates.append(current_entry)
            elif header.startswith("profile:"):
                spec = header[len("profile:") :].strip()
                when: str | None = None
                if "|" in spec:
                    name_part, cond_part = spec.split("|", 1)
                    name = name_part.strip()
                    cond_str = cond_part.strip()
                    if cond_str.startswith("when="):
                        when = cond_str[len("when=") :].strip() or None
                    elif cond_str:
                        raise ValueError(f"Unsupported profile condition: {cond_str!r}")
                else:
                    name = spec
                current_kind = "profile"
                current_entry = {"name": name, "when": when, "lines": []}
                profiles.append(current_entry)
            else:
                raise ValueError(f"Unknown preset section: [{header}]")
            continue

        if in_header and line.startswith("#"):
            body = line[1:].strip()
            if ":" in body:
                key, val = body.split(":", 1)
                key = key.strip().lower()
                val = val.strip()
                if key in ("id", "name", "source"):
                    meta[key] = val
                elif key in ("ports_tcp", "ports_udp", "tags"):
                    meta[key] = _split_csv(val)
                elif key == "supports_youtube_ws":
                    meta["supports_youtube_ws"] = val.lower() == "true"
            continue

        if line.startswith("#") and not line.startswith(IPSET_LOADED_PREFIX):
            continue

        if current_kind == "global":
            global_lines.append(line)
        elif current_kind in ("template", "profile") and current_entry is not None:
            current_entry["lines"].append(line)
        else:
            raise ValueError(f"Unexpected line outside preset section: {line!r}")

    return {
        **meta,
        "global": global_lines,
        "templates": templates,
        "profiles": profiles,
    }


def _find_autohostlist_target(active_profiles: list[dict[str, Any]]) -> int | None:
    """Return index of the profile that should receive --hostlist-auto."""
    for idx, prof in enumerate(active_profiles):
        if prof["name"].lower() == "domain tls":
            return idx
    for idx, prof in enumerate(active_profiles):
        raw = prof["raw_lines"]
        has_list_general = any("{{LIST_GENERAL}}" in ln for ln in raw)
        has_filter_tcp = any(ln.startswith("--filter-tcp=") for ln in raw)
        if has_list_general and has_filter_tcp:
            return idx
    return None


def _inject_autohostlist(lines: list[str], autohostlist_file: str) -> list[str]:
    if any(ln.startswith("--hostlist-auto=") for ln in lines):
        return lines
    target_arg = f"--hostlist-auto={autohostlist_file}"
    insert_at: int | None = None
    for idx, ln in enumerate(lines):
        if ln.startswith("--hostlist="):
            insert_at = idx + 1
    result = list(lines)
    if insert_at is not None:
        result.insert(insert_at, target_arg)
    else:
        result.append(target_arg)
    return result


def render_preset(
    preset_text: str,
    *,
    game_filter: str = "disabled",
    game_ports_tcp: str = "1024-65535",
    game_ports_udp: str = "1024-65535",
    ipset_mode: str = "none",
    youtube_ws: str = "disabled",
    autohostlist: bool = False,
    extra_ports_tcp: str = "",
    extra_ports_udp: str = "",
    lua_dir: str = "/usr/share/zapret2-wrt/lua",
    lists_dir: str = "/var/run/zapret2/lists",
    fakes_dir: str = "/usr/share/zapret2-wrt/fakes",
    autohostlist_file: str = "/etc/zapret2-wrt/lists/autohostlist.txt",
    qnum: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Render a preset into nfqws2 @args.conf lines and effective nftables ports."""
    if game_filter not in VALID_GAME_FILTERS:
        raise ValueError(
            f"Invalid game_filter {game_filter!r}; expected one of {VALID_GAME_FILTERS}"
        )
    if ipset_mode not in VALID_IPSET_MODES:
        raise ValueError(
            f"Invalid ipset_mode {ipset_mode!r}; expected one of {VALID_IPSET_MODES}"
        )
    if youtube_ws not in VALID_YOUTUBE_WS_MODES:
        raise ValueError(
            f"Invalid youtube_ws {youtube_ws!r}; expected one of {VALID_YOUTUBE_WS_MODES}"
        )
    if qnum is not None and (isinstance(qnum, bool) or not isinstance(qnum, int) or qnum < 0):
        raise ValueError(f"Invalid qnum {qnum!r}; expected non-negative int or None")

    preset = parse_preset_text(preset_text)
    if not preset["profiles"]:
        raise ValueError("preset contains no profiles")

    lua_dir_clean = lua_dir.rstrip("/")
    lists_dir_clean = lists_dir.rstrip("/")
    fakes_dir_clean = fakes_dir.rstrip("/")

    replacements = {
        "{{LUA_DIR}}": lua_dir_clean,
        "{{FAKES_DIR}}": fakes_dir_clean,
        "{{LIST_GENERAL}}": f"{lists_dir_clean}/list-general.txt",
        "{{LIST_GOOGLE}}": f"{lists_dir_clean}/list-google.txt",
        "{{LIST_EXCLUDE}}": f"{lists_dir_clean}/list-exclude.txt",
        "{{IPSET_ALL}}": f"{lists_dir_clean}/ipset-all.txt",
        "{{IPSET_EXCLUDE}}": f"{lists_dir_clean}/ipset-exclude.txt",
        "{{AUTOHOSTLIST}}": autohostlist_file,
        "{{GAME_FILTER_TCP}}": game_ports_tcp.strip(),
        "{{GAME_FILTER_UDP}}": game_ports_udp.strip(),
    }

    use_youtube_ws = youtube_ws != "disabled" and bool(preset["supports_youtube_ws"])
    ws_def = YOUTUBE_WS_MODES[youtube_ws] if use_youtube_ws else None

    # Build global arguments (dry-run / qnum go inside @args.conf because nfqws2
    # ignores extra CLI options when @file is specified).
    global_lines: list[str] = []
    if dry_run:
        global_lines.append("--dry-run")
    if qnum is not None:
        global_lines.append(f"--qnum={qnum}")

    preset_global: list[str] = []
    for raw_ln in preset["global"]:
        if raw_ln.startswith(IPSET_LOADED_PREFIX):
            if ipset_mode != "loaded":
                continue
            raw_ln = raw_ln[len(IPSET_LOADED_PREFIX) :].strip()
            if not raw_ln:
                continue
        preset_global.append(_apply_replacements(raw_ln, replacements))

    if ws_def is not None:
        ws_global = [
            _apply_replacements(arg, replacements) for arg in ws_def["global_args"]
        ]
        # Place YouTube WS global options right before the first --lua-init= line
        # to match Flowseal's exact startup order, avoiding exact duplicates.
        existing_set = set(global_lines) | set(preset_global)
        ws_to_insert = [arg for arg in ws_global if arg not in existing_set]
        insert_pos = next(
            (i for i, ln in enumerate(preset_global) if ln.startswith("--lua-init=")),
            len(preset_global),
        )
        preset_global = (
            preset_global[:insert_pos] + ws_to_insert + preset_global[insert_pos:]
        )

    global_lines.extend(preset_global)

    # Build ordered section blocks: templates -> optional GooglevideoWS -> active profiles.
    blocks: list[list[str]] = []
    profiles_active: list[str] = []

    for tmpl in preset["templates"]:
        tmpl_lines: list[str] = []
        for raw_ln in tmpl["lines"]:
            if raw_ln.startswith(IPSET_LOADED_PREFIX):
                if ipset_mode != "loaded":
                    continue
                raw_ln = raw_ln[len(IPSET_LOADED_PREFIX) :].strip()
                if not raw_ln:
                    continue
            tmpl_lines.append(_apply_replacements(raw_ln, replacements))
        if tmpl_lines:
            blocks.append(tmpl_lines)

    if ws_def is not None and ws_def["profile_args"]:
        ws_profile_lines = [
            _apply_replacements(arg, replacements) for arg in ws_def["profile_args"]
        ]
        blocks.append(ws_profile_lines)
        if ws_def["profile_name"]:
            profiles_active.append(ws_def["profile_name"])

    active_profiles: list[dict[str, Any]] = []
    for prof in preset["profiles"]:
        when = prof.get("when")
        if when == "game_tcp" and game_filter not in ("tcp", "all"):
            continue
        if when == "game_udp" and game_filter not in ("udp", "all"):
            continue
        if when == "ipset!=none" and ipset_mode == "none":
            continue

        raw_lines: list[str] = prof["lines"]
        rendered_lines: list[str] = []
        for raw_ln in raw_lines:
            if raw_ln.startswith(IPSET_LOADED_PREFIX):
                if ipset_mode != "loaded":
                    continue
                raw_ln = raw_ln[len(IPSET_LOADED_PREFIX) :].strip()
                if not raw_ln:
                    continue
            rendered_lines.append(_apply_replacements(raw_ln, replacements))

        if rendered_lines:
            active_profiles.append(
                {
                    "name": prof["name"],
                    "raw_lines": raw_lines,
                    "lines": rendered_lines,
                }
            )

    if autohostlist and active_profiles:
        target_idx = _find_autohostlist_target(active_profiles)
        if target_idx is not None:
            active_profiles[target_idx]["lines"] = _inject_autohostlist(
                active_profiles[target_idx]["lines"],
                autohostlist_file,
            )

    for prof in active_profiles:
        blocks.append(prof["lines"])
        profiles_active.append(prof["name"])

    # Join global + blocks with --new strictly between blocks (no leading, trailing,
    # consecutive, or global->first-template --new).
    args_list: list[str] = list(global_lines)
    for idx, block in enumerate(blocks):
        if idx > 0:
            args_list.append("--new")
        args_list.extend(block)

    if any(re.search(r"\{\{\w+\}\}", line) for line in args_list):
        raise ValueError("unresolved placeholder")
    args_conf = "\n".join(args_list) + ("\n" if args_list else "")

    tcp_sources: list[str | list[str]] = [preset["ports_tcp"]]
    if use_youtube_ws:
        tcp_sources.append("443")
    if game_filter in ("tcp", "all"):
        tcp_sources.append(game_ports_tcp)
    if extra_ports_tcp:
        tcp_sources.append(extra_ports_tcp)

    udp_sources: list[str | list[str]] = [preset["ports_udp"]]
    if game_filter in ("udp", "all"):
        udp_sources.append(game_ports_udp)
    if extra_ports_udp:
        udp_sources.append(extra_ports_udp)

    return {
        "args_conf": args_conf,
        "args_list": args_list,
        "ports_tcp": _dedup_ports(*tcp_sources),
        "ports_udp": _dedup_ports(*udp_sources),
        "profiles_active": profiles_active,
    }


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render a zapret2-wrt .preset file into nfqws2 @args.conf."
    )
    parser.add_argument("--preset", required=True, type=Path, help="Path to .preset file")
    parser.add_argument(
        "--game-filter", choices=VALID_GAME_FILTERS, default="disabled"
    )
    parser.add_argument("--game-ports-tcp", default="1024-65535")
    parser.add_argument("--game-ports-udp", default="1024-65535")
    parser.add_argument("--ipset-mode", choices=VALID_IPSET_MODES, default="none")
    parser.add_argument(
        "--youtube-ws", choices=VALID_YOUTUBE_WS_MODES, default="disabled"
    )
    parser.add_argument("--autohostlist", action="store_true")
    parser.add_argument("--extra-ports-tcp", default="")
    parser.add_argument("--extra-ports-udp", default="")
    parser.add_argument("--lua-dir", default="/usr/share/zapret2-wrt/lua")
    parser.add_argument("--lists-dir", default="/var/run/zapret2/lists")
    parser.add_argument("--fakes-dir", default="/usr/share/zapret2-wrt/fakes")
    parser.add_argument(
        "--autohostlist-file", default="/etc/zapret2-wrt/lists/autohostlist.txt"
    )
    parser.add_argument("--qnum", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--json", action="store_true", help="Emit full result dict as JSON"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_arg_parser()
    args = parser.parse_args(argv)

    preset_text = args.preset.read_text(encoding="utf-8")
    result = render_preset(
        preset_text,
        game_filter=args.game_filter,
        game_ports_tcp=args.game_ports_tcp,
        game_ports_udp=args.game_ports_udp,
        ipset_mode=args.ipset_mode,
        youtube_ws=args.youtube_ws,
        autohostlist=args.autohostlist,
        extra_ports_tcp=args.extra_ports_tcp,
        extra_ports_udp=args.extra_ports_udp,
        lua_dir=args.lua_dir,
        lists_dir=args.lists_dir,
        fakes_dir=args.fakes_dir,
        autohostlist_file=args.autohostlist_file,
        qnum=args.qnum,
        dry_run=args.dry_run,
    )

    if args.json:
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(result["args_conf"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
