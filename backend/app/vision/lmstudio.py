from __future__ import annotations

import httpx

from .base import VisionProvider, build_reading_prompt


class LMStudioVisionProvider(VisionProvider):
    """
    100% local, free Vision-Language Model provider for LM Studio (or any OpenAI-compatible
    local server such as llama-server on http://127.0.0.1:1234/v1).
    """

    def __init__(self, base_url: str = "http://127.0.0.1:1234/v1", model: str = ""):
        self.base_url = base_url.rstrip("/")
        self.model = model.strip()

    async def extract_readable_text(
        self,
        image_b64: str,
        describe_images: bool = True,
        continue_from: str = "",
        context: str = "general",
    ) -> str:
        prompt = build_reading_prompt(
            describe_images=describe_images,
            continue_from=continue_from,
            context=context,
        )
        model_name = self.model

        async with httpx.AsyncClient(timeout=90.0) as client:
            # If user left model blank, auto-pick the currently loaded model in LM Studio
            if not model_name:
                models_resp = await client.get(f"{self.base_url}/models")
                models_resp.raise_for_status()
                items = models_resp.json().get("data") or []
                if not items:
                    raise RuntimeError(
                        "LM Studio is running, but no vision model is loaded. Load Gemma 4 E4B or Qwen3.5 in LM Studio first."
                    )
                model_name = items[0].get("id", "local-model")

            payload = {
                "model": model_name,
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
            resp = await client.post(f"{self.base_url}/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                return ""
            return (choices[0].get("message", {}).get("content") or "").strip()


async def check_lmstudio_status(base_url: str = "http://127.0.0.1:1234/v1") -> dict:
    """Return whether LM Studio / llama-server is reachable and which models are loaded."""
    url = f"{base_url.rstrip('/')}/models"
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            models = [m.get("id", "") for m in resp.json().get("data", []) if m.get("id")]
            return {"running": True, "models": models}
    except Exception as exc:
        return {"running": False, "models": [], "error": str(exc)}
