from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

APP_DATA_DIR = Path.home() / ".loudr"
CONFIG_PATH = APP_DATA_DIR / "config.json"
MODELS_DIR = APP_DATA_DIR / "models"


class LoudrConfig(BaseModel):
    # Vision provider: "ollama" or "lmstudio" (100% local & free), "gemini" / "openrouter" (free tier)
    vision_provider: Literal["ollama", "lmstudio", "gemini", "openrouter"] = "ollama"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "gemma4:e4b"

    lmstudio_base_url: str = "http://127.0.0.1:1234/v1"
    lmstudio_model: str = ""

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    openrouter_api_key: str = ""
    openrouter_model: str = "openrouter/free"

    # TTS settings (Kokoro-82M local neural TTS)
    tts_voice: str = "af_heart"
    tts_speed: float = Field(default=1.05, ge=0.5, le=2.0)

    # Reading & auto-scroll behavior
    reading_mode: Literal["auto", "chat", "email", "book", "article", "general"] = "auto"
    fast_hybrid_mode: bool = True  # Instant local layout OCR for text pages + VLM for images/charts
    describe_images: bool = True
    auto_scroll: bool = True
    invert_scroll: bool = True
    scroll_notches: int = Field(default=6, ge=1, le=20)
    max_image_width: int = Field(default=1100, ge=640, le=2560)


def load_config() -> LoudrConfig:
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            return LoudrConfig.model_validate(data)
        except Exception:
            pass
    cfg = LoudrConfig()
    save_config(cfg)
    return cfg


def save_config(cfg: LoudrConfig) -> LoudrConfig:
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(cfg.model_dump_json(indent=2), encoding="utf-8")
    return cfg
