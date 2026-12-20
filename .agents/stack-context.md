# Stack Context

Generated: 2026-12-20

## Stack
- **Language**: Python 3.14.5 (backend, 19 `.py` files)
- **Framework**: FastAPI + Uvicorn (local HTTP/WS API), RapidOCR + OpenCV + Kokoro-ONNX + Ollama (`gemma4:e4b`)
- **Build**: `backend/.venv` (pip); `desktop/` uses Vite 6 + `tsc` (`npm run build`)
- **Test**: `backend\.venv\Scripts\python.exe -m unittest discover -s backend\tests -t backend -v`
- **Lint**: None configured [CI gate: no]
- **Format**: None configured [CI gate: no]

## Secondary Languages
- TypeScript / React 18 / Electron 33 (`desktop/`, 6 `.ts`/`.tsx` files) — frameless desktop UI & system tray shell
- PowerShell (`.ps1`) — local Windows launcher scripts
- Kotlin (planned `mobile-android/`) — offline Android app

## Conventions
- Error handling: FastAPI `HTTPException` / JSON `{ok: false, error}`; Electron guards `!win.isDestroyed()`
- Module structure: `backend/app/` flat domain modules (`vision/`, `tts/` subpackages); `desktop/electron/` + `desktop/src/`
- Naming: `snake_case` in Python, `camelCase` / `PascalCase` in TypeScript/React; product is `eigRead` (legacy `~/.loudr` data dir)
- Tests: `backend/tests/test_*.py` (`unittest`, locking normalizer/stitcher/layout/session invariants)
- Project invariants: Documented in `AGENTS.md`

## CI Gates
- None (local `npm run build` in `desktop/` required after any UI/Electron change)
