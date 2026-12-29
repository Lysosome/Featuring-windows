<h1 align="center">Featuring</h1>
<p align="center"><strong>Local vocal conversion for Windows 11</strong></p>
<p align="center">
  <a href="#build-from-source">Build for Windows</a> ·
  <a href="#first-take">First take</a> ·
  <a href="#console-finishes">Console finishes</a>
</p>

[![Amber Studio Console showing a converted take, matched peak meters and a waveform](docs/images/amber.jpg)](docs/images/amber.jpg)

Featuring converts a dry vocal with an RVC voice model on your PC. Switch between the original and the converted take at the same point in a phrase, then export a mono WAV that keeps the source length and sample rate.

This is a Windows port of [amalary/Featuring](https://github.com/amalary/Featuring), the original Mac app. It is a standalone app, not a VST. Use it alongside a DAW such as Cubase by exporting and importing WAVs.

## Getting started

**64-bit Windows 11 · No graphics card needed · About 3 GB free for engine setup**

1. [Build Featuring from source](#build-from-source) and open `build\Featuring-Windows\Featuring.exe`.
2. Click **Set Up Engine** if prompted. The first setup downloads Python dependencies and inference assets.
3. Bring a dry vocal recording and a trusted RVC inference model. You can work locally once setup is complete.

### Speed

Conversion runs on the CPU. On a 4-core laptop from 2020 with Extra High quality, a 3:30 vocal took 5 min 42 s and a 20-second clip took about 48 s. Each conversion includes about 15 s of loading.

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
4. **Compare the takes.** Click the waveform to jump to a phrase. Press Space to play or pause. Switch between **Original** and **Converted** to hear the same moment in both takes. **Show WAV** reveals the export in File Explorer.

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

The screenshots come from the Mac app and use demonstration names and waveform data. The Windows console has the same layout with Windows fonts. No voice models or vocal takes are included in the source repository.

## Local storage and model trust

Conversion runs locally through [Applio](https://github.com/IAHispano/Applio). The engine, saved voices and settings live in `%LOCALAPPDATA%\Featuring`. **Save Voice** copies files into the `Voice Models` subfolder.

Only open models and indexes from sources you trust. Use recordings and voices you own or have permission to work with. See the [Applio terms](third-party/Applio-TERMS.md).

## Build from source

Install [Git](https://git-scm.com/download/win) and [Python 3.12 or later](https://www.python.org/downloads/windows/), then run from the repository root.

```sh
python tools/build_windows.py
python -m unittest discover -s tests -v
build\Featuring-Windows\Featuring.exe
```

The build downloads Python 3.12 and FFmpeg 9.1, checks both against pinned checksums and fetches a pinned Applio commit. Subsequent builds reuse `.cache/`. The app uses its own Python, so your installed version doesn't matter once it is built.

Keep `Featuring.exe` beside its `resources` folder if you move it. The app is unsigned, so Windows or your antivirus may warn about it on other PCs.

To check the window with your own files, run `tests/windows_console.py` with the bundled Python.

### Inside the app

- [Windows host](src/app.py) handles files, the voice library, playback and the Python process.
- [Console](src/studio.html) and [controls](src/console.js) render in WebView2, connected by [windows.js](src/windows.js).
- [Engine setup](src/engine_setup.py) installs [pinned dependencies](src/engine-lock.txt). The [conversion bridge](src/converter.py) manages temporary files and verified exports.
- [Renderer](src/render.py) handles inference, resampling, overlapping sections and level matching.

Third-party notices are in [third-party](third-party/). The build also includes the FFmpeg and Python licenses.

## Mac version

For the Mac app, use the [original repository](https://github.com/amalary/Featuring). Its [native host](src/main.swift) and [build script](tools/build.py) are still here, but the shared engine scripts have changed and have not been tested on a Mac.
