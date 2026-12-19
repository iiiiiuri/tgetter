from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable
from typing import Any

import httpx

from app import SEARCH_SOURCES
from app.knaben import search_knaben
from app.posters import attach_posters
from app.providers import search_nyaa, search_piratebay, search_torrents_csv, search_yts
from app.schemas import SearchHit, SearchResponse
from app.util import enrich_magnet, magnet_trackers

_CACHE: dict[str, tuple[float, SearchResponse]] = {}
_CACHE_TTL = 45.0

SOURCE_LABELS = {item["id"]: item["label"] for item in SEARCH_SOURCES}


def _enabled(settings: dict[str, Any], key: str) -> bool:
    sources = settings.get("sources") or {}
    return bool(sources.get(key, True))


def _join_trackers(*labels: str) -> str:
    names: list[str] = []
    for label in labels:
        for part in label.split(" · "):
            part = part.strip()
            if part and part not in names:
                names.append(part)
    return " · ".join(names)


def _merge_hits(groups: list[list[SearchHit]]) -> list[SearchHit]:
    by_hash: dict[str, SearchHit] = {}
    extras: list[SearchHit] = []
    for group in groups:
        for hit in group:
            key = (hit.info_hash or "").lower()
            if not key:
                extras.append(hit)
                continue
            current = by_hash.get(key)
            if current is None:
                hit.magnet = enrich_magnet(hit.magnet, key, hit.title)
                by_hash[key] = hit
                continue
            winner, other = (hit, current) if hit.seeders > current.seeders else (current, hit)
            winner.magnet = enrich_magnet(
                winner.magnet,
                key,
                winner.title,
                extra_trackers=magnet_trackers(other.magnet),
            )
            winner.seeders = max(current.seeders, hit.seeders)
            winner.leechers = max(current.leechers, hit.leechers)
            if not winner.size and other.size:
                winner.size = other.size
            if not winner.image and other.image:
                winner.image = other.image
            winner.tracker = _join_trackers(winner.tracker, other.tracker)
            by_hash[key] = winner
    merged = list(by_hash.values()) + extras
    merged.sort(key=lambda item: (item.seeders, item.size), reverse=True)
    return merged


async def search_all(
    client: httpx.AsyncClient,
    query: str,
    *,
    category: str = "all",
    offset: int = 0,
    size: int = 40,
    settings: dict[str, Any] | None = None,
    recent_only: bool = False,
) -> SearchResponse:
    data = settings or {}
    defaults = data.get("defaults") or {}
    size = max(1, min(size, 150))
    offset = max(0, offset)
    query = query.strip()
    enabled = tuple(key for key in SOURCE_LABELS if _enabled(data, key))
    cache_key = "|".join(
        [
            query.lower(),
            category,
            str(recent_only),
            str(defaults.get("hide_xxx", True)),
            str(defaults.get("hide_unsafe", True)),
            ",".join(enabled),
        ]
    )
    cached = _CACHE.get(cache_key)
    if cached and cached[0] > time.monotonic():
        full = cached[1]
        hits = full.hits[offset : offset + size]
        return full.model_copy(update={"hits": hits, "from_offset": offset, "size": size})

    jobs: list[tuple[str, Awaitable[list[SearchHit] | SearchResponse]]] = []
    if _enabled(data, "knaben"):
        jobs.append(
            (
                "knaben",
                search_knaben(
                    client,
                    query,
                    category=category,
                    offset=0,
                    size=80,
                    hide_xxx=bool(defaults.get("hide_xxx", True)),
                    hide_unsafe=bool(defaults.get("hide_unsafe", True)),
                    search_type=str(defaults.get("search_type") or "80%"),
                    recent_only=recent_only,
                ),
            )
        )
    if _enabled(data, "piratebay"):
        jobs.append(("piratebay", search_piratebay(client, query, category)))
    if _enabled(data, "yts"):
        jobs.append(("yts", search_yts(client, query, category)))
    if _enabled(data, "nyaa"):
        jobs.append(("nyaa", search_nyaa(client, query, category)))
    if _enabled(data, "torrentscsv"):
        jobs.append(("torrentscsv", search_torrents_csv(client, query, category)))

    if not jobs:
        raise RuntimeError("Nenhuma fonte de busca está ligada.")

    raw_results = await asyncio.gather(*(job for _, job in jobs), return_exceptions=True)
    groups: list[list[SearchHit]] = []
    used: list[str] = []
    errors: list[str] = []
    for (name, _), result in zip(jobs, raw_results, strict=True):
        if isinstance(result, Exception):
            errors.append(f"{SOURCE_LABELS[name]}: {result}")
            continue
        if isinstance(result, SearchResponse):
            groups.append(result.hits)
        else:
            groups.append(result)
        used.append(SOURCE_LABELS[name])

    if not groups:
        detail = "; ".join(errors) or "nenhuma fonte respondeu"
        raise RuntimeError(detail)

    merged = _merge_hits(groups)
    await attach_posters(client, merged, category)
    full = SearchResponse(
        query=query,
        total=len(merged),
        total_relation="eq",
        from_offset=0,
        size=len(merged),
        hits=merged,
        used_sources=used,
    )
    _CACHE[cache_key] = (time.monotonic() + _CACHE_TTL, full)
    sliced = merged[offset : offset + size]
    return full.model_copy(update={"hits": sliced, "from_offset": offset, "size": size})
