"""Local bridge between the Mac application, installer and Applio."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

from engine_setup import PYTHON, RESOURCES, REQUIRED_ASSETS, engine_env, ready, setup

BASE = Path.home() / "Library/Application Support/Vocal Converter"
LEGACY = BASE / "Applio"
RELEASE = BASE / "Applio Release"


def legacy_ready(engine):
    return (engine / ".venv/bin/python").is_file() and all(
        (engine / x).is_file() and (engine / x).stat().st_size
        for x in ("core.py", *REQUIRED_ASSETS))


ENGINE = LEGACY if legacy_ready(LEGACY) else RELEASE


def convert(engine, source, model, index, pitch, destination, quality="Extra High",
            mode="Peak", blend=.30, progress=lambda text: None):
    engine, destination = Path(engine).resolve(), Path(destination).absolute()
    source, model = Path(source).resolve(), Path(model).resolve()
    index = Path(index).resolve() if index else None
    for path, ext in ((source, ".wav"), (model, ".pth"), (index, ".index")):
        if path and (not path.is_file() or path.suffix.lower() != ext):
            raise ValueError(f"Choose an available {ext} file.")
        if path and (destination.resolve() == path or
                     (destination.exists() and destination.samefile(path))):
            raise ValueError("Choose a new WAV file to protect the original.")
    if destination.suffix.lower() != ".wav" or destination.is_symlink():
        raise ValueError("Choose a new .wav filename.")
    if not -24 <= pitch <= 24 or not 0 <= blend <= 1 or quality not in (
            "Extra High", "Standard") or mode not in ("Peak", "RMS", "LUFS", "Off"):
        raise ValueError("Invalid conversion settings.")
    env = engine_env(engine / "packages")
    env.setdefault("NUMBA_CACHE_DIR", str(engine.parent / ".numba-cache"))
    env.update(PYTORCH_ENABLE_MPS_FALLBACK="1", HF_HUB_OFFLINE="1",
               TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    python = PYTHON
    if legacy_ready(engine):
        python = engine / ".venv/bin/python"
        env.pop("PYTHONHOME", None)
        env.pop("PYTHONPATH", None)
    elif not ready(engine):
        raise RuntimeError("Set up the conversion engine first.")
    with tempfile.TemporaryDirectory(prefix=".vocal-converter-", dir=destination.parent) as folder:
        output = Path(folder) / "converted.wav"
        command = [str(python), str(RESOURCES / "render.py"), str(source), str(model),
                   str(index or ""), str(pitch), str(output), quality, mode, str(blend)]
        details, report = [], None
        with subprocess.Popen(command, cwd=engine, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace") as proc:
            try:
                for line in proc.stdout:
                    if "An error occurred reading the FAISS index" in line:
                        raise RuntimeError("Cannot load this index. Choose a matching index or clear it.")
                    if line.startswith("VC "):
                        message = json.loads(line[3:])
                        if "result" in message:
                            report = message["result"]
                        else:
                            progress(message["status"])
                    elif line.strip():
                        details = (details + [line.strip()])[-8:]
                code = proc.wait()
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        if code or not report or not output.is_file() or output.stat().st_size <= 44:
            raise RuntimeError("\n".join(details)[-900:] or "Failed to render this voice.")
        os.replace(output, destination)
        return report


def send(**values):
    print("VC " + json.dumps(values), flush=True)


if __name__ == "__main__":
    def cancel(*_):
        raise SystemExit(130)
    def progress(text):
        send(status=text)
    try:
        action, *args = sys.argv[1:]
        if action == "setup":
            setup(RELEASE, progress)
        if action in ("ready", "setup"):
            send(ready=bool(legacy_ready(ENGINE) or ready(ENGINE)))
        elif action == "convert":
            signal.signal(signal.SIGTERM, cancel)
            source, model, index, pitch, target, quality, mode, blend = args
            send(result=convert(ENGINE, source, model, index, int(pitch), target, quality,
                                mode, float(blend), progress))
    except Exception as error:
        send(error=str(error))
        sys.exit(1)

