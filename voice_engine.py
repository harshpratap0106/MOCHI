"""Vivi-style cute hatchling voice (gTTS + WinRT MediaTranscoder + OLA pitch shift + winsound),
thread-safe WinMM BirdSFX, and calibrated Intel SST mic listener."""

from __future__ import annotations

import base64
from collections import deque
import io
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional
import winsound

from gtts import gTTS
import numpy as np
from scipy.io import wavfile
import sounddevice as sd
import speech_recognition as sr


_PS_TRANSCODE_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -AssemblyName System.Speech

$asTaskOp = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
Function Await($WinRtTask, $ResultType) {
    $m = $asTaskOp.MakeGenericMethod($ResultType)
    $t = $m.Invoke($null, @($WinRtTask))
    $t.Wait(-1) | Out-Null
    $t.Result
}

[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.MediaProperties.MediaEncodingProfile, Windows.Media.MediaProperties, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Transcoding.MediaTranscoder, Windows.Media.Transcoding, ContentType=WindowsRuntime] | Out-Null

$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Rate = -1
$synth.Volume = 95
$voices = $synth.GetInstalledVoices() | Where-Object { $_.Enabled }
$pref = $voices | Where-Object { $_.VoiceInfo.Culture.Name -like 'en-*' -and ($_.VoiceInfo.Name -match 'Zira|Aria|Jenny|Hazel|Heera') } | Select-Object -First 1
if ($pref) { $synth.SelectVoice($pref.VoiceInfo.Name) }
Write-Output ("READY:" + $synth.Voice.Name)
[Console]::Out.Flush()

while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line -or $line -eq 'QUIT') { break }
    if ($line.StartsWith('MP3TOWAV:')) {
        $parts = $line.Substring(9) -split '\|', 2
        $inPath = $parts[0]
        $outPath = $parts[1]
        try {
            $inFile = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($inPath)) ([Windows.Storage.StorageFile])
            $outDir = Split-Path -Parent $outPath
            $outName = Split-Path -Leaf $outPath
            $folder = Await ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync($outDir)) ([Windows.Storage.StorageFolder])
            $outFile = Await ($folder.CreateFileAsync($outName, [Windows.Storage.CreationCollisionOption]::ReplaceExisting)) ([Windows.Storage.StorageFile])
            $profile = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateWav([Windows.Media.MediaProperties.AudioEncodingQuality]::Low)
            $tc = New-Object Windows.Media.Transcoding.MediaTranscoder
            $prep = Await ($tc.PrepareFileTranscodeAsync($inFile, $outFile, $profile)) ([Windows.Media.Transcoding.PrepareTranscodeResult])
            if ($prep.CanTranscode) {
                $op = $prep.TranscodeAsync()
                while ($op.Status.ToString() -eq 'Started') { Start-Sleep -Milliseconds 10 }
                $ok = ($op.Status.ToString() -eq 'Completed')
                try { $op.Close() } catch {}
                if ($ok) { Write-Output "WAV_OK" } else { Write-Output "WAV_ERR" }
            } else {
                Write-Output "WAV_ERR"
            }
            $tc = $null; $prep = $null; $inFile = $null; $outFile = $null
            [GC]::Collect()
        } catch {
            Write-Output "WAV_ERR"
        }
        [Console]::Out.Flush()
        continue
    }
    if ($line.StartsWith('SAPIWAV:')) {
        $parts = $line.Substring(8) -split '\|', 2
        $outPath = $parts[0]
        $b64 = $parts[1]
        try {
            $bytes = [Convert]::FromBase64String($b64)
            $text = [System.Text.Encoding]::UTF8.GetString($bytes)
            $synth.SetOutputToWaveFile($outPath)
            $synth.Speak($text)
            $synth.SetOutputToNull()
            Write-Output "WAV_OK"
        } catch {
            Write-Output "WAV_ERR"
        }
        [Console]::Out.Flush()
    }
}
$synth.Dispose()
"""

# Voice profiles: (label, semitones, gTTS_tld, speed_mul)
VOICE_PROFILES: dict[str, tuple[str, float, str, float]] = {
    "playful_fast": ("Playful Bouncy", 3.3, "com", 1.11),
    "natural": ("Natural Calm", 0.0, "com", 1.00),
}
VOICE_STYLE_SEMITONES: dict[str, float] = {k: v[1] for k, v in VOICE_PROFILES.items()}


def _samples_to_wav_bytes(samples: np.ndarray, sr: int = 22050) -> bytes:
    pcm16 = np.clip(samples * 32767.0, -32767, 32767).astype(np.int16)
    buf = io.BytesIO()
    wavfile.write(buf, sr, pcm16)
    return buf.getvalue()


def pitch_shift_ola(audio: np.ndarray, sr: int, semitones: float) -> np.ndarray:
    """Fast time-domain OLA pitch shift preserving natural speaking speed without robotic artifacts."""
    if abs(semitones) < 0.1 or len(audio) < 512:
        return audio
    factor = 2.0 ** (semitones / 12.0)

    # 1. Time-stretch by `factor` using Hann-windowed overlap-add (so resampling back keeps 1.0x speed)
    win_size = int(sr * 0.032)  # 32ms window
    if win_size % 2 == 1:
        win_size += 1
    hop_out = win_size // 4
    hop_in = max(1, int(round(hop_out / factor)))
    hann = np.hanning(win_size).astype(np.float32)

    n_frames = max(1, (len(audio) - win_size) // hop_in)
    out_len = n_frames * hop_out + win_size
    stretched = np.zeros(out_len, dtype=np.float32)
    norm = np.zeros(out_len, dtype=np.float32)

    for i in range(n_frames):
        s_in = i * hop_in
        s_out = i * hop_out
        frame = audio[s_in:s_in + win_size]
        if len(frame) < win_size:
            break
        stretched[s_out:s_out + win_size] += frame * hann
        norm[s_out:s_out + win_size] += hann * hann

    valid = norm > 1e-4
    stretched[valid] /= norm[valid]

    # 2. Resample stretched signal back to original length -> raises pitch by `factor` at original speed!
    target_len = max(1, int(round(len(stretched) / factor)))
    x_old = np.linspace(0.0, 1.0, len(stretched), endpoint=False)
    x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
    shifted = np.interp(x_new, x_old, stretched).astype(np.float32)
    return shifted


class BirdSFX:
    """Thread-safe Windows WinMM sound effects (never touches PortAudio/sounddevice!)."""

    _CACHE: dict[str, Path] = {}
    _SFX_DIR: Optional[Path] = None

    @classmethod
    def _store_sfx(cls, key: str, wav_bytes: bytes) -> Path:
        if cls._SFX_DIR is None:
            cls._SFX_DIR = Path(tempfile.gettempdir()).resolve() / "mochi_sfx"
            cls._SFX_DIR.mkdir(parents=True, exist_ok=True)
        path = cls._SFX_DIR / f"sfx_{key}.wav"
        path.write_bytes(wav_bytes)
        return path

    @classmethod
    def _init_cache(cls) -> None:
        if cls._CACHE:
            return
        sr = 22050
        # happy chirp
        p1 = []
        for f0, f1, dur in [(1550, 2350, 0.065), (1850, 2650, 0.070)]:
            t = np.linspace(0, dur, int(sr * dur), endpoint=False)
            freq = np.linspace(f0, f1, len(t))
            env = np.sin(np.pi * t / dur)
            p1.append(0.18 * env * np.sin(2 * np.pi * np.cumsum(freq) / sr))
            p1.append(np.zeros(int(sr * 0.022)))
        cls._CACHE["happy"] = cls._store_sfx("happy", _samples_to_wav_bytes(np.concatenate(p1), sr))

        # wheee slingshot
        dur = 0.28
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        freq = 1200 + 1150 * np.sin(np.pi * (t / dur) ** 0.8) + 120 * np.sin(2 * np.pi * 24 * t)
        env = np.sin(np.pi * t / dur) ** 0.7
        cls._CACHE["wheee"] = cls._store_sfx("wheee", _samples_to_wav_bytes(0.20 * env * np.sin(2 * np.pi * np.cumsum(freq) / sr), sr))

        # angry squawk
        dur = 0.16
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        freq = np.linspace(920, 440, len(t)) + 70 * np.sin(2 * np.pi * 45 * t)
        env = np.sin(np.pi * t / dur)
        wave = np.tanh(2.2 * np.sin(2 * np.pi * np.cumsum(freq) / sr))
        cls._CACHE["angry"] = cls._store_sfx("angry", _samples_to_wav_bytes(0.18 * env * wave, sr))

        # sleepy coo
        dur = 0.25
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        freq = np.linspace(1350, 760, len(t))
        env = np.sin(np.pi * t / dur)
        cls._CACHE["sleep"] = cls._store_sfx("sleep", _samples_to_wav_bytes(0.14 * env * np.sin(2 * np.pi * np.cumsum(freq) / sr), sr))

        # quick pickup peep ("peep!") when grabbed/dragged
        dur = 0.09
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        freq = np.linspace(1650, 2600, len(t))
        env = np.sin(np.pi * t / dur)
        cls._CACHE["pickup"] = cls._store_sfx("pickup", _samples_to_wav_bytes(0.16 * env * np.sin(2 * np.pi * np.cumsum(freq) / sr), sr))

        # tiny sneeze ("achoo!")
        dur = 0.14
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        noise = np.random.default_rng(42).normal(0, 0.25, len(t))
        env = np.exp(-18 * t) * np.sin(np.pi * t / dur)
        tone = 0.14 * np.sin(2 * np.pi * np.linspace(1400, 600, len(t)) * t)
        cls._CACHE["sneeze"] = cls._store_sfx("sneeze", _samples_to_wav_bytes((noise * 0.35 + tone) * env, sr))

        # warm acoustic guitar chord strum
        dur = 0.45
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        chord = sum(np.sin(2 * np.pi * f * t) * np.exp(-4.5 * t) for f in (261.6, 329.6, 392.0, 523.3))
        cls._CACHE["guitar"] = cls._store_sfx("guitar", _samples_to_wav_bytes(0.08 * chord, sr))

        # sweet heart chime
        dur = 0.28
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        chime = np.sin(2 * np.pi * 1046.5 * t) * np.exp(-6 * t) + 0.8 * np.sin(2 * np.pi * 1318.5 * np.maximum(0, t - 0.08)) * np.exp(-6 * np.maximum(0, t - 0.08))
        cls._CACHE["heart"] = cls._store_sfx("heart", _samples_to_wav_bytes(0.14 * chime, sr))

    @classmethod
    def _play(cls, key: str) -> None:
        try:
            cls._init_cache()
            wav_path = cls._CACHE.get(key)
            if wav_path and wav_path.exists():
                winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception:
            pass

    @classmethod
    def chirp_happy(cls) -> None:
        cls._play("happy")

    @classmethod
    def chirp_wheee(cls) -> None:
        cls._play("wheee")

    @classmethod
    def chirp_angry(cls) -> None:
        cls._play("angry")

    @classmethod
    def chirp_sleep(cls) -> None:
        cls._play("sleep")

    @classmethod
    def chirp_pickup(cls) -> None:
        cls._play("pickup")

    @classmethod
    def chirp_sneeze(cls) -> None:
        cls._play("sneeze")

    @classmethod
    def chirp_guitar(cls) -> None:
        cls._play("guitar")

    @classmethod
    def chirp_heart(cls) -> None:
        cls._play("heart")


class SpeechSpeaker:
    """Cute Vivi-style hatchling voice using gTTS + WinRT WAV transcode + OLA pitch-shift + WinMM playback."""

    def __init__(
        self,
        on_talk_start: Optional[Callable[[], None]] = None,
        on_talk_end: Optional[Callable[[], None]] = None,
        on_talk_level: Optional[Callable[[float], None]] = None,
        voice_style: str = "natural",
    ) -> None:
        self.on_talk_start = on_talk_start
        self.on_talk_end = on_talk_end
        self.on_talk_level = on_talk_level
        self.voice_style = voice_style if voice_style in VOICE_STYLE_SEMITONES else "natural"
        self.is_speaking = False
        self.voice_name = "Vivi Hatchling English"
        self.last_spoken_text = ""
        self.last_spoken_at = 0.0
        self._queue: queue.Queue[Optional[str]] = queue.Queue(maxsize=8)
        self._proc: Optional[subprocess.Popen[str]] = None
        self._wav_ready = threading.Event()
        self._wav_ok = False
        self._cancel_play = threading.Event()
        self._stop_flag = False
        self._tmp_dir = Path(tempfile.gettempdir()).resolve() / "mochi_tts"
        self._tmp_dir.mkdir(parents=True, exist_ok=True)
        self._start_worker()

    def _start_worker(self) -> None:
        creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        encoded = base64.b64encode(_PS_TRANSCODE_SCRIPT.encode("utf-16le")).decode("ascii")
        self._proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=creation_flags,
        )
        threading.Thread(target=self._reader_loop, daemon=True).start()
        self._writer_thread = threading.Thread(target=self._writer_loop, daemon=True)
        self._writer_thread.start()

    def _reader_loop(self) -> None:
        if not self._proc or not self._proc.stdout:
            return
        for raw_line in self._proc.stdout:
            line = raw_line.strip()
            if line.startswith("READY:"):
                self.voice_name = line[6:]
            elif line == "WAV_OK":
                self._wav_ok = True
                self._wav_ready.set()
            elif line == "WAV_ERR":
                self._wav_ok = False
                self._wav_ready.set()

    def _synth_wav_bytes(self, text: str, idx: int) -> Optional[tuple[bytes, list[float]]]:
        # Use unique filenames per turn so WinRT MediaTranscoder never collides on an open handle
        mp3_path = self._tmp_dir / f"in_{idx}.mp3"
        wav_path = self._tmp_dir / f"out_{idx}.wav"
        sapi_path = self._tmp_dir / f"sapi_{idx}.wav"
        for old_idx in (idx - 6,):
            if old_idx >= 0:
                for p in (self._tmp_dir / f"in_{old_idx}.mp3", self._tmp_dir / f"out_{old_idx}.wav", self._tmp_dir / f"sapi_{old_idx}.wav"):
                    try:
                        if p.exists():
                            p.unlink()
                    except Exception:
                        pass

        _, semi, tld, speed_mul = VOICE_PROFILES.get(self.voice_style, VOICE_PROFILES["natural"])
        got_mp3 = False
        try:
            gTTS(text=text, lang="en", tld=tld, slow=False).save(str(mp3_path))
            got_mp3 = mp3_path.exists() and mp3_path.stat().st_size > 200
        except Exception:
            got_mp3 = False

        if not self._proc or self._proc.poll() is not None:
            self._start_worker()
        if not self._proc or not self._proc.stdin:
            return None

        target_wav = wav_path
        self._wav_ready.clear()
        self._wav_ok = False
        try:
            if got_mp3:
                self._proc.stdin.write(f"MP3TOWAV:{mp3_path}|{wav_path}\n")
                self._proc.stdin.flush()
                if not self._wav_ready.wait(timeout=12) or not self._wav_ok or not wav_path.exists():
                    got_mp3 = False
            if not got_mp3:
                target_wav = sapi_path
                self._wav_ready.clear()
                self._wav_ok = False
                b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
                self._proc.stdin.write(f"SAPIWAV:{sapi_path}|{b64}\n")
                self._proc.stdin.flush()
                if not self._wav_ready.wait(timeout=12) or not self._wav_ok or not sapi_path.exists():
                    return None
        except OSError:
            return None

        try:
            sr, samples = wavfile.read(str(target_wav))
        except Exception:
            return None

        if samples.dtype == np.int16:
            audio = samples.astype(np.float32) / 32768.0
        elif samples.dtype == np.uint8:
            audio = (samples.astype(np.float32) - 128.0) / 128.0
        else:
            audio = samples.astype(np.float32)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)

        # Trim tiny leading/trailing silence for snappy response!
        non_silent = np.where(np.abs(audio) > 0.01)[0]
        if len(non_silent) > 0:
            s0 = max(0, int(non_silent[0]) - int(sr * 0.04))
            s1 = min(len(audio), int(non_silent[-1]) + int(sr * 0.08))
            audio = audio[s0:s1]

        _, semi, _, speed_mul = VOICE_PROFILES.get(self.voice_style, VOICE_PROFILES["natural"])
        if abs(semi) > 0.1:
            audio = pitch_shift_ola(audio, sr, semi)
        play_sr = max(8000, int(round(sr * speed_mul)))
        fade_len = min(len(audio) // 6, max(1, int(play_sr * 0.012)))
        if fade_len > 1:
            ramp = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
            audio[:fade_len] *= ramp
            audio[-fade_len:] *= ramp[::-1]
        audio = np.tanh(audio * 1.12) * 0.90

        # Compute 30fps RMS envelope for true audio-reactive beak lip-sync
        hop = max(1, int(play_sr / 30))
        env: list[float] = []
        for pos in range(0, len(audio), hop):
            seg = audio[pos:pos + hop]
            rms = float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
            env.append(min(1.0, rms * 5.2))
        return _samples_to_wav_bytes(audio, play_sr), env

    def _writer_loop(self) -> None:
        idx = 0
        while not self._stop_flag:
            item = self._queue.get()
            if item is None:
                break
            chirp = False
            text = item
            if text.startswith("CHIRP|"):
                chirp = True
                text = text[6:]

            self.last_spoken_text = text
            self._cancel_play.clear()

            synth_res = self._synth_wav_bytes(text, idx)
            idx += 1
            if not synth_res or self._cancel_play.is_set() or self._stop_flag:
                if not self._stop_flag and self.on_talk_end:
                    self.on_talk_end()
                continue

            wav_bytes, env = synth_res
            if chirp:
                BirdSFX.chirp_happy()
                time.sleep(0.14)

            self.is_speaking = True
            if self.on_talk_start:
                self.on_talk_start()
            try:
                # Write to a temp WAV file so WinMM supports SND_FILENAME | SND_ASYNC + 0ms PlaySound(None, 0) barge-in
                play_wav = self._tmp_dir / f"play_{idx}.wav"
                play_wav.write_bytes(wav_bytes)
                old_play = self._tmp_dir / f"play_{idx - 6}.wav"
                if old_play.exists():
                    try:
                        old_play.unlink()
                    except Exception:
                        pass
                winsound.PlaySound(str(play_wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
                for level in env:
                    if self._cancel_play.is_set() or self._stop_flag:
                        winsound.PlaySound(None, 0)
                        break
                    if self.on_talk_level:
                        self.on_talk_level(level)
                    time.sleep(0.033)
            except Exception:
                pass
            finally:
                self.is_speaking = False
                self.last_spoken_at = time.time()
                if self.on_talk_level:
                    self.on_talk_level(0.0)
                if self.on_talk_end:
                    self.on_talk_end()

    def speak(self, text: str, interrupt: bool = True, chirp: bool = False) -> None:
        clean = re.sub(r"[*_`#~]+", "", text)
        clean = re.sub(r"[\U00010000-\U0010ffff]", "", clean)
        clean = " ".join(clean.strip().split())
        if not clean:
            return
        if interrupt:
            self.stop_speaking()
        try:
            self._queue.put_nowait(("CHIRP|" if chirp else "") + clean)
        except queue.Full:
            pass

    def stop_speaking(self) -> None:
        self._cancel_play.set()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass
        self.is_speaking = False

    def set_voice_style(self, style: str) -> None:
        if style not in VOICE_STYLE_SEMITONES:
            style = "natural"
        self.voice_style = style

    def close(self) -> None:
        self._stop_flag = True
        self.stop_speaking()
        self._queue.put(None)
        if getattr(self, "_writer_thread", None) is not None:
            try:
                self._writer_thread.join(timeout=0.5)
            except Exception:
                pass
        if self._proc and self._proc.stdin and self._proc.poll() is None:
            try:
                self._proc.stdin.write("QUIT\n")
                self._proc.stdin.flush()
                self._proc.terminate()
            except OSError:
                pass


_PA_LOCK = threading.RLock()
_ACTIVE_STREAMS = 0


def list_usable_microphones(refresh: bool = False) -> list[dict[str, Any]]:
    """Return usable Windows input microphones (excluding WDM-KS blocking-unsupported endpoints)."""
    with _PA_LOCK:
        # Never call Pa_Terminate while another stream is open (prevents 0xc0000374 heap corruption)
        if refresh and _ACTIVE_STREAMS == 0:
            try:
                sd._terminate()
                sd._initialize()
            except Exception:
                pass
        try:
            devs = sd.query_devices()
            apis = sd.query_hostapis()
        except Exception:
            return []

    api_rank = {"MME": 0, "Windows DirectSound": 1, "Windows WASAPI": 2}
    items: list[dict[str, Any]] = []
    for idx, d in enumerate(devs):
        if int(d.get("max_input_channels", 0)) <= 0:
            continue
        api_idx = int(d.get("hostapi", 0))
        api_name = str(apis[api_idx]["name"]) if 0 <= api_idx < len(apis) else ""
        if "WDM-KS" in api_name:
            continue
        name = str(d.get("name", "")).strip()
        low = name.lower()
        if "stereo mix" in low or "pc speaker" in low:
            continue
        is_generic = any(g in low for g in ("sound mapper", "primary sound capture"))
        is_internal = is_generic or ("intel" in low and "smart" in low) or ("realtek" in low and "array" in low)
        sr_val = int(d.get("default_samplerate", 16000) or 16000)
        items.append({
            "id": idx,
            "name": name,
            "api": api_name,
            "label": f"{name} [{api_name}]",
            "sr": sr_val,
            "is_generic": is_generic,
            "is_external": not is_internal,
            "rank": api_rank.get(api_name, 5),
        })
    items.sort(key=lambda x: (0 if x["is_external"] else (2 if x["is_generic"] else 1), x["rank"], x["id"]))
    return items


class SpeechListener:
    """Dual-mic (Primary + Backup failover) listener supporting native WASAPI/MME/USB/Bluetooth mics."""

    def __init__(self, sample_rate: int = 16000, primary_mic: str = "auto", backup_mic: str = "") -> None:
        self.sample_rate = sample_rate
        self.primary_mic = primary_mic or "auto"
        self.backup_mic = backup_mic or ""
        self.active_mic_label = "Default Mic"
        self.last_mic_error = ""
        self.recognizer = sr.Recognizer()
        self.recognizer.operation_timeout = 6
        self._whisper_model = None
        self._listening = False
        self._mic_lock = threading.Lock()

    def set_microphones(self, primary_mic: str, backup_mic: str) -> None:
        self.primary_mic = (primary_mic or "auto").strip()
        self.backup_mic = (backup_mic or "").strip()

    def _resolve_candidates(self, refresh: bool = False) -> list[dict[str, Any]]:
        usable = list_usable_microphones(refresh=refresh)
        if not usable:
            return []

        def find_matches(pref: str) -> list[dict[str, Any]]:
            p = pref.strip().lower()
            if not p or p == "auto":
                return []
            exact = [m for m in usable if m["label"].lower() == p or m["name"].lower() == p]
            if exact:
                return exact
            return [m for m in usable if p in m["label"].lower() or p in m["name"].lower() or m["name"].lower() in p]

        ordered: list[dict[str, Any]] = []
        seen_ids: set[int] = set()

        def add_all(cands: list[dict[str, Any]]) -> None:
            for c in cands:
                if c["id"] not in seen_ids:
                    seen_ids.add(c["id"])
                    ordered.append(c)

        if self.primary_mic.lower() == "auto":
            add_all([m for m in usable if m["is_external"]])
            add_all([m for m in usable if not m["is_generic"] and m["api"] == "MME"])
        else:
            add_all(find_matches(self.primary_mic))

        if self.backup_mic and self.backup_mic.lower() != "auto":
            add_all(find_matches(self.backup_mic))

        add_all([m for m in usable if not m["is_generic"]])
        add_all(usable)
        return ordered

    def _resample_to_target(self, raw: np.ndarray, src_sr: int) -> np.ndarray:
        if src_sr == self.sample_rate or len(raw) < 2:
            return raw
        new_len = max(2, int(round(len(raw) * self.sample_rate / float(src_sr))))
        x_old = np.linspace(0.0, 1.0, len(raw), endpoint=False)
        x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
        return np.interp(x_new, x_old, raw).astype(np.float32)

    def _capture_from_device(
        self,
        dev: Optional[dict[str, Any]],
        max_seconds: float,
        silence_seconds: float,
        on_speech_detected: Optional[Callable[[], None]],
    ) -> tuple[bool, Optional[np.ndarray]]:
        """Return (opened_ok, pcm_int16_or_None)."""
        dev_id = dev["id"] if dev else None
        dev_sr = int(dev["sr"]) if dev else 44100
        label = dev["label"] if dev else "System Default Mic"

        chunk_dur = 0.08
        pre_roll: deque[np.ndarray] = deque(maxlen=8)
        frames: list[np.ndarray] = []
        heard_speech = False
        speech_streak = 0
        silent_chunks = 0
        max_chunks = max(4, int(max_seconds / chunk_dur))
        silence_limit = max(6, int(silence_seconds / chunk_dur))
        ambient_samples: list[float] = []
        amb = 0.0012
        threshold = 0.0022
        hold_threshold = 0.0016

        opened = False
        global _ACTIVE_STREAMS
        for sr_try in dict.fromkeys([dev_sr, 48000, 44100, 16000]):
            try:
                chunk_samples = max(256, int(sr_try * chunk_dur))
                with _PA_LOCK:
                    _ACTIVE_STREAMS += 1
                try:
                    with sd.InputStream(device=dev_id, samplerate=sr_try, channels=1, dtype="int16") as stream:
                        opened = True
                        self.active_mic_label = label
                        self.last_mic_error = ""
                        dev_sr = sr_try
                        for idx in range(max_chunks):
                            if not self._listening:
                                break
                            data, _ = stream.read(chunk_samples)
                            chunk = data[:, 0].copy()
                            centered = chunk.astype(np.float32) - float(np.mean(chunk))
                            rms = float(np.sqrt(np.mean((centered / 32768.0) ** 2)))

                            if idx < 3 and not heard_speech:
                                ambient_samples.append(rms)
                                pre_roll.append(chunk)
                                if idx == 2:
                                    amb = float(min(ambient_samples))
                                    threshold = min(0.0085, max(0.0011, amb * 1.55 + 0.0004))
                                    hold_threshold = max(0.0008, amb * 1.22 + 0.0002)
                                continue

                            if not heard_speech:
                                pre_roll.append(chunk)
                                if rms > threshold:
                                    speech_streak += 1
                                    if speech_streak >= 2:
                                        heard_speech = True
                                        frames.extend(pre_roll)
                                        silent_chunks = 0
                                        if on_speech_detected:
                                            on_speech_detected()
                                else:
                                    speech_streak = 0
                                    # Track gradual ambient changes smoothly while idle
                                    amb = 0.88 * amb + 0.12 * rms
                                    threshold = min(0.0085, max(0.0011, amb * 1.55 + 0.0004))
                                    hold_threshold = max(0.0008, amb * 1.22 + 0.0002)
                            else:
                                frames.append(chunk)
                                if rms > hold_threshold:
                                    silent_chunks = 0
                                else:
                                    silent_chunks += 1
                                    if silent_chunks >= silence_limit:
                                        break
                finally:
                    with _PA_LOCK:
                        _ACTIVE_STREAMS = max(0, _ACTIVE_STREAMS - 1)
                break
            except Exception as exc:
                self.last_mic_error = str(exc)
                if opened:
                    break
                continue

        if not opened:
            return False, None
        if not heard_speech or not frames:
            return True, None

        raw = np.concatenate(frames).astype(np.float32)
        raw -= float(np.mean(raw))
        raw = self._resample_to_target(raw, dev_sr)
        peak = float(np.max(np.abs(raw)))
        if peak < 20.0:
            return True, None
        gain = min(18.0, 22000.0 / peak)
        return True, np.clip(raw * gain, -32767, 32767).astype(np.int16)

    def record_utterance(
        self,
        max_seconds: float = 9.0,
        silence_seconds: float = 1.05,
        on_speech_detected: Optional[Callable[[], None]] = None,
    ) -> Optional[np.ndarray]:
        if not self._mic_lock.acquire(blocking=False):
            return None
        self._listening = True
        try:
            candidates = self._resolve_candidates(refresh=False)
            if not candidates:
                candidates = [None]  # type: ignore[list-item]
            for dev in candidates:
                if not self._listening:
                    break
                opened, pcm = self._capture_from_device(dev, max_seconds, silence_seconds, on_speech_detected)
                if opened:
                    return pcm
            for dev in self._resolve_candidates(refresh=True):
                if not self._listening:
                    break
                opened, pcm = self._capture_from_device(dev, max_seconds, silence_seconds, on_speech_detected)
                if opened:
                    return pcm
            return None
        finally:
            self._listening = False
            self._mic_lock.release()

    def test_microphone(self, device_pref: str = "auto", seconds: float = 2.0) -> tuple[bool, str, float]:
        """Record a short 2s diagnostic snippet from the requested mic and return (ok, info, peak_pct)."""
        if not self._mic_lock.acquire(timeout=1.5):
            return False, "Microphone is busy; wait a moment and try again.", 0.0
        old_p = self.primary_mic
        self._listening = True
        try:
            self.primary_mic = device_pref or "auto"
            cands = self._resolve_candidates(refresh=True)
            target = cands[0] if cands else None
            sr_val = int(target["sr"]) if target else 44100
            dev_id = target["id"] if target else None
            label = target["label"] if target else "Default Mic"
            with sd.InputStream(device=dev_id, samplerate=sr_val, channels=1, dtype="int16") as stream:
                buf, _ = stream.read(max(1024, int(sr_val * seconds)))
            raw = buf[:, 0].astype(np.float32)
            raw -= float(np.mean(raw))
            peak = float(np.max(np.abs(raw)))
            peak_pct = min(100.0, (peak / 32768.0) * 100.0)
            self.active_mic_label = label
            if peak < 40.0:
                return True, f"Connected ({label}), very quiet signal ({peak_pct:.1f}% peak).", peak_pct
            pcm16 = np.clip(self._resample_to_target(raw, sr_val) * min(12.0, 22000.0 / peak), -32767, 32767).astype(np.int16)
            heard, _ = self.transcribe(pcm16)
            if heard:
                return True, f"Working! ({label}) Heard: '{heard}'", peak_pct
            return True, f"Mic active ({label}), signal peak {peak_pct:.1f}%.", peak_pct
        except Exception as exc:
            return False, f"Failed to open mic: {exc}", 0.0
        finally:
            self.primary_mic = old_p
            self._listening = False
            self._mic_lock.release()

    def stop(self) -> None:
        self._listening = False

    def transcribe(self, pcm_int16: np.ndarray) -> tuple[Optional[str], Optional[str]]:
        audio_data = sr.AudioData(pcm_int16.tobytes(), self.sample_rate, 2)

        for lang in ("en-IN", "en-US"):
            try:
                text = self.recognizer.recognize_google(audio_data, language=lang)
                if text and text.strip():
                    return text.strip(), None
            except sr.UnknownValueError:
                return None, None
            except Exception:
                continue

        # Only run local Whisper if model is already cached (never freeze a live turn downloading 72MB)
        cached_model = Path.home() / ".cache" / "whisper" / "tiny.en.pt"
        if cached_model.exists():
            try:
                if self._whisper_model is None:
                    import whisper
                    self._whisper_model = whisper.load_model("tiny.en")
                audio_float = pcm_int16.astype(np.float32) / 32768.0
                res = self._whisper_model.transcribe(audio_float, language="en", fp16=False)
                txt = (res.get("text") or "").strip()
                if txt:
                    return txt, None
            except Exception:
                pass

        return None, None
