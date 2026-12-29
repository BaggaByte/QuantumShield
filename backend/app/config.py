import json
from urllib.parse import urlsplit
from pydantic_settings import BaseSettings, SettingsConfigDict, NoDecode
from pydantic import field_validator, PositiveInt
from typing import Annotated, List, Union, Optional

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "QuantumShield"
    app_version: str = "1.0.0"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8001
    allowed_origins: Annotated[List[str], NoDecode] = [
        "http://localhost:5173",
        "http://localhost:4173",
        "http://127.0.0.1:5173",
        "https://quantumshield-five.vercel.app",
    ]
    max_rooms: PositiveInt = 100
    max_participants_per_room: PositiveInt = 8
    max_message_size_bytes: PositiveInt = 262144
    room_ttl_seconds: PositiveInt = 3600
    unjoined_room_ttl_seconds: PositiveInt = 300
    rate_limit_rooms_per_min: PositiveInt = 15
    vapid_private_pem: Optional[str] = None
    
    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, v: Union[str, List[str]]):
        if isinstance(v, str):
            v = json.loads(v) if v.lstrip().startswith("[") else v.split(",")
        if not isinstance(v, list) or not v:
            raise ValueError("Specify at least one browser origin")
        origins = []
        for entry in v:
            if not isinstance(entry, str):
                raise ValueError("Expected a browser origin")
            origin = entry.strip()
            url = urlsplit(origin)
            if (url.scheme not in ("http", "https") or not url.hostname
                    or url.username is not None or url.password is not None
                    or origin != f"{url.scheme}://{url.netloc}"
                    or "*" in origin or any(ch.isspace() for ch in origin)
                    or url.port == 0):
                raise ValueError("Use an exact HTTP(S) origin without credentials or a path")
            origins.append(origin)
        return origins


settings = Settings()
