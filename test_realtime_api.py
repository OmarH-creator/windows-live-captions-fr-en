"""Offline protocol checks. These never contact OpenAI."""

import base64
import json
import threading
import unittest
from unittest.mock import MagicMock, patch

from engine import Reader
from realtime_api import TranslationError, run_session


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.sent = []
        self.drafts = []
        self.finals = []
        self.frames = MagicMock(return_value=[bytes(640)] * 10)
        self.connect = self.enterContext(patch("realtime_api.connect"))
        self.ws = self.connect.return_value.__enter__.return_value

    def session(self):
        run_session(
            "dummy",
            self.frames,
            self.cancel,
            self.cancel.set,
            self.drafts.append,
            self.finals.append,
            lambda _: None,
        )

    def test_session(self):
        closed = threading.Event()

        def send(data):
            self.sent.append(json.loads(data))
            if self.sent[-1]["type"] == "session.close":
                closed.set()

        def events():
            yield '{"type":"session.created"}'
            yield '{"type":"session.updated"}'
            self.assertTrue(closed.wait(2))
            yield '{"type":"session.output_audio.delta","delta":"ignored"}'
            yield '{"type":"session.output_transcript.delta","delta":"Good"}'
            yield '{"type":"session.output_transcript.delta","delta":" morning. Welcome"}'
            yield '{"type":"session.closed"}'

        self.ws.send.side_effect = send
        self.ws.recv.side_effect = events()
        self.session()
        self.assertEqual(self.sent[0]["session"]["audio"]["output"]["language"], "en")
        self.assertEqual(self.sent[-1]["type"], "session.close")
        audio = self.sent[1:-1]
        self.assertTrue(
            all(e["type"] == "session.input_audio_buffer.append" for e in audio)
        )
        self.assertEqual(sum(len(base64.b64decode(e["audio"])) for e in audio), 9600)
        self.assertEqual(self.drafts, ["Good", "Welcome"])
        self.assertEqual(self.finals, ["Good morning.", "Welcome"])

    def test_rejected_setup_never_captures_audio(self):
        self.ws.recv.return_value = '{"type":"error","message":"private data"}'
        with self.assertRaises(TranslationError) as error:
            self.session()
        self.frames.assert_not_called()
        self.assertNotIn("private data", str(error.exception))

    def test_cancel_before_connection(self):
        self.cancel.set()
        self.session()
        self.connect.assert_not_called()
        self.frames.assert_not_called()

    def test_api_bypasses_local_model_and_releases_key(self):
        reader = Reader(("app", 123), api_key="dummy")
        with (
            patch("engine.load_translator") as load,
            patch("realtime_api.run_session") as run,
        ):
            reader.run()
            run.assert_called_once()
            load.assert_not_called()
            self.assertIsNone(reader.api_key)

    def test_local_choice_ignores_credentials(self):
        reader = Reader(("app", 123))
        reader.cancel.set()
        with (
            patch.dict("os.environ", OPENAI_API_KEY="dummy"),
            patch("engine.load_translator") as load,
        ):
            reader.run()
            load.assert_called_once()
            self.connect.assert_not_called()

    def test_network_failure_redacted(self):
        self.connect.side_effect = OSError("Bearer dummy")
        with self.assertRaises(TranslationError) as error:
            self.session()
        self.assertNotIn("dummy", str(error.exception))
