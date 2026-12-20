"""Tests for tools/flowseal-converter/render_preview.py."""

from __future__ import annotations

import itertools
import re
from typing import Callable

import pytest

import convert
import render_preview


GAME_FILTERS = ("disabled", "tcp", "udp", "all")
IPSET_MODES = ("none", "loaded", "any")
YOUTUBE_WS_MODES = ("disabled", "ws-disorder", "ws-disorder2", "ws-fake")
PLACEHOLDER_RE = re.compile(r"\{\{[^}]+\}\}")


def _assert_valid_new_placement(args_list: list[str]) -> None:
    """Assert --new is neither leading, trailing, nor duplicated consecutively."""
    assert args_list, "Rendered args_list must not be empty"
    assert args_list[0] != "--new", "Leading --new is invalid for nfqws2"
    assert args_list[-1] != "--new", "Trailing --new is invalid for nfqws2"
    for prev_arg, cur_arg in zip(args_list, args_list[1:]):
        assert not (
            prev_arg == "--new" and cur_arg == "--new"
        ), "Consecutive --new --new is invalid for nfqws2"


def _ports_text(ports: str | list[str]) -> str:
    return ",".join(ports) if isinstance(ports, list) else str(ports)


def _build_preset_text(
    load_fixture: Callable[[str], str], filename: str = "general.bat"
) -> str:
    return convert.convert_bat_text(load_fixture(filename), filename)["preset_text"]


class TestRenderMatrix:
    """Exhaustive matrix tests across game_filter, ipset_mode, and youtube_ws."""

    @pytest.mark.parametrize(
        ("game_filter", "ipset_mode", "youtube_ws"),
        list(itertools.product(GAME_FILTERS, IPSET_MODES, YOUTUBE_WS_MODES)),
    )
    def test_all_toggle_combinations(
        self,
        load_fixture: Callable[[str], str],
        game_filter: str,
        ipset_mode: str,
        youtube_ws: str,
    ) -> None:
        preset_text = _build_preset_text(load_fixture, "general.bat")
        rendered = render_preview.render_preset(
            preset_text,
            game_filter=game_filter,
            ipset_mode=ipset_mode,
            youtube_ws=youtube_ws,
        )

        assert set(
            ("args_conf", "args_list", "ports_tcp", "ports_udp", "profiles_active")
        ).issubset(rendered.keys())

        args_conf = rendered["args_conf"]
        args_list = rendered["args_list"]
        profiles = rendered["profiles_active"]

        assert not PLACEHOLDER_RE.search(args_conf), (
            f"Unresolved placeholders left in args_conf: "
            f"{PLACEHOLDER_RE.findall(args_conf)}"
        )
        _assert_valid_new_placement(args_list)

        # ipset_mode checks
        if ipset_mode == "none":
            assert "IP Quic" not in profiles
            assert "IP TLS" not in profiles
            assert "--ipset=" not in args_conf
        elif ipset_mode == "loaded":
            assert "IP Quic" in profiles
            assert "IP TLS" in profiles
            assert "--ipset=" in args_conf
        else:  # any
            assert "IP Quic" in profiles
            assert "IP TLS" in profiles
            assert "--ipset=" not in args_conf

        # game_filter checks
        want_game_tcp = game_filter in ("tcp", "all")
        want_game_udp = game_filter in ("udp", "all")
        assert ("GameFilter TCP" in profiles) is want_game_tcp
        assert ("GameFilter UDP" in profiles) is want_game_udp

        # youtube_ws checks
        if youtube_ws == "disabled":
            assert "GooglevideoWS" not in profiles
            assert "--ipcache-hostname=1" not in args_conf
            assert "wssize-retry.lua" not in args_conf
            assert "--blob=gz:0x00000000" not in args_conf
        else:
            assert "GooglevideoWS" in profiles
            assert "--ipcache-hostname=1" in args_conf
            assert "wssize-retry.lua" in args_conf
            if youtube_ws == "ws-fake":
                assert "--blob=gz:0x00000000" in args_conf
            else:
                assert "--blob=gz:0x00000000" not in args_conf


class TestPortsAndFeatures:
    """Tests for custom GameFilter ranges, extra ports, autohostlist, dry-run."""

    def test_parse_preset_text_roundtrip(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        preset_text = _build_preset_text(load_fixture, "general (ALT13).bat")
        parsed = render_preview.parse_preset_text(preset_text)
        assert isinstance(parsed, dict)
        assert parsed

    def test_custom_game_ports_propagate_to_filters_and_effective_ports(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        preset_text = _build_preset_text(load_fixture, "general.bat")
        rendered = render_preview.render_preset(
            preset_text,
            game_filter="all",
            game_ports_tcp="27015-27030,30000",
            game_ports_udp="27000-27050,3478",
        )
        args_conf = rendered["args_conf"]
        tcp_eff = _ports_text(rendered["ports_tcp"])
        udp_eff = _ports_text(rendered["ports_udp"])

        assert "--filter-tcp=27015-27030,30000" in args_conf
        assert "--filter-udp=27000-27050,3478" in args_conf
        assert "27015-27030" in tcp_eff
        assert "30000" in tcp_eff
        assert "27000-27050" in udp_eff
        assert "3478" in udp_eff

    def test_extra_ports_merge_into_effective_ports(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        preset_text = _build_preset_text(load_fixture, "general.bat")
        rendered = render_preview.render_preset(
            preset_text,
            extra_ports_tcp="8080,9443",
            extra_ports_udp="51820,4500",
        )
        tcp_eff = _ports_text(rendered["ports_tcp"])
        udp_eff = _ports_text(rendered["ports_udp"])

        assert "80" in tcp_eff
        assert "443" in tcp_eff
        assert "8080" in tcp_eff
        assert "9443" in tcp_eff
        assert "51820" in udp_eff
        assert "4500" in udp_eff

    def test_autohostlist_appends_flag(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        preset_text = _build_preset_text(load_fixture, "general.bat")
        custom_path = "/etc/zapret2-wrt/lists/autohostlist.txt"

        disabled = render_preview.render_preset(preset_text, autohostlist=False)
        enabled = render_preview.render_preset(
            preset_text,
            autohostlist=True,
            autohostlist_file=custom_path,
        )

        assert "--hostlist-auto=" not in disabled["args_conf"]
        assert f"--hostlist-auto={custom_path}" in enabled["args_conf"]

    def test_dry_run_and_qnum_injected_inside_args_conf(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        preset_text = _build_preset_text(load_fixture, "general (FAKE TLS AUTO).bat")
        rendered = render_preview.render_preset(
            preset_text,
            qnum=200,
            dry_run=True,
        )
        args_conf = rendered["args_conf"]

        assert "--dry-run" in args_conf
        assert "--qnum=200" in args_conf
        assert not PLACEHOLDER_RE.search(args_conf)
        _assert_valid_new_placement(rendered["args_list"])

    def test_exp_fixture_renders_inline_lua_cleanly(
        self, load_fixture: Callable[[str], str]
    ) -> None:
        preset_text = _build_preset_text(load_fixture, "general (EXP).bat")
        rendered = render_preview.render_preset(
            preset_text,
            game_filter="all",
            ipset_mode="loaded",
            youtube_ws="ws-fake",
            dry_run=True,
            qnum=200,
        )
        args_conf = rendered["args_conf"]
        assert "zero256=string.rep(string.char(0),256)" in args_conf
        assert "--blob=gz:0x00000000" in args_conf
        assert not PLACEHOLDER_RE.search(args_conf)
        _assert_valid_new_placement(rendered["args_list"])


class TestInvalidEnums:
    """Invalid enum toggle values must raise ValueError."""

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"game_filter": "invalid"},
            {"ipset_mode": "bogus"},
            {"youtube_ws": "ws-unknown"},
        ],
    )
    def test_invalid_toggle_raises_value_error(
        self, load_fixture: Callable[[str], str], kwargs: dict[str, str]
    ) -> None:
        preset_text = _build_preset_text(load_fixture, "general.bat")
        with pytest.raises(ValueError):
            render_preview.render_preset(preset_text, **kwargs)
