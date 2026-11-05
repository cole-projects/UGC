"""
Generate placeholder SFX tones for missing files.
Replace with real CC0 sounds from https://pixabay.com/sound-effects/
"""
import struct, wave, math, subprocess
from pathlib import Path

SFX_DIR = Path(__file__).parent / "assets" / "sfx"

def make_tone(freq: float, duration: float, volume: float = 0.3) -> bytes:
    sample_rate = 44100
    n = int(sample_rate * duration)
    data = []
    for i in range(n):
        t = i / sample_rate
        fade = min(1.0, min(t * 20, (duration - t) * 20))
        sample = volume * fade * math.sin(2 * math.pi * freq * t)
        data.append(int(sample * 32767))
    return struct.pack(f"<{n}h", *data)

def make_sweep(f0: float, f1: float, duration: float, volume: float = 0.4) -> bytes:
    sample_rate = 44100
    n = int(sample_rate * duration)
    data = []
    for i in range(n):
        t = i / sample_rate
        freq = f0 + (f1 - f0) * (t / duration)
        fade = min(1.0, min(t * 15, (duration - t) * 15))
        sample = volume * fade * math.sin(2 * math.pi * freq * t)
        data.append(int(sample * 32767))
    return struct.pack(f"<{n}h", *data)

def write_wav_then_mp3(name: str, pcm: bytes, sample_rate: int = 44100):
    dest = SFX_DIR / name
    if dest.exists():
        print(f"  Already exists: {name}")
        return
    wav_path = SFX_DIR / name.replace(".mp3", ".wav")
    with wave.open(str(wav_path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", str(wav_path), str(dest)],
        capture_output=True
    )
    wav_path.unlink(missing_ok=True)
    if result.returncode == 0:
        print(f"  Generated placeholder: {name}")
    else:
        print(f"  Failed to convert {name}")

PLACEHOLDERS = {
    "pop.mp3": make_tone(800, 0.08, 0.5),
    "record_scratch.mp3": make_sweep(400, 150, 0.3, 0.4),
    "dramatic_dun.mp3": make_tone(120, 0.6, 0.5),
    "crowd_gasp.mp3": make_sweep(300, 500, 0.4, 0.3),
    "sad_violin.mp3": make_tone(440, 1.2, 0.3),
    "laugh_track.mp3": make_sweep(500, 300, 0.5, 0.3),
}

if __name__ == "__main__":
    print("Generating placeholder SFX tones...\n")
    for name, pcm in PLACEHOLDERS.items():
        write_wav_then_mp3(name, pcm)
    print("\nDone. Replace these with real CC0 sounds from:")
    print("  https://pixabay.com/sound-effects/")
    print("  Search: vine boom, whoosh, record scratch, dramatic sting, crowd gasp, sad violin, laugh track")
