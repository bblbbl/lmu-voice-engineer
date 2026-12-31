# Builds the folder with the program: pyinstaller packaging/voice-engineer.spec
# It contains two programs that share everything else: one with the window, and
# one for the console, because a windowed program cannot print anything.

from pathlib import Path

from PIL import Image
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

root = Path(SPECPATH).parent

# Also used by the installer.
icon = root / "build" / "icon.ico"
icon.parent.mkdir(exist_ok=True)
with Image.open(root / "src/voice_engineer/ui/icon.png") as picture:
    sizes = [(size, size) for size in (16, 20, 24, 32, 48, 64, 128, 256)]
    picture.save(icon, sizes=sizes)

analysis = Analysis(
    ["launcher.py"],
    pathex=[str(root / "src")],
    # Vosk loads its library by path, so PyInstaller does not notice it.
    binaries=collect_dynamic_libs("vosk", search_patterns=["*.dll", "*.dyld", "*.so"]),
    datas=[
        *collect_data_files("voice_engineer"),
        # Pronunciation rules. The rest is for languages we do not have.
        *collect_data_files("piper_tts", includes=["espeak-ng-data/**"]),
        (str(root / "LICENSE"), "."),
    ],
    # Imported only by the libraries' own tools.
    excludes=["tkinter", "PIL"],
)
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
