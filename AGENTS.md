# AGENTS.md â€” eigRead Project Guide & Architectural Invariants

## 1. Mission & Core Vision
**eigRead** is a **\$0-cost, 100% open-source, context-aware AI Vision desktop screen reader** built for Windows (with an offline Android version planned next).

The goal is to make reading any screen (PDF books, web articles, WhatsApp chats, emails, diagrams/images) feel **as natural, intelligent, and unbroken as a real human narrator**:
- **Smart content isolation:** Read *only* the actual content the user cares about (the book page, active chat conversation, or opened email)â€”never app toolbars, bookmark sidebars, inbox preview lists, timestamps, phone numbers, page numbers, or watermarks.
- **Human-like voice & cadence:** Natural neural TTS (**Kokoro-82M**, 100% local), proper pronunciation of currency (`$2million` â†’ *"2 million dollars"*), years (`1937` â†’ *"nineteen thirty-seven"*), bare domains (`google.com` â†’ *"google dot com"*), phone numbers, and natural human breathing pauses after full stops and paragraphs.
- **Continuous zero-break flow:** Gentle teleprompter-style micro-scrolling paired with background lookahead scanning and multi-sentence TTS pre-synthesis so reading flows seamlessly without stopping between pages.
- **Zero cost forever:** Everything works 100% locally and offline using open-weight Apache-2.0 / MIT models, with optional free-tier cloud APIs (`Gemini Free`, `OpenRouter Free`) switchable in Settings.

---

## 2. Environment & Installed Stack (Current Machine)
- **Workspace:** `c:\Users\DELL\Desktop\LOUDR`
- **OS & Hardware:** Windows 11 Â· Intel Core i7-12800H Â· 32 GB RAM Â· NVIDIA RTX A2000 8 GB *(note: Windows user-mode driver permissions currently keep Ollama on CPU, which is why Fast Hybrid local OCR is critical for instant pickup)*.
- **Python Backend:** `backend/.venv` (Python 3.14.5) â€” FastAPI, Uvicorn, `mss`, Pillow, OpenCV (`opencv-python-headless`), `rapidocr`, `kokoro-onnx`, `onnxruntime`, `sounddevice`, `httpx`.
- **Desktop UI:** `desktop/` â€” Electron 33 + React 18 + TypeScript + Vite (`npm run build` outputs `dist/` and `dist-electron/`).
- **Local AI Models Installed:**
  - **Voice:** Kokoro-82M (`kokoro-v1.0.onnx` + `voices-v1.0.bin`) in `~/.loudr/models/`.
  - **Local Vision VLM:** Ollama (`v0.40.24`) with **`gemma4:e4b`** (thinking disabled via `"think": False` so it responds in ~5 s instead of 75+ s).
  - **Local Fast Layout OCR:** RapidOCR ONNX models cached in `backend/.venv/Lib/site-packages/rapidocr/models/`.
- **Windows Installation (No Terminal Required):**
  - Start Menu shortcut: `%APPDATA%\Microsoft\Windows\Start Menu\Programs\eigRead.lnk`
  - Desktop shortcut: `%USERPROFILE%\Desktop\eigRead.lnk`
  - Both point directly to `desktop\node_modules\electron\dist\electron.exe` with argument `desktop\` and icon `desktop\assets\eigread.ico`.
  - Note: When launching Electron from inside an Electron-based IDE terminal (like Antigravity), always unset `ELECTRON_RUN_AS_NODE`.

---

## 3. Codebase Architecture

### Backend (`backend/app/`)
| File | Responsibility |
| :--- | :--- |
| `main.py` | FastAPI + WebSocket server (`127.0.0.1:8765`), `/api/ping` (<1 ms liveness), `/api/health`, `/api/config`, `/api/windows`, `/api/window/lock*`, `/api/window/pick`, `/api/read/*`, and background model warm-up. |
| `config.py` | Persistent JSON config in `~/.loudr/config.json` (`vision_provider`, `ollama_model`, `reading_mode`, `fast_hybrid_mode`, `tts_voice`, `tts_speed`, `auto_scroll`, `invert_scroll`, `scroll_notches`). |
| `capture.py` | DPI-aware Win32 window capture (`mss`), process-name lookup (`QueryFullProcessImageNameW`), candidate window listing, and frame-diff comparison. Ignores `eigRead` / `Loudr` windows. |
| `window_picker.py` | On-demand single-click Crosshair window picker (0% idle CPU; waits for next click or `Esc`). |
| `context_engine.py` | Fast (<2 ms) context classifier (`chat`, `email`, `book`, `article`, `general`) from process name, window title, and OCR cues. |
| `ocr_engine.py` | Thread-safe RapidOCR ONNX wrapper (`OCREngine`, `OCRLine`, `shift_lines_vertical`) with public `warm_up()`. |
| `layout_analyzer.py` | Stateless **Context-Specific Smart Layout Filters** (Chat right-pane isolation, Email split-pane open-message isolation, Book central-page isolation blocking sidebars, Web chrome stripping), prose rejoining, blank/whitespace detection, OpenCV visual-figure detection, and `find_sentence_y()`. |
| `normalizer.py` | Fast (<1 ms) speech normalizer run right before Kokoro TTS (currency, years, bare domains, full URLs, emails, phone numbers, 24 h times, abbreviations, emoji/markdown cleanup). |
| `stitcher.py` | Shared `normalize_key()`, clean sentence splitting (no splitting on commas), noise/watermark filtering (`OceanoPDF.com`, page numbers), and **per-sentence** fuzzy + 72% word-overlap deduplication across the last 45 read sentences. |
| `scroller.py` | 64-bit Win32 `SendInput` wheel scrolling (40-byte `INPUT` struct), exact vertical pixel-shift measurement (`measure_vertical_scroll_px` via OpenCV `matchTemplate`), gentle `Down Arrow` fallback, and `Page Down` blank-page skipper. Scrolls over `x = 68%` in Chat/Email modes so sidebars are never scrolled. |
| `tts/kokoro_engine.py` | Local Kokoro-82M synthesis + persistent `sounddevice.OutputStream` + exact speed-scaled breath-pause padding (`pause_ms`). |
| `reader_loop.py` | Continuous Zero-Break Flow Engine: gentle teleprompter micro-scrolling, background lookahead OCR scanner, 4-sentence continuous Kokoro synthesizer cache, live config/speed updates, and 30-hop blank white PDF page skipping. |
| `vision/` | Pluggable `$0` Vision adapters: `ollama.py` (`think: False`, `keep_alive: "15m"`, streaming), `lmstudio.py`, `gemini.py`, `openrouter.py`, and context-aware prompts in `base.py`. |

### Desktop App (`desktop/`)
| File | Responsibility |
| :--- | :--- |
| `electron/main.ts` | Frameless always-on-top **eigRead** window (`setContentProtection(true)` so `mss` sees straight through eigRead), single-instance lock, System Tray icon (`eigread-tray.png`), global hotkeys (`Ctrl+Shift+R`, `Ctrl+Shift+L`, `Ctrl+Shift+S`), auto-starts Ollama + serialized Python backend, and `powerMonitor` sleep/wake recovery. |
| `electron/preload.ts` | Safe IPC bridge (`backendUrl`, `wsUrl`, `onResume`, `resizeHeight`, `minimize`, `close`). |
| `src/App.tsx` & `src/styles.css` | **Aether Obsidian Glass** UI (obsidian-indigo squircle glass, `eigread.png` logo, ivory-lavender-gold wordmark, animated 4-bar equalizer, hairline progress track, clickable Open Windows dropdown, Crosshair picker, Context Mode pill, Scroll toggle, `âˆ’ / +` live speed stepper, and expandable Settings drawer). |
| `assets/` & `public/` | `eigread.png` (512Ã—512 transparent squircle), `eigread-tray.png` (32Ã—32), `eigread.ico` (multi-size Windows icon). |

---

## 4. Hard-Won Design Decisions & Invariants (DO NOT REGRESS)
1. **NO on-screen visual highlight overlay:** The user explicitly asked to remove all visual highlight overlays drawn over the screen. Keep the screen completely cleanâ€”do not re-add an overlay `BrowserWindow`.
2. **Keep `setContentProtection(true)` on `mainWindow`:** Ensures `mss` captures the document *underneath* eigRead rather than reading eigRead's own buttons (`Pause`, `Read`) or confusing scroll detection.
3. **Never reintroduce a one-way `passed_overlap` deduplication gate:** Always check *every* extracted sentence individually against the recent 45-sentence history (`is_sentence_duplicate`) so a single OCR typo can never cause a repeated paragraph loop.
4. **Never let blank white PDF pages fall back to reading tool sidebars:** In `book` mode, strictly exclude `rel_x2 <= 0.22`, `rel_x1 >= 0.80`, `rel_y1 < 0.095`, `rel_y2 > 0.935`, and keep hopping forward (up to 30 hops) until genuine unread text appears or the central PDF viewport stops moving (true EOF).
5. **Prioritize natural human speech & flow:**
   - Currency (`$2million` â†’ `"2 million dollars"`), years (`1937` â†’ `"nineteen thirty-seven"`, never confusing `$1937` or `1937 kg`), bare domains (`google.com` â†’ `"google dot com"`), phone numbers (grouped digits, never millions/billions).
   - Breath pauses: ~420 ms after full stop, ~880 ms after paragraph breaks (speed-scaled).
   - Gentle micro-scrolling + background lookahead scanning + 4-sentence pre-synthesized TTS cache = zero breaks between pages.
6. **Window switching:** Strictly sticky window lock; switch only via **`Ctrl+Shift+L`**, the **Target Crosshair (`âŒ–`)**, or the **Open Windows Dropdown** (never triple-click).
7. **Sleep/wake & shutdown stability:**
   - Always load compiled local `dist/index.html` by default (immune to Vite `ERR_NETWORK_IO_SUSPENDED`).
   - Always serialize `ensureBackendRunning()` using `/api/ping` (prevents `WinError 10048` respawn loops on wake).
   - Always guard `BrowserWindow` & `Tray` calls with `!win.isDestroyed()` so closing the app never throws `Object has been destroyed`.
8. **Always rebuild & verify after edits:** After modifying `desktop/src/` or `desktop/electron/`, run `npm run build` in `desktop/` so the installed Start Menu & Desktop shortcuts immediately pick up the new code.

---

## 5. Planned Next Milestones
1. **Offline Android Mobile App (`mobile-android/`):**
   - Native Kotlin app running 100% offline & \$0:
     - Floating bubble (`SYSTEM_ALERT_WINDOW`) + `MediaProjection` screen capture + `AccessibilityService` (`dispatchGesture`) for smooth auto-scrolling across any Android app.
     - Local TTS: **Kokoro-82M INT8** via **Sherpa-ONNX** (`com.k2fsa.sherpa.onnx:sherpa-onnx`).
     - Local Vision/OCR: Hybrid Google ML Kit OCR + **LiteRT-LM** (**Gemma 4 E2B** for 8 GB+ RAM phones, or **SmolVLM2 500M** for 4â€“6 GB RAM phones).
     - Port the exact same `normalizer` (currency, years, bare domains, phones) and `context_engine` (Chat, Email, Book, Web) rules to Kotlin.
2. **Optional Standalone Windows Installer:** Package with `electron-builder` + bundled Python runtime when ready to distribute `eigRead` to other Windows PCs.

