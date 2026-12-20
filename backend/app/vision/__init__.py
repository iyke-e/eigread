from __future__ import annotations

from ..config import LoudrConfig
from .base import VisionProvider
from .gemini import GeminiVisionProvider
from .lmstudio import LMStudioVisionProvider
from .ollama import OllamaVisionProvider
from .openrouter import OpenRouterVisionProvider

RECOMMENDED_LOCAL_MODELS = [
    {"id": "gemma4:e4b", "label": "Gemma 4 E4B (Google · Balanced 8GB)"},
    {"id": "qwen3.5:4b", "label": "Qwen3.5 4B (Fast Vision & OCR)"},
    {"id": "qwen3.5:9b", "label": "Qwen3.5 9B (Best Quality on 8GB)"},
    {"id": "qwen3.5:2b", "label": "Qwen3.5 2B (Ultra-Fast Low VRAM)"},
    {"id": "glm-4.6v-flash", "label": "GLM-4.6V-Flash (High Throughput)"},
]


def get_vision_provider(cfg: LoudrConfig) -> VisionProvider:
    if cfg.vision_provider == "lmstudio":
        return LMStudioVisionProvider(base_url=cfg.lmstudio_base_url, model=cfg.lmstudio_model)
    if cfg.vision_provider == "gemini":
        return GeminiVisionProvider(api_key=cfg.gemini_api_key, model=cfg.gemini_model)
    if cfg.vision_provider == "openrouter":
        return OpenRouterVisionProvider(api_key=cfg.openrouter_api_key, model=cfg.openrouter_model)
    return OllamaVisionProvider(base_url=cfg.ollama_base_url, model=cfg.ollama_model)
