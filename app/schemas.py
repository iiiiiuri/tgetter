from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class FolderPreset(BaseModel):
    label: str
    path: str


class QbitSettingsIn(BaseModel):
    host: str | None = None
    username: str | None = None
    password: str | None = None


class DefaultsIn(BaseModel):
    save_path: str | None = None
    category: str | None = None
    paused: bool | None = None
    content_layout: Literal["Original", "Subfolder", "NoSubfolder"] | None = None
    hide_xxx: bool | None = None
    hide_unsafe: bool | None = None
    search_type: str | None = None
    hdd_mode: bool | None = None
    sequential: bool | None = None
    ssd_staging: bool | None = None
    ssd_temp_path: str | None = None
    ssd_temp_host_path: str | None = None
    ssd_budget_gb: float | None = None


class SourcesIn(BaseModel):
    knaben: bool | None = None
    piratebay: bool | None = None
    yts: bool | None = None
    nyaa: bool | None = None
    torrentscsv: bool | None = None


class SettingsUpdate(BaseModel):
    qbit: QbitSettingsIn | None = None
    folders: list[FolderPreset] | None = None
    defaults: DefaultsIn | None = None
    sources: SourcesIn | None = None


class SendRequest(BaseModel):
    magnet: str | None = None
    torrent_url: str | None = None
    info_hash: str | None = None
    title: str = ""
    save_path: str = ""
    torrent_name: str = ""
    content_name: str = ""
    category: str = ""
    tags: str = ""
    paused: bool = False
    sequential: bool = False
    content_layout: Literal["Original", "Subfolder", "NoSubfolder"] = "Original"
    image: str | None = None
    size: int = 0


class SearchHit(BaseModel):
    id: str
    title: str
    magnet: str | None = None
    torrent_url: str | None = None
    info_hash: str | None = None
    size: int = 0
    seeders: int = 0
    leechers: int = 0
    tracker: str = ""
    category: str = ""
    date: str | None = None
    last_seen: str | None = None
    details: str | None = None
    origin: str | None = None
    grabs: int | None = None
    image: str | None = None
    kind: str = "all"


class SearchResponse(BaseModel):
    query: str
    total: int
    total_relation: str
    from_offset: int = Field(alias="from")
    size: int
    hits: list[SearchHit]
    used_sources: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}
