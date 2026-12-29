import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import time

RESOURCES = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
PYTHON = RESOURCES / ("runtime/python.exe" if WINDOWS else "runtime/bin/python3.12")
STDLIB = RESOURCES / ("runtime/Lib" if WINDOWS else "runtime/lib/python3.12")
PIP_WHEEL = max((STDLIB / "ensurepip/_bundled").glob("pip-*.whl"), default=None)
REQUIRED_ASSETS = (
    "rvc/models/predictors/rmvpe.pt",
    "rvc/models/embedders/contentvec/config.json",
    "rvc/models/embedders/contentvec/pytorch_model.bin",
)


def assets_ready(engine):
    return (engine / "core.py").is_file() and (engine / "packages").is_dir() and all(
        (engine / asset).is_file() and (engine / asset).stat().st_size > 0
        for asset in REQUIRED_ASSETS
    )


def ready(engine):
    return (engine / ".setup-complete").is_file() and assets_ready(engine)


def engine_env(python_path):
    env = os.environ.copy()
    env.update(
        PYTHONHOME=str(RESOURCES / "runtime"),
        PYTHONPATH=str(python_path),
        PYTHONNOUSERSITE="1",
        PYTHONUNBUFFERED="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    if WINDOWS:
        env["PYTHONUTF8"] = "1"
    else:
        # Avoid concurrent OpenMP workers in the Torch/FAISS inference process.
        env["OMP_NUM_THREADS"] = "1"
    return env


def lock_exclusive(handle):
    """Raise OSError if another process holds the lock."""
    if WINDOWS:
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def move_folder(source, target):
    # Windows antivirus can briefly hold files that were just written.
    for wait in (1, 2, 4, 8, 15) if WINDOWS else ():
        try:
            return source.rename(target)
        except PermissionError:
            time.sleep(wait)
    source.rename(target)


def windows_roots(packages, bundle):
    """Trust Windows' own roots too. Antivirus web shields re-sign HTTPS with a local one."""
    roots = ssl.create_default_context().get_ca_certs(binary_form=True)
    bundle.write_text((packages / "certifi/cacert.pem").read_text(encoding="utf-8") + "\n" +
                      "".join(map(ssl.DER_cert_to_PEM_cert, roots)), encoding="utf-8")
    return str(bundle)


def setup(engine, progress):
    engine.parent.mkdir(parents=True, exist_ok=True)
    with (engine.parent / ".release-engine-install.lock").open("a") as lock:
        try:
            lock_exclusive(lock)
        except (BlockingIOError, PermissionError) as exc:
            raise RuntimeError("Engine setup is already running in another window.") from exc
        if not (engine / "core.py").is_file():
            progress("Preparing Applio…")
            with tempfile.TemporaryDirectory(dir=engine.parent, prefix=".engine-") as temp:
                source = Path(temp) / "Applio"
                shutil.unpack_archive(RESOURCES / "Applio.tar.gz", source, filter="data")
                move_folder(source, engine)
        log = engine / "setup.log"

        def run(args, python_path, phase, **extra):
            progress(phase)
            with log.open("a", encoding="utf-8") as handle:
                result = subprocess.run([str(PYTHON), *args], cwd=engine,
                                        env=engine_env(python_path) | extra,
                                        stdout=handle, stderr=subprocess.STDOUT)
            if result.returncode:
                tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
                raise RuntimeError("\n".join(tail) + f"\n\nSetup log: {log}")

        packages = engine / "packages"
        if not packages.is_dir():
            if PIP_WHEEL is None:
                raise RuntimeError("Missing bundled pip wheel. Rebuild the Python runtime.")
            with tempfile.TemporaryDirectory(dir=engine, prefix=".packages-") as temp:
                target = Path(temp) / "install"
                run(["-m", "pip", "--isolated", "install", "--only-binary=:all:",
                     "--disable-pip-version-check", "--target", str(target),
                     "-r", str(RESOURCES / "engine-lock.txt")],
                    PIP_WHEEL, "Downloading and installing Python packages…")
                move_folder(target, packages)
        trust = {}
        if WINDOWS:
            trust["REQUESTS_CA_BUNDLE"] = windows_roots(packages, engine / "setup-roots.pem")
        run(["core.py", "prerequisites", "--no-pretraineds-hifigan", "--no-exe"],
            packages, "Downloading inference assets…", **trust)
        run(["core.py", "infer", "--help"], packages, "Verifying Applio…")
        if not assets_ready(engine):
            raise RuntimeError(f"Required inference assets are missing. Setup log: {log}")
        (engine / ".setup-complete").touch()
