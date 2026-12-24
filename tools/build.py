"""Build a standalone Apple Silicon application from a clean checkout."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
CACHE = ROOT / ".cache"
BUILD = ROOT / "build"
FRAMEWORK = Path("/Library/Frameworks/Python.framework/Versions/3.12")
APPLIO = "b04a24baec709cbfac1e4bb9e960dde730906b62"
FFMPEG_SHA = "1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433"
VERSION = "1.2"


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def sign(binary):
    run("codesign", "--force", "--sign", "-", binary, stderr=subprocess.PIPE)


def multimedia():
    archive = CACHE / "ffmpeg-9.1.tar.xz"
    if not archive.exists():
        part = archive.with_suffix(".part")
        run("curl", "-fL", "--retry", "3", "https://ffmpeg.org/releases/" + archive.name, "-o", part)
        part.replace(archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != FFMPEG_SHA:
        raise SystemExit("FFmpeg archive checksum mismatch. Remove .cache/ffmpeg-9.1.tar.xz and retry.")
    folder = CACHE / "ffmpeg-9.1"
    if not (folder / "configure").exists():
        run("tar", "-xf", archive, "-C", CACHE)
    if not (folder / "ffbuild/config.mak").exists():
        run("./configure", "--disable-doc", "--disable-ffplay", "--disable-autodetect",
            "--disable-debug", "--disable-x86asm", cwd=folder)
    run("make", "-j" + str(min(os.cpu_count() or 2, 8)), "ffmpeg", "ffprobe", cwd=folder)
    return folder, archive


def engine(destination):
    checkout = Path(os.environ.get("APPLIO_REPO", CACHE / "Applio")).resolve()
    if not checkout.exists():
        run("git", "init", "-q", checkout)
    if subprocess.run(["git", "-C", checkout, "cat-file", "-e", APPLIO + "^{commit}"],
                      stderr=subprocess.DEVNULL).returncode:
        run("git", "-C", checkout, "fetch", "--depth=1", "https://github.com/IAHispano/Applio.git", APPLIO)
    run("git", "-C", checkout, "archive", "--format=tar.gz", "-o", destination, APPLIO)


def python_runtime(runtime):
    (runtime / "bin").mkdir(parents=True)
    (runtime / "lib").mkdir()
    shutil.copyfile(FRAMEWORK / "Python", runtime / "Python")
    for library in (FRAMEWORK / "lib").glob("*.dylib"):
        if not library.is_symlink():
            shutil.copyfile(library, runtime / "lib" / library.name)
    shutil.copytree(FRAMEWORK / "lib/python3.12", runtime / "lib/python3.12",
                    ignore=shutil.ignore_patterns("__pycache__", "test", "site-packages",
                                                  "config-*", "sitecustomize.py", "usercustomize.py"))
    cli = runtime / "bin/python3.12"
    run("clang", "-I" + str(FRAMEWORK / "include/python3.12"), FRAMEWORK / "Python",
        ROOT / "tools/python-cli.c", "-o", cli)
    for binary in [runtime / "Python", cli, *runtime.rglob("*.so"), *runtime.rglob("*.dylib")]:
        binary.chmod(0o755)
        links = run("otool", "-L", binary, capture_output=True, text=True).stdout
        for linked in sorted(set(re.findall(r"^\s+(" + re.escape(str(FRAMEWORK)) + r"/[^ ]+) ", links, re.M))):
            target = runtime / Path(linked).relative_to(FRAMEWORK)
            if not target.exists():
                raise RuntimeError(f"Missing runtime library {target}")
            local = "@loader_path/" + os.path.relpath(target, binary.parent)
            args = ["-id", local] if target == binary else ["-change", linked, local]
            run("install_name_tool", *args, binary, stderr=subprocess.PIPE)
        sign(binary)


def assemble(app, ffmpeg):
    contents = app / "Contents"
    resources = contents / "Resources"
    (contents / "MacOS").mkdir(parents=True)
    (resources / "bin").mkdir(parents=True)
    run("swiftc", "-swift-version", "5", "-target", "arm64-apple-macos14", "-O",
        SRC / "main.swift", "-o", contents / "MacOS/Featuring")
    info = dict(CFBundleName="Featuring", CFBundleDisplayName="Featuring",
                CFBundleExecutable="Featuring", CFBundleIconFile="Featuring",
                CFBundleIdentifier="local.vocalconverter.releasecandidate", CFBundlePackageType="APPL",
                CFBundleShortVersionString=VERSION, CFBundleVersion="4", LSMinimumSystemVersion="14.0",
                NSHighResolutionCapable=True, NSPrincipalClass="NSApplication",
                CFBundleDocumentTypes=[dict(CFBundleTypeExtensions=["wav", "pth", "index"],
                    CFBundleTypeRole="Viewer", CFBundleTypeName="Featuring files", LSHandlerRank="Alternate")])
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    shutil.copyfile(ROOT / "assets/Featuring.icns", resources / "Featuring.icns")
    for name in ("engine-lock.txt", "converter.py", "render.py", "engine_setup.py"):
        shutil.copyfile(SRC / name, resources / name)
    html = (SRC / "studio.html").read_text() + (SRC / "console.js").read_text()
    (resources / "studio.html").write_text(html + "\n</script></body></html>\n")
    for name in ("ffmpeg", "ffprobe"):
        path = resources / "bin" / name
        shutil.copyfile(ffmpeg / name, path)
        path.chmod(0o755)
        sign(path)
    engine(resources / "Applio.tar.gz")
    python_runtime(resources / "runtime")
    sign(app)
    run("codesign", "--verify", "--deep", "--strict", app)


def disk_image(app, archive):
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        stage = Path(temp)
        run("ditto", "--noextattr", "--norsrc", app, stage / app.name)
        (stage / "Applications").symlink_to("/Applications")
        shutil.copyfile(ROOT / "docs/Read Me - Start Here.txt", stage / "Read Me - Start Here.txt")
        notices = stage / "Third-Party"
        notices.mkdir()
        for item in (ROOT / "third-party").iterdir():
            if item.is_file() and not item.name.startswith("."):
                shutil.copyfile(item, notices / item.name)
        shutil.copyfile(archive, notices / archive.name)
        shutil.copyfile(app / "Contents/Resources/runtime/lib/python3.12/LICENSE.txt", notices / "Python-LICENSE.txt")
        image = BUILD / f"Featuring-{VERSION}-Mac.dmg"
        run("hdiutil", "create", "-ov", "-volname", f"Featuring {VERSION}", "-srcfolder", stage,
            "-format", "UDZO", "-fs", "HFS+", image)
        run("hdiutil", "verify", image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dmg", action="store_true", help="also build a drag-to-install disk image")
    args = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("Run natively on an Apple Silicon Mac.")
    if not (FRAMEWORK / "include/python3.12/Python.h").exists():
        parser.error("Install the Python 3.12 macOS framework from python.org.")
    CACHE.mkdir(exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    folder, archive = multimedia()
    app = BUILD / "Featuring.app"
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        staged = Path(temp) / app.name
        assemble(staged, folder)
        if app.exists():
            app.rename(Path(temp) / "old")
        staged.rename(app)
    if args.dmg:
        disk_image(app, archive)
    print("Built", app)


if __name__ == "__main__":
    main()
