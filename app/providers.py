from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import quote_plus

import httpx

from app.posters import normalize_image_url
from app.schemas import SearchHit
from app.util import as_int, build_magnet, extract_hash, parse_size, unix_to_iso

HEADERS = {
    "User-Agent": "Mozilla/5.0 Tgetter/1.1",
    "Accept": "application/json, application/rss+xml, text/xml, */*",
}

YTS_URLS = [
    "https://yts.gg/api/v2/list_movies.json",
    "https://yts.ag/api/v2/list_movies.json",
    "https://movies-api.accel.li/api/v2/list_movies.json",
]

TPB_CAT = {
    "all": "0",
    "movies": "200",
    "tv": "205",
    "anime": "200",
    "music": "100",
    "games": "400",
    "apps": "300",
    "books": "601",
}

NYAA_NS = {"nyaa": "https://nyaa.si/xmlns/nyaa"}


def _timeout() -> httpx.Timeout:
    return httpx.Timeout(8.0, connect=5.0)


def _hit(
    *,
    source: str,
    title: str,
    info_hash: str | None,
    magnet: str | None,
    size: int,
    seeders: int,
    leechers: int,
    category: str = "",
    date: str | None = None,
    torrent_url: str | None = None,
    details: str | None = None,
    image: str | None = None,
) -> SearchHit | None:
    title = title.strip()
    digest = extract_hash(magnet, info_hash)
    if digest and not magnet:
        magnet = build_magnet(digest, title)
    if not title or (not magnet and not torrent_url):
        return None
    return SearchHit(
        id=f"{source}:{digest or title}",
        title=title,
        magnet=magnet,
        torrent_url=torrent_url,
        info_hash=digest,
        size=size,
        seeders=max(seeders, 0),
        leechers=max(leechers, 0),
        tracker=source,
        category=category,
        date=date,
        last_seen=date,
        details=details,
        origin=source,
        image=image,
    )


async def search_piratebay(
    client: httpx.AsyncClient, query: str, category: str
) -> list[SearchHit]:
    cat = TPB_CAT.get(category, "0")
    url = f"https://apibay.org/q.php?q={quote_plus(query)}&cat={cat}"
    response = await client.get(url, headers=HEADERS, timeout=_timeout())
    response.raise_for_status()
    payload = response.json()
    hits: list[SearchHit] = []
    if not isinstance(payload, list):
        return hits
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        if str(raw.get("id") or "") == "0":
            continue
        name = str(raw.get("name") or "")
        digest = str(raw.get("info_hash") or "")
        hit = _hit(
            source="The Pirate Bay",
            title=name,
            info_hash=digest,
            magnet=None,
            size=parse_size(raw.get("size")),
            seeders=as_int(raw.get("seeders")),
            leechers=as_int(raw.get("leechers")),
            category=str(raw.get("category") or ""),
            date=unix_to_iso(raw.get("added")),
            details=f"https://thepiratebay.org/description.php?id={raw.get('id')}",
        )
        if hit:
            hits.append(hit)
    return hits


async def search_yts(client: httpx.AsyncClient, query: str, category: str) -> list[SearchHit]:
    if category not in {"all", "movies"}:
        return []
    params = {
        "query_term": query,
        "limit": 20,
        "sort_by": "seeds",
        "order_by": "desc",
    }
    payload: dict[str, Any] | None = None
    last_error: Exception | None = None
    for url in YTS_URLS:
        try:
            response = await client.get(url, params=params, headers=HEADERS, timeout=_timeout())
            response.raise_for_status()
            payload = response.json()
            if payload:
                break
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            continue
    if payload is None:
        if last_error:
            raise last_error
        return []
    movies = ((payload.get("data") or {}).get("movies")) or []
    hits: list[SearchHit] = []
    for movie in movies:
        title = str(movie.get("title") or "").strip()
        year = str(movie.get("year") or "").strip()
        base = f"{title} ({year})" if year and year not in title else title
        for torrent in movie.get("torrents") or []:
            quality = torrent.get("quality") or ""
            kind = torrent.get("type") or ""
            label = " ".join(part for part in (base, quality, kind.upper()) if part)
            digest = str(torrent.get("hash") or "")
            hit = _hit(
                source="YTS",
                title=label,
                info_hash=digest,
                magnet=None,
                size=parse_size(torrent.get("size_bytes") or torrent.get("size")),
                seeders=as_int(torrent.get("seeds")),
                leechers=as_int(torrent.get("peers")),
                category="Movies",
                details=movie.get("url"),
                image=normalize_image_url(
                    movie.get("medium_cover_image") or movie.get("small_cover_image")
                ),
            )
            if hit:
                hits.append(hit)
    return hits


async def search_nyaa(client: httpx.AsyncClient, query: str, category: str) -> list[SearchHit]:
    if category not in {"all", "anime", "tv"}:
        return []
    cat = "1_0" if category == "anime" else "0_0"
    url = f"https://nyaa.si/?page=rss&q={quote_plus(query)}&c={cat}&f=0"
    response = await client.get(url, headers=HEADERS, timeout=_timeout())
    response.raise_for_status()
    root = ET.fromstring(response.text)
    hits: list[SearchHit] = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        digest = (item.findtext("nyaa:infoHash", default="", namespaces=NYAA_NS) or "").strip()
        seeders = parse_size(item.findtext("nyaa:seeders", default="0", namespaces=NYAA_NS))
        leechers = parse_size(item.findtext("nyaa:leechers", default="0", namespaces=NYAA_NS))
        size = parse_size(item.findtext("nyaa:size", default="0", namespaces=NYAA_NS))
        link = (item.findtext("link") or "").strip() or None
        hit = _hit(
            source="Nyaa",
            title=title,
            info_hash=digest,
            magnet=None,
            size=size,
            seeders=as_int(seeders),
            leechers=as_int(leechers),
            category=item.findtext("nyaa:category", default="", namespaces=NYAA_NS) or "",
            date=item.findtext("pubDate"),
            torrent_url=None if digest else link,
            details=item.findtext("guid") or link,
        )
        if hit:
            hits.append(hit)
    return hits


async def search_torrents_csv(
    client: httpx.AsyncClient, query: str, category: str
) -> list[SearchHit]:
    if category in {"anime"}:
        return []
    url = "https://torrents-csv.com/service/search"
    response = await client.get(
        url,
        params={"q": query, "size": 50},
        headers=HEADERS,
        timeout=_timeout(),
    )
    response.raise_for_status()
    payload = response.json()
    hits: list[SearchHit] = []
    for raw in payload.get("torrents") or []:
        hit = _hit(
            source="Torrents CSV",
            title=str(raw.get("name") or ""),
            info_hash=str(raw.get("infohash") or ""),
            magnet=None,
            size=parse_size(raw.get("size_bytes")),
            seeders=as_int(raw.get("seeders")),
            leechers=as_int(raw.get("leechers")),
            date=unix_to_iso(raw.get("created_unix") or raw.get("scraped_date")),
        )
        if hit:
            hits.append(hit)
    return hits
