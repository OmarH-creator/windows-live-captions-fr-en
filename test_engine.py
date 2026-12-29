import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine import REQUIRED, Utterances, model_path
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
