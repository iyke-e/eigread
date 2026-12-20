from __future__ import annotations

import json
from typing import AsyncIterator

import httpx

from .base import VisionProvider, build_reading_prompt


class OllamaVisionProvider(VisionProvider):
    """100% local, free, open-source Vision-Language Model provider via Ollama."""

    def __init__(self, base_url: str = "http://127.0.0.1:11434", model: str = "gemma4:e4b"):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def _build_payload(
        self,
        image_b64: str,
        describe_images: bool,
        continue_from: str,
        stream: bool,
        context: str = "general",
    ) -> dict:
        prompt = build_reading_prompt(
            describe_images=describe_images,
            continue_from=continue_from,
            context=context,
        )
        return {
            "model": self.model,
            "stream": stream,
            "think": False,  # Disable hidden reasoning tokens so Gemma 4 / Qwen 3.5 respond in seconds
            "keep_alive": "15m",
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [image_b64],
                }
            ],
            "options": {
                "temperature": 0.1,
                "num_predict": 1024,
            },
        }

    async def extract_readable_text(
        self,
        image_b64: str,
        describe_images: bool = True,
        continue_from: str = "",
        context: str = "general",
    ) -> str:
        chunks: list[str] = []
        async for delta in self.stream_readable_text(
            image_b64=image_b64,
            describe_images=describe_images,
            continue_from=continue_from,
            context=context,
        ):
            chunks.append(delta)
        return "".join(chunks).strip()

    async def stream_readable_text(
        self,
        image_b64: str,
        describe_images: bool = True,
        continue_from: str = "",
        context: str = "general",
    ) -> AsyncIterator[str]:
        payload = self._build_payload(
            image_b64=image_b64,
            describe_images=describe_images,
            continue_from=continue_from,
            stream=True,
            context=context,
        )
        timeout = httpx.Timeout(connect=10.0, read=90.0, write=30.0, pool=10.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                if resp.status_code == 404:
                    raise RuntimeError(
                        f"Ollama model '{self.model}' is not installed. Run: ollama pull {self.model}"
                    )
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    content = (data.get("message") or {}).get("content") or ""
                    if content:
                        yield content
                    if data.get("done"):
                        break


async def check_ollama_status(base_url: str = "http://127.0.0.1:11434") -> dict:
    """Return whether Ollama is reachable and which local models are installed."""
    url = f"{base_url.rstrip('/')}/api/tags"
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            return {"running": True, "models": models}
    except Exception as exc:
        return {"running": False, "models": [], "error": str(exc)}
