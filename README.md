# Mochi — Live Windows Desktop Bird Companion

An interactive, voice-first 2D Windows desktop companion built with a pure Win32 per-pixel alpha overlay (`UpdateLayeredWindow`), 37 expressive bird animations, natural & playful English speech, mini-games, and privacy-first PC assistant tools.

## Highlights (`v1.0`)
- **Always-On-Top Transparent Bird**: Floats over any app across multi-monitor desktops, perches cleanly on active windows, walks along the taskbar, auto-hides during fullscreen apps/videos/games, and supports slingshot drag-and-fling physics with sound effects.
- **37 Expressions, Particle Bursts & 360° Spin (6 Color Themes)**: Idle, blinking, audio-reactive lip-sync, flying, waving, happy, laughing, angry, sad, study glasses, sleeping (`Zzz`), props (`heart`, `guitar`, `football`, `headphones`, `water`), **live Win32 particle bursts** (`hearts` on petting, `crumbs` on eating berries, `confetti` on football goals & Pomodoro finish, `sparkles` on stickers/color switch), and 8-frame 360° spin (`turn_0..7` + `back` with tail) in `blue`, `pink`, `green`, `white`, `yellow`, and `purple`.
- **Desktop Football Goal Net Mini-Game**: Trigger `"play football"` (or click **⚽ Ball**) to spawn a real desktop Goal Net and a clickable, throwable football. Grab and throw the ball anywhere to make Mochi fly after it, pass back, shoot for **GOALS**, and track live **Streak / Best Score**.
- **Cross-Screen Berry Fetch**: Say `"feed mochi"` / `"feed berry"` (or click **🍓 Feed Berry**) — berries appear in random spots across your screen so Mochi flies over and gobbles them cleanly.
- **Custom Stickers / Props Pack (`assets/custom_props/`)**: Drop any transparent `.png` (e.g., `coffee.png`, `star_sticker.png`) into `assets/custom_props/` and activate it from **Mochi Hub** or by voice (`"give mochi star sticker"`).
- **Auto-Music Headphones & Low-Battery Care**: Opt-in lightweight Win32 check puts headphones on Mochi when Spotify/YouTube Music/VLC plays (`🎧 Auto-Headphones on Music`) and alerts you kindly if laptop battery drops `<= 20%` unplugged.
- **Natural Voice, Dual-Mic Fallback & Barge-In**:
  - Wake-word gated (**"Mochi"** / **"Hey Mochi"**) or click / `Ctrl + M` to talk.
  - Supports **Primary + Saved Backup Microphone** with rolling ambient calibration and instant speech barge-in (`"stop"` / tap Mochi).
- **Productivity, Screen Capture & Visual Memory**:
  - **Pomodoro Study Timer & Distraction Guard** + **Visual Memory Manager** with redacted **Export / Restore Backup**.
  - **Opt-In Screenshot & Screen Recorder** (voice confirmation gate + visible `🔴 REC` pill badge when recording).
  - **Apps, Folders, Math, Clipboard & Optional AI**: Safe AST arithmetic, local app-first launcher, weather briefings, and optional Gemini / OpenAI / Ollama support.

## Privacy & Security Design
- **Guaranteed DPAPI Secret Encryption**: API keys entered in Settings are encrypted at rest via Windows DPAPI (`CryptProtectData`); `protect_secret()` refuses plaintext fallback if encryption fails, and secrets are always redacted from backups.
- **No Silent Spying or Unwanted Chat Logging**: Microphone, Study Mode, Screen Recording, and Chat History persistence (`log_transcripts: False`) are strictly opt-in; disabling transcript logging keeps turns ephemeral in RAM and never appends them to `memory.json`.
- **Safe App & File Boundaries**: Application launching uses confidence-based scoring and asks for confirmation on partial/ambiguous matches; sensitive directories (`.ssh`, `.aws`, `.gnupg`, `.env`) are blocked; high-impact OS actions require explicit confirmation when enabled; `config.json`, `memory.json`, logs, and local launchers are excluded via `.gitignore`.

## Setup (Windows 10 / 11)

### Option A: 1-Click Portable `.exe` (No Python Needed)
1. Download **`Mochi-Windows-Portable.zip`** from the [GitHub Releases](../../releases) page, unzip it, and double-click **`Mochi.exe`**.
2. Or build the portable `.exe` yourself locally:
   ```powershell
   .\build_exe.ps1
   ```
   This creates `dist\Mochi\Mochi.exe` and `dist\Mochi-Windows-Portable.zip` (also built automatically by GitHub Actions on every `v*` tag push).

### Option B: Run from Python Source
1. Install Python 3.10+ and dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
2. Build sprites (or use the included sprites under `assets/sprites/`):
   ```powershell
   python sprite_builder.py
   ```
3. Launch Mochi:
   ```powershell
   pythonw app.py
   ```
   Or create Desktop / Start Menu shortcuts with:
   ```powershell
   python install_companion.py
   ```

## Architecture
- `app.py` — Win32 `UpdateLayeredWindow` renderer, physics, Football Goal Net mini-game, multi-monitor perching, fullscreen hide, Hub/Context cards, and Settings UI.
- `brain.py` — Priority intent router, safe AST math, local conversational replies, LLM integration, and distraction guard.
- `pc_controls.py` — Multi-monitor geometry, fullscreen detection, battery & music player status, Start Menu / App launcher, screenshots, and MP4 screen recorder.
- `voice_engine.py` — Async speech synthesis, RMS lip-sync envelope, sound effects, barge-in cancellation, and Dual-Mic rolling-calibration listener.
- `mood_fsm.py` — Autonomous mood state machine (`PetState`), Pet Care stats, and coding streak tracker.
- `memory_store.py` — Atomic JSON + `.bak` recovery store, DPAPI key protection, and redacted backup export/restore.
- `sprite_builder.py` — Procedural 37-sprite generator across 6 feather themes.

## Roadmap (`v1.1+`)
- **Drag-and-Drop File & Error Explainer**: Drop `.pdf`, `.txt`, or `.py` logs directly onto Mochi for instant summaries/fixes.
- **On-Demand Screen Error Help (Opt-In Vision)**: Ask *"what is this error?"* to analyze a single explicit screenshot with Gemini Vision.
- **One-Command Workspace Modes**: `"Coding Mode"` / `"Study Mode"` launching preferred apps, timer, and focus rules in one command.
- **Offline `faster-whisper` Speech Toggle** & community **Drop-In Skills (`plugins/*.py`)**.

## License
Released under the [MIT License](LICENSE).
