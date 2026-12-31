# Builds the folder with the program: pyinstaller packaging/voice-engineer.spec
# It contains two programs that share everything else: one with the window, and
# one for the console, because a windowed program cannot print anything.

import sys
from pathlib import Path

from PIL import Image
from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    copy_metadata,
)

sys.path.insert(0, SPECPATH)
from collect_licenses import collect

root = Path(SPECPATH).parent

# Also used by the installer.
icon = root / "build" / "icon.ico"
icon.parent.mkdir(exist_ok=True)
with Image.open(root / "src/voice_engineer/ui/icon.png") as picture:
    sizes = [(size, size) for size in (16, 20, 24, 32, 48, 64, 128, 256)]
    picture.save(icon, sizes=sizes)

# The installer puts it next to the program.
licenses = root / "build" / "THIRD-PARTY-LICENSES.txt"
licenses.write_text(collect(), "utf-8")

analysis = Analysis(
    ["launcher.py"],
    pathex=[str(root / "src")],
    # Vosk loads its library by path, so PyInstaller does not notice it.
    binaries=collect_dynamic_libs("vosk", search_patterns=["*.dll", "*.dyld", "*.so"]),
    datas=[
        *collect_data_files("voice_engineer"),
        *copy_metadata("voice-engineer"),  # The version.
        # Pronunciation rules. The rest is for languages we do not have.
        *collect_data_files("piper_tts", includes=["espeak-ng-data/**"]),
    ],
    # Imported only by the libraries' own tools.
    excludes=["tkinter", "PIL"],
)
# PortAudio with ASIO, which has a license of its own, and for other processors.
unused = ("-asio.dll", "portaudio32bit.dll", "portaudioarm64.dll")
analysis.binaries = [b for b in analysis.binaries if not b[0].endswith(unused)]
analysis.datas = [d for d in analysis.datas if not d[0].endswith(unused)]

pyz = PYZ(analysis.pure)


def program(name, console):
    return EXE(
        pyz,
        analysis.scripts,
        exclude_binaries=True,
        name=name,
        console=console,
        icon=str(icon),
        upx=False,  # Antivirus programs dislike compressed programs.
    )


COLLECT(
    program("LMU Voice Engineer", console=False),
    program("voice-engineer", console=True),
    analysis.binaries,
    analysis.datas,
    name="LMU Voice Engineer",
    upx=False,
)
