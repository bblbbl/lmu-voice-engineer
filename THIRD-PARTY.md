# Third-party software

LMU Voice Engineer is free software under the [GNU General Public License, version 3 or later](LICENSE). It is made with the software below, which has licenses of its own.

## Included in the Windows installer

| Component | License | Source code |
|---|---|---|
| [Python](https://www.python.org) | PSF-2.0 | https://github.com/python/cpython |
| [Qt](https://www.qt.io) and [PySide6](https://pyside.org) | GPL-3.0 (also offered under LGPL-3.0) | https://code.qt.io |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) | GPL-3.0-or-later | https://github.com/OHF-Voice/piper1-gpl |
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng), as a part of Piper | GPL-3.0-or-later | https://github.com/espeak-ng/espeak-ng |
| [Vosk](https://alphacephei.com/vosk) | Apache-2.0 | https://github.com/alphacep/vosk-api |
| Kaldi and OpenFst, as parts of Vosk | Apache-2.0 | https://github.com/alphacep/kaldi, https://github.com/alphacep/openfst |
| OpenBLAS and LAPACK, as parts of Vosk | BSD-3-Clause | https://github.com/OpenMathLib/OpenBLAS, https://github.com/alphacep/clapack |
| GCC runtime libraries, with Vosk | GPL-3.0 with the GCC Runtime Library Exception | https://gcc.gnu.org |
| winpthreads, with Vosk | MIT and BSD-3-Clause | https://github.com/mingw-w64/mingw-w64 |
| [ONNX Runtime](https://onnxruntime.ai) | MIT | https://github.com/microsoft/onnxruntime |
| [sounddevice](https://python-sounddevice.readthedocs.io) and [PortAudio](https://www.portaudio.com) | MIT | https://github.com/spatialaudio/python-sounddevice, https://github.com/PortAudio/portaudio |
| [pyLMUSharedMemory](https://github.com/TinyPedal/pyLMUSharedMemory) | MIT | https://github.com/TinyPedal/pyLMUSharedMemory |

They bring smaller Python packages with them. The installed program has the full license texts of all of them, with the exact versions, in `THIRD-PARTY-LICENSES.txt`. Qt itself contains other projects, listed in [its documentation](https://doc.qt.io/qt-6/licenses-used-in-qt.html).

## Downloaded at the first start

| Component | License |
|---|---|
| Vosk models [`vosk-model-small-ru-0.22` and `vosk-model-small-en-us-0.15`](https://alphacephei.com/vosk/models) | Apache-2.0 |
| Piper voices [`ru_RU-denis-medium` and `en_US-joe-medium`](https://huggingface.co/rhasspy/piper-voices) | Their datasets and base model are CC0 |

## Trademarks

This project is not affiliated with or endorsed by Studio 397, Motorsport Games or the organizers of the 24 Hours of Le Mans. Le Mans Ultimate and other names belong to their owners.
