import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from engine import REQUIRED, CaptionJobs, Utterances, model_path, preview_text
from get_model import FILES


class Detector:
    def is_speech(self, frame, rate):
        return frame == b"v"


class Tests(unittest.TestCase):
    def cut(self, seq):
        stream = Utterances(Detector())
        return [x for frame in seq if (x := stream.push(frame.encode()))]

    def test_hesitation(self):
        talk = "v" * 25 + "s" * 9 + "v" * 20
        self.assertEqual(
            self.cut("s" * 30 + talk + "s" * 20),
            [b"s" * 10 + talk.encode() + b"s" * 20],
        )

    def test_silence(self):
        self.assertEqual(self.cut("s" * 1000 + "v" * 5 + "s" * 40), [])

    def test_long_speech(self):
        self.assertEqual(self.cut("v" * 600), [b"v" * 300] * 2)

    def test_preview_mode_waits_for_quiet_gap(self):
        # A trailing detector can label a brief pause as continuous speech.
        stream = Utterances(Mock(is_speech=Mock(return_value=True)), previews=True)
        voice = b"\x00\x10" * 320
        quiet = bytes(640)
        for _ in range(320):
            self.assertIsNone(stream.push(voice))
        self.assertEqual(stream.preview(), voice * 320)
        for _ in range(5):
            self.assertIsNone(stream.push(quiet))
        self.assertEqual(stream.push(quiet), voice * 320 + quiet * 6)
        self.assertIsNone(stream.preview())
        for _ in range(499):
            self.assertIsNone(stream.push(voice))
        self.assertEqual(stream.push(voice), voice * 500)

    def test_drafts_leave_the_full_phrase_intact(self):
        stream = Utterances(Detector())
        drafts = []
        for _ in range(300):
            final = stream.push(b"v")
            if preview := stream.preview():
                drafts.append(len(preview))
        self.assertEqual(drafts, [40, 80, 120, 160, 200, 240])
        self.assertEqual(final, b"v" * 300)
        self.assertIsNone(stream.preview())

    def test_no_drafts_during_silence_or_short_noise(self):
        stream = Utterances(Detector())
        for frame in "s" * 100 + "v" * 12 + "s" * 100:
            stream.push(frame.encode())
            self.assertIsNone(stream.preview())

    def test_final_supersedes_drafts(self):
        jobs = CaptionJobs()
        jobs.put(b"one", draft=True)
        jobs.put(b"one two", draft=True)
        self.assertEqual(jobs.get(0), (b"one two", True))
        jobs.put(b"old", draft=True)
        jobs.put(b"done")
        jobs.put(b"next", draft=True)
        self.assertEqual(jobs.get(0), (b"done", False))
        self.assertEqual(jobs.get(0), (b"next", True))
        self.assertIsNone(jobs.get(0)[0])

    def test_long_draft_extension_needs_another_pass(self):
        start = "In the second part"
        extended = start + ", we created subgroups"
        self.assertEqual(preview_text("", start), start)
        self.assertEqual(preview_text(start, extended), start + ",")
        self.assertEqual(preview_text(extended, extended), extended)
        self.assertEqual(preview_text(extended, "Another idea"), "Another idea")

    def test_drafts_never_displace_finals(self):
        jobs = CaptionJobs()
        for i in range(3):
            self.assertFalse(jobs.put(bytes([i])))
        for i in range(20):
            self.assertFalse(jobs.put(b"preview", draft=True))
        self.assertEqual([jobs.get(0)[0] for _ in range(3)], [b"\0", b"\1", b"\2"])

    def test_local_only(self):
        self.assertEqual(set(REQUIRED), set(FILES))
        with TemporaryDirectory() as temp, patch.dict(os.environ, CAPTION_MODEL=temp):
            with self.assertRaises(FileNotFoundError):
                model_path()
            for name in REQUIRED:
                (Path(temp) / name).touch()
            self.assertEqual(model_path(), Path(temp))


if __name__ == "__main__":
    unittest.main()
