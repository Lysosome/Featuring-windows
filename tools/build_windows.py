"""Build the standalone Windows application from a clean checkout."""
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

from build import APPLIO, BUILD, CACHE, ROOT, SRC

sys.path.insert(0, str(SRC))
from engine_setup import move_folder

PYTHON_URL = "https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg"
PYTHON_SHA = "0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8"
FFMPEG_URL = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/"
              "ffmpeg-n9.1-7-gb19b76de55-win64-lgpl-9.1.zip")
FFMPEG_SHA = "b6542fbb6d391bab3c52f77210e2403b3804b90241c3099f8497d8f4ca772536"
SCRIPTS = ("app.py", "engine-lock.txt", "converter.py", "render.py", "engine_setup.py",
           "windows_job.py")
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
# The page is written for WebKit on a Mac. pywebview's bridge needs unsafe-eval.
PAGE = {"script-src 'unsafe-inline'": "script-src 'unsafe-inline' 'unsafe-eval'",
        "-apple-system,BlinkMacSystemFont,sans-serif": "Segoe UI,sans-serif",
        "-apple-system": "Segoe UI", '"Helvetica Neue"': "Segoe UI", "Helvetica": "Segoe UI",
        "Menlo": "Consolas", "Finder": "Explorer"}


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


def host_packages(runtime, destination):
    """Install what the window itself needs. The engine has its own, larger set."""
    lock = SRC / "host-lock.txt"
    key = hashlib.sha256(lock.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]
    cached = CACHE / f"host-{key}"
    if not cached.exists():
        with tempfile.TemporaryDirectory(dir=CACHE) as temp:
            target = Path(temp) / "host"
            wheel = next((runtime / "Lib/ensurepip/_bundled").glob("pip-*.whl"))
            # proxy_tools is a small pure Python package with no wheel.
            subprocess.run([runtime / "python.exe", "-m", "pip", "--isolated", "install", "-q",
                            "--disable-pip-version-check", "--no-compile", "--no-deps",
                            "--only-binary=:all:", "--no-binary=proxy_tools",
                            "--target", target, "-r", lock],
                           env=os.environ | {"PYTHONPATH": str(wheel),
                                             "PYTHONDONTWRITEBYTECODE": "1"}, check=True)
            move_folder(target, cached)
    shutil.copytree(cached, destination, ignore=shutil.ignore_patterns("bin", "__pycache__"))


def page():
    text = "".join((SRC / name).read_text(encoding="utf-8")
                   for name in ("studio.html", "console.js", "windows.js"))
    for old, new in PAGE.items():
        if old not in text:
            raise SystemExit(f"The console page changed. Update PAGE for {old!r}.")
        text = text.replace(old, new)
    return text + "\n</script></body></html>\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if sys.platform != "win32" or platform.machine() != "AMD64":
        parser.error("Run on 64-bit Windows.")
    CACHE.mkdir(exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    output = BUILD / "Featuring-Windows"
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        staged = Path(temp) / "app"
        resources = staged / "resources"
        resources.mkdir(parents=True)
        python_runtime(resources / "runtime")
        ffmpeg(resources / "bin")
        applio(resources / "Applio.tar.gz")
        host_packages(resources / "runtime", resources / "host")
        for name in SCRIPTS:
            shutil.copyfile(SRC / name, resources / name)
        icon = ROOT / "assets/Featuring.ico"
        shutil.copyfile(icon, resources / icon.name)
        guide = ROOT / "docs/Read Me - Start Here.txt"
        shutil.copyfile(guide, staged / guide.name)
        (resources / "studio.html").write_text(page(), encoding="utf-8")
        subprocess.run([CSC, "-nologo", "-target:winexe", "-platform:x64", "-optimize",
                        f"-win32icon:{icon}", f"-out:{staged / 'Featuring.exe'}",
                        "-r:System.Windows.Forms.dll", "-r:System.Core.dll",
                        SRC / "launcher.cs"], check=True)
        if output.exists():
            move_folder(output, Path(temp) / "old")
        move_folder(staged, output)
    print("Built", output)


if __name__ == "__main__":
    main()
