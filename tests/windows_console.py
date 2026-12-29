"""Drive the real Windows console. Usage: runtime/python.exe -I tests/windows_console.py OUT WAV PTH INDEX

Uses a temporary voice library, mutes playback and writes screenshots to OUT.
"""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "build/Featuring-Windows/resources"))
import app
import webview

out, wav, pth, index = map(Path, sys.argv[1:5])
SKINS = ["Amber Studio Console", "Green Phosphor", "Blue Analyzer Glass", "Steel Rack", "Silver Faceplate"]
failed = []


def check(name, ok, detail=""):
    print("PASS" if ok else "FAIL", name, ascii(detail), flush=True)
    if not ok:
        failed.append(name)


def js(code):
    return studio.window.evaluate_js(code)


def until(code, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if js(code):
            return True
        time.sleep(.1)
    return False


def shot(name):
    from System import Func, Object
    from System.IO import File
    from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat as Format
    view = studio.window.native.browser.webview
    stream = File.Create(str(out / name))
    tasks = []
    view.Invoke(Func[Object](lambda: tasks.append(view.CoreWebView2.CapturePreviewAsync(Format.Png, stream))))
    for _ in range(100):
        if tasks and tasks[0].IsCompleted:
            break
        time.sleep(.05)
    stream.Close()


def status():
    return js("document.getElementById('status').textContent")


def scenario():
    check("engine ready", until("state.ready && !state.busy", 30), status())
    check("default finish", js("document.getElementById('skin').value") == SKINS[0])
    shot("empty.png")
    studio.do(studio.accept, [wav, pth, index])
    check("files load", until("!!state.wav && !!state.model && !!state.index"), status())
    check("waveform data", js("state.wav.bins.length===8192 && state.wav.seconds>1"))
    js("document.getElementById('save').click()")
    check("voice saved", until(f"state.voice==={json.dumps(pth.stem)} && state.library.length===1"), status())
    js("document.getElementById('clear').click()")
    check("index clears", until("!state.index && !state.voice"))
    js(f"send('load',{json.dumps(pth.stem)})")
    check("voice reloads", until("!!state.index && !!state.voice"), status())
    js("document.getElementById('toggle').click()")
    check("plays", until("state.playing && state.position>.4", 5), js("state.position"))
    js("send('seek',5)")
    check("seeks", until("state.position>5 && state.position<7", 3), js("state.position"))
    js("document.getElementById('toggle').click()")
    check("pauses", until("!state.playing && state.position>5", 3))
    target = out / "converted.wav"
    studio.window.create_file_dialog = lambda *a, **k: (str(target),)
    js("document.getElementById('print').click()")
    check("conversion starts", until("state.busy==='convert' && status_is('Converting section')", 60), status())
    check("close is refused", studio.may_close() is False)
    js("document.getElementById('print').click()")
    check("cancel works", until("!state.busy", 10) and until("status_is('cancelled')", 3), status())
    check("cancel leaves nothing", not target.exists() and not list(out.glob(".vocal-converter-*")))
    js("document.getElementById('print').click()")
    until("state.busy==='convert'", 5)
    check("converts", until("!state.busy && !!state.out", 180), status())
    check("output matches", target.exists() and app.sf.info(target).frames == app.sf.info(wav).frames)
    js("document.getElementById('b').click()")
    check("plays converted", until("state.playing && state.slot==='out' && state.position>.3", 5))
    js("document.getElementById('stop').click()")
    check("export not held open", until("!state.playing", 3) and target.rename(target) is not None)
    studio.do(studio.seek, 7.2)
    for i, skin in enumerate(SKINS):
        js(f"(()=>{{const s=document.getElementById('skin');s.value={json.dumps(skin)};s.onchange()}})()")
        time.sleep(.4)
        check(skin, js(f"document.body.dataset.skin==='{i}' && document.body.scrollHeight<=innerHeight"
                       " && document.querySelectorAll('canvas').length===3"))
        shot(f"skin{i}.png")
    check("finish remembered", studio.settings().get("skin") == SKINS[-1])


def run():
    try:
        studio.window.events.loaded.wait(30)
        time.sleep(.5)
        js("window.status_is=t=>document.getElementById('status').textContent.includes(t)")
        scenario()
    except Exception:
        traceback.print_exc()
        failed.append("exception")
    print("FAILED: " + ", ".join(failed) if failed else "ALL PASSED", flush=True)
    studio.task = None
    studio.window.destroy()


with tempfile.TemporaryDirectory() as temp:
    studio = app.Studio(support=temp)
    fill = app.Player.fill

    def muted(self, data, *args):
        try:
            fill(self, data, *args)
        finally:
            data[:] = 0
    app.Player.fill = muted
    studio.problem = lambda text: (studio.info(text), print("PROBLEM", ascii(text), flush=True))
    studio.open()
    webview.start(run)
sys.exit(bool(failed))
