"""Non-blocking Piper speech and procedural notification sounds for Replica."""

from __future__ import annotations

from collections import deque
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import threading
import time
from typing import Callable

try:
    from .process_utils import stop_process_group, wait_process
except ImportError:
    from process_utils import stop_process_group, wait_process


LOG = logging.getLogger(__name__)
DEFAULT_SAMPLE_RATE = 22_050
PIPER_LENGTH_SCALE = "0.80"
PIPER_NOISE_SCALE = "0.45"
PIPER_NOISE_W = "0.65"
PIPER_SENTENCE_SILENCE = "0.08"
DEFAULT_PITCH_CENTS = 85.0
SHORT_SENTENCE_LIMIT = 45
MAX_SPEECH_CHUNK_LENGTH = 140
MODEL_DIRS = (
    Path("~/.local/share/replica/models/piper").expanduser(),
    Path("~/.local/share/piper-voices").expanduser(),
    Path("~/.local/share/piper").expanduser(),
    Path("/usr/share/piper-voices"),
    Path("/usr/share/piper"),
)
try:
    from replica import audio_manager
except ImportError:
    import audio_manager

toggle_loopback_sink = audio_manager.toggle_virtual_mic
def normalize_russian_tts(text: str) -> str:
    """Convert common technical notation into text a Russian voice reads naturally."""
    text = re.sub(
        r"(?:https?://|file://)\S+|(?<!\w)/(?:[\w.-]+/)+[\w.-]*|\b(?:[\w.-]+/)+[\w.-]+",
        "",
        text,
    )
    text = re.sub(
        r"\((?=[^()\n]*(?:[/\\]|[_=]|\b[\w.-]{16,}\b|\b[\w.-]+\.(?:service|py|qml|json)\b))[^()\n]*\)",
        " ",
        text,
    )
    for pattern, replacement in (
        (r"°C", " градусов"),
        (r"°", " градусов"),
        (r"%", " процентов"),
        (r"ГБ|GB", " гигабайт"),
        (r"МБ|MB", " мегабайт"),
        (r"КБ|KB", " килобайт"),
        (r"VRAM", "видеопамять"),
        (r"CPU", "процессор"),
        (r"GPU", "видеокарта"),
        (r"RAM", "память"),
        (r"Whisper", "Виспер"),
        (r"NixOS", "Никс ОС"),
        (r"Niri", "Нири"),
        (r"Quickshell", "Квикшелл"),
        (r"JSON", "джейсон"),
        (r"QML", "кью эм эль"),
        (r"KDL", "ка дэ эль"),
    ):
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    text = re.sub(r"(?<!\w)(\d+)\.(\d+)(?!\w)", r"\1 и \2", text)
    return " ".join(text.split())


def split_sentences(text: str) -> list[str]:
    """Group short neighboring sentences to avoid a process-sized pause between them."""
    normalized = " ".join(text.split())
    sentences = [part.strip() for part in re.split(r"(?<=[.!?;:])\s+", normalized) if part.strip()]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if not current:
            current = sentence
            continue

        candidate = f"{current} {sentence}"
        current_is_short = len(current) < SHORT_SENTENCE_LIMIT
        sentence_is_short = len(sentence) < SHORT_SENTENCE_LIMIT
        if len(candidate) <= MAX_SPEECH_CHUNK_LENGTH and (current_is_short or sentence_is_short):
            current = candidate
        else:
            chunks.append(current)
            current = sentence

    if current:
        chunks.append(current)
    return chunks


def speech_text(text: str) -> str:
    """Drop markup, code, diffs and paths that are unhelpful when read aloud."""
    text = chr(10).join(
        line for line in text.splitlines()
        if not line.lstrip().startswith(("+", "-", "@@", "---", "+++", "["))
    )
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"!?(\[[^\]]*\])\([^)]*\)", r"\1", text)
    text = re.sub(r"`[^`]*`", "", text)
    text = re.sub(r"(?:https?://|file://)\S+|(?<!\w)/(?:[\w.-]+/)+[\w.-]*", "", text)
    text = re.sub(r"^[#>*\-+]+\s*", "", text, flags=re.MULTILINE)
    cleaned = normalize_russian_tts(" ".join(re.sub(r"[{}\[\]<>|\\]", " ", text).split()))
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    if len(parts) > 2 or len(cleaned) > 240:
        short = " ".join(parts[:2])[:240].rstrip(" ,;:-")
        return short if short.endswith((".", "!", "?")) else short + "."
    return cleaned


def env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    """Read a bounded numeric voice setting without allowing malformed argv."""
    try:
        value = float(os.environ.get(name, str(default)))
    except ValueError:
        LOG.debug("Invalid %s; using %s", name, default)
        return default
    if not math.isfinite(value):
        LOG.debug("Non-finite %s; using %s", name, default)
        return default
    return min(maximum, max(minimum, value))


class TTSEngine:
    def __init__(
        self,
        on_speaking_change: Callable[[bool], None] | None = None,
        voice_effect_enabled: bool | None = None,
    ):
        self.on_speaking_change = on_speaking_change
        self._queue: deque[str] = deque()
        self._condition = threading.Condition()
        self._active: set[subprocess.Popen[bytes]] = set()
        self._generation = 0
        self._speaking = False
        self._running = True
        self._model: Path | None = None
        self._next_model_check = 0.0
        self.use_loopback: bool = False
        self.piper_length_scale = env_float("REPLICA_TTS_SPEED", float(PIPER_LENGTH_SCALE), 0.5, 2.0)
        self.pitch_cents = env_float("REPLICA_TTS_PITCH", DEFAULT_PITCH_CENTS, -1_200, 1_200)
        self.voice_effect_enabled = (
            voice_effect_enabled
            if voice_effect_enabled is not None
            else os.environ.get("REPLICA_TTS_VOICE_EFFECT", "1").strip().lower()
            not in {"0", "false", "no", "off"}
        )
        self._worker = threading.Thread(target=self._run, name="replica-tts", daemon=True)
        self._worker.start()

    def set_loopback_enabled(self, enabled: bool) -> bool:
        target_state = bool(enabled)
        if toggle_loopback_sink(target_state):
            self.use_loopback = target_state
            return True
        return False

    def set_voice_effect_enabled(self, enabled: bool) -> None:
        """Enable or disable the optional synthetic speaker filter for new phrases."""
        self.voice_effect_enabled = bool(enabled)

    def find_model(self) -> Path | None:
        if self._model and self._model.is_file():
            return self._model
        if time.monotonic() < self._next_model_check:
            return None
        self._next_model_check = time.monotonic() + 30
        for directory in MODEL_DIRS:
            if not directory.is_dir():
                continue
            for model in sorted(directory.rglob("*.onnx")):
                if "ru" in model.name.lower() and model.with_suffix(".onnx.json").is_file():
                    self._model = model
                    return model
        LOG.debug("Piper Russian voice model is absent; put .onnx and .onnx.json in %s", MODEL_DIRS[0])
        return None

    def available(self) -> bool:
        return bool(shutil.which("piper") and shutil.which("pw-cat") and self.find_model())

    def is_active(self) -> bool:
        with self._condition:
            return self._speaking or bool(self._queue)

    def speak(self, text: str) -> bool:
        phrases = split_sentences(speech_text(text))
        if not phrases:
            return False
        if not self.available():
            LOG.debug("TTS skipped: piper, pw-cat, or a Russian model is unavailable")
            return False
        self.stop_speaking()
        with self._condition:
            if not self._running:
                return False
            self._queue.extend(phrases)
            self._condition.notify()
        return True

    def stop_speaking(self) -> None:
        with self._condition:
            self._generation += 1
            self._queue.clear()
            processes = list(self._active)
            was_speaking = self._speaking
            self._speaking = False
            self._condition.notify_all()
        for process in processes:
            stop_process_group(process)
        if was_speaking:
            self._notify(False)

    def close(self) -> None:
        self.stop_speaking()
        toggle_loopback_sink(False)
        with self._condition:
            self._running = False
            self._condition.notify_all()
        self._worker.join(timeout=1)

    def play_signal(self, event: str) -> bool:
        tones = {
            "listening": ((660, 0.07), (880, 0.10)),
            "accepted": ((740, 0.09),),
            "error": ((260, 0.16),),
        }.get(event)
        if not tones or not shutil.which("pw-cat"):
            return False
        pcm = b"".join(self._tone(frequency, duration) for frequency, duration in tones)
        threading.Thread(target=self._play_pcm, args=(pcm, 44_100), name=f"replica-{event}", daemon=True).start()
        return True

    @staticmethod
    def _tone(frequency: int, duration: float, sample_rate: int = 44_100) -> bytes:
        import math

        frames = int(sample_rate * duration)
        values = []
        for index in range(frames):
            fade = min(1.0, index / (sample_rate * 0.012), (frames - index) / (sample_rate * 0.020))
            values.append(int(4_000 * fade * math.sin(2 * math.pi * frequency * index / sample_rate)))
        return struct.pack(f"<{frames}h", *values)

    def _run(self) -> None:
        while True:
            with self._condition:
                while self._running and not self._queue:
                    self._condition.wait()
                if not self._running:
                    return
                phrase = self._queue.popleft()
                generation = self._generation
                notify_start = not self._speaking
                self._speaking = True
            if notify_start:
                self._notify(True)
            try:
                self._speak_phrase(phrase, generation)
            except Exception:
                LOG.exception("TTS playback failed")
            with self._condition:
                notify_stop = generation == self._generation and not self._queue and self._speaking
                if notify_stop:
                    self._speaking = False
            if notify_stop:
                self._notify(False)

    def _speak_phrase(self, phrase: str, generation: int) -> None:
        phrase = normalize_russian_tts(phrase)
        if not phrase:
            return
        model = self.find_model()
        if model is None:
            return
        sample_rate = self._sample_rate(model)
        processes = []

        def start_process(*args, **kwargs):
            with self._condition:
                if generation != self._generation:
                    raise InterruptedError("Speech cancelled")
                kwargs.setdefault("start_new_session", True)
                process = subprocess.Popen(*args, **kwargs)
                self._active.add(process)
                processes.append(process)
                return process

        filter_process: subprocess.Popen[bytes] | None = None
        try:
            piper = start_process(
                [
                    "piper",
                    "--model",
                    str(model),
                    "--output_raw",
                    "--length-scale",
                    f"{self.piper_length_scale:.2f}",
                    "--noise-scale",
                    PIPER_NOISE_SCALE,
                    "--noise-w",
                    PIPER_NOISE_W,
                    "--sentence-silence",
                    PIPER_SENTENCE_SILENCE,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            assert piper.stdin is not None and piper.stdout is not None
            playback_input = piper.stdout
            filter_command = self._voice_filter_command(sample_rate)
            if filter_command:
                filter_process = start_process(
                    filter_command,
                    stdin=piper.stdout,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
                piper.stdout.close()
                assert filter_process.stdout is not None
                playback_input = filter_process.stdout
            pw_base = ["pw-cat", "--playback", "--raw", "--rate", str(sample_rate), "--channels", "1", "--format", "s16"]
            if self.use_loopback:
                player_local = start_process(
                    [*pw_base, "-"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                player_virtual = start_process(
                    [*pw_base, "--target", "replica_sink", "-"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                players = [player_local, player_virtual]
                piper.stdin.write((phrase + "\n").encode("utf-8"))
                piper.stdin.close()
                while True:
                    chunk = playback_input.read(4096)
                    if not chunk:
                        break
                    for p in list(players):
                        if p.stdin is None:
                            continue
                        try:
                            p.stdin.write(chunk)
                            p.stdin.flush()
                        except OSError:
                            try:
                                p.stdin.close()
                            except OSError:
                                pass
                            players.remove(p)
                playback_input.close()
                for p in players:
                    if p.stdin is not None:
                        try:
                            p.stdin.close()
                        except OSError:
                            pass
                wait_process(piper)
                if filter_process is not None:
                    wait_process(filter_process)
                wait_process(player_local)
                wait_process(player_virtual)
            else:
                player = start_process(
                    [*pw_base, "-"],
                    stdin=playback_input,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if filter_process is not None:
                    filter_process.stdout.close()
                piper.stdin.write((phrase + "\n").encode("utf-8"))
                piper.stdin.close()
                wait_process(piper)
                if filter_process is not None:
                    wait_process(filter_process)
                wait_process(player)
        except OSError as error:
            LOG.debug("Piper playback failed: %s", error)
        finally:
            for process in processes:
                wait_process(process)
                for stream in (process.stdin, process.stdout):
                    if stream is not None:
                        try:
                            stream.close()
                        except OSError:
                            pass
            with self._condition:
                self._active.difference_update(processes)

    def _voice_filter_command(self, sample_rate: int) -> list[str] | None:
        if not self.voice_effect_enabled:
            LOG.debug("Piper voice effect disabled; using direct playback")
            return None

        sox = shutil.which("sox")
        if sox:
            LOG.debug("Using sox synthetic voice filter")
            return [
                sox,
                "-t", "raw", "-r", str(sample_rate), "-e", "signed-integer", "-b", "16", "-c", "1", "-",
                "-t", "raw", "-r", str(sample_rate), "-e", "signed-integer", "-b", "16", "-c", "1", "-",
                "pitch", f"{self.pitch_cents:+.0f}",
                "reverb", "15", "50", "40",
                "highpass", "140", "treble", "+3",
            ]

        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            LOG.debug("Using ffmpeg synthetic voice filter")
            shifted_rate = sample_rate * 2 ** (self.pitch_cents / 1200)
            return [
                ffmpeg,
                "-f", "s16le", "-ar", str(sample_rate), "-ac", "1", "-i", "pipe:0",
                "-af",
                f"asetrate={shifted_rate:.3f},aresample={sample_rate},aecho=0.8:0.8:12:0.08,highpass=f=140,treble=g=3",
                "-f", "s16le", "-ar", str(sample_rate), "-ac", "1", "pipe:1",
            ]

        LOG.debug("No sox or ffmpeg found; using direct Piper playback")
        return None

    def _play_pcm(self, pcm: bytes, sample_rate: int) -> None:
        try:
            player = subprocess.Popen(
                ["pw-cat", "--playback", "--raw", "--rate", str(sample_rate), "--channels", "1", "--format", "s16", "-"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            assert player.stdin is not None
            with self._condition:
                self._active.add(player)
            player.stdin.write(pcm)
            player.stdin.close()
            wait_process(player)
        except OSError as error:
            LOG.debug("Audio signal playback failed: %s", error)
        finally:
            with self._condition:
                self._active = {process for process in self._active if process.poll() is None}

    @staticmethod
    def _sample_rate(model: Path) -> int:
        try:
            data = json.loads(model.with_suffix(".onnx.json").read_text(encoding="utf-8"))
            return int(data.get("audio", {}).get("sample_rate", DEFAULT_SAMPLE_RATE))
        except (OSError, ValueError):
            return DEFAULT_SAMPLE_RATE

    def _notify(self, speaking: bool) -> None:
        if self.on_speaking_change:
            try:
                self.on_speaking_change(speaking)
            except Exception:
                LOG.exception("TTS state callback failed")
