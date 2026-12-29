"""Assemble the Windows engine: Python 3.12, FFmpeg, Applio and the conversion scripts."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

from build import APPLIO, BUILD, CACHE, SRC

sys.path.insert(0, str(SRC))
from engine_setup import move_folder

PYTHON_URL = "https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg"
PYTHON_SHA = "0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8"
FFMPEG_URL = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/"
              "ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-9.1.zip")
FFMPEG_SHA = "b6542fbb6d391bab3c52f77210e2403b3804b90241c3099f8497d8f4ca772536"
SCRIPTS = ("engine-lock.txt", "converter.py", "render.py", "engine_setup.py", "windows_job.py")


def download(url, sha):
    path = CACHE / url.rsplit("/", 1)[1]
    if not path.exists():
        part = path.with_name(path.name + ".part")
        with urllib.request.urlopen(url) as response, part.open("wb") as handle:
            shutil.copyfileobj(response, handle)
        part.replace(path)
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != sha:
            raise SystemExit(f"Checksum mismatch. Remove {path} and retry.")
    return path


def python_runtime(runtime):
    with zipfile.ZipFile(download(PYTHON_URL, PYTHON_SHA)) as archive:
        for item in archive.infolist():
            top, _, name = item.filename.partition("/")
            if top != "tools" or not name or item.is_dir() or name.startswith((
                    "Lib/site-packages/", "Lib/test/", "libs/", "include/")):
                continue
            target = runtime / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open("wb") as handle:
                shutil.copyfileobj(source, handle)


def ffmpeg(folder):
    folder.mkdir()
    with zipfile.ZipFile(download(FFMPEG_URL, FFMPEG_SHA)) as archive:
        for item in archive.infolist():
            name = item.filename.rsplit("/", 1)[-1]
            if name in ("ffmpeg.exe", "ffprobe.exe", "LICENSE.txt"):
                target = folder / ("FFmpeg-LICENSE.txt" if name == "LICENSE.txt" else name)
                with archive.open(item) as source, target.open("wb") as handle:
                    shutil.copyfileobj(source, handle)


def applio(destination):
    checkout = Path(os.environ.get("APPLIO_REPO", CACHE / "Applio")).resolve()
    if not checkout.exists():
        subprocess.run(["git", "init", "-q", checkout], check=True)
    if subprocess.run(["git", "-C", checkout, "cat-file", "-e", APPLIO + "^{commit}"],
                      stderr=subprocess.DEVNULL).returncode:
        subprocess.run(["git", "-C", checkout, "fetch", "--depth=1",
                        "https://github.com/IAHispano/Applio.git", APPLIO], check=True)
    # autocrlf would rewrite line endings inside the archive.
    subprocess.run(["git", "-C", checkout, "-c", "core.autocrlf=false", "archive",
                    "--format=tar.gz", "-o", destination, APPLIO], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if sys.platform != "win32" or platform.machine() != "AMD64":
        parser.error("Run on 64-bit Windows.")
    CACHE.mkdir(exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    output = BUILD / "Featuring-Windows"
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        staged = Path(temp) / "engine"
        staged.mkdir()
        python_runtime(staged / "runtime")
        ffmpeg(staged / "bin")
        applio(staged / "Applio.tar.gz")
        for name in SCRIPTS:
            shutil.copyfile(SRC / name, staged / name)
        if output.exists():
            move_folder(output, Path(temp) / "old")
        move_folder(staged, output)
    print("Built", output)


if __name__ == "__main__":
    main()
