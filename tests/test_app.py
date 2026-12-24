"""Regression checks. These use temporary files and never load a trained voice."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import converter
from engine_setup import REQUIRED_ASSETS, ready


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.wav = self.folder / "dry.wav"
        self.model = self.folder / "voice.pth"
        self.wav.write_bytes(b"original")
        self.model.touch()

    def test_input_cannot_be_replaced(self):
        with self.assertRaisesRegex(ValueError, "protect the original"):
            converter.convert(self.folder, self.wav, self.model, None, 0, self.wav)
        self.assertEqual(self.wav.read_bytes(), b"original")

    def test_settings_are_validated_before_inference(self):
        for options in [dict(pitch=25), dict(blend=1.5), dict(mode="bad"), dict(quality="bad")]:
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, "settings"):
                converter.convert(self.folder, self.wav, self.model, None,
                                  destination=self.folder / "out.wav", **{"pitch": 0, **options})

    def test_setup_needs_assets_and_completion_marker(self):
        (self.folder / "core.py").touch()
        (self.folder / "packages").mkdir()
        for name in REQUIRED_ASSETS:
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        self.assertFalse(ready(self.folder))
        (self.folder / ".setup-complete").touch()
        self.assertTrue(ready(self.folder))
        path.unlink()
        self.assertFalse(ready(self.folder))

    @unittest.skipUnless((ROOT / "build/Featuring.app").exists(), "build the Mac app first")
    def test_fresh_install(self):
        app = ROOT / "build/Featuring.app"
        contents = app / "Contents"
        res = contents / "Resources"
        info = plistlib.loads((contents / "Info.plist").read_bytes())
        self.assertEqual(info["CFBundleDisplayName"], "Featuring")
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
        env = dict(HOME=str(self.folder), PYTHONHOME=str(res / "runtime"),
                   PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", PATH="/usr/bin:/bin")
        python = res / "runtime/bin/python3.12"
        result = subprocess.check_output([python, res / "converter.py", "ready"], env=env)
        self.assertIn(b'"ready": false', result)
        subprocess.run([python, "-c", "import ssl, lzma, sqlite3, engine_setup as s; "
                        "assert s.PIP_WHEEL.is_file()"], cwd=res, env=env, check=True)
        for name in ("ffmpeg", "ffprobe"):
            subprocess.run([res / "bin" / name, "-version"], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
