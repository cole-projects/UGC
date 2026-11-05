"""
Download CC0 royalty-free SFX files from Pixabay.
Run once during setup: python3 download_sfx.py
"""
import requests
import shutil
from pathlib import Path

SFX_DIR = Path(__file__).parent / "assets" / "sfx"
SFX_DIR.mkdir(parents=True, exist_ok=True)

# CC0 licensed sounds from Pixabay (direct CDN URLs)
# All are free for commercial use, no attribution required
SOUNDS = {
    "pop.mp3": "https://cdn.pixabay.com/audio/2022/03/15/audio_7b3b679c55.mp3",
    "whoosh.mp3": "https://cdn.pixabay.com/audio/2022/03/10/audio_c8c8a73467.mp3",
    "vine_boom.mp3": "https://cdn.pixabay.com/audio/2021/08/04/audio_c6ccf3232f.mp3",
    "record_scratch.mp3": "https://cdn.pixabay.com/audio/2022/01/18/audio_d0c6ff1bab.mp3",
    "dramatic_dun.mp3": "https://cdn.pixabay.com/audio/2022/03/10/audio_1fb7258740.mp3",
    "crowd_gasp.mp3": "https://cdn.pixabay.com/audio/2022/10/30/audio_946b4e0c23.mp3",
    "sad_violin.mp3": "https://cdn.pixabay.com/audio/2022/03/15/audio_1fb1ea8adb.mp3",
    "laugh_track.mp3": "https://cdn.pixabay.com/audio/2022/03/15/audio_0d9c5e9b04.mp3",
}

LICENSES_MD = """# SFX Licenses

All sounds are CC0 (Public Domain) from Pixabay.
Free for commercial use. No attribution required.
Source: https://pixabay.com/sound-effects/

| File | Source |
| --- | --- |
"""


def download(name: str, url: str) -> bool:
    dest = SFX_DIR / name
    if dest.exists():
        print(f"  Already exists: {name}")
        return True
    try:
        print(f"  Downloading {name}...")
        resp = requests.get(url, stream=True, timeout=30,
                            headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        with open(dest, "wb") as f:
            shutil.copyfileobj(resp.raw, f)
        print(f"  Saved: {name} ({dest.stat().st_size // 1024}KB)")
        return True
    except Exception as e:
        print(f"  FAILED {name}: {e}")
        return False


if __name__ == "__main__":
    print(f"Downloading SFX to {SFX_DIR}\n")
    licenses = LICENSES_MD
    ok = 0
    for name, url in SOUNDS.items():
        success = download(name, url)
        if success:
            licenses += f"| {name} | {url} |\n"
            ok += 1

    (SFX_DIR / "LICENSES.md").write_text(licenses)
    print(f"\nDone: {ok}/{len(SOUNDS)} files downloaded.")
    print(f"Licenses saved to {SFX_DIR}/LICENSES.md")

    if ok < len(SOUNDS):
        print("\nSome files failed. The pipeline will still work -- missing SFX are skipped.")
        print("You can manually download replacements from https://pixabay.com/sound-effects/")
        print("and place them in assets/sfx/ with the filenames listed above.")
