from __future__ import annotations

import asyncio
import html
import os
import shutil
import time
from pathlib import Path, PurePosixPath
from typing import Any

from qbittorrentapi import (
    APIConnectionError,
    Client,
    Conflict409Error,
    LoginFailed,
    TorrentDictionary,
)

from app.config import load_settings
from app.posters import guess_kind, poster_for
from app.util import extract_hash, safe_filename


class QbitError(RuntimeError):
    pass


def _client_from(settings: dict | None = None) -> Client:
    data = settings or load_settings()
    qbit = data["qbit"]
    host = (qbit.get("host") or "").strip()
    if not host:
        raise QbitError("Informe o endereço do qBittorrent em Ajustes.")
    try:
        client = Client(
            host=host,
            username=qbit.get("username") or "",
            password=qbit.get("password") or "",
            VERIFY_WEBUI_CERTIFICATE=False,
            REQUESTS_ARGS={"timeout": 10},
        )
        client.auth_log_in()
    except LoginFailed as exc:
        raise QbitError("Usuário ou senha do qBittorrent inválidos.") from exc
    except APIConnectionError as exc:
        raise QbitError(
            "Não conectou no qBittorrent. Confira o WebUI e o endereço."
        ) from exc
    except Exception as exc:
        raise QbitError(f"Falha ao falar com o qBittorrent: {exc}") from exc
    return client


def status() -> dict[str, Any]:
    client = _client_from()
    version = str(client.app.version)
    prefs = client.app.preferences
    return {
        "ok": True,
        "version": version,
        "save_path": prefs.get("save_path") or "",
        "categories": sorted(client.torrents_categories().keys()),
    }


def test_connection(settings: dict | None = None) -> dict[str, Any]:
    client = _client_from(settings)
    return {
        "ok": True,
        "version": str(client.app.version),
        "save_path": client.app.preferences.get("save_path") or "",
    }


HDD_PREFS = {
    "queueing_enabled": True,
    "max_active_downloads": 1,
    "max_active_torrents": 6,
    "max_active_uploads": 2,
    "preallocate_all": True,
    "async_io_threads": 4,
    "hashing_threads": 1,
    "disk_io_type": 3,
    "disk_io_read_mode": 1,
    "disk_io_write_mode": 1,
    "file_pool_size": 32,
    "max_connec": 200,
    "max_connec_per_torrent": 50,
    "max_uploads": 8,
    "max_uploads_per_torrent": 2,
    "dont_count_slow_torrents": True,
    "slow_torrent_dl_rate_threshold": 8,
    "slow_torrent_inactive_timer": 60,
    "disk_queue_size": 64 * 1024 * 1024,
}

SSD_TEMP_QBIT = "/config/incomplete"
SSD_TEMP_HOST = ""
HDD_SAVE_ROOT = os.environ.get("TGETTER_SAVE_ROOT", "").strip()
SSD_BUDGET_GB = 10
SSD_HEADROOM = 1 * 1024 * 1024 * 1024


def _defaults(settings: dict | None = None) -> dict[str, Any]:
    return (settings or load_settings()).get("defaults") or {}


def _temp_paths(defaults: dict[str, Any]) -> tuple[str, str]:
    qbit_path = str(defaults.get("ssd_temp_path") or SSD_TEMP_QBIT).strip()
    host_path = str(defaults.get("ssd_temp_host_path") or SSD_TEMP_HOST).strip()
    return qbit_path, host_path


def _budget_bytes(defaults: dict[str, Any]) -> int:
    try:
        value = float(defaults.get("ssd_budget_gb", SSD_BUDGET_GB))
    except (TypeError, ValueError):
        value = float(SSD_BUDGET_GB)
    return max(1024 * 1024 * 1024, int(value * 1024**3))


def _on_ssd(torrent: TorrentDictionary, temp_qbit: str) -> bool:
    prefix = temp_qbit.rstrip("/")
    if not prefix:
        return False
    content = str(getattr(torrent, "content_path", "") or "").rstrip("/")
    download = str(getattr(torrent, "download_path", "") or "").rstrip("/")
    return content == prefix or content.startswith(prefix + "/") or download == prefix


def _incomplete_used(client: Client, temp_qbit: str) -> int:
    used = 0
    for torrent in client.torrents_info():
        if not _on_ssd(torrent, temp_qbit):
            continue
        size = int(torrent.size or 0)
        left = int(getattr(torrent, "amount_left", 0) or 0)
        progress = float(torrent.progress or 0)
        state = str(torrent.state or "")
        if progress >= 0.999 or state == "moving":
            used += size
        else:
            used += max(left, int(size * (1.0 - progress)))
    return used


def _host_free(host_path: str) -> int | None:
    if not host_path:
        return None
    path = Path(host_path)
    try:
        path.mkdir(parents=True, exist_ok=True)
        return int(shutil.disk_usage(path).free)
    except OSError:
        return None


def staging_download_path(
    client: Client, size: int, settings: dict | None = None
) -> str | None:
    defaults = _defaults(settings)
    if not defaults.get("ssd_staging", False):
        return None
    temp_qbit, host_path = _temp_paths(defaults)
    if not temp_qbit:
        return None
    budget = _budget_bytes(defaults)
    needed = max(0, int(size or 0))
    if needed > budget:
        return None
    used = _incomplete_used(client, temp_qbit)
    if used + needed > budget:
        return None
    free = _host_free(host_path)
    if free is not None and needed + SSD_HEADROOM > free:
        return None
    return temp_qbit


def apply_hdd_profile() -> dict[str, Any]:
    client = _client_from()
    defaults = _defaults()
    current = dict(client.app.preferences)
    payload = {key: value for key, value in HDD_PREFS.items() if key in current}
    temp_qbit, host_path = _temp_paths(defaults)
    staging = bool(defaults.get("ssd_staging", False))
    if staging:
        if host_path:
            Path(host_path).mkdir(parents=True, exist_ok=True)
        if "temp_path_enabled" in current:
            payload["temp_path_enabled"] = True
        if "temp_path" in current and temp_qbit:
            payload["temp_path"] = temp_qbit
        save = str(current.get("save_path") or "")
        if (
            HDD_SAVE_ROOT
            and "save_path" in current
            and (not save.strip() or save.startswith("/app/"))
        ):
            payload["save_path"] = HDD_SAVE_ROOT
    elif "temp_path_enabled" in current:
        payload["temp_path_enabled"] = False
    if payload:
        client.app_set_preferences(payload)
    refreshed = dict(client.app.preferences)
    sequential = 0
    for torrent in client.torrents_info():
        if float(torrent.progress or 0) >= 0.999:
            continue
        if not bool(getattr(torrent, "seq_dl", False)):
            client.torrents_toggle_sequential_download(torrent_hashes=torrent.hash)
            sequential += 1
        if not bool(getattr(torrent, "f_l_piece_prio", False)):
            client.torrents_toggle_first_last_piece_priority(torrent_hashes=torrent.hash)
    return {
        "ok": True,
        "applied": {key: refreshed.get(key) for key in payload},
        "sequential_on": sequential,
        "ssd_staging": staging,
        "ssd_temp_path": temp_qbit if staging else "",
    }


def list_torrents() -> list[dict[str, Any]]:
    client = _client_from()
    temp_qbit, _ = _temp_paths(_defaults())
    items: list[dict[str, Any]] = []
    for torrent in client.torrents_info():
        name = html.unescape(torrent.name or "")
        items.append(
            {
                "hash": torrent.hash,
                "name": name,
                "state": torrent.state,
                "progress": float(torrent.progress or 0),
                "size": int(torrent.size or 0),
                "dlspeed": int(torrent.dlspeed or 0),
                "eta": int(torrent.eta or 0),
                "save_path": torrent.save_path,
                "category": torrent.category or "",
                "num_seeds": int(getattr(torrent, "num_seeds", 0) or 0),
                "added_on": int(getattr(torrent, "added_on", 0) or 0),
                "amount_left": int(getattr(torrent, "amount_left", 0) or 0),
                "image": poster_for(info_hash=torrent.hash, title=name),
                "kind": guess_kind(name, torrent.category or ""),
                "staging": _on_ssd(torrent, temp_qbit),
            }
        )
    return items


def pause_torrent(info_hash: str) -> None:
    client = _client_from()
    if hasattr(client.torrents, "stop"):
        client.torrents.stop(torrent_hashes=info_hash)
        return
    client.torrents.pause(torrent_hashes=info_hash)


def resume_torrent(info_hash: str) -> None:
    client = _client_from()
    if hasattr(client.torrents, "start"):
        client.torrents.start(torrent_hashes=info_hash)
        return
    client.torrents.resume(torrent_hashes=info_hash)


def delete_torrent(info_hash: str, delete_files: bool = False) -> None:
    client = _client_from()
    client.torrents_delete(delete_files=delete_files, torrent_hashes=info_hash)


def _add_accepted(result: object) -> bool:
    if result is True:
        return True
    text = str(result).strip().lower().replace(" ", "").rstrip(".")
    return text in {"ok", "true", "success"}


def _find_torrent(
    client: Client, info_hash: str | None, name: str | None
) -> TorrentDictionary | None:
    if info_hash:
        found = client.torrents_info(torrent_hashes=info_hash)
        if found:
            return found[0]
    if name:
        for torrent in client.torrents_info():
            if torrent.name == name:
                return torrent
    return None


def _rename_content(client: Client, torrent_hash: str, content_name: str) -> str:
    files = client.torrents_files(torrent_hash)
    if not files:
        raise QbitError("O qBittorrent ainda não baixou os metadados do torrent.")
    wanted = safe_filename(content_name)
    paths = [item.name for item in files]
    if len(paths) == 1:
        old = paths[0]
        suffix = PurePosixPath(old).suffix
        new_path = wanted if PurePosixPath(wanted).suffix else wanted + suffix
        if old != new_path:
            client.torrents_rename_file(
                torrent_hash=torrent_hash, old_path=old, new_path=new_path
            )
        return new_path
    roots = {path.split("/")[0] for path in paths}
    if len(roots) == 1:
        old_root = next(iter(roots))
        if old_root != wanted:
            client.torrents_rename_folder(
                torrent_hash=torrent_hash, old_path=old_root, new_path=wanted
            )
        return wanted
    client.torrents_rename(torrent_hash=torrent_hash, new_torrent_name=wanted)
    return wanted


async def _wait_metadata(client: Client, torrent_hash: str, timeout: float = 40.0):
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            files = client.torrents_files(torrent_hash)
            if files:
                return files
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        await asyncio.sleep(1.1)
    if last_error:
        raise QbitError(f"Metadados não chegaram a tempo: {last_error}")
    raise QbitError("Metadados não chegaram a tempo para renomear o arquivo.")


def _set_download_path(client: Client, torrent_hash: str, path: str) -> bool:
    try:
        client.torrents_set_download_path(
            download_path=path, torrent_hashes=torrent_hash
        )
        return True
    except Exception:  # noqa: BLE001
        return False


async def _locate_torrent(
    client: Client, info_hash: str | None, name: str | None
) -> TorrentDictionary:
    torrent = None
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline and torrent is None:
        torrent = _find_torrent(client, info_hash, name)
        if torrent is None:
            await asyncio.sleep(0.6)
    if torrent is None:
        raise QbitError(
            "Torrent enviado, mas não deu para achar na fila para configurar."
        )
    return torrent


async def add_torrent(
    *,
    urls: str,
    save_path: str = "",
    torrent_name: str = "",
    content_name: str = "",
    category: str = "",
    tags: str = "",
    paused: bool = False,
    sequential: bool = False,
    content_layout: str = "Original",
    info_hash: str | None = None,
    size: int = 0,
) -> dict[str, Any]:
    client = _client_from()
    settings = load_settings()
    known_size = max(0, int(size or 0))
    need_meta = bool(_defaults(settings).get("ssd_staging", False)) and known_size <= 0
    pause_for_followup = paused or bool(content_name.strip()) or need_meta
    plan = (
        None
        if need_meta
        else staging_download_path(client, known_size, settings)
    )
    kwargs: dict[str, Any] = {
        "urls": urls,
        "is_paused": pause_for_followup,
        "is_sequential_download": sequential,
        "is_first_last_piece_priority": sequential,
        "content_layout": content_layout,
        "use_download_path": bool(plan),
    }
    if plan:
        kwargs["download_path"] = plan
    if save_path.strip():
        kwargs["save_path"] = save_path.strip()
        kwargs["use_auto_torrent_management"] = False
    if torrent_name.strip():
        kwargs["rename"] = safe_filename(torrent_name)
    if category.strip():
        kwargs["category"] = category.strip()
    if tags.strip():
        kwargs["tags"] = tags.strip()

    try:
        result = client.torrents_add(**kwargs)
    except Conflict409Error:
        result = "Fails."
    except Exception as exc:
        if not kwargs.get("use_download_path"):
            raise QbitError(f"Falha ao falar com o qBittorrent: {exc}") from exc
        kwargs["use_download_path"] = False
        kwargs.pop("download_path", None)
        plan = None
        try:
            result = client.torrents_add(**kwargs)
        except Conflict409Error:
            result = "Fails."

    display_name = safe_filename(torrent_name) if torrent_name.strip() else None
    torrent_hash = (info_hash or extract_hash(urls) or "").lower() or None
    if not _add_accepted(result):
        existing = _find_torrent(client, torrent_hash, display_name)
        if existing is None:
            raise QbitError(f"qBittorrent recusou o torrent: {result}")
        return {
            "ok": True,
            "hash": existing.hash,
            "renamed": None,
            "paused": paused,
            "save_path": save_path.strip(),
            "already": True,
            "staged": _on_ssd(existing, _temp_paths(_defaults(settings))[0]),
        }

    renamed = None
    staged = bool(plan)
    download_path_used = plan or ""
    if pause_for_followup:
        await asyncio.sleep(0.4)
        torrent = await _locate_torrent(client, torrent_hash, display_name)
        torrent_hash = torrent.hash
        if content_name.strip() or need_meta:
            await _wait_metadata(client, torrent_hash)
            torrent = _find_torrent(client, torrent_hash, display_name) or torrent
        if content_name.strip():
            renamed = _rename_content(client, torrent_hash, content_name)
            if torrent_name.strip():
                client.torrents_rename(
                    torrent_hash=torrent_hash,
                    new_torrent_name=safe_filename(torrent_name),
                )
        if need_meta:
            actual_size = int(torrent.size or 0)
            late_plan = staging_download_path(client, actual_size, settings)
            if late_plan and _set_download_path(client, torrent_hash, late_plan):
                staged = True
                download_path_used = late_plan
            else:
                staged = False
                download_path_used = ""
        if not paused:
            resume_torrent(torrent_hash)

    return {
        "ok": True,
        "hash": torrent_hash,
        "renamed": renamed,
        "paused": paused,
        "save_path": save_path.strip(),
        "staged": staged,
        "download_path": download_path_used,
    }
