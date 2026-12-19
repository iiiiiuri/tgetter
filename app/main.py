from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import CATEGORIES, SEARCH_SOURCES, STATIC_DIR, TEMPLATES_DIR, __version__
from app.config import load_settings, public_settings, save_settings
from app.posters import fetch_cover_bytes, remember
from app.qbit import (
    QbitError,
    add_torrent,
    apply_hdd_profile,
    delete_torrent,
    list_torrents,
    pause_torrent,
    resume_torrent,
    status as qbit_status,
    test_connection,
)
from app.schemas import SendRequest, SettingsUpdate
from app.search import search_all
from app.util import enrich_magnet, extract_hash

http_client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global http_client
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(22.0, connect=8.0),
        follow_redirects=True,
    )
    yield
    await http_client.aclose()
    http_client = None


app = FastAPI(title="Tgetter", version=__version__, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@app.get("/sw.js")
async def service_worker() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="text/javascript",
        headers={
            "Cache-Control": "no-cache",
            "Service-Worker-Allowed": "/",
        },
    )


def _http() -> httpx.AsyncClient:
    if http_client is None:
        raise HTTPException(503, "Cliente HTTP ainda não está pronto.")
    return http_client


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {"title": "Tgetter"})


@app.get("/api/meta")
async def meta() -> dict[str, Any]:
    return {
        "categories": CATEGORIES,
        "layouts": ["Original", "Subfolder", "NoSubfolder"],
        "source": {"name": "Knaben + fontes públicas", "url": "https://knaben.org"},
        "sources": SEARCH_SOURCES,
    }


@app.get("/api/cover")
async def api_cover(
    u: str = "",
    title: str = "",
    kind: str = "all",
    h: str = "",
) -> Response:
    try:
        body, ctype = await fetch_cover_bytes(
            _http(),
            url=u,
            title=title,
            kind=kind,
            info_hash=h,
        )
    except Exception as exc:
        raise HTTPException(404, "capa indisponível") from exc
    return Response(
        content=body,
        media_type=ctype,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/api/settings")
async def get_settings() -> dict[str, Any]:
    return public_settings()


@app.put("/api/settings")
async def put_settings(payload: SettingsUpdate) -> dict[str, Any]:
    current = load_settings()
    incoming = payload.model_dump(exclude_none=True)
    if "qbit" in incoming:
        password = incoming["qbit"].get("password")
        if password in {None, "", "••••••••"}:
            incoming["qbit"].pop("password", None)
            incoming["qbit"]["password"] = current["qbit"].get("password", "")
    saved = save_settings(incoming)
    if incoming.get("defaults", {}).get("hdd_mode") or incoming.get("defaults", {}).get(
        "ssd_staging"
    ):
        try:
            apply_hdd_profile()
        except QbitError:
            pass
    return public_settings(saved)


@app.get("/api/search")
async def search(
    q: str = Query(..., min_length=2, max_length=200),
    category: str = "all",
    offset: int = Query(0, ge=0),
    size: int = Query(40, ge=1, le=150),
    recent: bool = False,
) -> dict[str, Any]:
    settings = load_settings()
    try:
        result = await search_all(
            _http(),
            q,
            category=category,
            offset=offset,
            size=size,
            settings=settings,
            recent_only=recent,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Busca não respondeu: {exc}") from exc
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    return result.model_dump(by_alias=True)


@app.get("/api/qbit/status")
async def api_qbit_status() -> dict[str, Any]:
    try:
        return qbit_status()
    except QbitError as exc:
        return {"ok": False, "error": str(exc)}


@app.post("/api/qbit/hdd-profile")
async def api_hdd_profile() -> dict[str, Any]:
    save_settings({"defaults": {"hdd_mode": True, "sequential": True}})
    try:
        return apply_hdd_profile()
    except QbitError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/qbit/test")
async def api_qbit_test(payload: SettingsUpdate | None = None) -> dict[str, Any]:
    settings = load_settings()
    if payload and payload.qbit:
        qbit = payload.qbit.model_dump(exclude_none=True)
        password = qbit.get("password")
        if password in {None, "", "••••••••"}:
            qbit["password"] = settings["qbit"].get("password", "")
        settings = {**settings, "qbit": {**settings["qbit"], **qbit}}
    try:
        return test_connection(settings)
    except QbitError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/qbit/torrents")
async def api_qbit_torrents() -> dict[str, Any]:
    try:
        return {"items": list_torrents()}
    except QbitError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/qbit/torrents/{info_hash}/pause")
async def api_pause(info_hash: str) -> dict[str, bool]:
    try:
        pause_torrent(info_hash)
    except QbitError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


@app.post("/api/qbit/torrents/{info_hash}/resume")
async def api_resume(info_hash: str) -> dict[str, bool]:
    try:
        resume_torrent(info_hash)
    except QbitError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


@app.delete("/api/qbit/torrents/{info_hash}")
async def api_delete(info_hash: str, delete_files: bool = False) -> dict[str, bool]:
    try:
        delete_torrent(info_hash, delete_files=delete_files)
    except QbitError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


@app.post("/api/send")
async def send_to_qbit(payload: SendRequest) -> dict[str, Any]:
    title = payload.torrent_name.strip() or payload.title.strip()
    info_hash = extract_hash(payload.magnet, payload.info_hash)
    urls = ""
    if payload.magnet and payload.magnet.startswith("magnet:"):
        urls = enrich_magnet(payload.magnet, info_hash, title)
    elif info_hash:
        urls = enrich_magnet(payload.magnet, info_hash, title or info_hash)
    elif payload.torrent_url:
        urls = payload.torrent_url
    else:
        raise HTTPException(400, "Esse resultado não tem magnet nem arquivo torrent.")

    if info_hash or title:
        remember(payload.image, info_hash=info_hash, title=title)

    if payload.save_path.strip():
        current = load_settings()
        save_settings({"defaults": {**current["defaults"], "save_path": payload.save_path.strip()}})

    try:
        return await add_torrent(
            urls=urls,
            save_path=payload.save_path,
            torrent_name=title,
            content_name=payload.content_name,
            category=payload.category,
            tags=payload.tags,
            paused=payload.paused,
            sequential=payload.sequential,
            content_layout=payload.content_layout,
            info_hash=info_hash,
            size=payload.size,
        )
    except QbitError as exc:
        raise HTTPException(400, str(exc)) from exc
