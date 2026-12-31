"""Finds the speech models and downloads the missing ones."""

import hashlib
import logging
import os
import shutil
import ssl
import sys
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path

import certifi

from ..locales import Locale
from .audio import ModelError

TIMEOUT_SECONDS = 30.0  # Without any data, not for the whole download.
CHUNK_BYTES = 256 * 1024

_VOSK = "https://alphacephei.com/vosk/models"
# Pinned to a commit, so that the files cannot change.
_PIPER = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/"
    "8d2c956a41f53fda9e69322732b123196795ab29"
)

# Called with the bytes received so far and in total.
Progress = Callable[[int, int], None]

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Download:
    url: str  # A .zip must contain a single folder, named like the model.
    sha256: str
    size: int  # Bytes.


# By the name in the models folder.
DOWNLOADS = {
    "vosk-model-small-ru-0.22": Download(
        f"{_VOSK}/vosk-model-small-ru-0.22.zip",
        "961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4",
        46_236_750,
    ),
    "vosk-model-small-en-us-0.15": Download(
        f"{_VOSK}/vosk-model-small-en-us-0.15.zip",
        "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498",
        41_205_931,
    ),
    "ru_RU-denis-medium.onnx": Download(
        f"{_PIPER}/ru/ru_RU/denis/medium/ru_RU-denis-medium.onnx",
        "879bc365cb14d1380e3f5ed6044162ccf54c99f6161871569b7f830aec3ce841",
        63_221_984,
    ),
    "ru_RU-denis-medium.onnx.json": Download(
        f"{_PIPER}/ru/ru_RU/denis/medium/ru_RU-denis-medium.onnx.json",
        "5891b94580ae739a8cdc5d17591db6800333f85164d13599aca893883d99b9eb",
        6_196,
    ),
    "en_US-joe-medium.onnx": Download(
        f"{_PIPER}/en/en_US/joe/medium/en_US-joe-medium.onnx",
        "abf4b998e34045cbd00eaf050de2de620f81ded6eb8b85a24b022a1c2b3f08d2",
        63_221_984,
    ),
    "en_US-joe-medium.onnx.json": Download(
        f"{_PIPER}/en/en_US/joe/medium/en_US-joe-medium.onnx.json",
        "9b91a652090ffa8a49e36569afa9acc8ead2b3a22a950e8e6ca11914f3e85d56",
        6_284,
    ),
}


def models_folder() -> Path:
    """The folder in the repository if there is one, otherwise the user's."""
    repository = Path(__file__).parents[3] / "models"
    if repository.is_dir():
        return repository
    base = os.environ.get("LOCALAPPDATA")
    if base and not base.isascii():
        # Vosk may fail to open such a path on Windows, and user names are
        # often in Cyrillic.
        base = os.environ.get("PROGRAMDATA") or base
    return Path(base or Path.home() / ".local" / "share") / "voice-engineer" / "models"


def print_progress(received: int, total: int) -> None:
    # There is no console in a windowed program, and no use for it in a file.
    if sys.stderr is None or not sys.stderr.isatty():
        return
    text = f"\r{received * 100 // total:3}% of {total / 1e6:.0f} MB"
    print(text, end="" if received < total else "\n", file=sys.stderr, flush=True)


def ensure_models(
    locale: Locale, folder: Path, on_progress: Progress = print_progress
) -> None:
    """Download the models of a language that are not in the folder yet.

    Raises ModelError. Whatever is in the folder is complete: a model gets
    there only after it has been downloaded and checked. An exception raised by
    `on_progress` cancels the download and is passed on.
    """
    names = (
        locale.recognition_model,
        f"{locale.voice}.onnx.json",
        f"{locale.voice}.onnx",
    )
    missing = [name for name in names if not (folder / name).exists()]
    if not missing:
        return
    _log.info("Downloading the speech models to %s. This is needed only once.", folder)
    total = sum(DOWNLOADS[name].size for name in missing)
    received = 0

    def on_chunk(size: int) -> None:
        nonlocal received
        received += size
        on_progress(received, total)

    partial = folder / ".partial"
    try:
        # Left behind if the program was killed.
        shutil.rmtree(partial, ignore_errors=True)
        partial.mkdir(parents=True)
        for name in missing:
            _install(name, partial, folder, on_chunk)
    except (OSError, HTTPException, zipfile.BadZipFile) as error:
        raise ModelError(
            f"Cannot download the speech models: {error}\n"
            "Check the internet connection and start the program again."
        ) from error
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    _log.info("The speech models are ready.")


def _install(
    name: str, partial: Path, folder: Path, on_chunk: Callable[[int], None]
) -> None:
    download = DOWNLOADS[name]
    file = partial / "download"
    if _fetch(download.url, file, on_chunk) != download.sha256:
        raise ModelError(
            f"The downloaded file is damaged or has changed: {download.url}\n"
            "Start the program again to retry."
        )
    if download.url.endswith(".zip"):
        with zipfile.ZipFile(file) as archive:
            archive.extractall(partial)
        (partial / name).replace(folder / name)
    else:
        file.replace(folder / name)


def _fetch(url: str, file: Path, on_chunk: Callable[[int], None]) -> str:
    """Download to a file. Returns its SHA-256."""
    digest = hashlib.sha256()
    # The system certificates may be incomplete: Windows adds them on demand,
    # and Python on macOS may have none.
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    with (
        urllib.request.urlopen(
            url, timeout=TIMEOUT_SECONDS, context=context
        ) as response,
        file.open("wb") as output,
    ):
        while chunk := response.read(CHUNK_BYTES):
            output.write(chunk)
            digest.update(chunk)
            on_chunk(len(chunk))
    return digest.hexdigest()
