"""Float inference and level matching. Runs only in the local Applio environment."""
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np
from scipy import ndimage, signal
import soundfile as sf
import soxr

FFMPEG = Path(__file__).resolve().parent / "bin" / (
    "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")


def progress(text):
    print("VC " + json.dumps({"status": text}), flush=True)


def peak(x):
    return float(np.max(np.abs(x), initial=0))


def db(value):
    return 20 * math.log10(max(1e-15, value))


def rms(x):
    return math.sqrt(np.mean(np.square(x), dtype=np.float64))


def loudness(path):
    result = subprocess.run([str(FFMPEG), "-nostdin", "-hide_banner", "-nostats",
                             "-i", str(path), "-af", "ebur128=framelog=verbose",
                             "-f", "null", "-"], stderr=subprocess.PIPE,
                            encoding="utf-8", errors="replace", check=True)
    values = re.findall(r"I:\s*(-?\d+(?:\.\d+)?) LUFS", result.stderr)
    if not values:
        raise ValueError("Cannot measure loudness. Try Peak or RMS.")
    return float(values[-1])


def match_and_write(source, dry, wet, sr, path, mode):
    """Use constant gain after processing. Never flatten transients to hit a target."""
    height = peak(wet)
    if height < 1e-10 or not np.isfinite(wet).all():
        raise ValueError("The model produced silent or invalid audio. Check the voice and index.")
    target, before = db(peak(dry)), db(height)
    unit = "dBFS peak"
    notes = []
    if mode == "LUFS":
        measure = path.with_name("measure.wav")
        sf.write(measure, wet, sr, subtype="FLOAT")
        target, before = loudness(source), loudness(measure)
        unit = "LUFS"
        if len(wet) < .4 * sr or min(target, before) <= -69.9:
            notes.append("Too short or quiet for LUFS. Used RMS.")
            mode = "RMS"
    if mode == "RMS":
        target, before, unit = db(rms(dry)), db(rms(wet)), "dBFS RMS"
    gain = 0 if mode == "Off" else target - before
    ceiling = db(1 - 2**-23) - db(height)
    if gain > ceiling + .001:
        notes.append("Gain reduced to prevent sample clipping.")
    wet = wet * np.float32(10 ** (min(gain, ceiling) / 20))
    # Maintain precision for quiet recordings or 32-bit sources.
    fmt = "FLOAT" if peak(wet) < .001 or sf.info(source).subtype in (
        "DOUBLE", "FLOAT", "PCM_32") else "PCM_24"
    sf.write(path, wet, sr, subtype=fmt)
    check, rate = sf.read(path, dtype="float32")
    if rate != sr or len(check) != len(dry) or not 0 < peak(check) <= 1:
        raise ValueError("WAV verification failed. No file was replaced.")
    measured = (loudness(path) if mode == "LUFS" else
                db(rms(check)) if mode == "RMS" else db(peak(check)))
    if mode == "Peak" and target <= 0 and abs(target - measured) > .01:
        raise ValueError("The export did not match the input peak.")
    return dict(input=target, output=measured, unit=unit, note=" ".join(notes),
                sampleRate=sr, frames=len(check), subtype=fmt, peak=db(peak(check)))


def resample(x, sr, target, extra=True):
    if sr == target:
        return x
    return soxr.resample(x, sr, target, quality="VHQ" if extra else "HQ")


def power(x, block):
    return np.add.reduceat(np.square(x), np.arange(0, len(x), block),
                           dtype=np.float64) / block


def curve(values, block, size):
    # Interpolate gain between block centres, including the first and last half-block.
    return ndimage.zoom(values, block, order=1, grid_mode=True,
                        mode="nearest", output=np.float32)[:size]


def clean(dry, wet, sr):
    """Relax noise between phrases and tame only excess treble relative to the take."""
    block = round(sr * .01)
    a, b = power(dry, block), power(wet, block)
    smooth = ndimage.gaussian_filter1d
    if sr >= 16000 and len(wet) > 64:
        sos = signal.butter(2, 5000, fs=sr, btype="highpass", output="sos")
        def highs(x):
            return signal.sosfiltfilt(sos, x).astype(np.float32)
        def ratio(hi, full):
            return np.sqrt(smooth(power(hi, block), 1) / (smooth(full, 1) + 1e-16))
        bright = highs(wet)
        original = ndimage.maximum_filter1d(ratio(highs(dry), a), 5)
        excess = ratio(bright, b) - np.maximum(.25, original * 1.25)
        cut = smooth(np.clip(excess * .8, 0, .37), 1.4)
        wet -= bright * curve(cut, block, len(wet))

    # Move phrase dynamics gently toward the performance, with a ±3 dB limit.
    def relative(p):
        return 10 * np.log10(1e-12 + p / max(p.max(), 1e-18))
    src = relative(smooth(a, 8))
    dst = relative(smooth(b, 8))
    restore = np.clip((src - dst) * .45, -3, 3) * np.clip((src + 55) / 20, 0, 1)
    # Hold around consonants and breaths, then ramp down only in deep pauses.
    held = ndimage.maximum_filter1d(relative(a), 11)
    gate = smooth(np.clip((held + 53) / 20, -1, 0), 1.6)
    wet *= curve(10 ** ((restore + 54 * gate) / 20), block, len(wet))
    n = min(round(.002 * sr), len(wet) // 2)
    if n:
        fade = np.sin(np.linspace(0, np.pi / 2, n)) ** 2
        wet[:n] *= fade
        wet[-n:] *= fade[::-1]
    return wet


def split_render(x, model_sr, infer, extra):
    """All boundaries use 20 ms model frames. Discard padding, never stretch a take."""
    hop, out = 320, model_sr // 50
    total = math.ceil(len(x) / hop)
    margin, overlap = (20, 1) if extra else (6, 0)
    padded = np.pad(x, (margin * hop, (total + margin) * hop - len(x)))
    cuts = [0]
    if extra:
        power20 = power(x, hop)
        smooth_cost = ndimage.gaussian_filter1d(power20, 2)
        cost = smooth_cost + power20
        while total - cuts[-1] > 1200:
            start = cuts[-1] + 900
            cuts.append(start + int(np.argmin(cost[start:start + 200])))
    cuts.append(total)
    y = np.zeros(total * out, dtype=np.float32)
    rise = np.sin(np.linspace(0, np.pi / 2, 2 * overlap * out)) ** 2
    for i, (left, right) in enumerate(zip(cuts, cuts[1:])):
        progress(f"Converting section {i + 1} of {len(cuts) - 1}…")
        lo = left - (overlap if left else 0)
        hi = right + (overlap if right < total else 0)
        audio = padded[lo * hop:(hi + 2 * margin) * hop]
        result = infer(audio)
        chunk = result[margin * out:(margin + hi - lo) * out].copy()
        if len(chunk) != (hi - lo) * out:
            raise ValueError("Incomplete audio from the model. Try Extra High or another model.")
        if left and overlap:
            chunk[:len(rise)] *= rise
        if right < total and overlap:
            chunk[-len(rise):] *= 1 - rise
        y[lo * out:hi * out] += chunk
    return y


def open_index_in_python(faiss):
    """FAISS cannot open paths with accented characters on Windows, so hand it the data."""
    read = faiss.read_index

    def read_index(path):
        with open(path, "rb") as handle:
            return read(faiss.PyCallbackIOReader(handle.read))
    faiss.read_index = read_index


def synthesize(audio, model, index, pitch, blend, extra):
    sys.path.insert(0, os.getcwd())
    import torch
    from rvc.infer.infer import VoiceConverter, _retry_mps_on_cpu
    voice = VoiceConverter()

    @_retry_mps_on_cpu
    def process(voice):
        torch.manual_seed(23)
        voice.get_vc(str(model), 0)
        if voice.net_g is None:
            raise ValueError("Choose an RVC inference model, not a training checkpoint.")
        voice.load_hubert("contentvec")
        if index and blend:
            import faiss
            if sys.platform == "win32":
                open_index_in_python(faiss)
            idx = faiss.read_index(str(index))
            if idx.d != (256 if voice.version == "v1" else 768) or idx.ntotal < 8:
                raise ValueError("Index does not fit this voice. Clear it or use its matching index.")
            del idx
        def infer(samples):
            return voice.vc.pipeline(
                model=voice.hubert_model, net_g=voice.net_g, sid=0, audio=samples,
                pitch=pitch, f0_method="rmvpe", file_index=str(index or ""),
                index_rate=blend if index else 0, pitch_guidance=voice.use_f0,
                volume_envelope=1., version=voice.version, protect=.18 if extra else .33,
                f0_autotune=False, f0_autotune_strength=1., proposed_pitch=False,
                proposed_pitch_threshold=155.)
        sr = int(voice.tgt_sr)
        return split_render(audio, sr, infer, extra), sr
    return process(voice)


def render(source, model, index, pitch, path, quality, mode, blend):
    extra = quality == "Extra High"
    progress("Reading the dry vocal…")
    dry, sr = sf.read(source, dtype="float32", always_2d=True)
    if sr < 8000 or len(dry) < .05 * sr or not np.isfinite(dry).all() or peak(dry) < 1e-9:
        raise ValueError("Choose a non-silent WAV of at least 50 ms at 8 kHz or higher.")
    mono = dry.mean(axis=1)
    if rms(mono) < .1 * rms(dry):
        mono = dry[:, np.argmax(np.mean(dry ** 2, axis=0))]
    audio = resample(mono, sr, 16000, extra)
    if peak(audio) < 1e-9:
        raise ValueError("No usable vocal signal was found.")
    audio = audio * ((.8 if extra else min(.95, peak(audio))) / peak(audio))
    progress("Loading voice and RMVPE…")
    if model.suffix != ".pth":
        link = path.with_name("voice.pth")
        try:
            link.symlink_to(model)
        except OSError:  # Windows needs Developer Mode or admin rights for symlinks.
            shutil.copyfile(model, link)
        model = link
    wet, model_sr = synthesize(audio, model, index, pitch, blend, extra)
    wet = resample(wet, model_sr, sr, extra)[:len(dry)]
    if len(wet) < len(dry):
        wet = np.pad(wet, (0, len(dry) - len(wet)))
    if extra:
        progress("Checking breaths, sibilance and pauses…")
        wet = clean(mono, wet, sr)
    progress("Matching levels and verifying the WAV…")
    return match_and_write(source, dry, wet, sr, path, mode)


if __name__ == "__main__":
    source, model, index, pitch, output, quality, mode, blend = sys.argv[1:]
    result = render(Path(source), Path(model), index, int(pitch), Path(output),
                    quality, mode, float(blend))
    print("VC " + json.dumps({"result": result}), flush=True)

