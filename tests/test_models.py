import hashlib
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from voice_engineer.locales import LANGUAGES, load_locale
from voice_engineer.speech import models
from voice_engineer.speech.audio import ModelError
from voice_engineer.speech.models import DOWNLOADS, Download, ensure_models


class EnsureModelsTest(unittest.TestCase):
    """Downloads from file:// URLs instead of the internet."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.server = Path(temporary.name) / "server"
        self.server.mkdir()
        self.folder = Path(temporary.name) / "user" / "models"
        self.locale = load_locale("en")
        self.model = self.locale.recognition_model
        self.voice = f"{self.locale.voice}.onnx"

        with zipfile.ZipFile(self.server / f"{self.model}.zip", "w") as archive:
            archive.writestr(f"{self.model}/am/final.mdl", "model")
        (self.server / self.voice).write_text("voice")
        (self.server / f"{self.voice}.json").write_text("{}")

        self.downloads = {
            name: self.download(file)
            for name, file in (
                (self.model, f"{self.model}.zip"),
                (self.voice, self.voice),
                (f"{self.voice}.json", f"{self.voice}.json"),
            )
        }
        patcher = patch.object(models, "DOWNLOADS", self.downloads)
        patcher.start()
        self.addCleanup(patcher.stop)

    def download(self, file):
        path = self.server / file
        data = path.read_bytes()
        return Download(path.as_uri(), hashlib.sha256(data).hexdigest(), len(data))

    def names(self):
        return {path.name for path in self.folder.iterdir()}

    def test_downloads_everything(self):
        ensure_models(self.locale, self.folder)
        self.assertEqual(self.names(), set(self.downloads))
        model = self.folder / self.model / "am" / "final.mdl"
        self.assertEqual(model.read_text(), "model")
        self.assertEqual((self.folder / self.voice).read_text(), "voice")

    def test_progress(self):
        progress = []
        ensure_models(self.locale, self.folder, lambda *args: progress.append(args))
        total = sum(download.size for download in self.downloads.values())
        self.assertEqual(progress[-1], (total, total))
        self.assertEqual(progress, sorted(progress))

    def test_cancelled_download_leaves_nothing_behind(self):
        def cancel(received, total):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            ensure_models(self.locale, self.folder, cancel)
        self.assertEqual(self.names(), set())

    def test_does_not_download_again(self):
        ensure_models(self.locale, self.folder)
        with patch("urllib.request.urlopen") as urlopen:
            ensure_models(self.locale, self.folder)
        urlopen.assert_not_called()

    def test_downloads_only_what_is_missing(self):
        ensure_models(self.locale, self.folder)
        (self.folder / self.voice).unlink()
        (self.server / f"{self.model}.zip").unlink()
        ensure_models(self.locale, self.folder)
        self.assertEqual(self.names(), set(self.downloads))

    def test_damaged_file_is_not_installed(self):
        (self.server / self.voice).write_text("voi")
        with self.assertRaisesRegex(ModelError, "damaged"):
            ensure_models(self.locale, self.folder)
        self.assertEqual(self.names(), {self.model, f"{self.voice}.json"})

    def test_failed_download(self):
        (self.server / f"{self.model}.zip").unlink()
        with self.assertRaisesRegex(ModelError, "internet"):
            ensure_models(self.locale, self.folder)
        self.assertEqual(self.names(), set())

    def test_removes_leftovers_of_a_killed_download(self):
        (self.folder / ".partial" / self.model).mkdir(parents=True)
        (self.folder / ".partial" / self.model / "half").touch()
        ensure_models(self.locale, self.folder)
        self.assertEqual(self.names(), set(self.downloads))
        self.assertFalse((self.folder / self.model / "half").exists())


class DownloadsTest(unittest.TestCase):
    def test_every_language_can_be_downloaded(self):
        for language in LANGUAGES:
            locale = load_locale(language)
            for name in (
                locale.recognition_model,
                f"{locale.voice}.onnx",
                f"{locale.voice}.onnx.json",
            ):
                with self.subTest(name):
                    self.assertIn(name, DOWNLOADS)


class ModelsFolderTest(unittest.TestCase):
    def folder(self, in_repository=False, **environment):
        with (
            patch.object(Path, "is_dir", return_value=in_repository),
            patch.dict(os.environ, environment),
        ):
            return models.models_folder()

    def test_repository_comes_first(self):
        folder = self.folder(in_repository=True, LOCALAPPDATA="local")
        self.assertEqual(folder, Path(models.__file__).parents[3] / "models")

    def test_user_folder(self):
        folder = self.folder(LOCALAPPDATA="local", PROGRAMDATA="shared")
        self.assertEqual(folder, Path("local", "voice-engineer", "models"))

    def test_avoids_non_ascii_user_names(self):
        folder = self.folder(LOCALAPPDATA="Борис", PROGRAMDATA="shared")
        self.assertEqual(folder, Path("shared", "voice-engineer", "models"))


if __name__ == "__main__":
    unittest.main()
