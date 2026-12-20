"""Flowseal 2.0+ preset converter and renderer for zapret2-wrt."""

from __future__ import annotations

try:
    from .convert import convert_bat_text, convert_bundle
    from .render_preview import (
        VALID_GAME_FILTERS,
        VALID_IPSET_MODES,
        VALID_YOUTUBE_WS_MODES,
        YOUTUBE_WS_MODES,
        parse_preset_text,
        render_preset,
    )
except ImportError:
    from convert import convert_bat_text, convert_bundle
    from render_preview import (
        VALID_GAME_FILTERS,
        VALID_IPSET_MODES,
        VALID_YOUTUBE_WS_MODES,
        YOUTUBE_WS_MODES,
        parse_preset_text,
        render_preset,
    )

__all__ = [
    "VALID_GAME_FILTERS",
    "VALID_IPSET_MODES",
    "VALID_YOUTUBE_WS_MODES",
    "YOUTUBE_WS_MODES",
    "convert_bat_text",
    "convert_bundle",
    "parse_preset_text",
    "render_preset",
]
