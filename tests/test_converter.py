"""Unit and integration tests for tools/flowseal-converter/convert.py."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Callable

import pytest

import convert


FORBIDDEN_PRESET_TOKENS = (
    "%BIN%",
    "%LISTS%",
    "%LUA%",
    "%GameFilter",
    "%YoutubeWS",
    "--wf-",
)


class TestBatParsing:
    """Tests for Windows batch continuation and CRLF handling."""

    def test_caret_continuations_with_blank_lines_and_crlf(self) -> None:
        raw_crlf = (
            "@echo off\r\n"
            'set "BIN=%~dp0bin\\"\r\n'
            'set "LISTS=%~dp0lists\\"\r\n'
            'set "LUA=%~dp0lua\\"\r\n'
            'start "zapret: %~n0" /min "%BIN%winws2.exe" '
            "--wf-tcp-out=80,443,443,%GameFilterTCP% "
            "--wf-udp-out=443,50000-50100,%GameFilterUDP% %YoutubeWSOptions% ^\r\n"
            "\r\n"
            '--lua-init=@"%LUA%blobs.lua" ^\r\n'
            "\r\n"
            "%YoutubeWSProfile% ^\r\n"
            '--name="Domain Quic" ^\r\n'
            "--filter-udp=443 ^\r\n"
            '--hostlist="%LISTS%list-general.txt" --hostlist="%LISTS%list-general-user.txt" ^\r\n'
            "--payload=quic_initial ^\r\n"
            "--lua-desync=fake:blob=quic_google:repeats=5\r\n"
        )
        result = convert.convert_bat_text(raw_crlf, "general (CRLF).bat")

        assert result["id"] == "general_CRLF"
        assert result["supports_youtube_ws"] is True
        assert result["ports_tcp"] == ["80", "443"] or result["ports_tcp"] == "80,443"
        assert (
            result["ports_udp"] == ["443", "50000-50100"]
            or result["ports_udp"] == "443,50000-50100"
        )
        preset_text = result["preset_text"]
        for forbidden in FORBIDDEN_PRESET_TOKENS:
            assert forbidden not in preset_text
        assert "\r" not in preset_text
        assert "blobs-loader.lua" in preset_text
        assert "Domain Quic" in preset_text

    def test_required_result_keys(self, load_fixture: Callable[[str], str]) -> None:
        result = convert.convert_bat_text(load_fixture("general.bat"), "general.bat")
        expected_keys = {
            "id",
            "name",
            "source",
            "ports_tcp",
            "ports_udp",
            "tags",
            "tcp_ts_required",
            "supports_youtube_ws",
            "global_args",
            "templates",
            "profiles",
            "preset_text",
        }
        assert expected_keys.issubset(result.keys())
        assert result["source"] == "general.bat"
        assert result["supports_youtube_ws"] is True


class TestPortAndWfExtraction:
    """Tests for base port extraction, deduplication, and --wf-* stripping."""

    def test_strips_wf_flags_and_gamefilter_placeholders(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        result = convert.convert_bat_text(load_fixture("general.bat"), "general.bat")
        preset_text = result["preset_text"]

        assert "--wf-" not in preset_text
        assert "%GameFilterTCP%" not in preset_text
        assert "%GameFilterUDP%" not in preset_text
        assert "%GameFilter%" not in preset_text
        assert "%YoutubeWSOptions%" not in preset_text
        assert "%YoutubeWSProfile%" not in preset_text

        tcp_val = (
            ",".join(result["ports_tcp"])
            if isinstance(result["ports_tcp"], list)
            else str(result["ports_tcp"])
        )
        udp_val = (
            ",".join(result["ports_udp"])
            if isinstance(result["ports_udp"], list)
            else str(result["ports_udp"])
        )
        assert tcp_val == "80,443,2053,2083,2087,2096,8443"
        assert udp_val == "443,19294-19344,50000-50100"

    def test_deduplicates_base_ports_and_strips_bare_gamefilter(self) -> None:
        bat = (
            'start "z" /min "%BIN%winws2.exe" '
            "--wf-tcp-out=443,80,443,%GameFilter% "
            "--wf-udp-out=443,443,%GameFilter% "
            '--name="Test" --filter-tcp=80,443 --payload=tls_client_hello '
            "--lua-desync=multisplit:pos=1\n"
        )
        result = convert.convert_bat_text(bat, "general (DEDUP).bat")
        tcp_items = (
            result["ports_tcp"]
            if isinstance(result["ports_tcp"], list)
            else [p for p in str(result["ports_tcp"]).split(",") if p]
        )
        udp_items = (
            result["ports_udp"]
            if isinstance(result["ports_udp"], list)
            else [p for p in str(result["ports_udp"]).split(",") if p]
        )
        assert tcp_items == ["443", "80"] or tcp_items == ["80", "443"]
        assert udp_items == ["443"]
        assert "--wf-" not in result["preset_text"]
        assert "%GameFilter" not in result["preset_text"]


class TestPathRewritingAndDeduplication:
    """Tests for Windows path rewriting and paired list flag deduplication."""

    def test_rewrites_lua_lists_bin_and_blobs_loader(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        result = convert.convert_bat_text(load_fixture("general.bat"), "general.bat")
        preset_text = result["preset_text"]

        assert "%LUA%" not in preset_text
        assert "%LISTS%" not in preset_text
        assert "%BIN%" not in preset_text
        assert "blobs-loader.lua" in preset_text
        assert "/blobs.lua" not in preset_text
        assert "{{LUA_DIR}}" in preset_text
        assert "{{LIST_GENERAL}}" in preset_text
        assert "{{LIST_GOOGLE}}" in preset_text
        assert "{{LIST_EXCLUDE}}" in preset_text
        assert "{{IPSET_ALL}}" in preset_text
        assert "{{IPSET_EXCLUDE}}" in preset_text

    def test_deduplicates_paired_system_and_user_lists(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        result = convert.convert_bat_text(load_fixture("general.bat"), "general.bat")
        preset_text = result["preset_text"]

        # Merged list placeholders should not emit duplicate user list flags.
        assert "ipset-exclude-user.txt" not in preset_text
        assert "list-exclude-user.txt" not in preset_text
        assert "list-general-user.txt" not in preset_text

        for line in preset_text.splitlines():
            if "list-general.txt" in line:
                assert line.count("list-general.txt") == 1
            if "list-exclude.txt" in line:
                assert line.count("list-exclude.txt") == 1
            if "ipset-exclude.txt" in line:
                assert line.count("ipset-exclude.txt") == 1


class TestConditionalProfilesAndInlineLua:
    """Tests for conditional profile classification, inline Lua, and quoting."""

    def test_conditional_profile_markers(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        result = convert.convert_bat_text(load_fixture("general.bat"), "general.bat")
        preset_text = result["preset_text"]

        assert "when=ipset!=none" in preset_text
        assert "when=game_tcp" in preset_text
        assert "when=game_udp" in preset_text
        assert "#ipset_loaded:--ipset={{IPSET_ALL}}" in preset_text

    def test_inline_lua_preserved_and_quoted_name(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        result = convert.convert_bat_text(
            load_fixture("general (EXP).bat"), "general (EXP).bat"
        )
        preset_text = result["preset_text"]

        assert 'zero256=string.rep(string.char(0),256)' in preset_text
        assert "--lua-init=" in preset_text
        assert "Domain Quic" in preset_text
        assert "--filter-l7=quic" in preset_text
        assert "--hostlist-exclude-domains=fonts.googleapis.com" in preset_text


class TestIdsAndTags:
    """Tests for deterministic preset IDs and strategy tag detection."""

    @pytest.mark.parametrize(
        ("filename", "expected_id", "expected_tags", "expected_tcp_ts"),
        [
            (
                "general.bat",
                "general",
                {"multisplit", "seqovl", "ip_id_zero"},
                False,
            ),
            (
                "general (ALT13).bat",
                "general_ALT13",
                {"tcp_ts", "quic_upgrade", "hostfakesplit", "multisplit", "seqovl", "ip_id_zero"},
                True,
            ),
            (
                "general (EXP).bat",
                "general_EXP",
                {"tcp_ts", "multisplit", "seqovl", "udplen", "ip_id_zero", "experimental"},
                True,
            ),
            (
                "general (FAKE TLS AUTO).bat",
                "general_FAKE_TLS_AUTO",
                {"badseq", "multidisorder", "udplen"},
                False,
            ),
        ],
    )
    def test_preset_id_and_tags(
        self,
        load_fixture: Callable[[str], str],
        filename: str,
        expected_id: str,
        expected_tags: set[str],
        expected_tcp_ts: bool,
    ) -> None:
        first = convert.convert_bat_text(load_fixture(filename), filename)
        second = convert.convert_bat_text(load_fixture(filename), filename)

        assert first["id"] == expected_id
        assert first["id"] == second["id"]
        assert first["preset_text"] == second["preset_text"]
        assert first["tcp_ts_required"] is expected_tcp_ts
        assert expected_tags.issubset(set(first["tags"]))


class TestConvertBundle:
    """Tests for convert_bundle using synthetic tmp_path bundles."""

    def test_convert_bundle_manifest_and_sha256(
        self, fixtures_dir: Path, tmp_path: Path
    ) -> None:
        src = tmp_path / "src"
        out = tmp_path / "out"
        (src / "bin").mkdir(parents=True)
        (src / "lists").mkdir(parents=True)
        (src / "lua").mkdir(parents=True)

        for bat_file in fixtures_dir.glob("*.bat"):
            shutil.copy2(bat_file, src / bat_file.name)

        # Minimal synthetic assets matching Flowseal 2.0+ layout.
        (src / "bin" / "tls_clienthello_www_google_com.bin").write_bytes(b"\x16\x03\x01\x00")
        (src / "bin" / "quic_initial_www_google_com.bin").write_bytes(b"\xc0\x00\x00\x01")
        (src / "lists" / "list-general.txt").write_text("example.com\n", encoding="utf-8")
        (src / "lists" / "list-google.txt").write_text("googlevideo.com\n", encoding="utf-8")
        (src / "lists" / "list-exclude.txt").write_text("localhost\n", encoding="utf-8")
        (src / "lists" / "ipset-all.txt").write_text("1.2.3.4/32\n", encoding="utf-8")
        (src / "lists" / "ipset-exclude.txt").write_text("127.0.0.0/8\n", encoding="utf-8")
        (src / "lua" / "blobs.lua").write_text("-- upstream blobs\n", encoding="utf-8")
        (src / "lua" / "quic-upgrade.lua").write_text("function quic_upgrade() end\n", encoding="utf-8")
        (src / "lua" / "wssize-retry.lua").write_text("function wssize_first_retry() end\n", encoding="utf-8")

        manifest = convert.convert_bundle(src, out, version="test-2.0.0")

        assert manifest["schema"] == 1
        assert (out / "manifest.json").is_file()
        assert (out / "presets").is_dir()
        assert (out / "fakes").is_dir()
        assert (out / "lists").is_dir()
        assert (out / "lua").is_dir()

        presets = manifest["presets"]
        assert len(presets) == 4
        preset_ids = [p["id"] for p in presets]
        assert preset_ids == sorted(preset_ids)

        for entry in presets:
            preset_path = out / "presets" / f"{entry['id']}.preset"
            assert preset_path.is_file()
            raw_bytes = preset_path.read_bytes()
            digest = hashlib.sha256(raw_bytes).hexdigest()
            assert entry["sha256"] == digest
            text = raw_bytes.decode("utf-8")
            assert "\r" not in text
            for forbidden in FORBIDDEN_PRESET_TOKENS:
                assert forbidden not in text, f"{forbidden!r} leaked in {preset_path.name}"


class TestUpstreamFlowsealIntegration:
    """Integration test against cached upstream Flowseal 2.0+ snapshot."""

    def test_convert_all_real_flowseal_bats(
        self, flowseal_cache_dir: Path | None, tmp_path: Path
    ) -> None:
        if flowseal_cache_dir is None:
            pytest.skip(".cache/flowseal snapshot is not present")

        out = tmp_path / "bundle"
        manifest = convert.convert_bundle(flowseal_cache_dir, out, version="cache")

        assert manifest["schema"] == 1
        presets = manifest["presets"]
        assert len(presets) >= 24

        for entry in presets:
            preset_path = out / "presets" / f"{entry['id']}.preset"
            assert preset_path.is_file(), f"Missing preset file: {preset_path}"
            raw_bytes = preset_path.read_bytes()
            assert entry["sha256"] == hashlib.sha256(raw_bytes).hexdigest()
            text = raw_bytes.decode("utf-8")
            assert "\r" not in text, f"CR byte found in {preset_path.name}"
            for forbidden in FORBIDDEN_PRESET_TOKENS:
                assert forbidden not in text, (
                    f"Forbidden token {forbidden!r} left in {preset_path.name}"
                )
