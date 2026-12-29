<h1 align="center">Featuring</h1>
<p align="center"><strong>Local vocal conversion for Apple Silicon Macs</strong></p>
<p align="center">
  <a href="#build-from-source">Build for Mac</a> ·
  <a href="#first-take">First take</a> ·
  <a href="#console-finishes">Console finishes</a>
</p>

[![Amber Studio Console showing a converted take, matched peak meters and a waveform](docs/images/amber.jpg)](docs/images/amber.jpg)

Featuring converts a dry vocal with an RVC voice model on your Mac. Switch between the original and the converted take at the same point in a phrase, then export a mono WAV that keeps the source length and sample rate.

## Getting started

**Apple Silicon · macOS 14 or later · About 3 GB free for engine setup**

1. [Build Featuring from source](#build-from-source) and open `build/Featuring.app`.
2. Click **Set Up Engine** if prompted. The first setup downloads Python dependencies and inference assets.
3. Bring a dry vocal recording and a trusted RVC inference model. You can work locally once setup is complete.

## Pluto voice model

[Download Pluto.zip](https://github.com/amalary/Featuring/releases/download/pluto-v1/Pluto.zip) from the [Pluto model release](https://github.com/amalary/Featuring/releases/tag/pluto-v1). The model and index are separate from the application source.

1. Extract the ZIP and drop `Pluto.pth` and `Pluto.index` onto the console together.
2. Click **Save Voice** to add **Pluto** to your local library.
3. Choose your own dry WAV and follow the steps below.

Use only with permission from the relevant rights holders. The [release notes](https://github.com/amalary/Featuring/releases/tag/pluto-v1) include the download checksum.

## First take

1. **Load your source.** Drop a dry WAV and a trusted inference `.pth` onto the console. Add the matching `.index` if available. **Save Voice** stores the model and index together for later sessions.
2. **Set the pitch.** Start at 0 semitones with **Extra High** and 30% index blend. Drag a knob vertically, type a value or double-click to reset. If the result sounds metallic, try less index blend.
3. **Convert to WAV.** Choose a new filename. Featuring exports 24-bit PCM or 32-bit float for quiet or high-precision material.
4. **Compare the takes.** Click the waveform to jump to a phrase. Press Space to play or pause. Switch between **Original** and **Converted** to hear the same moment in both takes. **Show WAV** reveals the export in Finder.

### Pick a level match

| Mode | What it matches | When to use it |
| --- | --- | --- |
| Peak | Highest sample across the input channels | Keep the same peak headroom |
| LUFS | Integrated loudness | Compare takes by ear |
| RMS | Average signal energy | Match short phrases |
| Off | No target level | Keep the model's output gain when possible |

Featuring limits gain to avoid sample clipping and reports any shortfall. LUFS falls back to RMS for very short or quiet audio.

## Console finishes

**Amber Studio Console** appears above. The menu in the upper right switches finishes and remembers your choice. Select any screenshot to open it at full resolution.

| Green Phosphor | Blue Analyzer Glass |
| :---: | :---: |
| [![Green display with segmented meters](docs/images/green.jpg)](docs/images/green.jpg) | [![Blue glass panel with digital meters](docs/images/blue.jpg)](docs/images/blue.jpg) |
| **Steel Rack** | **Silver Faceplate** |
| [![Steel panel with cyan waveform](docs/images/steel.jpg)](docs/images/steel.jpg) | [![Silver panel with analog meters](docs/images/silver.jpg)](docs/images/silver.jpg) |

The screenshots use demonstration names and waveform data. No voice models or vocal takes are included in the source repository.

## Local storage and model trust

Conversion runs locally through [Applio](https://github.com/IAHispano/Applio). Featuring keeps the earlier `~/Library/Application Support/Vocal Converter/` location so existing installations retain their engine and saved voices. **Save Voice** copies files into the `Voice Models` subfolder.

Only open models and indexes from sources you trust. Use recordings and voices you own or have permission to work with. See the [Applio terms](third-party/Applio-TERMS.md).

## Build from source

Use an Apple Silicon Mac with Xcode Command Line Tools and the [python.org macOS installer for Python 3.12](https://www.python.org/downloads/macos/). The build uses the framework at `/Library/Frameworks/Python.framework/Versions/3.12`. Run from the repository root.

```sh
python3 tools/build.py
python3 -m unittest discover -s tests -v
open build/Featuring.app
```

The first build fetches a pinned Applio commit and verifies the FFmpeg source checksum before compiling it. Subsequent builds reuse `.cache/`. To use an existing Applio checkout, set `APPLIO_REPO` to its path. Only the pinned Git tree is exported.

| Command | Result |
| --- | --- |
| `python3 tools/build.py --dmg` | Build the app and verify the disk image in `build/` |
| `bash tools/screenshots.sh` | Test the console and refresh all five screenshots on a Mac with a graphical session |
| `python3 -m unittest discover -s tests -v` | Check input protection, settings and setup. The bundle test runs after a build. |

### Windows

Use 64-bit Windows 11 with Git and Python 3.12 or later. The app bundles its own Python 3.12 and FFmpeg 9.1. Conversion runs on the CPU.

```sh
python tools/build_windows.py
build\Featuring-Windows\Featuring.exe
```

Click **Set Up Engine** on first launch. The engine, saved voices and settings live in `%LOCALAPPDATA%\Featuring`. Keep `Featuring.exe` beside its `resources` folder if you move it.

[app.py](src/app.py) replaces the native host and [windows.js](src/windows.js) connects it to the same console. To check the window with your own files, run `tests/windows_console.py` with the bundled Python.

### Inside the app

- [Native host](src/main.swift) handles files, the voice library, playback and the Python process.
- [Console](src/studio.html) and [controls](src/console.js) render in WebKit.
- [Engine setup](src/engine_setup.py) installs [pinned dependencies](src/engine-lock.txt). The [conversion bridge](src/converter.py) manages temporary files and verified exports.
- [Renderer](src/render.py) handles inference, resampling, overlapping sections and level matching.

Third-party notices are in [third-party](third-party/). The disk image also contains the FFmpeg source and Python license.
