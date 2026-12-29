"""Optional OpenAI Realtime Translation backend. Live service untested."""

import base64
import json
import re
import threading
import time

import av
import numpy as np
from websockets.exceptions import InvalidStatus, WebSocketException
from websockets.sync.client import connect

URL = "wss://api.openai.com/v1/realtime/translations?model=gpt-realtime-translate"


class TranslationError(RuntimeError):
    """Only expose fixed, non-sensitive messages to the caption window."""


class Transcript:
    def __init__(self, preview, final):
        self.preview = preview
        self.final = final
        self.pending = ""

    def append(self, delta):
        self.pending += delta
        while self.pending:
            boundary = re.search(r"(?<=[.!?])\s+|\n+", self.pending)
            if boundary:
                end = boundary.end()
            elif len(self.pending) > 220:
                end = self.pending.rfind(" ", 0, 220)
                if end <= 0:
                    end = 220
            else:
                break
            line, self.pending = self.pending[:end].strip(), self.pending[end:]
            if line:
                self.final(line)
        if self.pending.strip():
            self.preview(self.pending.strip())

    def finish(self):
        if self.pending.strip():
            self.final(self.pending.strip())
        self.pending = ""


def audio_chunks(frames):
    """Resample the continuous capture stream, keeping filter state across packets."""
    converter = av.AudioResampler(format="s16", layout="mono", rate=24000)
    buf = bytearray()
    for packet in frames:
        samples = np.frombuffer(packet, dtype="<i2").reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = 16000
        for result in converter.resample(frame):
            buf.extend(result.to_ndarray().tobytes())
        if len(buf) >= 3840:  # about 80 ms
            yield bytes(buf)
            buf.clear()
    for result in converter.resample(None):
        buf.extend(result.to_ndarray().tobytes())
    if buf:
        yield bytes(buf)


def send_audio(ws, frames, cancel, failed):
    try:
        for pcm in audio_chunks(frames()):
            if cancel.is_set():
                break
            ws.send(
                json.dumps(
                    {
                        "type": "session.input_audio_buffer.append",
                        "audio": base64.b64encode(pcm).decode("ascii"),
                    }
                )
            )
    except Exception:  # noqa: BLE001 - don't log device details or private audio
        if not cancel.is_set():
            failed.set()
    finally:
        try:
            ws.send(json.dumps({"type": "session.close"}))
        except (OSError, WebSocketException):
            failed.set()


def receive(ws, sender, cancel, failed, transcript):
    deadline = None
    while True:
        if failed.is_set():
            raise TranslationError(
                "API audio stream failed. Check playback and connection."
            )
        if cancel.is_set() or not sender.is_alive():
            if deadline is None:
                deadline = time.monotonic() + 4
            elif time.monotonic() >= deadline:
                if cancel.is_set():
                    return
                raise TranslationError("API timed out waiting for final captions.")
        try:
            event = json.loads(ws.recv(timeout=0.2))
        except TimeoutError:
            continue
        kind = event.get("type")
        if kind == "session.output_transcript.delta":
            transcript.append(event["delta"])
        elif kind == "session.closed":
            return
        elif kind == "error":
            raise TranslationError(
                "API rejected the translation. Check access and billing."
            )


def run_session(key, frames, cancel, stop, preview, final, status):
    if not key or any(c.isspace() for c in key):
        raise TranslationError("Enter a valid OpenAI API key.")
    if cancel.is_set():
        return
    sender = None
    transcript = Transcript(preview, final)
    try:
        with connect(
            URL,
            additional_headers={"Authorization": f"Bearer {key}"},
            open_timeout=8,
            close_timeout=1,
            compression=None,
        ) as ws:
            ws.send(
                json.dumps(
                    {
                        "type": "session.update",
                        "session": {"audio": {"output": {"language": "en"}}},
                    }
                )
            )
            # Never start capture until the server accepts our configuration.
            deadline = time.monotonic() + 8
            while not cancel.is_set():
                if time.monotonic() >= deadline:
                    raise TranslationError("API setup timed out.")
                try:
                    kind = json.loads(ws.recv(timeout=0.2)).get("type")
                except TimeoutError:
                    continue
                if kind == "session.updated":
                    break
                if kind in ("error", "session.closed"):
                    raise TranslationError(
                        "API setup failed. Check model access and billing."
                    )
            if cancel.is_set():
                return
            failed = threading.Event()
            sender = threading.Thread(
                target=send_audio, args=(ws, frames, cancel, failed), daemon=True
            )
            sender.start()
            status("Listening")
            try:
                receive(ws, sender, cancel, failed, transcript)
            finally:
                stop()
    except TranslationError:
        raise
    except InvalidStatus:
        raise TranslationError(
            "API connection refused. Check your key and model access."
        ) from None
    except Exception:  # noqa: BLE001 - never include untrusted network data in the UI
        # Network and server errors may include headers, audio or account data.
        raise TranslationError(
            "API connection failed. Check your network and try again."
        ) from None
    finally:
        if sender:
            sender.join(timeout=2)
        transcript.finish()
