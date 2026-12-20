from __future__ import annotations

import httpx

from .base import VisionProvider, build_reading_prompt


class GeminiVisionProvider(VisionProvider):
    """Free-tier Google AI Studio (Gemini Flash) vision adapter."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash"):
        self.api_key = api_key.strip()
        self.model = model

    async def extract_readable_text(
        self,
        image_b64: str,
        describe_images: bool = True,
        continue_from: str = "",
        context: str = "general",
    ) -> str:
        if not self.api_key:
            raise RuntimeError("Gemini API key is missing. Add a free key from aistudio.google.com in Settings.")

        prompt = build_reading_prompt(
            describe_images=describe_images,
            continue_from=continue_from,
            context=context,
        )
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "image/jpeg", "data": image_b64}},
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.1},
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return ""
            parts = candidates[0].get("content", {}).get("parts") or []
            return " ".join(p.get("text", "") for p in parts).strip()
