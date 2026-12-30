#!/usr/bin/env python3
"""Validate rendered zapret2-wrt preset configs using nfqws2.

Runs two complementary validations in a single staged invocation (native or Docker):
  1. CLI validation (`--dry-run` inside `@<config_file>`) for every preset x matrix combo.
  2. Lua initialization validation (`--interpreter --debug=1`) for every unique
     `--lua-init=` sequence, because nfqws2's `--dry-run` skips executing Lua init scripts.
  3. Environment override validation for `blobs-loader.lua`
     (`ZAPRET2_ACTIVE_DISCORD` and `ZAPRET2_ACTIVE_GAME`).

Python 3.10+ stdlib only.
"""

from __future__ import annotations

import argparse
import itertools
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BLOBS_LOADER = (
    REPO_ROOT
    / "packages"
    / "zapret2-wrt"
    / "files"
    / "usr"
    / "share"
    / "zapret2-wrt"
    / "lua"
    / "blobs-loader.lua"
)

REQUIRED_ZAPRET2_LUA = ("zapret-lib.lua", "zapret-antidpi.lua", "zapret-auto.lua")
REQUIRED_LIST_FILES = (
    "list-general.txt",
    "list-google.txt",
    "list-exclude.txt",
    "ipset-all.txt",
    "ipset-exclude.txt",
)

REPRESENTATIVE_MATRIX: tuple[dict[str, str], ...] = (
    {"game_filter": "disabled", "ipset_mode": "none", "youtube_ws": "disabled"},
    {"game_filter": "all", "ipset_mode": "loaded", "youtube_ws": "ws-disorder"},
    {"game_filter": "tcp", "ipset_mode": "any", "youtube_ws": "ws-disorder2"},
    {"game_filter": "udp", "ipset_mode": "loaded", "youtube_ws": "ws-fake"},
)

FULL_GAME_FILTERS = ("disabled", "all", "tcp", "udp")
FULL_IPSET_MODES = ("none", "loaded", "any")
FULL_YOUTUBE_WS = ("disabled", "ws-disorder", "ws-disorder2", "ws-fake")

DOCKER_IMAGE_CANDIDATES: tuple[str, ...] = (
    "alpine:latest",
    "alpine",
    "nginx:1.27-alpine",
    "debian:bookworm-slim",
    "postgres:18",
    "postgres:19-alpine",
    "postgres:17-alpine",
    "postgres:16-alpine",
    "postgres:16",
    "redis:7-alpine",
)

REC_BEGIN = "@@Z2_BEGIN|"
REC_STDOUT = "@@Z2_STDOUT"
REC_STDERR = "@@Z2_STDERR"
REC_END = "@@Z2_END"

DOCKER_WORK_ROOT = "/work"
DOCKER_NFQWS2_MOUNT = "/ro/nfqws2"
DOCKER_NONROOT_UID_GID = "65534:65534"


@dataclass
class CheckSpec:
    case_id: str
    kind: str  # "dry-run" | "lua-init" | "lua-env-override"
    config_rel: str
    preset_id: str | None = None
    combo: dict[str, str] | None = None
    env_overrides: dict[str, str] | None = None
    expect_substrings: tuple[str, ...] = ()


@dataclass
class CheckResult:
    case_id: str
    kind: str
    status: str  # "PASS" | "FAIL"
    returncode: int
    stderr: str
    stdout: str = ""
    preset_id: str | None = None
    combo: dict[str, str] | None = None


def _load_render_preset() -> Any:
    this_dir = str(Path(__file__).resolve().parent)
    if this_dir not in sys.path:
        sys.path.insert(0, this_dir)
    from render_preview import render_preset  # type: ignore[import-not-found]

    return render_preset


def sanitize_name(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("_") or "preset"


def combo_label(combo: dict[str, str]) -> str:
    return f"gf-{combo['game_filter']}__ip-{combo['ipset_mode']}__yt-{combo['youtube_ws']}"


def get_matrix_combos(full_matrix: bool) -> list[dict[str, str]]:
    if not full_matrix:
        return [dict(c) for c in REPRESENTATIVE_MATRIX]
    return [
        {"game_filter": gf, "ipset_mode": ip, "youtube_ws": yt}
        for gf, ip, yt in itertools.product(
            FULL_GAME_FILTERS, FULL_IPSET_MODES, FULL_YOUTUBE_WS
        )
    ]


def load_manifest_presets(bundle_dir: Path) -> list[tuple[str, str]]:
    """Return list of (preset_id, preset_text) loaded from bundle manifest.json."""
    manifest_path = bundle_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest.json not found in bundle: {manifest_path}")

    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = data.get("presets")
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"manifest.json contains no presets list: {manifest_path}")

    presets_dir = bundle_dir / "presets"
    result: list[tuple[str, str]] = []

    for idx, entry in enumerate(entries):
        preset_id: str | None = None
        candidates: list[Path] = []

        if isinstance(entry, dict):
            rel = entry.get("file") or entry.get("path")
            preset_id = entry.get("id") or entry.get("name")
            if rel:
                rel_path = Path(str(rel))
                candidates.append(bundle_dir / rel_path)
                candidates.append(presets_dir / rel_path)
                if not preset_id:
                    preset_id = rel_path.stem
            if preset_id:
                for suffix in ("", ".preset", ".conf", ".txt"):
                    candidates.append(presets_dir / f"{preset_id}{suffix}")
        elif isinstance(entry, str):
            rel_path = Path(entry)
            preset_id = rel_path.stem if rel_path.suffix else entry
            candidates.append(bundle_dir / rel_path)
            candidates.append(presets_dir / rel_path)
            for suffix in (".preset", ".conf", ".txt"):
                candidates.append(presets_dir / f"{entry}{suffix}")
        else:
            raise ValueError(f"Unsupported preset entry at index {idx} in manifest.json")

        resolved = next((p for p in candidates if p.is_file()), None)
        if resolved is None:
            raise FileNotFoundError(
                f"Preset file for '{preset_id or idx}' not found; tried: "
                + ", ".join(str(p) for p in candidates)
            )
        if not preset_id:
            preset_id = resolved.stem

        text = resolved.read_text(encoding="utf-8")
        result.append((str(preset_id), text))

    return result


def extract_lua_init_lines(args_conf: str) -> tuple[str, ...]:
    lines: list[str] = []
    for raw_line in args_conf.splitlines():
        line = raw_line.strip()
        if line.startswith("--lua-init="):
            lines.append(line)
    return tuple(lines)


def write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text.replace("\r\n", "\n").replace("\r", "\n"))


def detect_docker_image(explicit_image: str | None) -> str:
    if explicit_image:
        return explicit_image
    for candidate in DOCKER_IMAGE_CANDIDATES:
        proc = subprocess.run(
            ["docker", "image", "inspect", candidate],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if proc.returncode == 0:
            return candidate
    return "alpine:latest"


def stage_workspace(
    staging_dir: Path,
    *,
    bundle_dir: Path,
    zapret2_lua_dir: Path,
    blobs_loader_path: Path,
    runtime_root: str,
    full_matrix: bool,
) -> list[CheckSpec]:
    render_preset = _load_render_preset()

    lua_dir = staging_dir / "lua"
    fakes_dir = staging_dir / "fakes"
    lists_dir = staging_dir / "lists"
    configs_dir = staging_dir / "configs"
    lua_checks_dir = staging_dir / "lua_checks"

    for d in (lua_dir, fakes_dir, lists_dir, configs_dir, lua_checks_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Stage Lua files: blobs-loader.lua + upstream zapret2 libs + bundle lua/*.lua
    if not blobs_loader_path.is_file():
        raise FileNotFoundError(f"blobs-loader.lua not found: {blobs_loader_path}")
    shutil.copy2(blobs_loader_path, lua_dir / "blobs-loader.lua")

    protected_lua = {"blobs-loader.lua"}
    for name in REQUIRED_ZAPRET2_LUA:
        src = zapret2_lua_dir / name
        if not src.is_file():
            raise FileNotFoundError(f"Required upstream Lua file missing: {src}")
        shutil.copy2(src, lua_dir / name)
        protected_lua.add(name)

    bundle_lua_dir = bundle_dir / "lua"
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    required = manifest.get("required_lua_sha256")
    if required is not None:
        actual = {
            src.name: hashlib.sha256(src.read_bytes()).hexdigest()
            for src in bundle_lua_dir.glob("*.lua")
        }
        if actual != required:
            raise ValueError("Bundle Lua files do not match required_lua_sha256")
    if bundle_lua_dir.is_dir():
        for src in sorted(bundle_lua_dir.glob("*.lua")):
            if src.name in protected_lua:
                continue
            shutil.copy2(src, lua_dir / src.name)

    # 2. Stage fake packet blobs
    bundle_fakes_dir = bundle_dir / "fakes"
    fake_names: set[str] = set()
    if bundle_fakes_dir.is_dir():
        for src in sorted(bundle_fakes_dir.glob("*.bin")):
            shutil.copy2(src, fakes_dir / src.name)
            fake_names.add(src.name)

    # 3. Stage list files (required 5 + autohostlist.txt + any extra bundle *.txt)
    bundle_lists_dir = bundle_dir / "lists"
    for name in REQUIRED_LIST_FILES:
        src = bundle_lists_dir / name
        dst = lists_dir / name
        if src.is_file():
            shutil.copy2(src, dst)
        else:
            write_lf(dst, "")

    if bundle_lists_dir.is_dir():
        for src in sorted(bundle_lists_dir.glob("*.txt")):
            if src.name == "autohostlist.txt":
                continue
            dst = lists_dir / src.name
            if not dst.exists():
                shutil.copy2(src, dst)

    write_lf(lists_dir / "autohostlist.txt", "")

    # 4. Render preset x matrix configs
    presets = load_manifest_presets(bundle_dir)
    combos = get_matrix_combos(full_matrix)

    rt_lua = f"{runtime_root}/lua"
    rt_lists = f"{runtime_root}/lists"
    rt_fakes = f"{runtime_root}/fakes"
    rt_autohost = f"{rt_lists}/autohostlist.txt"

    checks: list[CheckSpec] = []
    seen_lua_inits: dict[tuple[str, ...], str] = {}

    for preset_id, preset_text in presets:
        safe_id = sanitize_name(preset_id)
        for combo in combos:
            rendered = render_preset(
                preset_text,
                game_filter=combo["game_filter"],
                ipset_mode=combo["ipset_mode"],
                youtube_ws=combo["youtube_ws"],
                lua_dir=rt_lua,
                lists_dir=rt_lists,
                fakes_dir=rt_fakes,
                autohostlist_file=rt_autohost,
                qnum=200,
                dry_run=True,
            )
            args_conf = rendered["args_conf"]
            label = combo_label(combo)
            filename = f"{safe_id}__{label}.conf"
            write_lf(configs_dir / filename, args_conf + ("\n" if not args_conf.endswith("\n") else ""))

            checks.append(
                CheckSpec(
                    case_id=f"{preset_id}__{label}",
                    kind="dry-run",
                    config_rel=f"configs/{filename}",
                    preset_id=preset_id,
                    combo=dict(combo),
                )
            )

            lua_lines = extract_lua_init_lines(args_conf)
            if lua_lines and lua_lines not in seen_lua_inits:
                idx = len(seen_lua_inits) + 1
                lua_conf_name = f"lua_init_{idx}.conf"
                lua_conf_text = "\n".join(("--interpreter", "--debug=1", *lua_lines)) + "\n"
                write_lf(lua_checks_dir / lua_conf_name, lua_conf_text)
                seen_lua_inits[lua_lines] = f"lua_checks/{lua_conf_name}"
                checks.append(
                    CheckSpec(
                        case_id=f"lua_init_{idx}",
                        kind="lua-init",
                        config_rel=f"lua_checks/{lua_conf_name}",
                    )
                )

    # 5. Ensure blobs-loader.lua env override check runs at least once
    blobs_lua_line = f"--lua-init=@{rt_lua}/blobs-loader.lua"
    override_conf_rel = next(
        (rel for lines, rel in seen_lua_inits.items() if blobs_lua_line in lines),
        None,
    )
    if override_conf_rel is None:
        standalone_rel = "lua_checks/blobs_loader_standalone.conf"
        standalone_text = "\n".join(("--interpreter", "--debug=1", blobs_lua_line)) + "\n"
        write_lf(staging_dir / standalone_rel, standalone_text)
        checks.append(
            CheckSpec(
                case_id="blobs_loader_standalone",
                kind="lua-init",
                config_rel=standalone_rel,
            )
        )
        override_conf_rel = standalone_rel

    # Pick requested test fakes if present in bundle fakes/
    env_overrides: dict[str, str] = {}
    expects: list[str] = []
    if "stun2.bin" in fake_names:
        env_overrides["ZAPRET2_ACTIVE_DISCORD"] = "stun2"
        expects.append("override ACTIVE_DISCORD = stun2.bin")
        expects.append("stun2.bin")
    if "quic_initial_4pda_to.bin" in fake_names:
        env_overrides["ZAPRET2_ACTIVE_GAME"] = "quic_initial_4pda_to"
        expects.append("override ACTIVE_GAME = quic_initial_4pda_to.bin")
        expects.append("quic_initial_4pda_to.bin")

    if env_overrides:
        checks.append(
            CheckSpec(
                case_id="blobs_loader_env_override",
                kind="lua-env-override",
                config_rel=override_conf_rel,
                env_overrides=env_overrides,
                expect_substrings=tuple(expects),
            )
        )

    return checks


def generate_run_checks_sh(
    checks: list[CheckSpec],
    *,
    runtime_root: str,
    nfqws2_runtime_path: str,
) -> str:
    """Build a POSIX sh script that runs every check in a single invocation."""
    lines = [
        "#!/bin/sh",
        "set -u",
        "",
        f"WORK_ROOT={shlex.quote(runtime_root)}",
        f"SRC_BIN={shlex.quote(nfqws2_runtime_path)}",
        'RUN_BIN="/tmp/nfqws2_validate_$$"',
        'TMP_OUT="/tmp/z2_out_$$"',
        'TMP_ERR="/tmp/z2_err_$$"',
        'trap \'rm -f "$RUN_BIN" "$TMP_OUT" "$TMP_ERR"\' EXIT',
        "",
        'cp "$SRC_BIN" "$RUN_BIN" || { echo "ERROR: failed to copy nfqws2 binary" >&2; exit 2; }',
        'chmod +x "$RUN_BIN" || { echo "ERROR: failed to chmod nfqws2 binary" >&2; exit 2; }',
        "",
        'export ZAPRET2_FAKES_USER_DIR=""',
        'export ZAPRET2_FAKES_PRESET_DIR=""',
        'export ZAPRET2_FAKES_SYS_DIR="$WORK_ROOT/fakes"',
        "",
        "run_one() {",
        '    case_id="$1"',
        '    kind="$2"',
        '    conf="$3"',
        '    shift 3',
        '    if [ "$#" -gt 0 ]; then',
        '        env "$@" "$RUN_BIN" "@$WORK_ROOT/$conf" >"$TMP_OUT" 2>"$TMP_ERR"',
        "    else",
        '        "$RUN_BIN" "@$WORK_ROOT/$conf" >"$TMP_OUT" 2>"$TMP_ERR"',
        "    fi",
        '    rc=$?',
        '    if [ "$rc" -eq 0 ]; then status="PASS"; else status="FAIL"; fi',
        f'    printf \'%s%s|%s|%s|%d\\n\' {shlex.quote(REC_BEGIN)} "$case_id" "$kind" "$status" "$rc"',
        '    if [ "$rc" -ne 0 ] || [ "$kind" = "lua-env-override" ]; then',
        f'        printf \'%s\\n\' {shlex.quote(REC_STDOUT)}',
        '        cat "$TMP_OUT"',
        '        printf \'\\n\'',
        "    fi",
        f'    printf \'%s\\n\' {shlex.quote(REC_STDERR)}',
        '    cat "$TMP_ERR"',
        '    printf \'\\n\'',
        f'    printf \'%s\\n\' {shlex.quote(REC_END)}',
        "}",
        "",
    ]

    for spec in checks:
        cmd_parts = [
            "run_one",
            shlex.quote(spec.case_id),
            shlex.quote(spec.kind),
            shlex.quote(spec.config_rel),
        ]
        if spec.env_overrides:
            for k, v in sorted(spec.env_overrides.items()):
                cmd_parts.append(shlex.quote(f"{k}={v}"))
        lines.append(" ".join(cmd_parts))

    lines.append("")
    return "\n".join(lines)


def parse_results(raw_output: str, checks: list[CheckSpec]) -> list[CheckResult]:
    by_id = {c.case_id: c for c in checks}
    parsed: list[CheckResult] = []

    current_header: tuple[str, str, str, int] | None = None
    section: str | None = None
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []

    for line in raw_output.splitlines():
        if line.startswith(REC_BEGIN):
            parts = line[len(REC_BEGIN) :].split("|")
            if len(parts) == 4:
                current_header = (parts[0], parts[1], parts[2], int(parts[3]))
                section = None
                stdout_lines = []
                stderr_lines = []
            continue
        if current_header is None:
            continue
        if line == REC_STDOUT:
            section = "stdout"
            continue
        if line == REC_STDERR:
            section = "stderr"
            continue
        if line == REC_END:
            case_id, kind, status, rc = current_header
            spec = by_id.get(case_id)
            out_text = "\n".join(stdout_lines).strip()
            err_text = "\n".join(stderr_lines).strip()

            if status == "PASS" and spec and spec.expect_substrings:
                missing = [s for s in spec.expect_substrings if s not in out_text]
                if missing:
                    status = "FAIL"
                    extra = "Missing expected output: " + ", ".join(missing)
                    err_text = f"{err_text}\n{extra}".strip() if err_text else extra

            parsed.append(
                CheckResult(
                    case_id=case_id,
                    kind=kind,
                    status=status,
                    returncode=rc,
                    stderr=err_text,
                    stdout=out_text,
                    preset_id=spec.preset_id if spec else None,
                    combo=spec.combo if spec else None,
                )
            )
            current_header = None
            section = None
            continue

        if section == "stdout":
            stdout_lines.append(line)
        elif section == "stderr":
            stderr_lines.append(line)

    # Mark any checks missing from output as FAIL
    seen_ids = {r.case_id for r in parsed}
    for spec in checks:
        if spec.case_id not in seen_ids:
            parsed.append(
                CheckResult(
                    case_id=spec.case_id,
                    kind=spec.kind,
                    status="FAIL",
                    returncode=-1,
                    stderr="No result emitted by runner script",
                    preset_id=spec.preset_id,
                    combo=spec.combo,
                )
            )

    return parsed


def _make_world_readable(root: Path) -> None:
    if os.name == "nt":
        return
    try:
        os.chmod(root, 0o755)
        for dirpath, dirnames, filenames in os.walk(root):
            for d in dirnames:
                os.chmod(Path(dirpath) / d, 0o755)
            for fn in filenames:
                p = Path(dirpath) / fn
                mode = 0o755 if p.suffix == ".sh" else 0o644
                os.chmod(p, mode)
    except OSError:
        pass


def run_validation(args: argparse.Namespace) -> tuple[list[CheckResult], str]:
    bundle_dir = Path(args.bundle).resolve()
    nfqws2_path = Path(args.nfqws2).resolve()
    zapret2_lua_dir = Path(args.zapret2_lua).resolve()
    blobs_loader_path = Path(args.blobs_loader).resolve()

    if not bundle_dir.is_dir():
        raise FileNotFoundError(f"Bundle directory not found: {bundle_dir}")
    if not nfqws2_path.is_file():
        raise FileNotFoundError(f"nfqws2 binary not found: {nfqws2_path}")
    if not zapret2_lua_dir.is_dir():
        raise FileNotFoundError(f"zapret2 lua directory not found: {zapret2_lua_dir}")

    runner_label = "native"
    with tempfile.TemporaryDirectory(prefix="zapret2_dryrun_") as tmp_str:
        staging_dir = Path(tmp_str).resolve()
        if args.docker:
            runtime_root = DOCKER_WORK_ROOT
            nfqws2_runtime_path = DOCKER_NFQWS2_MOUNT
        else:
            runtime_root = staging_dir.as_posix()
            nfqws2_runtime_path = nfqws2_path.as_posix()

        checks = stage_workspace(
            staging_dir,
            bundle_dir=bundle_dir,
            zapret2_lua_dir=zapret2_lua_dir,
            blobs_loader_path=blobs_loader_path,
            runtime_root=runtime_root,
            full_matrix=bool(args.full_matrix),
        )

        run_sh_path = staging_dir / "run_checks.sh"
        write_lf(
            run_sh_path,
            generate_run_checks_sh(
                checks,
                runtime_root=runtime_root,
                nfqws2_runtime_path=nfqws2_runtime_path,
            ),
        )

        if args.docker:
            _make_world_readable(staging_dir)
            image = detect_docker_image(args.docker_image)
            runner_label = f"docker:{image}"
            cmd = [
                "docker",
                "run",
                "--rm",
                "-u",
                DOCKER_NONROOT_UID_GID,
                "-v",
                f"{staging_dir.as_posix()}:{DOCKER_WORK_ROOT}:ro",
                "-v",
                f"{nfqws2_path.as_posix()}:{DOCKER_NFQWS2_MOUNT}:ro",
                image,
                "sh",
                f"{DOCKER_WORK_ROOT}/run_checks.sh",
            ]
        else:
            cmd = ["sh", run_sh_path.as_posix()]

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        if not proc.stdout.strip() and proc.returncode != 0:
            raise RuntimeError(
                f"Validation runner failed (exit {proc.returncode}):\n{proc.stderr.strip()}"
            )

        results = parse_results(proc.stdout, checks)

    return results, runner_label


def print_summary(results: list[CheckResult], runner_label: str) -> tuple[int, int, int]:
    total = len(results)
    passed = sum(1 for r in results if r.status == "PASS")
    failed = total - passed

    by_kind: dict[str, list[CheckResult]] = {}
    for r in results:
        by_kind.setdefault(r.kind, []).append(r)

    print(f"Runner: {runner_label}")
    print("-" * 64)
    print(f"{'Category':<22} {'Total':>8} {'Passed':>8} {'Failed':>8}")
    print("-" * 64)
    for kind in ("dry-run", "lua-init", "lua-env-override"):
        items = by_kind.get(kind, [])
        if not items:
            continue
        k_pass = sum(1 for r in items if r.status == "PASS")
        k_fail = len(items) - k_pass
        print(f"{kind:<22} {len(items):>8} {k_pass:>8} {k_fail:>8}")
    print("-" * 64)
    print(f"{'TOTAL':<22} {total:>8} {passed:>8} {failed:>8}")
    print("-" * 64)

    failures = [r for r in results if r.status != "PASS"]
    if failures:
        print(f"\nFailed cases ({len(failures)}):")
        for r in failures:
            print(f"\n[FAIL] {r.case_id} (kind={r.kind}, rc={r.returncode})")
            if r.stderr:
                print("--- stderr ---")
                print(r.stderr)
            if r.stdout:
                print("--- stdout ---")
                print(r.stdout)

    return total, passed, failed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate converted zapret2-wrt presets with nfqws2 dry-run and Lua init checks."
    )
    parser.add_argument(
        "--bundle",
        required=True,
        help="Path to converted presets bundle (manifest.json, presets/, fakes/, lists/, lua/).",
    )
    parser.add_argument(
        "--nfqws2",
        required=True,
        help="Path to Linux nfqws2 binary.",
    )
    parser.add_argument(
        "--zapret2-lua",
        required=True,
        help="Path to upstream bol-van/zapret2 lua/ directory.",
    )
    parser.add_argument(
        "--blobs-loader",
        default=str(DEFAULT_BLOBS_LOADER),
        help=f"Path to blobs-loader.lua (default: {DEFAULT_BLOBS_LOADER}).",
    )
    parser.add_argument(
        "--docker",
        action="store_true",
        help="Run all checks inside a single Docker container invocation.",
    )
    parser.add_argument(
        "--docker-image",
        default=None,
        help="Override Docker image (auto-detects local alpine/nginx/debian/postgres image by default).",
    )
    parser.add_argument(
        "--json-report",
        default=None,
        help="Optional path to write structured JSON validation report.",
    )
    parser.add_argument(
        "--full-matrix",
        action="store_true",
        help="Test all 4x3x4=48 combinations per preset instead of the 4 representative combos.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        results, runner_label = run_validation(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    total, passed, failed = print_summary(results, runner_label)

    if args.json_report:
        report_path = Path(args.json_report)
        report = {
            "runner": runner_label,
            "full_matrix": bool(args.full_matrix),
            "summary": {"total": total, "passed": passed, "failed": failed},
            "results": [asdict(r) for r in results],
        }
        write_lf(report_path, json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        print(f"\nJSON report written to: {report_path}")

    return 0 if (failed == 0 and total > 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
