#!/usr/bin/env python3
"""Compile gettext .po catalogs into OpenWrt LuCI binary .lmo format.

Python 3.10+ stdlib only.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path
from typing import Any

U32_MASK = 0xFFFFFFFF

_SIMPLE_ESCAPES: dict[str, str] = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    '"': '"',
    "\\": "\\",
    "a": "\a",
    "b": "\b",
    "f": "\f",
    "v": "\v",
}


def _signed_byte(b: int) -> int:
    return b - 256 if b >= 128 else b


def sfh_hash(data: bytes) -> int:
    """Compute Paul Hsieh's SuperFastHash (unsigned 32-bit), matching OpenWrt lmo_hash.c."""
    length = len(data)
    if length <= 0:
        return 0

    h = length & U32_MASK
    rem = length & 3
    blocks = length >> 2
    idx = 0

    for _ in range(blocks):
        lo16 = data[idx] | (data[idx + 1] << 8)
        hi16 = data[idx + 2] | (data[idx + 3] << 8)
        h = (h + lo16) & U32_MASK
        tmp = (((hi16 << 11) & U32_MASK) ^ h) & U32_MASK
        h = (((h << 16) & U32_MASK) ^ tmp) & U32_MASK
        h = (h + (h >> 11)) & U32_MASK
        idx += 4

    if rem == 3:
        lo16 = data[idx] | (data[idx + 1] << 8)
        h = (h + lo16) & U32_MASK
        h = (h ^ ((h << 16) & U32_MASK)) & U32_MASK
        h = (h ^ ((_signed_byte(data[idx + 2]) << 18) & U32_MASK)) & U32_MASK
        h = (h + (h >> 11)) & U32_MASK
    elif rem == 2:
        lo16 = data[idx] | (data[idx + 1] << 8)
        h = (h + lo16) & U32_MASK
        h = (h ^ ((h << 11) & U32_MASK)) & U32_MASK
        h = (h + (h >> 17)) & U32_MASK
    elif rem == 1:
        h = (h + _signed_byte(data[idx])) & U32_MASK
        h = (h ^ ((h << 10) & U32_MASK)) & U32_MASK
        h = (h + (h >> 1)) & U32_MASK

    h = (h ^ ((h << 3) & U32_MASK)) & U32_MASK
    h = (h + (h >> 5)) & U32_MASK
    h = (h ^ ((h << 4) & U32_MASK)) & U32_MASK
    h = (h + (h >> 17)) & U32_MASK
    h = (h ^ ((h << 25) & U32_MASK)) & U32_MASK
    h = (h + (h >> 6)) & U32_MASK

    return h & U32_MASK


def _unquote_po_string(raw: str) -> str:
    """Decode a single PO quoted string token."""
    s = raw.strip()
    if len(s) < 2 or s[0] != '"' or s[-1] != '"':
        raise ValueError(f"Invalid PO quoted string: {raw!r}")

    inner = s[1:-1]
    out: list[str] = []
    i = 0
    n = len(inner)
    while i < n:
        ch = inner[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        i += 1
        if i >= n:
            raise ValueError(f"Trailing backslash in PO string: {raw!r}")
        esc = inner[i]
        if esc in _SIMPLE_ESCAPES:
            out.append(_SIMPLE_ESCAPES[esc])
            i += 1
        elif esc == "x" and i + 2 < n:
            out.append(chr(int(inner[i + 1 : i + 3], 16)))
            i += 3
        elif esc in "01234567":
            j = i + 1
            while j < n and j < i + 3 and inner[j] in "01234567":
                j += 1
            out.append(chr(int(inner[i:j], 8)))
            i = j
        else:
            out.append(esc)
            i += 1
    return "".join(out)


def parse_po(po_path: Path) -> list[dict[str, Any]]:
    """Parse a gettext .po file into a list of entry dicts.

    Skips comments, header (empty msgid without msgctxt), fuzzy entries,
    plural entries (msgid_plural), and untranslated entries (empty msgstr).
    """
    text = po_path.read_text(encoding="utf-8-sig")
    entries: list[dict[str, Any]] = []

    msgctxt: str | None = None
    msgid: str | None = None
    msgid_plural: str | None = None
    msgstr: str | None = None
    fuzzy = False
    active_field: str | None = None

    def flush() -> None:
        nonlocal msgctxt, msgid, msgid_plural, msgstr, fuzzy, active_field
        if (
            not fuzzy
            and msgid is not None
            and msgid_plural is None
            and msgstr is not None
            and msgstr != ""
            and not (msgid == "" and not msgctxt)
        ):
            entry: dict[str, Any] = {
                "msgid": msgid,
                "msgstr": msgstr,
            }
            if msgctxt:
                entry["msgctxt"] = msgctxt
            entries.append(entry)
        msgctxt = None
        msgid = None
        msgid_plural = None
        msgstr = None
        fuzzy = False
        active_field = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue

        if line.startswith("#"):
            if line.startswith("#,"):
                flags = {f.strip() for f in line[2:].split(",")}
                if "fuzzy" in flags:
                    fuzzy = True
            continue

        if line.startswith('"'):
            piece = _unquote_po_string(line)
            if active_field == "msgctxt":
                msgctxt = (msgctxt or "") + piece
            elif active_field == "msgid":
                msgid = (msgid or "") + piece
            elif active_field == "msgid_plural":
                msgid_plural = (msgid_plural or "") + piece
            elif active_field == "msgstr":
                msgstr = (msgstr or "") + piece
            continue

        if line.startswith("msgctxt "):
            if msgid is not None or msgstr is not None:
                flush()
            msgctxt = _unquote_po_string(line[len("msgctxt ") :])
            active_field = "msgctxt"
        elif line.startswith("msgid_plural "):
            msgid_plural = _unquote_po_string(line[len("msgid_plural ") :])
            active_field = "msgid_plural"
        elif line.startswith("msgid "):
            if msgid is not None or msgstr is not None:
                flush()
            msgid = _unquote_po_string(line[len("msgid ") :])
            active_field = "msgid"
        elif line.startswith("msgstr "):
            msgstr = _unquote_po_string(line[len("msgstr ") :])
            active_field = "msgstr"
        elif line.startswith("msgstr["):
            rb = line.find("]")
            if rb != -1:
                active_field = "msgstr_plural"
            else:
                active_field = None
        else:
            active_field = None

    flush()
    return entries


def compile_po_to_lmo(po_path: Path, lmo_path: Path) -> int:
    """Compile a .po file into OpenWrt LuCI binary .lmo format.

    Returns the number of compiled entries.
    """
    entries = parse_po(po_path)
    data_buf = bytearray()
    index_by_key: dict[int, tuple[int, int, int, int]] = {}

    for entry in entries:
        msgid = entry["msgid"]
        msgstr = entry["msgstr"]
        msgctxt = entry.get("msgctxt")

        if msgctxt:
            key_bytes = f"{msgctxt}\x04{msgid}".encode("utf-8")
        else:
            key_bytes = msgid.encode("utf-8")
        val_bytes = msgstr.encode("utf-8")

        key_id = sfh_hash(key_bytes)
        val_id = sfh_hash(val_bytes)
        if key_id == val_id:
            continue

        offset = len(data_buf)
        length = len(val_bytes)
        data_buf.extend(val_bytes)
        pad = (4 - (length % 4)) % 4
        if pad:
            data_buf.extend(b"\x00" * pad)

        index_by_key[key_id] = (key_id, val_id, offset, length)

    index_offset = len(data_buf)
    sorted_entries = sorted(index_by_key.values(), key=lambda item: item[0])

    out_buf = bytearray(data_buf)
    for key_id, val_id, offset, length in sorted_entries:
        out_buf.extend(struct.pack(">IIII", key_id, val_id, offset, length))
    out_buf.extend(struct.pack(">I", index_offset))

    lmo_path.parent.mkdir(parents=True, exist_ok=True)
    lmo_path.write_bytes(bytes(out_buf))
    return len(sorted_entries)


def read_lmo(lmo_path: Path) -> dict[int, str]:
    """Read a binary .lmo catalog back into a {key_id: msgstr} mapping."""
    raw = lmo_path.read_bytes()
    total = len(raw)
    if total < 4:
        raise ValueError(f"Invalid .lmo file (too short): {lmo_path}")

    (index_offset,) = struct.unpack(">I", raw[-4:])
    index_end = total - 4
    if index_offset > index_end or (index_end - index_offset) % 16 != 0:
        raise ValueError(
            f"Invalid .lmo index bounds in {lmo_path}: "
            f"index_offset={index_offset}, index_end={index_end}"
        )

    result: dict[int, str] = {}
    for pos in range(index_offset, index_end, 16):
        key_id, _val_id, offset, length = struct.unpack(">IIII", raw[pos : pos + 16])
        if offset + length > index_offset:
            raise ValueError(
                f"Invalid .lmo entry bounds in {lmo_path}: "
                f"offset={offset}, length={length}, index_offset={index_offset}"
            )
        result[key_id] = raw[offset : offset + length].decode("utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(f"Usage: {sys.argv[0]} <input.po> <output.lmo>", file=sys.stderr)
        return 2
    po_path = Path(args[0])
    lmo_path = Path(args[1])
    if not po_path.is_file():
        print(f"ERROR: Input .po file not found: {po_path}", file=sys.stderr)
        return 1
    count = compile_po_to_lmo(po_path, lmo_path)
    print(f"Compiled {count} entries: {po_path} -> {lmo_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
