from __future__ import annotations

import time
from typing import Any

import httpx

from app import CATEGORIES, KNABEN_API
from app.schemas import SearchHit, SearchResponse
from app.util import build_magnet, extract_hash, parse_iso

_CACHE: dict[str, tuple[float, SearchResponse]] = {}
_CACHE_TTL = 40.0

_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": "Tgetter/1.0 (Knaben client)",
}


def category_ids(category: str) -> list[int]:
    for item in CATEGORIES:
        if item["id"] == category:
            ids = item["ids"]
            return list(ids) if isinstance(ids, list) else []
    return []


def _to_hit(raw: dict[str, Any]) -> SearchHit | None:
    title = (raw.get("title") or "").strip()
    if not title:
        return None
    magnet = raw.get("magnetUrl") or None
    torrent_url = raw.get("link") or None
    info_hash = extract_hash(magnet, raw.get("hash"))
    if info_hash and not magnet:
        magnet = build_magnet(info_hash, title)
    if not magnet and not torrent_url:
        return None
    return SearchHit(
        id=str(raw.get("id") or info_hash or title),
        title=title,
        magnet=magnet,
        torrent_url=torrent_url,
        info_hash=info_hash,
        size=int(raw.get("bytes") or 0),
        seeders=int(raw.get("seeders") or 0),
        leechers=int(raw.get("peers") or 0),
        tracker=str(raw.get("tracker") or raw.get("cachedOrigin") or "Knaben"),
        category=str(raw.get("category") or ""),
        date=parse_iso(raw.get("date")),
        last_seen=parse_iso(raw.get("lastSeen")),
        details=raw.get("details"),
        origin=raw.get("cachedOrigin"),
        grabs=raw.get("grabs"),
    )


async def search_knaben(
    client: httpx.AsyncClient,
    query: str,
    *,
    category: str = "all",
    offset: int = 0,
    size: int = 50,
    hide_xxx: bool = True,
    hide_unsafe: bool = True,
    search_type: str = "80%",
    recent_only: bool = False,
) -> SearchResponse:
    size = max(1, min(size, 300))
    offset = max(0, offset)
    query = query.strip()
    cache_key = "|".join(
        [
            query.lower(),
            category,
            str(offset),
            str(size),
            str(hide_xxx),
            str(hide_unsafe),
            search_type,
            str(recent_only),
        ]
    )
    cached = _CACHE.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return cached[1]

    body: dict[str, Any] = {
        "search_type": search_type or "80%",
        "search_field": "title",
        "query": query,
        "order_by": "seeders",
        "order_direction": "desc",
        "from": offset,
        "size": size,
        "hide_unsafe": hide_unsafe,
        "hide_xxx": hide_xxx,
    }
    ids = category_ids(category)
    if ids:
        body["categories"] = ids
    if recent_only:
        body["seconds_since_last_seen"] = 60 * 60 * 24 * 7

    response = await client.post(KNABEN_API, json=body, headers=_HEADERS)
    response.raise_for_status()
    payload = response.json()
    hits: list[SearchHit] = []
    seen: set[str] = set()
    for raw in payload.get("hits") or []:
        hit = _to_hit(raw)
        if hit is None:
            continue
        dedupe = hit.info_hash or hit.id
        if dedupe in seen:
            continue
        seen.add(dedupe)
        hits.append(hit)

    total_info = payload.get("total") or {}
    result = SearchResponse(
        query=query,
        total=int(total_info.get("value") or len(hits)),
        total_relation=str(total_info.get("relation") or "eq"),
        **{"from": offset},
        size=size,
        hits=hits,
    )
    _CACHE[cache_key] = (time.monotonic() + _CACHE_TTL, result)
    return result
