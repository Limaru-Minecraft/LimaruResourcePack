"""Build bus announcements as ding -> bus clip -> mind-the-step announcement.

Requires soundfile, numpy, and scipy. Run from any directory with:
    python combine_bus_sounds.py

Original numbered clips are copied to ./originals on the first run, so later
runs always use the untouched source audio and never append onto prior output.
"""

from pathlib import Path
import shutil
import tempfile

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly


BASE = Path(__file__).resolve().parent
BACKUP = BASE / "originals"
PREFIXES = (BASE / "ding.ogg", BASE / "ktb" / "mts.ogg")


def convert_channels(audio: np.ndarray, channels: int) -> np.ndarray:
    if audio.ndim == 1:
        audio = audio[:, None]
    if audio.shape[1] == channels:
        return audio
    if channels == 1:
        return audio.mean(axis=1, keepdims=True)
    if audio.shape[1] == 1:
        return np.repeat(audio, channels, axis=1)
    raise ValueError(f"Cannot convert {audio.shape[1]} channels to {channels}")


def match_format(audio: np.ndarray, source_rate: int, target_rate: int,
                 target_channels: int) -> np.ndarray:
    if source_rate != target_rate:
        from math import gcd
        divisor = gcd(source_rate, target_rate)
        audio = resample_poly(audio, target_rate // divisor,
                              source_rate // divisor, axis=0)
    return convert_channels(audio, target_channels)


def trim_silence(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Trim quiet outer padding while retaining a short safety margin."""
    window = max(1, int(sample_rate * 0.01))
    levels = np.array([
        np.sqrt(np.mean(audio[start:start + window] ** 2))
        for start in range(0, len(audio), window)
    ])
    active = np.flatnonzero(levels > 10 ** (-50 / 20))
    if not len(active):
        return audio[:0]
    margin = int(sample_rate * 0.03)
    start = max(0, int(active[0]) * window - margin)
    end = min(len(audio), (int(active[-1]) + 1) * window + margin)
    return audio[start:end]


def main() -> None:
    clips = sorted(BASE.glob("*.ogg"), key=lambda p: (not p.stem.isdigit(),
                                                       int(p.stem) if p.stem.isdigit() else p.stem))
    clips = [p for p in clips if p.stem.isdigit()]
    if not clips:
        raise SystemExit(f"No numbered .ogg clips found in {BASE}")
    for prefix in PREFIXES:
        if not prefix.is_file():
            raise SystemExit(f"Missing required audio: {prefix}")

    BACKUP.mkdir(exist_ok=True)
    for clip in clips:
        saved = BACKUP / clip.name
        if not saved.exists():
            shutil.copy2(clip, saved)
    originals = [BACKUP / clip.name for clip in clips]
    if any(not p.is_file() for p in originals):
        raise SystemExit("Original backup set is incomplete; refusing to overwrite outputs.")

    with tempfile.TemporaryDirectory(prefix="bus-audio-") as tmp:
        stage = Path(tmp)
        for original in originals:
            body, rate = sf.read(original, dtype="float32", always_2d=True)
            body = trim_silence(body, rate)
            parts = []
            for prefix in (PREFIXES[0],):
                audio, prefix_rate = sf.read(prefix, dtype="float32", always_2d=True)
                parts.append(match_format(audio, prefix_rate, rate, body.shape[1]))
            combined = np.concatenate((*parts, body), axis=0)
            final_audio, final_rate = sf.read(PREFIXES[1], dtype="float32", always_2d=True)
            final_audio = match_format(final_audio, final_rate, rate, body.shape[1])
            final_audio = trim_silence(final_audio, rate)
            combined = np.concatenate((combined, final_audio), axis=0)
            output = stage / original.name
            sf.write(output, combined, rate, format="OGG", subtype="VORBIS")
            info = sf.info(output)
            if info.format != "OGG" or info.subtype != "VORBIS":
                raise RuntimeError(f"Unexpected encoding for {output.name}: {info}")

        for output in stage.glob("*.ogg"):
            shutil.copy2(output, BASE / output.name)

    print(f"Created {len(clips)} clips in {BASE}")
    print("Order: ding.ogg -> numbered clip -> ktb/mts.ogg")
    print(f"Untouched numbered source clips: {BACKUP}")


if __name__ == "__main__":
    main()
