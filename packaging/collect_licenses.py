"""Collects the license texts of everything that goes into the installer.

    python packaging/collect_licenses.py THIRD-PARTY-LICENSES.txt

The texts are taken from the installed packages, so that they match the
versions. Those that packages do not contain are in the licenses folder.
"""

import re
import sys
import sysconfig
from importlib.metadata import Distribution, distribution
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).parents[1]
PROGRAM = "voice-engineer"

_LICENSE_NAME = re.compile(r"(licen[cs]e|copying|notice|thirdpartynotices)", re.I)
_GPL = "GNU General Public License, version 3. The text is in the file LICENSE."

# Texts missing from the packages, by normalized name.
_ADDED = {
    "vosk": (
        "Apache-2.0",
        "Kaldi",
        "OpenFst",
        "OpenBLAS",
        "LAPACK",
        "GCC-runtime-exception",
        "winpthreads",
    ),
    "sounddevice": ("PortAudio",),
}
_UNDER_GPL = {"pyside6-essentials", "shiboken6"}


class MissingLicenseError(Exception):
    """A package has no license text. Find it and add it to the licenses folder."""


def collect() -> str:
    sections = [_section("Python", sys.version.split()[0], [_python_license()])]
    for package in _dependencies(PROGRAM):
        name = _normalize(package.name)
        texts = _own_texts(package)
        texts += [_read(ROOT / "licenses" / f"{n}.txt") for n in _ADDED.get(name, ())]
        if name in _UNDER_GPL:
            texts.append(_GPL)
        if not texts:
            raise MissingLicenseError(package.name)
        sections.append(_section(package.name, package.version, texts))
    memory = ROOT / "src/voice_engineer/game/lmu_shared_memory/License.txt"
    sections.append(_section("pyLMUSharedMemory", "", [_read(memory)]))
    return "\n".join(sections)


def _dependencies(name: str) -> list[Distribution]:
    """Direct and indirect, for this system, in alphabetical order."""
    found: dict[str, Distribution] = {}
    # A package and the extras that are wanted from it.
    queue: list[tuple[str, frozenset[str]]] = [(name, frozenset())]
    seen = set()
    while queue:
        item = queue.pop()
        if item in seen:
            continue
        seen.add(item)
        package = distribution(item[0])
        found[_normalize(item[0])] = package
        for text in package.requires or ():
            requirement = Requirement(text)
            marker = requirement.marker
            if marker is None or any(
                marker.evaluate({"extra": extra}) for extra in item[1] or {""}
            ):
                queue.append((requirement.name, frozenset(requirement.extras)))
    del found[_normalize(name)]
    return [found[key] for key in sorted(found)]


def _own_texts(package: Distribution) -> list[str]:
    texts = []
    for file in package.files or ():
        if _LICENSE_NAME.match(file.name) and file.suffix not in (".py", ".pyc"):
            text = _read(Path(package.locate_file(file)))
            if text not in texts:
                texts.append(text)
    return texts


def _python_license() -> str:
    # The place depends on the system.
    for folder in (sysconfig.get_path("stdlib"), sys.base_prefix):
        path = Path(folder) / "LICENSE.txt"
        if path.exists():
            return _read(path)
    raise MissingLicenseError("Python")


def _section(name: str, version: str, texts: list[str]) -> str:
    line = "=" * 78
    title = f"{line}\n{name} {version}".rstrip()
    return f"{title}\n{line}\n\n" + f"\n\n{'-' * 78}\n\n".join(texts) + "\n"


def _read(path: Path) -> str:
    return path.read_text("utf-8", errors="replace").strip()


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(collect(), "utf-8")
