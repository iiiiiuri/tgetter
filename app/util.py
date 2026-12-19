from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import quote, unquote

HASH_RE = re.compile(r"btih:([a-fA-F0-9]{40}|[a-zA-Z2-7]{32})", re.IGNORECASE)
TR_RE = re.compile(r"[?&]tr=([^&]+)", re.IGNORECASE)
SIZE_RE = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*([KMGTPE]i?B)?\s*$", re.IGNORECASE)

TRACKERS = [
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.stealth.si:80/announce",
    "udp://tracker.torrent.eu.org:451/announce",
    "udp://exodus.desync.com:6969/announce",
    "udp://open.demonii.com:1337/announce",
    "udp://tracker.dler.org:6969/announce",
    "udp://explodie.org:6969/announce",
    "udp://tracker.tiny-vps.com:6969/announce",
    "udp://tracker.moeking.me:6969/announce",
    "http://tracker.openbittorrent.com:80/announce",
    "udp://p4p.arenabg.com:1337/announce",
]


def extract_hash(magnet: str | None, fallback: str | None = None) -> str | None:
    if magnet:
        match = HASH_RE.search(magnet)
        if match:
            return match.group(1).lower()
    if fallback:
        cleaned = fallback.strip().lower()
        if cleaned:
            return cleaned
    return None


def magnet_trackers(magnet: str | None) -> list[str]:
    if not magnet:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for raw in TR_RE.findall(magnet):
        tracker = unquote(raw)
        key = tracker.lower()
        if key not in seen:
            seen.add(key)
            found.append(tracker)
    return found


def as_int(value: object) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def enrich_magnet(
    magnet: str | None,
    info_hash: str | None,
    name: str = "",
    extra_trackers: list[str] | None = None,
) -> str:
    digest = extract_hash(magnet, info_hash)
    if not digest:
        return magnet or ""
    trackers: list[str] = []
    seen: set[str] = set()
    for tracker in magnet_trackers(magnet) + list(extra_trackers or []) + TRACKERS:
        key = tracker.lower()
        if key in seen:
            continue
        seen.add(key)
        trackers.append(tracker)
    encoded = quote(name or digest, safe="")
    tail = "".join(f"&tr={quote(tracker, safe='')}" for tracker in trackers)
    return f"magnet:?xt=urn:btih:{digest}&dn={encoded}{tail}"


def build_magnet(info_hash: str, name: str, existing: str | None = None) -> str:
    return enrich_magnet(existing, info_hash, name)


def parse_iso(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).isoformat()
    except ValueError:
        return value


def parse_size(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", ".")
    if not text:
        return 0
    if text.isdigit():
        return int(text)
    match = SIZE_RE.match(text)
    if not match:
        return 0
    amount = float(match.group(1))
    unit = (match.group(2) or "B").upper()
    factor = {
        "B": 1,
        "KB": 1000,
        "KIB": 1024,
        "MB": 1000**2,
        "MIB": 1024**2,
        "GB": 1000**3,
        "GIB": 1024**3,
        "TB": 1000**4,
        "TIB": 1024**4,
    }.get(unit, 1)
    return int(amount * factor)


def unix_to_iso(value: object) -> str | None:
    try:
        stamp = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if stamp > 10_000_000_000:
        stamp //= 1000
    try:
        return datetime.fromtimestamp(stamp).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', " ", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:180] or "download"


def display_query(value: str) -> str:
    return unquote(value).strip()
