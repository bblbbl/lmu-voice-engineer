import io
import json
import unittest
from unittest.mock import patch

from voice_engineer import updates
from voice_engineer.updates import is_due, is_newer, newest_version


class UpdatesTest(unittest.TestCase):
    def answer(self, data):
        patcher = patch("urllib.request.urlopen", return_value=io.BytesIO(data))
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_newest_version(self):
        releases = [
            {"tag_name": "v0.9.0", "draft": False, "prerelease": False},
            {"tag_name": "v0.10.0", "draft": False, "prerelease": True},
            {"tag_name": "v0.11.0", "draft": True},
            {"tag_name": "v1.0.0-beta"},
            {"tag_name": "../../evil"},
            {"tag_name": None},
            "nonsense",
        ]
        urlopen = self.answer(json.dumps(releases).encode())
        self.assertEqual(newest_version(), "0.10.0")
        request = urlopen.call_args.args[0]
        self.assertTrue(request.full_url.startswith("https://api.github.com/"))
        self.assertEqual(request.headers, {"User-agent": "voice-engineer"})

    def test_no_releases(self):
        self.answer(b"[]")
        self.assertIsNone(newest_version())

    def test_unexpected_answer(self):
        for data in (b'{"message": "rate limit"}', b"<html>", b"\xff"):
            with self.subTest(data=data):
                self.answer(data)
                with self.assertRaises(ValueError):
                    newest_version()

    def test_is_newer(self):
        self.assertTrue(is_newer("0.10.0", "0.9.9"))
        for version in ("0.9.9", "0.9.8", "", None, "1.0", "1.0.0rc1", "٢.0.0"):
            with self.subTest(version=version):
                self.assertFalse(is_newer(version, "0.9.9"))

    def test_is_due(self):
        self.assertTrue(is_due(None, 0))
        self.assertFalse(is_due(1000, 1000 + updates.CHECK_SECONDS - 1))
        self.assertTrue(is_due(1000, 1000 + updates.CHECK_SECONDS))
        self.assertTrue(is_due(5000, 1000))  # The clock has been set back.


if __name__ == "__main__":
    unittest.main()
