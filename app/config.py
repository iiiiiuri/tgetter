from __future__ import annotations

import json
import os
from copy import deepcopy
from threading import Lock

from app import DATA_DIR, DEFAULT_SETTINGS, SETTINGS_PATH

_lock = Lock()


def _deep_merge(base: dict, incoming: dict) -> dict:
    out = deepcopy(base)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _apply_env(settings: dict) -> dict:
    data = deepcopy(settings)
    qbit = data.setdefault("qbit", {})
    if os.environ.get("QBIT_HOST") and not (qbit.get("host") or "").strip():
        qbit["host"] = os.environ["QBIT_HOST"].strip()
    if os.environ.get("QBIT_USERNAME") and not (qbit.get("username") or "").strip():
        qbit["username"] = os.environ["QBIT_USERNAME"].strip()
    if os.environ.get("QBIT_PASSWORD") and not (qbit.get("password") or "").strip():
        qbit["password"] = os.environ["QBIT_PASSWORD"]
    return data


def _read_file() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not SETTINGS_PATH.exists():
        SETTINGS_PATH.write_text(
            json.dumps(DEFAULT_SETTINGS, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return deepcopy(DEFAULT_SETTINGS)
    raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    return _deep_merge(DEFAULT_SETTINGS, raw)


def load_settings() -> dict:
    with _lock:
        return _apply_env(_read_file())


def save_settings(payload: dict) -> dict:
    with _lock:
        merged = _deep_merge(_read_file(), payload)
        SETTINGS_PATH.write_text(
            json.dumps(merged, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return _apply_env(merged)


def public_settings(settings: dict | None = None) -> dict:
    data = deepcopy(settings or load_settings())
    password = data.get("qbit", {}).get("password") or ""
    data.setdefault("qbit", {})["has_password"] = bool(password)
    data["qbit"]["password"] = "••••••••" if password else ""
    return data
