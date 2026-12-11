from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from . import catalog

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
COLOR_KEYS = ("hair_color", "eye_color", "skin_color", "top_color", "bottom_color", "shoes_color", "accessory_color")


class Colors(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hair_color: Optional[HexColor] = None
    eye_color: Optional[HexColor] = None
    skin_color: Optional[HexColor] = None
    top_color: Optional[HexColor] = None
    bottom_color: Optional[HexColor] = None
    shoes_color: Optional[HexColor] = None
    accessory_color: Optional[HexColor] = None

    @field_validator("*")
    @classmethod
    def _upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class PartsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # art style; each style has its own part set (older saved data has no style → semi-real)
    style: Literal["real", "chibi"] = "real"
    face: int
    body: int
    hair: int
    accessories: list[int] = Field(default_factory=lambda: [0, 0], min_length=2, max_length=2)
    scale: float = Field(default=1.0, ge=0.5, le=2.0)
    colors: Colors = Field(default_factory=Colors)

    @model_validator(mode="after")
    def _catalog(self):
        st = self.style
        if self.face not in catalog.ids(st, "face"):
            raise ValueError("face: このスタイルに存在しないパーツIDです")
        if self.body not in catalog.ids(st, "body"):
            raise ValueError("body: このスタイルに存在しないパーツIDです")
        if self.hair not in catalog.ids(st, "hair"):
            raise ValueError("hair: このスタイルに存在しないパーツIDです")
        if self.accessories[0] not in catalog.ids(st, "accessories_head"):
            raise ValueError("accessories[0]: 存在しない頭アクセサリーIDです")
        if self.accessories[1] not in catalog.ids(st, "accessories_face_body"):
            raise ValueError("accessories[1]: 存在しない顔・体アクセサリーIDです")
        return self

    def to_storage(self) -> dict:
        d = self.model_dump()
        d["colors"] = {k: d["colors"].get(k) for k in COLOR_KEYS}
        return d


_CTRL = re.compile(r"[\u0000-\u001f\u007f-\u009f​-‏ -‮⁠-⁯]")


def clean_name(v: Optional[str]) -> str:
    if v is None:
        return "NoName"
    v = unicodedata.normalize("NFC", v)
    v = _CTRL.sub("", v).strip()
    return v or "NoName"


class NameMixin(BaseModel):
    name: Optional[str] = Field(default=None, max_length=200)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        if v is None:
            return v
        v = clean_name(v)
        if len(v) > 50:
            raise ValueError("name は50文字以内で入力してください")
        return v


class CreateRequest(NameMixin):
    model_config = ConfigDict(extra="forbid")
    turnstile_token: Optional[str] = Field(default=None, max_length=4096)
    parts_config: PartsConfig


class UpdateRequest(NameMixin):
    model_config = ConfigDict(extra="forbid")
    parts_config: PartsConfig


class AuthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    character_id: str = Field(max_length=32)
    access_code: str = Field(max_length=32)

    @field_validator("character_id", "access_code")
    @classmethod
    def _norm(cls, v: str):
        return v.strip().upper()


class CharacterOut(BaseModel):
    character_id: str
    name: str
    parts_config: dict
    updated_at: datetime
    expires_at: datetime


class CreateResponse(BaseModel):
    character_id: str
    access_code: str
    token: str
    expires_in: int
    qr_payload: str
    created_at: datetime
    expires_at: datetime


class AuthResponse(BaseModel):
    token: str
    expires_in: int
    character: CharacterOut
