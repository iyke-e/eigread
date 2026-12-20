from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .capture import find_target_window, get_window_target_by_hwnd, list_candidate_windows
from .config import LoudrConfig, load_config, save_config
from .reader_loop import ReaderSession
from .tts.kokoro_engine import AVAILABLE_VOICES, KokoroTTSEngine
from .vision import RECOMMENDED_LOCAL_MODELS
from .vision.lmstudio import check_lmstudio_status
from .vision.ollama import check_ollama_status
from .window_picker import WindowPicker

_config: LoudrConfig = load_config()
_clients: set[WebSocket] = set()
_picker = WindowPicker()
_pick_task: Optional[asyncio.Task] = None


async def broadcast(payload: dict[str, Any]) -> None:
    dead: list[WebSocket] = []
    for ws in list(_clients):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _clients.discard(ws)


_tts = KokoroTTSEngine()
_session = ReaderSession(tts=_tts, broadcast=broadcast, get_config=lambda: _config)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _session.warm_up_background()
    try:
        yield
    finally:
        _picker.cancel()
        await _session.stop()


app = FastAPI(title="eigRead Local AI Backend", version="0.4.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "null",  # Electron file:// origin
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/api/ping")
async def ping() -> dict[str, bool]:
    """Instant <1ms liveness check used by Electron (never blocks on Ollama/LM Studio timeouts)."""
    return {"ok": True}


@app.get("/api/health")
async def health() -> dict[str, Any]:
    ollama, lmstudio = await asyncio.gather(
        check_ollama_status(_config.ollama_base_url),
        check_lmstudio_status(_config.lmstudio_base_url),
    )
    return {
        "ok": True,
        "kokoro_ready": _tts.models_ready(),
        "ollama": ollama,
        "lmstudio": lmstudio,
        "state": _session.snapshot(),
    }


@app.get("/api/config")
async def get_config() -> dict[str, Any]:
    return {
        "config": _config.model_dump(),
        "voices": AVAILABLE_VOICES,
        "recommended_models": RECOMMENDED_LOCAL_MODELS,
    }


@app.post("/api/config")
async def update_config(new_cfg: LoudrConfig) -> dict[str, Any]:
    global _config
    _config = save_config(new_cfg)
    await broadcast({"type": "config", "config": _config.model_dump()})
    return {"config": _config.model_dump()}


@app.get("/api/windows")
async def get_windows() -> dict[str, Any]:
    windows = await asyncio.to_thread(list_candidate_windows)
    return {
        "windows": [{"hwnd": w.hwnd, "title": w.title} for w in windows],
        "locked_hwnd": _session.locked_hwnd,
    }


@app.post("/api/window/lock/{hwnd}")
async def lock_specific_window(hwnd: int, auto_start: bool = True) -> dict[str, Any]:
    _picker.cancel()
    target = await asyncio.to_thread(get_window_target_by_hwnd, hwnd)
    if not target:
        raise HTTPException(status_code=404, detail="Window is no longer visible.")
    await _session.lock_window(target, _config, auto_start=auto_start)
    return {"ok": True, "window_title": target.title}


@app.post("/api/window/lock-active")
async def lock_active_window() -> dict[str, Any]:
    """Global hotkey Ctrl+Shift+L: lock onto the current active window and start/switch reading."""
    _picker.cancel()
    target = await asyncio.to_thread(find_target_window, None)
    if not target:
        return {"ok": False, "error": "No readable window found."}
    await _session.lock_window(target, _config, auto_start=True)
    return {"ok": True, "window_title": target.title}


@app.post("/api/window/pick")
async def start_window_pick() -> dict[str, Any]:
    """Crosshair button: wait for the next single click on any window to lock & read it."""
    global _pick_task
    if _picker.active:
        _picker.cancel()
        await _session.set_picking(False)
        return {"ok": True, "picking": False}

    await _session.set_picking(True)

    async def _run_pick() -> None:
        try:
            target = await asyncio.to_thread(_picker.pick_blocking, 20.0)
            if target is not None:
                await _session.lock_window(target, _config, auto_start=True)
            else:
                await _session.set_picking(False)
        except Exception:
            await _session.set_picking(False)

    _pick_task = asyncio.create_task(_run_pick())
    return {"ok": True, "picking": True}


@app.post("/api/window/unlock")
async def unlock_window() -> dict[str, Any]:
    _picker.cancel()
    await _session.unlock_window()
    return {"ok": True}


@app.post("/api/read/start")
async def start_reading() -> dict[str, Any]:
    await _session.start(_config)
    return {"ok": True}


@app.post("/api/read/toggle")
async def toggle_reading() -> dict[str, Any]:
    if _session.status in ("idle", "error"):
        await _session.start(_config)
    elif _session.status in ("reading", "paused"):
        await _session.toggle_pause()
    return {"ok": True, "status": _session.status}


@app.post("/api/read/pause")
async def pause_reading() -> dict[str, Any]:
    await _session.toggle_pause()
    return {"ok": True, "status": _session.status}


@app.post("/api/read/stop")
async def stop_reading() -> dict[str, Any]:
    await _session.stop()
    return {"ok": True}


@app.post("/api/read/skip/{delta}")
async def skip_sentence(delta: int) -> dict[str, Any]:
    await _session.skip(max(-5, min(5, delta)))
    return {"ok": True}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    _clients.add(ws)
    try:
        await ws.send_json(_session.snapshot())
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        _clients.discard(ws)
    except Exception:
        _clients.discard(ws)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info")
