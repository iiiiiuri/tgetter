from __future__ import annotations

from pathlib import Path

__version__ = "1.1.0"

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SETTINGS_PATH = DATA_DIR / "settings.json"
STATIC_DIR = ROOT / "static"
TEMPLATES_DIR = ROOT / "templates"

KNABEN_API = "https://api.knaben.org/v1"

SEARCH_SOURCES: list[dict[str, str]] = [
    {"id": "knaben", "label": "Knaben"},
    {"id": "piratebay", "label": "The Pirate Bay"},
    {"id": "yts", "label": "YTS (filmes)"},
    {"id": "nyaa", "label": "Nyaa (anime)"},
    {"id": "torrentscsv", "label": "Torrents CSV"},
]

CATEGORIES: list[dict[str, object]] = [
    {"id": "all", "label": "Tudo", "ids": []},
    {"id": "movies", "label": "Filmes", "ids": [3000000]},
    {"id": "tv", "label": "Séries", "ids": [2000000]},
    {"id": "anime", "label": "Anime", "ids": [6000000]},
    {"id": "music", "label": "Música", "ids": [1000000]},
    {"id": "games", "label": "Jogos", "ids": [4001000, 7000000]},
    {"id": "apps", "label": "Apps", "ids": [4002000, 4003000, 4004000, 4000000]},
    {"id": "books", "label": "Livros", "ids": [9000000]},
]

DEFAULT_SETTINGS: dict = {
    "qbit": {
        "host": "http://127.0.0.1:8080",
        "username": "admin",
        "password": "",
    },
    "folders": [],
    "defaults": {
        "save_path": "",
        "category": "",
        "paused": False,
        "content_layout": "Original",
        "hide_xxx": True,
        "hide_unsafe": True,
        "search_type": "80%",
        "hdd_mode": True,
        "sequential": True,
        "ssd_staging": False,
        "ssd_temp_path": "/config/incomplete",
        "ssd_temp_host_path": "",
        "ssd_budget_gb": 10,
    },
    "sources": {
        "knaben": True,
        "piratebay": True,
        "yts": True,
        "nyaa": True,
        "torrentscsv": True,
    },
}
