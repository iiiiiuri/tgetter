from __future__ import annotations

import asyncio
import html
import json
import re
from threading import Lock
from typing import Any
from urllib.parse import quote_plus, urlparse

import httpx

from app import DATA_DIR

_LOCK = Lock()
_MEMORY: dict[str, str] = {}
_PATH = DATA_DIR / "posters.json"
_MAX = 2500

_JUNK = re.compile(
    r"""
    \b(
        2160p|1080p|720p|480p|4k|uhd|hdr10\+?|hdr|dv|do?vi|
        bluray|blu-ray|webrip|web-?dl|brrip|bdrip|hdtv|dvdrip|remux|proper|repack|
        x264|x265|h\.?264|h\.?265|hevc|av1|xvid|aac|ac3|dts(?:-hd)?|truehd|atmos|opus|
        10bit|8bit|6ch|5\.1|7\.1|multi|dual|audio|dublado|legendado|pt-?br|brazilian|
        yify|yts|rarbg|sparks|ntb|eztv|ettv|imax|extended|hybrid|complete|completo|
        temporada|season|episodio|episode|www
    )\b
    """,
    re.I | re.X,
)
_EPISODE = re.compile(r"\b(?:s\d{1,2}e\d{1,3}|e(?:p(?:isode)?)?[\s.]?\d{1,4}|\[\d{1,4}\])\b", re.I)
_YEAR = re.compile(r"(?:(?:19|20)\d{2})")
_NON_WORD = re.compile(r"[^a-z0-9áéíóúâêôãõçüàèìòùñ]+", re.I)

HEADERS = {"User-Agent": "Mozilla/5.0 Tgetter/1.1", "Accept": "application/json"}
IMAGE_HEADERS = {
    "User-Agent": "Mozilla/5.0 Tgetter/1.1",
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
}
_BYTES: dict[str, tuple[bytes, str]] = {}
_INFLIGHT: dict[str, asyncio.Future] = {}
_FETCH_LOCK = asyncio.Lock()
_ALLOWED_HOSTS = {
    "img.yts.gg",
    "yts.gg",
    "yts.mx",
    "yts.ag",
    "yts.lt",
    "static.tvmaze.com",
    "cdn.myanimelist.net",
    "covers.openlibrary.org",
    "images.metahub.space",
    "image.tmdb.org",
}


def poster_key(title: str) -> str:
    text = html.unescape(title or "").lower()
    text = re.sub(r"\bwww\.\S+", " ", text)
    text = _EPISODE.sub(" ", text)
    text = _JUNK.sub(" ", text)
    text = _NON_WORD.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    year_match = _YEAR.search(text)
    year = year_match.group(0) if year_match else ""
    head = text.split(year, 1)[0].strip() if year else text
    words = [word for word in head.split() if len(word) > 2]
    latin = [word for word in words if re.search(r"[a-z]", word)]
    if latin:
        words = latin
    name = " ".join(words).strip()
    if year:
        return f"{name} {year}".strip()[:90]
    return name[:90]


def guess_kind(title: str, category: str = "", search_category: str = "") -> str:
    if search_category in {"movies", "tv", "anime", "music", "games", "apps", "books"}:
        blob = f"{category} {title}".lower()
        if search_category == "movies" and re.search(r"s\d{1,2}e\d{1,3}|temporada", blob):
            return "tv"
        return search_category
    blob = f"{category} {title}".lower()
    if "anime" in blob or "nyaa" in blob:
        return "anime"
    if re.search(r"s\d{1,2}e\d{1,3}|temporada|\btv\b|series|série|season", blob):
        return "tv"
    if re.search(r"\b(flac|mp3|album|discography|ost|soundtrack|vinil)\b", blob):
        return "music"
    if re.search(r"\b(pdf|epub|mobi|ebook|livro|magazine)\b", blob):
        return "books"
    if re.search(r"\b(nsw|ps[45]|xbox|roms?|gog|steam|nintendo)\b", blob):
        return "games"
    if re.search(r"\b(apk|windows|macos|linux|iso|android)\b", blob):
        return "apps"
    if re.search(r"\b(movie|filme|2160p|1080p|720p|480p|bluray|webrip|yify|yts|dublado)\b", blob):
        return "movies"
    return "all"


def normalize_image_url(url: str | None) -> str | None:
    if not url:
        return None
    text = str(url).strip()
    if not text.startswith(("http://", "https://")):
        return None
    text = text.replace("http://", "https://", 1)
    text = text.replace("://yts.mx/", "://img.yts.gg/")
    text = text.replace("://yts.lt/", "://img.yts.gg/")
    text = text.replace("://yts.ag/", "://img.yts.gg/")
    text = text.replace("://yts.gg/assets/", "://img.yts.gg/assets/")
    return text


def is_allowed_image_url(url: str | None) -> bool:
    parsed = urlparse(url or "")
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host in _ALLOWED_HOSTS:
        return True
    return host.endswith((".mzstatic.com", ".media-amazon.com", ".metahub.space"))


async def download_image(client: httpx.AsyncClient, url: str) -> tuple[bytes, str]:
    url = normalize_image_url(url) or ""
    if not is_allowed_image_url(url):
        raise ValueError("host not allowed")
    cached = _BYTES.get(url)
    if cached:
        return cached
    async with _FETCH_LOCK:
        cached = _BYTES.get(url)
        if cached:
            return cached
        inflight = _INFLIGHT.get(url)
        if inflight is None:
            inflight = asyncio.get_running_loop().create_future()
            _INFLIGHT[url] = inflight
            owner = True
        else:
            owner = False
    if not owner:
        return await inflight
    try:
        response = await client.get(
            url,
            headers=IMAGE_HEADERS,
            timeout=httpx.Timeout(8.0, connect=4.0),
        )
        final = str(response.url)
        if not is_allowed_image_url(final):
            raise ValueError("redirect host not allowed")
        response.raise_for_status()
        ctype = (response.headers.get("content-type") or "image/jpeg").split(";")[0].strip().lower()
        if not ctype.startswith("image/"):
            raise ValueError("not an image")
        data = response.content
        if len(data) < 80 or len(data) > 800_000:
            raise ValueError("bad image size")
        _BYTES[url] = (data, ctype)
        while len(_BYTES) > 120:
            _BYTES.pop(next(iter(_BYTES)))
        inflight.set_result((data, ctype))
        return data, ctype
    except Exception as exc:
        if not inflight.done():
            inflight.set_exception(exc)
        raise
    finally:
        _INFLIGHT.pop(url, None)


async def resolve_cover(
    client: httpx.AsyncClient,
    *,
    url: str = "",
    title: str = "",
    kind: str = "all",
    info_hash: str = "",
) -> str | None:
    cached = poster_for(info_hash=info_hash or None, title=title)
    if is_allowed_image_url(cached):
        return cached
    direct = normalize_image_url(url)
    if is_allowed_image_url(direct):
        remember(direct, info_hash=info_hash or None, title=title)
        return direct
    found = normalize_image_url(await _lookup(client, title, kind or guess_kind(title)))
    if is_allowed_image_url(found):
        remember(found, info_hash=info_hash or None, title=title)
        return found
    return None


async def fetch_cover_bytes(
    client: httpx.AsyncClient,
    *,
    url: str = "",
    title: str = "",
    kind: str = "all",
    info_hash: str = "",
) -> tuple[bytes, str]:
    seen: set[str] = set()

    async def try_url(candidate: str | None) -> tuple[bytes, str] | None:
        candidate = normalize_image_url(candidate)
        if not candidate or candidate in seen or not is_allowed_image_url(candidate):
            return None
        seen.add(candidate)
        try:
            data = await download_image(client, candidate)
        except Exception:  # noqa: BLE001
            return None
        remember(candidate, info_hash=info_hash or None, title=title)
        return data

    cached = poster_for(info_hash=info_hash or None, title=title)
    got = await try_url(cached)
    if got:
        return got
    got = await try_url(url)
    if got:
        return got
    found = await _lookup(client, title, kind or guess_kind(title))
    got = await try_url(found)
    if got:
        return got
    raise ValueError("cover not found")


def _load() -> dict[str, str]:
    if _MEMORY:
        return _MEMORY
    if not _PATH.exists():
        return _MEMORY
    try:
        raw = json.loads(_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _MEMORY
    if isinstance(raw, dict):
        for key, value in raw.items():
            if isinstance(key, str) and isinstance(value, str) and value:
                _MEMORY[key] = value
    return _MEMORY


def _save() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    while len(_MEMORY) > _MAX:
        _MEMORY.pop(next(iter(_MEMORY)))
    _PATH.write_text(json.dumps(_MEMORY, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


def remember(
    image: str | None,
    *,
    info_hash: str | None = None,
    title: str = "",
    persist: bool = True,
) -> None:
    url = normalize_image_url(image)
    if not is_allowed_image_url(url):
        return
    with _LOCK:
        _load()
        if info_hash:
            _MEMORY[f"h:{(info_hash or '').lower()}"] = url
        key = poster_key(title)
        if key:
            _MEMORY[f"t:{key}"] = url
        if persist:
            _save()


def poster_for(*, info_hash: str | None = None, title: str = "") -> str | None:
    with _LOCK:
        data = _load()
        if info_hash:
            found = data.get(f"h:{info_hash.lower()}")
            if found:
                return found
        key = poster_key(title)
        if key:
            return data.get(f"t:{key}")
    return None


def spread_images(hits: list[Any]) -> None:
    by_key: dict[str, str] = {}
    for hit in hits:
        image = normalize_image_url(getattr(hit, "image", None))
        if image:
            hit.image = image
            key = poster_key(hit.title)
            if key:
                by_key.setdefault(key, image)
            if hit.info_hash:
                remember(image, info_hash=hit.info_hash, title=hit.title, persist=False)
    for hit in hits:
        if getattr(hit, "image", None):
            continue
        cached = poster_for(info_hash=hit.info_hash, title=hit.title)
        if cached:
            hit.image = cached
            continue
        key = poster_key(hit.title)
        if key and key in by_key:
            hit.image = by_key[key]
            remember(hit.image, info_hash=hit.info_hash, title=hit.title, persist=False)
    with _LOCK:
        _save()


def _timeout() -> httpx.Timeout:
    return httpx.Timeout(4.5, connect=3.0)


def _best_named(query: str, candidates: list[tuple[str, str]]) -> str | None:
    want = poster_key(query)
    if not want:
        return None
    ranked: list[tuple[int, str]] = []
    for name, image in candidates:
        key = poster_key(name)
        if not key or not image:
            continue
        if key == want or want in key or key in want:
            ranked.append((abs(len(key) - len(want)), image))
    if not ranked:
        return None
    ranked.sort(key=lambda item: item[0])
    return ranked[0][1]


async def _itunes(client: httpx.AsyncClient, query: str, entity: str) -> str | None:
    url = (
        "https://itunes.apple.com/search"
        f"?term={quote_plus(query)}&country=BR&entity={entity}&limit=5"
    )
    response = await client.get(url, headers=HEADERS, timeout=_timeout())
    response.raise_for_status()
    rows = (response.json() or {}).get("results") or []
    candidates: list[tuple[str, str]] = []
    for row in rows:
        art = row.get("artworkUrl100") or row.get("artworkUrl60")
        if isinstance(art, str) and art:
            art = re.sub(r"\d+x\d+bb", "200x200bb", art)
        name = str(row.get("trackName") or row.get("collectionName") or row.get("artistName") or "")
        if art:
            candidates.append((name, art))
    return _best_named(query, candidates)


async def _tvmaze(client: httpx.AsyncClient, query: str) -> str | None:
    url = f"https://api.tvmaze.com/search/shows?q={quote_plus(query)}"
    response = await client.get(url, headers=HEADERS, timeout=_timeout())
    response.raise_for_status()
    payload = response.json() or []
    candidates: list[tuple[str, str]] = []
    for row in payload[:5]:
        show = row.get("show") or {}
        image = ((show.get("image") or {}).get("medium")) or ((show.get("image") or {}).get("original"))
        name = str(show.get("name") or "")
        if image:
            candidates.append((name, image))
    return _best_named(query, candidates)


async def _jikan(client: httpx.AsyncClient, query: str) -> str | None:
    url = f"https://api.jikan.moe/v4/anime?q={quote_plus(query)}&limit=3"
    response = await client.get(url, headers=HEADERS, timeout=_timeout())
    response.raise_for_status()
    rows = ((response.json() or {}).get("data")) or []
    candidates: list[tuple[str, str]] = []
    for row in rows:
        images = ((row.get("images") or {}).get("jpg") or {})
        image = images.get("image_url") or images.get("small_image_url")
        name = str(row.get("title") or row.get("title_english") or "")
        if image:
            candidates.append((name, image))
    return _best_named(query, candidates)


async def _openlibrary(client: httpx.AsyncClient, query: str) -> str | None:
    url = f"https://openlibrary.org/search.json?title={quote_plus(query)}&limit=3"
    response = await client.get(url, headers=HEADERS, timeout=_timeout())
    response.raise_for_status()
    rows = (response.json() or {}).get("docs") or []
    candidates: list[tuple[str, str]] = []
    for row in rows:
        cover = row.get("cover_i")
        name = str(row.get("title") or "")
        if cover:
            candidates.append((name, f"https://covers.openlibrary.org/b/id/{cover}-M.jpg"))
    return _best_named(query, candidates)


async def _cinemeta(client: httpx.AsyncClient, query: str, catalog: str) -> str | None:
    if catalog not in {"movie", "series"}:
        return None
    url = f"https://v3-cinemeta.strem.io/catalog/{catalog}/top/search={quote_plus(query)}.json"
    response = await client.get(url, headers=HEADERS, timeout=_timeout())
    response.raise_for_status()
    metas = (response.json() or {}).get("metas") or []
    want_year = ""
    year_match = _YEAR.search(query)
    if year_match:
        want_year = year_match.group(0)
    best: tuple[int, str] | None = None
    for index, meta in enumerate(metas[:12]):
        if not isinstance(meta, dict):
            continue
        poster = meta.get("poster")
        if not isinstance(poster, str) or not poster:
            continue
        release = str(meta.get("releaseInfo") or "")
        found_year = _YEAR.search(release)
        year = found_year.group(0) if found_year else ""
        score = index
        if want_year and year == want_year and index < 5:
            score -= 8
        if best is None or score < best[0]:
            best = (score, poster)
    return best[1] if best else None


async def _lookup(client: httpx.AsyncClient, title: str, kind: str) -> str | None:
    query = poster_key(title)
    if len(query) < 3:
        return None
    try:
        if kind == "tv":
            return await _tvmaze(client, query) or await _cinemeta(client, query, "series")
        if kind == "anime":
            return await _jikan(client, query) or await _cinemeta(client, query, "series")
        if kind == "books":
            return await _openlibrary(client, query)
        if kind == "music":
            return await _itunes(client, query, "album") or await _itunes(client, query, "song")
        if kind == "movies":
            return await _cinemeta(client, query, "movie") or await _itunes(client, query, "movie")
        if kind == "all":
            return (
                await _cinemeta(client, query, "movie")
                or await _cinemeta(client, query, "series")
                or await _tvmaze(client, query)
            )
    except Exception:  # noqa: BLE001
        return None
    return None


async def attach_posters(
    client: httpx.AsyncClient,
    hits: list[Any],
    search_category: str = "all",
) -> None:
    for hit in hits:
        kind = guess_kind(hit.title, hit.category, search_category)
        hit.kind = kind
    spread_images(hits)

    jobs: list[tuple[str, Any]] = []
    seen: set[str] = set()
    for hit in hits:
        if hit.image:
            continue
        key = poster_key(hit.title)
        if len(key) < 4 or key in seen:
            continue
        seen.add(key)
        jobs.append((key, hit))
        if len(jobs) >= 8:
            break

    if not jobs:
        return

    async def one(hit: Any) -> tuple[Any, str | None]:
        image = await _lookup(client, hit.title, hit.kind or "all")
        return hit, normalize_image_url(image)

    results = await asyncio.gather(*(one(hit) for _, hit in jobs), return_exceptions=True)
    for result in results:
        if isinstance(result, Exception):
            continue
        hit, image = result
        if not image:
            continue
        hit.image = image
        remember(image, info_hash=hit.info_hash, title=hit.title, persist=False)
    spread_images(hits)
