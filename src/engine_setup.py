import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

RESOURCES = Path(__file__).resolve().parent
PYTHON = RESOURCES / "runtime/bin/python3.12"
PIP_WHEEL = max((RESOURCES / "runtime/lib/python3.12/ensurepip/_bundled").glob("pip-*.whl"), default=None)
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
        # Avoid concurrent OpenMP workers in the Torch/FAISS inference process.
        OMP_NUM_THREADS="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    return env


def setup(engine, progress):
    engine.parent.mkdir(parents=True, exist_ok=True)
    with (engine.parent / ".release-engine-install.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Engine setup is already running in another window.") from exc
        if not (engine / "core.py").is_file():
            progress("Preparing Applio…")
            with tempfile.TemporaryDirectory(dir=engine.parent, prefix=".engine-") as temp:
                source = Path(temp) / "Applio"
                shutil.unpack_archive(RESOURCES / "Applio.tar.gz", source, filter="data")
                source.rename(engine)
        log = engine / "setup.log"

        def run(args, python_path, phase):
            progress(phase)
            with log.open("a", encoding="utf-8") as handle:
                result = subprocess.run([str(PYTHON), *args], cwd=engine,
                                        env=engine_env(python_path),
                                        stdout=handle, stderr=subprocess.STDOUT)
            if result.returncode:
                tail = log.read_text(errors="replace").splitlines()[-8:]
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
                target.rename(packages)
        run(["core.py", "prerequisites", "--no-pretraineds-hifigan", "--no-exe"],
            packages, "Downloading inference assets…")
        run(["core.py", "infer", "--help"], packages, "Verifying Applio…")
        if not assets_ready(engine):
            raise RuntimeError(f"Required inference assets are missing. Setup log: {log}")
        (engine / ".setup-complete").touch()
