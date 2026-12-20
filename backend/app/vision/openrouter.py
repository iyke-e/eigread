from __future__ import annotations

import httpx

from .base import VisionProvider, build_reading_prompt


class OpenRouterVisionProvider(VisionProvider):
    """Free-tier OpenRouter vision adapter (no credit card required for :free models)."""

    def __init__(self, api_key: str, model: str = "openrouter/free"):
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
            raise RuntimeError("OpenRouter API key is missing. Add a free key from openrouter.ai in Settings.")

        prompt = build_reading_prompt(
            describe_images=describe_images,
            continue_from=continue_from,
            context=context,
        )
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://eigread.local",
            "X-Title": "eigRead Desktop Reader",
        }
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                        },
                    ],
                }
            ],
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                return ""
            return (choices[0].get("message", {}).get("content") or "").strip()
