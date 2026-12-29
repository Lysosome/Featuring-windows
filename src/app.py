"""Windows host for the Featuring console. Counterpart of main.swift."""
import ctypes
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

RESOURCES = Path(__file__).resolve().parent
sys.path[:0] = [str(RESOURCES), str(RESOURCES / "host")]

import numpy as np
import sounddevice as sd
import soundfile as sf
import webview
from webview.dom import DOMEventHandler

from windows_job import Job

SUPPORT = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Featuring"
EXTENSIONS = ("wav", "pth", "index")
DEFAULT_SKIN = "Amber Studio Console"


def inspect_audio(path):
    """Whole-file peak and up to 8192 waveform bins, read in blocks."""
    with sf.SoundFile(path) as audio:
        frames = audio.frames
        if frames <= 0:
            raise ValueError("Empty file.")
        bins = np.zeros(min(8192, frames), dtype=np.float32)
        start = 0
        for block in audio.blocks(65536, dtype="float32", always_2d=True):
            level = np.abs(block).max(axis=1)
            np.maximum.at(bins, (start + np.arange(len(level))) * len(bins) // frames, level)
            start += len(level)
        peak = float(bins.max())
        if not math.isfinite(peak):
            raise ValueError("Invalid samples.")
        return dict(name=path.name, rate=audio.samplerate, seconds=frames / audio.samplerate,
                    channels=audio.channels, bins=[round(float(x), 5) for x in bins],
                    peak=20 * math.log10(max(peak, 1e-12)))


class Player:
    """Plays from memory, so files stay free for Cubase to use."""

    def __init__(self, path):
        self.data, self.rate = sf.read(path, dtype="float32", always_2d=True)
        self.data = self.data[:, :2]
        self.seconds = len(self.data) / self.rate
        self.frame, self.stream, self.ended = 0, None, threading.Event()

    def play(self, position):
        self.seek(position if position < self.seconds else 0)
        self.stream = sd.OutputStream(samplerate=self.rate, channels=self.data.shape[1],
                                      dtype="float32", callback=self.fill,
                                      finished_callback=self.ended.set)
        self.stream.start()

    def fill(self, out, count, _time, _status):
        chunk = self.data[self.frame:self.frame + count]
        out[:len(chunk)] = chunk
        out[len(chunk):] = 0
        self.frame += len(chunk)
        if len(chunk) < count:
            raise sd.CallbackStop

    def seek(self, position):
        self.frame = min(len(self.data), int(max(0, position) * self.rate))

    @property
    def position(self):
        return self.frame / self.rate

    def stop(self):
        if self.stream:
            self.stream.close()
            self.stream = None


class Api:
    """The only object the page can call."""

    def __init__(self, handle):
        self._handle = handle

    def post(self, message):
        self._handle(message)


class Studio:
    """All state changes run on one worker thread, in order."""

    def __init__(self, support=SUPPORT, pending=()):
        self.support, self.library = Path(support), Path(support) / "Voice Models"
        self.files, self.voices, self.saved = {}, {}, ""
        self.player, self.position, self.slot = None, 0.0, "wav"
        self.task, self.setting_up, self.cancelled, self.ready = None, False, False, False
        self.output, self.source_id = None, None
        self.pending = [Path(x) for x in pending]
        self.folder = Path.home() / "Downloads"
        self.jobs, self.window = queue.Queue(), None

    # Window

    def open(self):
        self.window = webview.create_window(
            "Featuring", html=(RESOURCES / "studio.html").read_text(encoding="utf-8"),
            js_api=Api(lambda message: self.do(self.receive, message)),
            width=1036, height=713, min_size=(836, 629), background_color="#110f0f")
        self.window.events.shown += self.dark_title
        self.window.events.loaded += self.page_loaded
        self.window.events.closing += self.may_close
        return self.window

    def dark_title(self):
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(self.handle()), 20, ctypes.byref(on), 4)

    def handle(self):
        return self.window.native.Handle.ToInt64()

    def page_loaded(self):
        self.window.dom.document.events.drop += DOMEventHandler(self.dropped, True, False)
        threading.Thread(target=self.work, daemon=True).start()
        threading.Thread(target=self.tick, daemon=True).start()
        self.do(self.begin)

    def begin(self):
        self.emit(skin=self.settings().get("skin", DEFAULT_SKIN))
        self.refresh()
        if self.pending:
            self.accept(self.pending)
        self.launch("ready")

    def may_close(self):
        # Runs on the window's own thread, so it must not wait for the page.
        if self.task is None:
            return True
        self.do(self.info, "Wait for setup to finish." if self.setting_up
                else "Cancel the conversion before closing.")
        return False

    def do(self, action, *args):
        self.jobs.put((action, args))

    def work(self):
        while True:
            action, args = self.jobs.get()
            try:
                action(*args)
            except Exception as error:
                self.problem(str(error))

    def emit(self, **state):
        self.window.run_js(f"window.update({json.dumps(state)})")

    def info(self, text):
        self.emit(status=text)

    def problem(self, text):
        self.info("Check your files and try again.")
        ctypes.windll.user32.MessageBoxW(ctypes.c_void_p(self.handle()), text, "Featuring", 0x30)

    # Settings and voice library

    def settings(self):
        try:
            data = json.loads((self.support / "settings.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def set_skin(self, name):
        self.support.mkdir(parents=True, exist_ok=True)
        (self.support / "settings.json").write_text(
            json.dumps(self.settings() | {"skin": name}), encoding="utf-8")

    def refresh(self):
        folders = self.library.iterdir() if self.library.is_dir() else ()
        self.voices = {x.name: x for x in folders
                       if not x.name.startswith(".") and (x / "model.pth").is_file()}

        def natural(name):
            return [(0, int(x), "") if x.isdecimal() else (1, 0, x.casefold())
                    for x in re.split(r"(\d+)", name) if x]
        self.emit(library=sorted(self.voices, key=natural))
        self.show_files()

    def show_files(self):
        def name(key):
            return self.files[key].name if key in self.files else ""
        self.emit(voice=self.saved, model=name("pth"), index=name("index"), source=name("wav"))

    def load(self, name):
        folder = self.voices.get(name)
        if not folder:
            return
        if not (folder / "model.pth").is_file():
            self.refresh()
            self.info("Voice unavailable.")
            return
        self.saved = name
        self.files["pth"] = folder / "model.pth"
        self.files.pop("index", None)
        if (folder / "model.index").is_file():
            self.files["index"] = folder / "model.index"
        self.show_files()
        self.info(f"Loaded {name}.")

    def save(self):
        model = self.files.get("pth")
        if not model:
            return self.info("Choose a .pth model first.")
        if self.saved:
            return self.info("This voice is already saved.")
        self.info("Saving voice…")
        folder = self.library / f".import-{uuid.uuid4()}"
        folder.mkdir(parents=True)
        try:
            stem = model.parent.name if model.name == "model.pth" else model.stem
            title = stem.strip(". ")[:60].strip(". ") or "Voice"
            name, i = title, 2
            while (self.library / name).exists():
                name, i = f"{title} ({i})", i + 1
            shutil.copyfile(model, folder / "model.pth")
            if "index" in self.files:
                shutil.copyfile(self.files["index"], folder / "model.index")
            folder.rename(self.library / name)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        self.refresh()
        self.load(name)
        self.info(f"Saved {name} in your voice library.")

    # Files

    def dropped(self, event):
        files = event.get("dataTransfer", {}).get("files", [])
        paths = [x["pywebviewFullPath"] for x in files if x.get("pywebviewFullPath")]
        self.do(self.accept, [Path(x) for x in paths])

    def accept(self, paths):
        if not paths or (self.task and (self.ready or self.setting_up)):
            return
        batch = {}
        for path in paths:
            ext = path.suffix.lower()[1:]
            if ext not in EXTENSIONS or ext in batch or not path.is_file():
                return self.info("Drop one WAV, one PTH and an optional INDEX file.")
            batch[ext] = path
        if "pth" in batch and self.files.get("pth") != batch["pth"]:
            self.files.pop("index", None)
        if "pth" in batch or "index" in batch:
            self.saved = ""
        self.files.update(batch)
        self.folder = paths[0].parent
        if "wav" in batch:
            self.stop(reset=True)
            self.slot = "wav"
            self.files.pop("out", None)
            self.source_id = uuid.uuid4()
            self.emit(reset=True)
            self.analyze("wav")
        self.show_files()
        self.info("Use Save Voice to keep this model and its index." if "pth" in batch
                  else "Files loaded.")

    def analyze(self, key):
        path, source_id = self.files[key], self.source_id

        def show(data):
            if source_id != self.source_id or self.files.get(key) != path:
                return
            if data:
                self.emit(**{key: data})
            else:
                self.info("Couldn’t read the WAV preview. Check its format.")

        def read():
            try:
                data = inspect_audio(path)
            except Exception:
                data = None
            self.do(show, data)
        threading.Thread(target=read, daemon=True).start()

    def choose(self, ext):
        if ext not in EXTENSIONS:
            return
        chosen = self.window.create_file_dialog(
            webview.FileDialog.OPEN, directory=str(self.folder),
            file_types=(f"{ext.upper()} files (*.{ext})",))
        if chosen:
            self.accept([Path(chosen[0])])

    # Playback

    def transport(self):
        self.emit(position=self.position, playing=self.player is not None, slot=self.slot)

    def tick(self):
        while True:
            time.sleep(.05)
            if self.player:
                self.do(self.advance)

    def advance(self):
        if not self.player:
            return
        if self.player.ended.is_set():
            self.player.stop()
            self.player, self.position = None, 0.0
        else:
            self.position = self.player.position
        self.transport()

    def stop(self, reset=False):
        if self.player:
            self.position = self.player.position
            self.player.stop()
            self.player = None
        if reset:
            self.position = 0.0
        self.transport()

    def play(self, key):
        if key not in self.files:
            return
        self.stop()
        self.slot = key
        player = Player(self.files[key])
        try:
            player.play(self.position)
        except sd.PortAudioError as error:
            player.stop()
            raise RuntimeError("Windows couldn't open your audio output. If Cubase is using it "
                               f"exclusively, close the project or change its driver.\n\n{error}")
        self.player = player
        self.transport()

    def seek(self, position):
        self.position = max(0.0, position)
        if self.player:
            self.player.seek(self.position)
        self.transport()

    # Engine

    def export(self, message):
        if "wav" not in self.files or "pth" not in self.files:
            return self.info("Choose a dry WAV and a voice model first.")
        source = self.files["wav"]
        chosen = self.window.create_file_dialog(
            webview.FileDialog.SAVE, directory=str(source.parent),
            save_filename=source.stem + "-converted.wav", file_types=("WAV files (*.wav)",))
        if not chosen:
            return
        target = Path(chosen if isinstance(chosen, str) else chosen[0])
        if target.suffix.lower() != ".wav":
            return self.info("Choose a name ending in .wav.")
        if target.exists():
            try:
                target.open("r+b").close()
            except PermissionError:
                return self.info("That WAV is open in another app. Choose a new name.")
        self.stop(reset=True)
        self.output = target
        self.launch("convert", source, self.files["pth"], self.files.get("index", ""),
                    int(message["pitch"]), target, message["quality"], message["mode"],
                    int(message["mix"]) / 100)

    def launch(self, action, *args):
        if self.task:
            return
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
        env.update(PYTHONHOME=str(RESOURCES / "runtime"), PYTHONNOUSERSITE="1",
                   PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", PYTHONUTF8="1")
        process = subprocess.Popen(
            [str(RESOURCES / "runtime/python.exe"), str(RESOURCES / "converter.py"), action,
             *map(str, args)], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW)
        job = Job()  # Held by the reader thread. If this app dies, the engine stops too.
        job.add(process)
        self.task, self.setting_up, self.cancelled = process, action == "setup", False
        self.emit(busy=action, status="Starting conversion…" if action == "convert"
                  else "Checking engine…")

        def read(job):
            final = {}
            for line in process.stdout:
                line = line.strip()
                try:
                    data = json.loads(line[3:]) if line.startswith("VC ") else None
                except ValueError:
                    data = None
                if data and "status" in data:
                    self.do(self.info, data["status"])
                elif data:
                    final = data
                elif line:
                    final = {"error": line[-500:]}
            process.wait()
            self.do(self.finished, final)
        threading.Thread(target=read, args=(job,), daemon=True).start()

    def finished(self, data):
        self.task, self.setting_up = None, False
        self.emit(busy="")
        if isinstance(data.get("ready"), bool):
            self.ready = data["ready"]
            prompt = ("Files loaded." if self.files else
                      "Drop a WAV, PTH or INDEX file anywhere on the console.")
            self.emit(ready=self.ready, status=prompt if self.ready
                      else "Set up the engine to start converting.")
        elif data.get("result") and self.output:
            self.stop(reset=True)
            self.files["out"], self.slot = self.output, "out"
            self.analyze("out")
            self.emit(result=data["result"], output=self.output.name, slot=self.slot)
        elif self.cancelled:
            self.info("Conversion cancelled.")
        else:
            self.problem(data.get("error") or "Engine stopped unexpectedly.")

    def cancel(self):
        if self.setting_up or not self.task:
            return
        self.cancelled = True
        self.info("Cancelling…")
        try:
            self.task.stdin.write("cancel\n")
            self.task.stdin.flush()
        except OSError:
            pass  # It has just finished.

    def receive(self, message):
        action, value = message.get("action"), message.get("value")
        if action == "skin":
            self.set_skin(str(value))
        elif action == "cancel":
            self.cancel()
        elif self.task:
            return
        elif action == "pick":
            self.choose(value)
        elif action == "load":
            self.load(value)
        elif action == "save":
            self.save()
        elif action == "clear":
            self.files.pop("index", None)
            self.saved = ""
            self.show_files()
            self.info("Index cleared.")
        elif action == "convert":
            if self.ready:
                self.export(message)
            else:
                self.launch("setup")
        elif action == "reveal" and "out" in self.files:
            subprocess.Popen(f'explorer.exe /select,"{self.files["out"]}"')
        elif action == "listen" and value in ("wav", "out"):
            self.play(value)
        elif action == "toggle":
            if self.player:
                self.stop()
            else:
                self.play(self.slot)
        elif action == "stop":
            self.stop(reset=True)
        elif action == "seek" and isinstance(value, (int, float)):
            self.seek(float(value))


def main():
    SUPPORT.mkdir(parents=True, exist_ok=True)
    if Path(sys.executable).name.lower() == "pythonw.exe":  # No console to print to.
        sys.stdout = sys.stderr = (SUPPORT / "app.log").open("w", encoding="utf-8", buffering=1)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Featuring.Windows")
    Studio(pending=sys.argv[1:]).open()
    webview.start(icon=str(RESOURCES / "Featuring.ico"))


if __name__ == "__main__":
    main()
