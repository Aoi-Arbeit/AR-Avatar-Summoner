"""Preset catalogue (parts list per art style). Source of truth for validation and GET /presets."""
from __future__ import annotations

import json
import os
from functools import lru_cache

from .config import get_settings

CATALOG_PATH = os.environ.get("CATALOG_PATH", os.path.join(os.path.dirname(__file__), "catalog.json"))
CATEGORIES = ("face", "body", "hair", "accessories_head", "accessories_face_body")


@lru_cache
def raw_catalog() -> dict:
    with open(CATALOG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def styles() -> tuple[str, ...]:
    return tuple(raw_catalog()["style_order"])


def default_style() -> str:
    return raw_catalog()["default_style"]


def ids(style: str, category: str) -> set[int]:
    return {int(p["id"]) for p in raw_catalog()["styles"][style]["categories"][category]}


def _url(path: str | None) -> str | None:
    if path is None:
        return None
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return get_settings().asset_base_url.rstrip("/") + "/" + path.lstrip("/")


def public_catalog() -> dict:
    c = raw_catalog()
    s = get_settings()
    out = {
        "asset_version": s.asset_version,
        "draco_decoder_path": _url(c["draco_decoder"]).rstrip("/") + "/",
        "default_style": c["default_style"],
        "style_order": list(c["style_order"]),
        "styles": {},
    }
    for key in c["style_order"]:
        st = c["styles"][key]
        out["styles"][key] = {
            "key": key,
            "label": st["label"],
            "render": st["render"],
            "height": st["height"],
            "base_rig_url": _url(st["base_rig"]),
            "categories": {
                cat: [
                    {"id": p["id"], "label": p["label"], "model_url": _url(p.get("model")), "thumbnail_url": _url(p.get("thumbnail"))}
                    for p in st["categories"][cat]
                ]
                for cat in CATEGORIES
            },
            "default_colors": st["default_colors"],
            "default_parts": st["default_parts"],
        }
    return out
