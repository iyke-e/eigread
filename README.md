# eigRead

**eigRead** is a **$0-cost, 100% open-source, offline-first AI screen narrator** for **Windows** and **Android**.

It isolates only the real content you want to read (PDF books, web articles, WhatsApp/Telegram chats, emails) — skipping toolbars, bookmark sidebars, inbox lists, timestamps, phone numbers, and watermarks — and reads it aloud in a warm, natural human voice (**Kokoro v1.0 Studio**, 100% local & offline) with smooth teleprompter auto-scrolling.

---

## Download & Install

Grab the latest ready-to-install build directly from **GitHub Releases** (no terminal or Python setup required):

| Platform | Direct Download | Requirements |
| :--- | :--- | :--- |
| **Windows (10 / 11)** | [**Download eigRead-Setup-Windows.exe**](https://github.com/iyke-e/eigread/releases/latest/download/eigRead-Setup-Windows.exe) | Windows 10/11 64-bit |
| **Android (8.0+)** | [**Download eigRead-android.apk**](https://github.com/iyke-e/eigread/releases/latest/download/eigRead-android.apk) | Android 8.0+ (ARM64 / ARMv7) |
| **All Releases** | [**View all versions on GitHub Releases**](https://github.com/iyke-e/eigread/releases) | Release notes & checksums |

### Installing on Windows
1. Download [**eigRead-Setup-Windows.exe**](https://github.com/iyke-e/eigread/releases/latest/download/eigRead-Setup-Windows.exe) and double-click to install.
   - *(If Windows SmartScreen shows a warning for an unsigned open-source installer, click **More info → Run anyway**.)*
2. Launch **eigRead** from your **Start Menu** or **Desktop** shortcut.
3. On first play, eigRead automatically downloads the offline **Kokoro-82M** voice (~337 MB) once, then works 100% offline forever.
4. *(Optional)* Install [Ollama](https://ollama.com) with `ollama pull gemma4:e4b` for local offline chart/diagram descriptions, or pick a free Gemini / OpenRouter key in Settings.

### Installing on Android
1. Download [**eigRead-android.apk**](https://github.com/iyke-e/eigread/releases/latest/download/eigRead-android.apk) on your phone and tap the file to install.
   - *(If prompted, allow **Install unknown apps** for your browser.)*
2. Open **eigRead**:
   - Tap **Download Kokoro v1.0 Studio (~334 MB)** once over Wi-Fi for the natural human voice (100% Airplane-Mode offline afterward).
   - Allow **Floating Pill Over Apps** and **Smooth Auto-Scroll Service** *(on Android 13+, if Accessibility is restricted for sideloaded apps, go to **App Info → ⋮ → Allow restricted settings** first)*.
3. Tap **Start Floating eigRead** → **Start now**, switch to any book, chat, email, or article, and tap **`▶`** on the floating pill.

---

## Key Features
- **Context-Aware Content Isolation:** Automatically detects **Book / PDF**, **Chat** (WhatsApp, Telegram, Slack, Discord), **Email** (Gmail, Outlook, Proton), and **Web Articles**, skipping UI chrome, sidebars, timestamps, and watermarks.
- **Natural Human Speech & Cadence:** Local **Kokoro v1.0** neural TTS with smart speech normalization (`$2million` → *"2 million dollars"*, `1937` → *"nineteen thirty-seven"*, `google.com` → *"google dot com"*, grouped phone digits, math chains) and natural sentence/paragraph breathing pauses.
- **Zero-Break Teleprompter Flow:** Gentle micro-scrolling with background lookahead scanning and multi-sentence audio prefetching — plus automatic active-reading scroll lock on Windows so accidental touchpad bumps never disturb your place.
- **Adaptive Android Hardware Tiers:** Automatically inspects phone RAM, free storage, and CPU cores to pick **Lite**, **Balanced**, or **Pro** (and steps down gracefully on low memory) so budget phones stay smooth.
- **100% Offline & $0 Forever:** No subscriptions, no accounts, no cloud tracking, and no text or screenshots ever leave your device.

---

## Windows Global Hotkeys
- `Ctrl+Shift+L` — Lock onto the active window & switch reading to it immediately
- `Ctrl+Shift+R` — Start / Pause / Resume reading
- `Ctrl+Shift+S` — Stop reading

---

## Building from Source (Developers)

### Windows Backend & Desktop UI
```powershell
# 1. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m unittest discover -s tests -t . -v

# 2. Desktop UI
cd ..\desktop
npm install
npm run build
npm start
```

### Android App (`mobile-android/`)
```powershell
# 1. Download Sherpa-ONNX v1.13.8 AAR (with built-in espeak-ng) into mobile-android/app/libs/
Invoke-WebRequest `
  -Uri "https://github.com/k2-fsa/sherpa-onnx/releases/download/v1.13.8/sherpa-onnx-1.13.8.aar" `
  -OutFile "mobile-android/app/libs/sherpa-onnx.aar"

# 2. Run unit tests & build APK
cd mobile-android
gradle testDebugUnitTest assembleRelease
```
