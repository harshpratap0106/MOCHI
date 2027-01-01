<div align="center">

<img src="assets/sprites/blue/idle_0.png" width="150" alt="Mochi Desktop Bird Companion" />

# 🐦 Mochi — Live Windows Desktop Bird Companion

**A tiny, voice-first 2D bird living on your Windows desktop — playing, chatting, cheering you on, and keeping you company with privacy-first local AI.**

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D4?style=for-the-badge&logo=windows&logoColor=white)](#quick-start)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](#quick-start)
[![Renderer](https://img.shields.io/badge/Renderer-Win32%20Alpha%20Overlay-38BDF8?style=for-the-badge)](#architecture)
[![Privacy](https://img.shields.io/badge/Privacy-DPAPI%20%7C%20Opt--In-10B981?style=for-the-badge)](#privacy--security)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B?style=for-the-badge)](LICENSE)

[**✨ Features**](#-features) · [**🎨 Mochi Showcase**](#-mochi-showcase) · [**🏗️ Architecture**](#%EF%B8%8F-architecture) · [**🚀 Quick Start**](#-quick-start) · [**🗣️ Voice Commands**](#%EF%B8%8F-interactive-command-cheat-sheet) · [**🛡️ Privacy**](#%EF%B8%8F-privacy--security)

</div>

---

## 🎨 Mochi Showcase

<div align="center">
  <table>
    <tr>
      <td align="center" width="25%"><img src="assets/sprites/blue/idle_0.png" width="96" alt="Idle"/><br/><b>Chill Idle</b></td>
      <td align="center" width="25%"><img src="assets/sprites/blue/headphones.png" width="96" alt="Headphones"/><br/><b>Music Vibes</b></td>
      <td align="center" width="25%"><img src="assets/sprites/blue/guitar.png" width="96" alt="Guitar"/><br/><b>Guitar Jam</b></td>
      <td align="center" width="25%"><img src="assets/sprites/blue/football.png" width="96" alt="Football"/><br/><b>Goal Net Match</b></td>
    </tr>
    <tr>
      <td align="center" width="25%"><img src="assets/sprites/blue/heart.png" width="96" alt="Heart"/><br/><b>Happy & Hearts</b></td>
      <td align="center" width="25%"><img src="assets/sprites/blue/water.png" width="96" alt="Hydration"/><br/><b>Hydration Care</b></td>
      <td align="center" width="25%"><img src="assets/sprites/blue/study.png" width="96" alt="Study Focus"/><br/><b>Study Buddy</b></td>
      <td align="center" width="25%"><img src="assets/sprites/blue/back.png" width="96" alt="Back Tail"/><br/><b>360° Back & Tail</b></td>
    </tr>
  </table>

  <details>
  <summary><b>🎨 Click to preview all 6 Feather Color Themes + Custom Props</b></summary>
  <br/>
  <table>
    <tr>
      <td align="center"><img src="assets/sprites/blue/idle_0.png" width="76" alt="Blue"/><br/><sub>Blue</sub></td>
      <td align="center"><img src="assets/sprites/pink/idle_0.png" width="76" alt="Pink"/><br/><sub>Pink</sub></td>
      <td align="center"><img src="assets/sprites/green/idle_0.png" width="76" alt="Green"/><br/><sub>Green</sub></td>
      <td align="center"><img src="assets/sprites/white/idle_0.png" width="76" alt="White"/><br/><sub>White</sub></td>
      <td align="center"><img src="assets/sprites/yellow/idle_0.png" width="76" alt="Yellow"/><br/><sub>Yellow</sub></td>
      <td align="center"><img src="assets/sprites/purple/idle_0.png" width="76" alt="Purple"/><br/><sub>Purple</sub></td>
      <td align="center"><img src="assets/custom_props/star_sticker.png" width="54" alt="Custom Sticker"/><br/><sub>Custom PNG Pack</sub></td>
    </tr>
  </table>
  </details>
</div>

---

## ✨ Features

<table>
<tr>
<td width="50%" valign="top">

### 🐦 Living Desktop Pet
- **Pure Win32 Transparency**: Per-pixel alpha (`UpdateLayeredWindow`) floats cleanly over any window across multi-monitor setups.
- **Autonomous Personality**: Walks along your taskbar, perches on active windows, peeks toward your cursor, auto-hides in fullscreen apps/games, and reacts with organic moods (`happy`, `sleepy`, `curious`, `mischievous`, `excited`, `calm`).
- **Slingshot Drag & Fling**: Pick up and toss Mochi across your screen with playful bird sound effects and bounce physics.
- **37 Expressions & 360° Spin**: Blinking, RMS audio-reactive lip-sync, flying, sleeping (`Zzz`), props (`guitar`, `headphones`, `water`, `heart`), and 8-frame turntable rotation.
- **Win32 Particle Bursts**: Click-through particles trigger dynamically — ❤️ **hearts** on petting, 🍓 **crumbs** when eating berries, 🎉 **confetti** on goals & finished timers, and ✨ **sparkles** on stickers/color switches.

### ⚽ Mini-Games & Interactive Care
- **Desktop Football Goal Net**: Spawn a real desktop Goal Net & clickable/throwable soccer ball — grab and fling the ball anywhere, watch Mochi fly after it, pass back, shoot for **GOALS**, and track live **Streak / Best Score**.
- **Cross-Screen Berry Fetch**: Toss a berry onto random spots across your screen so Mochi flies over and gobbles it.
- **Live Pet Care Meters**: Happiness gently cools down when Mochi is ignored and recovers through play, snacks, and petting.
- **Custom Sticker Pack (`assets/custom_props/`)**: Drop any transparent `.png` into `assets/custom_props/` and trigger it from **Mochi Hub** or by voice.

</td>
<td width="50%" valign="top">

### 🎙️ Voice, Lip-Sync & AI Brain
- **Wake-Word + Push-to-Talk**: Listens only when called (**"Mochi"** / **"Hey Mochi"**) or triggered via click / `Ctrl + M`.
- **Dual-Mic Auto-Fallback**: Remembers your primary + backup microphone with rolling ambient noise calibration.
- **Instant Barge-In**: Tap Mochi or say `"stop"` / `"wait"` anytime to cut speech mid-sentence.
- **Smart Intent & Answer Cards**: Solves math cleanly via AST, opens copyable study Answer Cards, fetches weather/facts when needed, and optionally connects to **Gemini**, **OpenAI**, or local **Ollama**.

### 🛠️ Focus, Media & Windows Helpers
- **Pomodoro & Distraction Guard**: Built-in floating 25-minute timer card + alerts if blocked distractions open during Study Mode.
- **Auto-Music Headphones & Battery Care**: Opt-in lightweight Win32 monitor detects Spotify/YouTube Music/VLC playback to put on headphones, and alerts if unplugged battery drops `<= 20%`.
- **Confidence App Launcher**: Scores installed apps/Start Menu shortcuts and asks for confirmation before launching ambiguous or partial matches.
- **Opt-In Screenshot & Screen Recorder**: Capture screenshots or MP4 recordings only after confirmation, with a visible `🔴 REC` indicator badge.
- **Visual Memory Manager**: Browse, delete, or export/restore redacted JSON backups anytime from Settings.

</td>
</tr>
</table>

---

## 🏗️ Architecture

Mochi separates OS-level rendering, audio threading, intent routing, and encrypted persistence into cleanly isolated modules:

```mermaid
flowchart TD
    classDef input fill:#0EA5E9,stroke:#0369A1,color:#ffffff,stroke-width:2px
    classDef logic fill:#6366F1,stroke:#4338CA,color:#ffffff,stroke-width:2px
    classDef store fill:#F59E0B,stroke:#B45309,color:#ffffff,stroke-width:2px
    classDef render fill:#10B981,stroke:#047857,color:#ffffff,stroke-width:2px

    User(["👤 User Voice, Text & Mouse Physics"]) -->|"Ctrl+M / 'Hey Mochi' / Hub / Drag"| VoiceIn["voice_engine.py (Dual-Mic & Barge-In)"]:::input
    User -->|"Click / Throw Ball / Hub"| AppCore["app.py (Main Tk & Win32 Loop)"]:::render

    VoiceIn -->|"Transcribed Text"| Brain["brain.py (Priority Intent Router & Guard)"]:::logic
    AppCore -->|"Typed Chat & Actions"| Brain

    Brain -->|"Factual Lookup / Optional LLM"| NetOrLLM["DuckDuckGo / Wikipedia / Gemini / OpenAI / Ollama"]:::input
    Brain -->|"OS Controls & Confidence Match"| PC["pc_controls.py (Apps, Media, Battery, Capture)"]:::logic
    Brain -->|"Mood & Care Events"| FSM["mood_fsm.py (PetState FSM & Care Decay)"]:::logic
    Brain <-->|"Atomic Read/Write & DPAPI"| Mem["memory_store.py (DPAPI Secrets & .bak Recovery)"]:::store

    FSM -->|"Sprite State & Decay"| AppCore
    Brain -->|"Reply + Action Event"| AppCore
    AppCore -->|"WAV + 30fps RMS Envelope"| VoiceOut["voice_engine.py (Async WinMM Speech & SFX)"]:::render
    AppCore -->|"BGRA DibSection Blit"| Win32["Win32 Overlays (Bird, Berry, Ball, Goal Net, Particle FX)"]:::render
```

<details>
<summary><b>📂 Module Breakdown (Click to expand)</b></summary>

| File | Responsibility |
|---|---|
| `app.py` | Win32 `UpdateLayeredWindow` renderer, drag/fling physics, Football Goal Net mini-game, particle burst overlay (`fx_hwnd`), Hub/Context cards, and Settings UI |
| `brain.py` | Priority intent router, word-boundary question shield, safe AST math, confirmation gate, and optional LLM client |
| `pc_controls.py` | Multi-monitor & fullscreen detector, confidence app matcher, battery/music state scan, screenshot tool, and MP4 screen recorder |
| `voice_engine.py` | Thread-safe PortAudio Dual-Mic listener (`_PA_LOCK`), speech synthesis, 30fps RMS lip-sync envelope, sound effects, and barge-in |
| `mood_fsm.py` | `PetState` finite state machine, organic mood shifts, idle Happiness/Energy decay, and coding streak tracker |
| `memory_store.py` | Atomic JSON + `.bak` recovery store, strict Windows DPAPI secret encryption (`SecretEncryptionError`), and redacted backup export/restore |
| `sprite_builder.py` | Procedural 37-sprite generator across 6 feather themes |
| `build_exe.ps1` | 1-click PyInstaller build script producing `dist/Mochi/Mochi.exe` and `Mochi-Windows-Portable.zip` |

</details>

---

## 🚀 Quick Start

### Option A: 1-Click Portable `.exe` *(No Python Required)*
1. Download **`Mochi-Windows-Portable.zip`** from [**GitHub Releases**](../../releases), extract the folder, and double-click **`Mochi.exe`**.
2. Or build the portable binary locally yourself:
   ```powershell
   .\build_exe.ps1
   ```
   *(Creates `dist\Mochi\Mochi.exe` and `dist\Mochi-Windows-Portable.zip` — also built automatically by [GitHub Actions](.github/workflows/release-exe.yml) on every `v*` tag push.)*

### Option B: Run from Python Source

<details>
<summary><b>Click to expand developer setup steps (Windows 10 / 11)</b></summary>

1. Install Python 3.10+ and dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
2. *(Optional)* Regenerate sprites from `assets/original.jpg`:
   ```powershell
   python sprite_builder.py
   ```
3. Launch Mochi:
   ```powershell
   pythonw app.py
   ```
4. *(Optional)* Create Desktop & Start Menu shortcuts:
   ```powershell
   python install_companion.py
   ```

</details>

---

## 🗣️ Interactive Command Cheat Sheet

<details>
<summary><b>Click to explore voice & chat commands</b></summary>

| Category | Example Commands |
|---|---|
| **Play & Props** | `"feed berry"`, `"play football"`, `"play guitar"`, `"wear headphones"`, `"i love you"`, `"drink water"`, `"give mochi star sticker"` |
| **Movement & Faces** | `"fly mochi"`, `"spin around"`, `"show your back"`, `"jump mochi"`, `"dance"`, `"sleep mochi"`, `"wake up"`, `"happy face"`, `"angry face"` |
| **Productivity & PC** | `"start 25 min timer"`, `"study mode on"`, `"stop me from opening instagram"`, `"take screenshot"`, `"record screen"`, `"battery"` |
| **Apps & Answers** | `"open notepad"`, `"open youtube in chrome"`, `"what is recursion"`, `"calculate 15% of 240"`, `"explain this"` *(reads clipboard on demand)* |
| **Memory** | `"my goal is learn Python"`, `"remember my birthday is 5 May"`, `"what are my goals"`, `"remember this conversation"` |

</details>

---

## 🛡️ Privacy & Security

- **Guaranteed DPAPI Key Encryption**: Optional API keys (`gemini_api_key`, `openai_api_key`) are encrypted at rest with Windows DPAPI (`CryptProtectData`); `protect_secret()` refuses plaintext fallback if encryption fails and strips secrets from backups.
- **No Silent Spying or Hidden Chat Logs**: Microphone, Study Mode, Screen Recording (`🔴 REC` badge), and persistent Chat History (`log_transcripts: False`) are all strictly opt-in; disabling transcript logging keeps recent turns ephemeral in RAM without saving to `memory.json`.
- **Safe File & Command Boundaries**: Sensitive directories (`.ssh`, `.aws`, `.gnupg`, `.env`) are blocked; app launching uses confidence scoring with confirmation on ambiguous matches; personal files (`config.json`, `memory.json`, logs, and local launchers) stay untracked via [.gitignore](.gitignore).

---

## 🗺️ Roadmap (`v1.1+`)
- [ ] **Drag-and-Drop File Explainer**: Drop `.pdf`, `.txt`, or `.py` logs directly onto Mochi for instant summaries & fixes.
- [ ] **On-Demand Screen Error Help (Opt-In Vision)**: Ask *"what is this error?"* to analyze one explicit frame with vision AI.
- [ ] **One-Command Workspace Modes**: `"Coding Mode"` / `"Study Mode"` launching preferred apps, timer, and focus rules together.
- [ ] **Offline `faster-whisper` Toggle** & community **Drop-In Skills (`plugins/*.py`)**.

## 📄 License
Released under the [MIT License](LICENSE).
