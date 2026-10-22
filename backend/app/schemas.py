from typing import Literal
from datetime import date
from pydantic import BaseModel, Field, EmailStr, field_validator

Role = Literal['ADM','ANL','FRM','GST']
Access = Literal['PUB','INT','RES','CONF']

class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)

    @field_validator('email', mode='before')
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

class Register(Login):
    name: str = Field(min_length=2, max_length=120)

    @field_validator('name', mode='before')
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value
    @field_validator('password')
    @classmethod
    def strong_password(cls, value):
        if len(value) < 12 or len(value.encode()) > 72 or not any(c.isdigit() for c in value) or not any(c.isalpha() for c in value):
            raise ValueError('Use 12+ characters including letters and numbers, at most 72 UTF-8 bytes')
        return value

class Verify(BaseModel):
    token: str = Field(min_length=20, max_length=200)

class LayerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    description: str = Field(default='', max_length=3000)
    region: str = Field(default='Қазақстан', max_length=100)
    access: Access = 'INT'
    geojson: dict
    source: str = Field(default='User upload', max_length=300)
    acquired_at: date | None = None

class LayerUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    description: str = Field(default='', max_length=3000)
    access: Access

class Analyze(BaseModel):
    layer_id: str
    index: Literal['NDVI','EVI','SAVI','NDWI']
    anomaly_threshold: float = Field(default=0.15, gt=0, le=1)
    low_threshold: float = Field(default=0.2, ge=-1, le=1)
    baseline_id: str | None = None
    aoi: dict | None = None
    all_touched: bool = False

    @field_validator('aoi')
    @classmethod
    def validate_aoi(cls, value):
        if value is None: return value
        import json
        from shapely.geometry import shape, mapping
        from .geo import validate_geojson
        from fastapi import HTTPException
        if len(json.dumps(value)) > 50000: raise ValueError('AOI exceeds 50 KB; simplify its boundary')
        if value.get('type') not in ('Polygon', 'MultiPolygon'): raise ValueError('AOI must be a Polygon or MultiPolygon geometry in EPSG:4326')
        try: validate_geojson({'type':'Feature','geometry':value,'properties':{}})
        except HTTPException as exc: raise ValueError(str(exc.detail)) from exc
        return mapping(shape(value).normalize())

class ReportCreate(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    layer_ids: list[str] = Field(min_length=1, max_length=50)
    format: Literal['pdf','xlsx']

class UserUpdate(BaseModel):
    role: Role
    active: bool

class ProfileUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=120)

class PasswordUpdate(BaseModel):
    current_password: str = Field(max_length=72)
    new_password: str = Field(min_length=12, max_length=72)
    @field_validator('new_password')
    @classmethod
    def strong(cls, value): return Register.strong_password(value)
