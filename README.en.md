[简体中文](README.md) | **English** | [日本語](README.ja.md)

# VoxScribe · Offline Speech-to-Text for Windows

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
![Platform](https://img.shields.io/badge/Windows-10%2F11%20x64-0078D6)
![Offline](https://img.shields.io/badge/100%25-offline-brightgreen)

**Record / import audio → recognise locally → view, copy, export TXT / SRT / JSON / Markdown.**
No Python install, no network, no account; your audio and text never leave your computer.

> **Note:** the interface is currently in **Chinese**. The bundled engines are tuned for Chinese and also handle English (SenseVoice and Qwen3-ASR are multilingual).

---

## Download

| Edition | Download | Notes |
|---|---|---|
| **Single-file EXE (recommended to start)** | [VoxScribe-Standalone.exe](https://github.com/regdiliKUN/VoxScribe-Offline-ASR/releases/download/v1.0.1/VoxScribe-Standalone.exe) | A true single EXE, double-click to use; built-in SenseVoice + Paraformer engines, VAD and ffmpeg |
| **Full portable edition (recommended for accuracy)** | [VoxScribe-Portable-win64.zip](https://github.com/regdiliKUN/VoxScribe-Offline-ASR/releases/download/v1.0.1/VoxScribe-Portable-win64.zip) | Unzip and double-click `VoxScribe.exe`; additionally includes the **Qwen3-ASR 0.6B top-accuracy engine** |
| Checksums | [SHA256SUMS.txt](https://github.com/regdiliKUN/VoxScribe-Offline-ASR/releases/download/v1.0.1/SHA256SUMS.txt) | SHA-256 of both release packages, to verify integrity after downloading |
| All versions | [Releases page](https://github.com/regdiliKUN/VoxScribe-Offline-ASR/releases/latest) | Older versions, source archives |

> Both editions are **portable, no installation**: no Python, no VC++ runtime install, no administrator rights.
> The single-file edition unpacks its built-in models on first start (about 10–30 s), then starts normally.
> The portable edition starts faster; its models live in `models/` next to the EXE — don't delete them.

---

## How to use

1. Download either edition above. For the single-file edition, double-click `VoxScribe-Standalone.exe`;
   for the portable edition, unzip it into any folder (preferably a path without special symbols), then double-click `VoxScribe.exe`.
2. **The first run automatically creates a `VoxScribe` shortcut on the desktop.**
   Right-click it → "Open file location" goes straight to the EXE's folder
   (the shortcut targets the EXE itself, not a launcher).
3. Get audio, either way:
   - Click "● 开始录音" (Start recording), choose an input device in the "麦克风" (Microphone) drop-down, speak while watching the level meter, then click "■ 停止录音" (Stop recording);
     the recording is saved automatically and transcription starts immediately.
   - Click "导入音频文件…" (Import audio file…), or drag a file into the window. Supported:
     WAV / MP3 / FLAC / OGG / Opus / M4A / AAC / WMA / AIFF / MP4 / MKV / MOV / AVI / WebM and more.
4. Choose a recognition engine at the top right and click "开始转写" (Start transcription). Long audio is split automatically at silences and recognised segment by segment; you can "取消" (Cancel) at any time.
5. The result area is editable; tick "显示时间戳" (Show timestamps) or click "复制全文" (Copy all);
   click "导出 ▾" (Export) to choose TXT / SRT / JSON / Markdown, and after exporting you can open the containing folder in one click.
6. "历史" (History) shows/deletes past transcriptions; "设置" (Settings) switches engine, language, theme, encoding, VAD, auto-copy and more.

### Command line (advanced / batch)

Both editions include a headless mode for batch transcription or automation:

```bat
VoxScribe.exe --version
VoxScribe.exe --cli --selftest
VoxScribe.exe --cli --verify-models
VoxScribe.exe --cli -i "D:\recordings\meeting.mp3" --engine auto -o "D:\output\meeting.txt"
VoxScribe.exe --cli -i "D:\recordings\meeting.mp3" --engine qwen3 --timestamps -o "D:\output\meeting.srt"
VoxScribe.exe --cli --create-shortcut
```

`--selftest` outputs JSON (version, whether packaged, model availability, integrity, ffmpeg, desktop path, log path).
Output encoding defaults to UTF-8 with BOM (friendly to Excel/Notepad) and can be changed to UTF-8 or GB18030 in Settings.

---

## Recognition engines and how they were chosen

The models weren't picked on a whim: after online research, 9 candidate engines were run through the same CER / RTF comparison on a home-made **evaluation set of 39 Chinese/English clips with reference transcripts**
(including heavy noise, 8 kHz telephone band, 16 kbps MP3, reverb, 1.3× speed, overlapping voices, silence and 44.1 kHz stereo). Detailed data is in [`docs/RESEARCH.md`](docs/RESEARCH.md) (Chinese).

| Engine | Parameters / size | Measured results | Best for |
|---|---|---|---|
| **Qwen3-ASR 0.6B int8** (default, full edition) | 0.6B / ≈840 MB | CER **0.0000** on 39 clips; zero hallucinations on heavy noise/silence; built-in punctuation | Highest accuracy, dialects and mixed Chinese-English |
| **SenseVoice-Small int8** | 234M / ≈229 MB | CER 0.0085 on 39 clips; ≈47× real time; multilingual + punctuation + ITN | Balanced first choice, default in the single-file edition |
| **Paraformer-small int8** | 220M / ≈79 MB | CER 0.0012 on 39 clips; ≈125× real time | Low-end machines, very long batch audio |

**Why Whisper isn't the default**: on public benchmarks Whisper-large-v3 has about 18.87% CER on the WenetSpeech meeting set, while Chinese-specific models get below 5%; research also showed SenseVoice/FunASR on CPU being faster than
Whisper on GPU. The Whisper ecosystem is better as a multilingual fallback than as the Chinese default.

**Automatic fallback**: if any engine's model is missing, a file is corrupt or it errors at run time, it automatically switches to the next available engine
and shows a notice in the result area; corrupt models are caught early by size/SHA-256 checks against `models/manifest.json`.

---

## Project structure

```
VoxScribe/
├── src/voxscribe/
│   ├── main.py                  # GUI / CLI dual entry point
│   ├── core/
│   │   ├── audio.py             # import, resampling, recording, VAD segmentation
│   │   ├── transcriber.py       # segmented transcription, progress, cancellation, fault tolerance
│   │   ├── export.py            # atomic TXT/SRT/JSON/MD export
│   │   ├── config.py            # crash-safe configuration
│   │   ├── history.py           # local SQLite history
│   │   ├── shortcut.py          # desktop .lnk creation + read-back verification
│   │   └── integrity.py         # model size / SHA-256 checks
│   ├── engines/{base,sherpa_engines,manager}.py
│   └── ui/{app,styles}.py       # PySide6 UI
├── scripts/
│   ├── download_models.py       # rebuild the model package from official releases (resumable)
│   └── build.py                 # PyInstaller single-file / portable builds
├── tests/                       # automated tests (see docs/TEST_REPORT.md)
├── docs/{RESEARCH,ARCHITECTURE,ITERATIONS,ITERATION_REPORT_23_42,ITERATION_REPORT_43_62,ITERATION_REPORT_63_82,TEST_REPORT}.md
├── models/                      # manifest.json + notes committed; weights downloaded by script
├── README.md / LICENSE / NOTICE.md / requirements.txt
```

---

## Building from source

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install pyinstaller pillow pytest imageio-ffmpeg

:: Download models (--all includes Qwen3, about 1.2 GB; --light only about 310 MB)
.venv\Scripts\python.exe scripts\download_models.py --all
.venv\Scripts\python.exe scripts\download_models.py --verify

:: Tests
.venv\Scripts\python.exe -m pytest tests -q

:: Package
.venv\Scripts\python.exe scripts\build.py --mode all
```

Outputs are in `dist/standalone/`, `dist/portable/` and `dist/VoxScribe-Portable-win64.zip`.

---

## FAQ

| Symptom | What to do |
|---|---|
| Slow first start | The single-file edition must unpack its built-in models; use the portable edition for start-up in seconds |
| "Recognition model not found" | For the portable edition, make sure `models/` is in the same folder as the EXE; re-download the full package |
| "Model file incomplete" | The download was truncated; run `--cli --verify-models` to find the file and re-download |
| Recording button errors | Check microphone permission in Windows "Settings → Privacy → Microphone" and whether another program has exclusive use of the device |
| Importing M4A / MP4 fails | Needs ffmpeg (embedded in the EXE for the single-file edition, at `_internal\ffmpeg.exe` for the portable edition — both shipped); WAV/MP3/FLAC are decoded natively by libsndfile without ffmpeg |
| No desktop shortcut | "工具 → 创建/修复桌面快捷方式" (Tools → Create/repair desktop shortcut), or `--cli --create-shortcut` on the command line |
| Empty result | First check the level meter moves; for very quiet/far-field recordings try the Qwen3 engine |

Log location: `%LOCALAPPDATA%\VoxScribe\voxscribe.log` (settings/history are in the same folder).

---

## License and acknowledgements

Project code is licensed under AGPL-3.0; licences of third-party components and models are in [`NOTICE.md`](NOTICE.md).
Thanks to the open-source communities of k2-fsa/sherpa-onnx, FunAudioLLM/SenseVoice, modelscope/FunASR,
QwenLM/Qwen3-ASR, Silero VAD, Qt, FFmpeg and others.

**Iteration log**: [`docs/ITERATIONS.md`](docs/ITERATIONS.md) ·
**Quality iteration report (rounds 23–42)**: [`docs/ITERATION_REPORT_23_42.md`](docs/ITERATION_REPORT_23_42.md) ·
**Deep iteration report (rounds 43–62)**: [`docs/ITERATION_REPORT_43_62.md`](docs/ITERATION_REPORT_43_62.md) ·
**Third batch report (rounds 63–82)**: [`docs/ITERATION_REPORT_63_82.md`](docs/ITERATION_REPORT_63_82.md) ·
**Test report**: [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md) ·
**Technical research**: [`docs/RESEARCH.md`](docs/RESEARCH.md) (all Chinese)
