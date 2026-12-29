"""Local speech translation. Audio never goes through the microphone."""

import os
import subprocess
import threading
import time
import warnings
from collections import deque
from pathlib import Path

import numpy as np
import webrtcvad
from PySide6.QtCore import QThread, Signal

ROOT = Path(__file__).resolve().parent
HELPER = ROOT / "audio.exe"
RATE = 16000
FRAME = 320  # 20 ms of mono signed 16-bit PCM
REQUIRED = (
    "config.json",
    "model.bin",
    "tokenizer.json",
    "vocabulary.json",
    "preprocessor_config.json",
)


def model_path():
    folder = Path(os.getenv("CAPTION_MODEL") or ROOT / "models" / "large-v3")
    missing = [name for name in REQUIRED if not (folder / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Model incomplete in {folder}. Run python get_model.py or set CAPTION_MODEL. Missing: {', '.join(missing)}"
        )
    return folder


def load_translator():
    folder = model_path()
    from faster_whisper import WhisperModel

    device = os.getenv("CAPTION_DEVICE", "auto").lower()
    if device not in ("cpu", "cuda", "auto"):
        raise ValueError("CAPTION_DEVICE must be cpu, cuda or auto")
    return WhisperModel(
        str(folder),
        device=device,
        compute_type="int8" if device == "cpu" else "auto",
        local_files_only=True,
    )


def translate(model, pcm, *, draft=False):
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    parts, _ = model.transcribe(
        samples,
        task="translate",
        language="fr",
        beam_size=1 if draft else 3,
        temperature=0.0,
        without_timestamps=True,
        condition_on_previous_text=False,
    )
    return " ".join(p.text.strip() for p in parts if p.text.strip())


class Utterances:
    """Bridge short pauses and keep a little audio before the first voiced frame."""

    def __init__(self, detector=None):
        self.detector = detector or webrtcvad.Vad(2)
        self.lead = deque(maxlen=10)
        self.audio = []
        self.silence = self.voiced = 0

    def push(self, frame):
        speaking = self.detector.is_speech(frame, RATE)
        if not self.audio:
            if not speaking:
                self.lead.append(frame)
                return
            self.audio.extend(self.lead)
            self.lead.clear()
        self.audio.append(frame)
        self.voiced += int(speaking)
        self.silence = 0 if speaking else self.silence + 1
        # Prefer a pause. With sustained speech, wait up to 6 seconds.
        threshold = 10 if len(self.audio) >= 200 else 20
        if self.silence >= threshold or len(self.audio) >= 300:
            return self.flush()

    def flush(self):
        payload = b"".join(self.audio) if self.voiced >= 10 else None
        self.audio.clear()
        self.voiced = self.silence = 0
        return payload

    def preview(self):
        """Snapshot the growing phrase, leaving the full audio for the final pass."""
        n = len(self.audio)
        if 40 <= n <= 240 and n % 40 == 0 and self.voiced >= 20 and not self.silence:
            return b"".join(self.audio)
        return None


class CaptionJobs:
    """One producer, one decoder. Keep only the newest pending draft."""

    def __init__(self):
        self.ready = threading.Condition()
        self.finals = deque(maxlen=3)
        self.draft = None

    def put(self, audio, *, draft=False):
        with self.ready:
            dropped = False
            if draft:
                self.draft = audio
            else:
                self.draft = None
                dropped = len(self.finals) == self.finals.maxlen
                self.finals.append(audio)
            self.ready.notify()
            return dropped

    def get(self, timeout=0.1):
        with self.ready:
            self.ready.wait_for(lambda: self.finals or self.draft, timeout)
            if self.finals:
                return self.finals.popleft(), False
            draft, self.draft = self.draft, None
            return draft, True


def outputs():
    # SoundCard initializes COM on import. Keep it off Qt's main thread.
    import soundcard as sc

    devices = sc.all_speakers()
    default = sc.default_speaker() if devices else None
    return [
        (d.name, ("device", d.id))
        for d in sorted(devices, key=lambda d: d.id != default.id)
    ]


def device_frames(identifier, stop):
    import soundcard as sc

    matches = [
        m
        for m in sc.all_microphones(include_loopback=True)
        if m.isloopback and m.id == identifier
    ]
    if not matches:
        raise RuntimeError(
            "Output disconnected. Refresh and choose another audio output."
        )
    with (
        warnings.catch_warnings(),
        matches[0].recorder(samplerate=RATE, blocksize=FRAME) as recorder,
    ):
        warnings.filterwarnings("ignore", message="data discontinuity")
        while not stop.is_set():
            mono = recorder.record(numframes=FRAME).mean(axis=1)
            yield (mono.clip(-1, 1) * 32767).astype("<i2").tobytes()


class Reader(QThread):
    level = Signal(int)
    preview_ready = Signal(str)
    text_ready = Signal(str)
    error = Signal(str)
    status = Signal(str)

    def __init__(self, source):
        super().__init__()
        self.source = source
        self.cancel = threading.Event()
        self.child = None
        self.failure = None
        self.jobs = CaptionJobs()
        self.previews = False

    def stop(self):
        self.cancel.set()
        child = self.child
        if child and child.poll() is None:
            child.terminate()

    def app_frames(self, pid):
        with subprocess.Popen(
            [str(HELPER), str(pid), str(os.getpid())],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as proc:
            self.child = proc
            try:
                while not self.cancel.is_set():
                    packet = proc.stdout.read(FRAME * 2)
                    if len(packet) != FRAME * 2:
                        if not self.cancel.is_set():
                            raise RuntimeError(
                                proc.stderr.read().decode(errors="replace")
                                or "Capture stopped. Try a playback device."
                            )
                        return
                    yield packet
            finally:
                if proc.poll() is None:
                    proc.terminate()
                self.child = None

    def enqueue(self, clip):
        if clip and self.jobs.put(clip):
            self.status.emit("Falling behind")

    def capture(self):
        splitter = Utterances()
        try:
            kind, key = self.source
            frames = (
                device_frames(key, self.cancel)
                if kind == "device"
                else self.app_frames(key)
            )
            for n, packet in enumerate(frames):
                if self.cancel.is_set():
                    break
                if n % 5 == 0:
                    peak = np.max(np.abs(np.frombuffer(packet, "<i2").astype(np.int32)))
                    self.level.emit(min(100, int(peak / 80)))
                clip = splitter.push(packet)
                if clip:
                    self.enqueue(clip)
                elif self.previews:
                    draft = splitter.preview()
                    if draft:
                        self.jobs.put(draft, draft=True)
        except Exception as exc:  # noqa: BLE001 - surface backend failures in the panel
            if not self.cancel.is_set():
                self.failure = str(exc) or type(exc).__name__
        finally:
            if not self.cancel.is_set():
                self.enqueue(splitter.flush())

    def run(self):
        task = None
        try:
            self.status.emit("Loading Whisper…")
            model = load_translator()
            if self.cancel.is_set():
                return
            self.previews = (
                os.getenv(
                    "CAPTION_PREVIEWS", "1" if model.model.device == "cuda" else "0"
                )
                == "1"
            )
            if self.previews and model.model.device == "cuda":
                # Pay the one-time CUDA initialization cost before listening.
                translate(model, bytes(2 * RATE), draft=True)
                if self.cancel.is_set():
                    return
            task = threading.Thread(target=self.capture, daemon=True)
            task.start()
            self.status.emit("Listening")
            resume_drafts = 0
            while not self.cancel.is_set():
                capturing = task.is_alive()
                clip, draft = self.jobs.get()
                if clip is None:
                    if not capturing:
                        break
                    continue
                start = time.monotonic()
                if draft and start < resume_drafts:
                    continue
                caption = translate(model, clip, draft=draft)
                if self.cancel.is_set():
                    break
                if draft:
                    if caption:
                        self.preview_ready.emit(caption)
                    # Give the final translation priority on a busy GPU.
                    if time.monotonic() - start >= 1:
                        resume_drafts = time.monotonic() + 4
                else:
                    # An empty result also clears a provisional caption.
                    self.text_ready.emit(caption)
                    self.status.emit("Listening")
            if self.failure:
                self.error.emit(self.failure)
        except Exception as exc:  # noqa: BLE001 - surface backend failures in the panel
            self.error.emit(str(exc) or type(exc).__name__)
        finally:
            self.stop()
            if task:
                task.join(timeout=2)
