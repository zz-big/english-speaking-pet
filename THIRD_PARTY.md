# Third-party software

The code of this project is under the [MIT licence](LICENSE); the dictionary has [its own](dictionary/LICENSE.md).
The packaged app also holds the programs below, each under its own licence. Their texts are in the app's `licenses`
folder.

| What | Licence | Where from |
|---|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) (`llama-server`) | MIT | the project's releases, unchanged |
| [LLVM OpenMP](https://openmp.llvm.org/) (Windows) | Apache-2.0 with LLVM exceptions | comes with llama.cpp |
| [FFmpeg](https://ffmpeg.org/) (not on Linux) | GPL-3.0-or-later, as built with x264 and x265 | macOS: [Homebrew](https://formulae.brew.sh/formula/ffmpeg); Windows: [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) |
| [Python](https://www.python.org/) | PSF-2.0 | [python-build-standalone](https://github.com/astral-sh/python-build-standalone) |
| [fsrs](https://github.com/open-spaced-repetition/py-fsrs) | MIT | PyPI |
| [NumPy](https://numpy.org/) | BSD-3-Clause | PyPI |
| [pywebview](https://pywebview.flowrl.com/) (not on Linux) | BSD-3-Clause | PyPI |
| [PyObjC](https://pyobjc.readthedocs.io/) (macOS) | MIT | PyPI |
| [PyInstaller](https://pyinstaller.org/)'s start program | GPL-2.0-or-later, with an exception for the apps it starts | PyPI |

FFmpeg is a separate program that the app runs. Its source, and that of the libraries built into it, is available at
the addresses above.

The app downloads its models when it is first opened; they are not part of it:

| Model | Licence |
|---|---|
| [Qwen3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) | Apache-2.0 |
| [Qwen3-ASR 1.7B](https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF) | Apache-2.0 |
